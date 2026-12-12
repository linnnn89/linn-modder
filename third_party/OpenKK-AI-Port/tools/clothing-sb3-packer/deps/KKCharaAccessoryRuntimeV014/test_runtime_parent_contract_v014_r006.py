from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest


ROOT = Path(r"tools/clothing-sb3-packer/deps/KKCharaAccessoryRuntimeV014")
ENTRY = ROOT / "runtime_parent_contract_v014_r006.py"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SPEC = importlib.util.spec_from_file_location("runtime_parent_contract_v014_r006", ENTRY)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


AXIS = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 0.0, 1.0, 0.0],
    [0.0, -1.0, 0.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]
AXIS_INVERSE = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 0.0, -1.0, 0.0],
    [0.0, 1.0, 0.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]
IDENTITY = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 1.0, 0.0, 0.0],
    [0.0, 0.0, 1.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def make_local_job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, route: str = "ACCESSORY_HAIR") -> tuple[dict, dict]:
    p3_manifest = tmp_path / "release-manifest-v006.json"
    runner = tmp_path / "run_p3_fbx_export_r006.py"
    exporter = tmp_path / "export_p3_fbx_v004_r006.py"
    runner.write_text("# fixture runner\n", encoding="utf-8")
    exporter.write_text("# fixture exporter\n", encoding="utf-8")
    write_json(
        p3_manifest,
        {
            "schema": "kkchara.p3-fbx-exporter-release-manifest.v1",
            "tool": "KKCharaP3FbxExporterV004",
            "release": "R006",
            "status": MODULE.P3_RELEASE_STATUS,
            "productionAuthority": True,
            "authorityRoot": str(tmp_path),
            "files": [MODULE.pin(runner)],
            "dependencies": [MODULE.pin(exporter)],
        },
    )
    monkeypatch.setattr(MODULE, "P3_R006_MANIFEST", p3_manifest.resolve())

    fbx = tmp_path / "payload.fbx"
    fbx.write_bytes(b"axis-neutral-fbx-fixture")
    orientation_path = tmp_path / "local-accessory-fbx-axis-neutral-orientation-v004-r006.json"
    orientation = {
        "schema": MODULE.P3_AXIS_NEUTRAL_SCHEMA,
        "status": MODULE.P3_AXIS_NEUTRAL_STATUS,
        "slot": "fixture_local",
        "route": route,
        "policy": "LOCAL_ROOT_FBX_AXIS_NEUTRAL_STAGING_HOST",
        "axisForward": "-Z",
        "axisUp": "Y",
        "bakeSpaceTransform": False,
        "rendererCount": 1,
        "renderers": [
            {
                "rendererId": "fixture_renderer",
                "importedMeshName": "FixtureMesh",
                "stagingHostMatrix": AXIS_INVERSE,
                "exportAxisMatrix": AXIS,
                "postFbxAxisHostMatrix": IDENTITY,
                "postFbxAxisHostIdentityMaxDelta": 0.0,
            }
        ],
        "sourceObjectScaleMutated": False,
        "sourceFileMutationPerformed": False,
        "geometryWeightsBindposesMutated": False,
        "postFbxScaleCompensation": False,
        "clothingRouteChanged": False,
    }
    write_json(orientation_path, orientation)
    runtime_path = tmp_path / "runtime-parent-authority-v004.json"
    runtime = {
        "schema": MODULE.P3_RUNTIME_SCHEMA,
        "status": MODULE.P3_RUNTIME_STATUS,
        "slot": "fixture_local",
        "desiredRestStatus": MODULE.P3_DESIRED_REST_STATUS,
        "axisNeutralDesiredRestStatus": MODULE.P3_AXIS_NEUTRAL_DESIRED_REST_STATUS,
        "localAccessoryOrientationStatus": MODULE.P3_AXIS_NEUTRAL_STATUS,
        "localAccessoryOrientationAuthority": str(orientation_path),
        "localAccessoryOrientationAuthoritySha256": MODULE.predecessor.core.sha256(orientation_path),
        "sourceObjectScaleMutated": False,
        "geometryWeightsBindposesMutated": False,
        "renderers": [
            {
                "rendererId": "fixture_renderer",
                "importedMeshName": "FixtureMesh",
                "desiredRestWorldMatrixSb3RowVector": [
                    1.0, 0.0, 0.0, 0.0,
                    0.0, 1.0, 0.0, 0.0,
                    0.0, 0.0, 1.0, 0.0,
                    0.0, 0.0, 0.0, 1.0,
                ],
            }
        ],
    }
    write_json(runtime_path, runtime)
    receipt_path = tmp_path / "batch-delivery-receipt-v004.json"
    release_sha = MODULE.predecessor.core.sha256(p3_manifest)
    receipt = {
        "schema": "kkchara.p3-p4-fbx-delivery-receipt.v4",
        "status": MODULE.P3_RECEIPT_STATUS,
        "tool": {
            "release": "R006",
            "releaseManifest": str(p3_manifest),
            "releaseManifestSha256": release_sha,
            "releaseRegression": False,
        },
        "slots": [
            {
                "slot": "fixture_local",
                "fbx": str(fbx),
                "fbxSha256": MODULE.predecessor.core.sha256(fbx),
                "runtimeParentAuthority": str(runtime_path),
                "runtimeParentAuthoritySha256": MODULE.predecessor.core.sha256(runtime_path),
            }
        ],
        "p4Allowed": True,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    write_json(receipt_path, receipt)
    job = {
        "p3ReleaseManifest": str(p3_manifest),
        "p3ReleaseManifestSha256": release_sha,
        "p3DeliveryReceipt": str(receipt_path),
        "p3DeliveryReceiptSha256": MODULE.predecessor.core.sha256(receipt_path),
        "items": [
            {
                "id": "fixture_item",
                "route": route,
                "fbx": str(fbx),
                "runtimeParent": {
                    "p3RuntimeParentAuthority": str(runtime_path),
                    "p3RuntimeParentAuthoritySha256": MODULE.predecessor.core.sha256(runtime_path),
                },
            }
        ],
        "allowedWarnings": {},
    }
    return job, orientation


def test_release_manifest_pins_r006_entry_p3_and_immutable_predecessor() -> None:
    manifest = MODULE._verify_manifest()
    assert manifest["release"] == "R006"
    assert manifest["entry"]["sha256"] == MODULE.predecessor.core.sha256(ENTRY)
    assert manifest["predecessor"]["entry"] == MODULE.pin(ROOT / "runtime_parent_contract_v014_r005.py")
    assert manifest["predecessor"]["releaseManifest"] == MODULE.pin(ROOT / "release-manifest-v002.json")
    assert manifest["requiredP3Release"]["releaseManifest"] == MODULE.pin(MODULE.P3_R006_MANIFEST)


def test_local_route_requires_and_accepts_axis_neutral_p3_r006(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    job, _orientation = make_local_job(tmp_path, monkeypatch)
    audit = MODULE.validate_axis_neutral_preflight(job)
    assert audit["status"] == MODULE.PREFLIGHT_STATUS
    assert audit["mode"] == MODULE.P3_COMPATIBILITY_MODE
    assert audit["ordinaryLocalItemCount"] == 1
    assert audit["nonIdentityWarningPolicyCount"] == 0
    assert audit["orientationAuthorities"][0]["postFbxAxisHostIdentityMaxDelta"] == 0.0


def test_local_route_rejects_non_identity_warning_allowlist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    job, _orientation = make_local_job(tmp_path, monkeypatch)
    job["allowedWarnings"] = {
        "02_structure_mesh_textures.sb3.txt": [
            {
                "exact": "Warning! Mesh FixtureMesh has a non-Identity transformation! r=(X:-90 Y:0 Z:0)",
                "count": 1,
                "reason": "legacy suppression",
            }
        ]
    }
    with pytest.raises(RuntimeError, match="NON_IDENTITY_FBX_NODE"):
        MODULE.validate_axis_neutral_preflight(job)


def test_local_route_rejects_a_double_baked_or_non_identity_post_axis_host(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job, orientation = make_local_job(tmp_path, monkeypatch)
    orientation["renderers"][0]["postFbxAxisHostMatrix"] = AXIS
    orientation["renderers"][0]["postFbxAxisHostIdentityMaxDelta"] = 1.0
    orientation_path = Path(json.loads(Path(job["items"][0]["runtimeParent"]["p3RuntimeParentAuthority"]).read_text())["localAccessoryOrientationAuthority"])
    write_json(orientation_path, orientation)
    runtime_path = Path(job["items"][0]["runtimeParent"]["p3RuntimeParentAuthority"])
    runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
    runtime["localAccessoryOrientationAuthoritySha256"] = MODULE.predecessor.core.sha256(orientation_path)
    write_json(runtime_path, runtime)
    runtime_sha = MODULE.predecessor.core.sha256(runtime_path)
    job["items"][0]["runtimeParent"]["p3RuntimeParentAuthoritySha256"] = runtime_sha
    receipt_path = Path(job["p3DeliveryReceipt"])
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["slots"][0]["runtimeParentAuthoritySha256"] = runtime_sha
    write_json(receipt_path, receipt)
    job["p3DeliveryReceiptSha256"] = MODULE.predecessor.core.sha256(receipt_path)
    with pytest.raises(RuntimeError, match="matrix composition mismatch|not identity"):
        MODULE.validate_axis_neutral_preflight(job)


def test_local_route_rejects_falsified_identity_axis_and_staging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job, orientation = make_local_job(tmp_path, monkeypatch)
    orientation["renderers"][0]["stagingHostMatrix"] = IDENTITY
    orientation["renderers"][0]["exportAxisMatrix"] = IDENTITY
    orientation_path = Path(json.loads(Path(job["items"][0]["runtimeParent"]["p3RuntimeParentAuthority"]).read_text())["localAccessoryOrientationAuthority"])
    write_json(orientation_path, orientation)
    runtime_path = Path(job["items"][0]["runtimeParent"]["p3RuntimeParentAuthority"])
    runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
    runtime["localAccessoryOrientationAuthoritySha256"] = MODULE.predecessor.core.sha256(orientation_path)
    write_json(runtime_path, runtime)
    runtime_sha = MODULE.predecessor.core.sha256(runtime_path)
    job["items"][0]["runtimeParent"]["p3RuntimeParentAuthoritySha256"] = runtime_sha
    receipt_path = Path(job["p3DeliveryReceipt"])
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["slots"][0]["runtimeParentAuthoritySha256"] = runtime_sha
    write_json(receipt_path, receipt)
    job["p3DeliveryReceiptSha256"] = MODULE.predecessor.core.sha256(receipt_path)
    with pytest.raises(RuntimeError, match="contracted -Z/Y basis"):
        MODULE.validate_axis_neutral_preflight(job)


def test_local_route_rejects_non_identity_sb3_desired_rest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job, _orientation = make_local_job(tmp_path, monkeypatch)
    runtime_path = Path(job["items"][0]["runtimeParent"]["p3RuntimeParentAuthority"])
    runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
    runtime["renderers"][0]["desiredRestWorldMatrixSb3RowVector"][13] = -1.0
    write_json(runtime_path, runtime)
    runtime_sha = MODULE.predecessor.core.sha256(runtime_path)
    job["items"][0]["runtimeParent"]["p3RuntimeParentAuthoritySha256"] = runtime_sha
    receipt_path = Path(job["p3DeliveryReceipt"])
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["slots"][0]["runtimeParentAuthoritySha256"] = runtime_sha
    write_json(receipt_path, receipt)
    job["p3DeliveryReceiptSha256"] = MODULE.predecessor.core.sha256(receipt_path)
    with pytest.raises(RuntimeError, match="runtime SB3 desired-rest host is not identity"):
        MODULE.validate_axis_neutral_preflight(job)


def test_local_route_rejects_pre_r006_release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    job, _orientation = make_local_job(tmp_path, monkeypatch)
    manifest_path = Path(job["p3ReleaseManifest"])
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["release"] = "R005"
    write_json(manifest_path, manifest)
    job["p3ReleaseManifestSha256"] = MODULE.predecessor.core.sha256(manifest_path)
    with pytest.raises(RuntimeError, match="not READY"):
        MODULE.validate_axis_neutral_preflight(job)


def test_accessory_clothes_remains_on_predecessor_without_r006_or_warning_change() -> None:
    document = {
        "p3ReleaseManifest": "does-not-exist-r005.json",
        "items": [{"id": "clothes_like", "route": "ACCESSORY_CLOTHES"}],
        "allowedWarnings": {
            "02_structure_mesh_textures.sb3.txt": [
                {"exact": "Warning! Mesh Clothes has a non-Identity transformation!"}
            ]
        },
    }
    audit = MODULE.validate_axis_neutral_preflight(document)
    assert audit["mode"] == "ACCESSORY_CLOTHES_PREDECESSOR_UNCHANGED"
    assert audit["ordinaryLocalItemCount"] == 0
    assert audit["clothesItemCount"] == 1


def test_scoped_r006_header_mode_is_restored(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    manifest = tmp_path / "release-manifest-v006.json"
    monkeypatch.setattr(MODULE, "P3_R006_MANIFEST", manifest.resolve())
    original = MODULE.predecessor._p3_mode
    document = {"p3ReleaseManifest": str(manifest)}
    with MODULE._predecessor_r006_scope(document):
        assert MODULE.predecessor._p3_mode(dict(document)) == MODULE.P3_COMPATIBILITY_MODE
    assert MODULE.predecessor._p3_mode is original
