"""Transactional SQLite index for Koikatu ``.zip`` / ``.zipmod`` archives."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sqlite3
import time
import uuid
import zipfile
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Optional, Sequence
from xml.etree import ElementTree

from .usn import JournalCheckpoint, UsnBatch, UsnEvent, UsnUnavailable, WindowsUsnJournal


class IndexingError(RuntimeError):
    pass


class FullReindexRequired(IndexingError):
    """Raised when an incremental cursor is no longer authoritative."""


class AllocationConflict(IndexingError):
    pass


@dataclass(frozen=True)
class MakerEntry:
    category: str
    list_id: int
    source_member: str


@dataclass(frozen=True)
class BundleAsset:
    bundle_name: str
    asset_name: str = ""
    source_member: str = ""


@dataclass(frozen=True)
class ZipmodMetadata:
    path: str
    size: int
    mtime_ns: int
    file_reference: Optional[int]
    guid: Optional[str]
    mod_name: Optional[str]
    author: Optional[str]
    version: Optional[str]
    display_no: Optional[int] = None
    maker_entries: tuple[MakerEntry, ...] = ()
    bundle_assets: tuple[BundleAsset, ...] = ()


@dataclass(frozen=True)
class ScanResult:
    mode: str
    scanned: int
    inserted: int
    updated: int
    deleted: int
    next_usn: Optional[int]


@dataclass(frozen=True)
class ReservationRequest:
    display_namespace: str = "default"
    requested_display: Optional[int] = None
    guid: Optional[str] = None
    stable_guid_owner: Optional[str] = None
    guid_template: str = "local.zipmod.{display:04d}"
    mod_name: Optional[str] = None
    mod_name_template: str = "Zipmod {display:04d}"
    list_categories: Mapping[str, int] = field(default_factory=dict)
    requested_list_ids: Mapping[str, Sequence[int]] = field(default_factory=dict)
    minimum_list_id: int = 1
    target_path: Optional[str] = None


@dataclass(frozen=True)
class Reservation:
    token: str
    state: str
    display_namespace: str
    display_no: int
    guid: str
    mod_name: str
    list_ids: Mapping[str, tuple[int, ...]]
    target_path: Optional[str]
    stable_guid_owner: Optional[str] = None


_SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS archives (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    normalized_path TEXT NOT NULL UNIQUE,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    file_reference INTEGER,
    guid TEXT,
    mod_name TEXT,
    author TEXT,
    version TEXT,
    display_no INTEGER,
    indexed_at_ns INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_archives_guid ON archives(guid COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_archives_mod_name ON archives(mod_name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_archives_frn ON archives(file_reference);
CREATE TABLE IF NOT EXISTS maker_entries (
    archive_id INTEGER NOT NULL REFERENCES archives(id) ON DELETE CASCADE,
    category TEXT NOT NULL COLLATE NOCASE,
    list_id INTEGER NOT NULL,
    source_member TEXT NOT NULL,
    PRIMARY KEY(archive_id, category, list_id, source_member)
);
CREATE INDEX IF NOT EXISTS idx_maker_identity ON maker_entries(category, list_id);
CREATE TABLE IF NOT EXISTS bundle_assets (
    archive_id INTEGER NOT NULL REFERENCES archives(id) ON DELETE CASCADE,
    bundle_name TEXT NOT NULL COLLATE NOCASE,
    asset_name TEXT NOT NULL DEFAULT '' COLLATE NOCASE,
    source_member TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(archive_id, bundle_name, asset_name, source_member)
);
CREATE INDEX IF NOT EXISTS idx_bundle_asset_identity ON bundle_assets(bundle_name, asset_name);
CREATE TABLE IF NOT EXISTS stable_guid_owners (
    owner TEXT PRIMARY KEY COLLATE NOCASE,
    guid TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at_ns INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS reservations (
    token TEXT PRIMARY KEY,
    state TEXT NOT NULL CHECK(state IN ('HELD','COMMITTED','ABORTED')),
    created_at_ns INTEGER NOT NULL,
    updated_at_ns INTEGER NOT NULL,
    target_path TEXT,
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS claims (
    namespace TEXT NOT NULL COLLATE NOCASE,
    value TEXT NOT NULL COLLATE NOCASE,
    token TEXT NOT NULL REFERENCES reservations(token),
    state TEXT NOT NULL CHECK(state IN ('HELD','COMMITTED')),
    PRIMARY KEY(namespace, value)
);
CREATE INDEX IF NOT EXISTS idx_claims_token ON claims(token);
"""


def _norm(path: str | os.PathLike[str]) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def _db_file_reference(value: Optional[int]) -> Optional[int]:
    """Map an unsigned NTFS 64-bit file id into SQLite's signed INTEGER."""
    if value is None:
        return None
    unsigned = int(value) & ((1 << 64) - 1)
    return unsigned - (1 << 64) if unsigned >= (1 << 63) else unsigned


def _text(value: Any) -> Optional[str]:
    if value is None:
        return None
    result = str(value).strip()
    return result or None


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _first_json_key(value: Any, names: set[str]) -> Optional[str]:
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).lower() in names and not isinstance(child, (dict, list)):
                found = _text(child)
                if found:
                    return found
        for child in value.values():
            found = _first_json_key(child, names)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _first_json_key(child, names)
            if found:
                return found
    return None


_ABSENT_LIST_REFERENCE_VALUES = frozenset(("", "0", "null", "-1"))

# These pairs are semantic names in shipped Koikatu/KKS list schemas.  They
# need not be adjacent: real lists reorder mask/thumbnail columns, and some
# repeat ThumbAB/ThumbTex.  Alias tuples are deliberately exact rather than
# fuzzy so a misspelled unknown column cannot silently become an asset claim.
_NAMED_BUNDLE_ASSET_FIELDS: Mapping[str, tuple[str, ...]] = {
    "ThumbAB": ("ThumbTex",),
    "MainTexAB": ("MainTex",),
    "ColorMaskAB": ("ColorMaskTex",),
    "MainTex02AB": ("MainTex02",),
    "ColorMask02AB": ("ColorMask02Tex", "Colormask02Tex", "ColorMaskTex02"),
    "MainTex03AB": ("MainTex03",),
    "ColorMask03AB": ("ColorMask03Tex", "ColorMaskTex03"),
    "OverBodyMaskAB": ("OverBodyMask", "OverBody"),
    "OverBraMaskAB": ("OverBraMask",),
    "OverInnerMaskAB": ("OverInnerMask",),
    "OverSuitMaskAB": ("OverSuitMask",),
    "OverInnerTBMaskAB": ("OverInnerTBMask",),
    "OverInnerBMaskAB": ("OverInnerBMask",),
    "OverPanstMaskAB": ("OverPanstMask",),
    "OverBodyBMaskAB": ("OverBodyBMask",),
    "MatAB": ("MatData",),
    "TexAB": ("TexD", "TexC"),
    "EpsTexAB": ("EpsTex",),
    "NormalMapAB": ("NormalMap",),
}

# MainAB is a shared bundle in several schemas.  In particular, taking only
# the column immediately after MainAB loses NormalData, ShapeAnime, LineMask,
# EyelineShadowTex, GlossTex, and other installed asset identities.
_MAIN_AB_ASSET_FIELDS = (
    "MainData",
    "NormalData",
    "ShapeAnime",
    "MainData02",
    "PaintTex",
    "EyeTex",
    "EyebrowTex",
    "EyeWhiteTex",
    "EyelineUpTex",
    "EyelineShadowTex",
    "EyelineDownTex",
    "SunburnTex",
    "EyeshadowTex",
    "CheekTex",
    "LipTex",
    "LiplineTex",
    "EyeHiUpTex",
    "EyeHiDownTex",
    "NoseTex",
    "MoleTex",
    "NipTex",
    "UnderhairTex",
    "NormallMapDetail",
    "NormalMapDetail",
    "NormalMapDetial",
    "LineMask",
    "AddTex",
    "GlossTex",
)

# Installed legacy AI/KKS-compatible tables put these texture asset names in
# MainAB instead of declaring the usual dedicated texture AB columns.  Limit
# that fallback to the audited category family; absence of an AB column alone
# is not enough authority to guess a bundle.
_LEGACY_MAIN_AB_TEXTURE_CATEGORIES = frozenset(
    ("121", "140", "211", "240", "241", "242", "243", "244", "247", "352")
)
_LEGACY_MAIN_AB_TEXTURE_FIELDS: Mapping[str, tuple[str, ...]] = {
    "MainTex": ("MainTexAB",),
    "ColorMaskTex": ("ColorMaskAB",),
    "MainTex02": ("MainTex02AB",),
    "ColorMask02Tex": ("ColorMask02AB",),
    "Colormask02Tex": ("ColorMask02AB",),
    "ColorMaskTex02": ("ColorMask02AB",),
    "MainTex03": ("MainTex03AB",),
    "ColorMask03Tex": ("ColorMask03AB",),
    "ColorMaskTex03": ("ColorMask03AB",),
}


def _list_reference(value: Any, *, bundle: bool = False) -> str:
    result = str(value or "").strip()
    if result.casefold() in _ABSENT_LIST_REFERENCE_VALUES:
        return ""
    return result.replace("\\", "/") if bundle else result


def _pair_column_occurrences(
    fields: Sequence[str], bundle_field: str, asset_field: str
) -> tuple[tuple[int, int], ...]:
    """Pair repeated named columns without collapsing them through a dict.

    One shared bundle column may own several differently named asset columns.
    When both names repeat equally, pair them ordinally.  Other repeated-count
    mismatches are ambiguous and intentionally remain bundle-only.
    """

    bundle_indexes = [index for index, field in enumerate(fields) if field == bundle_field]
    asset_indexes = [index for index, field in enumerate(fields) if field == asset_field]
    if not bundle_indexes or not asset_indexes:
        return ()
    if len(bundle_indexes) == 1:
        return tuple((bundle_indexes[0], index) for index in asset_indexes)
    if len(bundle_indexes) == len(asset_indexes):
        return tuple(zip(bundle_indexes, asset_indexes))
    return ()


def _maker_asset_column_map(category: str, fields: Sequence[str]) -> dict[int, tuple[int, ...]]:
    """Return conservative positional bundle-to-asset mappings for one list."""

    mapped: dict[int, set[int]] = {}

    def add(bundle_field: str, asset_field: str) -> None:
        for bundle_index, asset_index in _pair_column_occurrences(fields, bundle_field, asset_field):
            mapped.setdefault(bundle_index, set()).add(asset_index)

    for bundle_field, asset_fields in _NAMED_BUNDLE_ASSET_FIELDS.items():
        for asset_field in asset_fields:
            add(bundle_field, asset_field)
    for asset_field in _MAIN_AB_ASSET_FIELDS:
        add("MainAB", asset_field)

    if category in _LEGACY_MAIN_AB_TEXTURE_CATEGORIES:
        field_set = set(fields)
        for asset_field, dedicated_bundles in _LEGACY_MAIN_AB_TEXTURE_FIELDS.items():
            if not any(bundle_field in field_set for bundle_field in dedicated_bundles):
                add("MainAB", asset_field)

    # Two installed category-210 head lists put MatData beside MainAB instead
    # of providing MatAB.  Category 211 similarly keeps all three skin maps in
    # MainAB, and a category-109 legacy garment names its body mask directly.
    field_set = set(fields)
    if category == "210" and "MatAB" not in field_set:
        add("MainAB", "MatData")
    if category == "211":
        add("MainAB", "OcclusionMapTex")
        if "NormalMapAB" not in field_set:
            add("MainAB", "NormalMapTex")
    if category == "109":
        add("MainAB", "abBodyMaskName")

    return {index: tuple(sorted(asset_indexes)) for index, asset_indexes in mapped.items()}


def _unmapped_maker_bundle_columns(
    category: str, fields: Sequence[str]
) -> tuple[tuple[int, str], ...]:
    """Diagnose AB columns retained bundle-only by the conservative mapper."""

    mapped = _maker_asset_column_map(category, fields)
    return tuple(
        (index, field)
        for index, field in enumerate(fields)
        if field.endswith("AB") and index not in mapped
    )


class ZipmodIndex:
    """Index archives and reserve all package identities atomically.

    Each mutation uses ``BEGIN IMMEDIATE``.  SQLite therefore serializes
    display/GUID/name/list-id allocation across processes before a value is
    observed, and the ``claims`` primary key makes overwriting impossible.
    """

    def __init__(self, db_path: str | os.PathLike[str], timeout: float = 30.0) -> None:
        self.db_path = os.path.abspath(os.fspath(db_path))
        self.timeout = timeout
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.executescript(_SCHEMA)
            connection.execute(
                """INSERT INTO meta(key,value) VALUES('schema_version','2')
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value"""
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=self.timeout)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=%d" % int(self.timeout * 1000))
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @contextmanager
    def _immediate(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _set_meta(connection: sqlite3.Connection, key: str, value: Any) -> None:
        connection.execute(
            "INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )

    @staticmethod
    def _get_meta(connection: sqlite3.Connection, key: str) -> Optional[str]:
        row = connection.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    @staticmethod
    def _manifest_fields(archive: zipfile.ZipFile) -> tuple[Optional[str], ...]:
        names = sorted(archive.namelist(), key=str.lower)
        candidates = [
            name for name in names
            if Path(name).name.lower() in ("manifest.xml", "manifest.json", "modinfo.json")
        ]
        for name in candidates:
            raw = archive.read(name)
            try:
                if name.lower().endswith(".xml"):
                    root = ElementTree.fromstring(raw)
                    values: dict[str, str] = {}
                    for element in root.iter():
                        tag = _local_tag(element.tag)
                        if tag not in values and element.text and element.text.strip():
                            values[tag] = element.text.strip()
                    return (
                        values.get("guid"),
                        values.get("name") or values.get("modname"),
                        values.get("author"),
                        values.get("version"),
                    )
                data = json.loads(raw.decode("utf-8-sig"))
                return (
                    _first_json_key(data, {"guid", "id", "modid"}),
                    _first_json_key(data, {"name", "modname", "title"}),
                    _first_json_key(data, {"author", "creator"}),
                    _first_json_key(data, {"version", "modversion"}),
                )
            except (ElementTree.ParseError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise IndexingError(f"invalid manifest {name!r}: {exc}") from exc
        return None, None, None, None

    @staticmethod
    def _decode_csv(raw: bytes) -> str:
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            try:
                return raw.decode("utf-16")
            except UnicodeDecodeError as exc:
                raise IndexingError("Maker CSV has an invalid UTF-16 BOM/body") from exc
        for encoding in ("utf-8-sig", "cp932", "gb18030"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                pass
        raise IndexingError("Maker CSV is not UTF-8, CP932, GB18030, or BOM-tagged UTF-16")

    @classmethod
    def inspect_archive(cls, path: str | os.PathLike[str]) -> ZipmodMetadata:
        archive_path = os.path.abspath(os.fspath(path))
        try:
            stat = os.stat(archive_path)
            file_reference = _db_file_reference(int(getattr(stat, "st_ino", 0)) or None)
            with zipfile.ZipFile(archive_path, "r") as archive:
                # The conflict index reads identity-bearing members only.  A
                # full testzip() would decompress every AssetBundle in the
                # installed library (hundreds of GiB) even though bundle bytes
                # are not part of the indexed identity.  Reading manifest/list
                # members below still verifies their local headers and CRCs.
                guid, mod_name, author, version = cls._manifest_fields(archive)
                maker: set[MakerEntry] = set()
                assets: set[BundleAsset] = set()
                all_names = archive.namelist()
                for member in all_names:
                    lower = member.replace("\\", "/").lower()
                    if lower.endswith((".unity3d", ".assetbundle")):
                        assets.add(BundleAsset(member, "", member))
                    if not lower.endswith(".csv") or "/list/" not in lower:
                        continue
                    text = cls._decode_csv(archive.read(member))
                    try:
                        records = list(csv.reader(io.StringIO(text, newline="")))
                    except csv.Error as exc:
                        raise IndexingError(
                            f"invalid Koikatsu Maker CSV body: {member} in {archive_path}: {exc}"
                        ) from exc
                    # Real Sideloader lists exist both as one-cell authority
                    # rows and as extended legacy rows whose later cells carry
                    # category labels, base paths, thumbnails, or other list
                    # metadata.  Category and list-format authorities are cell
                    # zero of rows one and two.  Row three remains deliberately
                    # opaque because installed producers use several values.
                    if (
                        len(records) < 4
                        or not records[0]
                        or not records[1]
                        or not re.fullmatch(r"[+-]?\d+", records[0][0].strip())
                        or not re.fullmatch(r"[+-]?\d+", records[1][0].strip())
                    ):
                        raise IndexingError(f"invalid Koikatsu Maker CSV header: {member} in {archive_path}")
                    category = records[0][0].strip()
                    field_order = tuple(records[3])
                    rows = records[4:]
                    fields = set(field_order)
                    bundle_indexes = tuple(
                        index for index, field in enumerate(field_order) if field.endswith("AB")
                    )
                    # ID is read positionally and therefore must be singular;
                    # other repeated/blank cells are safe and occur in shipped
                    # files (notably repeated ThumbAB columns).
                    if field_order.count("ID") != 1 or "Kind" not in fields or not bundle_indexes:
                        raise IndexingError(f"invalid Koikatsu Maker CSV header: {member} in {archive_path}")
                    id_index = field_order.index("ID")
                    asset_columns = _maker_asset_column_map(category, field_order)
                    for row in rows:
                        if all(not str(value or "").strip() for value in row):
                            continue
                        raw_id = str(row[id_index] if id_index < len(row) else "").strip()
                        if not re.fullmatch(r"[+-]?\d+", raw_id):
                            raise IndexingError(
                                f"Maker CSV row has no valid ID: {member} in {archive_path}"
                            )
                        list_id = int(raw_id)
                        maker.add(MakerEntry(category, list_id, member))
                        for bundle_index in bundle_indexes:
                            bundle = _list_reference(
                                row[bundle_index] if bundle_index < len(row) else "", bundle=True
                            )
                            if not bundle:
                                continue
                            emitted_asset = False
                            for asset_index in asset_columns.get(bundle_index, ()):
                                asset = _list_reference(
                                    row[asset_index] if asset_index < len(row) else ""
                                )
                                if not asset:
                                    continue
                                assets.add(BundleAsset(bundle, asset, member))
                                emitted_asset = True
                            # Unknown/ambiguous schemas are still useful for
                            # bundle conflicts.  Do not guess an asset field.
                            if not emitted_asset:
                                assets.add(BundleAsset(bundle, "", member))
                display_no = None
                if mod_name:
                    display_match = re.fullmatch(r"【openkk】.+?(\d+)", mod_name)
                    if display_match:
                        display_no = int(display_match.group(1))
                # SQLite's bundle identity columns use NOCASE.  Collapse the
                # same identity here so a legacy list that repeats an asset
                # with different ASCII casing cannot violate its primary key.
                assets_by_db_identity: dict[tuple[str, str, str], BundleAsset] = {}
                for asset in sorted(
                    assets,
                    key=lambda x: (x.bundle_name.lower(), x.asset_name.lower(), x.source_member),
                ):
                    assets_by_db_identity.setdefault(
                        (asset.bundle_name.lower(), asset.asset_name.lower(), asset.source_member),
                        asset,
                    )
                return ZipmodMetadata(
                    archive_path,
                    int(stat.st_size),
                    int(stat.st_mtime_ns),
                    file_reference,
                    _text(guid),
                    _text(mod_name),
                    _text(author),
                    _text(version),
                    display_no,
                    tuple(sorted(maker, key=lambda x: (x.category.lower(), x.list_id, x.source_member.lower()))),
                    tuple(assets_by_db_identity.values()),
                )
        except (OSError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
            raise IndexingError(f"cannot inspect archive {archive_path}: {exc}") from exc

    @staticmethod
    def _insert_archive(connection: sqlite3.Connection, item: ZipmodMetadata) -> None:
        cursor = connection.execute(
            """INSERT INTO archives(
                path,normalized_path,size,mtime_ns,file_reference,guid,mod_name,author,version,display_no,indexed_at_ns
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                item.path, _norm(item.path), item.size, item.mtime_ns, item.file_reference,
                item.guid, item.mod_name, item.author, item.version, item.display_no, time.time_ns(),
            ),
        )
        archive_id = int(cursor.lastrowid)
        connection.executemany(
            "INSERT INTO maker_entries(archive_id,category,list_id,source_member) VALUES(?,?,?,?)",
            ((archive_id, row.category, row.list_id, row.source_member) for row in item.maker_entries),
        )
        connection.executemany(
            "INSERT INTO bundle_assets(archive_id,bundle_name,asset_name,source_member) VALUES(?,?,?,?)",
            ((archive_id, row.bundle_name, row.asset_name, row.source_member) for row in item.bundle_assets),
        )

    @staticmethod
    def _checkpoint(provider: Any, root: str) -> Optional[JournalCheckpoint]:
        try:
            return provider.checkpoint(root)
        except UsnUnavailable:
            return None

    def full_reindex(
        self,
        root: str | os.PathLike[str],
        usn_provider: Optional[Any] = None,
    ) -> ScanResult:
        root_path = os.path.abspath(os.fspath(root))
        if not Path(root_path).is_dir():
            raise IndexingError(f"zipmod root is not a directory: {root_path}")
        provider = usn_provider or WindowsUsnJournal()
        checkpoint = self._checkpoint(provider, root_path)
        paths = sorted(
            str(path)
            for path in Path(root_path).rglob("*")
            if path.is_file() and path.suffix.lower() in (".zip", ".zipmod")
        )
        inspected = [self.inspect_archive(path) for path in paths]
        with self._immediate() as connection:
            connection.execute("DELETE FROM archives")
            for item in inspected:
                self._insert_archive(connection, item)
            self._set_meta(connection, "root_path", _norm(root_path))
            self._set_meta(connection, "full_index_complete", "1")
            if checkpoint:
                self._set_meta(connection, "journal_id", checkpoint.journal_id)
                self._set_meta(connection, "next_usn", checkpoint.next_usn)
                self._set_meta(connection, "lowest_valid_usn", checkpoint.lowest_valid_usn)
                self._set_meta(connection, "volume_serial", checkpoint.volume_serial)
            else:
                for key in ("journal_id", "next_usn", "lowest_valid_usn", "volume_serial"):
                    connection.execute("DELETE FROM meta WHERE key=?", (key,))
        return ScanResult("full", len(paths), len(inspected), 0, 0, checkpoint.next_usn if checkpoint else None)

    def sync(
        self,
        root: str | os.PathLike[str],
        usn_provider: Optional[Any] = None,
    ) -> ScanResult:
        root_path = os.path.abspath(os.fspath(root))
        if not Path(root_path).is_dir():
            raise IndexingError(f"zipmod root is not a directory: {root_path}")
        provider = usn_provider or WindowsUsnJournal()
        with self._connection() as connection:
            complete = self._get_meta(connection, "full_index_complete") == "1"
            indexed_root = self._get_meta(connection, "root_path")
            journal_id = self._get_meta(connection, "journal_id")
            next_usn = self._get_meta(connection, "next_usn")
            volume_serial = self._get_meta(connection, "volume_serial")
        if not complete:
            return self.full_reindex(root_path, provider)
        if indexed_root != _norm(root_path):
            raise FullReindexRequired("index root changed; call full_reindex() explicitly")
        if journal_id is None or next_usn is None:
            raise FullReindexRequired("no authoritative USN cursor; call full_reindex() on NTFS")
        if volume_serial is None:
            raise FullReindexRequired("no authoritative volume identity; call full_reindex() on NTFS")
        try:
            batch: UsnBatch = provider.read(root_path, int(journal_id), int(next_usn))
        except UsnUnavailable as exc:
            raise FullReindexRequired(f"USN incremental scan unavailable: {exc}") from exc
        if batch.volume_serial != volume_serial:
            raise FullReindexRequired("indexed NTFS volume changed; full_reindex() is required")
        if batch.journal_id != int(journal_id) or int(next_usn) < batch.lowest_valid_usn:
            raise FullReindexRequired("USN journal rolled over or was recreated; full_reindex() is required")
        if batch.next_usn < int(next_usn):
            raise FullReindexRequired("USN cursor regressed; full_reindex() is required")
        root_norm = _norm(root_path)
        grouped_events: dict[tuple[str, Any], list[UsnEvent]] = {}
        for event in batch.events:
            if event.path is None:
                if event.action == "REINDEX_REQUIRED":
                    raise FullReindexRequired(
                        "USN journal contains an unsafe directory/record change; full_reindex() is required"
                    )
                continue
            event_norm = _norm(event.path)
            try:
                in_root = os.path.commonpath((root_norm, event_norm)) == root_norm
            except ValueError:
                in_root = False
            if not in_root:
                # The Windows journal is volume-wide.  Known outside-root
                # records cannot affect this index and are ignored even if a
                # custom provider did not pre-filter them.
                continue
            if event.action == "REINDEX_REQUIRED":
                raise FullReindexRequired(
                    "USN journal contains an unsafe directory/record change; full_reindex() is required"
                )
            if Path(event.path).suffix.lower() not in (".zip", ".zipmod"):
                continue
            if event.action not in ("DELETE", "UPSERT"):
                raise FullReindexRequired(f"unsupported USN archive action: {event.action}")
            key = (
                ("frn", _db_file_reference(event.file_reference))
                if event.file_reference is not None
                else ("path", event_norm)
            )
            grouped_events.setdefault(key, []).append(event)

        # NTFS normally emits several records while one archive is written.  Open
        # the final live path only once per file reference (or normalized path
        # when no FRN is available).  For rename pairs, prefer the extant new
        # path regardless of the order in which the pair was returned.
        deletes: list[UsnEvent] = []
        upserts: list[tuple[UsnEvent, ZipmodMetadata]] = []
        for events in grouped_events.values():
            live = [
                event for event in events
                if event.action == "UPSERT" and event.path is not None and os.path.isfile(event.path)
            ]
            if live:
                event = live[-1]
                upserts.append((event, self.inspect_archive(event.path)))
            else:
                deletes.append(events[-1])

        inserted = updated = deleted = 0
        with self._immediate() as connection:
            for event in deletes:
                if event.file_reference is not None:
                    cursor = connection.execute(
                        "DELETE FROM archives WHERE normalized_path=? OR file_reference=?",
                        (_norm(event.path), _db_file_reference(event.file_reference)),
                    )
                else:
                    cursor = connection.execute("DELETE FROM archives WHERE normalized_path=?", (_norm(event.path),))
                deleted += cursor.rowcount
            for event, item in upserts:
                old = connection.execute(
                    "SELECT id FROM archives WHERE normalized_path=? OR (? IS NOT NULL AND file_reference=?) LIMIT 1",
                    (_norm(item.path), item.file_reference, item.file_reference),
                ).fetchone()
                if old:
                    connection.execute("DELETE FROM archives WHERE id=?", (old[0],))
                    updated += 1
                else:
                    inserted += 1
                self._insert_archive(connection, item)
            self._set_meta(connection, "journal_id", batch.journal_id)
            self._set_meta(connection, "next_usn", batch.next_usn)
            self._set_meta(connection, "lowest_valid_usn", batch.lowest_valid_usn)
            self._set_meta(connection, "volume_serial", batch.volume_serial)
        return ScanResult("incremental", len(batch.events), inserted, updated, deleted, batch.next_usn)

    def query(self, **filters: Any) -> list[dict[str, Any]]:
        allowed = {
            "path": "a.normalized_path=?",
            "guid": "a.guid=? COLLATE NOCASE",
            "mod_name": "a.mod_name=? COLLATE NOCASE",
            "maker_category": "m.category=? COLLATE NOCASE",
            "list_id": "m.list_id=?",
            "bundle_name": "b.bundle_name=? COLLATE NOCASE",
            "asset_name": "b.asset_name=? COLLATE NOCASE",
        }
        unknown = set(filters) - set(allowed)
        if unknown:
            raise ValueError(f"unsupported query filters: {sorted(unknown)}")
        where: list[str] = []
        params: list[Any] = []
        for key, value in filters.items():
            if value is None:
                continue
            where.append(allowed[key])
            params.append(_norm(value) if key == "path" else value)
        sql = """SELECT DISTINCT a.* FROM archives a
                 LEFT JOIN maker_entries m ON m.archive_id=a.id
                 LEFT JOIN bundle_assets b ON b.archive_id=a.id"""
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY a.normalized_path"
        with self._connection() as connection:
            rows = connection.execute(sql, params).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                archive_id = item.pop("id")
                item["maker_entries"] = [
                    dict(value) for value in connection.execute(
                        "SELECT category,list_id,source_member FROM maker_entries WHERE archive_id=? ORDER BY category,list_id",
                        (archive_id,),
                    )
                ]
                item["bundle_assets"] = [
                    dict(value) for value in connection.execute(
                        "SELECT bundle_name,asset_name,source_member FROM bundle_assets WHERE archive_id=? ORDER BY bundle_name,asset_name",
                        (archive_id,),
                    )
                ]
                result.append(item)
            return result

    def conflicts(
        self,
        candidate: ZipmodMetadata | Mapping[str, Any],
        exclude_path: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        value = asdict(candidate) if isinstance(candidate, ZipmodMetadata) else dict(candidate)
        excluded = _norm(exclude_path) if exclude_path else None
        found: list[dict[str, Any]] = []
        with self._connection() as connection:
            for field in ("guid", "mod_name"):
                identity = _text(value.get(field))
                if not identity:
                    continue
                rows = connection.execute(
                    f"SELECT path FROM archives WHERE {field}=? COLLATE NOCASE AND (? IS NULL OR normalized_path<>?)",
                    (identity, excluded, excluded),
                )
                found.extend({"kind": field, "value": identity, "path": row[0], "source": "archive"} for row in rows)
                claim = connection.execute(
                    """SELECT r.target_path,c.state FROM claims c JOIN reservations r ON r.token=c.token
                       WHERE c.namespace=? AND c.value=? COLLATE NOCASE""",
                    (field, identity),
                ).fetchone()
                if claim and (not excluded or not claim[0] or _norm(claim[0]) != excluded):
                    found.append({"kind": field, "value": identity, "path": claim[0], "source": "reservation"})
                if field == "guid":
                    stable = connection.execute(
                        "SELECT owner FROM stable_guid_owners WHERE guid=? COLLATE NOCASE",
                        (identity,),
                    ).fetchone()
                    if stable:
                        found.append({
                            "kind": "guid", "value": identity, "path": None,
                            "source": "stable_guid_owner", "owner": stable[0],
                        })
            maker_rows = value.get("maker_entries") or []
            for entry in maker_rows:
                entry_value = asdict(entry) if isinstance(entry, MakerEntry) else dict(entry)
                category, list_id = str(entry_value["category"]), int(entry_value["list_id"])
                rows = connection.execute(
                    """SELECT a.path FROM maker_entries m JOIN archives a ON a.id=m.archive_id
                       WHERE m.category=? COLLATE NOCASE AND m.list_id=? AND (? IS NULL OR a.normalized_path<>?)""",
                    (category, list_id, excluded, excluded),
                )
                found.extend({"kind": "list_id", "category": category, "value": list_id, "path": row[0], "source": "archive"} for row in rows)
                namespace = f"list:{category}"
                claim = connection.execute(
                    """SELECT r.target_path FROM claims c JOIN reservations r ON r.token=c.token
                       WHERE c.namespace=? AND c.value=?""",
                    (namespace, str(list_id)),
                ).fetchone()
                if claim and (not excluded or not claim[0] or _norm(claim[0]) != excluded):
                    found.append({
                        "kind": "list_id", "category": category, "value": list_id,
                        "path": claim[0], "source": "reservation",
                    })
            bundle_rows = value.get("bundle_assets") or []
            for entry in bundle_rows:
                entry_value = asdict(entry) if isinstance(entry, BundleAsset) else dict(entry)
                bundle = str(entry_value["bundle_name"])
                asset = str(entry_value.get("asset_name") or "")
                rows = connection.execute(
                    """SELECT a.path FROM bundle_assets b JOIN archives a ON a.id=b.archive_id
                       WHERE b.bundle_name=? COLLATE NOCASE AND b.asset_name=? COLLATE NOCASE
                       AND (? IS NULL OR a.normalized_path<>?)""",
                    (bundle, asset, excluded, excluded),
                )
                found.extend({"kind": "bundle_asset", "bundle": bundle, "asset": asset, "path": row[0], "source": "archive"} for row in rows)
        return found

    def conflict(
        self,
        candidate: ZipmodMetadata | Mapping[str, Any],
        exclude_path: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Singular-name public alias for :meth:`conflicts`."""
        return self.conflicts(candidate, exclude_path=exclude_path)

    @staticmethod
    def _claim(connection: sqlite3.Connection, namespace: str, value: Any, token: str) -> None:
        try:
            connection.execute(
                "INSERT INTO claims(namespace,value,token,state) VALUES(?,?,?,'HELD')",
                (namespace, str(value), token),
            )
        except sqlite3.IntegrityError as exc:
            raise AllocationConflict(f"already allocated: {namespace}={value}") from exc

    @staticmethod
    def _next_integer(connection: sqlite3.Connection, namespace: str, floor: int) -> int:
        rows = connection.execute("SELECT value FROM claims WHERE namespace=?", (namespace,)).fetchall()
        values = [int(row[0]) for row in rows if str(row[0]).lstrip("+-").isdigit()]
        if namespace.startswith("list:"):
            category = namespace.split(":", 1)[1]
            values.extend(row[0] for row in connection.execute(
                "SELECT list_id FROM maker_entries WHERE category=? COLLATE NOCASE", (category,)
            ))
        elif namespace.startswith("display:"):
            values.extend(row[0] for row in connection.execute(
                "SELECT display_no FROM archives WHERE display_no IS NOT NULL"
            ))
        return max([floor - 1, *values]) + 1

    def reserve(self, request: ReservationRequest | Mapping[str, Any]) -> Reservation:
        req = request if isinstance(request, ReservationRequest) else ReservationRequest(**dict(request))
        token = uuid.uuid4().hex
        with self._immediate() as connection:
            now = time.time_ns()
            connection.execute(
                "INSERT INTO reservations(token,state,created_at_ns,updated_at_ns,target_path,payload_json) VALUES(?,?,?,?,?,?)",
                (token, "HELD", now, now, None, "{}"),
            )
            display_namespace = f"display:{req.display_namespace}"
            display = req.requested_display
            if display is None:
                display = self._next_integer(connection, display_namespace, 1)
            self._claim(connection, display_namespace, int(display), token)
            proposed_guid = _text(req.guid) or _text(req.guid_template.format(display=int(display)))
            if not proposed_guid:
                raise ValueError("GUID cannot be empty")
            stable_owner = _text(req.stable_guid_owner)
            if req.stable_guid_owner is not None and stable_owner is None:
                raise ValueError("stable GUID owner cannot be empty")
            if stable_owner is not None and any(ord(character) < 0x20 for character in stable_owner):
                raise ValueError("stable GUID owner cannot contain control characters")
            stable_existing = False
            guid = proposed_guid
            if stable_owner is not None:
                stable = connection.execute(
                    "SELECT guid FROM stable_guid_owners WHERE owner=? COLLATE NOCASE",
                    (stable_owner,),
                ).fetchone()
                if stable:
                    stable_existing = True
                    guid = str(stable[0])
                    if req.guid is not None and proposed_guid.casefold() != guid.casefold():
                        raise AllocationConflict(
                            f"stable GUID owner {stable_owner!r} is already bound to {guid}"
                        )
                else:
                    registered = connection.execute(
                        "SELECT owner FROM stable_guid_owners WHERE guid=? COLLATE NOCASE",
                        (guid,),
                    ).fetchone()
                    if registered:
                        raise AllocationConflict(
                            f"stable GUID already belongs to {registered[0]!r}: {guid}"
                        )
                    if connection.execute(
                        "SELECT 1 FROM archives WHERE guid=? COLLATE NOCASE", (guid,)
                    ).fetchone():
                        raise AllocationConflict(f"GUID already indexed: {guid}")
                    if connection.execute(
                        "SELECT 1 FROM claims WHERE namespace='guid' AND value=? COLLATE NOCASE",
                        (guid,),
                    ).fetchone():
                        raise AllocationConflict(f"GUID already allocated by an ordinary reservation: {guid}")
                    try:
                        connection.execute(
                            "INSERT INTO stable_guid_owners(owner,guid,created_at_ns) VALUES(?,?,?)",
                            (stable_owner, guid, now),
                        )
                    except sqlite3.IntegrityError as exc:
                        raise AllocationConflict(f"stable GUID allocation conflict: {guid}") from exc
            else:
                registered = connection.execute(
                    "SELECT owner FROM stable_guid_owners WHERE guid=? COLLATE NOCASE",
                    (guid,),
                ).fetchone()
                if registered:
                    raise AllocationConflict(
                        f"GUID is reserved for stable owner {registered[0]!r}: {guid}"
                    )
                if connection.execute("SELECT 1 FROM archives WHERE guid=? COLLATE NOCASE", (guid,)).fetchone():
                    raise AllocationConflict(f"GUID already indexed: {guid}")
                self._claim(connection, "guid", guid, token)
            if stable_existing and connection.execute(
                "SELECT 1 FROM claims WHERE namespace='guid' AND value=? COLLATE NOCASE",
                (guid,),
            ).fetchone():
                raise AllocationConflict(f"stable GUID is held by an ordinary reservation: {guid}")
            mod_name = _text(req.mod_name) or _text(req.mod_name_template.format(display=int(display)))
            if not mod_name:
                raise ValueError("mod name cannot be empty")
            if connection.execute("SELECT 1 FROM archives WHERE mod_name=? COLLATE NOCASE", (mod_name,)).fetchone():
                raise AllocationConflict(f"mod name already indexed: {mod_name}")
            self._claim(connection, "mod_name", mod_name, token)
            allocated: dict[str, tuple[int, ...]] = {}
            categories = set(req.list_categories) | set(req.requested_list_ids)
            for category in sorted(categories, key=str.lower):
                requested = tuple(int(value) for value in req.requested_list_ids.get(category, ()))
                count = int(req.list_categories.get(category, 0))
                if count < 0:
                    raise ValueError("list category counts cannot be negative")
                values = list(requested)
                for value in requested:
                    if connection.execute(
                        "SELECT 1 FROM maker_entries WHERE category=? COLLATE NOCASE AND list_id=?",
                        (category, value),
                    ).fetchone():
                        raise AllocationConflict(f"Maker list id already indexed: {category}={value}")
                    self._claim(connection, f"list:{category}", value, token)
                for _ in range(count):
                    candidate = self._next_integer(connection, f"list:{category}", req.minimum_list_id)
                    self._claim(connection, f"list:{category}", candidate, token)
                    values.append(candidate)
                allocated[category] = tuple(values)
            target_path = os.path.abspath(req.target_path) if req.target_path else None
            payload = {
                "display_namespace": req.display_namespace,
                "display_no": int(display),
                "guid": guid,
                "stable_guid_owner": stable_owner,
                "mod_name": mod_name,
                "list_ids": {key: list(value) for key, value in allocated.items()},
                "target_path": target_path,
            }
            connection.execute(
                "UPDATE reservations SET target_path=?,payload_json=? WHERE token=?",
                (target_path, json.dumps(payload, sort_keys=True), token),
            )
        return Reservation(
            token, "HELD", req.display_namespace, int(display), guid, mod_name,
            allocated, target_path, stable_owner,
        )

    def _reservation(self, connection: sqlite3.Connection, token: str) -> Reservation:
        row = connection.execute("SELECT state,payload_json FROM reservations WHERE token=?", (token,)).fetchone()
        if not row:
            raise KeyError(f"unknown reservation token: {token}")
        payload = json.loads(row[1])
        return Reservation(
            token, row[0], payload["display_namespace"], int(payload["display_no"]),
            payload["guid"], payload["mod_name"],
            {key: tuple(value) for key, value in payload["list_ids"].items()},
            payload.get("target_path"),
            payload.get("stable_guid_owner"),
        )

    def commit(self, token: str) -> Reservation:
        with self._immediate() as connection:
            current = self._reservation(connection, token)
            if current.state == "ABORTED":
                raise AllocationConflict("cannot commit an aborted reservation")
            if current.state == "HELD":
                now = time.time_ns()
                connection.execute("UPDATE reservations SET state='COMMITTED',updated_at_ns=? WHERE token=?", (now, token))
                connection.execute("UPDATE claims SET state='COMMITTED' WHERE token=?", (token,))
            return Reservation(**{**asdict(current), "state": "COMMITTED"})

    def abort(self, token: str) -> Reservation:
        with self._immediate() as connection:
            current = self._reservation(connection, token)
            if current.state == "COMMITTED":
                raise AllocationConflict("cannot abort a committed reservation")
            if current.state == "HELD":
                now = time.time_ns()
                connection.execute("DELETE FROM claims WHERE token=?", (token,))
                connection.execute("UPDATE reservations SET state='ABORTED',updated_at_ns=? WHERE token=?", (now, token))
            return Reservation(**{**asdict(current), "state": "ABORTED"})

    def compensate_commit(self, token: str) -> Reservation:
        """Undo a just-committed reservation before its external artifact is published.

        This narrow compensation is for the pipeline's final filesystem commit
        window only. Stable GUID ownership intentionally remains registered so a
        retry by the same author/character reuses the same GUID.
        """
        with self._immediate() as connection:
            current = self._reservation(connection, token)
            if current.state != "COMMITTED":
                raise AllocationConflict("only a committed reservation can be compensated")
            connection.execute("DELETE FROM claims WHERE token=?", (token,))
            now = time.time_ns()
            connection.execute(
                "UPDATE reservations SET state='ABORTED',updated_at_ns=? WHERE token=?",
                (now, token),
            )
            return Reservation(**{**asdict(current), "state": "ABORTED"})
