from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .dependency_v001 import SCHEMA as DEPENDENCY_SCHEMA
from .dependency_v001 import STATUS as DEPENDENCY_STATUS
from .dependency_v001 import REQUIRED_IDS as REQUIRED_DEPENDENCY_IDS
from .schema_shape_v001 import enforce_no_unknown_properties
from .util import is_within, read_json, require_file, sha256_file


TOOL_ROOT = Path(__file__).resolve().parents[1]
RELEASE_PATH = TOOL_ROOT / "release-manifest-v001.json"
RELEASE_SCHEMA_PATH = TOOL_ROOT / "schema" / "kkchara-p3-to-zipmod-fast-pipeline-release-manifest.v1.schema.json"
JOB_SCHEMA_PATH = TOOL_ROOT / "schema" / "kkchara-p3-to-zipmod-fast-pipeline-job.v1.schema.json"
PUBLIC_ENTRY_PATH = TOOL_ROOT / "kkchara_p3_to_zipmod_fast_v001.py"
DEPENDENCY_MANIFEST_PATH = TOOL_ROOT / "dependency-manifest-v001.json"
DOCUMENTATION_PATH = TOOL_ROOT / "README.md"

RELEASE_SCHEMA = "kkchara.p3-to-zipmod-fast-pipeline-release-manifest.v1"
RELEASE_STATUS = "READY_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_V001"
QUALIFICATION_TERMINAL = "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_QUALIFICATION_V001"
DEPENDENCY_CLOSURE_STATUS = "PASS_FAST_PIPELINE_DEPENDENCY_CLOSURE_V001"


def process_budget() -> dict[str, Any]:
    return {
        "maxBlenderProcessesPerBuild": 1,
        "maxSb3UtilityScriptProcessesPerBuild": 1,
        "maxUnityProcessesPerBuild": 1,
        "maxSecondsPerRealBuildAfterEstablishedIndex": 120,
        "initialFullIndexExcluded": True,
    }


def fixed_contracts() -> dict[str, Any]:
    return {
        "normalHalfOneRig": True,
        "normalHalfOneMakerEntry": True,
        "runtimeSummaryShape": ["parent", "rootPolicy", "implantCount", "dynamicBoneCount"],
        "filesystemPathsAbsolute": True,
        "slotIdsSafeAsciiTokens": True,
        "mainABSafeRelativeWithoutAbdataPrefix": True,
        "listZipPathBeneathAbdataList": True,
        "stableGuidOwner": "CASEFOLDED_AUTHOR_PLUS_CHARACTER_ACROSS_INCREMENTS",
        "localRootP3": "R006_AXIS_NEUTRAL",
        "localRootRendererHost": "IDENTITY",
        "runtimeRotationCompensation": [0, 0, 0],
        "localRootP5": "SELF_CONTAINED_NO_IMPLANTS",
        "bridge": "V008_PLACEHOLDER_ONLY_CLEANUP_PRESERVE_DYNAMICBONECOLLIDER",
        "p5DerivedRendererBounds": {
            "policy": "FIXED_ABSOLUTE_PER_COMPONENT_LE_1E-3",
            "absoluteTolerance": 0.001,
            "canonicalSnapshotBeforeMeshRead": True,
            "allGatesRequired": True,
        },
        "exactMaterial": "FULL_EXACT_V003_R006_R007",
        "residentProcessHandshake": "ONE_SB3_ONE_UNITY_START_RAW_P5_READY_EXACT_FINISH_POST_EXACT_V4_AUDIT",
        "residentUnityUntilPostExactAudit": True,
        "postExactAudit": {
            "schema": "kkchara.unity.p5-post-exact-components-audit-report.v4",
            "status": "PASS_P5_COMPONENTS_AND_P4_PAYLOAD_AFTER_EXACT_FRESH_REOPEN_V004",
        },
        "finalBundleFreshReopenPerSlot": 1,
        "finalZipmodFreshReopen": 1,
        "retainedEvidence": {
            "schema": "kkchara.fast-pipeline.retained-evidence-manifest.v1",
            "status": "PASS_FAST_PIPELINE_RETAINED_EVIDENCE_V001",
            "includes": ["reports", "p4-jobs", "unity-jobs", "logs", "resident-sb3-script"],
        },
        "failureDiagnostics": {
            "schema": "kkchara.fast-pipeline.failure-diagnostics-manifest.v1",
            "uniqueNonOverwritingDirectory": True,
            "excludesLargeIntermediateBundles": True,
        },
        "cardsIncluded": False,
        "headmodIncluded": False,
    }


def terminal_markers() -> dict[str, str]:
    return {
        "pipeline": "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_V001",
        "residentSb3": "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_SB3_V001",
        "unityBatch": "PASS_FAST_PIPELINE_UNITY_BATCH_V001",
        "qualification": QUALIFICATION_TERMINAL,
    }


def ready_permissions() -> dict[str, Any]:
    return {
        "package": True,
        "deploy": "EXPLICIT_AUTHORIZATION_AND_PROCESS_GATE_ONLY",
        "claimProduction": True,
    }


def collect_release_files(tool_root: Path = TOOL_ROOT) -> list[dict[str, Any]]:
    tool_root = tool_root.resolve()
    candidates: list[Path] = []
    for relative in (
        "README.md",
        "kkchara_p3_to_zipmod_fast_v001.py",
        "blender_batch_entry_v001.py",
        "build_sb3_process_plugin_v001.ps1",
        "generate_exusiai_qualification_jobs_v001.py",
        "dependency-manifest-v001.json",
        "release-manifest-v001.template.json",
    ):
        candidates.append(tool_root / relative)
    for root, suffixes in (
        (tool_root / "fast_pipeline_v001", {".py"}),
        (tool_root / "zipmod_index", {".py"}),
        (tool_root / "tests", {".py"}),
        (tool_root / "schema", {".json"}),
        (tool_root / "examples", {".json"}),
        (tool_root / "qualification" / "jobs", {".json"}),
        (tool_root / "sb3_plugin", {".cs", ".dll"}),
    ):
        if root.is_dir():
            candidates.extend(
                path
                for path in root.rglob("*")
                if path.is_file() and path.suffix.casefold() in suffixes
            )
    unity_assets = tool_root / "unity-project" / "Assets"
    if unity_assets.is_dir():
        # Unity GUID/reference identity is carried by .meta sidecars. Freeze
        # every static owned asset and sidecar, while leaving the deliberately
        # generated per-build workspace outside the release closure.
        candidates.extend(
            path
            for path in unity_assets.iterdir()
            if path.is_file() and path.name.casefold() != "fastpipelinegenerated.meta"
        )
        for static_root_name in ("FastPipeline", "Runtime", "Scripts"):
            static_root = unity_assets / static_root_name
            if static_root.is_dir():
                candidates.extend(path for path in static_root.rglob("*") if path.is_file())
    project_settings = tool_root / "unity-project" / "ProjectSettings"
    if project_settings.is_dir():
        candidates.extend(path for path in project_settings.rglob("*") if path.is_file())

    rows: list[dict[str, Any]] = []
    for path in sorted(set(path.resolve() for path in candidates), key=lambda item: str(item).casefold()):
        if not path.is_file():
            raise FileNotFoundError(f"Release input is missing: {path}")
        if not is_within(path, tool_root):
            raise RuntimeError(f"Release input escaped the tool root: {path}")
        rows.append(
            {
                "path": path.relative_to(tool_root).as_posix(),
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
            }
        )
    return rows


def _tree_row(rows: list[dict[str, Any]], prefix: str) -> dict[str, Any]:
    selected = [row for row in rows if str(row["path"]).startswith(prefix.rstrip("/") + "/")]
    payload = json.dumps(selected, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "path": prefix.rstrip("/"),
        "treeSha256": hashlib.sha256(payload).hexdigest().upper(),
        "fileCount": len(selected),
    }


def implementation_manifest(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_path = {str(row["path"]): dict(row) for row in rows}
    file_paths = (
        "blender_batch_entry_v001.py",
        "sb3_plugin/KKCharaFastPipelineProcessV001.dll",
        "unity-project/Assets/FastPipeline/Editor/KKCharaFastUnityBatchV001.cs",
        "unity-project/Assets/FastPipeline/Editor/KKCharaSb3P4UnityPrefabBridgeV008.cs",
        "unity-project/Assets/FastPipeline/Editor/KKCharaUnityP5ComponentsBuilderV002.cs",
    )
    missing = [path for path in file_paths if path not in by_path]
    if missing:
        raise FileNotFoundError(f"Release implementation input is missing: {missing}")
    return [
        _tree_row(rows, "fast_pipeline_v001"),
        _tree_row(rows, "zipmod_index"),
        *(by_path[path] for path in file_paths),
    ]


def _pin(path: Path) -> dict[str, Any]:
    path = path.resolve()
    return {"path": str(path), "sha256": sha256_file(path), "bytes": path.stat().st_size}


def _complete_existing_pin(row: Any, *, label: str) -> dict[str, Any]:
    if not isinstance(row, dict) or not isinstance(row.get("path"), str):
        raise RuntimeError(f"{label} must be a file pin")
    path = Path(row["path"]).resolve()
    require_file(path, sha256=str(row.get("sha256", "")), label=label)
    return _pin(path)


def build_ready_manifest(
    *,
    tool_root: Path,
    release_files: list[dict[str, Any]],
    tests: dict[str, Any],
    fixture_result: dict[str, Any],
    real_builds: list[dict[str, Any]],
    qualification_pin: dict[str, Any],
    benchmark_pin: dict[str, Any],
) -> dict[str, Any]:
    tool_root = tool_root.resolve()
    dependency_document = read_json(tool_root / "dependency-manifest-v001.json")
    dependencies = dependency_document.get("dependencies")
    if not isinstance(dependencies, list):
        raise RuntimeError("Dependency manifest has no release entry-count authority")
    fixture_receipt = _complete_existing_pin(
        fixture_result.get("receipt"),
        label="qualification fixture build receipt",
    )
    raw_real_receipts = [row.get("receipt") for row in real_builds]
    if len(raw_real_receipts) != 2 or any(not isinstance(row, dict) for row in raw_real_receipts):
        raise RuntimeError("Qualification real builds lack exactly two receipt pins")
    real_receipts = [
        _complete_existing_pin(row, label=f"qualification real build receipt {index + 1}")
        for index, row in enumerate(raw_real_receipts)
    ]
    result = {
        "schema": RELEASE_SCHEMA,
        "release": "V001",
        "status": RELEASE_STATUS,
        "productionAuthority": True,
        "releaseQualified": True,
        "authorityRoot": str(tool_root),
        "publicEntry": _pin(tool_root / "kkchara_p3_to_zipmod_fast_v001.py"),
        "jobContract": {
            "schema": "kkchara.p3-to-zipmod-fast-pipeline-job.v1",
            **_pin(tool_root / "schema" / "kkchara-p3-to-zipmod-fast-pipeline-job.v1.schema.json"),
        },
        "dependencyManifest": {
            **_pin(tool_root / "dependency-manifest-v001.json"),
            "status": DEPENDENCY_CLOSURE_STATUS,
            "entryCount": len(dependencies),
        },
        "documentation": _pin(tool_root / "README.md"),
        "implementation": implementation_manifest(release_files),
        "files": release_files,
        "processBudget": process_budget(),
        "fixedContracts": fixed_contracts(),
        "terminalMarkers": terminal_markers(),
        "qualification": {
            "status": QUALIFICATION_TERMINAL,
            "implemented": True,
            "passed": True,
            "fixtureSetShape": "ONE_SHA256_PIN_OBJECT",
            "realBuildProfileShape": "ONE_TOOL_OWNED_SHA256_PIN_OBJECT",
            "requiredRealBuilds": 2,
            "maxSecondsPerBuild": 120,
            "requireEquivalentStructureStateMaterialSemantics": True,
            "requireAccessoryClothesFixture": True,
            "requireR005SubstitutionNegative": True,
            "requireFreshOutputs": True,
            "requireNoFatalOrUnclassifiedWarnings": True,
            "requireNoGameDeployment": True,
            "unitTestReceipt": tests["log"],
            "negativeTestReceipt": qualification_pin,
            "accessoryClothesFixtureReceipt": fixture_receipt,
            "realBuildReceipts": real_receipts,
            "semanticComparisonReceipt": qualification_pin,
            "benchmarkReceipt": benchmark_pin,
            "qualificationReceipt": qualification_pin,
        },
        "permissions": ready_permissions(),
        "promotionRule": "READY_MANIFEST_IMMUTABLE_FAIL_IF_EXISTS_AND_REVERIFY_RECURSIVELY",
    }
    validate_release_manifest_shape(result, tool_root=tool_root)
    return result


def validate_release_manifest_shape(
    document: dict[str, Any], *, tool_root: Path = TOOL_ROOT,
) -> None:
    tool_root = tool_root.resolve()
    enforce_no_unknown_properties(
        document,
        read_json(
            tool_root
            / "schema"
            / "kkchara-p3-to-zipmod-fast-pipeline-release-manifest.v1.schema.json"
        ),
        label="releaseManifest",
    )


def _validated_pin(
    row: Any,
    *,
    tool_root: Path,
    label: str,
    expected_path: Path | None = None,
) -> dict[str, Any]:
    if not isinstance(row, dict):
        raise RuntimeError(f"READY {label} must be a pin object")
    if not {"path", "sha256", "bytes"}.issubset(row):
        raise RuntimeError(f"READY {label} lacks path/SHA-256/byte-size authority")
    raw = row.get("path")
    if not isinstance(raw, str) or not raw:
        raise RuntimeError(f"READY {label} has no path")
    path = Path(raw)
    if not path.is_absolute():
        path = tool_root / path
    path = path.resolve()
    if expected_path is not None and str(path).casefold() != str(expected_path.resolve()).casefold():
        raise RuntimeError(f"READY {label} points to the wrong authority: {path}")
    require_file(path, sha256=str(row.get("sha256", "")), label=f"READY {label}")
    declared_bytes = row.get("bytes")
    if (
        isinstance(declared_bytes, bool)
        or not isinstance(declared_bytes, int)
        or path.stat().st_size != declared_bytes
    ):
        raise RuntimeError(f"READY {label} byte-size authority changed: {path}")
    return {"path": str(path), "sha256": sha256_file(path), "bytes": path.stat().st_size}


def validate_ready_release(
    *,
    tool_root: Path = TOOL_ROOT,
    manifest_path: Path | None = None,
    expected_manifest_sha256: str | None = None,
) -> dict[str, Any]:
    tool_root = tool_root.resolve()
    manifest_path = (manifest_path or (tool_root / "release-manifest-v001.json")).resolve()
    expected_release_path = (tool_root / "release-manifest-v001.json").resolve()
    if str(manifest_path).casefold() != str(expected_release_path).casefold():
        raise RuntimeError("Public execution requires the tool-root READY manifest")
    require_file(manifest_path, sha256=expected_manifest_sha256, label="READY release manifest")
    document = read_json(manifest_path)
    validate_release_manifest_shape(document, tool_root=tool_root)
    if (
        document.get("schema") != RELEASE_SCHEMA
        or document.get("release") != "V001"
        or document.get("status") != RELEASE_STATUS
        or document.get("productionAuthority") is not True
        or document.get("releaseQualified") is not True
    ):
        raise RuntimeError("Public execution requires the qualified READY V001 release authority")
    authority_root = document.get("authorityRoot")
    if not isinstance(authority_root, str) or str(Path(authority_root).resolve()).casefold() != str(tool_root).casefold():
        raise RuntimeError("READY release authorityRoot differs from the executing tool root")

    public_entry = _validated_pin(
        document.get("publicEntry"),
        tool_root=tool_root,
        label="public entry",
        expected_path=tool_root / "kkchara_p3_to_zipmod_fast_v001.py",
    )
    job_contract = document.get("jobContract")
    if not isinstance(job_contract, dict) or job_contract.get("schema") != "kkchara.p3-to-zipmod-fast-pipeline-job.v1":
        raise RuntimeError("READY job contract schema is not the public V1 contract")
    job_pin = _validated_pin(
        job_contract,
        tool_root=tool_root,
        label="job contract",
        expected_path=tool_root / "schema" / "kkchara-p3-to-zipmod-fast-pipeline-job.v1.schema.json",
    )
    dependency = document.get("dependencyManifest")
    dependency_pin = _validated_pin(
        dependency,
        tool_root=tool_root,
        label="dependency manifest",
        expected_path=tool_root / "dependency-manifest-v001.json",
    )
    dependency_document = read_json(Path(dependency_pin["path"]))
    dependencies = dependency_document.get("dependencies")
    dependency_ids = {
        row.get("id")
        for row in dependencies
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    } if isinstance(dependencies, list) else set()
    if (
        not isinstance(dependency, dict)
        or dependency.get("status") != DEPENDENCY_CLOSURE_STATUS
        or dependency_document.get("schema") != DEPENDENCY_SCHEMA
        or dependency_document.get("status") != DEPENDENCY_STATUS
        or not isinstance(dependencies, list)
        or dependency.get("entryCount") != len(dependencies)
        or len(dependencies) != len(REQUIRED_DEPENDENCY_IDS)
        or dependency_ids != set(REQUIRED_DEPENDENCY_IDS)
    ):
        raise RuntimeError("READY dependency-manifest status/count closure changed")
    documentation = _validated_pin(
        document.get("documentation"),
        tool_root=tool_root,
        label="documentation",
        expected_path=tool_root / "README.md",
    )

    current_files = collect_release_files(tool_root)
    if document.get("files") != current_files:
        raise RuntimeError("READY recursive release-file closure changed")
    if document.get("implementation") != implementation_manifest(current_files):
        raise RuntimeError("READY implementation tree/file closure changed")
    if document.get("processBudget") != process_budget():
        raise RuntimeError("READY process-budget contract changed")
    if document.get("fixedContracts") != fixed_contracts():
        raise RuntimeError("READY fixed-contract declaration changed")
    if document.get("terminalMarkers") != terminal_markers():
        raise RuntimeError("READY terminal-marker declaration changed")
    if document.get("permissions") != ready_permissions():
        raise RuntimeError("READY permissions changed")
    if document.get("promotionRule") != "READY_MANIFEST_IMMUTABLE_FAIL_IF_EXISTS_AND_REVERIFY_RECURSIVELY":
        raise RuntimeError("READY immutability/promotion rule changed")

    qualification = document.get("qualification")
    if not isinstance(qualification, dict):
        raise RuntimeError("READY qualification evidence is missing")
    expected_qualification_fields = {
        "status": QUALIFICATION_TERMINAL,
        "implemented": True,
        "passed": True,
        "fixtureSetShape": "ONE_SHA256_PIN_OBJECT",
        "realBuildProfileShape": "ONE_TOOL_OWNED_SHA256_PIN_OBJECT",
        "requiredRealBuilds": 2,
        "maxSecondsPerBuild": 120,
        "requireEquivalentStructureStateMaterialSemantics": True,
        "requireAccessoryClothesFixture": True,
        "requireR005SubstitutionNegative": True,
        "requireFreshOutputs": True,
        "requireNoFatalOrUnclassifiedWarnings": True,
        "requireNoGameDeployment": True,
    }
    for key, expected in expected_qualification_fields.items():
        if qualification.get(key) != expected:
            raise RuntimeError(f"READY qualification gate changed: {key}")
    qualification_pins: dict[str, dict[str, Any]] = {}
    for key in (
        "unitTestReceipt",
        "negativeTestReceipt",
        "accessoryClothesFixtureReceipt",
        "semanticComparisonReceipt",
        "benchmarkReceipt",
        "qualificationReceipt",
    ):
        qualification_pins[key] = _validated_pin(
            qualification.get(key),
            tool_root=tool_root,
            label=f"qualification.{key}",
        )
    real_receipts = qualification.get("realBuildReceipts")
    if not isinstance(real_receipts, list) or len(real_receipts) != 2:
        raise RuntimeError("READY qualification requires exactly two real-build receipt pins")
    for index, row in enumerate(real_receipts):
        _validated_pin(row, tool_root=tool_root, label=f"qualification.realBuildReceipts[{index}]")
    qualification_document = read_json(Path(qualification_pins["qualificationReceipt"]["path"]))
    benchmark_document = read_json(Path(qualification_pins["benchmarkReceipt"]["path"]))
    if (
        qualification_pins["negativeTestReceipt"] != qualification_pins["qualificationReceipt"]
        or qualification_pins["semanticComparisonReceipt"] != qualification_pins["qualificationReceipt"]
    ):
        raise RuntimeError("READY negative/semantic gates are not pinned to the qualification authority")
    if qualification_document.get("status") != QUALIFICATION_TERMINAL:
        raise RuntimeError("READY qualification receipt terminal changed")
    if benchmark_document.get("status") != "PASS_FAST_PIPELINE_TWO_REAL_BUILDS_WITHIN_120_SECONDS_V001":
        raise RuntimeError("READY qualification benchmark terminal changed")

    manifest_pin = _pin(manifest_path)
    return {
        "status": RELEASE_STATUS,
        "manifest": manifest_pin,
        "publicEntry": public_entry,
        "jobContract": {"schema": job_contract["schema"], **job_pin},
        "dependencyManifest": dependency_pin,
        "documentation": documentation,
    }
