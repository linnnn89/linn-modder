from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from .r006_gate_v001 import validate_accepted_r006
from .release_v001 import build_ready_manifest, collect_release_files
from .util import (
    atomic_json_new,
    atomic_write_new,
    path_on_same_volume,
    read_json,
    require_file,
    same_volume_temp,
    sha256_file,
)


TOOL_ROOT = Path(__file__).resolve().parents[1]
TERMINAL = "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_QUALIFICATION_V001"
REAL_PROFILE_PATH = (
    TOOL_ROOT / "qualification" / "jobs" / "exusiai-nine-release-qualification-profile-v001.json"
).resolve()
EXPECTED_CHARACTER = "Exusiai New Covenant"
EXPECTED_SLOT_IDS = (
    "top", "bot", "pantyhose", "shoes", "gloves", "hair", "halo", "wing_white", "wing_red_cloak",
)
EXPECTED_PACKAGE_AUTHORITY_SHA256 = "A67935017DEAFB86D255289137BD02B194BC04D4D750190593E2F7215B7CEDAC"


def _pin(path: Path) -> dict[str, Any]:
    path = path.resolve()
    return {"path": str(path), "sha256": sha256_file(path), "bytes": path.stat().st_size}


def _read_build_receipt(result: dict[str, Any]) -> dict[str, Any]:
    path = Path(result["receipt"]["path"]).resolve()
    if sha256_file(path) != result["receipt"]["sha256"]:
        raise RuntimeError("Qualification build receipt changed after publication")
    return read_json(path)


def _semantic_signature(document: dict[str, Any], receipt: dict[str, Any]) -> dict[str, Any]:
    post_rows: dict[str, Any] = {}
    for slot_id, pin in receipt["sb3"]["postExactReports"].items():
        report_path = Path(pin["path"]).resolve()
        if sha256_file(report_path) != pin["sha256"]:
            raise RuntimeError(f"Retained post-Exact report changed: {slot_id}")
        report = read_json(report_path)
        post_rows[slot_id] = {
            key: report[key]
            for key in (
                "status", "rootPolicy", "p4PayloadFingerprintPostExact",
                "runtimeComponentFingerprintPostExact", "dynamicBoneColliderFingerprintPostExact",
                "rendererCount", "animatorCount", "chaClothesCount", "chaAccessoryCount",
                "chaCustomHairCount", "implantCount", "dynamicBoneCount",
                "rawP5RuntimeFingerprintPreserved", "p4StructuralPayloadPreserved",
                "dynamicBoneColliderPayloadPreserved", "exactMaterialAuditedSeparatelyByResidentSb3",
                "canonicalRendererBoundsFingerprintAcceptedP4", "canonicalRendererBoundsCount",
                "canonicalRendererBoundsAuthorityPreserved",
                "derivedBoundsPolicy", "derivedBoundsAbsoluteTolerance", "rendererBoundsAllGatesPassed",
            )
        }
    slot_contract = {
        slot["id"]: {
            "route": slot["route"],
            "normalRoot": slot["states"]["normal"]["rootName"],
            "halfRoot": slot["states"]["half"]["rootName"],
            "rigAuthority": slot["states"]["normal"]["rigAuthority"],
            "runtime": slot["runtime"],
            "maker": {
                key: slot["maker"][key]
                for key in ("category", "kind", "name", "mainAB", "mainData", "listZipPath")
            },
        }
        for slot in document["slots"]
    }
    exact_semantics: dict[str, list[str]] = {}
    exact_sources_seen: dict[str, int] = {}
    exact_renderer_seen: set[str] = set()
    for pin in receipt["sb3"]["exactReports"]:
        report_path = Path(pin["path"]).resolve()
        if sha256_file(report_path) != pin["sha256"]:
            raise RuntimeError(f"Retained ExactMaterial report changed: {report_path}")
        lowered = report_path.name.casefold()
        if not (lowered.endswith("fresh-source-exact.tsv") or lowered == "fresh-renderer-submeshes.tsv"):
            continue
        parts = [part.casefold() for part in report_path.parts]
        try:
            exact_index = parts.index("exact")
            slot_id = report_path.parts[exact_index + 1]
        except (ValueError, IndexError) as exc:
            raise RuntimeError(f"Retained ExactMaterial report escaped its slot closure: {report_path}") from exc
        lines = [
            line.strip()
            for line in report_path.read_text(encoding="utf-8-sig", errors="strict").splitlines()
            if line.strip()
        ]
        normalized = [
            re.sub(r"targetPathID=-?\d+", "targetPathID=<SERIALIZED>", line)
            for line in lines
        ]
        key = slot_id + "/" + report_path.name
        exact_semantics[key] = normalized
        if lowered.endswith("fresh-source-exact.tsv"):
            if "compareShaderKeywordsTexEnvSTFloatsColorsQueueFlags=true" not in lines:
                raise RuntimeError(f"ExactMaterial full-property comparison proof is absent: {report_path}")
            material_rows = [line for line in lines if line.startswith("MATERIAL ")]
            if not material_rows or any(" propertiesExact=True " not in line and " propertiesExact=true " not in line for line in material_rows):
                raise RuntimeError(f"ExactMaterial source semantic proof is incomplete: {report_path}")
            exact_sources_seen[slot_id] = exact_sources_seen.get(slot_id, 0) + 1
        else:
            exact_renderer_seen.add(slot_id)
    for slot in document["slots"]:
        slot_id = slot["id"]
        expected_sources = int(receipt["sb3"]["exactSummary"][slot_id]["sourceCount"])
        if exact_sources_seen.get(slot_id, 0) != expected_sources or slot_id not in exact_renderer_seen:
            raise RuntimeError(f"ExactMaterial semantic audit closure is incomplete for {slot_id}")
    return {
        "slotContract": slot_contract,
        "postExact": post_rows,
        "exactSummary": receipt["sb3"]["exactSummary"],
        "exactTerminals": sorted(row["terminal"] for row in receipt["sb3"]["exactReports"]),
        "exactFullSemanticAudits": exact_semantics,
        "bridgeBoundary": receipt["bridgeBoundary"],
        "cardsIncluded": receipt["cardsIncluded"],
        "headmodIncluded": receipt["headmodIncluded"],
    }


def _negative_r005_substitution(document: dict[str, Any]) -> dict[str, Any]:
    candidates = [slot for slot in document["slots"] if slot.get("acceptedP4") is not None]
    if not candidates:
        raise RuntimeError("Qualification requires at least one accepted R006 slot for the R005 substitution negative")
    original = candidates[0]
    sidecar_path = Path(original["acceptedP4"]["r006AtomicSidecar"]["path"])
    require_file(
        sidecar_path,
        sha256=original["acceptedP4"]["r006AtomicSidecar"]["sha256"],
        label="accepted R006 negative wrapper",
    )
    sidecar = read_json(sidecar_path)
    predecessor = sidecar.get("predecessorAtomicResult")
    if not isinstance(predecessor, dict) or not predecessor.get("path") or not predecessor.get("sha256"):
        raise RuntimeError("Accepted R006 sidecar lacks its R005 predecessor pin")
    predecessor_path = Path(str(predecessor["path"])).resolve()
    predecessor_sha = str(predecessor["sha256"]).upper()
    require_file(predecessor_path, sha256=predecessor_sha, label="R005 negative predecessor")
    tampered = copy.deepcopy(original)
    tampered["acceptedP4"]["r006AtomicSidecar"] = predecessor
    try:
        validate_accepted_r006(tampered)
    except ValueError as exc:
        if str(exc) != "R005 sidecar/receipt substitution is forbidden; an R006 wrapper is required":
            raise
        return {
            "status": "PASS_QUALIFICATION_R005_TOP_LEVEL_SUBSTITUTION_REJECTED_V001",
            "slot": original["id"],
            "acceptedR006Sidecar": original["acceptedP4"]["r006AtomicSidecar"],
            "rejectedR005Sidecar": predecessor,
            "errorType": type(exc).__name__,
            "error": str(exc),
        }
    raise RuntimeError("R005 top-level sidecar substitution was incorrectly accepted")


def _validate_real_profile(document: dict[str, Any]) -> dict[str, Any]:
    pin = document["qualification"]["realBuildProfile"]
    if Path(pin["path"]).resolve() != REAL_PROFILE_PATH:
        raise RuntimeError("Release qualification must use the tool-owned Exusiai nine-output profile")
    require_file(Path(pin["path"]), sha256=pin["sha256"], label="real qualification profile")
    profile = read_json(Path(pin["path"]))
    package_authority = profile.get("makerPackageAuthority")
    if not isinstance(package_authority, dict):
        raise RuntimeError("Release qualification profile lacks its Maker package authority pin")
    package_path = package_authority.get("path")
    package_sha = str(package_authority.get("sha256", "")).upper()
    if not isinstance(package_path, str) or not package_path:
        raise RuntimeError("Release qualification profile lacks its Maker package authority path")
    require_file(
        Path(package_path),
        sha256=package_sha,
        label="real qualification Maker package authority",
    )
    if (
        profile.get("schema") != "kkchara.fast-pipeline.release-qualification-real-build-profile.v1"
        or profile.get("status") != "PINNED_REAL_EXUSIAI_NINE_OUTPUT_PROFILE_V001"
        or profile.get("character") != EXPECTED_CHARACTER
        or document["identity"]["character"] != EXPECTED_CHARACTER
        or profile.get("outputCount") != 9
        or package_sha != EXPECTED_PACKAGE_AUTHORITY_SHA256
        or profile.get("deploy") is not False
        or profile.get("requiredBuildCount") != 2
        or profile.get("maxSecondsPerBuild") != 120
    ):
        raise RuntimeError("Release qualification profile is not the pinned Exusiai nine-output authority")
    slot_ids = profile.get("slotIds")
    if (
        not isinstance(slot_ids, list)
        or len(slot_ids) != 9
        or len(set(slot_ids)) != 9
        or tuple(slot_ids) != EXPECTED_SLOT_IDS
        or set(slot_ids) != {slot["id"] for slot in document["slots"]}
    ):
        raise RuntimeError("QUALIFY job differs from its pinned nine-slot profile")
    return profile


def _run_tests(output_directory: Path) -> dict[str, Any]:
    log_path = output_directory / "release-qualification-tests-v001.log"
    if log_path.exists():
        raise FileExistsError(f"Refusing to overwrite qualification test log: {log_path}")
    completed = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=str(TOOL_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    output = completed.stdout.decode("utf-8", errors="replace")
    atomic_write_new(log_path, output.encode("utf-8"))
    if completed.returncode != 0 or "OK" not in output:
        raise RuntimeError(f"Release qualification tests failed; see {log_path}")
    return {
        "status": "PASS_FAST_PIPELINE_RELEASE_TEST_SUITE_V001",
        "returnCode": completed.returncode,
        "log": _pin(log_path),
    }


def _assert_build(
    *, document: dict[str, Any], result: dict[str, Any], receipt: dict[str, Any], wall_seconds: float,
) -> dict[str, Any]:
    limit = float(document["qualification"]["maxSecondsPerBuild"])
    counts = result["performance"]["processCounts"]
    if wall_seconds > limit:
        raise RuntimeError(f"Real qualification build exceeded {limit:.0f}s: {wall_seconds:.6f}s")
    if int(counts.get("blender", -1)) > 1 or counts.get("sb3UtilityScript") != 1 or counts.get("unity") != 1:
        raise RuntimeError(f"Qualification process budget failed: {counts}")
    if receipt.get("status") != "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_V001":
        raise RuntimeError("Qualification build lacks the pipeline terminal")
    if receipt["sb3"].get("status") != "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_SB3_V001":
        raise RuntimeError("Qualification build lacks the resident SB3 terminal")
    if receipt["sb3"]["unityReport"].get("status") != "PASS_FAST_PIPELINE_UNITY_BATCH_V001":
        raise RuntimeError("Qualification build lacks the Unity terminal")
    if receipt.get("deployment") is not None:
        raise RuntimeError("Qualification build deployed into the game")
    if len(receipt["sb3"].get("finalBundles", {})) != 9 or len(receipt["package"].get("makerRows", [])) != 9:
        raise RuntimeError("Real qualification build did not produce exactly nine Maker outputs")
    return {
        "wallSeconds": round(wall_seconds, 6),
        "stageSeconds": result["performance"],
        "processCounts": counts,
        "zipmod": result["zipmod"],
        "receipt": result["receipt"],
        "identity": receipt["identity"],
        "signatureSha256": hashlib.sha256(
            json.dumps(_semantic_signature(document, receipt), ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest().upper(),
    }


def _release_files() -> list[dict[str, Any]]:
    return collect_release_files(TOOL_ROOT)


def _assert_release_snapshot(
    expected: list[dict[str, Any]], *, phase: str,
) -> None:
    current = _release_files()
    if current == expected:
        return
    expected_by_path = {row["path"]: row for row in expected}
    current_by_path = {row["path"]: row for row in current}
    changed = sorted(
        path
        for path in set(expected_by_path) | set(current_by_path)
        if expected_by_path.get(path) != current_by_path.get(path)
    )
    raise RuntimeError(
        f"Release file closure changed during qualification ({phase}): {changed[:8]}"
    )


def _future_pin(staged: Path, public: Path) -> dict[str, Any]:
    """Pin staged bytes at the immutable path they will receive on commit."""
    staged = staged.resolve()
    public = public.resolve()
    return {
        "path": str(public),
        "sha256": sha256_file(staged),
        "bytes": staged.stat().st_size,
    }


def _file_identity(path: Path) -> tuple[int, int]:
    value = path.stat()
    return int(value.st_dev), int(value.st_ino)


def _owned_file_matches(path: Path, digest: str, identity: tuple[int, int]) -> bool:
    return (
        path.is_file()
        and _file_identity(path) == identity
        and sha256_file(path) == digest
    )


def _publish_qualification_files(
    rows: list[tuple[Path, Path, str]],
    *,
    before_ready: Callable[[], None] | None = None,
) -> None:
    """Publish new qualification files, READY last, with ownership-safe rollback."""
    normalized = [
        (staged.resolve(), public.resolve(), str(digest).upper())
        for staged, public, digest in rows
    ]
    if len({str(public).casefold() for _staged, public, _digest in normalized}) != len(normalized):
        raise ValueError("Qualification publication contains a duplicate final path")
    for staged, public, digest in normalized:
        if not staged.is_file() or sha256_file(staged) != digest:
            raise RuntimeError(f"Qualification staging pin changed before publication: {staged}")
        if not path_on_same_volume(staged, public):
            raise RuntimeError("Qualification staging and final authorities must remain on one volume")
        if public.exists():
            raise FileExistsError(f"Refusing to overwrite release authority: {public}")
        public.parent.mkdir(parents=True, exist_ok=True)

    owned: dict[Path, tuple[str, tuple[int, int]]] = {}
    try:
        for index, (staged, public, digest) in enumerate(normalized):
            if before_ready is not None and index == len(normalized) - 1:
                before_ready()
            staging_identity = _file_identity(staged)
            try:
                if public.exists():
                    raise FileExistsError(f"Refusing to overwrite release authority: {public}")
                os.rename(staged, public)
                if not _owned_file_matches(public, digest, staging_identity):
                    raise RuntimeError(f"Qualification authority changed during atomic publication: {public}")
                owned[public] = (digest, staging_identity)
            except Exception:
                # A rename may complete but report an acknowledgement failure.
                # Recognize it only by the moved staging file's identity and hash.
                if not staged.exists() and public.is_file():
                    try:
                        if _owned_file_matches(public, digest, staging_identity):
                            owned[public] = (digest, staging_identity)
                    except Exception:
                        pass
                raise
    except Exception as exc:
        rollback_errors: list[str] = []
        for public, (digest, identity) in reversed(list(owned.items())):
            try:
                if public.exists():
                    if not _owned_file_matches(public, digest, identity):
                        raise RuntimeError("published qualification authority changed; refusing deletion")
                    public.unlink()
            except Exception as rollback_exc:
                rollback_errors.append(f"{public}: {rollback_exc}")
        if rollback_errors:
            raise RuntimeError(
                "Qualification publication rollback incomplete: " + "; ".join(rollback_errors)
            ) from exc
        raise


def _cleanup_qualification_attempt(attempt: Path, parent: Path) -> None:
    resolved = attempt.resolve()
    resolved.relative_to(parent.resolve())
    if resolved.is_dir():
        shutil.rmtree(resolved)
    try:
        parent.rmdir()
    except OSError:
        pass


def _run_qualification_attempt(
    *, document: dict[str, Any], load_job: Callable[[Path], dict[str, Any]],
    build_runner: Callable[[dict[str, Any]], dict[str, Any]],
    output_directory: Path, attempt_stage: Path,
    test_log_path: Path, benchmark_path: Path, qualification_path: Path, release_path: Path,
    release_snapshot: list[dict[str, Any]],
) -> dict[str, Any]:
    if document["execution"].get("deploy") is True:
        raise RuntimeError("QUALIFY never deploys into the game")
    if document["identity"].get("increment") is not None or document["identity"].get("modName") is not None:
        raise RuntimeError("QUALIFY requires automatic display increments and default mod names")
    if document["identity"].get("guid") is not None:
        raise RuntimeError("QUALIFY requires the stable author+character GUID allocator")
    if any(slot["maker"].get("listId") is not None for slot in document["slots"]):
        raise RuntimeError("QUALIFY requires automatic, transactional Maker list IDs")

    staged_test_log = attempt_stage / test_log_path.name
    staged_benchmark = attempt_stage / benchmark_path.name
    staged_qualification = attempt_stage / qualification_path.name
    staged_release = attempt_stage / release_path.name
    tests = _run_tests(attempt_stage)
    if Path(tests["log"]["path"]).resolve() != staged_test_log.resolve():
        raise RuntimeError("Qualification test log escaped its attempt staging directory")
    tests = copy.deepcopy(tests)
    tests["log"] = _future_pin(staged_test_log, test_log_path)
    real_profile = _validate_real_profile(document)
    negative = _negative_r005_substitution(document)
    fixture_pin = document["qualification"]["fixtureSet"]
    require_file(Path(fixture_pin["path"]), sha256=fixture_pin["sha256"], label="ACCESSORY_CLOTHES fixture")
    fixture_document = load_job(Path(fixture_pin["path"]))
    if fixture_document["_jobSha256"] != fixture_pin["sha256"]:
        raise RuntimeError("ACCESSORY_CLOTHES fixture changed between qualification load and execution")
    if fixture_document["execution"]["operation"] != "BUILD" or fixture_document["execution"].get("deploy") is True:
        raise RuntimeError("ACCESSORY_CLOTHES qualification fixture must be a no-deploy BUILD job")
    if not any(slot["route"] == "ACCESSORY_CLOTHES" for slot in fixture_document["slots"]):
        raise RuntimeError("Qualification fixture does not exercise ACCESSORY_CLOTHES")
    fixture_start = time.perf_counter()
    fixture_result = build_runner(copy.deepcopy(fixture_document))
    fixture_seconds = time.perf_counter() - fixture_start
    fixture_receipt = _read_build_receipt(fixture_result)
    if fixture_receipt.get("deployment") is not None:
        raise RuntimeError("ACCESSORY_CLOTHES qualification fixture deployed into the game")

    builds: list[tuple[dict[str, Any], dict[str, Any], float]] = []
    for _ordinal in range(int(document["qualification"]["requiredRealBuilds"])):
        build_document = copy.deepcopy(document)
        start = time.perf_counter()
        result = build_runner(build_document)
        wall = time.perf_counter() - start
        builds.append((result, _read_build_receipt(result), wall))
    summaries = [
        _assert_build(document=document, result=result, receipt=receipt, wall_seconds=wall)
        for result, receipt, wall in builds
    ]
    first_receipt = builds[0][1]
    second_receipt = builds[1][1]
    first_identity = first_receipt["identity"]
    second_identity = second_receipt["identity"]
    if first_identity["guid"] != second_identity["guid"]:
        raise RuntimeError("Stable GUID changed across the two real builds")
    if int(second_identity["increment"]) != int(first_identity["increment"]) + 1:
        raise RuntimeError("Real build display increments are not consecutive")
    expected_first = "【openkk】" + document["identity"]["character"] + str(first_identity["increment"])
    expected_second = "【openkk】" + document["identity"]["character"] + str(second_identity["increment"])
    if first_identity["modName"] != expected_first or second_identity["modName"] != expected_second:
        raise RuntimeError("Default openkk mod naming contract changed")
    categories = {slot["id"]: str(slot["maker"]["category"]) for slot in document["slots"]}
    first_ids = {(categories[slot_id], int(value)) for slot_id, value in first_identity["listIds"].items()}
    second_ids = {(categories[slot_id], int(value)) for slot_id, value in second_identity["listIds"].items()}
    if first_ids & second_ids:
        raise RuntimeError("Transactional Maker list IDs overlap across real builds")
    first_signature = _semantic_signature(document, first_receipt)
    second_signature = _semantic_signature(document, second_receipt)
    if first_signature != second_signature:
        raise RuntimeError("Two real builds differ in structure/state/material/component semantics")
    if Path(builds[0][0]["zipmod"]["path"]).resolve() == Path(builds[1][0]["zipmod"]["path"]).resolve():
        raise RuntimeError("Two real builds did not publish fresh distinct outputs")

    benchmark = {
        "schema": "kkchara.p3-to-zipmod-fast-pipeline-benchmark.v1",
        "status": "PASS_FAST_PIPELINE_TWO_REAL_BUILDS_WITHIN_120_SECONDS_V001",
        "initialFullIndexExcluded": True,
        "fixtureWallSeconds": round(fixture_seconds, 6),
        "builds": summaries,
        "stableGuid": first_identity["guid"],
        "increments": [first_identity["increment"], second_identity["increment"]],
        "listIdsDisjoint": True,
        "semanticSignatureEqual": True,
        "semanticSignatureSha256": summaries[0]["signatureSha256"],
    }
    atomic_json_new(staged_benchmark, benchmark)
    benchmark_pin = _future_pin(staged_benchmark, benchmark_path)
    qualification = {
        "schema": "kkchara.p3-to-zipmod-fast-pipeline-qualification.v1",
        "status": TERMINAL,
        "job": {"path": document["_jobPath"], "sha256": document["_jobSha256"]},
        "tests": tests,
        "r005SubstitutionNegative": negative,
        "realBuildProfile": {**document["qualification"]["realBuildProfile"], "profile": real_profile},
        "accessoryClothesFixture": {
            "job": document["qualification"]["fixtureSet"],
            "result": fixture_result,
            "wallSeconds": round(fixture_seconds, 6),
        },
        "realBuilds": summaries,
        "benchmark": benchmark_pin,
        "stableGuidAcrossBuilds": True,
        "automaticIncrementsConsecutive": True,
        "makerListIdsDisjoint": True,
        "semanticEquivalence": True,
        "gameDeploymentPerformed": False,
    }
    atomic_json_new(staged_qualification, qualification)
    qualification_pin = _future_pin(staged_qualification, qualification_path)
    _assert_release_snapshot(release_snapshot, phase="post-qualification")
    release = build_ready_manifest(
        tool_root=TOOL_ROOT,
        release_files=release_snapshot,
        tests=tests,
        fixture_result=fixture_result,
        real_builds=summaries,
        qualification_pin=qualification_pin,
        benchmark_pin=benchmark_pin,
    )
    atomic_json_new(staged_release, release)
    release_pin = _future_pin(staged_release, release_path)
    result = {
        "status": TERMINAL,
        # These pins were computed from the staged bytes and are verified again
        # by the publication transaction.  No final-path I/O is needed after
        # READY commits.
        "qualification": qualification_pin,
        "benchmark": benchmark_pin,
        "releaseManifest": release_pin,
        "realBuilds": summaries,
    }
    _publish_qualification_files(
        [
            (staged_test_log, test_log_path, tests["log"]["sha256"]),
            (staged_benchmark, benchmark_path, benchmark_pin["sha256"]),
            (staged_qualification, qualification_path, qualification_pin["sha256"]),
            # READY is deliberately the last externally visible authority.
            (staged_release, release_path, release_pin["sha256"]),
        ],
        before_ready=lambda: _assert_release_snapshot(
            release_snapshot,
            phase="pre-READY publication",
        ),
    )
    return result


def run_qualification(
    *, document: dict[str, Any], load_job: Callable[[Path], dict[str, Any]],
    build_runner: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    output_directory = Path(document["paths"]["outputDirectory"]).resolve()
    output_directory.mkdir(parents=True, exist_ok=True)
    test_log_path = output_directory / "release-qualification-tests-v001.log"
    qualification_path = output_directory / "release-qualification-v001.json"
    benchmark_path = output_directory / "release-benchmark-v001.json"
    release_path = TOOL_ROOT / "release-manifest-v001.json"
    final_paths = (test_log_path, qualification_path, benchmark_path, release_path)
    for path in final_paths:
        if path.exists():
            raise FileExistsError(f"Refusing to overwrite release authority: {path}")
    if not path_on_same_volume(output_directory, TOOL_ROOT):
        raise RuntimeError("Qualification output and READY authority must remain on one volume")
    release_snapshot = _release_files()

    attempt_parent = output_directory / ".qualification-attempts-v001"
    attempt_stage = same_volume_temp(
        attempt_parent,
        "attempt-" + str(document["_jobSha256"])[:12].casefold() + "-",
    )
    committed = False
    try:
        result = _run_qualification_attempt(
            document=document,
            load_job=load_job,
            build_runner=build_runner,
            output_directory=output_directory,
            attempt_stage=attempt_stage,
            test_log_path=test_log_path,
            benchmark_path=benchmark_path,
            qualification_path=qualification_path,
            release_path=release_path,
            release_snapshot=release_snapshot,
        )
        committed = True
        return result
    finally:
        if committed:
            # READY is already the final authority; an empty-directory cleanup
            # failure must not turn that committed PASS into a reported failure.
            try:
                _cleanup_qualification_attempt(attempt_stage, attempt_parent)
            except Exception:
                pass
        else:
            _cleanup_qualification_attempt(attempt_stage, attempt_parent)
