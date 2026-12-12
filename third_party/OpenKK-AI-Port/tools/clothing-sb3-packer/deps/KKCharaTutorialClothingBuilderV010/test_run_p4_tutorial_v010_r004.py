from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest


ROOT = Path(r"<OPENKK_ROOT>")
TOOL = ROOT / "toolchain" / "KKCharaTutorialClothingBuilderV010"
BOT_JOB = (
    ROOT
    / "projects/exusiai-new-covenant-koikatu-port/20-clothing"
    / "p4-normal-half-v047-v010-r003-v001/bot/p4-tutorial-job-v047-v010-r003.json"
)
TOP_JOB = (
    ROOT
    / "projects/exusiai-new-covenant-koikatu-port/20-clothing"
    / "p4-normal-half-v048-v010-r003-v001/top/p4-tutorial-job-v048-v010-r003.json"
)

sys.path.insert(0, str(TOOL))
import release_identity_v010 as IDENTITY
import run_p4_tutorial_v010_r004 as R004
import state_host_and_rig_map_v010_r004 as STATE
import test_run_p4_tutorial_v010_r003 as R003_TEST
import tutorial_clothing_v010 as CORE


def write_json(path: Path, value: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def load_job(path: Path, output_root: Path) -> tuple[Path, dict]:
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    document["outputRoot"] = str(output_root.resolve())
    return write_json(output_root.parent / (path.stem + "-r004-regression.json"), document), document


def plan_and_scripts(document: dict) -> tuple[dict, dict[str, str]]:
    with R004._r004_core(document) as (core, _identity, _r002, _r003):
        preflight = core.validate_p4_job(document, verify_files=True, require_output_absent=False)
        plan = STATE.state_host_and_rig_plan(document, preflight)
        assert plan is not None
        scripts = core.make_p4_scripts(document)
    return plan, scripts


def test_release_reopens_immutable_r003_and_r001():
    release = R004.verify_release_manifest()
    assert release["status"] == R004.RELEASE_STATUS
    assert release["predecessorManifest"] == R004._pin(R004.PREDECESSOR_MANIFEST)
    assert release["underlyingManifest"] == R004._pin(R004.CORE_MANIFEST)


def test_real_bot_script_creates_missing_host_before_lookup_and_rebinds_after_insert():
    document = json.loads(BOT_JOB.read_text(encoding="utf-8-sig"))
    plan, scripts = plan_and_scripts(document)
    lines = scripts["02_structure_mesh_textures.sb3.txt"].splitlines()
    ensure = next(index for index, line in enumerate(lines) if "EnsureTutorialHalfStateHostByNormalCloneV001" in line)
    half_lookup = next(index for index, line in enumerate(lines) if line.startswith("targetFrame1=animatorEditor.GetFrameIdByPath("))
    half_replace = next(index for index, line in enumerate(lines) if line.startswith("meshId1=animatorEditor.ReplaceMeshRenderer("))
    half_rename = next(index for index, line in enumerate(lines) if line.startswith("animatorEditor.SetFrameName(id=targetFrame1"))
    rebind = next(index for index, line in enumerate(lines) if "RebindTutorialHalfRendererToNormalRigV001" in line)
    assert ensure < half_lookup < half_replace < half_rename < rebind
    assert plan["halfStatePath"].endswith("/n_bot_b")
    assert plan["halfHostPath"].endswith("/n_bot_b/o_bot_pants03")
    assert plan["halfToNormalPaletteIndexMap"] == [0, 1, 3, 4, 5, 6, 7, 9, 11, 12, 13, 14]
    assert scripts["02_structure_mesh_textures.sb3.txt"].count("Imported.TextureList") == 0


def test_rig_helper_is_renderer_pptr_only_and_mesh_byte_guarded():
    source = R004.STATE_PLUGIN_SOURCE.read_text(encoding="utf-8")
    method = source.split("public static void RebindTutorialHalfRendererToNormalRigV001", 1)[1]
    assert "half.m_Bones[halfIndex] =" in method
    assert "half.m_RootBone =" in method
    assert "SerializeMesh(half.m_Mesh.instance)" in method
    assert "Half mesh serialized bytes changed during PPtr-only rebind" in method
    assert ".m_BoneNameHashes[" not in method
    assert ".m_RootBoneNameHash =" not in method
    assert ".m_BindPose" not in method.split("editor.Changed = true;", 1)[0].split("byte[] halfMeshBefore", 1)[1]
    assert ".m_Skin" not in method


def test_build_audit_and_sidecar_keep_all_three_closures(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    job_path, document = load_job(TOP_JOB, tmp_path / "atomic-output")
    monkeypatch.setattr(CORE, "run_p4_job", lambda path: R003_TEST.write_core_valid_result(path.resolve()))
    built = R004.build_job(job_path)
    audited = R004.audit_existing(job_path)
    sidecar = json.loads((Path(document["outputRoot"]) / R004.RESULT_NAME).read_text(encoding="utf-8"))
    for field in (
        "stateMaterialHandoffClosure",
        "stateMaterialTextureClosure",
        "stateHostAndRigClosure",
    ):
        assert built[field] == audited[field] == sidecar[field]


def run_real_stage02(job_authority: Path, tmp_path: Path, nonidentity: bool) -> tuple[dict, dict, str]:
    job_path, document = load_job(job_authority, tmp_path / "real-output")
    with R004._r004_core(document) as (core, _identity, _r002, _r003):
        core.prepare_p4_job(job_path)
        paths = core._p4_paths(document)
        plan = STATE.state_host_and_rig_plan(
            document,
            core.validate_p4_job(document, verify_files=True, require_output_absent=False),
        )
        assert plan is not None
        structure_path = paths["scripts"] / "02_structure_mesh_textures.sb3.txt"
        if nonidentity:
            text = structure_path.read_text(encoding="utf-8")
            ensure = next(line for line in text.splitlines() if "EnsureTutorialHalfStateHostByNormalCloneV001" in line)
            shared_parent = plan["normalStatePath"].rsplit("/", 1)[0]
            setup = "\n".join(
                [
                    f"sharedParentIdR004=animatorEditor.GetFrameIdByPath(path={quote(shared_parent)})",
                    "animatorEditor.SetFrameSRT(id=sharedParentIdR004, sX=1.125, sY=0.875, sZ=1.25, rX=7.5, rY=-11.25, rZ=4.5, tX=0.125, tY=-0.25, tZ=0.375)",
                    f"normalStateIdR004=animatorEditor.GetFrameIdByPath(path={quote(plan['normalStatePath'])})",
                    "animatorEditor.SetFrameSRT(id=normalStateIdR004, sX=0.95, sY=1.05, sZ=1.15, rX=-3.5, rY=8.25, rZ=12.0, tX=-0.15, tY=0.225, tZ=-0.325)",
                    f"normalHostIdR004=animatorEditor.GetFrameIdByPath(path={quote(plan['normalHostPath'])})",
                    "animatorEditor.SetFrameSRT(id=normalHostIdR004, sX=1.2, sY=0.8, sZ=1.1, rX=5.0, rY=6.0, rZ=-7.0, tX=0.35, tY=0.45, tZ=-0.55)",
                    ensure,
                ]
            )
            structure_path.write_text(text.replace(ensure, setup, 1), encoding="utf-8")
        executable = Path(document["sb3UtilityScriptExe"])
        allowed = core._validated_allowed_warnings(document)
        for name in ("01_clone_template.sb3.txt", "02_structure_mesh_textures.sb3.txt"):
            stage_warnings = allowed.get(name, [])
            if name == "02_structure_mesh_textures.sb3.txt" and document["slot"]["gameCategory"] == "co_bot":
                # V047 is an immutable failed predecessor whose project job omitted
                # the warnings already present in its own R003 Stage02 log.  The
                # isolated algorithm regression classifies only this fixed, exact
                # fixture set; R004 never rewrites the project job or warning ABI.
                root_name = document["slot"]["templateRootName"]
                stage_warnings = [
                    {"exact": f'Warning! Avatar computed for Transform "{root_name}".', "count": 1},
                    {"exact": "Warning! Tangents are generated automatically.", "count": 2},
                    {"exact": "Warning! Mesh M_Body is not triangulated. It gets triangulated now.", "count": 2},
                    {"exact": "Warning! Mesh M_Body is split by material(4)!", "count": 1},
                    {"exact": "Warning! Mesh M_Body is split by material(2)!", "count": 1},
                    {
                        "exact": f"Warning! Avatar {root_name}->{root_name} has no translation for Transform o_bot_pants03. Reinserting.",
                        "count": 1,
                    },
                ]
            core._run_script(
                executable,
                paths["scripts"] / name,
                paths["logs"],
                core.P4_STAGE_MARKERS[name],
                stage_warnings,
            )

        normal_final = plan["normalStatePath"] + "/" + plan["normalRendererName"]
        half_final = plan["halfStatePath"] + "/" + plan["halfRendererName"]
        map_csv = ",".join(str(value) for value in plan["halfToNormalPaletteIndexMap"])
        mapped_report = paths["reports"] / "r004_mapped_palette_fresh.tsv"
        audit_script = paths["scripts"] / "r004_fresh_state_host_and_rig_audit.sb3.txt"
        audit_script.write_text(
            "\n".join(
                [
                    'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
                    f"LoadPlugin({quote(str(Path(document['templateClonePluginDll'])))})",
                    f"LoadPlugin({quote(str(R004.STATE_PLUGIN))})",
                    f"LoadPlugin({quote(str(Path(document['stateRigMapAuditPluginDll'])))})",
                    f"parser=OpenUnity3d(path={quote(str(paths['stage02']))})",
                    "unityEditor=Unity3dEditor(parser=parser)",
                    "PreloadTutorialGameObjectClosureV002("
                    f"sourceEditor=unityEditor, sourceComponentIndex={int(document['slot']['targetRootComponentIndex'])}, "
                    f"expectedRootName={quote(document['slot']['templateRootName'])})",
                    f"virtualAnimator=unityEditor.OpenVirtualAnimator(componentIndex={int(document['slot']['targetRootComponentIndex'])})",
                    "animatorEditor=AnimatorEditor(parser=virtualAnimator)",
                    "AuditTutorialStateRendererHostsV001("
                    f"editor=animatorEditor, normalStatePath={quote(plan['normalStatePath'])}, "
                    f"normalHostPath={quote(normal_final)}, halfStatePath={quote(plan['halfStatePath'])}, "
                    f"halfHostPath={quote(half_final)})",
                    "AuditMappedHalfRendererPaletteV001("
                    f"parser=parser, rootName={quote(document['slot']['templateRootName'])}, "
                    f"normalRendererPath={quote(normal_final)}, halfRendererPath={quote(half_final)}, "
                    f"halfToNormalMapCsv={quote(map_csv)}, reportTsv={quote(str(mapped_report))})",
                    'Log("PASS_R004_REAL_STAGE02_FRESH_STATE_HOST_AND_RIG_AUDIT")',
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        _record, output = core._run_script(
            executable,
            audit_script,
            paths["logs"],
            "PASS_R004_REAL_STAGE02_FRESH_STATE_HOST_AND_RIG_AUDIT",
            [
                {
                    "exact": f'Warning! Avatar computed for Transform "{document["slot"]["templateRootName"]}".',
                    "count": 2,
                }
            ],
        )
    return document, plan, output


@pytest.mark.parametrize(
    ("job", "nonidentity"),
    [(BOT_JOB, True), (TOP_JOB, False)],
    ids=["bot-missing-half-host-nonidentity-parent", "top-wrong-resolved-half-pointers"],
)
def test_real_bot_and_top_stage02_fresh_runtime_rig_closure(job: Path, nonidentity: bool, tmp_path: Path):
    document, plan, output = run_real_stage02(job, tmp_path, nonidentity)
    assert "PASS_R004_REAL_STAGE02_FRESH_STATE_HOST_AND_RIG_AUDIT" in output
    assert plan["rendererPayloadCloned"] is False
    assert plan["meshPayloadCloned"] is False
    assert plan["materialPayloadCloned"] is False
    assert Path(document["outputRoot"]).is_dir()
