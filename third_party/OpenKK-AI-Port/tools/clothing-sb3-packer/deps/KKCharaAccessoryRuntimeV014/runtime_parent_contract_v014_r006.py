from __future__ import annotations

"""R006 axis-neutral preflight and atomic adapter for Accessory V014.

The immutable V014 R004 core and R005 atomic adapter remain unchanged.  R006
adds one missing dependency gate for ordinary LOCAL_ROOT accessories: their P3
FBX must come from P3 exporter R006 and carry evidence that Blender's declared
FBX axis conversion leaves every imported mesh host at identity.  This is
required because the tutorial SB3 mesh replacement consumes WorkspaceMesh data
but not the ImportedFrame matrix which previously held an X=-90 degree node
rotation.

ACCESSORY_CLOTHES is deliberately outside this overlay.  It retains the
clothing/cf_j_root orientation path owned by the predecessor.
"""

import argparse
import json
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import runtime_parent_contract_v014_r005 as predecessor


TOOL_ROOT = Path(__file__).resolve().parent
ENTRY = Path(__file__).resolve()
MANIFEST = TOOL_ROOT / "release-manifest-v003.json"
PREDECESSOR_ENTRY = TOOL_ROOT / "runtime_parent_contract_v014_r005.py"
PREDECESSOR_MANIFEST = TOOL_ROOT / "release-manifest-v002.json"
P3_R006_MANIFEST = (
    TOOL_ROOT.parent / "KKCharaP3FbxExporterV004" / "release-manifest-v006.json"
).resolve()

RELEASE = "R006"
RELEASE_STATUS = (
    "READY_OFFLINE_ACCESSORY_RUNTIME_PARENT_V014_R006_"
    "AXIS_NEUTRAL_PREFLIGHT_PENDING_CLEAN_GAME"
)
PREFLIGHT_STATUS = "PASS_P4_ACCESSORY_RUNTIME_PARENT_V014_R006_AXIS_NEUTRAL_PREFLIGHT"
AUDIT_STATUS = "PASS_P4_ACCESSORY_RUNTIME_PARENT_V014_R006_ATOMIC_AUDIT"
RESULT_SCHEMA = "kkchara.accessory.runtime-parent-atomic-result.v014.r006"
RESULT_NAME = "p4-accessory-runtime-parent-atomic-result-v014-r006.json"

P3_RELEASE_STATUS = "READY_P3_FBX_EXPORTER_V004_R006"
P3_RECEIPT_STATUS = predecessor.core.P3_RECEIPT_STATUS
P3_RUNTIME_SCHEMA = "kkchara.p3-runtime-parent-source-placement-authority.v2"
P3_RUNTIME_STATUS = predecessor.core.P3_AUTHORITY_STATUS
P3_DESIRED_REST_STATUS = "PASS_P3_RUNTIME_PARENT_RENDERER_DESIRED_REST_WORLD_V004_R003"
P3_AXIS_NEUTRAL_STATUS = (
    "PASS_P3_LOCAL_ACCESSORY_FBX_AXIS_NEUTRAL_ORIENTATION_V004_R006"
)
P3_AXIS_NEUTRAL_DESIRED_REST_STATUS = (
    "PASS_P3_LOCAL_ACCESSORY_POST_FBX_AXIS_DESIRED_REST_WORLD_V004_R006"
)
P3_AXIS_NEUTRAL_SCHEMA = "kkchara.p3-local-accessory-fbx-axis-neutral-orientation.v1"
P3_COMPATIBILITY_MODE = "R006_AXIS_NEUTRAL_READ_ONLY_HEADER_VIEW_FOR_R005_CORE"

LOCAL_N_MOVE_ROUTES = {
    "ACCESSORY_STATIC",
    "ACCESSORY_RIGID_DYNAMIC",
    "ACCESSORY_SKINNED_DYNAMIC",
    "ACCESSORY_HAIR",
    # Accepted as a semantic umbrella by this gate.  The immutable tutorial
    # core still owns the concrete route vocabulary and will reject an
    # unsupported job value before writing anything.
    "ACCESSORY_N_MOVE",
}
NON_IDENTITY_WARNING = "non-identity transformation"
MATRIX_TOLERANCE = 1.0e-5
EXPECTED_FBX_AXIS_MATRIX = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 0.0, 1.0, 0.0],
    [0.0, -1.0, 0.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]
EXPECTED_AXIS_NEUTRAL_STAGING_HOST = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 0.0, -1.0, 0.0],
    [0.0, 1.0, 0.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def load_json(path: Path) -> dict[str, Any]:
    path = path.resolve()
    require(path.is_file(), f"JSON is missing: {path}")
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(value, dict), f"JSON root must be an object: {path}")
    return value


def pin(path: Path) -> dict[str, Any]:
    return predecessor.pin(path.resolve())


def _assert_pin(row: Any, path: Path, label: str) -> None:
    require(isinstance(row, dict), f"{label} pin is missing")
    require(row == pin(path), f"{label} pin changed")


def _matrix(rows: Any, label: str) -> list[list[float]]:
    require(isinstance(rows, list) and len(rows) == 4, f"{label} must be a 4x4 matrix")
    result: list[list[float]] = []
    for index, row in enumerate(rows):
        require(isinstance(row, list) and len(row) == 4, f"{label}[{index}] must have four values")
        result.append([float(value) for value in row])
    return result


def _multiply(left: list[list[float]], right: list[list[float]]) -> list[list[float]]:
    return [
        [sum(left[row][inner] * right[inner][column] for inner in range(4)) for column in range(4)]
        for row in range(4)
    ]


def _identity_delta(matrix: list[list[float]]) -> float:
    return max(
        abs(matrix[row][column] - (1.0 if row == column else 0.0))
        for row in range(4)
        for column in range(4)
    )


def _matrix_delta(left: list[list[float]], right: list[list[float]]) -> float:
    return max(abs(left[row][column] - right[row][column]) for row in range(4) for column in range(4))


def _flat_row_matrix(values: Any, label: str) -> list[list[float]]:
    require(isinstance(values, list) and len(values) == 16, f"{label} must have 16 values")
    return [[float(values[row * 4 + column]) for column in range(4)] for row in range(4)]


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _strings(child)


def _warning_policy_strings(document: dict[str, Any]) -> list[str]:
    """Return strings only from fields which are explicitly warning policy."""
    values: list[str] = []

    def visit(value: Any, inherited_warning_context: bool = False) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                in_warning_context = inherited_warning_context or "warning" in str(key).casefold()
                visit(child, in_warning_context)
        elif isinstance(value, list):
            for child in value:
                visit(child, inherited_warning_context)
        elif inherited_warning_context and isinstance(value, str):
            values.append(value)

    visit(document)
    return values


def _reject_non_identity_warning_policy(document: dict[str, Any]) -> None:
    matches = [value for value in _warning_policy_strings(document) if NON_IDENTITY_WARNING in value.casefold()]
    require(
        not matches,
        "BLOCKED_P4_ACCESSORY_NON_IDENTITY_FBX_NODE: ordinary LOCAL_ROOT accessories "
        "must not allowlist or suppress 'non-Identity transformation'; rerun P3 R006",
    )


def _verify_manifest() -> dict[str, Any]:
    document = load_json(MANIFEST)
    require(document.get("schema") == "kkchara.tool-release-manifest.v1", "R006 manifest schema mismatch")
    require(document.get("tool") == "KKCharaAccessoryRuntimeV014", "R006 manifest tool mismatch")
    require(document.get("release") == RELEASE and document.get("status") == RELEASE_STATUS, "R006 release is not READY")
    require(document.get("productionAuthority") is False, "R006 cannot claim production authority")
    require(document.get("cleanGameRuntimeAccepted") is False, "R006 cannot claim clean-game acceptance")
    entry = document.get("entry")
    require(isinstance(entry, dict), "R006 manifest entry is missing")
    require(Path(str(entry.get("path", ""))).resolve() == ENTRY, "R006 manifest entry path mismatch")
    require(str(entry.get("sha256", "")).upper() == predecessor.core.sha256(ENTRY), "R006 manifest entry hash mismatch")
    require(
        entry.get("commands") == [
            "validate --job <v5-job.json>",
            "build --job <v5-job.json>",
            "audit-existing --job <v5-job.json>",
        ],
        "R006 command ABI mismatch",
    )
    previous = document.get("predecessor")
    require(isinstance(previous, dict), "R006 predecessor pin is missing")
    _assert_pin(previous.get("releaseManifest"), PREDECESSOR_MANIFEST, "R005 release manifest")
    _assert_pin(previous.get("entry"), PREDECESSOR_ENTRY, "R005 entry")
    p3 = document.get("requiredP3Release")
    require(isinstance(p3, dict) and p3.get("release") == "R006", "R006 P3 release declaration is missing")
    _assert_pin(p3.get("releaseManifest"), P3_R006_MANIFEST, "P3 R006 release manifest")
    test = document.get("test")
    require(isinstance(test, dict), "R006 test authority is missing")
    expected_test = pin(TOOL_ROOT / "test_runtime_parent_contract_v014_r006.py")
    require(
        {key: test.get(key) for key in ("path", "bytes", "sha256")} == expected_test,
        "R006 test authority changed",
    )
    require(
        document.get("stageBoundary") == {
            "p5Allowed": False,
            "packageAllowed": False,
            "deployAllowed": False,
        },
        "R006 stage boundary changed",
    )
    return document


def _verify_p3_release(path: Path, expected_sha: str) -> dict[str, Any]:
    path = path.resolve()
    require(path == P3_R006_MANIFEST, "ordinary LOCAL_ROOT accessories require the canonical P3 R006 manifest")
    require(path.is_file() and predecessor.core.sha256(path) == expected_sha, "P3 R006 release manifest changed")
    document = load_json(path)
    require(document.get("schema") == "kkchara.p3-fbx-exporter-release-manifest.v1", "P3 R006 manifest schema mismatch")
    require(document.get("tool") == "KKCharaP3FbxExporterV004", "P3 R006 manifest tool mismatch")
    require(document.get("release") == "R006" and document.get("status") == P3_RELEASE_STATUS, "P3 R006 release is not READY")
    require(document.get("productionAuthority") is True, "P3 R006 is not production authority")
    require(Path(str(document.get("authorityRoot", ""))).resolve() == path.parent, "P3 R006 authority root mismatch")
    for section in ("files", "dependencies"):
        rows = document.get(section)
        require(isinstance(rows, list) and rows, f"P3 R006 manifest {section} is empty")
        for index, row in enumerate(rows):
            require(isinstance(row, dict), f"P3 R006 {section}[{index}] is invalid")
            dependency = Path(str(row.get("path", ""))).resolve()
            dependency_sha = predecessor.core.require_sha(row.get("sha256"), f"P3 R006 {section}[{index}].sha256")
            require(
                dependency.is_file() and predecessor.core.sha256(dependency) == dependency_sha,
                f"P3 R006 dependency changed: {dependency}",
            )
    return document


def _receipt_slot_for_item(receipt: dict[str, Any], item: dict[str, Any], runtime_path: Path) -> dict[str, Any]:
    fbx_path = Path(str(item.get("fbx", ""))).resolve()
    rows = []
    for row in receipt.get("slots", []):
        if not isinstance(row, dict):
            continue
        runtime_match = Path(str(row.get("runtimeParentAuthority", ""))).resolve() == runtime_path
        fbx_match = Path(str(row.get("fbx", ""))).resolve() == fbx_path
        if runtime_match and fbx_match:
            rows.append(row)
    require(len(rows) == 1, f"P3 R006 receipt must identify exactly one slot for {item.get('id')}")
    return rows[0]


def _validate_orientation_authority(item: dict[str, Any], receipt: dict[str, Any]) -> dict[str, Any]:
    runtime = item.get("runtimeParent")
    require(isinstance(runtime, dict), f"{item.get('id')} lacks runtimeParent authority")
    runtime_path = Path(str(runtime.get("p3RuntimeParentAuthority", ""))).resolve()
    runtime_sha = predecessor.core.require_sha(
        runtime.get("p3RuntimeParentAuthoritySha256"),
        f"{item.get('id')}.p3RuntimeParentAuthoritySha256",
    )
    require(runtime_path.is_file() and predecessor.core.sha256(runtime_path) == runtime_sha, "P3 runtime-parent authority changed")
    receipt_row = _receipt_slot_for_item(receipt, item, runtime_path)
    require(str(receipt_row.get("runtimeParentAuthoritySha256", "")).upper() == runtime_sha, "Receipt runtime authority hash mismatch")
    require(str(receipt_row.get("fbxSha256", "")).upper() == predecessor.core.sha256(Path(item["fbx"])), "Receipt FBX hash mismatch")

    authority = load_json(runtime_path)
    require(authority.get("schema") == P3_RUNTIME_SCHEMA, "P3 runtime-parent schema mismatch")
    require(authority.get("status") == P3_RUNTIME_STATUS, "P3 runtime-parent source-placement authority did not pass")
    require(authority.get("desiredRestStatus") == P3_DESIRED_REST_STATUS, "P3 desired-rest compatibility status changed")
    require(
        authority.get("axisNeutralDesiredRestStatus") == P3_AXIS_NEUTRAL_DESIRED_REST_STATUS,
        "P3 runtime authority lacks the R006 post-FBX-axis desired-rest status",
    )
    require(authority.get("localAccessoryOrientationStatus") == P3_AXIS_NEUTRAL_STATUS, "P3 runtime authority lacks R006 orientation status")
    require(authority.get("sourceObjectScaleMutated") is False, "P3 R006 reports source scale mutation")
    require(authority.get("geometryWeightsBindposesMutated") is False, "P3 R006 reports geometry/weight/bindpose mutation")

    orientation_path = Path(str(authority.get("localAccessoryOrientationAuthority", ""))).resolve()
    orientation_sha = predecessor.core.require_sha(
        authority.get("localAccessoryOrientationAuthoritySha256"),
        "localAccessoryOrientationAuthoritySha256",
    )
    require(orientation_path.is_file() and predecessor.core.sha256(orientation_path) == orientation_sha, "P3 orientation authority changed")
    orientation = load_json(orientation_path)
    require(orientation.get("schema") == P3_AXIS_NEUTRAL_SCHEMA, "P3 orientation schema mismatch")
    require(orientation.get("status") == P3_AXIS_NEUTRAL_STATUS, "P3 orientation authority did not pass")
    require(orientation.get("slot") == authority.get("slot"), "P3 orientation slot mismatch")
    require(orientation.get("route") == item.get("route"), "P3 orientation route mismatch")
    require(orientation.get("policy") == "LOCAL_ROOT_FBX_AXIS_NEUTRAL_STAGING_HOST", "P3 orientation policy mismatch")
    require(orientation.get("axisForward") == "-Z" and orientation.get("axisUp") == "Y", "P3 FBX axis contract changed")
    require(orientation.get("bakeSpaceTransform") is False, "P3 R006 used bake-space compensation")
    for key in ("sourceObjectScaleMutated", "sourceFileMutationPerformed", "geometryWeightsBindposesMutated", "postFbxScaleCompensation"):
        require(orientation.get(key) is False, f"P3 R006 orientation authority reports forbidden mutation: {key}")
    require(orientation.get("clothingRouteChanged") is False, "P3 R006 changed the clothing route")

    renderer_rows = orientation.get("renderers")
    require(isinstance(renderer_rows, list) and renderer_rows, "P3 orientation renderer closure is empty")
    require(orientation.get("rendererCount") == len(renderer_rows), "P3 orientation renderer count mismatch")
    authority_renderers = authority.get("renderers")
    require(isinstance(authority_renderers, list) and len(authority_renderers) == len(renderer_rows), "P3 runtime/orientation renderer count mismatch")
    authority_by_key = {
        (row.get("rendererId"), row.get("importedMeshName")): row
        for row in authority_renderers
        if isinstance(row, dict)
    }
    authority_keys = set(authority_by_key)
    orientation_keys = {(row.get("rendererId"), row.get("importedMeshName")) for row in renderer_rows if isinstance(row, dict)}
    require(authority_keys == orientation_keys and len(authority_keys) == len(renderer_rows), "P3 runtime/orientation renderer identity mismatch")
    max_delta = 0.0
    for index, row in enumerate(renderer_rows):
        require(isinstance(row, dict), f"P3 orientation renderer[{index}] is invalid")
        staging = _matrix(row.get("stagingHostMatrix"), f"orientation.renderers[{index}].stagingHostMatrix")
        axis = _matrix(row.get("exportAxisMatrix"), f"orientation.renderers[{index}].exportAxisMatrix")
        post = _matrix(row.get("postFbxAxisHostMatrix"), f"orientation.renderers[{index}].postFbxAxisHostMatrix")
        require(
            _matrix_delta(axis, EXPECTED_FBX_AXIS_MATRIX) <= MATRIX_TOLERANCE,
            f"P3 orientation export axis is not the contracted -Z/Y basis: renderer {index}",
        )
        require(
            _matrix_delta(staging, EXPECTED_AXIS_NEUTRAL_STAGING_HOST) <= MATRIX_TOLERANCE,
            f"P3 orientation staging host is not the inverse -Z/Y basis: renderer {index}",
        )
        calculated = _multiply(axis, staging)
        multiplication_delta = max(
            abs(calculated[r][c] - post[r][c]) for r in range(4) for c in range(4)
        )
        require(multiplication_delta <= MATRIX_TOLERANCE, f"P3 orientation matrix composition mismatch: renderer {index}")
        identity_delta = _identity_delta(post)
        recorded_delta = float(row.get("postFbxAxisHostIdentityMaxDelta", float("inf")))
        require(identity_delta <= MATRIX_TOLERANCE and recorded_delta <= MATRIX_TOLERANCE, f"P3 FBX mesh host is not identity: renderer {index}")
        authority_row = authority_by_key[(row.get("rendererId"), row.get("importedMeshName"))]
        sb3_desired = _flat_row_matrix(
            authority_row.get("desiredRestWorldMatrixSb3RowVector"),
            f"runtime.renderers[{index}].desiredRestWorldMatrixSb3RowVector",
        )
        require(
            _identity_delta(sb3_desired) <= MATRIX_TOLERANCE,
            f"P3 runtime SB3 desired-rest host is not identity: renderer {index}",
        )
        max_delta = max(max_delta, identity_delta, recorded_delta)
    return {
        "item": item.get("id"),
        "route": item.get("route"),
        "p3Slot": authority.get("slot"),
        "runtimeParentAuthority": pin(runtime_path),
        "orientationAuthority": pin(orientation_path),
        "rendererCount": len(renderer_rows),
        "postFbxAxisHostIdentityMaxDelta": max_delta,
    }


def validate_axis_neutral_preflight(document: dict[str, Any]) -> dict[str, Any]:
    items = document.get("items")
    require(isinstance(items, list) and items, "Accessory job has no items")
    local_items = [item for item in items if isinstance(item, dict) and item.get("route") in LOCAL_N_MOVE_ROUTES]
    clothes_items = [item for item in items if isinstance(item, dict) and item.get("route") == "ACCESSORY_CLOTHES"]
    require(len(local_items) + len(clothes_items) == len(items), "Accessory job contains an unknown route")
    if not local_items:
        return {
            "status": PREFLIGHT_STATUS,
            "mode": "ACCESSORY_CLOTHES_PREDECESSOR_UNCHANGED",
            "ordinaryLocalItemCount": 0,
            "clothesItemCount": len(clothes_items),
            "orientationAuthorities": [],
        }

    _reject_non_identity_warning_policy(document)
    release_path = Path(str(document.get("p3ReleaseManifest", ""))).resolve()
    release_sha = predecessor.core.require_sha(document.get("p3ReleaseManifestSha256"), "p3ReleaseManifestSha256")
    _verify_p3_release(release_path, release_sha)
    receipt_path = Path(str(document.get("p3DeliveryReceipt", ""))).resolve()
    receipt_sha = predecessor.core.require_sha(document.get("p3DeliveryReceiptSha256"), "p3DeliveryReceiptSha256")
    require(receipt_path.is_file() and predecessor.core.sha256(receipt_path) == receipt_sha, "P3 R006 delivery receipt changed")
    receipt = load_json(receipt_path)
    require(receipt.get("schema") == "kkchara.p3-p4-fbx-delivery-receipt.v4", "P3 R006 receipt schema mismatch")
    require(receipt.get("status") == P3_RECEIPT_STATUS, "P3 R006 receipt is not ready for P4")
    tool = receipt.get("tool")
    require(isinstance(tool, dict) and tool.get("release") == "R006", "P3 delivery receipt is not R006")
    require(Path(str(tool.get("releaseManifest", ""))).resolve() == release_path, "P3 receipt release-manifest path mismatch")
    require(str(tool.get("releaseManifestSha256", "")).upper() == release_sha, "P3 receipt release-manifest hash mismatch")
    require(tool.get("releaseRegression", False) is False, "P3 release-regression evidence is forbidden")
    require(receipt.get("p4Allowed") is True, "P3 R006 receipt does not allow P4")
    require(receipt.get("p5Allowed") is False and receipt.get("packageAllowed") is False and receipt.get("deployAllowed") is False, "P3 R006 receipt crossed its stage boundary")
    authorities = [_validate_orientation_authority(item, receipt) for item in local_items]
    return {
        "status": PREFLIGHT_STATUS,
        "mode": P3_COMPATIBILITY_MODE,
        "ordinaryLocalItemCount": len(local_items),
        "clothesItemCount": len(clothes_items),
        "orientationAuthorities": authorities,
        "p3ReleaseManifest": pin(release_path),
        "p3DeliveryReceipt": pin(receipt_path),
        "nonIdentityWarningPolicyCount": 0,
    }


@contextmanager
def _predecessor_r006_scope(document: dict[str, Any]) -> Iterator[None]:
    """Let immutable R005 consume already-validated R006 headers in memory."""
    original_mode = predecessor._p3_mode

    def r006_mode(candidate: dict[str, Any]) -> str:
        candidate_release = Path(str(candidate.get("p3ReleaseManifest", ""))).resolve()
        if candidate_release == P3_R006_MANIFEST:
            return P3_COMPATIBILITY_MODE
        return original_mode(candidate)

    predecessor._p3_mode = r006_mode
    try:
        yield
    finally:
        predecessor._p3_mode = original_mode


def _paths(document: dict[str, Any]) -> dict[str, Path]:
    return predecessor._paths(document)


def _validate(job_path: Path, *, require_output_absent: bool) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    _verify_manifest()
    job_path = job_path.resolve()
    document = load_json(job_path)
    orientation_audit = validate_axis_neutral_preflight(document)
    with _predecessor_r006_scope(document):
        _document, predecessor_audit, mode = predecessor._validate(
            job_path,
            require_output_absent=require_output_absent,
        )
    require(mode == P3_COMPATIBILITY_MODE, "R005 predecessor did not consume the scoped R006 header view")
    return document, predecessor_audit, orientation_audit


def validate_job(job_path: Path) -> dict[str, Any]:
    document, audit, orientation = _validate(job_path, require_output_absent=True)
    return {
        **audit,
        "status": PREFLIGHT_STATUS,
        "release": RELEASE,
        "orientationGate": orientation,
        "releaseManifest": pin(MANIFEST),
        "entry": pin(ENTRY),
        "predecessor": pin(PREDECESSOR_ENTRY),
        "outputRoot": str(_paths(document)["root"]),
    }


def _write_result(job_path: Path, document: dict[str, Any], orientation: dict[str, Any], child: dict[str, Any]) -> Path:
    paths = _paths(document)
    result_path = paths["root"] / RESULT_NAME
    require(not result_path.exists(), "R006 atomic result already exists; use a new outputRoot")
    predecessor_receipt = paths["root"] / predecessor.RESULT_NAME
    child_receipt = paths["root"] / predecessor.CORE_RESULT_NAME
    require(predecessor_receipt.is_file(), "R005 predecessor atomic result is missing")
    require(child_receipt.is_file() and paths["final"].is_file(), "R005 predecessor child/final output is missing")
    result = {
        "schema": RESULT_SCHEMA,
        "status": predecessor.TERMINAL_STATUS,
        "atomicAuditStatus": AUDIT_STATUS,
        "release": RELEASE,
        "productionAuthority": False,
        "cleanGameRuntimeAccepted": False,
        "job": pin(job_path),
        "outputRoot": str(paths["root"]),
        "releaseManifest": pin(MANIFEST),
        "entry": pin(ENTRY),
        "predecessorEntry": pin(PREDECESSOR_ENTRY),
        "predecessorReleaseManifest": pin(PREDECESSOR_MANIFEST),
        "predecessorAtomicResult": pin(predecessor_receipt),
        "controllerPublicOutputReceipt": pin(child_receipt),
        "finalBundle": pin(paths["final"]),
        "orientationGate": orientation,
        "predecessorResult": child,
        "p3AuthorityFilesRewritten": False,
        "compatibilityJobsWritten": False,
        "runtimeParentAlgorithmChanged": False,
        "accessoryClothesRouteChanged": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result_path.resolve()


def build_job(job_path: Path) -> dict[str, Any]:
    job_path = job_path.resolve()
    document, _audit, orientation = _validate(job_path, require_output_absent=True)
    original_job = pin(job_path)
    with _predecessor_r006_scope(document):
        child = predecessor.build_job(job_path)
    require(pin(job_path) == original_job, "Job changed while the R005 predecessor ran")
    result_path = _write_result(job_path, document, orientation, child)
    audit = audit_existing(job_path)
    return {
        **child,
        "status": predecessor.TERMINAL_STATUS,
        "release": RELEASE,
        "atomicReceipt": pin(result_path),
        "atomicAuditStatus": audit["atomicAuditStatus"],
        "orientationGate": orientation,
    }


def audit_existing(job_path: Path) -> dict[str, Any]:
    job_path = job_path.resolve()
    document, _audit, orientation = _validate(job_path, require_output_absent=False)
    with _predecessor_r006_scope(document):
        predecessor_audit = predecessor.audit_existing(job_path)
    paths = _paths(document)
    result_path = paths["root"] / RESULT_NAME
    require(result_path.is_file(), "R006 atomic result is missing")
    result = load_json(result_path)
    require(result.get("schema") == RESULT_SCHEMA, "R006 atomic result schema mismatch")
    require(result.get("status") == predecessor.TERMINAL_STATUS, "R006 atomic result did not reach the predecessor terminal")
    require(result.get("atomicAuditStatus") == AUDIT_STATUS and result.get("release") == RELEASE, "R006 atomic result marker mismatch")
    require(result.get("productionAuthority") is False and result.get("cleanGameRuntimeAccepted") is False, "R006 crossed runtime acceptance")
    require(Path(str(result.get("outputRoot", ""))).resolve() == paths["root"].resolve(), "R006 outputRoot mismatch")
    _assert_pin(result.get("job"), job_path, "R006 job")
    _assert_pin(result.get("releaseManifest"), MANIFEST, "R006 manifest")
    _assert_pin(result.get("entry"), ENTRY, "R006 entry")
    _assert_pin(result.get("predecessorEntry"), PREDECESSOR_ENTRY, "R006 predecessor entry")
    _assert_pin(result.get("predecessorReleaseManifest"), PREDECESSOR_MANIFEST, "R006 predecessor manifest")
    _assert_pin(result.get("predecessorAtomicResult"), paths["root"] / predecessor.RESULT_NAME, "R006 predecessor atomic result")
    _assert_pin(result.get("controllerPublicOutputReceipt"), paths["root"] / predecessor.CORE_RESULT_NAME, "R006 public child result")
    _assert_pin(result.get("finalBundle"), paths["final"], "R006 final bundle")
    require(result.get("orientationGate") == orientation, "R006 orientation audit changed")
    require(result.get("p3AuthorityFilesRewritten") is False and result.get("compatibilityJobsWritten") is False, "R006 claims a forbidden P3 write")
    require(result.get("runtimeParentAlgorithmChanged") is False and result.get("accessoryClothesRouteChanged") is False, "R006 changed an out-of-scope algorithm")
    require(result.get("p5Allowed") is False and result.get("packageAllowed") is False and result.get("deployAllowed") is False, "R006 crossed its stage boundary")
    return {
        **predecessor_audit,
        "status": predecessor.TERMINAL_STATUS,
        "release": RELEASE,
        "atomicAuditStatus": AUDIT_STATUS,
        "orientationGate": orientation,
        "atomicReceipt": pin(result_path),
        "finalBundle": str(paths["final"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the R006 axis-neutral accessory adapter over immutable V014 R005")
    parser.add_argument("command", choices=("validate", "build", "audit-existing"))
    parser.add_argument("--job", required=True, type=Path)
    args = parser.parse_args()
    functions = {
        "validate": validate_job,
        "build": build_job,
        "audit-existing": audit_existing,
    }
    result = functions[args.command](args.job.resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
