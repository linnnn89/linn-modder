"""Candidate-only P4 structure generation and actual compact-half rebind.

V2 is used as a low-level structure parameter schema, not as an acceptance
facade. No V004 acceptance, batch verdict or production P4 receipt is emitted.
"""
import copy
import json
import sys
from pathlib import Path

from .runtime_candidate_p35_v002 import candidate_row, load_candidate, pin, require, require_p4_policy
from .util import read_json, require_file, sha256_file

ROOT = Path(r"tools/clothing-sb3-packer/deps/KKCharaTutorialClothingBuilderV010")
CANDIDATE_COMPAT_PLUGIN = Path(__file__).resolve().parents[1] / "sb3_plugin" / "KKCharaCandidateMeshCompatibilityV001.dll"


def make_scripts(document):
    require(document.get("schema") == "kkchara.p4-runtime-candidate-job.v1", "candidate P4 schema required")
    authority = document["candidateAuthority"]
    require(authority.get("p3FinalVisualAccepted") is False, "candidate cannot promote visual acceptance")
    receipt = load_candidate(authority["receipt"])
    row = candidate_row(receipt, authority["slotId"])
    require_p4_policy(row, half_weight_policy="EXPLICIT_INDEPENDENT_HALF",
                      supported_states=["normal", "half"], legacy=True)
    require(document["slot"]["categoryNo"] == row["makerCategory"] and document["slot"]["gameCategory"] == row["makerSlot"],
            "candidate Maker/category assignment changed")
    renderers = document["slot"]["rendererMappings"]
    require(len(renderers) == 2 and {r["stateField"] for r in renderers} == {"rendNormal01", "rendNormal02"}, "one normal/half renderer required")
    inputs = {entry["id"]: entry for entry in document["fbxInputs"]}
    for renderer in renderers:
        state = "normal" if renderer["stateField"] == "rendNormal01" else "half"
        source = inputs[renderer["fbxInput"]]
        require(source["sha256"] == row[state]["fbx"]["sha256"], "P4 FBX content not from candidate")
        require_file(Path(source["path"]), sha256=source["sha256"])
        skin = read_json(pin(row[state]["preparedSkin"]))["renderers"][0]
        require(len(renderer["submeshMaterials"]) == len(skin["materialSlots"]), "P4 submeshes not from candidate")
        require([m["sourceP3MaterialName"] for m in sorted(renderer["submeshMaterials"], key=lambda m:m["submesh"])] == skin["materialSlots"],
                "P4 source material order differs from actual FBX")
    require(document["slot"]["rigFbxInput"] == next(r["fbxInput"] for r in renderers if r["stateField"] == "rendNormal01"),
            "half rig must not become the runtime rig")
    require(bool(document.get("materialContract", {}).get("sourceMap")), "canonical Unity material source map required")
    primitive = copy.deepcopy(document)
    primitive["schema"] = "kkchara.kklive.p4-tutorial-job.v2"
    primitive.pop("candidateAuthority")
    sys.path.insert(0, str(ROOT))
    import tutorial_clothing_v010 as core
    import state_host_and_rig_map_v010_r004 as host
    core.validate_p4_job(primitive, verify_files=True, require_output_absent=False)
    scripts = core.make_p4_scripts(primitive)
    mapping = read_json(pin(row["stateMap"]))["halfToNormalPaletteIndices"]
    plan = host.state_host_and_rig_plan(primitive, {"independentStateAuthorityAudit": {"halfToNormalPaletteIndexMap": mapping}})
    require(plan is not None, "candidate state host plan missing")
    q = lambda value: json.dumps(str(value), ensure_ascii=False)
    lines = scripts["02_structure_mesh_textures.sb3.txt"].splitlines()
    lines.insert(0, f"LoadPlugin({q(ROOT / 'KKCharaP4StateHostAndRigMapV001.dll')})")
    target = next(i for i, line in enumerate(lines) if line.startswith(f"targetFrame{plan['normalRendererIndex']}="))
    lines.insert(target, "EnsureTutorialHalfStateHostByNormalCloneV001(editor=animatorEditor, " + ", ".join(
        key + "=" + q(plan[key]) for key in ("normalStatePath", "normalHostPath", "halfStatePath", "halfHostPath")) + ")")
    rename = f"animatorEditor.SetFrameName(id=targetFrame{plan['halfRendererIndex']}, name={q(plan['halfRendererName'])})"
    target = lines.index(rename)
    csv = ",".join(map(str, mapping))
    lines.insert(target + 1, "RebindTutorialHalfRendererToNormalRigV001(editor=animatorEditor, "
                 + f"normalRendererName={q(plan['normalRendererName'])}, halfRendererName={q(plan['halfRendererName'])}, halfToNormalMapCsv={q(csv)})")
    scripts["02_structure_mesh_textures.sb3.txt"] = "\n".join(lines) + "\n"
    require_file(CANDIDATE_COMPAT_PLUGIN)
    normals = scripts["06_fresh_reopen_normals.sb3.txt"].splitlines()
    normals.insert(0, f"LoadPlugin({q(CANDIDATE_COMPAT_PLUGIN)})")
    normal_report_root = core._p4_paths(primitive)["reports"]
    occurrence = 0
    cursor = 0
    while cursor < len(normals):
        line = normals[cursor]
        if ".CalculateNormals(" in line:
            editor_name = line.split(".CalculateNormals(", 1)[0]
            mesh_id = line.split("id=", 1)[1].split(",", 1)[0]
            report = normal_report_root / f"p4_candidate_zero_normal_repair_{occurrence:02d}.tsv"
            normals.insert(cursor + 1, "RepairZeroLengthNormalsV001(editor=" + editor_name +
                           f", meshId={mesh_id}, reportTsv={q(report)})")
            occurrence += 1
            cursor += 1
        cursor += 1
    require(occurrence == len(renderers), "candidate normal repair injection count mismatch")
    scripts["06_fresh_reopen_normals.sb3.txt"] = "\n".join(normals) + "\n"
    audit = scripts["08_one_fresh_reopen_audit.sb3.txt"].splitlines()
    audit.insert(0, f"LoadPlugin({q(ROOT / 'KKCharaP4MappedStateAuditV001.dll')})")
    final_path = lambda r: r["targetFramePath"].rsplit("/", 1)[0] + "/" + r["targetRendererName"]
    normal = next(r for r in renderers if r["stateField"] == "rendNormal01")
    half = next(r for r in renderers if r["stateField"] == "rendNormal02")
    report = core._p4_paths(primitive)["reports"] / "p4_mapped_half_runtime_rig_fresh.tsv"
    audit.insert(-1, "AuditMappedHalfRendererPaletteV001(parser=parser, "
                 + f"rootName={q(document['slot']['templateRootName'])}, normalRendererPath={q(final_path(normal))}, "
                 + f"halfRendererPath={q(final_path(half))}, halfToNormalMapCsv={q(csv)}, reportTsv={q(report)})")
    scripts["08_one_fresh_reopen_audit.sb3.txt"] = "\n".join(audit) + "\n"
    return scripts
