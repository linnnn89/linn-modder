from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from .util import sha256_file


R006_MODULE = Path(
    r"tools/clothing-sb3-packer/deps/KKCharaAccessoryRuntimeV014\runtime_parent_contract_v014_r006.py"
).resolve()


def _load() -> ModuleType:
    root = str(R006_MODULE.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    spec = importlib.util.spec_from_file_location("kkchara_fast_pipeline_r006_gate_authority", R006_MODULE)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load the pinned R006 compatibility module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_accepted_r006(slot: dict[str, Any]) -> dict[str, Any]:
    accepted = slot.get("acceptedP4")
    if accepted is None:
        raise ValueError(f"Slot {slot['id']} does not declare an accepted R006 P4 bundle")
    sidecar_path = Path(accepted["r006AtomicSidecar"]["path"]).resolve()
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8-sig"))
    # A frozen R005 child is legitimate only below a validated R006 wrapper.
    # It is never accepted as the top-level authority.
    if sidecar.get("release") != "R006" or sidecar.get("schema") != "kkchara.accessory.runtime-parent-atomic-result.v014.r006":
        raise ValueError("R005 sidecar/receipt substitution is forbidden; an R006 wrapper is required")
    if (
        sidecar.get("status") != "PASS_OFFLINE_P4_ACCESSORY_RUNTIME_PARENT_AND_LIFECYCLE_V014_PENDING_CLEAN_GAME"
        or sidecar.get("atomicAuditStatus") != "PASS_P4_ACCESSORY_RUNTIME_PARENT_V014_R006_ATOMIC_AUDIT"
        or sidecar.get("p5Allowed") is not False
        or sidecar.get("packageAllowed") is not False
        or sidecar.get("deployAllowed") is not False
    ):
        raise ValueError("R006 top-level sidecar does not close its P4-only terminal boundary")
    job_path = Path(slot["p4JobSeed"]["path"]).resolve()
    declared_job = sidecar.get("job")
    if (
        not isinstance(declared_job, dict)
        or Path(str(declared_job.get("path", ""))).resolve() != job_path
        or str(declared_job.get("sha256", "")).upper() != slot["p4JobSeed"]["sha256"]
    ):
        raise ValueError("R006 atomic sidecar does not close over the declared P4 job")
    module = _load()
    audit = module.audit_existing(job_path)
    bundle = Path(accepted["bundle"]["path"]).resolve()
    if Path(str(audit.get("finalBundle", ""))).resolve() != bundle:
        raise ValueError("R006 recursive audit resolved a different final bundle")
    if sha256_file(bundle) != accepted["bundle"]["sha256"]:
        raise ValueError("Accepted R006 final bundle changed")
    sidecar_bundle = sidecar.get("finalBundle")
    if (
        not isinstance(sidecar_bundle, dict)
        or Path(str(sidecar_bundle.get("path", ""))).resolve() != bundle
        or str(sidecar_bundle.get("sha256", "")).upper() != accepted["bundle"]["sha256"]
    ):
        raise ValueError("R006 top-level sidecar final bundle pin differs")
    if (
        audit.get("release") != "R006"
        or audit.get("atomicAuditStatus") != "PASS_P4_ACCESSORY_RUNTIME_PARENT_V014_R006_ATOMIC_AUDIT"
        or audit.get("p3CompatibilityMode") != "R006_AXIS_NEUTRAL_READ_ONLY_HEADER_VIEW_FOR_R005_CORE"
        or audit.get("routeCounts", {}).get("ACCESSORY_CLOTHES") != 0
    ):
        raise ValueError("R006 recursive audit did not remain on the ordinary LOCAL_ROOT route")
    orientation = audit.get("orientationGate")
    if not isinstance(orientation, dict):
        raise ValueError("R006 recursive audit lacks orientation authority")
    if orientation.get("nonIdentityWarningPolicyCount") not in (0, None):
        raise ValueError("R006 authority contains a non-Identity warning suppression policy")
    if (
        orientation.get("status") != "PASS_P4_ACCESSORY_RUNTIME_PARENT_V014_R006_AXIS_NEUTRAL_PREFLIGHT"
        or orientation.get("mode") != "R006_AXIS_NEUTRAL_READ_ONLY_HEADER_VIEW_FOR_R005_CORE"
        or int(orientation.get("clothesItemCount", -1)) != 0
        or int(orientation.get("ordinaryLocalItemCount", 0)) < 1
    ):
        raise ValueError("R006 recursive orientation gate is not the axis-neutral ordinary route")
    delivery_pin = orientation.get("p3DeliveryReceipt")
    if not isinstance(delivery_pin, dict):
        raise ValueError("R006 orientation gate lacks its P3 delivery receipt pin")
    delivery_path = Path(str(delivery_pin.get("path", ""))).resolve()
    if not delivery_path.is_file() or sha256_file(delivery_path) != str(delivery_pin.get("sha256", "")).upper():
        raise ValueError("R006 P3 delivery receipt pin changed")
    delivery = json.loads(delivery_path.read_text(encoding="utf-8-sig"))
    if (
        delivery.get("schema") != "kkchara.p3-p4-fbx-delivery-receipt.v4"
        or delivery.get("status") != "READY_P3_TO_P4_DELIVERY_RECEIPT_V004"
        or delivery.get("runnerMode") != "EXPLICIT_R006_AXIS_NEUTRAL_LOCAL_ACCESSORY"
        or delivery.get("p4Allowed") is not True
        or any(delivery.get(field) is not False for field in ("p5Allowed", "packageAllowed", "deployAllowed"))
    ):
        raise ValueError("R006 P3 delivery receipt is not the axis-neutral P4-only terminal")
    orientation_pins: list[dict[str, Any]] = []
    for row in orientation.get("orientationAuthorities", []):
        pin = row.get("orientationAuthority") if isinstance(row, dict) else None
        if not isinstance(pin, dict):
            raise ValueError("R006 orientation item lacks its authority pin")
        path = Path(str(pin.get("path", ""))).resolve()
        if not path.is_file() or sha256_file(path) != str(pin.get("sha256", "")).upper():
            raise ValueError("R006 orientation authority changed")
        authority = json.loads(path.read_text(encoding="utf-8-sig"))
        renderer_rows = authority.get("renderers")
        if (
            authority.get("schema") != "kkchara.p3-local-accessory-fbx-axis-neutral-orientation.v1"
            or authority.get("status") != "PASS_P3_LOCAL_ACCESSORY_FBX_AXIS_NEUTRAL_ORIENTATION_V004_R006"
            or authority.get("policy") != "LOCAL_ROOT_FBX_AXIS_NEUTRAL_STAGING_HOST"
            or authority.get("axisForward") != "-Z"
            or authority.get("axisUp") != "Y"
            or authority.get("bakeSpaceTransform") is not False
            or any(authority.get(field) is not False for field in (
                "sourceObjectScaleMutated", "sourceFileMutationPerformed", "geometryWeightsBindposesMutated",
                "postFbxScaleCompensation", "clothingRouteChanged", "p5Allowed", "packageAllowed", "deployAllowed",
            ))
            or not isinstance(renderer_rows, list)
            or not renderer_rows
            or any(float(renderer.get("postFbxAxisHostIdentityMaxDelta", 1.0)) > 1e-6 for renderer in renderer_rows)
        ):
            raise ValueError("R006 orientation authority is not Identity/no-compensation")
        orientation_pins.append({"path": str(path), "sha256": sha256_file(path)})
    return {
        "status": "PASS_FAST_PIPELINE_ACCEPTED_R006_RECURSIVE_GATE_V001",
        "slot": slot["id"],
        "wrapperRelease": "R006",
        "r005ChildAllowedOnlyBelowWrapper": True,
        "r005TopLevelSubstitutionRejected": True,
        "axisNeutral": True,
        "rendererHostIdentity": True,
        "runtimeRotationCompensation": [0, 0, 0],
        "rootPolicy": "SELF_CONTAINED_NO_IMPLANTS",
        "boneImplantProcessCount": 0,
        "newDynamicBoneCount": 0,
        "bundle": str(bundle),
        "bundleSha256": sha256_file(bundle),
        "atomicSidecar": str(sidecar_path),
        "atomicSidecarSha256": sha256_file(sidecar_path),
        "p3DeliveryReceipt": {"path": str(delivery_path), "sha256": sha256_file(delivery_path)},
        "orientationAuthorities": orientation_pins,
        "recursiveAudit": audit,
    }
