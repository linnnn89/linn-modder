from __future__ import annotations

import copy
import json
import os
import re
import shutil
import time
import traceback
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zipmod_index import FullReindexRequired, Reservation, ZipmodIndex

from .contracts import TOOL_ROOT, load_job
from .release_v001 import validate_ready_release
from .deploy_v001 import DEFAULT_BLOCKED, atomic_deploy_new
from .dependency_v001 import validate_dependency_manifest
from .identity_v001 import reserve_identity
from .p3_batch_v001 import (
    merge_p3_results,
    prepare_batch_jobs,
    publish_p3_content_cache,
    resolve_p3_content_cache,
    run_blender_batch,
)
from .package_v001 import build_zipmod
from .sb3_plan_v001 import prepare_resident_sb3, run_resident_sb3
from .slot_reuse_v001 import prepare_slot_construction_slice
from .util import atomic_json_new, require_file, same_volume_temp, sha256_file


FINAL_MARKER = "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_V001"
WORK_PARENT = (TOOL_ROOT / ".w").resolve()
SB3_LEGACY_SAFE_WORK_ROOT_CHARS = 96


def _seconds(start: float) -> float:
    return round(time.perf_counter() - start, 6)


def _safe_filename(value: str) -> str:
    result = re.sub(r'[<>:"/\\|?*\x00-\x1F]+', "_", value).strip(" .")
    return result[:150] or "kkchara-fast-pipeline"


def _failure_path(document: dict[str, Any]) -> Path:
    root = Path(document["paths"]["outputDirectory"]).resolve()
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return root / f"fast-pipeline-failure-{document['_jobSha256'][:10]}-{stamp}-{uuid.uuid4().hex[:8]}.json"


def _retain_failure_diagnostics(temp_root: Path | None, failure_path: Path) -> dict[str, Any] | None:
    """Atomically retain only compact textual diagnostics from a failed attempt."""
    if temp_root is None or not temp_root.is_dir():
        return None
    target = failure_path.with_suffix(".evidence")
    staging = target.parent / ("." + target.name + ".stage-" + uuid.uuid4().hex[:8])
    if target.exists() or staging.exists():
        raise FileExistsError(f"Refusing to overwrite failure diagnostics: {target}")
    copied: list[dict[str, Any]] = []

    def copy_one(source: Path, relative: Path) -> None:
        destination = staging / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            raise FileExistsError(f"Failure diagnostic path collision: {relative}")
        shutil.copy2(source, destination)
        copied.append(
            {
                "path": relative.as_posix(),
                "sha256": sha256_file(destination),
                "bytes": destination.stat().st_size,
            }
        )

    try:
        staging.mkdir(parents=False, exist_ok=False)
        for directory_name in ("reports", "p4-jobs", "unity-jobs", "logs"):
            source_root = temp_root / directory_name
            if not source_root.is_dir():
                continue
            for source in sorted(source_root.rglob("*")):
                if source.is_file():
                    copy_one(source, Path(directory_name) / source.relative_to(source_root))
        # Preserve the P4 terminal reports too; these are outside reports/.
        # Offline diagnostics need them without retaining intermediate bundles.
        p4_root = temp_root / "p4"
        if p4_root.is_dir():
            for source in sorted(p4_root.glob("*/reports/*")):
                if source.is_file() and source.suffix.lower() in {".tsv", ".json", ".txt"}:
                    copy_one(source, Path("p4") / source.relative_to(p4_root))
        script = temp_root / "resident-fast-pipeline-v001.sb3.txt"
        if script.is_file():
            copy_one(script, Path("sb3") / script.name)
        if not copied:
            shutil.rmtree(staging)
            return None
        manifest_path = staging / "failure-diagnostics-manifest-v001.json"
        atomic_json_new(
            manifest_path,
            {
                "schema": "kkchara.fast-pipeline.failure-diagnostics-manifest.v1",
                "status": "CAPTURED_FAST_PIPELINE_FAILURE_DIAGNOSTICS_V001",
                "fileCount": len(copied),
                "files": copied,
            },
        )
        manifest_sha = sha256_file(manifest_path)
        os.rename(staging, target)
        return {
            "root": str(target),
            "manifest": {
                "path": str(target / manifest_path.name),
                "sha256": manifest_sha,
            },
            "fileCount": len(copied),
        }
    except Exception:
        if staging.is_dir():
            shutil.rmtree(staging)
        raise


def _copy_log(source: Path, target: Path) -> dict[str, Any] | None:
    if not source.is_file():
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite retained log: {target}")
    shutil.copy2(source, target)
    return {"path": str(target), "sha256": sha256_file(target), "bytes": target.stat().st_size}


def _retain_evidence(
    *, temp_root: Path, output_directory: Path, publish_stage: Path, asset_stem: str,
    p4_reports: list[Path],
) -> tuple[dict[str, Any], dict[str, str], dict[str, str]]:
    output_directory.mkdir(parents=True, exist_ok=True)
    target = output_directory / (asset_stem + ".evidence")
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite retained evidence: {target}")
    staging = publish_stage / target.name
    mapping_rel: dict[str, str] = {}

    def copy_one(source: Path, relative: Path) -> None:
        source = source.resolve()
        destination = staging / relative
        if destination.exists():
            raise FileExistsError(f"Retained evidence path collision: {relative}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        mapping_rel[str(source).casefold()] = relative.as_posix()

    try:
        staging.mkdir(parents=False, exist_ok=False)
        for directory_name in ("reports", "p4-jobs", "unity-jobs", "logs"):
            source_root = temp_root / directory_name
            if not source_root.is_dir():
                continue
            for source in sorted(source_root.rglob("*")):
                if source.is_file():
                    copy_one(source, Path(directory_name) / source.relative_to(source_root))
        script = temp_root / "resident-fast-pipeline-v001.sb3.txt"
        if script.is_file():
            copy_one(script, Path("sb3") / script.name)
        for source in p4_reports:
            source = source.resolve()
            relative = source.relative_to(temp_root.resolve())
            if str(source).casefold() not in mapping_rel:
                copy_one(source, relative)
        files = [
            {
                "path": path.relative_to(staging).as_posix(),
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
            }
            for path in sorted(staging.rglob("*")) if path.is_file()
        ]
        manifest_path = staging / "evidence-manifest-v001.json"
        atomic_json_new(
            manifest_path,
            {
                "schema": "kkchara.fast-pipeline.retained-evidence-manifest.v1",
                "status": "PASS_FAST_PIPELINE_RETAINED_EVIDENCE_V001",
                "fileCount": len(files),
                "files": files,
            },
        )
    except Exception:
        if staging.is_dir():
            shutil.rmtree(staging)
        raise
    mapping = {
        source: str((target / relative).resolve()) for source, relative in mapping_rel.items()
    }
    staged_mapping = {
        source: str((staging / relative).resolve()) for source, relative in mapping_rel.items()
    }
    manifest = target / "evidence-manifest-v001.json"
    staged_manifest = staging / "evidence-manifest-v001.json"
    return (
        {
            "status": "PASS_FAST_PIPELINE_RETAINED_EVIDENCE_V001",
            "root": str(target.resolve()),
            "manifest": {"path": str(manifest.resolve()), "sha256": sha256_file(staged_manifest)},
            "fileCount": len(files),
        },
        mapping,
        staged_mapping,
    )


def _rewrite_retained_paths(value: Any, mapping: dict[str, str]) -> Any:
    if isinstance(value, dict):
        return {key: _rewrite_retained_paths(item, mapping) for key, item in value.items()}
    if isinstance(value, list):
        return [_rewrite_retained_paths(item, mapping) for item in value]
    if isinstance(value, str):
        return mapping.get(value.casefold(), value)
    return value


def _durable_sb3_result(
    *, result: dict[str, Any], mapping: dict[str, str], document: dict[str, Any], package: dict[str, Any],
) -> dict[str, Any]:
    durable = _rewrite_retained_paths(result, mapping)
    entries = {str(row["entry"]): row for row in package["entries"]}
    thumbnail = result.get("thumbnailBundle")
    if thumbnail is not None:
        matches = [
            row for name, row in entries.items()
            if name.casefold().startswith("abdata/chara/thumb/")
            and row.get("sha256") == thumbnail.get("sha256")
            and int(row.get("bytes", -1)) == int(thumbnail.get("bytes", -2))
        ]
        if len(matches) != 1:
            raise RuntimeError("Packaged Maker thumbnail differs from the Unity thumbnail output")
        durable["thumbnailBundle"] = {
            "zipEntry": matches[0]["entry"],
            "sha256": matches[0]["sha256"],
            "bytes": matches[0]["bytes"],
        }
    package_sidecars: dict[str, dict[str, dict[str, Any]]] = {}
    for row in package.get("bundleSidecars", []):
        slot_id = str(row["slot"])
        kind = str(row["kind"])
        if kind in package_sidecars.setdefault(slot_id, {}):
            raise RuntimeError(f"Packaged final bundle sidecar is duplicated: {slot_id}/{kind}")
        package_sidecars[slot_id][kind] = row
    slot_ids = {str(slot["id"]) for slot in document["slots"]}
    if set(package_sidecars) - slot_ids:
        raise RuntimeError("Packaged final bundle sidecar names an unknown slot")
    final_rows: dict[str, dict[str, Any]] = {}
    for slot in document["slots"]:
        slot_id = slot["id"]
        entry_name = "abdata/" + slot["maker"]["mainAB"]
        archive_row = entries.get(entry_name)
        sb3_row = result["finalBundles"][slot_id]
        if archive_row is None or archive_row["sha256"] != sb3_row["sha256"]:
            raise RuntimeError(f"Packaged final bundle differs from resident SB3 output: {slot_id}")
        sb3_sidecars = result.get("finalBundleSidecars", {}).get(slot_id, {})
        packaged_sidecars = package_sidecars.get(slot_id, {})
        if set(sb3_sidecars) != set(packaged_sidecars):
            raise RuntimeError(f"Packaged final bundle sidecar set differs from resident SB3 output: {slot_id}")
        durable_sidecars = []
        for kind in sorted(sb3_sidecars):
            sb3_sidecar = sb3_sidecars[kind]
            packaged = packaged_sidecars[kind]
            archive_sidecar = entries.get(str(packaged["entry"]))
            if (
                archive_sidecar is None
                or archive_sidecar["sha256"] != sb3_sidecar["sha256"]
                or int(archive_sidecar["bytes"]) != int(sb3_sidecar["bytes"])
                or archive_sidecar["sha256"] != packaged["sha256"]
            ):
                raise RuntimeError(f"Packaged final bundle sidecar differs from resident SB3 output: {slot_id}/{kind}")
            durable_sidecars.append(
                {
                    "kind": kind,
                    "zipEntry": packaged["entry"],
                    "sha256": archive_sidecar["sha256"],
                    "bytes": archive_sidecar["bytes"],
                }
            )
        final_rows[slot_id] = {
            "zipEntry": entry_name,
            "sha256": archive_row["sha256"],
            "bytes": archive_row["bytes"],
            "sidecars": durable_sidecars,
        }
    durable["finalBundles"] = final_rows
    durable.pop("finalBundleSidecars", None)
    return durable


def _new_temp_root() -> Path:
    """Create a short tool-owned workspace for legacy .NET/SB3 MAX_PATH."""
    result = same_volume_temp(WORK_PARENT, "r-")
    if len(str(result)) > SB3_LEGACY_SAFE_WORK_ROOT_CHARS:
        shutil.rmtree(result)
        raise RuntimeError(
            f"Tool authority root is too long for the SB3 legacy path budget: {result}"
        )
    return result


def _cleanup_temp_root(temp_root: Path) -> None:
    resolved = temp_root.resolve()
    resolved.relative_to(WORK_PARENT)
    shutil.rmtree(resolved)


def _owned_evidence_matches(directory: Path, expected_manifest_sha256: str) -> bool:
    """Prove an evidence directory still contains exactly the files we published."""
    manifest_path = directory / "evidence-manifest-v001.json"
    if not directory.is_dir() or not manifest_path.is_file():
        return False
    if sha256_file(manifest_path) != expected_manifest_sha256:
        return False
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    rows = manifest.get("files")
    if not isinstance(rows, list):
        return False
    expected = {"evidence-manifest-v001.json"}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            return False
        relative = Path(row["path"])
        if relative.is_absolute() or ".." in relative.parts:
            return False
        path = directory / relative
        if (
            not path.is_file()
            or sha256_file(path) != str(row.get("sha256", "")).upper()
            or path.stat().st_size != int(row.get("bytes", -1))
        ):
            return False
        expected.add(relative.as_posix())
    actual = {
        path.relative_to(directory).as_posix()
        for path in directory.rglob("*")
        if path.is_file()
    }
    return actual == expected


def _validate_accepted_p3(document: dict[str, Any], *, allow_runtime_candidate: bool = False) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for slot in document["slots"]:
        authority = slot["p3Authority"]
        if authority["status"] == "RUNTIME_TEST_P3_5_CANDIDATE":
            if not allow_runtime_candidate:
                raise ValueError("Runtime P3.5 candidates require the separate V002 runtime entry")
            from .runtime_candidate_p35_v002 import validate_slot_candidate
            results[slot["id"]] = validate_slot_candidate(slot)
            continue
        if authority["status"] != "ACCEPTED_P3_5":
            continue
        receipt_path = Path(authority["receipt"]["path"])
        receipt = json.loads(receipt_path.read_text(encoding="utf-8-sig"))
        if receipt.get("schema") != "kkchara.p3-p4-fbx-delivery-receipt.v4" or receipt.get("status") != "READY_P3_TO_P4_DELIVERY_RECEIPT_V004":
            raise ValueError(f"Accepted P3.5 receipt is not V004 READY: {slot['id']}")
        if receipt.get("p4Allowed") is not True or any(receipt.get(field) is not False for field in ("p5Allowed", "packageAllowed", "deployAllowed")):
            raise ValueError(f"Accepted P3.5 receipt crossed its stage boundary: {slot['id']}")
        receipt_rows = receipt.get("slots", [])
        fbx_by_path = {
            str(Path(str(row.get("fbx", ""))).resolve()).casefold(): str(row.get("fbxSha256", "")).upper()
            for row in receipt_rows if isinstance(row, dict)
        }
        state_pins = {}
        for state_name in ("normal", "half"):
            fbx = Path(slot["states"][state_name]["fbx"]).resolve()
            expected = fbx_by_path.get(str(fbx).casefold())
            if expected is None or sha256_file(fbx) != expected:
                raise ValueError(f"Accepted {state_name} FBX is not closed by its P3.5 receipt: {slot['id']}")
            state_pins[state_name] = {"path": str(fbx), "sha256": expected}
        results[slot["id"]] = {
            "status": "PASS_FAST_PIPELINE_ACCEPTED_P3_5_RECEIPT_V001",
            "receipt": authority["receipt"],
            "states": state_pins,
        }
    return results


def _apply_new_p3(document: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    rows: dict[str, dict[str, Any]] = {}
    for job in result.get("jobs", []):
        for row in job.get("slots", []):
            fast_slot = str(row.get("fastSlot", ""))
            if not fast_slot or fast_slot in rows:
                raise RuntimeError(f"Merged P3 result has a missing or duplicate public slot identity: {fast_slot!r}")
            rows[fast_slot] = row
    applied: dict[str, Any] = {}
    for slot in document["slots"]:
        authority = slot["p3Authority"]
        if authority["status"] != "REQUIRES_BATCH_EXPORT":
            continue
        row = rows.get(slot["id"])
        if row is None:
            raise RuntimeError(f"Single Blender batch omitted slot {authority['slotId']}")
        if str(row.get("authoritySlot", "")) != authority["slotId"]:
            raise RuntimeError(f"P3 public/authority slot mapping changed for {slot['id']}")
        fbx = Path(row["fbx"]).resolve()
        if not fbx.is_file() or sha256_file(fbx) != row["fbxSha256"]:
            raise RuntimeError(f"Single Blender batch FBX pin failed: {authority['slotId']}")
        slot["states"]["normal"]["fbx"] = str(fbx)
        slot["states"]["half"]["fbx"] = str(fbx)
        closure = row.get("p3Closure")
        if not isinstance(closure, dict) or not isinstance(closure.get("deliveryReceipt"), dict):
            raise RuntimeError(f"Fresh P3 cache row lacks durable authority closure: {authority['slotId']}")
        slot["_resolvedP3Row"] = row
        slot["_resolvedP3Closure"] = closure
        applied[slot["id"]] = {
            "path": str(fbx),
            "sha256": row["fbxSha256"],
            "receiptSlot": authority["slotId"],
            "p3Closure": closure,
        }
    return applied


def _bundle_asset_collision(index: ZipmodIndex, document: dict[str, Any]) -> list[dict[str, Any]]:
    return index.conflict(
        {
            "guid": None,
            "mod_name": None,
            "maker_entries": [],
            "bundle_assets": [
                {"bundle_name": slot["maker"]["mainAB"], "asset_name": slot["maker"]["mainData"]}
                for slot in document["slots"]
            ],
        }
    )


def _external_archive_collisions(
    index: ZipmodIndex, document: dict[str, Any], identity: dict[str, Any],
) -> list[dict[str, Any]]:
    """Return only installed-archive conflicts, excluding this build's own held claims."""
    candidate = {
        "guid": identity["guid"],
        "mod_name": identity["modName"],
        "maker_entries": [
            {
                "category": str(slot["maker"]["category"]),
                "list_id": int(identity["listIds"][slot["id"]]),
            }
            for slot in document["slots"]
        ],
        "bundle_assets": [
            {
                "bundle_name": slot["maker"]["mainAB"],
                "asset_name": slot["maker"]["mainData"],
            }
            for slot in document["slots"]
        ],
    }
    return [row for row in index.conflict(candidate) if row.get("source") == "archive"]


def _index_initialize(document: dict[str, Any]) -> dict[str, Any]:
    start = time.perf_counter()
    index = ZipmodIndex(document["paths"]["indexPath"])
    result = index.full_reindex(document["paths"]["modsRoot"])
    receipt = {
        "schema": "kkchara.fast-pipeline.index-initialization-receipt.v1",
        "status": "PASS_FAST_PIPELINE_INDEX_INITIALIZED_V001",
        "job": {"path": document["_jobPath"], "sha256": document["_jobSha256"]},
        "index": asdict(result),
        "seconds": _seconds(start),
    }
    output = Path(document["paths"]["outputDirectory"]) / "zipmod-index-initialization-receipt-v001.json"
    atomic_json_new(output, receipt)
    return {**receipt, "receipt": str(output)}


def _run_build(
    document: dict[str, Any],
    *,
    release_authority: dict[str, Any] | None = None,
    runtime_test_authority: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if runtime_test_authority is not None:
        if release_authority is not None or document["execution"].get("deploy") is not False:
            raise ValueError("Experimental runtime candidates cannot claim formal release or deploy")
        if (runtime_test_authority.get("productionAuthority") is not False
                or runtime_test_authority.get("p3FinalVisualAccepted") is not False
                or runtime_test_authority.get("runtimeTestCandidate") is not True):
            raise ValueError("Runtime candidate acceptance boundary is invalid")
    total_start = time.perf_counter()
    max_seconds = float(document["execution"].get("maxSeconds", 120.0))
    deadline = total_start + max_seconds

    def remaining_seconds() -> float:
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            raise TimeoutError(f"Fast pipeline exceeded its {max_seconds:.3f}s build deadline")
        return remaining

    perf: dict[str, Any] = {
        "schema": "kkchara.fast-pipeline.performance.v1",
        "indexEstablishedBeforeBuild": True,
        "blenderSeconds": 0.0,
        "sb3ResidentSeconds": 0.0,
        "unityNestedSeconds": 0.0,
        "packageSeconds": 0.0,
        "conflictSeconds": 0.0,
        "deploySeconds": 0.0,
        "slotReuseSeconds": 0.0,
    }
    reservation: Reservation | None = None
    reservation_committed = False
    temp_root: Path | None = None
    publish_stage: Path | None = None
    package_temp: Path | None = None
    published_zip: Path | None = None
    published_hash: str | None = None
    deployed = False
    owned_files: dict[Path, str] = {}
    owned_evidence_dirs: dict[Path, str] = {}
    index = ZipmodIndex(document["paths"]["indexPath"])
    try:
        dependency_closure = validate_dependency_manifest(document["tools"], force=True)
        perf["dependencyValidationSeconds"] = _seconds(total_start)
        conflict_start = time.perf_counter()
        sync = index.sync(document["paths"]["modsRoot"])
        if sync.mode != "incremental":
            raise RuntimeError("Initial full index completed separately; rerun this BUILD job so its <=120s window starts from an established index")
        reservation, resolved_identity = reserve_identity(index, document)
        collisions = _bundle_asset_collision(index, document)
        if collisions:
            raise RuntimeError(f"Bundle/asset collision: {collisions[:3]}")
        perf["conflictSeconds"] = _seconds(conflict_start)
        perf["indexSync"] = asdict(sync)
        run_token = resolved_identity["assetStem"] + "_" + uuid.uuid4().hex[:8]
        temp_root = _new_temp_root()

        slot_reuse_start = time.perf_counter()
        slot_slice = prepare_slot_construction_slice(document=document, temp_root=temp_root)
        perf["slotReuseSeconds"] = _seconds(slot_reuse_start)
        changed_slots = set(slot_slice["changedSlots"])
        construction_document = copy.deepcopy(document)
        construction_document["slots"] = [
            slot for slot in construction_document["slots"] if slot["id"] in changed_slots
        ]
        if not construction_document["slots"]:
            raise RuntimeError("The construction slice contains no changed slots")

        accepted_p3 = _validate_accepted_p3(construction_document, allow_runtime_candidate=runtime_test_authority is not None)
        p3_prepare_start = time.perf_counter()
        cache_plan = resolve_p3_content_cache(construction_document)
        p3_jobs, _slot_to_job = prepare_batch_jobs(
            construction_document, temp_root, include_slots=set(cache_plan["misses"]),
        )
        perf["p3PrepareSeconds"] = _seconds(p3_prepare_start)
        blender_start = time.perf_counter()
        blender_only_result = run_blender_batch(
            blender=Path(document["tools"]["blenderExe"]),
            jobs=p3_jobs,
            temp_root=temp_root,
            log_path=temp_root / "logs" / "blender-batch-v001.log",
            timeout_seconds=remaining_seconds(),
        )
        perf["blenderSeconds"] = _seconds(blender_start)
        p3_finish_start = time.perf_counter()
        cache_stored = publish_p3_content_cache(
            document=construction_document, blender_result=blender_only_result, cache_plan=cache_plan,
        )
        p3_result = merge_p3_results(
            blender_result=blender_only_result, cache_plan=cache_plan, stored=cache_stored,
        )
        new_p3 = _apply_new_p3(construction_document, p3_result)
        perf["p3PublishSeconds"] = _seconds(p3_finish_start)

        plan_start = time.perf_counter()
        plan = prepare_resident_sb3(
            document=construction_document, temp_root=temp_root, run_token=run_token,
            package_identity=resolved_identity,
        )
        perf["planPreparationSeconds"] = _seconds(plan_start)
        sb3_start = time.perf_counter()
        sb3_result = run_resident_sb3(
            executable=Path(document["tools"]["sb3UtilityScriptExe"]),
            plan=plan,
            log_path=temp_root / "logs" / "resident-sb3-v001.log",
            timeout_seconds=remaining_seconds(),
        )
        perf["sb3ResidentSeconds"] = _seconds(sb3_start)
        perf["unityNestedSeconds"] = round(float(sb3_result["unityReport"].get("durationSeconds", 0.0)), 6)
        perf["sb3ExclusiveSeconds"] = round(max(0.0, perf["sb3ResidentSeconds"] - perf["unityNestedSeconds"]), 6)
        perf["sb3StageTimings"] = sb3_result.get("stageTimings", {})
        for slot_id in slot_slice["reusedSlots"]:
            bundle = slot_slice["bundles"][slot_id]
            plan["finalBundles"][slot_id] = bundle
            sb3_result["finalBundles"][slot_id] = {
                "path": str(bundle),
                "sha256": sha256_file(bundle),
                "bytes": bundle.stat().st_size,
            }
            sidecar_rows: dict[str, dict[str, Any]] = {}
            for kind, sidecar in slot_slice["sidecars"].get(slot_id, {}).items():
                sidecar_rows[kind] = {
                    "path": str(sidecar),
                    "sha256": sha256_file(sidecar),
                    "bytes": sidecar.stat().st_size,
                }
            sb3_result.setdefault("finalBundleSidecars", {})[slot_id] = sidecar_rows
            sb3_result.setdefault("exactSummary", {})[slot_id] = {
                "status": "REUSED_VERIFIED_BASE_RECEIPT_SLICE",
                "baseReceipt": slot_slice["authority"]["baseReceipt"],
            }

        output_directory = Path(document["paths"]["outputDirectory"]).resolve()
        output_directory.mkdir(parents=True, exist_ok=True)
        publish_stage = output_directory / (".kkchara-publish-" + run_token)
        publish_stage.mkdir(parents=False, exist_ok=False)
        package_start = time.perf_counter()
        filename = _safe_filename(resolved_identity["modName"] + " v" + resolved_identity["version"]) + ".zipmod"
        # Deliberately avoid a .zipmod suffix before the final atomic publish.
        # Recursive mod scanners therefore cannot discover a candidate while
        # allocation/evidence/cleanup gates are still fallible.
        package_temp = publish_stage / (resolved_identity["assetStem"] + ".package-stage-v001")
        package_result = build_zipmod(
            output=package_temp,
            identity=resolved_identity,
            slots=document["slots"],
            bundles=plan["finalBundles"],
            list_ids=resolved_identity["listIds"],
            bundle_sidecars={
                slot_id: {
                    kind: Path(row["path"])
                    for kind, row in sidecars.items()
                }
                for slot_id, sidecars in sb3_result.get("finalBundleSidecars", {}).items()
            },
            thumbnail_bundle=plan["unity"]["thumbnailBundle"],
            timestamp=tuple(document["execution"].get("zipTimestamp", [2026, 1, 1, 0, 0, 0])),
        )
        perf["packageSeconds"] = _seconds(package_start)
        remaining_seconds()

        final_output = output_directory / filename
        if final_output.exists():
            raise FileExistsError(f"Refusing to overwrite final zipmod: {final_output}")
        deploy_requested = document["execution"].get("deploy") is True
        final_zip = (
            Path(document["paths"]["deploymentDirectory"]).resolve() / filename
            if deploy_requested else final_output
        )
        if final_zip.exists():
            raise FileExistsError(f"Refusing to overwrite final zipmod: {final_zip}")
        deploy_result = None if not deploy_requested else {
            "status": "PASS_FAST_PIPELINE_ATOMIC_DEPLOY_V001",
            "target": str(final_zip),
            "sha256": package_result["sha256"],
            "bytes": package_result["bytes"],
            "sourceRemoved": True,
            "processGateHits": [],
        }
        published_hash = package_result["sha256"]

        evidence, retained_mapping, staged_mapping = _retain_evidence(
            temp_root=temp_root,
            output_directory=output_directory,
            publish_stage=publish_stage,
            asset_stem=resolved_identity["assetStem"],
            p4_reports=plan["p4Reports"],
        )
        durable_sb3 = _durable_sb3_result(
            result=sb3_result,
            mapping=retained_mapping,
            document=document,
            package=package_result,
        )
        # A Blender cache miss records its batch log under the disposable work
        # root.  Evidence retention owns the durable copy; never serialize the
        # soon-to-be-deleted work path into a successful receipt.
        durable_p3 = _rewrite_retained_paths(p3_result, retained_mapping)
        retained_logs: list[dict[str, Any]] = []
        for source, name in (
            (temp_root / "logs" / "blender-batch-v001.log", "blender-batch-v001.log"),
            (temp_root / "logs" / "resident-sb3-v001.log", "resident-sb3-v001.log"),
            (plan["unityLog"], "unity-batch-v001.log"),
        ):
            source_key = str(source.resolve()).casefold()
            retained = retained_mapping.get(source_key)
            staged = staged_mapping.get(source_key)
            if retained is not None and staged is not None:
                retained_path = Path(staged)
                retained_logs.append(
                    {"name": name, "path": retained, "sha256": sha256_file(retained_path), "bytes": retained_path.stat().st_size}
                )
        # Close the build-window race against newly installed zipmods.  Own
        # HELD claims are intentionally excluded; every external archive
        # identity/list/bundle conflict remains fatal before publication.
        remaining_seconds()
        final_sync_start = time.perf_counter()
        final_sync = index.sync(document["paths"]["modsRoot"])
        if final_sync.mode != "incremental":
            raise RuntimeError("Final prepublication conflict sync lost its incremental index authority")
        final_collisions = _external_archive_collisions(index, document, resolved_identity)
        if final_collisions:
            raise RuntimeError(f"Installed zipmod conflict appeared during the build: {final_collisions[:3]}")
        perf["finalConflictSyncSeconds"] = _seconds(final_sync_start)
        perf["finalIndexSync"] = asdict(final_sync)
        if release_authority is not None:
            remaining_seconds()
            reverified_release = validate_ready_release(
                expected_manifest_sha256=release_authority["manifest"]["sha256"],
            )
            if reverified_release != release_authority:
                raise RuntimeError("READY release authority changed during the public build")
        if runtime_test_authority is not None:
            if runtime_test_authority["release"]["status"] == "EXPERIMENTAL_FAST_PIPELINE_RUNTIME_TEST_ONLY_V002":
                from .runtime_test_v002 import validate_runtime_release
            else:
                from .runtime_test_v001 import validate_runtime_release
            reverified = validate_runtime_release(runtime_test_authority["release"]["sha256"])
            if reverified != runtime_test_authority["release"]:
                raise RuntimeError("Experimental release changed during candidate construction")
            request_pin = runtime_test_authority["request"]
            require_file(Path(request_pin["path"]), sha256=request_pin["sha256"], label="runtime-test authorization request")
        _cleanup_temp_root(temp_root)
        temp_root = None
        remaining_seconds()
        perf["totalSeconds"] = _seconds(total_start)
        perf["deadlineSeconds"] = max_seconds
        perf["meetsDeadline"] = perf["totalSeconds"] <= max_seconds
        perf["meets120Seconds"] = perf["totalSeconds"] <= 120.0
        perf["processCounts"] = {
            "blender": p3_result.get("processCount", 0),
            "sb3UtilityScript": 1,
            "unity": 1,
        }
        if deploy_requested:
            perf["deploySeconds"] = None
            perf["deploymentTimingBoundary"] = "FINAL_ATOMIC_DEPLOY_AFTER_DURABLE_METADATA_AND_INDEX_COMMIT"
        receipt = {
            "schema": "kkchara.p3-to-zipmod-fast-pipeline-receipt.v1",
            "status": FINAL_MARKER,
            "job": {"path": document["_jobPath"], "sha256": document["_jobSha256"]},
            "identity": resolved_identity,
            "dependencies": dependency_closure,
            "index": {"sync": asdict(sync), "reservationState": "COMMITTED"},
            "p3": {"accepted": accepted_p3, "batch": durable_p3, "new": new_p3, "processCount": p3_result.get("processCount", 0)},
            "slotExecution": {
                "mode": slot_slice["mode"],
                "changedSlots": slot_slice["changedSlots"],
                "reusedSlots": slot_slice["reusedSlots"],
                "reuseAuthority": None if slot_slice["authority"] is None else {
                    "baseReceipt": slot_slice["authority"]["baseReceipt"],
                    "baseJob": slot_slice["authority"]["baseJob"],
                    "basePackage": slot_slice["authority"]["basePackage"],
                    "bundles": {
                        slot_id: {
                            "sha256": row["sha256"],
                            "bytes": row["bytes"],
                            "sidecars": [
                                {
                                    "kind": sidecar["kind"],
                                    "sha256": sidecar["sha256"],
                                    "bytes": sidecar["bytes"],
                                }
                                for sidecar in row.get("sidecars", [])
                            ],
                        }
                        for slot_id, row in slot_slice["authority"]["extracted"].items()
                    },
                },
            },
            "p4R006Accepted": plan["r006Gates"],
            "p4R006FreshPreflights": plan["r006Preflights"],
            "sb3": durable_sb3,
            "bridgeBoundary": {
                "release": "V008",
                "placeholderOnlyCleanup": True,
                "dynamicBoneColliderPreserved": True,
                "geometryScaleWeightsBindposesSourceFreezeMutationPerformed": False,
            },
            "package": {**package_result, "path": str(final_zip)},
            "deployment": deploy_result,
            "evidence": evidence,
            "logs": retained_logs,
            "cardsIncluded": False,
            "headmodIncluded": False,
            "performance": perf,
        }
        if release_authority is not None:
            receipt["releaseAuthority"] = release_authority
        if runtime_test_authority is not None:
            receipt.update(runtimeTestAuthority=runtime_test_authority, runtimeTestCandidate=True,
                           productionAuthority=False, p3FinalVisualAccepted=False, gameVisibleProven=False)
        receipt_path = output_directory / (resolved_identity["assetStem"] + ".receipt.json")
        perf_path = output_directory / (resolved_identity["assetStem"] + ".perf.json")
        if receipt_path.exists() or perf_path.exists():
            raise FileExistsError("Refusing to overwrite final receipt/performance metadata")
        staged_receipt = publish_stage / receipt_path.name
        staged_perf = publish_stage / perf_path.name
        atomic_json_new(staged_receipt, receipt)
        atomic_json_new(staged_perf, perf)
        staged_receipt_sha = sha256_file(staged_receipt)
        staged_perf_sha = sha256_file(staged_perf)
        result = {
            "status": FINAL_MARKER,
            "zipmod": {"path": str(final_zip), "sha256": package_result["sha256"], "bytes": package_result["bytes"]},
            "receipt": {"path": str(receipt_path), "sha256": staged_receipt_sha},
            "performance": {"path": str(perf_path), "sha256": staged_perf_sha, **perf},
            "evidence": evidence,
        }
        if runtime_test_authority is not None:
            result.update(runtimeTestAuthority=runtime_test_authority, runtimeTestCandidate=True,
                          productionAuthority=False, p3FinalVisualAccepted=False, gameVisibleProven=False)
        index.commit(reservation.token)
        reservation_committed = True
        staged_evidence = publish_stage / Path(evidence["root"]).name
        os.rename(staged_evidence, Path(evidence["root"]))
        owned_evidence_dirs[Path(evidence["root"])] = evidence["manifest"]["sha256"]
        os.rename(staged_receipt, receipt_path)
        owned_files[receipt_path] = staged_receipt_sha
        os.rename(staged_perf, perf_path)
        owned_files[perf_path] = staged_perf_sha
        if deploy_requested:
            actual_deploy = atomic_deploy_new(
                source=package_temp,
                target_directory=Path(document["paths"]["deploymentDirectory"]),
                game_root=Path(document["paths"]["modsRoot"]).resolve().parent,
                blocked=DEFAULT_BLOCKED | {
                    str(value).casefold() for value in document["execution"].get("blockedProcesses", [])
                },
                remove_source=True,
                target_name=filename,
            )
            if actual_deploy != deploy_result:
                raise RuntimeError("Atomic deployment result differs from its staged receipt authority")
            deployed = True
        else:
            os.rename(package_temp, final_output)
        published_zip = final_zip
        try:
            publish_stage.rmdir()
            publish_stage = None
        except OSError:
            pass
        return result
    except Exception as exc:
        rollback_errors: list[str] = []
        diagnostic_errors: list[str] = []
        path = _failure_path(document)
        diagnostics = None
        try:
            diagnostics = _retain_failure_diagnostics(temp_root, path)
        except Exception as diagnostic_exc:
            diagnostic_errors.append(str(diagnostic_exc))
        # Remove only artifacts proven to be ours, before releasing any
        # committed identity/list claims.  If an owned candidate cannot be
        # removed, its claims deliberately remain committed.
        if published_zip is not None:
            try:
                if published_zip.is_file():
                    if published_hash is None or sha256_file(published_zip) != published_hash:
                        raise RuntimeError("published zip hash changed; refusing rollback deletion")
                    published_zip.unlink()
            except Exception as rollback_exc:
                rollback_errors.append(f"{published_zip}: {rollback_exc}")
        for artifact, digest in reversed(list(owned_files.items())):
            try:
                if artifact.is_file():
                    if sha256_file(artifact) != digest:
                        raise RuntimeError("owned metadata hash changed; refusing rollback deletion")
                    artifact.unlink()
            except Exception as rollback_exc:
                rollback_errors.append(f"{artifact}: {rollback_exc}")
        for directory, manifest_digest in reversed(list(owned_evidence_dirs.items())):
            try:
                if directory.is_dir():
                    if not _owned_evidence_matches(directory, manifest_digest):
                        raise RuntimeError("owned evidence closure changed; refusing rollback deletion")
                    shutil.rmtree(directory)
            except Exception as rollback_exc:
                rollback_errors.append(f"{directory}: {rollback_exc}")
        owned_public_remaining = bool(
            (published_zip is not None and published_zip.exists())
            or any(path.exists() for path in owned_files)
            or any(path.exists() for path in owned_evidence_dirs)
        )
        if reservation is not None:
            try:
                if reservation_committed:
                    if owned_public_remaining:
                        rollback_errors.append(
                            f"reservation {reservation.token}: committed claims retained because a public artifact remains"
                        )
                    else:
                        index.compensate_commit(reservation.token)
                        reservation_committed = False
                else:
                    index.abort(reservation.token)
            except Exception as reservation_exc:
                rollback_errors.append(f"reservation {reservation.token}: {reservation_exc}")
        if temp_root is not None and temp_root.exists():
            try:
                _cleanup_temp_root(temp_root)
                temp_root = None
            except Exception as cleanup_exc:
                rollback_errors.append(f"temporary cleanup {temp_root}: {cleanup_exc}")
        if publish_stage is not None and publish_stage.is_dir():
            try:
                shutil.rmtree(publish_stage)
                publish_stage = None
            except Exception as cleanup_exc:
                rollback_errors.append(f"publish staging cleanup {publish_stage}: {cleanup_exc}")
        still_published = bool(published_zip is not None and published_zip.exists())
        failure = {
            "schema": "kkchara.p3-to-zipmod-fast-pipeline-failure.v1",
            "status": (
                "FAIL_FAST_PIPELINE_NO_PUBLISH_NO_DEPLOY"
                if not still_published and not rollback_errors
                else "FAIL_FAST_PIPELINE_ROLLBACK_INCOMPLETE"
            ),
            "job": {"path": document["_jobPath"], "sha256": document["_jobSha256"]},
            "errorType": type(exc).__name__,
            "error": str(exc),
            "lastTrace": traceback.format_exc().splitlines()[-12:],
            "published": still_published,
            "deployed": deployed and still_published,
            "rollbackErrors": rollback_errors,
            "diagnostics": diagnostics,
            "diagnosticErrors": diagnostic_errors,
        }
        atomic_json_new(path, failure)
        raise RuntimeError(f"{failure['status']}: {exc}; report={path}") from exc
    finally:
        if temp_root is not None and temp_root.exists():
            try:
                _cleanup_temp_root(temp_root)
            except Exception:
                # Cleanup can never turn an already committed/published PASS into
                # an unreported exception. The success path cleans before commit;
                # this is only a best-effort fallback for exceptional exits.
                pass
        if publish_stage is not None and publish_stage.is_dir():
            try:
                shutil.rmtree(publish_stage)
            except Exception:
                pass


def run_job(path: Path) -> dict[str, Any]:
    document = load_job(path)
    operation = document["execution"]["operation"]
    if operation == "INDEX_INITIALIZE":
        return _index_initialize(document)
    if operation == "PREFLIGHT":
        release_authority = validate_ready_release()
        accepted = _validate_accepted_p3(document)
        return {
            "status": "PASS_FAST_PIPELINE_PREFLIGHT_V001",
            "job": {"path": document["_jobPath"], "sha256": document["_jobSha256"]},
            "slotCount": len(document["slots"]),
            "acceptedP3": accepted,
            "releaseAuthority": release_authority,
        }
    if operation == "QUALIFY":
        from .qualification_v001 import run_qualification

        return run_qualification(document=document, load_job=load_job, build_runner=_run_build)
    release_authority = validate_ready_release()
    return _run_build(document, release_authority=release_authority)
