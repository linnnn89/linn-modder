"""Read-only coverage diagnostics; no Blender, Unity, deployment, or game I/O."""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path

import pytest

TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))
from fast_pipeline_v001 import auxiliary_runtime_coverage_v001 as coverage


ROOT = "rig_root"
NATIVE = {ROOT, ROOT + "/hips"}
AUX = ROOT + "/hips/cf_looks_native_but_is_custom"
TIP = AUX + "/tail"


def skin(paths=None, weights=None):
    paths = paths or [ROOT + "/hips", AUX, TIP]
    all_paths = {ROOT, ROOT + "/hips", AUX, TIP}
    all_paths.update(paths)
    rows = [{"path": "wrapper/" + p, "parentPath": "wrapper/" + p.rsplit("/", 1)[0] if "/" in p else "wrapper"}
            for p in sorted(all_paths)]
    palette = ["wrapper/" + p for p in paths]
    return {"rigRestRows": rows, "orderedPaletteFullPaths": palette,
            "orderedPalette": [p.rsplit("/", 1)[-1] for p in paths], "vertexCount": 1,
            "positiveWeightVectors": [[{"paletteIndex": i, "weight": value} for i, value in enumerate(weights or [.2, .3, .5])]]}


def check(prepared=None, mapping="", native=NATIVE, count=None, policy="DYNAMIC_SUBSET_OF_IMPLANTS"):
    return coverage.validate_auxiliary_runtime_coverage(
        skins={"normal": prepared or skin()}, rig_root=ROOT,
        runtime={"rootPolicy": policy, "implantCount": len([s for s in mapping.splitlines() if s.strip() and not s.startswith("#")]) if count is None else count},
        mapping_text=mapping, native_paths=native)


def mapping(source=AUX, destination=ROOT + "/hips", owner="."):
    return "\t".join((owner, source, destination)) + "\n"


def codes(report):
    return {i["code"] for i in report["issues"]}


def pin(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest().upper()}


def test_all_existing_weighted_auxiliaries_need_coverage_not_only_new_bones():
    initial = check()
    unchanged = check()
    assert initial == unchanged
    assert initial["status"] == "FAIL"
    assert initial["auxiliaryWeightedPaths"] == [AUX, TIP]
    assert "AUXILIARY_IMPLANT_PARAMETERS_MISSING" in codes(initial)


def test_cf_prefixed_custom_bone_not_native_and_native_non_cf_name_supported():
    result = check(mapping=mapping())
    assert result["status"] == "PASS"
    assert AUX in result["auxiliaryWeightedPaths"]
    assert ROOT + "/hips" not in result["auxiliaryWeightedPaths"]
    assert result["coveredPaths"] == [AUX, TIP]


def test_zero_weight_palette_entries_do_not_require_implants():
    result = check(skin(weights=[1, 0, 0]))
    assert result["status"] == "PASS"
    assert result["weightedPaths"] == [ROOT + "/hips"]
    assert not result["auxiliaryWeightedPaths"]


def test_extra_uncovered_branch_is_reported_even_if_old_branch_mapped():
    another = ROOT + "/hips/second_branch"
    prepared = skin(paths=[ROOT + "/hips", AUX, another], weights=[.2, .4, .4])
    result = check(prepared, mapping=mapping())
    assert result["status"] == "FAIL"
    assert any(another in issue["detail"] for issue in result["issues"])


def test_native_destination_must_have_explicit_path_evidence():
    result = check(mapping=mapping(TIP, AUX))
    assert result["status"] == "FAIL"
    assert any("no exact native runtime path authority" in i["detail"] for i in result["issues"])


def test_nested_roots_are_not_counted_as_independent_coverage():
    result = check(mapping=mapping() + mapping(TIP, AUX))
    assert "AUXILIARY_IMPLANT_ROOTS_OVERLAP" in codes(result)
    assert not result["validImplantRoots"]


@pytest.mark.parametrize("bad", [
    ".\tbad\n", mapping() + mapping(), mapping(AUX, AUX),
    mapping(AUX, ROOT), mapping("rig_root/hips/missing"),
    mapping(owner="../owner"), mapping(source="wrapper/" + AUX),
])
def test_invalid_existing_p5_mapping_schema_is_reported(bad):
    result = check(mapping=bad)
    assert "AUXILIARY_IMPLANT_MAPPING_INVALID" in codes(result)


def test_nonbone_owner_and_comments_preserve_existing_p5_schema():
    result = check(mapping="# unchanged owner uses prefab hierarchy\n" + mapping(owner="cloth/container"))
    assert result["status"] == "PASS"


def test_count_mismatch_is_rejected_but_approved_unweighted_root_is_preserved():
    result = check(mapping=mapping(), count=0)
    assert "AUXILIARY_IMPLANT_COUNT_MISMATCH" in codes(result)
    result = check(skin(weights=[1, 0, 0]), mapping=mapping())
    assert result["status"] == "PASS"
    assert result["validImplantRoots"] == [AUX]


def test_local_selfcontained_does_not_require_native_authority_or_implants():
    result = check(native=None, policy="SELF_CONTAINED_NO_IMPLANTS")
    assert result["status"] == "PASS"
    assert result["coverageMode"] == "LOCAL_SELF_CONTAINED_HIERARCHY"
    assert not result["auxiliaryWeightedPaths"]  # No unproven native classification.
    assert "SELF_CONTAINED_IMPLANTS_FORBIDDEN" in codes(check(native=None, policy="SELF_CONTAINED_NO_IMPLANTS", mapping=mapping()))


def test_explicit_legacy_is_not_checked_and_never_classifies_every_bone_auxiliary():
    assert coverage.resolve_native_paths({"rigCoordinatePolicy": "LEGACY_SOURCE_FBX_V002"}, ROOT) is None
    result = check(native=None)
    assert result["status"] == "NOT_CHECKED_RUNTIME_NATIVE_AUTHORITY_REQUIRED"
    assert not result["auxiliaryWeightedPaths"]
    with pytest.raises(ValueError, match="nativeRigAuthority"):
        coverage.resolve_native_paths({}, ROOT)


def test_qualified_positive_only_palette_can_be_used_without_full_vectors():
    prepared = skin()
    prepared.pop("positiveWeightVectors")
    prepared.update(fingerprintAlgorithms={"bonePaletteFingerprint": coverage.PALETTE_ALGORITHM,
                                          "positiveWeightFingerprint": coverage.WEIGHT_ALGORITHM},
                    positiveWeightFingerprint="A" * 64,
                    bonePaletteFingerprint=hashlib.sha256(b"".join(p.encode() + b"\0" for p in prepared["orderedPaletteFullPaths"])).hexdigest())
    result = check(prepared, mapping=mapping())
    assert result["status"] == "PASS"
    assert result["weightEvidence"]["normal"] == "V004_VERIFIED_POSITIVE_ONLY_PALETTE"
    prepared["bonePaletteFingerprint"] = "B" * 64
    assert "POSITIVE_WEIGHT_COVERAGE_EVIDENCE_INVALID" in codes(check(prepared, mapping=mapping()))


def test_unknown_palette_without_actual_weights_is_not_assumed_positive():
    prepared = skin()
    prepared.pop("positiveWeightVectors")
    result = check(prepared)
    assert "POSITIVE_WEIGHT_COVERAGE_EVIDENCE_INVALID" in codes(result)
    assert result["weightedPaths"] == []


@pytest.mark.parametrize("weight", [float("nan"), float("inf"), -.2])
def test_bad_positive_weight_data_is_reported(weight):
    result = check(skin(weights=[weight, .3, .5]))
    assert "POSITIVE_WEIGHT_COVERAGE_EVIDENCE_INVALID" in codes(result)


def test_half_state_positive_auxiliary_is_also_checked_and_inputs_are_unchanged():
    normal = skin(weights=[1, 0, 0])
    half = skin(weights=[0, 0, 1])
    skins = {"normal": normal, "half": half}
    previous = copy.deepcopy(skins)
    result = coverage.validate_auxiliary_runtime_coverage(skins=skins, rig_root=ROOT,
        runtime={"rootPolicy": "DYNAMIC_SUBSET_OF_IMPLANTS", "implantCount": 0}, mapping_text="", native_paths=NATIVE)
    assert result["auxiliaryWeightedPaths"] == [TIP]
    assert skins == previous and not result["sourceModified"]


def test_pinned_native_authority_uses_rows_not_bone_name_prefix(tmp_path):
    document = {"schema": "kkchara.native-rig-authority.v1", "status": "PASS_CURRENT_CHARACTER_NATIVE_RIG_AUTHORITY_V001",
                "rows": [{"path": ROOT, "authorityKind": "PINNED_OFFICIAL_UNWEIGHTED_ROOT_FRAMEWORK"},
                         {"path": ROOT + "/hips", "authorityKind": "CURRENT_CHARACTER_CAPTURE_FULL_AFFINE"}],
                "auxiliarySourceWorldPreservedPaths": [AUX, TIP]}
    native_pin = pin(tmp_path / "native.json", document)
    assert coverage.resolve_native_paths({"nativeRigAuthority": native_pin}, ROOT) == NATIVE
    document["rows"].append({"path": AUX, "authorityKind": "guessed_cf_prefix"})
    bad = pin(tmp_path / "bad.json", document)
    with pytest.raises(ValueError, match="authority kinds"):
        coverage.resolve_native_paths({"nativeRigAuthority": bad}, ROOT)
    native_pin["sha256"] = "0" * 64
    with pytest.raises(ValueError):
        coverage.resolve_native_paths({"nativeRigAuthority": native_pin}, ROOT)


def test_pinned_sources_resolve_captured_p2_native_paths_and_framework_root(tmp_path):
    captured = pin(tmp_path / "capture.json", {"schema": "kkchara.native-body-snapshot.v1", "poseMode": "t-pose",
                 "bones": [{"path": ROOT + "/hips", "parentPath": ROOT}]})
    p2 = pin(tmp_path / "p2.json", {"nativeBones": {"hips": {"path": ROOT + "/hips"}}, "pins": {captured["path"]: captured["sha256"]}})
    p3 = pin(tmp_path / "p3.json", {"sourceP2": {}})
    catalog = pin(tmp_path / "catalog.json", {"schema": "kkchara.koikatu-native-template-structure-catalog.v1",
                  "roots": [{"name": "prefab", "nodes": [{"path": "prefab/" + ROOT}]}]})
    authority = {"nativeRigSources": {"nativeCapture": captured, "p2Report": p2, "p3Manifest": p3,
                 "rootFrameworkCatalog": catalog, "frameworkPrefab": "prefab"}}
    assert coverage.resolve_native_paths(authority, ROOT) == NATIVE


def test_explicit_p2_exclusion_does_not_grant_native_authority(tmp_path):
    excluded = ROOT + "/hips/separate_renderer"
    captured = pin(tmp_path / "capture.json", {"schema": "kkchara.native-body-snapshot.v1", "poseMode": "t-pose",
        "bones": [{"path": ROOT + "/hips", "parentPath": ROOT}, {"path": excluded, "parentPath": ROOT + "/hips"}]})
    p2_data = {"nativeBones": {"hips": {"path": ROOT + "/hips"}},
               "pins": {captured["path"]: captured["sha256"]}}
    p2 = pin(tmp_path / "p2.json", p2_data)
    p3 = pin(tmp_path / "p3.json", {})
    catalog = pin(tmp_path / "catalog.json", {"schema": "kkchara.koikatu-native-template-structure-catalog.v1",
        "roots": [{"name": "prefab", "nodes": [{"path": "prefab/" + ROOT}]}]})
    authority = {"nativeRigSources": {"nativeCapture": captured, "p2Report": p2, "p3Manifest": p3,
                                      "rootFrameworkCatalog": catalog}}
    with pytest.raises(ValueError, match="explicit disjoint P2 exclusion"):
        coverage.resolve_native_paths(authority, ROOT)
    p2_data["excludedCapturedNativePaths"] = [{"path": excluded}]
    authority["nativeRigSources"]["p2Report"] = pin(tmp_path / "p2.json", p2_data)
    assert coverage.resolve_native_paths(authority, ROOT) == NATIVE
    p2_data["excludedCapturedNativePaths"].append({"path": ROOT + "/hips"})
    authority["nativeRigSources"]["p2Report"] = pin(tmp_path / "p2.json", p2_data)
    with pytest.raises(ValueError, match="explicit disjoint P2 exclusion"):
        coverage.resolve_native_paths(authority, ROOT)


def test_existing_local_socks_snapshot_has_no_missing_coverage():
    project = TOOL_ROOT.parents[1]
    p4_path = TOOL_ROOT / "qualification/runtime/ema-intake-v001/runs/run-20260905-131929-658632/recipe/p4/socks.json"
    prepared_path = project / "artifacts/sakuraba-ema-koikatu-port/28-clothing-p3-socks-physical-fusion-20260905-v001/p35-export/exports/socks_normal/evidence/candidate-skin-authority.json"
    if not p4_path.is_file() or not prepared_path.is_file():
        pytest.skip("Optional local accepted source snapshots unavailable")
    p4, prepared = json.loads(p4_path.read_text(encoding="utf-8")), json.loads(prepared_path.read_text(encoding="utf-8"))["renderers"][0]
    native = coverage.resolve_native_paths(p4["candidateAuthority"], "cf_j_root")
    result = coverage.validate_auxiliary_runtime_coverage(skins={"normal": prepared}, rig_root="cf_j_root",
        runtime={"rootPolicy": "DYNAMIC_SUBSET_OF_IMPLANTS", "implantCount": 0}, mapping_text="", native_paths=native)
    assert result["status"] == "PASS", result["issues"]
    assert len(result["weightedPaths"]) == 12 and not result["auxiliaryWeightedPaths"]
