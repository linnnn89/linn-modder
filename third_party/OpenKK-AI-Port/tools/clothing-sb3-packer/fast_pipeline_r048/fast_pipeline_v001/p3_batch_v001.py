from __future__ import annotations

import json
import os
import shutil
import uuid
from pathlib import Path
from typing import Any, Iterable

from .p3_legacy_compat_v001 import LEGACY_SCHEMAS, normalize_legacy_v2_cf_j_root_job
from .util import atomic_json_new, json_bytes, read_json, run_process_bounded, sha256_bytes, sha256_file


TOOLCHAIN = Path(r"tools/clothing-sb3-packer/deps/KKCharaP3FbxExporterV004").resolve()
V001_TOOLCHAIN = Path(r"tools/clothing-sb3-packer/deps/KKCharaP3FbxExporterV001").resolve()
V001_MANIFEST = V001_TOOLCHAIN / "tool-manifest.v1.json"
V001_MANIFEST_PIN = "D38756ABAC8442AF556787E07DC5F694969A6FAB74B26D4C7D72A0864038764A"
V001_EXPORTER = V001_TOOLCHAIN / "export_p3_fbx.py"
V001_EXPORTER_PIN = "55138105A7C75BE2871DD14B57519A8214193AE5170F9B00E8C7E8A33ACC1244"
P3_BATCH_MODULE = Path(__file__).resolve()
BLENDER_ENTRY = Path(__file__).resolve().parents[1] / "blender_batch_entry_v001.py"
LEGACY_COMPAT_MODULE = Path(__file__).resolve().with_name("p3_legacy_compat_v001.py")
EVIDENCE_REUSE_MODULE = Path(__file__).resolve().with_name("p3_evidence_reuse_v001.py")
NATIVE_HASH_MODULE = Path(__file__).resolve().with_name("native_sha256_v001.py")
CACHE_SCHEMA = "kkchara.fast-pipeline.p3-content-cache.v2"
CACHE_STATUS = "PASS_FAST_PIPELINE_P3_CONTENT_CACHE_V002"
CACHE_OBJECT_SCHEMA = "kkchara.fast-pipeline.p3-cache-object-manifest.v2"
CACHE_PLAN_SCHEMA = "kkchara.fast-pipeline.p3-cache-build-plan.v2"

# The resident Blender entry imports these modules directly or transitively. Both
# R005 and its R006 axis-neutral wrapper are pinned because R006 explicitly keeps
# CLOTHES/ACCESSORY_CLOTHES on the R005 behavior while changing LOCAL_ROOT routes.
PRODUCER_FILES = (
    "export_p3_fbx_v004.py",
    "export_p3_fbx_v004_r002.py",
    "export_p3_fbx_v004_r003.py",
    "export_p3_fbx_v004_r006.py",
    "p3_fbx_v004_contract.py",
    "p3_fbx_v004_contract_r003.py",
    "p3_fbx_v004_contract_r004.py",
    "p3_fbx_v004_contract_r005.py",
    "p3_fbx_v004_contract_r006.py",
    "run_p3_fbx_export_r002.py",
    "run_p3_fbx_export_r003.py",
    "run_p3_fbx_export_r005.py",
    "run_p3_fbx_export_r006.py",
    "p3-fbx-export-job.schema.v4.r003.json",
)
RELEASE_PINS = {
    "release-manifest-v005.json": "392ECE4960918DB71055AD12DA19347FABC0FFB65D48FE5F3EFFE7AF13D2170A",
    "release-attestation-v005.json": "D3BCD078B9D5689501C9CB0F3BACDD44162AFC0D5ECF2C8603C84DE32B4DB42C",
    "release-manifest-v006.json": "DE2587DD49044B957BA74EC72DA524E517B13F227311CCBD0D1F3C4790786F60",
    "release-attestation-v006.json": "F46B7723C833F68018E4FD184403711AFD14DF65363A6C341EF5775A99B83A32",
}
CONSTRUCTION_RELEASE_ROLES = {
    "runner", "blenderExporter", "contractModule", "immutableR003JobSchema",
    "immutableR005Runner", "immutableR005Contract", "immutableR003BlenderExporter",
}


def _same_path(left: str | Path, right: str | Path) -> bool:
    return str(Path(left).resolve()).casefold() == str(Path(right).resolve()).casefold()


def _pin(
    path: str | Path, expected: str, label: str, hash_cache: dict[Path, str] | None = None,
) -> dict[str, str]:
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise ValueError(f"Pinned {label} is missing or changed: {resolved}")
    digest = hash_cache.get(resolved) if hash_cache is not None else None
    if digest is None:
        digest = sha256_file(resolved)
        if hash_cache is not None:
            hash_cache[resolved] = digest
    if digest != str(expected).upper():
        raise ValueError(f"Pinned {label} is missing or changed: {resolved}")
    return {"path": str(resolved), "sha256": str(expected).upper()}


def _producer_closure(document: dict[str, Any]) -> dict[str, Any]:
    files = {
        P3_BATCH_MODULE.name: sha256_file(P3_BATCH_MODULE),
        BLENDER_ENTRY.name: sha256_file(BLENDER_ENTRY),
        LEGACY_COMPAT_MODULE.name: sha256_file(LEGACY_COMPAT_MODULE),
        EVIDENCE_REUSE_MODULE.name: sha256_file(EVIDENCE_REUSE_MODULE),
        NATIVE_HASH_MODULE.name: sha256_file(NATIVE_HASH_MODULE),
    }
    for name in PRODUCER_FILES:
        path = TOOLCHAIN / name
        if not path.is_file():
            raise FileNotFoundError(f"Pinned P3 producer file is missing: {path}")
        files[name] = sha256_file(path)

    releases: dict[str, dict[str, str]] = {}
    for name, expected in RELEASE_PINS.items():
        releases[name] = _pin(TOOLCHAIN / name, expected, f"P3 {name}")
    releases["v001-tool-manifest"] = _pin(
        V001_MANIFEST, V001_MANIFEST_PIN, "P3 V001 accepted general-builder manifest",
    )

    v001_manifest = read_json(V001_MANIFEST)
    if (
        v001_manifest.get("tool") != "KKCharaP3FbxExporterV001"
        or v001_manifest.get("status") != "ACCEPTED_GENERAL_BUILDER"
        or not _same_path(str(v001_manifest.get("root", "")), V001_TOOLCHAIN)
    ):
        raise ValueError("P3 V001 accepted general-builder manifest closure failed")
    v001_rows: list[dict[str, str]] = []
    for row in v001_manifest.get("files", []):
        if not isinstance(row, dict) or not row.get("role") or not row.get("path") or not row.get("sha256"):
            raise ValueError("Malformed P3 V001 accepted-builder manifest row")
        path = (V001_TOOLCHAIN / str(row["path"])).resolve()
        pin = _pin(path, str(row["sha256"]), f"P3 V001 {row['role']}")
        v001_rows.append({"role": "v001:" + str(row["role"]), **pin})
    if sha256_file(V001_EXPORTER) != V001_EXPORTER_PIN:
        raise ValueError("P3 V001 accepted exporter pin changed")

    manifest = read_json(TOOLCHAIN / "release-manifest-v006.json")
    attestation = read_json(TOOLCHAIN / "release-attestation-v006.json")
    if (
        manifest.get("release") != "R006"
        or manifest.get("status") != "READY_P3_FBX_EXPORTER_V004_R006"
        or manifest.get("productionAuthority") is not True
        or attestation.get("release") != "R006"
        or attestation.get("status") != "PASS_P3_FBX_EXPORTER_V004_R006_RELEASE_ATTESTATION"
        or str(attestation.get("releaseManifestSha256", "")).upper() != RELEASE_PINS["release-manifest-v006.json"]
    ):
        raise ValueError("P3 R006 release manifest/attestation closure is not READY")

    blender = Path(document["tools"]["blenderExe"]).resolve()
    blender_hash = sha256_file(blender)
    blender_rows = [
        row for row in manifest.get("dependencies", [])
        if isinstance(row, dict) and row.get("role") == "blender"
    ]
    if len(blender_rows) != 1:
        raise ValueError("P3 R006 release does not contain exactly one Blender dependency pin")
    blender_row = blender_rows[0]
    if not _same_path(blender, str(blender_row.get("path", ""))) or blender_hash != str(blender_row.get("sha256", "")).upper():
        raise ValueError("Configured Blender does not equal the P3 R006 release dependency")

    # Verify every executable producer/dependency row under the exporter root.
    # Regression evidence outside that root is release qualification evidence,
    # not a construction dependency.
    release_rows: list[dict[str, str]] = []
    for row in list(manifest.get("files", [])) + list(manifest.get("dependencies", [])):
        if not isinstance(row, dict) or not row.get("path") or not row.get("sha256"):
            raise ValueError("Malformed P3 R006 release file pin")
        if row.get("role") not in CONSTRUCTION_RELEASE_ROLES:
            continue
        path = Path(str(row["path"])).resolve()
        try:
            path.relative_to(TOOLCHAIN)
        except ValueError:
            continue
        pin = _pin(path, str(row["sha256"]), f"P3 release row {row.get('role')}")
        release_rows.append({"role": str(row.get("role", "")), **pin})

    return {
        "release": "R006_OVER_R005_UNCHANGED_CLOTHING",
        "toolchain": str(TOOLCHAIN),
        "entry": {"path": str(BLENDER_ENTRY), "sha256": files[BLENDER_ENTRY.name]},
        "files": files,
        "releases": releases,
        "releaseRows": sorted(release_rows + v001_rows, key=lambda row: (row["role"], row["path"].casefold())),
        "blender": {"path": str(blender), "sha256": blender_hash},
    }


def _source_objects(seed_slot: dict[str, Any]) -> list[str]:
    objects: list[str] = []
    renderers = seed_slot.get("renderers")
    if isinstance(renderers, list):
        for renderer in renderers:
            if not isinstance(renderer, dict) or not isinstance(renderer.get("sourceObjects"), list):
                raise ValueError(f"P3 seed slot has malformed renderer sourceObjects: {seed_slot.get('id')}")
            objects.extend(str(value) for value in renderer["sourceObjects"])
    elif isinstance(seed_slot.get("sourceObjects"), list):
        objects.extend(str(value) for value in seed_slot["sourceObjects"])
    if not objects or len(objects) != len(set(objects)):
        raise ValueError(f"P3 seed slot sourceObjects are empty or duplicated: {seed_slot.get('id')}")
    return objects


def _seed_source(
    seed: dict[str, Any], seed_slot: dict[str, Any], hash_cache: dict[Path, str],
) -> tuple[dict[str, str], dict[str, Any] | None]:
    authority_row: dict[str, Any] | None = None
    authority_id = seed_slot.get("sourceAuthorityId")
    if authority_id is not None:
        matches = [
            row for row in seed.get("sourceAuthorities", [])
            if isinstance(row, dict) and row.get("id") == authority_id
        ]
        if len(matches) != 1:
            raise ValueError(f"P3 seed slot sourceAuthorityId is unresolved: {authority_id}")
        authority_row = matches[0]
        path = authority_row.get("sourceBlend")
        digest = authority_row.get("sourceSha256")
    else:
        path = seed.get("sourceBlend")
        digest = seed.get("sourceSha256")
    if not isinstance(path, str) or not isinstance(digest, str):
        raise ValueError(f"P3 seed has no exact source Blend pin for slot {seed_slot.get('id')}")
    pin = _pin(path, digest, f"P3 seed source Blend {seed_slot.get('id')}", hash_cache)
    return pin, authority_row


def _iter_objects(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _iter_objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from _iter_objects(child)


def _authority_contains_source_pin(authority: dict[str, Any], source: dict[str, str]) -> bool:
    for row in _iter_objects(authority):
        path = row.get("path")
        digest = row.get("sha256")
        if isinstance(path, str) and isinstance(digest, str):
            if _same_path(path, source["path"]) and digest.upper() == source["sha256"]:
                return True
        path = row.get("sourceBlend")
        digest = row.get("sourceSha256")
        if isinstance(path, str) and isinstance(digest, str):
            if _same_path(path, source["path"]) and digest.upper() == source["sha256"]:
                return True
    return False


def _require_route_compatibility(
    public_route: str, seed_route: str, seed_root_mode: str, slot_id: str,
) -> None:
    if public_route == "LOCAL_ROOT_ACCESSORY":
        if seed_root_mode != "LOCAL_ROOT":
            raise ValueError(
                f"LOCAL_ROOT_ACCESSORY must consume a LOCAL_ROOT P3 seed slot: {slot_id}"
            )
        return
    if public_route == "ACCESSORY_CLOTHES":
        if seed_route != "ACCESSORY_CLOTHES":
            raise ValueError(
                f"ACCESSORY_CLOTHES must consume an ACCESSORY_CLOTHES P3 seed slot: {slot_id}"
            )
        return
    if public_route == "CLOTHING":
        if seed_root_mode == "LOCAL_ROOT" or seed_route == "ACCESSORY_CLOTHES":
            raise ValueError(
                f"CLOTHING cannot consume LOCAL_ROOT or ACCESSORY_CLOTHES P3 authority: {slot_id}"
            )
        return
    raise ValueError(f"Unsupported fast-pipeline P3 route: {public_route}")


def _verify_public_slot(
    slot: dict[str, Any], seed_path: Path, seed: dict[str, Any], seed_slot: dict[str, Any],
    hash_cache: dict[Path, str],
) -> dict[str, Any]:
    public = slot["p3Authority"]
    seed_pin = _pin(public["jobSeed"]["path"], public["jobSeed"]["sha256"], "P3 job seed", hash_cache)
    if not _same_path(seed_pin["path"], seed_path):
        raise ValueError(f"Public P3 jobSeed does not equal the selected seed: {slot['id']}")

    source, seed_authority_row = _seed_source(seed, seed_slot, hash_cache)
    public_source = _pin(
        public["sourceBlend"]["path"], public["sourceBlend"]["sha256"], "public P3 source Blend", hash_cache,
    )
    if public_source != source:
        raise ValueError(f"Public sourceBlend does not equality-close the P3 seed: {slot['id']}")

    authority_pin = _pin(
        public["sourceAuthority"]["path"], public["sourceAuthority"]["sha256"], "public P3 source authority", hash_cache,
    )
    authority_document = read_json(Path(authority_pin["path"]))
    seed_acceptance = seed_authority_row.get("p3Acceptance") if seed_authority_row else None
    if isinstance(seed_acceptance, dict):
        if (
            not _same_path(authority_pin["path"], str(seed_acceptance.get("path", "")))
            or authority_pin["sha256"] != str(seed_acceptance.get("sha256", "")).upper()
        ):
            raise ValueError(f"Public sourceAuthority does not equal the seed p3Acceptance: {slot['id']}")
    else:
        scope = authority_document.get("scope")
        if not isinstance(scope, list) or str(public["slotId"]) not in {str(value) for value in scope}:
            raise ValueError(f"Standalone public sourceAuthority does not scope the selected seed slot: {slot['id']}")
        if not _authority_contains_source_pin(authority_document, source):
            raise ValueError(f"Standalone public sourceAuthority does not close the seed source Blend: {slot['id']}")

    actual_objects = _source_objects(seed_slot)
    if list(public["objects"]) != actual_objects:
        raise ValueError(f"Public objects do not equality-close seed sourceObjects: {slot['id']}")
    _require_route_compatibility(
        str(slot["route"]), str(seed_slot.get("route", "")),
        str(seed_slot.get("rootMode", "")), str(slot["id"]),
    )

    return {
        "fastSlot": str(slot["id"]),
        "authoritySlot": str(public["slotId"]),
        "route": str(slot["route"]),
        "seedRoute": str(seed_slot.get("route", "")),
        "seedRootMode": str(seed_slot.get("rootMode", "")),
        "sourceBlend": source,
        "sourceAuthority": authority_pin,
        "objects": actual_objects,
        "axisContract": slot.get("axisContract"),
        "states": {
            name: {
                "rootName": slot["states"][name]["rootName"],
                "rigAuthority": slot["states"][name]["rigAuthority"],
            }
            for name in ("normal", "half")
        },
    }


def _member_ids(group: dict[str, Any]) -> list[str] | None:
    members = group.get("slots") or group.get("slotIds") or group.get("members")
    if members is None and "normalSlotId" in group and "halfOffSlotId" in group:
        members = [group["normalSlotId"], group["halfOffSlotId"]]
    if not isinstance(members, list):
        return None
    result: list[str] = []
    for member in members:
        if isinstance(member, dict):
            value = member.get("slot") or member.get("slotId") or member.get("id")
        else:
            value = member
        if value is None:
            return None
        result.append(str(value))
    return result


def _clone_seed(seed: Path, output_root: Path, slot_ids: set[str]) -> dict[str, Any]:
    document = read_json(seed)
    slots = document.get("slots")
    if not isinstance(slots, list):
        raise ValueError(f"P3 seed has no slots array: {seed}")
    selected = [row for row in slots if isinstance(row, dict) and str(row.get("id")) in slot_ids]
    if {str(row.get("id")) for row in selected} != slot_ids:
        raise ValueError(f"P3 seed does not contain every requested slot: {seed} {sorted(slot_ids)}")
    document["slots"] = selected
    document["outputRoot"] = str(output_root.resolve())

    groups = document.get("stateGroups")
    if isinstance(groups, list):
        kept = []
        for group in groups:
            if not isinstance(group, dict):
                continue
            members = _member_ids(group)
            if members is None:
                raise ValueError(f"Malformed P3 state group in {seed}")
            selected_members = set(members).intersection(slot_ids)
            if selected_members and set(members) != selected_members:
                raise ValueError(f"P3 batch selection would split state-group closure: {members}")
            if selected_members:
                kept.append(group)
        document["stateGroups"] = kept
        referenced = {str(row.get("stateGroupId")) for row in selected if row.get("stateGroupId")}
        available = {str(row.get("id")) for row in kept}
        if referenced - available:
            raise ValueError(f"P3 batch selection would break state-group closure: {sorted(referenced - available)}")
    return document


def _producer_mode(selected_contract: dict[str, Any]) -> str:
    schema = selected_contract.get("schema")
    if schema == "kkchara.p3-fbx-export-job.v4":
        return "UNIFIED_R006_V4"
    if schema in LEGACY_SCHEMAS:
        # Normalization is also the fail-before-Blender LOCAL_ROOT/shape gate.
        normalize_legacy_v2_cf_j_root_job(selected_contract)
        return "ACCEPTED_V001_CF_J_ROOT_COMPAT"
    raise ValueError(f"unsupported P3 seed schema: {schema!r}")


def _group_spec(
    document: dict[str, Any], slots: list[dict[str, Any]], producer: dict[str, Any],
) -> dict[str, Any]:
    first = slots[0]["p3Authority"]["jobSeed"]
    seed_path = Path(first["path"]).resolve()
    hash_cache: dict[Path, str] = {}
    seed_pin = _pin(seed_path, first["sha256"], "P3 group job seed", hash_cache)
    for slot in slots[1:]:
        pin = slot["p3Authority"]["jobSeed"]
        if not _same_path(seed_path, pin["path"]) or str(pin["sha256"]).upper() != seed_pin["sha256"]:
            raise ValueError("P3 cache group mixed non-equal job seed pins")

    seed = read_json(seed_path)
    seed_slots = {
        str(row.get("id")): row for row in seed.get("slots", []) if isinstance(row, dict) and row.get("id") is not None
    }
    public_rows: list[dict[str, Any]] = []
    authority_ids: set[str] = set()
    for slot in sorted(slots, key=lambda row: str(row["id"]).casefold()):
        authority_id = str(slot["p3Authority"]["slotId"])
        if authority_id in authority_ids or authority_id not in seed_slots:
            raise ValueError(f"P3 authority slot is duplicate or absent from seed: {authority_id}")
        authority_ids.add(authority_id)
        public_rows.append(_verify_public_slot(slot, seed_path, seed, seed_slots[authority_id], hash_cache))

    # Exercise state-group closure while constructing the key, before a cache
    # lookup can claim a hit for a selection the producer could not build.
    selected_contract = _clone_seed(seed_path, Path(document["paths"]["cacheRoot"]) / "__KEY_ONLY__", authority_ids)
    producer_mode = _producer_mode(selected_contract)
    selected_contract.pop("outputRoot", None)
    inputs = {
        "schema": CACHE_SCHEMA,
        "jobSeed": seed_pin,
        "selectedSeedContractSha256": sha256_bytes(json_bytes(selected_contract)),
        "selectedAuthoritySlots": sorted(authority_ids),
        "sourceSchema": seed.get("schema"),
        "producerMode": producer_mode,
        "publicSlots": public_rows,
        "producer": producer,
    }
    key = sha256_bytes(json_bytes(inputs))
    cache_root = Path(document["paths"]["cacheRoot"]).resolve() / "p3-v001"
    return {
        "key": key,
        "inputs": inputs,
        "cacheRoot": str(cache_root),
        "entryRoot": str(cache_root / "entries" / key[:2] / key),
        "seedPath": str(seed_path),
        "seedSha256": seed_pin["sha256"],
        "fastSlots": [row["fastSlot"] for row in public_rows],
        "authoritySlots": sorted(authority_ids),
        "slotMap": {row["fastSlot"]: row["authoritySlot"] for row in public_rows},
    }


def _required_groups(
    document: dict[str, Any], include_slots: set[str] | None = None,
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    all_required: set[str] = set()
    for slot in document["slots"]:
        authority = slot["p3Authority"]
        if authority["status"] != "REQUIRES_BATCH_EXPORT":
            continue
        fast_id = str(slot["id"])
        all_required.add(fast_id)
        seed = authority["jobSeed"]
        grouped.setdefault((str(Path(seed["path"]).resolve()).casefold(), str(seed["sha256"]).upper()), []).append(slot)
    if include_slots is not None and not include_slots.issubset(all_required):
        raise ValueError(f"Unknown P3 batch include slots: {sorted(include_slots - all_required)}")

    producer = _producer_closure(document) if grouped else {}
    result: list[dict[str, Any]] = []
    for group_slots in grouped.values():
        group_fast = {str(row["id"]) for row in group_slots}
        if include_slots is not None:
            selected = group_fast.intersection(include_slots)
            if not selected:
                continue
            if selected != group_fast:
                raise ValueError(f"P3 cache selection split a seed/slot group: {sorted(group_fast)}")
        result.append(_group_spec(document, group_slots, producer))
    return sorted(result, key=lambda row: row["key"])


def _object_files(root: Path, *, exclude_manifest: bool) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*"), key=lambda value: value.as_posix().casefold()):
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError(f"P3 cache object contains a non-file entry: {path}")
        relative = path.relative_to(root).as_posix()
        if exclude_manifest and relative == "object-manifest.json":
            continue
        rows.append({"path": relative, "sha256": sha256_file(path), "bytes": path.stat().st_size})
    return rows


def _validate_object_manifest(object_root: Path, manifest_path: Path, expected_sha: str) -> dict[str, Any]:
    if not _same_path(manifest_path.parent, object_root) or sha256_file(manifest_path) != expected_sha:
        raise ValueError("P3 cache object manifest pin failed")
    manifest = read_json(manifest_path)
    if manifest.get("schema") != CACHE_OBJECT_SCHEMA or manifest.get("status") != CACHE_STATUS:
        raise ValueError("P3 cache object manifest status failed")
    expected = manifest.get("files")
    if not isinstance(expected, list) or expected != _object_files(object_root, exclude_manifest=True):
        raise ValueError("P3 cache object file closure changed")
    return manifest


def _validate_job_result(spec: dict[str, Any], job_result: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    object_root = Path(str(job_result.get("job", ""))).resolve().parent
    cache_objects = Path(spec["cacheRoot"]).resolve() / "objects" / spec["key"][:2]
    try:
        object_root.relative_to(cache_objects)
    except ValueError as exc:
        raise ValueError("P3 cache job is outside its persistent object store") from exc
    if not (
        object_root.name.startswith(spec["key"] + "-")
        or object_root.name.startswith(spec["key"][:16] + "-")
    ):
        raise ValueError("P3 cache object name is not derived from its key")

    job_path = object_root / "job.json"
    if not _same_path(job_result.get("job", ""), job_path):
        raise ValueError("P3 cache job result points to a different job")
    job_hash = sha256_file(job_path)
    output_root = object_root / "output"
    expected_job = _clone_seed(Path(spec["seedPath"]), output_root, set(spec["authoritySlots"]))
    if read_json(job_path) != expected_job:
        raise ValueError("P3 cached job does not equal the selected immutable seed contract")

    receipt_path = Path(str(job_result.get("receipt", ""))).resolve()
    try:
        receipt_path.relative_to(output_root)
    except ValueError as exc:
        raise ValueError("P3 cache receipt is outside the persistent output") from exc
    if sha256_file(receipt_path) != str(job_result.get("receiptSha256", "")).upper():
        raise ValueError("P3 cache receipt hash changed")
    receipt = read_json(receipt_path)
    if (
        receipt.get("schema") != "kkchara.p3-p4-fbx-delivery-receipt.v4"
        or receipt.get("status") != "READY_P3_TO_P4_DELIVERY_RECEIPT_V004"
        or receipt.get("p4Allowed") is not True
        or any(receipt.get(field) is not False for field in ("p5Allowed", "packageAllowed", "deployAllowed"))
        or not _same_path(str(receipt.get("job", "")), job_path)
        or str(receipt.get("jobSha256", "")).upper() != job_hash
    ):
        raise ValueError("P3 cached delivery receipt did not close the persistent job")
    tool = receipt.get("tool")
    release = tool.get("release") if isinstance(tool, dict) else None
    has_local_root = any(row.get("seedRootMode") == "LOCAL_ROOT" for row in spec["inputs"]["publicSlots"])
    if release == "V001_CF_J_ROOT_COMPAT":
        normalized_path = object_root / "job-v1-compat.json"
        expected_normalized = normalize_legacy_v2_cf_j_root_job(expected_job)
        if (
            spec["inputs"].get("sourceSchema") not in LEGACY_SCHEMAS
            or spec["inputs"].get("producerMode") != "ACCEPTED_V001_CF_J_ROOT_COMPAT"
            or has_local_root
            or any(
                row.get("seedRootMode") != "CF_J_ROOT"
                or row.get("seedRoute") not in {"CLOTHES", "ACCESSORY_CLOTHES"}
                for row in spec["inputs"]["publicSlots"]
            )
            or receipt.get("runnerMode") != "FAST_SINGLE_BLENDER_BATCH_ACCEPTED_V001_CF_J_ROOT_COMPAT_V001"
            or not _same_path(str(tool.get("releaseManifest", "")), V001_MANIFEST)
            or str(tool.get("releaseManifestSha256", "")).upper() != V001_MANIFEST_PIN
            or not _same_path(str(tool.get("exporter", "")), V001_EXPORTER)
            or str(tool.get("exporterSha256", "")).upper() != V001_EXPORTER_PIN
            or tool.get("acceptedBuilderStatus") != "ACCEPTED_GENERAL_BUILDER"
            or tool.get("compatibilityMode") != "ACCEPTED_V001_CF_J_ROOT_COMPAT_V001"
            or tool.get("releaseRegression") is not False
            or not normalized_path.is_file()
            or read_json(normalized_path) != expected_normalized
            or sha256_file(normalized_path) != str(receipt.get("normalizedJobSha256", "")).upper()
            or not isinstance(receipt.get("checks"), dict)
            or receipt["checks"].get("localRootCompatibilityRouteForbidden") is not True
            or receipt["checks"].get("singleBlenderProcess") is not True
        ):
            raise ValueError("P3 V001 CF_J_ROOT compatibility receipt closure failed")
    elif release in {"R005", "R006"}:
        release_manifest = Path(str(tool.get("releaseManifest", ""))).resolve()
        release_manifest_name = f"release-manifest-v00{5 if release == 'R005' else 6}.json"
        if (
            not _same_path(release_manifest, TOOLCHAIN / release_manifest_name)
            or str(tool.get("releaseManifestSha256", "")).upper() != RELEASE_PINS[release_manifest_name]
            or tool.get("releaseRegression") is not False
        ):
            raise ValueError("P3 cached delivery receipt producer manifest closure failed")
    else:
        raise ValueError("P3 cached delivery receipt omitted its accepted producer release")
    if has_local_root and (
        release != "R006"
        or receipt.get("runnerMode") not in {
            "EXPLICIT_R006_AXIS_NEUTRAL_LOCAL_ACCESSORY",
            "FAST_SINGLE_BLENDER_BATCH_R006_AXIS_NEUTRAL_LOCAL_ACCESSORY_V001",
        }
        or not isinstance(receipt.get("checks"), dict)
        or receipt["checks"].get("localAccessoryFbxAxisNeutralOrientationValidated") is not True
        or (
            receipt.get("runnerMode") == "FAST_SINGLE_BLENDER_BATCH_R006_AXIS_NEUTRAL_LOCAL_ACCESSORY_V001"
            and receipt["checks"].get("singleBlenderProcess") is not True
        )
    ):
        raise ValueError("LOCAL_ROOT P3 cache receipt is not canonical R006 axis-neutral authority")

    rows = receipt.get("slots")
    if not isinstance(rows, list) or rows != job_result.get("slots"):
        raise ValueError("P3 cache result/receipt slot rows differ")
    by_slot = {str(row.get("slot")): row for row in rows if isinstance(row, dict)}
    if set(by_slot) != set(spec["authoritySlots"]) or len(by_slot) != len(rows):
        raise ValueError("P3 cached receipt slot set differs from the selected seed slots")
    for authority_slot, row in by_slot.items():
        fbx = Path(str(row.get("fbx", ""))).resolve()
        try:
            fbx.relative_to(output_root)
        except ValueError as exc:
            raise ValueError(f"P3 cached FBX escaped its output root: {authority_slot}") from exc
        if sha256_file(fbx) != str(row.get("fbxSha256", "")).upper():
            raise ValueError(f"P3 cached FBX hash changed: {authority_slot}")
        for path_field, hash_field in (
            ("verdict", "verdictSha256"),
            ("skinAuthority", "skinAuthoritySha256"),
            ("materialHandoff", "materialHandoffSha256"),
            ("runtimeParentAuthority", "runtimeParentAuthoritySha256"),
        ):
            value = row.get(path_field)
            digest = row.get(hash_field)
            if value is None and digest is None:
                continue
            path = Path(str(value)).resolve()
            try:
                path.relative_to(output_root)
            except ValueError as exc:
                raise ValueError(f"P3 cached {path_field} escaped its output root: {authority_slot}") from exc
            if sha256_file(path) != str(digest).upper():
                raise ValueError(f"P3 cached {path_field} hash changed: {authority_slot}")

    batch_path = Path(str(receipt.get("batchAuthority", ""))).resolve()
    if sha256_file(batch_path) != str(receipt.get("batchAuthoritySha256", "")).upper():
        raise ValueError("P3 cached batch authority hash changed")
    for row in receipt.get("stateRigAuthorities", []):
        if not isinstance(row, dict) or sha256_file(Path(str(row.get("path", "")))) != str(row.get("sha256", "")).upper():
            raise ValueError("P3 cached state-rig authority hash changed")
    return receipt, by_slot


def _closure_pin(
    *, spec: dict[str, Any], entry_path: Path, entry_sha: str, entry: dict[str, Any],
    receipt: dict[str, Any], job_result: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema": "kkchara.fast-pipeline.p3-cache-closure.v1",
        "status": CACHE_STATUS,
        "cacheKey": spec["key"],
        "cacheEntry": {"path": str(entry_path), "sha256": entry_sha},
        "objectManifest": entry["objectManifest"],
        "producer": spec["inputs"]["producer"],
        "jobSeed": spec["inputs"]["jobSeed"],
        "slotMap": spec["slotMap"],
        "job": {"path": job_result["job"], "sha256": receipt["jobSha256"]},
        "receiptTool": receipt["tool"],
        "deliveryReceipt": {"path": job_result["receipt"], "sha256": job_result["receiptSha256"]},
        "batchAuthority": {"path": receipt["batchAuthority"], "sha256": receipt["batchAuthoritySha256"]},
        "stateRigAuthorities": receipt.get("stateRigAuthorities", []),
        "p4Allowed": True,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }


def _load_cache_entry(spec: dict[str, Any]) -> dict[str, Any] | None:
    entry_root = Path(spec["entryRoot"])
    if not entry_root.exists():
        return None
    entry_path = entry_root / "entry.json"
    if not entry_root.is_dir() or not entry_path.is_file():
        raise RuntimeError(f"Quarantined partial P3 cache pointer: {entry_root}")
    entry = read_json(entry_path)
    if (
        entry.get("schema") != CACHE_SCHEMA
        or entry.get("status") != CACHE_STATUS
        or entry.get("cacheKey") != spec["key"]
        or entry.get("inputs") != spec["inputs"]
    ):
        raise RuntimeError(f"P3 cache pointer closure mismatch: {entry_root}")
    object_manifest = entry.get("objectManifest")
    if not isinstance(object_manifest, dict):
        raise RuntimeError("P3 cache pointer omitted its object manifest")
    manifest_path = Path(str(object_manifest.get("path", ""))).resolve()
    object_root = manifest_path.parent
    manifest = _validate_object_manifest(object_root, manifest_path, str(object_manifest.get("sha256", "")).upper())
    if manifest.get("cacheKey") != spec["key"] or manifest.get("inputs") != spec["inputs"]:
        raise RuntimeError("P3 cache object manifest does not equal its pointer")

    job_result = entry.get("jobResult")
    if not isinstance(job_result, dict):
        raise RuntimeError("P3 cache pointer omitted its persistent job result")
    receipt, by_authority = _validate_job_result(spec, job_result)
    entry_sha = sha256_file(entry_path)
    closure = _closure_pin(
        spec=spec, entry_path=entry_path, entry_sha=entry_sha, entry=entry,
        receipt=receipt, job_result=job_result,
    )
    decorated_job = dict(job_result)
    decorated_job.update({"cacheKey": spec["key"], "p3Closure": closure})
    decorated_rows: dict[str, dict[str, Any]] = {}
    for fast_slot, authority_slot in spec["slotMap"].items():
        row = dict(by_authority[authority_slot])
        row.update(
            {
                "fastSlot": fast_slot,
                "authoritySlot": authority_slot,
                "job": job_result["job"],
                "jobSha256": receipt["jobSha256"],
                "receipt": job_result["receipt"],
                "receiptSha256": job_result["receiptSha256"],
                "batchAuthority": receipt["batchAuthority"],
                "batchAuthoritySha256": receipt["batchAuthoritySha256"],
                "stateRigAuthorities": receipt.get("stateRigAuthorities", []),
            }
        )
        row["p3Closure"] = closure
        decorated_rows[fast_slot] = row
    decorated_job["slots"] = [decorated_rows[fast] for fast in spec["fastSlots"]]
    return {
        "cacheKey": spec["key"],
        "entry": str(entry_path),
        "entrySha256": entry_sha,
        "jobResult": decorated_job,
        "rows": decorated_rows,
        "closure": closure,
    }


def resolve_p3_content_cache(document: dict[str, Any]) -> dict[str, Any]:
    """Resolve complete immutable P3.5 seed/slot groups before scheduling Blender."""
    groups = _required_groups(document)
    hits: dict[str, dict[str, Any]] = {}
    misses: list[str] = []
    for spec in groups:
        cached = _load_cache_entry(spec)
        if cached is None:
            misses.extend(spec["fastSlots"])
            continue
        for fast_slot in spec["fastSlots"]:
            hits[fast_slot] = cached
    cache_root = Path(document["paths"]["cacheRoot"]).resolve() / "p3-v001"
    return {
        "root": str(cache_root),
        "groups": groups,
        "hits": hits,
        "misses": misses,
        "specs": {fast: spec for spec in groups for fast in spec["fastSlots"]},
    }


def prepare_batch_jobs(
    document: dict[str, Any], temp_root: Path, *, include_slots: set[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    del temp_root  # Blender manifest/result/log remain temporary; cache objects do not.
    groups = _required_groups(document, include_slots)
    jobs: list[dict[str, Any]] = []
    slot_to_job: dict[str, str] = {}
    for spec in groups:
        # A concurrent producer may have published the same key after resolve.
        if _load_cache_entry(spec) is not None:
            continue
        objects_parent = Path(spec["cacheRoot"]) / "objects" / spec["key"][:2]
        objects_parent.mkdir(parents=True, exist_ok=True)
        # The entry and object manifest retain the full 256-bit key.  A short
        # directory component keeps Blender's legacy file APIs below MAX_PATH.
        object_root = objects_parent / f"{spec['key'][:16]}-{uuid.uuid4().hex[:12]}"
        object_root.mkdir(parents=False, exist_ok=False)
        try:
            output_root = object_root / "output"
            cloned = _clone_seed(Path(spec["seedPath"]), output_root, set(spec["authoritySlots"]))
            job_path = object_root / "job.json"
            plan_path = object_root / "build-plan.json"
            atomic_json_new(
                plan_path,
                {
                    "schema": CACHE_PLAN_SCHEMA,
                    "cacheKey": spec["key"],
                    "inputs": spec["inputs"],
                    "fastSlots": spec["fastSlots"],
                    "authoritySlots": spec["authoritySlots"],
                    "slotMap": spec["slotMap"],
                    "job": str(job_path),
                    "outputRoot": str(output_root),
                },
            )
            atomic_json_new(job_path, cloned)
        except Exception:
            shutil.rmtree(object_root)
            raise
        jobs.append(
            {
                "path": str(job_path),
                "sha256": sha256_file(job_path),
                "outputRoot": str(output_root),
                "cacheKey": spec["key"],
                "cacheObjectRoot": str(object_root),
                "sourceSchema": spec["inputs"]["sourceSchema"],
                "producerMode": spec["inputs"]["producerMode"],
            }
        )
        for fast_slot in spec["fastSlots"]:
            slot_to_job[fast_slot] = str(job_path)
    return jobs, slot_to_job


def _safe_remove_object(object_root: Path, spec: dict[str, Any]) -> None:
    parent = Path(spec["cacheRoot"]).resolve() / "objects" / spec["key"][:2]
    resolved = object_root.resolve()
    try:
        resolved.relative_to(parent)
    except ValueError as exc:
        raise RuntimeError(f"Refusing to remove a non-cache P3 object: {resolved}") from exc
    if not (
        resolved.name.startswith(spec["key"] + "-")
        or resolved.name.startswith(spec["key"][:16] + "-")
    ):
        raise RuntimeError(f"Refusing to remove an ambiguously named P3 cache object: {resolved}")
    if resolved.exists():
        shutil.rmtree(resolved)


def _publish_pointer(spec: dict[str, Any], job_result: dict[str, Any]) -> dict[str, Any]:
    object_root = Path(job_result["job"]).resolve().parent
    _validate_job_result(spec, job_result)
    manifest_path = object_root / "object-manifest.json"
    manifest = {
        "schema": CACHE_OBJECT_SCHEMA,
        "status": CACHE_STATUS,
        "cacheKey": spec["key"],
        "inputs": spec["inputs"],
        "files": _object_files(object_root, exclude_manifest=True),
    }
    atomic_json_new(manifest_path, manifest)
    manifest_pin = {"path": str(manifest_path), "sha256": sha256_file(manifest_path)}
    entry = {
        "schema": CACHE_SCHEMA,
        "status": CACHE_STATUS,
        "cacheKey": spec["key"],
        "inputs": spec["inputs"],
        "objectManifest": manifest_pin,
        "jobResult": job_result,
    }

    entry_root = Path(spec["entryRoot"])
    entry_root.parent.mkdir(parents=True, exist_ok=True)
    staging = entry_root.parent / ("." + entry_root.name + ".staging-" + uuid.uuid4().hex)
    staging.mkdir(parents=False, exist_ok=False)
    published = False
    try:
        atomic_json_new(staging / "entry.json", entry)
        try:
            os.rename(staging, entry_root)
            published = True
        except OSError:
            if not entry_root.exists():
                raise
    finally:
        if staging.exists():
            shutil.rmtree(staging)

    winner = _load_cache_entry(spec)
    if winner is None:
        raise RuntimeError("P3 cache pointer publication completed without a readable winner")
    if not published:
        winner_root = Path(winner["jobResult"]["job"]).resolve().parent
        if winner_root != object_root:
            _safe_remove_object(object_root, spec)
    return winner


def publish_p3_content_cache(
    *, document: dict[str, Any], blender_result: dict[str, Any], cache_plan: dict[str, Any],
) -> dict[str, Any]:
    """Publish only complete persistent job/output/receipt/evidence cache objects."""
    del document
    expected_specs = {
        spec["key"]: spec for spec in cache_plan["groups"]
        if set(spec["fastSlots"]).intersection(cache_plan["misses"])
    }
    built: dict[str, dict[str, Any]] = {}
    for job_result in blender_result.get("jobs", []):
        job_path = Path(str(job_result.get("job", ""))).resolve()
        plan_path = job_path.parent / "build-plan.json"
        plan = read_json(plan_path)
        key = str(plan.get("cacheKey", ""))
        spec = expected_specs.get(key)
        if spec is None or plan.get("schema") != CACHE_PLAN_SCHEMA or plan.get("inputs") != spec["inputs"]:
            raise RuntimeError(f"Unexpected P3 cache build result: {job_path}")
        if key in built:
            raise RuntimeError(f"Duplicate P3 cache build result: {key}")
        built[key] = job_result

    stored: dict[str, dict[str, Any]] = {}
    for key, spec in expected_specs.items():
        if key in built:
            cached = _publish_pointer(spec, built[key])
        else:
            # The only legitimate no-build case is a concurrent complete winner.
            cached = _load_cache_entry(spec)
            if cached is None:
                raise RuntimeError(f"Blender batch omitted P3 cache group {key}")
        for fast_slot in spec["fastSlots"]:
            stored[fast_slot] = cached
    if set(stored) != set(cache_plan["misses"]):
        raise RuntimeError("Blender batch did not close every P3 content-cache miss")
    return stored


def _record_summary(record: dict[str, Any], fast_slot: str) -> dict[str, Any]:
    row = record["rows"][fast_slot]
    return {
        "fastSlot": fast_slot,
        "authoritySlot": row["authoritySlot"],
        "slot": row["slot"],
        "fbx": row["fbx"],
        "fbxSha256": row["fbxSha256"],
        "cacheKey": record["cacheKey"],
        "cacheEntry": record["entry"],
        "cacheEntrySha256": record["entrySha256"],
        "p3Closure": record["closure"],
    }


def merge_p3_results(
    *, blender_result: dict[str, Any], cache_plan: dict[str, Any], stored: dict[str, Any],
) -> dict[str, Any]:
    records = {**cache_plan["hits"], **stored}
    jobs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for spec in cache_plan["groups"]:
        if not spec["fastSlots"]:
            continue
        record = records.get(spec["fastSlots"][0])
        if record is None or record["cacheKey"] in seen:
            continue
        seen.add(record["cacheKey"])
        job = dict(record["jobResult"])
        job["cacheHit"] = all(fast in cache_plan["hits"] for fast in spec["fastSlots"])
        jobs.append(job)
    if set(records) != {fast for spec in cache_plan["groups"] for fast in spec["fastSlots"]}:
        raise RuntimeError("Merged P3 cache result did not cover every required slot")
    return {
        **blender_result,
        "jobs": jobs,
        "cache": {
            "schema": CACHE_SCHEMA,
            "root": cache_plan["root"],
            "groupCount": len(cache_plan["groups"]),
            "hitCount": len(cache_plan["hits"]),
            "missCount": len(cache_plan["misses"]),
            "hits": {
                fast: _record_summary(record, fast) for fast, record in cache_plan["hits"].items()
            },
            "stored": {
                fast: _record_summary(record, fast) for fast, record in stored.items()
            },
        },
    }


def run_blender_batch(
    *, blender: Path, jobs: list[dict[str, Any]], temp_root: Path, log_path: Path,
    timeout_seconds: float,
) -> dict[str, Any]:
    if not jobs:
        return {"status": "SKIPPED_VALID_P3_5_CACHE_HIT", "processCount": 0, "jobs": []}
    manifest_path = temp_root / "p3-batch-manifest-v001.json"
    result_path = temp_root / "p3-batch-result-v001.json"
    atomic_json_new(
        manifest_path,
        {
            "schema": "kkchara.fast-pipeline.p3-blender-batch.v1",
            "jobs": jobs,
            "result": str(result_path),
            "toolchain": str(TOOLCHAIN),
        },
    )
    command = [
        str(blender), "--background", "--factory-startup", "--python", str(BLENDER_ENTRY),
        "--", "--manifest", str(manifest_path),
    ]
    returncode, raw_output = run_process_bounded(
        command, cwd=blender.parent, timeout_seconds=timeout_seconds,
    )
    output = raw_output.decode("utf-8", errors="replace")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(output, encoding="utf-8")
    if returncode != 0 or output.count("PASS_FAST_PIPELINE_P3_BLENDER_BATCH_V001") != 1:
        raise RuntimeError(f"Single Blender batch failed; see {log_path}")
    if not result_path.is_file():
        raise RuntimeError("Blender PASS marker was emitted without a batch result")
    result = read_json(result_path)
    if result.get("status") != "PASS_FAST_PIPELINE_P3_BLENDER_BATCH_V001":
        raise RuntimeError("Blender batch result status is not PASS")
    result["processCount"] = 1
    result["log"] = str(log_path)
    result["logSha256"] = sha256_file(log_path)
    return result
