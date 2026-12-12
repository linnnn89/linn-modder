from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any


TOOL_ROOT = Path(__file__).resolve().parent
PREDECESSOR_RUNNER = TOOL_ROOT / "apply_material_appearance_closure_v003_r006_r005.py"
PREDECESSOR_RUNNER_SHA256 = "B28665780474F7EDAFBC41869538F8A4A5D401D4FE372700B4E77D38C530E904"
PREDECESSOR_MANIFEST = TOOL_ROOT / "release-manifest-v005.json"
PREDECESSOR_MANIFEST_SHA256 = "B9CF8E0541420C0CDC814855D1C3A9DC224E2E3D9826D6939EE25CDADF8CC5F4"

COMPATIBILITY_RELEASE = "KKCharaExactMaterialClosureV003R006R006"
AUTHORITY_FIELD = "monoBehaviourHydrationAuthority"
P5_AUTHORITY_SCHEMA = "kkchara.unity.p5-native-component-output-authority.v5"
P5_AUTHORITY_STATUS = "PASS_P5_NATIVE_COMPONENT_OUTPUT_AUTHORITY_V005"
P4_COMPLETION_SCHEMA = "kkchara.p4-completion-terminal-receipt.v4"
P4_COMPLETION_STATUSES = {
    "READY_FOR_BRIDGE_RUNTIME_TEST_CANDIDATE_NOT_P4_ACCEPTED",
    "PASS_P41_P42_EXACT_APPEARANCE_READY_FOR_BRIDGE_OR_P5_NOT_PACKAGED_NOT_DEPLOYED",
}
BRIDGE_STATUS = "PASS_SB3_P4_TO_UNITY_PREFAB_STRUCTURAL_BRIDGE_REQUIRES_EXACT_MATERIAL_CLOSURE"
COMPONENT_JOB_SCHEMA = "kkchara.unity.p5-components-job.v2"
COMPONENT_REPORT_SCHEMA = "kkchara.unity.p5-components-build-report.v2"
COMPONENT_REPORT_STATUS = "PASS_P5_COMPONENTS_NATIVE_CLR_FRESH_REOPEN_REQUIRES_EXACT_MATERIAL_CLOSURE"
ROUTE_CLOTHING = "CLOTHING_V008"
ROUTE_ACCESSORY = "ACCESSORY_V014"

STRUCTURE_IDENTITIES = {
    ROUTE_CLOTHING: (
        "kkchara.kklive.p4-structure-authority-result.v4.v010",
        "READY_KKLIVE_P4_V4_CLOSED_STRUCTURE_AUTHORITY_V010",
    ),
    ROUTE_ACCESSORY: (
        "kkchara.accessory.runtime-parent-result.v014",
        "PASS_OFFLINE_P4_ACCESSORY_RUNTIME_PARENT_AND_LIFECYCLE_V014_PENDING_CLEAN_GAME",
    ),
}
FACT_FIELDS = {
    "expectedRootName",
    "rendererCount",
    "animatorCount",
    "chaClothesCount",
    "chaAccessoryCount",
    "chaCustomHairCount",
    "rendNormal01Count",
    "rendNormal02Count",
}
P5_AUTHORITY_FIELDS = {
    "schema",
    "status",
    "componentJob",
    "componentReport",
    "finalBundle",
    "upstreamP4CompletionReceipt",
    "upstreamBridgeReceipt",
    "upstreamStructureAuthority",
    "structureRoute",
    "structureFacts",
    "exactMaterialClosureCompleted",
    "p4StructuralPayloadPreserved",
    "modelScaleMutationPerformed",
    "packageAllowed",
    "deployAllowed",
    "productionAuthority",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _load_predecessor():
    if not PREDECESSOR_RUNNER.is_file() or _sha256(PREDECESSOR_RUNNER) != PREDECESSOR_RUNNER_SHA256:
        raise RuntimeError("Pinned ExactMaterial R006R005 predecessor is missing or changed")
    if not PREDECESSOR_MANIFEST.is_file() or _sha256(PREDECESSOR_MANIFEST) != PREDECESSOR_MANIFEST_SHA256:
        raise RuntimeError("Pinned ExactMaterial R006R005 manifest is missing or changed")
    spec = importlib.util.spec_from_file_location("kkchara_exact_material_r006_r006_base", PREDECESSOR_RUNNER)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load pinned ExactMaterial R006R005 predecessor")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_r005 = _load_predecessor()
_base = _r005._base
_r004_validate_job = _r005._predecessor_validate_job


def _read_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return value


def _path(value: Any, field: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty path")
    return Path(value).expanduser().resolve()


def _sha(value: Any, field: str) -> str:
    token = str(value or "").upper()
    if not re.fullmatch(r"[0-9A-F]{64}", token):
        raise ValueError(f"{field} must be an uppercase SHA256")
    return token


def _pin(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"path", "sha256", "bytes"}:
        raise ValueError(f"{field} must be a closed path/SHA256/bytes pin")
    path = _path(value.get("path"), f"{field}.path")
    digest = _sha(value.get("sha256"), f"{field}.sha256")
    size = value.get("bytes")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise ValueError(f"{field}.bytes is invalid")
    if not path.is_file():
        raise FileNotFoundError(f"{field} is missing: {path}")
    if path.stat().st_size != size or _sha256(path) != digest:
        raise ValueError(f"{field} content changed")
    return {"path": str(path), "sha256": digest, "bytes": size}


def _same_pin(left: Any, right: dict[str, Any], field: str) -> None:
    candidate = _pin(left, field)
    if candidate != right:
        raise ValueError(f"{field} does not match its upstream authority pin")


def _bundle_identity(value: Any, field: str) -> dict[str, Any]:
    return _pin(value, field)


def _facts(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != FACT_FIELDS:
        raise ValueError("P5 structureFacts fields are not closed")
    root = value.get("expectedRootName")
    if not isinstance(root, str) or not root:
        raise ValueError("P5 structureFacts.expectedRootName is invalid")
    result: dict[str, Any] = {"expectedRootName": root}
    for field in FACT_FIELDS - {"expectedRootName"}:
        number = value.get(field)
        if not isinstance(number, int) or isinstance(number, bool) or number < 0:
            raise ValueError(f"P5 structureFacts.{field} is invalid")
        result[field] = number
    if result["rendererCount"] <= 0 or result["animatorCount"] != 0:
        raise ValueError("P5 structureFacts renderer/Animator policy is invalid")
    return result


def _pin_from_completion(value: Any, field: str) -> dict[str, Any]:
    return _pin(value, field)


def _validate_route_facts(route: str, facts: dict[str, Any]) -> None:
    if route == ROUTE_CLOTHING:
        if (
            facts["chaClothesCount"] != 1
            or facts["chaAccessoryCount"] != 0
            or facts["chaCustomHairCount"] != 0
            or facts["rendNormal01Count"] != 1
            or facts["rendNormal02Count"] not in {0, 1}
        ):
            raise ValueError("CLOTHING_V008 lifecycle facts are inconsistent")
        return
    if route == ROUTE_ACCESSORY:
        if (
            facts["chaClothesCount"] != 0
            or facts["chaAccessoryCount"] + facts["chaCustomHairCount"] != 1
            or facts["rendNormal01Count"] != 0
            or facts["rendNormal02Count"] != 0
        ):
            raise ValueError("ACCESSORY_V014 lifecycle facts are inconsistent")
        return
    raise ValueError("P5 structureRoute is unsupported")


def _validate_p5_authority(authority: dict[str, Any]) -> dict[str, Any]:
    if set(authority) != P5_AUTHORITY_FIELDS:
        raise ValueError("P5 native component authority v5 fields are not closed")
    if authority.get("schema") != P5_AUTHORITY_SCHEMA or authority.get("status") != P5_AUTHORITY_STATUS:
        raise ValueError("P5 native component authority v5 identity changed")
    if (
        authority.get("exactMaterialClosureCompleted") is not False
        or authority.get("p4StructuralPayloadPreserved") is not True
        or authority.get("modelScaleMutationPerformed") is not False
        or authority.get("packageAllowed") is not False
        or authority.get("deployAllowed") is not False
        or authority.get("productionAuthority") is not False
    ):
        raise ValueError("P5 native component authority crossed its boundary")

    component_job_pin = _pin(authority.get("componentJob"), "authority.componentJob")
    component_report_pin = _pin(authority.get("componentReport"), "authority.componentReport")
    final_bundle = _bundle_identity(authority.get("finalBundle"), "authority.finalBundle")
    completion_pin = _pin(authority.get("upstreamP4CompletionReceipt"), "authority.upstreamP4CompletionReceipt")
    bridge_pin = _pin(authority.get("upstreamBridgeReceipt"), "authority.upstreamBridgeReceipt")
    structure_pin = _pin(authority.get("upstreamStructureAuthority"), "authority.upstreamStructureAuthority")
    route = authority.get("structureRoute")
    facts = _facts(authority.get("structureFacts"))
    _validate_route_facts(route, facts)

    completion = _read_object(Path(completion_pin["path"]))
    if completion.get("schema") != P4_COMPLETION_SCHEMA or completion.get("status") not in P4_COMPLETION_STATUSES:
        raise ValueError("P4 completion receipt identity changed")
    if completion.get("structureRoute") != route:
        raise ValueError("P4 completion route differs from P5 authority")
    if completion.get("packageAllowed") is not False or completion.get("deployAllowed") is not False:
        raise ValueError("P4 completion receipt illegally authorizes package/deploy")
    if completion.get("p5Allowed") is not True and completion.get("runtimeTestP5Allowed") is not True:
        raise ValueError("P4 completion receipt does not authorize this P5 route")

    structure_closure = completion.get("structureAuthority")
    if not isinstance(structure_closure, dict):
        raise ValueError("P4 completion receipt lacks structureAuthority")
    _same_pin(structure_closure.get("receipt"), structure_pin, "completion.structureAuthority.receipt")
    expected_structure = STRUCTURE_IDENTITIES[route]
    if structure_closure.get("schema") != expected_structure[0] or structure_closure.get("status") != expected_structure[1]:
        raise ValueError("P4 structure authority schema/status differs from route")
    structure = _read_object(Path(structure_pin["path"]))
    if structure.get("schema") != expected_structure[0] or structure.get("status") != expected_structure[1]:
        raise ValueError("Pinned P4 structure authority identity changed")

    bridge_job_pin = _pin_from_completion(completion.get("bridgeJob"), "completion.bridgeJob")
    bridge_job = _read_object(Path(bridge_job_pin["path"]))
    bridge = _read_object(Path(bridge_pin["path"]))
    if bridge.get("status") != BRIDGE_STATUS:
        raise ValueError("Bridge receipt status changed")
    if _path(bridge_job.get("reportPath"), "bridgeJob.reportPath") != Path(bridge_pin["path"]):
        raise ValueError("P4 completion bridge job points to another report")
    if bridge.get("modelScaleMutationPerformed") is not False:
        raise ValueError("Bridge receipt reports model scaling")
    for proof in (
        "hierarchyAndP4PayloadPreserved",
        "meshPayloadPreserved",
        "freshPrefabReopenPassed",
        "freshProbeBundleReopenPassed",
        "chaLifecyclePointersPreserved",
        "materialAppearanceClosureRequired",
    ):
        if bridge.get(proof) is not True:
            raise ValueError(f"Bridge receipt lacks proof: {proof}")

    completed_bundle = completion.get("exactMaterial", {}).get("completedBundle")
    completed_bundle_pin = _bundle_identity(completed_bundle, "completion.exactMaterial.completedBundle")
    if _path(bridge.get("inputBundle"), "bridge.inputBundle") != Path(completed_bundle_pin["path"]):
        raise ValueError("Bridge input is not the completed P4 Exact bundle")
    if _sha(bridge.get("inputBundleSha256"), "bridge.inputBundleSha256") != completed_bundle_pin["sha256"]:
        raise ValueError("Bridge input hash differs from completed P4 Exact bundle")

    bridge_fact_fields = {
        "expectedRootName": "expectedRootName",
        "rendererCount": "rendererCount",
        "animatorCount": "animatorCount",
        "chaClothesCount": "chaClothesCount",
        "chaAccessoryCount": "chaAccessoryCount",
        "chaCustomHairCount": "chaCustomHairCount",
        "rendNormal01Count": "rendNormal01Count",
        "rendNormal02Count": "rendNormal02Count",
    }
    for fact, bridge_field in bridge_fact_fields.items():
        if bridge.get(bridge_field) != facts[fact]:
            raise ValueError(f"Bridge receipt differs from P5 structureFacts.{fact}")
    bridge_job_fact_fields = {
        "expectedRootName": "expectedRootName",
        "rendererCount": "expectedRendererCount",
        "animatorCount": "expectedAnimatorCount",
        "chaClothesCount": "expectedChaClothesCount",
        "chaAccessoryCount": "expectedChaAccessoryCount",
        "chaCustomHairCount": "expectedChaCustomHairCount",
        "rendNormal01Count": "expectedRendNormal01Count",
        "rendNormal02Count": "expectedRendNormal02Count",
    }
    for fact, bridge_field in bridge_job_fact_fields.items():
        if bridge_job.get(bridge_field) != facts[fact]:
            raise ValueError(f"Bridge job differs from P5 structureFacts.{fact}")

    component_job = _read_object(Path(component_job_pin["path"]))
    if component_job.get("schema") != COMPONENT_JOB_SCHEMA or component_job.get("stage") != "P5_COMPONENTS_RAW":
        raise ValueError("P5 component job identity changed")
    if component_job.get("expectedRootName") != facts["expectedRootName"]:
        raise ValueError("P5 component job root differs from structure facts")
    component_fact_fields = {
        "rendererCount": "expectedRendererCount",
        "animatorCount": "expectedAnimatorCount",
        "chaClothesCount": "expectedChaClothesCount",
        "chaAccessoryCount": "expectedChaAccessoryCount",
        "chaCustomHairCount": "expectedChaCustomHairCount",
    }
    for fact, component_field in component_fact_fields.items():
        if component_job.get(component_field) != facts[fact]:
            raise ValueError(f"P5 component job differs from structureFacts.{fact}")
    if component_job.get("inputPrefabAsset") != bridge.get("outputPrefabAsset"):
        raise ValueError("P5 component job does not consume the Bridge prefab")
    if _sha(component_job.get("inputPrefabSha256"), "componentJob.inputPrefabSha256") != _sha(
        bridge.get("outputPrefabSha256"), "bridge.outputPrefabSha256"
    ):
        raise ValueError("P5 component job prefab hash differs from Bridge")

    component_report = _read_object(Path(component_report_pin["path"]))
    if component_report.get("schema") != COMPONENT_REPORT_SCHEMA or component_report.get("status") != COMPONENT_REPORT_STATUS:
        raise ValueError("P5 component report identity changed")
    if _path(component_report.get("job"), "componentReport.job") != Path(component_job_pin["path"]):
        raise ValueError("P5 component report references another job")
    if _path(component_report.get("outputBundle"), "componentReport.outputBundle") != Path(final_bundle["path"]):
        raise ValueError("P5 component report output differs from finalBundle")
    if _sha(component_report.get("outputBundleSha256"), "componentReport.outputBundleSha256") != final_bundle["sha256"]:
        raise ValueError("P5 component report output hash differs from finalBundle")
    for fact, report_field in {
        "rendererCount": "rendererCount",
        "animatorCount": "animatorCount",
        "chaClothesCount": "chaClothesCount",
        "chaAccessoryCount": "chaAccessoryCount",
        "chaCustomHairCount": "chaCustomHairCount",
    }.items():
        if component_report.get(report_field) != facts[fact]:
            raise ValueError(f"P5 component report differs from structureFacts.{fact}")
    if component_report.get("p4StructuralPayloadPreserved") is not True or component_report.get("modelScaleMutationPerformed") is not False:
        raise ValueError("P5 component report violated the structural boundary")

    return {
        "route": route,
        "facts": facts,
        "completion": completion_pin,
        "bridge": bridge_pin,
        "structure": structure_pin,
        "componentJob": component_job_pin,
        "componentReport": component_report_pin,
        "finalBundle": final_bundle,
    }


def _validate_hydration_authority(document: dict[str, Any], audit: dict[str, Any]) -> dict[str, Any]:
    _r005._require_empty_diagnostics(audit)
    authority_result = _read_object(Path(audit["inputAuthorityResult"]))
    if authority_result.get("schema") != P5_AUTHORITY_SCHEMA:
        return _r005._validate_hydration_authority(document, audit)

    closure = _validate_p5_authority(authority_result)
    declared = document.get(AUTHORITY_FIELD)
    if closure["route"] == ROUTE_ACCESSORY:
        authority = _r005._verified_hydrator(declared)
        required = True
        route_label = "P5_ACCESSORY_V014"
    else:
        if declared != {"mode": _r005.NO_HYDRATION_MODE}:
            raise ValueError("P5 CLOTHING_V008 ExactMaterial jobs must declare hydration mode NONE")
        authority = {"mode": _r005.NO_HYDRATION_MODE}
        required = False
        route_label = "P5_CLOTHING_V008"
    return {
        "route": route_label,
        "authority": authority,
        "targetFreshOpenHydrationRequired": required,
        "p5AuthorityClosure": closure,
    }


def validate_job(path: Path, *, require_outputs_absent: bool = True) -> dict[str, Any]:
    path = path.resolve()
    audit = _r004_validate_job(path, require_outputs_absent=require_outputs_absent)
    document = _read_object(path)
    hydration = _validate_hydration_authority(document, audit)
    audit[AUTHORITY_FIELD] = hydration["authority"]
    audit["hydrationRoute"] = hydration["route"]
    audit["targetFreshOpenHydrationRequired"] = hydration["targetFreshOpenHydrationRequired"]
    if "p5AuthorityClosure" in hydration:
        audit["p5AuthorityClosure"] = hydration["p5AuthorityClosure"]
        audit["p5AuthorityV5Verified"] = True
    audit["compatibilityRelease"] = COMPATIBILITY_RELEASE
    audit["allSb3FailedDiagnosticsRemainFatal"] = True
    audit["materialFingerprintCullRendererAuditsUnchanged"] = True
    return audit


_base.validate_job = validate_job
_base._build_scripts = _r005._build_scripts
_base.COMPATIBILITY_RELEASE = COMPATIBILITY_RELEASE


def _build_scripts(audit: dict[str, Any], plans: dict[str, Any]) -> list[dict[str, Any]]:
    return _r005._build_scripts(audit, plans)


def run_job(path: Path) -> dict[str, Any]:
    return _base.run_job(path)


def __getattr__(name: str):
    return getattr(_base, name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Apply ExactMaterial R006R006 with closed P5 authority-v5 accessory hydration routing."
    )
    parser.add_argument("job", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)
    result = validate_job(args.job) if args.validate_only else run_job(args.job)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
