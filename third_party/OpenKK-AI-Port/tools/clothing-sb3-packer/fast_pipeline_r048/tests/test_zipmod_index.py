from __future__ import annotations

import csv
import io
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from zipmod_index import (
    AllocationConflict,
    FullReindexRequired,
    IndexingError,
    JournalCheckpoint,
    ReservationRequest,
    UsnBatch,
    UsnEvent,
    WindowsUsnJournal,
    ZipmodIndex,
)


MAKER_CATEGORY = "35"


class FakeUsn:
    def __init__(self) -> None:
        self.journal_id = 77
        self.next_usn = 100
        self.lowest = 1
        self.volume_serial = "test-volume"
        self.events: tuple[UsnEvent, ...] = ()

    def checkpoint(self, root: str) -> JournalCheckpoint:
        return JournalCheckpoint(self.journal_id, self.next_usn, self.lowest, self.volume_serial)

    def read(self, root: str, journal_id: int, start_usn: int) -> UsnBatch:
        return UsnBatch(
            self.journal_id,
            self.next_usn,
            self.lowest,
            self.volume_serial,
            self.events,
        )


def make_zipmod(
    path: Path,
    *,
    guid: str,
    name: str,
    list_id: int,
    category: str = MAKER_CATEGORY,
    asset: str = "p_cf_body_00",
) -> None:
    manifest = f"""<manifest schema-ver="1">
<guid>{guid}</guid><name>{name}</name><author>Tester</author><version>1.2.3</version>
</manifest>"""
    output = io.StringIO(newline="")
    output.write(f"{int(category)}\n")
    output.write("0\n")
    output.write("0\n")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(
        [
            "ID", "Kind", "Possess", "Name", "MainManifest", "MainAB", "MainData",
            "ThumbAB", "ThumbTex",
        ]
    )
    writer.writerow(
        [
            list_id, 0, 1, "Display Name", "abdata", "chara/test.unity3d", asset,
            "chara/thumb/test_thumb.unity3d", "test_thumb",
        ]
    )
    maker = output.getvalue().encode("utf-8-sig")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.xml", manifest)
        archive.writestr("abdata/list/characustom/35_test.csv", maker)
        archive.writestr("abdata/chara/test.unity3d", b"bundle")
        archive.writestr("abdata/chara/thumb/test_thumb.unity3d", b"thumbnail")


def make_csv_only_zipmod(path: Path, members: dict[str, str]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.xml", "<manifest><guid>example.csv-fixture</guid></manifest>")
        for member, text in members.items():
            archive.writestr(member, text.encode("utf-8-sig"))


class ZipmodIndexTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "mods"
        self.root.mkdir()
        self.db = Path(self.temp.name) / "index.sqlite3"
        self.index = ZipmodIndex(self.db)
        self.usn = FakeUsn()

    def test_first_sync_is_full_scan_and_extracts_all_identities(self) -> None:
        archive = self.root / "alpha.zipmod"
        make_zipmod(
            archive,
            guid="example.alpha",
            name="【openkk】Alpha7",
            list_id=410001,
        )

        result = self.index.sync(self.root, self.usn)

        self.assertEqual("full", result.mode)
        rows = self.index.query(guid="example.alpha")
        self.assertEqual(1, len(rows))
        self.assertEqual("【openkk】Alpha7", rows[0]["mod_name"])
        self.assertEqual("Tester", rows[0]["author"])
        self.assertEqual("1.2.3", rows[0]["version"])
        self.assertEqual(7, rows[0]["display_no"])
        self.assertEqual(archive.stat().st_size, rows[0]["size"])
        self.assertEqual(archive.stat().st_mtime_ns, rows[0]["mtime_ns"])
        self.assertEqual(MAKER_CATEGORY, rows[0]["maker_entries"][0]["category"])
        self.assertEqual(410001, rows[0]["maker_entries"][0]["list_id"])
        self.assertTrue(any(item["bundle_name"] == "abdata/chara/test.unity3d" for item in rows[0]["bundle_assets"]))
        self.assertTrue(any(item["asset_name"] == "p_cf_body_00" for item in rows[0]["bundle_assets"]))
        self.assertTrue(any(item["asset_name"] == "test_thumb" for item in rows[0]["bundle_assets"]))

    def test_real_maker_authority_rows_may_be_empty_cell_padded(self) -> None:
        archive = self.root / "padded.zipmod"
        manifest = "<manifest><guid>example.padded</guid><name>Padded</name></manifest>"
        maker = (
            "121,,,,,,,,,,\r\n"
            "0,,,,,,,,,,\r\n"
            "Assets/Illusion/assetbundle/chara/list/characustom/00/ao_head_00.bytes,,,,,,,,,,\r\n"
            "ID,Kind,Possess,Name,MainManifest,MainAB,MainData,Parent,HideHair,ThumbAB,ThumbTex\r\n"
            "1,1,1,Scaling plate,abdata,chara/Cz/Cz_scaling_shader.unity3d,TexScaleing3,a_n_headside,0,chara/Cz/Cz_scaling_shader.unity3d,icon\r\n"
        ).encode("utf-8-sig")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("manifest.xml", manifest)
            output.writestr("abdata/list/characustom/Cz/Scaling_acc.csv", maker)
            output.writestr("abdata/chara/Cz/Cz_scaling_shader.unity3d", b"bundle")

        item = self.index.inspect_archive(archive)
        self.assertEqual(("121", 1), (item.maker_entries[0].category, item.maker_entries[0].list_id))
        self.assertTrue(any(row.asset_name == "TexScaleing3" for row in item.bundle_assets))

    def test_real_legacy_maker_authority_rows_may_carry_metadata(self) -> None:
        archive = self.root / "legacy-metadata.zipmod"
        maker = (
            "109,gloves,,,,\r\n"
            "0,,,,,\r\n"
            "0,co_gloves_50,,chara/Augh/,,boxing.unity3d\r\n"
            "ID,Kind,Possess,Name,MainManifest,MainAB,MainData\r\n"
            "01,0,1,Boxing Gloves,abdata,chara/Augh/boxing.unity3d,boxing_gloves\r\n"
        ).encode("utf-8-sig")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("manifest.xml", "<manifest><guid>example.legacy</guid></manifest>")
            output.writestr("abdata/list/characustom/Augh/boxing_gloves.csv", maker)
            output.writestr("abdata/chara/Augh/boxing.unity3d", b"bundle")
        item = self.index.inspect_archive(archive)
        self.assertEqual(("109", 1), (item.maker_entries[0].category, item.maker_entries[0].list_id))

    def test_real_empty_maker_list_is_valid_identity_metadata(self) -> None:
        archive = self.root / "empty-list.zipmod"
        maker = (
            "129,,,,\r\n0,,,,\r\n0,,,,\r\n"
            "ID,Kind,Possess,Name,MainManifest,MainAB,MainData,Parent,ThumbAB,ThumbTex\r\n"
        ).encode("utf-8-sig")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("manifest.xml", "<manifest><guid>example.empty-list</guid></manifest>")
            output.writestr("abdata/list/characustom/test/empty.csv", maker)
        item = self.index.inspect_archive(archive)
        self.assertEqual((), item.maker_entries)

    def test_utf16_bom_maker_list_is_decoded_before_cp932(self) -> None:
        archive = self.root / "utf16-list.zipmod"
        maker = (
            "121\n0\n0\nID,Kind,Possess,Name,MainManifest,MainAB,MainData\n"
            "8046,0,1,Hook,abdata,chara/eros/hook.unity3d,Hair\n"
        ).encode("utf-16")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("manifest.xml", "<manifest><guid>example.utf16</guid></manifest>")
            output.writestr("abdata/list/characustom/eros/hook.csv", maker)
            output.writestr("abdata/chara/eros/hook.unity3d", b"bundle")
        item = self.index.inspect_archive(archive)
        self.assertEqual(("121", 8046), (item.maker_entries[0].category, item.maker_entries[0].list_id))

    def test_body_paint_list_uses_paint_tex_as_main_asset(self) -> None:
        archive = self.root / "body-paint.zipmod"
        maker = (
            "421\n0\nAssets/Illusion/assetbundle/chara/list/characustom/00/mt_body_paint_00.bytes\n"
            "ID,Kind,Possess,Name,MainAB,PaintTex,ThumbAB,ThumbTex\n"
            "91,0,1,Nami,chara/mt_body_paint_974.unity3d,cf_t_body_paint_974_001,"
            "chara/thumb/mt_body_paint_974.unity3d,thumb_body_paint_974_001\n"
        ).encode("cp932")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("manifest.xml", "<manifest><guid>example.body-paint</guid></manifest>")
            output.writestr("abdata/list/characustom/test/body-paint.csv", maker)
            output.writestr("abdata/chara/mt_body_paint_974.unity3d", b"bundle")
        item = self.index.inspect_archive(archive)
        self.assertEqual(("421", 91), (item.maker_entries[0].category, item.maker_entries[0].list_id))
        self.assertTrue(any(row.asset_name == "cf_t_body_paint_974_001" for row in item.bundle_assets))

    def test_category_specific_main_asset_column_is_mapped_by_semantic_name(self) -> None:
        archive = self.root / "eyeline-down.zipmod"
        maker = (
            "413\n0\nAssets/Illusion/assetbundle/chara/list/characustom/00/mt_eyeline_down_00.bytes\n"
            "ID,Kind,Possess,Name,MainAB,EyelineDownTex,ThumbAB,ThumbTex\n"
            "400,0,1,Aki,chara/a-fan/aki_eyelashes.unity3d,aki_eyelashes_down,"
            "chara/thumb/a-fan/aki_eyelashes.unity3d,aki_eyelashes_thumb\n"
        ).encode("utf-8")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("manifest.xml", "<manifest><guid>example.eyeline-down</guid></manifest>")
            output.writestr("abdata/list/characustom/test/eyeline-down.csv", maker)
        item = self.index.inspect_archive(archive)
        self.assertTrue(any(row.asset_name == "aki_eyelashes_down" for row in item.bundle_assets))

    def test_pattern_list_uses_main_tex_bundle_pair(self) -> None:
        archive = self.root / "pattern.zipmod"
        maker = (
            "430\n0\nAssets/Illusion/assetbundle/chara/list/characustom/00/mt_pattern_00.bytes\n"
            "ID,Kind,Possess,Name,MainTexAB,MainTex,ThumbAB,ThumbTex\n"
            "400,0,1,Glitter,chara/a-fan/patterns.unity3d,glitter_1,"
            "chara/a-fan/patterns.unity3d,glitter_1_thumb\n"
        ).encode("utf-8")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("manifest.xml", "<manifest><guid>example.pattern</guid></manifest>")
            output.writestr("abdata/list/characustom/test/pattern.csv", maker)
        item = self.index.inspect_archive(archive)
        self.assertTrue(any(row.bundle_name == "chara/a-fan/patterns.unity3d" for row in item.bundle_assets))
        self.assertTrue(any(row.asset_name == "glitter_1" for row in item.bundle_assets))

    def test_layout_list_may_omit_possess_and_only_reference_thumbnail_bundle(self) -> None:
        archive = self.root / "bodypaint-layout.zipmod"
        maker = (
            "3\n0\nAssets/Illusion/assetbundle/chara/list/characustom/00/bodypaint_layout_00.bytes\n"
            "ID,Kind,Name,PosX,PosY,Rot,Scale,CenterX,MoveX,CenterY,MoveY,CenterScale,AddScale,ThumbAB,ThumbTex\n"
            "70000,0,Chest,.3435,-.365,0,-5.5,.3435,.085,-.365,.105,-5.5,4.5,"
            "chara/thumb/bodypaint_layout_00.unity3d,bodypaint_layout_00\n"
        ).encode("utf-8")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("manifest.xml", "<manifest><guid>example.bodypaint-layout</guid></manifest>")
            output.writestr("abdata/list/characustom/test/bodypaint-layout.csv", maker)
        item = self.index.inspect_archive(archive)
        self.assertEqual(("3", 70000), (item.maker_entries[0].category, item.maker_entries[0].list_id))
        self.assertTrue(any(row.asset_name == "bodypaint_layout_00" for row in item.bundle_assets))

    def test_whitespace_only_trailing_csv_record_is_ignored(self) -> None:
        archive = self.root / "trailing-space.zipmod"
        maker = (
            "108\n0\n0\n"
            "ID,Kind,Possess,Name,MainAB,MainData\n"
            "15033,1,1,Pants,chara/pants.unity3d,Pants\n"
            " \n"
            " ,  ,\t, , , \n"
            "15034,1,1,Pants 2,chara/pants-2.unity3d,Pants2\n"
        ).encode("utf-8")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("manifest.xml", "<manifest><guid>example.trailing-space</guid></manifest>")
            output.writestr("abdata/list/characustom/Pants.csv", maker)
        item = self.index.inspect_archive(archive)
        self.assertEqual({15033, 15034}, {row.list_id for row in item.maker_entries})

    def test_empty_default_coordinate_list_may_omit_name(self) -> None:
        archive = self.root / "default-coordinate.zipmod"
        maker = (
            "4\n0\nAssets/Illusion/assetbundle/chara/list/characustom/00/cha_default_cos_f_00.bytes\n"
            "ID,Kind,Possess,MainManifest,MainAB,DefCoorde01,DefCoorde02\n"
        ).encode("utf-8")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("manifest.xml", "<manifest><guid>example.default-coordinate</guid></manifest>")
            output.writestr("abdata/list/characustom/default-coordinate.csv", maker)
        item = self.index.inspect_archive(archive)
        self.assertEqual((), item.maker_entries)

    def test_gb18030_maker_list_is_not_misdecoded_as_bomless_utf16(self) -> None:
        archive = self.root / "gb18030-list.zipmod"
        maker = (
            "111\n0\nAssets/Illusion/assetbundle/chara/list/characustom/00/co_socks_00.bytes\n"
            "ID,Kind,Possess,Name,MainManifest,MainAB,MainData,ThumbAB,ThumbTex\n"
            "7788,2,1,未标题,abdata,chara/socks.unity3d,socks,chara/thumb/socks.unity3d,缩略图\n"
        ).encode("gb18030")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("manifest.xml", "<manifest><guid>example.gb18030</guid></manifest>")
            output.writestr("abdata/list/characustom/socks.csv", maker)
        item = self.index.inspect_archive(archive)
        self.assertEqual(("111", 7788), (item.maker_entries[0].category, item.maker_entries[0].list_id))
        self.assertTrue(any(row.asset_name == "缩略图" for row in item.bundle_assets))

    def test_duplicate_headers_are_paired_by_position(self) -> None:
        archive = self.root / "duplicate-headers.zipmod"
        make_csv_only_zipmod(
            archive,
            {
                "abdata/list/characustom/duplicate.csv": (
                    "121\n0\n0\n"
                    "ID,Kind,Possess,Name,MainAB,MainData,ThumbAB,ThumbTex,ThumbAB,ThumbTex\n"
                    "1,0,1,Item,main.bundle,main,thumb-1.bundle,thumb-1,thumb-2.bundle,thumb-2\n"
                )
            },
        )

        item = self.index.inspect_archive(archive)
        pairs = {(row.bundle_name, row.asset_name) for row in item.bundle_assets}
        self.assertEqual(
            {("main.bundle", "main"), ("thumb-1.bundle", "thumb-1"), ("thumb-2.bundle", "thumb-2")},
            pairs,
        )

    def test_empty_header_cell_does_not_shift_positional_fields(self) -> None:
        archive = self.root / "empty-header.zipmod"
        make_csv_only_zipmod(
            archive,
            {
                "abdata/list/characustom/empty-header.csv": (
                    "121\n0\n0\n"
                    "ID,Kind,Name,MainAB,MainData,,ThumbAB,ThumbTex\n"
                    "1,0,Item,main.bundle,main,IGNORED,thumb.bundle,thumb\n"
                )
            },
        )

        item = self.index.inspect_archive(archive)
        self.assertEqual(
            {("main.bundle", "main"), ("thumb.bundle", "thumb")},
            {(row.bundle_name, row.asset_name) for row in item.bundle_assets},
        )

    def test_reordered_named_pairs_do_not_use_adjacency(self) -> None:
        archive = self.root / "reordered-fields.zipmod"
        make_csv_only_zipmod(
            archive,
            {
                "abdata/list/characustom/reordered.csv": (
                    "121\n0\n0\n"
                    "ID,Kind,Name,ThumbAB,OverBodyMaskAB,OverBodyMask,ThumbTex\n"
                    "1,0,Item,thumb.bundle,mask.bundle,mask,thumb\n"
                ),
                "abdata/list/characustom/over-body-alias.csv": (
                    "121\n0\n0\n"
                    "ID,Kind,Name,OverBodyMaskAB,OverBody\n"
                    "2,0,Item,mask-alias.bundle,mask-alias\n"
                ),
            },
        )

        item = self.index.inspect_archive(archive)
        self.assertEqual(
            {
                ("reordered.csv", "thumb.bundle", "thumb"),
                ("reordered.csv", "mask.bundle", "mask"),
                ("over-body-alias.csv", "mask-alias.bundle", "mask-alias"),
            },
            {
                (Path(row.source_member).name, row.bundle_name, row.asset_name)
                for row in item.bundle_assets
            },
        )

    def test_authority_line_two_requires_integer_cell_zero(self) -> None:
        archive = self.root / "bad-authority-two.zipmod"
        make_csv_only_zipmod(
            archive,
            {
                "abdata/list/characustom/bad.csv": (
                    "121\nnot-an-int,legacy metadata\n0\n"
                    "ID,Kind,Name,MainAB,MainData\n"
                    "1,0,Item,main.bundle,main\n"
                )
            },
        )
        with self.assertRaisesRegex(IndexingError, "invalid Koikatsu Maker CSV header"):
            self.index.inspect_archive(archive)

    def test_absent_reference_sentinels_never_become_asset_identities(self) -> None:
        archive = self.root / "absent-sentinels.zipmod"
        make_csv_only_zipmod(
            archive,
            {
                "abdata/list/characustom/sentinels.csv": (
                    "121\n0\n0\n"
                    "ID,Kind,Name,MainAB,MainData,ThumbAB,ThumbTex,MysteryAB,MysteryAsset\n"
                    "1,0,Item,main.bundle,0,0,orphan-thumb,-1,orphan-mystery\n"
                    "2,0,Item,null,orphan-main,-1,orphan-thumb,unknown.bundle,-1\n"
                    "3,0,Item,-1,null,thumb.bundle,null,0,orphan-mystery\n"
                )
            },
        )

        item = self.index.inspect_archive(archive)
        self.assertEqual(
            {("main.bundle", ""), ("unknown.bundle", ""), ("thumb.bundle", "")},
            {(row.bundle_name, row.asset_name) for row in item.bundle_assets},
        )
        for row in item.bundle_assets:
            self.assertNotIn(row.bundle_name.casefold(), {"", "0", "null", "-1"})
            self.assertNotIn(row.asset_name.casefold(), {"0", "null", "-1"})

    def test_all_installed_shared_bundle_groups_map_every_asset_field(self) -> None:
        archive = self.root / "shared-bundle-groups.zipmod"
        cases = (
            ("105", "ID,Kind,Name,MainAB,MainData,NormalData", "clothes.bundle", ("main", "normal")),
            ("100", "ID,Kind,Name,MainAB,MainData,ShapeAnime", "head.bundle", ("head", "shape")),
            ("412", "ID,Kind,Name,MainAB,EyelineUpTex,EyelineShadowTex", "eye.bundle", ("up", "shadow")),
            ("400", "ID,Kind,Name,MainAB,NormallMapDetail,LineMask", "detail-a.bundle", ("detail-a", "line-a")),
            ("400", "ID,Kind,Name,MainAB,NormalMapDetail,LineMask", "detail-b.bundle", ("detail-b", "line-b")),
            ("400", "ID,Kind,Name,MainAB,NormalMapDetial,LineMask", "detail-c.bundle", ("detail-c", "line-c")),
            ("300", "ID,Kind,Name,TexAB,TexD,TexC", "tex.bundle", ("diffuse", "color")),
            ("300", "ID,Kind,Name,MainAB,MainData,MainData02", "main02.bundle", ("main-1", "main-2")),
            ("316", "ID,Kind,Name,MainAB,AddTex,GlossTex", "gloss.bundle", ("add", "gloss")),
            ("211", "ID,Kind,Name,MainAB,MainTex,OcclusionMapTex,NormalMapTex", "skin.bundle", ("skin", "occlusion", "normal-map")),
            ("210", "ID,Kind,Name,MainAB,MainData,ShapeAnime,MatData", "face.bundle", ("face", "face-shape", "face-material")),
            ("109", "ID,Kind,Name,MainAB,MainData,abBodyMaskName", "body-mask.bundle", ("garment", "body-mask")),
        )
        members: dict[str, str] = {}
        expected: set[tuple[str, str, str]] = set()
        for index, (category, header, bundle, asset_names) in enumerate(cases, 1):
            member = f"abdata/list/characustom/shared-{index}.csv"
            members[member] = (
                f"{category}\n0\n0\n{header}\n"
                + ",".join((str(index), "0", "Item", bundle, *asset_names))
                + "\n"
            )
            expected.update((Path(member).name, bundle, asset) for asset in asset_names)
        make_csv_only_zipmod(archive, members)

        item = self.index.inspect_archive(archive)
        self.assertEqual(
            expected,
            {
                (Path(row.source_member).name, row.bundle_name, row.asset_name)
                for row in item.bundle_assets
            },
        )

    def test_legacy_main_bundle_texture_fallbacks_and_aliases_are_category_scoped(self) -> None:
        archive = self.root / "legacy-textures.zipmod"
        header = (
            "ID,Kind,Name,MainAB,MainData,MainTex,ColorMaskTex,MainTex02,"
            "ColorMask02Tex,Colormask02Tex,ColorMaskTex02,MainTex03,"
            "ColorMask03Tex,ColorMaskTex03,ThumbAB,ThumbTex"
        )
        asset_names = (
            "main-data", "main-tex", "mask-1", "main-tex-2", "mask-2a", "mask-2b",
            "mask-2c", "main-tex-3", "mask-3a", "mask-3b",
        )
        make_csv_only_zipmod(
            archive,
            {
                "abdata/list/characustom/legacy.csv": (
                    f"240\n0\n0\n{header}\n"
                    + ",".join(("1", "0", "Item", "main.bundle", *asset_names, "thumb.bundle", "thumb"))
                    + "\n"
                ),
                "abdata/list/characustom/not-legacy.csv": (
                    f"999\n0\n0\n{header}\n"
                    + ",".join(("2", "0", "Item", "unknown-main.bundle", *asset_names, "other-thumb.bundle", "other-thumb"))
                    + "\n"
                ),
            },
        )

        item = self.index.inspect_archive(archive)
        by_source = {
            Path(row.source_member).name: {
                (candidate.bundle_name, candidate.asset_name)
                for candidate in item.bundle_assets
                if candidate.source_member == row.source_member
            }
            for row in item.bundle_assets
        }
        self.assertEqual(
            {("main.bundle", asset) for asset in asset_names}
            | {("thumb.bundle", "thumb")},
            by_source["legacy.csv"],
        )
        self.assertEqual(
            {("unknown-main.bundle", "main-data"), ("other-thumb.bundle", "other-thumb")},
            by_source["not-legacy.csv"],
        )

    def test_unknown_asset_schema_is_retained_as_bundle_only(self) -> None:
        archive = self.root / "unknown-schema.zipmod"
        make_csv_only_zipmod(
            archive,
            {
                "abdata/list/characustom/unknown.csv": (
                    "999\n0\n0\n"
                    "ID,Kind,Name,MysteryAB,MysteryAsset\n"
                    "17,0,Item,mystery.bundle,mystery-asset\n"
                )
            },
        )

        item = self.index.inspect_archive(archive)
        self.assertEqual(("999", 17), (item.maker_entries[0].category, item.maker_entries[0].list_id))
        self.assertEqual(
            {("mystery.bundle", "")},
            {(row.bundle_name, row.asset_name) for row in item.bundle_assets},
        )

    def test_invalid_body_id_still_fails_closed(self) -> None:
        archive = self.root / "invalid-row-id.zipmod"
        make_csv_only_zipmod(
            archive,
            {
                "abdata/list/characustom/bad-id.csv": (
                    "121\n0\n0\nID,Kind,Name,MainAB,MainData\n"
                    "not-an-int,0,Item,main.bundle,main\n"
                )
            },
        )
        with self.assertRaisesRegex(IndexingError, "Maker CSV row has no valid ID"):
            self.index.inspect_archive(archive)

    def test_bundle_asset_identities_are_deduplicated_with_sqlite_nocase_rules(self) -> None:
        archive = self.root / "case-duplicate.zipmod"
        maker = (
            "108\n0\n0\n"
            "ID,Kind,Name,MainAB,MainData,ColorMaskAB,ColorMaskTex\n"
            "1,0,Pants,chara/Pants.unity3d,Main,chara/pants.unity3d,main\n"
        ).encode("utf-8")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("manifest.xml", "<manifest><guid>example.case-duplicate</guid></manifest>")
            output.writestr("abdata/list/characustom/Pants.csv", maker)
        self.index.full_reindex(self.root, self.usn)
        rows = self.index.query(guid="example.case-duplicate")
        identities = {
            (row["bundle_name"].lower(), row["asset_name"].lower(), row["source_member"])
            for row in rows[0]["bundle_assets"]
        }
        self.assertEqual(1, len(identities))

    def test_incremental_usn_create_modify_delete(self) -> None:
        first = self.root / "first.zipmod"
        make_zipmod(first, guid="example.first", name="First", list_id=1)
        self.index.sync(self.root, self.usn)

        second = self.root / "second.zip"
        make_zipmod(second, guid="example.second", name="Second", list_id=2)
        self.usn.next_usn = 110
        self.usn.events = (UsnEvent("UPSERT", str(second), second.stat().st_ino),)
        result = self.index.sync(self.root, self.usn)
        self.assertEqual((1, 0, 0), (result.inserted, result.updated, result.deleted))

        make_zipmod(second, guid="example.second.v2", name="Second V2", list_id=3)
        self.usn.next_usn = 120
        self.usn.events = (UsnEvent("UPSERT", str(second), second.stat().st_ino),)
        result = self.index.sync(self.root, self.usn)
        self.assertEqual(1, result.updated)
        self.assertEqual(1, len(self.index.query(guid="example.second.v2")))

        second_frn = second.stat().st_ino
        second.unlink()
        self.usn.next_usn = 130
        self.usn.events = (UsnEvent("DELETE", str(second), second_frn),)
        result = self.index.sync(self.root, self.usn)
        self.assertEqual(1, result.deleted)
        self.assertEqual([], self.index.query(guid="example.second.v2"))

    def test_rollover_requires_explicit_full_reindex(self) -> None:
        self.index.sync(self.root, self.usn)
        self.usn.journal_id = 78
        self.usn.next_usn = 200
        self.usn.lowest = 150
        with self.assertRaisesRegex(FullReindexRequired, "rolled over|recreated"):
            self.index.sync(self.root, self.usn)

    def test_usn_reader_scopes_directory_invalidation_to_indexed_root(self) -> None:
        reason = WindowsUsnJournal.USN_REASON_FILE_DELETE | WindowsUsnJournal.USN_REASON_CLOSE

        unresolved = WindowsUsnJournal._scoped_v2_event(
            str(self.root), None, "deleted-elsewhere", 101, reason,
            WindowsUsnJournal.FILE_ATTRIBUTE_DIRECTORY,
        )
        outside = WindowsUsnJournal._scoped_v2_event(
            str(self.root), str(Path(self.temp.name) / "outside"), "deleted", 102, reason,
            WindowsUsnJournal.FILE_ATTRIBUTE_DIRECTORY,
        )
        inside = WindowsUsnJournal._scoped_v2_event(
            str(self.root), str(self.root), "deleted", 103, reason,
            WindowsUsnJournal.FILE_ATTRIBUTE_DIRECTORY,
        )

        self.assertIsNone(unresolved)
        self.assertIsNone(outside)
        self.assertEqual("REINDEX_REQUIRED", inside.action if inside else None)
        self.assertEqual(str(self.root / "deleted"), inside.path if inside else None)

    def test_sync_ignores_known_outside_root_directory_invalidation(self) -> None:
        self.index.sync(self.root, self.usn)
        self.usn.next_usn = 110
        self.usn.events = (
            UsnEvent(
                "REINDEX_REQUIRED",
                str(Path(self.temp.name) / "outside" / "deleted"),
                104,
                WindowsUsnJournal.USN_REASON_FILE_DELETE,
            ),
        )

        result = self.index.sync(self.root, self.usn)

        self.assertEqual("incremental", result.mode)
        self.assertEqual(110, result.next_usn)

    def test_sync_keeps_unknown_scope_and_in_root_invalidation_fail_closed(self) -> None:
        self.index.sync(self.root, self.usn)
        self.usn.next_usn = 110
        self.usn.events = (UsnEvent("REINDEX_REQUIRED", None, 105),)
        with self.assertRaisesRegex(FullReindexRequired, "unsafe directory/record"):
            self.index.sync(self.root, self.usn)

        self.usn.events = (UsnEvent("REINDEX_REQUIRED", str(self.root / "deleted"), 106),)
        with self.assertRaisesRegex(FullReindexRequired, "unsafe directory/record"):
            self.index.sync(self.root, self.usn)

    def test_query_and_conflict_cover_guid_name_list_bundle_asset(self) -> None:
        archive = self.root / "alpha.zipmod"
        make_zipmod(archive, guid="example.alpha", name="Alpha", list_id=41)
        self.index.sync(self.root, self.usn)
        rows = self.index.query(maker_category=MAKER_CATEGORY, list_id=41)
        self.assertEqual(1, len(rows))
        conflicts = self.index.conflict(
            {
                "guid": "EXAMPLE.ALPHA",
                "mod_name": "alpha",
                "maker_entries": [{"category": MAKER_CATEGORY, "list_id": 41}],
                "bundle_assets": [
                    {"bundle_name": "chara/test.unity3d", "asset_name": "p_cf_body_00"}
                ],
            }
        )
        self.assertEqual({"guid", "mod_name", "list_id", "bundle_asset"}, {item["kind"] for item in conflicts})

    def test_reserve_commit_abort_and_no_overwrite(self) -> None:
        held = self.index.reserve(
            ReservationRequest(
                display_namespace="clothes",
                guid_template="author.clothes.{display:03d}",
                mod_name_template="Clothes {display:03d}",
                list_categories={MAKER_CATEGORY: 2},
            )
        )
        self.assertEqual((1, 2), held.list_ids[MAKER_CATEGORY])
        with self.assertRaises(AllocationConflict):
            self.index.reserve(
                ReservationRequest(
                    display_namespace="other",
                    guid=held.guid,
                    mod_name="Different",
                )
            )
        committed = self.index.commit(held.token)
        self.assertEqual("COMMITTED", committed.state)
        self.assertEqual("COMMITTED", self.index.commit(held.token).state)

        disposable = self.index.reserve(ReservationRequest(guid="temp.guid", mod_name="Temp"))
        self.assertEqual("ABORTED", self.index.abort(disposable.token).state)
        reused = self.index.reserve(ReservationRequest(guid="temp.guid", mod_name="Temp"))
        self.assertEqual("HELD", reused.state)

    def test_begin_immediate_serializes_concurrent_allocations(self) -> None:
        barrier = threading.Barrier(3)
        results = []
        failures = []

        def worker() -> None:
            try:
                local = ZipmodIndex(self.db)
                barrier.wait()
                results.append(local.reserve(ReservationRequest(display_namespace="parallel")))
            except BaseException as exc:  # surfaced in the main test thread
                failures.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join(10)
        self.assertFalse(failures)
        self.assertEqual([1, 2], sorted(item.display_no for item in results))
        self.assertEqual(2, len({item.guid for item in results}))
        self.assertEqual(2, len({item.mod_name for item in results}))

    def test_truncated_maker_csv_fails_closed(self) -> None:
        archive = self.root / "invalid.zipmod"
        manifest = "<manifest><guid>bad.csv</guid><name>Bad CSV</name></manifest>"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as value:
            value.writestr("manifest.xml", manifest)
            value.writestr("abdata/list/characustom/bad.csv", "35\n0\n0\nID,MainAB,MainData\n")
        with self.assertRaisesRegex(IndexingError, "invalid Koikatsu Maker CSV header"):
            self.index.sync(self.root, self.usn)

    def test_missing_root_fails_closed_without_marking_index_complete(self) -> None:
        missing = Path(self.temp.name) / "missing-mods"
        with self.assertRaisesRegex(IndexingError, "not a directory"):
            self.index.full_reindex(missing, self.usn)
        missing.mkdir()
        result = self.index.sync(missing, self.usn)
        self.assertEqual("full", result.mode)
        missing.rmdir()
        with self.assertRaisesRegex(IndexingError, "not a directory"):
            self.index.sync(missing, self.usn)

    def test_identity_scan_does_not_decompress_asset_bundle_payloads(self) -> None:
        archive = self.root / "alpha.zipmod"
        make_zipmod(archive, guid="example.alpha", name="Alpha", list_id=41)
        with mock.patch.object(
            zipfile.ZipFile,
            "testzip",
            side_effect=AssertionError("full archive CRC scan is outside index scope"),
        ):
            metadata = self.index.inspect_archive(archive)
        self.assertEqual("example.alpha", metadata.guid)
        self.assertEqual(41, metadata.maker_entries[0].list_id)

    def test_volume_change_and_cursor_regression_require_full_reindex(self) -> None:
        self.index.sync(self.root, self.usn)

        self.usn.volume_serial = "replacement-volume"
        with self.assertRaisesRegex(FullReindexRequired, "volume changed"):
            self.index.sync(self.root, self.usn)

        self.usn.volume_serial = "test-volume"
        self.usn.next_usn = 99
        with self.assertRaisesRegex(FullReindexRequired, "cursor regressed"):
            self.index.sync(self.root, self.usn)

    def test_duplicate_usn_upserts_are_inspected_and_updated_once(self) -> None:
        archive = self.root / "alpha.zipmod"
        make_zipmod(archive, guid="example.alpha", name="Alpha", list_id=41)
        self.index.sync(self.root, self.usn)

        make_zipmod(archive, guid="example.alpha.v2", name="Alpha V2", list_id=42)
        self.usn.next_usn = 110
        event = UsnEvent("UPSERT", str(archive), archive.stat().st_ino)
        self.usn.events = (event, event, event)
        result = self.index.sync(self.root, self.usn)

        self.assertEqual(3, result.scanned)
        self.assertEqual((0, 1, 0), (result.inserted, result.updated, result.deleted))
        self.assertEqual(1, len(self.index.query(guid="example.alpha.v2")))

    def test_requested_list_id_is_claimed_before_automatic_allocation(self) -> None:
        held = self.index.reserve(
            ReservationRequest(
                requested_list_ids={MAKER_CATEGORY: [900001]},
                list_categories={MAKER_CATEGORY: 1},
                minimum_list_id=900001,
            )
        )
        self.assertEqual((900001, 900002), held.list_ids[MAKER_CATEGORY])

    def test_failed_reservation_rolls_back_every_claim(self) -> None:
        archive = self.root / "alpha.zipmod"
        make_zipmod(archive, guid="example.alpha", name="Alpha", list_id=41)
        self.index.sync(self.root, self.usn)

        request = ReservationRequest(
            requested_display=5,
            guid="example.retry",
            mod_name="Retry",
            requested_list_ids={MAKER_CATEGORY: [41]},
        )
        with self.assertRaisesRegex(AllocationConflict, "already indexed"):
            self.index.reserve(request)

        retry = self.index.reserve(
            ReservationRequest(
                requested_display=5,
                guid="example.retry",
                mod_name="Retry",
                requested_list_ids={MAKER_CATEGORY: [42]},
            )
        )
        self.assertEqual(5, retry.display_no)
        self.assertEqual((42,), retry.list_ids[MAKER_CATEGORY])

    def test_conflict_exclusion_applies_to_matching_list_reservation(self) -> None:
        target = self.root / "future-output"
        held = self.index.reserve(
            ReservationRequest(
                target_path=str(target),
                requested_list_ids={MAKER_CATEGORY: [99]},
            )
        )
        candidate = {
            "maker_entries": [{"category": MAKER_CATEGORY, "list_id": held.list_ids[MAKER_CATEGORY][0]}]
        }
        self.assertEqual([], self.index.conflict(candidate, exclude_path=str(target)))
        self.assertEqual("reservation", self.index.conflict(candidate)[0]["source"])

    def test_stable_guid_owner_reuses_guid_across_successive_builds(self) -> None:
        request = ReservationRequest(
            display_namespace="character:alpha",
            stable_guid_owner="tester:alpha",
            guid_template="example.alpha.{display}",
            mod_name_template="Alpha {display}",
        )
        first = self.index.reserve(request)
        self.index.commit(first.token)
        second = self.index.reserve(request)

        self.assertEqual((1, 2), (first.display_no, second.display_no))
        self.assertEqual("example.alpha.1", first.guid)
        self.assertEqual(first.guid, second.guid)
        self.assertEqual("tester:alpha", second.stable_guid_owner)

        make_zipmod(
            self.root / "installed.zipmod",
            guid=first.guid,
            name="Installed Alpha",
            list_id=700001,
        )
        self.index.sync(self.root, self.usn)
        third = self.index.reserve(request)
        self.assertEqual(3, third.display_no)
        self.assertEqual(first.guid, third.guid)

    def test_aborted_stable_reservation_retains_owner_guid_mapping(self) -> None:
        first = self.index.reserve(
            ReservationRequest(
                stable_guid_owner="tester:retry",
                guid="example.retry.stable",
                mod_name="Retry First",
            )
        )
        self.index.abort(first.token)
        retry = self.index.reserve(
            ReservationRequest(
                stable_guid_owner="TESTER:RETRY",
                guid_template="would.change.{display}",
                mod_name="Retry Second",
            )
        )
        self.assertEqual("example.retry.stable", retry.guid)
        self.assertEqual(
            "stable_guid_owner",
            self.index.conflict({"guid": retry.guid})[0]["source"],
        )
        with self.assertRaisesRegex(ValueError, "control characters"):
            self.index.reserve(
                ReservationRequest(stable_guid_owner="tester\0unsafe", mod_name="Unsafe")
            )

    def test_stable_guid_rejects_different_owner_archive_and_ordinary_claim(self) -> None:
        owner = self.index.reserve(
            ReservationRequest(
                stable_guid_owner="tester:owner-a",
                guid="example.owner-a",
                mod_name="Owner A",
            )
        )
        with self.assertRaisesRegex(AllocationConflict, "already belongs"):
            self.index.reserve(
                ReservationRequest(
                    stable_guid_owner="tester:owner-b",
                    guid=owner.guid,
                    mod_name="Owner B",
                )
            )
        with self.assertRaisesRegex(AllocationConflict, "reserved for stable owner"):
            self.index.reserve(
                ReservationRequest(guid=owner.guid, mod_name="Ordinary Stable Collision")
            )

        ordinary = self.index.reserve(
            ReservationRequest(guid="example.ordinary", mod_name="Ordinary")
        )
        with self.assertRaisesRegex(AllocationConflict, "ordinary reservation"):
            self.index.reserve(
                ReservationRequest(
                    stable_guid_owner="tester:owner-c",
                    guid=ordinary.guid,
                    mod_name="Owner C",
                )
            )

        make_zipmod(
            self.root / "foreign.zipmod",
            guid="example.foreign",
            name="Foreign",
            list_id=700002,
        )
        self.index.sync(self.root, self.usn)
        with self.assertRaisesRegex(AllocationConflict, "already indexed"):
            self.index.reserve(
                ReservationRequest(
                    stable_guid_owner="tester:foreign",
                    guid="example.foreign",
                    mod_name="Foreign Stable",
                )
            )

    def test_failed_reserve_rolls_back_new_stable_owner_registration(self) -> None:
        make_zipmod(
            self.root / "taken-name.zipmod",
            guid="example.other",
            name="Taken Name",
            list_id=700003,
        )
        self.index.sync(self.root, self.usn)
        with self.assertRaisesRegex(AllocationConflict, "mod name already indexed"):
            self.index.reserve(
                ReservationRequest(
                    stable_guid_owner="tester:rolled-back",
                    guid="example.reusable-after-rollback",
                    mod_name="Taken Name",
                )
            )
        claimed = self.index.reserve(
            ReservationRequest(
                stable_guid_owner="tester:new-owner",
                guid="example.reusable-after-rollback",
                mod_name="Available Name",
            )
        )
        self.assertEqual("tester:new-owner", claimed.stable_guid_owner)

    def test_begin_immediate_serializes_concurrent_stable_guid_registration(self) -> None:
        barrier = threading.Barrier(3)
        results = []
        failures = []

        def worker() -> None:
            try:
                local = ZipmodIndex(self.db)
                barrier.wait()
                results.append(
                    local.reserve(
                        ReservationRequest(
                            display_namespace="character:parallel-stable",
                            stable_guid_owner="tester:parallel-stable",
                            guid_template="example.parallel.{display}",
                            mod_name_template="Parallel Stable {display}",
                        )
                    )
                )
            except BaseException as exc:
                failures.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join(10)

        self.assertFalse(failures)
        self.assertEqual([1, 2], sorted(item.display_no for item in results))
        self.assertEqual(1, len({item.guid for item in results}))


if __name__ == "__main__":
    unittest.main()
