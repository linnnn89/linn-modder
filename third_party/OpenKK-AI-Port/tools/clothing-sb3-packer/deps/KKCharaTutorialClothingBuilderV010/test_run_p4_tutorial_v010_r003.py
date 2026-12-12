from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest


ROOT = Path(r"<OPENKK_ROOT>")
TOOL = ROOT / "toolchain" / "KKCharaTutorialClothingBuilderV010"
REAL_JOB = ROOT / "projects" / "exusiai-new-covenant-koikatu-port" / "20-clothing" / "p4-normal-half-v045-v010-r002-v001" / "top" / "p4-tutorial-job-v045-v010-r002.json"
REAL_BOT_JOB = ROOT / "projects" / "exusiai-new-covenant-koikatu-port" / "20-clothing" / "p4-normal-half-v046-v010-r002-v001" / "bot" / "p4-tutorial-job-v046-v010-r002.json"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


sys.path.insert(0, str(TOOL))
import release_identity_v010 as IDENTITY
import tutorial_clothing_v010 as CORE

R003 = load(TOOL / "run_p4_tutorial_v010_r003.py", "run_p4_tutorial_v010_r003_test")
STATE = load(TOOL / "state_material_handoff_v010_r003.py", "state_material_handoff_v010_r003_test")
TEXTURE = load(TOOL / "semantic_texture_import_v010_r003.py", "semantic_texture_import_v010_r003_test")


def write_json(path: Path, value: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def write_core_valid_result(job_path: Path) -> dict:
    document = json.loads(job_path.read_text(encoding="utf-8-sig"))
    audit = CORE.validate_p4_job(document, verify_files=True, require_output_absent=False)
    paths = CORE._p4_paths(document)
    paths["final"].parent.mkdir(parents=True, exist_ok=True)
    paths["final"].write_bytes(b"V010_R003_STATE_LOCAL_MATERIAL_REGRESSION_BUNDLE")
    if document["schema"] == CORE.P4_JOB_SCHEMA_V3:
        schema = CORE.P4_STRUCTURE_SCHEMA_V3
        status = CORE.P4_STRUCTURE_STATUS_V3
        result_path = paths["root"] / "p4-structure-authority-result-v3.json"
    else:
        schema = CORE.P4_STRUCTURE_SCHEMA_V4
        status = CORE.P4_STRUCTURE_STATUS_V4
        result_path = paths["root"] / "p4-structure-authority-result-v4.json"
    release = IDENTITY.verify_release_manifest()
    receipt = {
        **audit,
        "schema": schema,
        "status": status,
        "resultMarker": status,
        "finalBundle": str(paths["final"].resolve()),
        "finalBundleSha256": IDENTITY.sha256_file(paths["final"]),
        "finalBundleBytes": paths["final"].stat().st_size,
        "finalMaterialClosureVerified": False,
        "p5Allowed": False,
        "requiresExactMaterialClosure": True,
        "stages": [{"status": "PASS_R003_STATE_LOCAL_MATERIAL_REGRESSION"}],
        "packageAllowed": False,
        "deployAllowed": False,
        "p4JobAuthority": IDENTITY.file_descriptor(job_path.resolve()),
        "toolReleaseManifest": release["manifest"],
        "toolEntry": release["entry"],
        "sourceInputClosure": CORE._collect_p4_source_input_closure(document),
    }
    write_json(result_path, receipt)
    CORE.validate_p4_structure_authority_result(receipt, verify_files=True)
    return {
        **audit,
        "status": status,
        "resultMarker": status,
        "finalBundle": str(paths["final"].resolve()),
        "finalMaterialClosureVerified": False,
        "p5Allowed": False,
        "requiresExactMaterialClosure": True,
        "stages": receipt["stages"],
        "authorityResult": str(result_path.resolve()),
        "authorityResultSha256": IDENTITY.sha256_file(result_path),
    }


def attach_hash(value: dict) -> dict:
    payload = {key: row for key, row in value.items() if key != "contractSha256"}
    return {**payload, "contractSha256": STATE._canonical_sha256(payload)}


def descriptor(path: Path) -> dict:
    return {"path": str(path.resolve()), "sha256": IDENTITY.sha256_file(path.resolve())}


def source_row(tmp_path: Path, semantic: str, material: str, ordinal: int) -> dict:
    return {
        "targetMaterialName": material,
        "semanticMaterialId": semantic,
        "sourceBundle": str((tmp_path / "appearance.unity3d").resolve()),
        "sourceBundleSha256": "A" * 64,
        "sourceMaterialName": material,
        "sourceMaterialPathId": ordinal + 1,
        "nonTextureAppearanceFingerprint": "B" * 64,
        "fullAppearanceFingerprint": (f"{ordinal + 1:064X}")[-64:],
        "surfaceIntent": "OPAQUE_TWO_SIDED",
        "cullAuthority": "OFF_OR_EXPLICIT_DOUBLE_SIDED",
        "textureMode": "SOURCE_EXACT",
    }


def handoff(tmp_path: Path, name: str, renderer: str, materials: list[tuple[str, str]]) -> Path:
    bindings = []
    material_bindings = []
    appearances = []
    stable_ordinals = {"sem.a": 0, "sem.drop": 1, "sem.b": 2}
    source_map = {
        semantic: source_row(tmp_path, semantic, material, stable_ordinals[semantic])
        for semantic, material in materials
    }
    for slot, (semantic, material) in enumerate(materials):
        authority = source_map[semantic]
        bindings.append(
            {
                "semanticMaterialId": semantic,
                "renderer": renderer,
                "material": material,
                "slotIndex": slot,
                "surfaceIntent": authority["surfaceIntent"],
                "cullAuthority": authority["cullAuthority"],
            }
        )
        texture_path = tmp_path / f"texture_{semantic.replace('.', '_')}.png"
        if not texture_path.exists():
            texture_path.write_bytes(f"R003_TEXTURE_AUTHORITY:{semantic}".encode("utf-8"))
        material_bindings.append(
            {
                "semanticMaterialId": semantic,
                "object": renderer,
                "materialSlot": slot,
                "material": material,
                "textureRoles": {
                    "_MainTex": {
                        "state": "bound-source",
                        "sources": [
                            {
                                "sourceImage": texture_path.name,
                                "path": str(texture_path.resolve()),
                                "sha256": IDENTITY.sha256_file(texture_path),
                                "size": [1, 1],
                                "resolved": True,
                            }
                        ],
                    }
                },
            }
        )
        appearances.append(copy.deepcopy(authority))
    document = attach_hash(
        {
            "schema": STATE.HANDOFF_SCHEMA,
            "status": STATE.HANDOFF_STATUS,
            "passed": True,
            "gameCategory": "co_top",
            "issues": [],
            "materialBindingCount": len(bindings),
            "bindings": bindings,
            "materialBindings": material_bindings,
            "appearanceAuthorities": appearances,
        }
    )
    return write_json(tmp_path / f"{name}.json", document)


def direct_fixture(tmp_path: Path) -> tuple[dict, dict[str, dict]]:
    normal_materials = [("sem.a", "mat_a"), ("sem.drop", "mat_drop"), ("sem.b", "mat_b")]
    half_materials = [("sem.a", "mat_a"), ("sem.b", "mat_b")]
    normal_path = handoff(tmp_path, "normal", "normal_renderer", normal_materials)
    half_path = handoff(tmp_path, "half", "half_renderer", half_materials)
    state = attach_hash(
        {
            "schema": STATE.STATE_SCHEMA,
            "status": STATE.STATE_STATUS,
            "stateGroupId": "state_group",
            "gameCategory": "co_top",
            "normalSlotEvidence": {"materialHandoff": descriptor(normal_path)},
            "halfOffSlotEvidence": {"materialHandoff": descriptor(half_path)},
        }
    )
    state_path = write_json(tmp_path / "state.json", state)
    texture_asset = {
        "sem.a": "asset_sem_a",
        "sem.drop": "asset_sem_drop",
        "sem.b": "asset_sem_b",
    }
    renderers = [
        {
            "stateField": "rendNormal01",
            "stateKind": "NORMAL",
            "skinAuthority": {"sourceRendererId": "normal_renderer"},
            "submeshMaterials": [
                {
                    "submesh": index,
                    "semanticMaterialId": semantic,
                    "materialName": material,
                    "textureAssetName": texture_asset[semantic],
                }
                for index, (semantic, material) in enumerate(normal_materials)
            ],
        },
        {
            "stateField": "rendNormal02",
            "stateKind": "HALF_OFF",
            "skinAuthority": {"sourceRendererId": "half_renderer"},
            "submeshMaterials": [
                {
                    "submesh": index,
                    "semanticMaterialId": semantic,
                    "materialName": material,
                    "textureAssetName": texture_asset[semantic],
                }
                for index, (semantic, material) in enumerate(half_materials)
            ],
        },
    ]
    document = {
        "slot": {
            "gameCategory": "co_top",
            "rendererMappings": renderers,
            "stateRigContract": {
                "stateGroupId": "state_group",
                "p3StateRigAuthority": descriptor(state_path),
            },
        },
        "materialContract": {
            "p3MaterialHandoff": str(normal_path.resolve()),
            "p3MaterialHandoffSha256": IDENTITY.sha256_file(normal_path),
        },
        "textures": [
            {
                "assetName": texture_asset[semantic],
                "fileName": f"{texture_asset[semantic]}.png",
            }
            for semantic, _material in normal_materials
        ],
    }
    source_map = {
        row["targetMaterialName"]: row
        for row in json.loads(normal_path.read_text(encoding="utf-8"))["appearanceAuthorities"]
    }
    return document, source_map


def test_release_reopens_r002_and_immutable_r001():
    release = R003.verify_release_manifest()
    assert release["status"] == R003.RELEASE_STATUS
    assert release["predecessorManifest"] == R003._pin(R003.PREDECESSOR_MANIFEST)
    assert release["underlyingManifest"] == R003._pin(R003.CORE_MANIFEST)


def test_compact_half_slots_are_state_local(tmp_path: Path):
    document, source_map = direct_fixture(tmp_path)
    normal = Path(document["materialContract"]["p3MaterialHandoff"])
    with pytest.raises(ValueError, match="slotIndex mismatch"):
        CORE._validate_p3_material_handoff(
            normal,
            document["materialContract"]["p3MaterialHandoffSha256"],
            game_category="co_top",
            renderers=document["slot"]["rendererMappings"],
            source_map_by_target=source_map,
        )
    result = STATE.validate_state_local_material_handoffs(
        document,
        CORE._validate_p3_material_handoff,
        normal,
        document["materialContract"]["p3MaterialHandoffSha256"],
        game_category="co_top",
        renderers=document["slot"]["rendererMappings"],
        source_map_by_target=source_map,
    )
    assert result["status"] == STATE.AUDIT_STATUS
    assert result["uniqueSemanticCount"] == 3
    assert result["rendererBindingCount"] == 5
    assert [row["sourceRendererId"] for row in result["stateAuthorities"]] == ["normal_renderer", "half_renderer"]


def test_half_renderer_identity_mismatch_is_fatal(tmp_path: Path):
    document, source_map = direct_fixture(tmp_path)
    document["slot"]["rendererMappings"][1]["skinAuthority"]["sourceRendererId"] = "normal_renderer"
    normal = Path(document["materialContract"]["p3MaterialHandoff"])
    with pytest.raises(ValueError, match="renderer-local"):
        STATE.validate_state_local_material_handoffs(
            document,
            CORE._validate_p3_material_handoff,
            normal,
            document["materialContract"]["p3MaterialHandoffSha256"],
            game_category="co_top",
            renderers=document["slot"]["rendererMappings"],
            source_map_by_target=source_map,
        )


def test_half_handoff_hash_change_is_fatal(tmp_path: Path):
    document, source_map = direct_fixture(tmp_path)
    state_path = Path(document["slot"]["stateRigContract"]["p3StateRigAuthority"]["path"])
    state = json.loads(state_path.read_text(encoding="utf-8"))
    half_path = Path(state["halfOffSlotEvidence"]["materialHandoff"]["path"])
    half_path.write_text(half_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    normal = Path(document["materialContract"]["p3MaterialHandoff"])
    with pytest.raises(ValueError, match="SHA-256 changed"):
        STATE.validate_state_local_material_handoffs(
            document,
            CORE._validate_p3_material_handoff,
            normal,
            document["materialContract"]["p3MaterialHandoffSha256"],
            game_category="co_top",
            renderers=document["slot"]["rendererMappings"],
            source_map_by_target=source_map,
        )


def test_real_top_job_material_gate_passes_without_rewriting_project_job(tmp_path: Path):
    original = json.loads(REAL_JOB.read_text(encoding="utf-8-sig"))
    material = original["materialContract"]
    source_map = {row["targetMaterialName"]: row for row in material["sourceMap"]}
    audit = STATE.validate_state_local_material_handoffs(
        original,
        CORE._validate_p3_material_handoff,
        Path(material["p3MaterialHandoff"]),
        material["p3MaterialHandoffSha256"],
        game_category=original["slot"]["gameCategory"],
        renderers=original["slot"]["rendererMappings"],
        source_map_by_target=source_map,
    )
    assert audit["uniqueSemanticCount"] == 13
    assert audit["rendererBindingCount"] == 22
    assert [row["stateField"] for row in audit["stateAuthorities"]] == ["rendNormal01", "rendNormal02"]


def test_real_bot_script_imports_two_semantic_sources_without_fbx_texture_ordinals():
    document = json.loads(REAL_BOT_JOB.read_text(encoding="utf-8-sig"))
    scripts = TEXTURE.patch_scripts(document, CORE.make_p4_scripts(document))
    structure = scripts["02_structure_mesh_textures.sb3.txt"]
    closure = TEXTURE.source_texture_closure(document)
    assert structure.count("=ImportTexture(path=") == 2
    assert "Imported.TextureList" not in structure
    assert [row["assetName"] for row in closure] == [
        "exusiai_ncv_bot_tex_00_v046",
        "exusiai_ncv_bot_tex_01_v046",
    ]
    assert [row["sha256"] for row in closure] == [
        "C14996AF9F75C4AA1F052115A9778702B91E5070D6C4B7F46818E11C1DE70FE3",
        "724AB61BE357036AA10925EC334B85724595FDB4DB0DF3FE0D099627F00E9E69",
    ]
    assert "裤子腿环.png" in structure
    assert "金属.png" in structure


def test_one_target_asset_with_conflicting_semantic_source_hashes_is_fatal(tmp_path: Path):
    document, _source_map = direct_fixture(tmp_path)
    document["slot"]["rendererMappings"][1]["submeshMaterials"][1]["textureAssetName"] = "asset_sem_a"
    with pytest.raises(ValueError, match="conflicting semantic _MainTex source hashes"):
        TEXTURE.source_texture_closure(document)


def test_source_texture_hash_drift_is_fatal(tmp_path: Path):
    document, _source_map = direct_fixture(tmp_path)
    closure = TEXTURE.source_texture_closure(document)
    Path(closure[0]["path"]).write_bytes(b"tampered-after-P3-authority")
    with pytest.raises(ValueError, match="sha256 changed"):
        TEXTURE.source_texture_closure(document)


def test_atomic_adapter_build_and_reopen_with_state_local_materials(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    document = json.loads(REAL_JOB.read_text(encoding="utf-8-sig"))
    lifecycle_source = Path(document["lifecyclePlanTsv"]).read_text(encoding="utf-8-sig")
    lifecycle = tmp_path / "p42-lifecycle-r003.tsv"
    lifecycle.write_text(lifecycle_source.replace("_v044", "_v045"), encoding="utf-8")
    document["lifecyclePlanTsv"] = str(lifecycle.resolve())
    document["sha256"]["lifecyclePlanTsv"] = IDENTITY.sha256_file(lifecycle)
    document["outputRoot"] = str((tmp_path / "fresh-output").resolve())
    job_path = write_json(tmp_path / "top-job-r003.json", document)
    monkeypatch.setattr(CORE, "run_p4_job", lambda path: write_core_valid_result(path.resolve()))
    result = R003.build_job(job_path)
    assert result["adapterStatus"] == R003.ADAPTER_RESULT_STATUS
    assert result["terminalStatus"] == CORE.P4_STRUCTURE_STATUS_V4
    assert [row["stateField"] for row in result["stateMaterialHandoffClosure"]] == ["rendNormal01", "rendNormal02"]
    assert len(result["stateMaterialTextureClosure"]) == len(document["textures"])
    structure_script = Path(document["outputRoot"]) / "automation" / "02_structure_mesh_textures.sb3.txt"
    structure_text = structure_script.read_text(encoding="utf-8")
    assert structure_text.count("=ImportTexture(path=") == len(document["textures"])
    assert "Imported.TextureList" not in structure_text
    reopened = R003.audit_existing(job_path)
    assert reopened["adapterReceipt"] == result["adapterReceipt"]


def test_alpha_renderer_without_explicit_state_authority_fails(tmp_path: Path):
    document, _source_map = direct_fixture(tmp_path)
    document["slot"]["rendererMappings"].append(
        {
            "stateField": "rendAlpha01",
            "stateKind": "ALPHA",
            "skinAuthority": {"sourceRendererId": "alpha_renderer"},
            "submeshMaterials": [{"submesh": 0, "semanticMaterialId": "sem.a", "materialName": "mat_a"}],
        }
    )
    with pytest.raises(ValueError, match="explicit P3 material handoff authority for alpha"):
        STATE.resolve_state_handoffs(document)
