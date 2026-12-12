"""Native clothing state hosts and source-space-correct single-rig skinning.

The default half policy copies the normal state's skin through a proved vertex
correspondence. Independent half weights require an explicit parameter.
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import time
from pathlib import Path

from .clothing_state_semantics_v002 import normalize_state_semantics
from .half_weight_reuse_v001 import build_imported_reuse_artifacts, build_half_reuse_authority
from .native_rig_authority_v001 import DEFAULT_RIG_POLICY, native_rig_parameters
from .runtime_candidate_p35_v002 import candidate_row, load_candidate, pin, require, require_p4_policy
from .runtime_candidate_p4_v002 import CANDIDATE_COMPAT_PLUGIN, ROOT as CLOTHING_ROOT
from .util import atomic_json_new, read_json, require_file, sha256_file
from . import multi_renderer_v001 as multi

ROOT = Path(__file__).resolve().parents[1]
SKIN_PLUGIN = ROOT / "sb3_plugin/KKCharaCandidateSkinR047.dll"
HALF_IMPORT_PLUGIN = ROOT / "sb3_plugin/KKCharaCandidateHalfImportV001.dll"
DEFAULT_HALF_POLICY = "REUSE_NORMAL_VERTEX_MAP"
POLICIES = {DEFAULT_HALF_POLICY, "EXPLICIT_INDEPENDENT_HALF"}
NATIVE_GEOMETRY_BASIS = "SOURCE_FBX_WORLD_NATIVE_SEMANTICS_V004"
Q = lambda value: json.dumps(str(value), ensure_ascii=False)


def descriptor(path: Path) -> dict:
    return {"path": str(path.resolve()), "sha256": sha256_file(path)}


def half_policy(document: dict) -> str:
    policy = document["candidateAuthority"].get("halfWeightPolicy", DEFAULT_HALF_POLICY)
    require(policy in POLICIES, "Unknown halfWeightPolicy; independent half weights must be explicitly requested")
    return policy


def _candidate_inputs(document: dict) -> dict:
    authority = document["candidateAuthority"]
    require(authority.get("p3FinalVisualAccepted") is False, "Review candidate cannot promote P3 acceptance")
    row = candidate_row(load_candidate(authority["receipt"]), authority["slotId"])
    if authority.get("statePolicy") == "ON_OFF_ONLY":
        require(row.get("statePolicy") == "ON_OFF_ONLY",
                "P4 ON_OFF_ONLY must match the pinned P3.5 source state policy")
    require((document["slot"]["categoryNo"], document["slot"]["gameCategory"]) ==
            (row["makerCategory"], row["makerSlot"]), "Candidate Maker assignment changed")
    mappings = document["slot"]["rendererMappings"]
    states = authority["stateSemantics"].get("supportedStateKinds", ["normal", "half"])
    require_p4_policy(row, half_weight_policy=half_policy(document), supported_states=states)
    require(states in (["normal"], ["normal", "half"]) and (multi.enabled(document) or len(mappings) == len(states))
            and {r["stateKind"] for r in mappings} == set(states),
            "Renderer states must match the native category's supported states")
    inputs = {r["id"]: r for r in document["fbxInputs"]}
    if multi.enabled(document):
        multi.validate(document, row)
    for renderer in mappings:
        state = renderer["stateKind"]
        item = inputs[renderer["fbxInput"]]
        mesh_row = multi.renderer_row(document, renderer, row)
        require(item["sha256"].upper() == mesh_row[state]["fbx"]["sha256"].upper(), "Candidate FBX pin changed")
        require_file(Path(item["path"]), sha256=item["sha256"])
        skin = read_json(pin(mesh_row[state]["preparedSkin"]))["renderers"][0]
        multi.validate_renderer_palette(len(skin["orderedPaletteFullPaths"]), renderer["targetRendererName"])
        require([r["sourceP3MaterialName"] for r in renderer["submeshMaterials"]] == skin["materialSlots"],
                "Candidate source material order differs")
    normal = next(r for r in mappings if r["stateKind"] == "normal")
    if multi.enabled(document):
        rig = inputs[document['slot']['rigFbxInput']]
        require(rig['sha256'].upper()==row['normal']['fbx']['sha256'].upper(), 'Union normal FBX must supply the sole runtime rig')
        require_file(Path(rig['path']),sha256=rig['sha256'])
    else:
        require(document["slot"]["rigFbxInput"] == normal["fbxInput"], "Only the normal FBX supplies the runtime rig")
    return row


def prepare_document(document: dict, *, blender_exe: str | None = None) -> dict:
    """Prepare new recipe files and, for default reuse, a read-only FBX inventory."""
    started = time.perf_counter()
    rig_policy = native_rig_parameters(document["candidateAuthority"])
    result = normalize_state_semantics(document)
    row = _candidate_inputs(result)
    policy = half_policy(result)
    require(not multi.enabled(result) or policy=='EXPLICIT_INDEPENDENT_HALF', 'Partition V1 requires explicit half weights; default reuse is not implemented')
    has_half = any(r["stateKind"] == "half" for r in result["slot"]["rendererMappings"])
    lineage_pin = result["candidateAuthority"].get("sourceLineage")
    require(lineage_pin is None or (policy == DEFAULT_HALF_POLICY and has_half and blender_exe is not None),
            "Source lineage requires normal/half reuse and configured Blender")
    output = Path(result["outputRoot"]).resolve()
    authority_dir = output / "candidate-skin-inputs-v002"
    authority_dir.mkdir(parents=True, exist_ok=False)
    require_file(SKIN_PLUGIN)
    contract = {"schema": "kkchara.candidate-skin-contract.v2", "halfWeightPolicy": policy,
                "rigCoordinatePolicy": rig_policy,
                "hasHalfOffRenderer": has_half,
                "plugin": descriptor(SKIN_PLUGIN), "matrixTolerance": 0.001,
                "normalPreparedSkin": row["normal"]["preparedSkin"], "halfPreparedSkin": row["half"]["preparedSkin"]}
    if multi.enabled(result):
        contract['rendererPartition'] = multi.validate(result,row)
    if lineage_pin is not None:
        contract["sourceLineage"] = copy.deepcopy(lineage_pin)
    native_pin = result["candidateAuthority"].get("nativeRigAuthority")
    native_sources = result["candidateAuthority"].get("nativeRigSources")
    if native_sources is not None:
        from .native_rig_authority_v001 import build_native_rig_authority
        native_pin = build_native_rig_authority(
            candidate_receipt_pin=result["candidateAuthority"]["receipt"],
            slot_id=result["candidateAuthority"]["slotId"],
            native_capture_pin=native_sources["nativeCapture"], p2_report_pin=native_sources["p2Report"],
            p3_manifest_pin=native_sources["p3Manifest"], root_framework_catalog_pin=native_sources["rootFrameworkCatalog"],
            framework_prefab=native_sources.get("frameworkPrefab"),
            output_json=authority_dir / "native-rig-authority.json", output_tsv=authority_dir / "native-rig-world.tsv")
        result["candidateAuthority"]["nativeRigAuthority"] = copy.deepcopy(native_pin)
        contract["nativeRigSources"] = copy.deepcopy(native_sources)
    if native_pin is not None:
        from .native_rig_authority_v001 import validate_native_rig_authority
        native = validate_native_rig_authority(
            native_pin, normal_fbx_pin=row["normal"]["fbx"],
            normal_prepared_skin_pin=row["normal"]["preparedSkin"])
        require((native["slotId"], native["makerSlot"], native["makerCategory"]) ==
                (result["candidateAuthority"]["slotId"], row["makerSlot"], row["makerCategory"]),
                "Native rig authority belongs to another clothing slot/Maker assignment")
        contract["nativeRigAuthority"] = copy.deepcopy(native_pin)
        contract["nativeRigTsv"] = copy.deepcopy(native["targetRigTsv"])
        contract["nativeGeometryBasis"] = NATIVE_GEOMETRY_BASIS
        from .native_aux_affine_v005 import plan_auxiliary_helpers
        contract["affineAuxiliaryHelpers"] = plan_auxiliary_helpers(native)
    from . import native_bind_space_v001 as native_bind
    native_bind.prepare(result["candidateAuthority"], contract, authority_dir)
    if policy == DEFAULT_HALF_POLICY and has_half:
        contract["halfImportPlugin"] = descriptor(require_file(HALF_IMPORT_PLUGIN))
        correspondence_options = {"allow_reversed_faces": True}
        if blender_exe is not None:
            correspondence_options.update(normalFbxPin=row["normal"]["fbx"], halfFbxPin=row["half"]["fbx"], blenderExe=blender_exe)
        # Reject unsupported topology before starting an external process.
        if lineage_pin is not None:
            from .source_lineage_v001 import build_proof
            contract["controlPointProof"] = build_proof(lineage_pin, result["candidateAuthority"]["receipt"], row, blender_exe, authority_dir)
            correspondence_options["controlPointProofPin"] = contract["controlPointProof"]
        else:
            contract["controlPointProof"] = build_half_reuse_authority(
                row["normal"]["preparedSkin"], row["half"]["preparedSkin"], authority_dir / "control-point-proof.json", **correspondence_options)
        lines = ['LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
                 'LoadPlugin(PluginDirectory+"SB3UtilityPlugins.dll")',
                 'LoadPlugin(PluginDirectory+"SB3UtilityFBX.dll")', f"LoadPlugin({Q(SKIN_PLUGIN)})"]
        inputs = {item["id"]: item for item in result["fbxInputs"]}
        dumps = {}
        for renderer in result["slot"]["rendererMappings"]:
            state = renderer["stateKind"]
            source = inputs[renderer["fbxInput"]]
            dump = authority_dir / (state + "-vertices.tsv")
            dumps[state] = dump
            lines.extend([
                f"{state}=ImportFbx(path={Q(source['path'])}, averageNormals=False, negateQuaternionFlips=False, forceTypeSampled=False)",
                f"WriteCandidateImportedMeshInventoryV002(imported={state}, meshIndex={renderer['importedMeshIndex']}, reportTsv={Q(dump)})"])
        marker = "PASS_CANDIDATE_SKIN_READONLY_INVENTORY_V002"
        lines.append(f"Log({Q(marker)})")
        script = authority_dir / "inventory.sb3.txt"
        script.write_text("\n".join(lines) + "\n", encoding="utf-8")
        phase = time.perf_counter()
        completed = subprocess.run([result["sb3UtilityScriptExe"], str(script)], capture_output=True,
                                   timeout=120, cwd=str(Path(result["sb3UtilityScriptExe"]).parent))
        (authority_dir / "inventory.log").write_bytes(completed.stdout + completed.stderr)
        log = (completed.stdout + completed.stderr).decode("utf-8", errors="replace")
        require(completed.returncode == 0 and marker in log and all(p.is_file() for p in dumps.values()),
                "FBX read-only inventory failed; see " + str(authority_dir / "inventory.log"))
        contract["inventorySeconds"] = time.perf_counter() - phase
        contract["reuse"] = build_imported_reuse_artifacts(
            row["normal"]["preparedSkin"], row["half"]["preparedSkin"], descriptor(dumps["normal"]), descriptor(dumps["half"]),
            authority_dir / "imported-vertex-proof.json", authority_dir / "half-normal-vertex-map.tsv", uv_transform="NEGATE_V", **correspondence_options)
    lifecycle = authority_dir / "lifecycle-plan.tsv"
    rows = ["assetId\tassetKind\townerPath\tcomponentClass\tfieldName\tmode\trendererPaths"]
    for field in ("rendNormal01", "rendNormal02", "rendAlpha01", "rendAlpha02"):
        paths = [r["targetFramePath"].rsplit("/", 1)[0] + "/" + r["targetRendererName"]
                 for r in result["slot"]["rendererMappings"] if r["materialGroup"] == field]
        rows.append("\t".join((result["outputStem"], "CLOTHES", result["slot"]["templateRootName"],
                               "ChaClothesComponent", field, "SET" if paths else "CLEAR", ";".join(paths))))
    lifecycle.write_text("\n".join(rows) + "\n", encoding="utf-8")
    result["lifecyclePlanTsv"] = str(lifecycle)
    result["sha256"]["lifecyclePlanTsv"] = sha256_file(lifecycle)
    contract["preparationSeconds"] = time.perf_counter() - started
    result["candidateAuthority"].update(halfWeightPolicy=policy, rigCoordinatePolicy=rig_policy, skinV002=contract)
    audit_warnings = result.setdefault("allowedWarnings", {}).setdefault("08_one_fresh_reopen_audit.sb3.txt", [])
    avatar_warning = f'Warning! Avatar computed for Transform "{result["slot"]["templateRootName"]}".'
    avatar_row = next((r for r in audit_warnings if r["exact"] == avatar_warning), None)
    if avatar_row is None:
        avatar_row = {"exact": avatar_warning, "count": 0, "reason": "Fresh-open renderer audits."}
        audit_warnings.append(avatar_row)
    avatar_row["count"] += len(result["slot"]["rendererMappings"])
    avatar_row["reason"] += " Each additional V002 skin audit opens the native virtual animator."
    return result


def fresh_audit_lines(document: dict, parser: str, report_root: Path) -> tuple[list[str], list[Path]]:
    lines, reports = [], []
    for renderer in document["slot"]["rendererMappings"]:
        state = multi.report_key(renderer)
        expected = Path(document["outputRoot"]) / "reports" / f"candidate-skin-v002-{state}.tsv"
        report = report_root / f"candidate-skin-v002-fresh-{state}.tsv"
        reports.append(report)
        lines.append("AuditCandidateRendererSkinV002(" + f"parser={parser}, rootName={Q(document['slot']['templateRootName'])}, "
                     + f"rendererName={Q(renderer['targetRendererName'])}, expectedReportTsv={Q(expected)}, reportTsv={Q(report)})")
    return lines, reports


def make_scripts(document: dict) -> dict[str, str]:
    require("skinV002" in document.get("candidateAuthority", {}), "Prepare candidate native state/skin parameters first")
    _candidate_inputs(document)
    skin_contract = document["candidateAuthority"]["skinV002"]
    from . import native_bind_space_v001 as native_bind
    native_bind_tsv = native_bind.validate(document["candidateAuthority"], skin_contract)
    require(document["candidateAuthority"].get("sourceLineage") == skin_contract.get("sourceLineage"),
            "Prepared source lineage changed; reprepare")
    if skin_contract.get("sourceLineage") is not None:
        pin(skin_contract["sourceLineage"])
        pin(skin_contract["controlPointProof"])
    native_pin = document["candidateAuthority"].get("nativeRigAuthority")
    require(native_pin == skin_contract.get("nativeRigAuthority"), "Prepared native rig authority changed")
    rig_policy = native_rig_parameters(document["candidateAuthority"])
    require(rig_policy == skin_contract.get("rigCoordinatePolicy"), "Prepared rig coordinate policy changed; reprepare")
    require(document["candidateAuthority"].get("nativeRigSources") == skin_contract.get("nativeRigSources"), "Prepared native rig source parameters changed")
    require(rig_policy != DEFAULT_RIG_POLICY or native_pin is not None,
            "Prepared native semantic route is missing its generated native rig authority; reprepare, never fall back to legacy")
    require_file(SKIN_PLUGIN, sha256=skin_contract["plugin"]["sha256"])
    native_args = ""
    if native_pin is not None:
        require(rig_policy == DEFAULT_RIG_POLICY, "Native authority requires native semantic rig policy")
        require(skin_contract.get("nativeGeometryBasis") == NATIVE_GEOMETRY_BASIS,
                "Prepared native geometry basis changed; reprepare with semantic V004")
        pin(native_pin)
        native_tsv = pin(skin_contract["nativeRigTsv"])
        from .native_aux_affine_v005 import plan_auxiliary_helpers
        require(skin_contract.get("affineAuxiliaryHelpers", []) ==
                plan_auxiliary_helpers(read_json(pin(native_pin))),
                "Prepared affine helper plan changed; reprepare from native authority")
        native_args = f", nativeRigAuthorityTsv={Q(native_tsv)}"
    else:
        require("nativeRigTsv" not in skin_contract, "Native rig TSV requires an explicit pinned authority")
        require("nativeGeometryBasis" not in skin_contract, "Native geometry basis requires an explicit pinned authority")
        require(not skin_contract.get("affineAuxiliaryHelpers"), "Affine helpers require native authority")
    policy = half_policy(document)
    require(policy == skin_contract["halfWeightPolicy"], "Prepared half policy changed")
    mapping = ""
    if policy == DEFAULT_HALF_POLICY and any(r["stateKind"] == "half" for r in document["slot"]["rendererMappings"]):
        mapping = str(pin(skin_contract["reuse"]["vertexMapTsv"]))
        pin(skin_contract["reuse"]["proof"])
        require(skin_contract.get("halfImportPlugin") == descriptor(require_file(HALF_IMPORT_PLUGIN)),
                "Half import preparation plugin changed or missing; reprepare")
    primitive = copy.deepcopy(document)
    primitive["schema"] = "kkchara.kklive.p4-tutorial-job.v2"
    primitive.pop("candidateAuthority")
    for renderer in primitive["slot"]["rendererMappings"]:
        for key in ("stateKind", "materialGroup", "nativeRendererPath", "candidateSlotId", "partitionCloneFrom"):
            renderer.pop(key, None)
    if str(CLOTHING_ROOT) not in sys.path:
        sys.path.insert(0, str(CLOTHING_ROOT))
    import tutorial_clothing_v010 as core
    scripts = core.make_p4_scripts(primitive)
    paths = core._p4_paths(primitive)
    normal = next(r for r in document["slot"]["rendererMappings"] if r["stateKind"] == "normal")
    input_indices = {item["id"]: i for i, item in enumerate(document["fbxInputs"])}
    normal_index = input_indices[document['slot']['rigFbxInput']]
    lines = scripts["02_structure_mesh_textures.sb3.txt"].splitlines()
    lines.insert(0, f"LoadPlugin({Q(SKIN_PLUGIN)})")
    if mapping:
        lines.insert(0, f"LoadPlugin({Q(HALF_IMPORT_PLUGIN)})")
    matches = [i for i, line in enumerate(lines) if line.startswith("animatorEditor.AddFrame(srcFrame=")]
    require(len(matches) == 1, "Expected one normal rig import")
    rig_report = paths["reports"] / "candidate-rig-v002.tsv"
    rig_entry = "AddCandidateRigNativeSemanticWorldV004" if native_pin is not None else "AddCandidateRigPreserveWorldV002"
    skin_entry = "FinalizeCandidateRendererNativeSemanticSkinV004" if native_pin is not None else "FinalizeCandidateRendererSkinV002"
    if skin_contract.get("affineAuxiliaryHelpers"):
        rig_entry = "AddCandidateRigNativeAffineWorldV005"
        skin_entry = "FinalizeCandidateRendererNativeAffineSkinV005"
    if multi.enabled(document):
        require(native_pin is not None, 'Renderer partition requires native rig authority')
        skin_entry = 'FinalizeCandidateRendererPartitionSkinV006'
    lines[matches[0]] = (f"{rig_entry}(editor=animatorEditor, "
        + f"imported=workspace{normal_index}.Imported, rootName={Q(document['slot']['donorRigFrameName'])}, "
        + f"destParentId=0{native_args}, tolerance=0.001, reportTsv={Q(rig_report)})")
    clones=[]
    for renderer in document['slot']['rendererMappings']:
        if renderer.get('partitionCloneFrom'):
            clones.append(f"CreateCandidateStateRendererHostV006(editor=animatorEditor, sourcePath={Q(renderer['partitionCloneFrom'])}, newName={Q(renderer['targetFramePath'].rsplit('/',1)[-1])})")
    lines[matches[0]+1:matches[0]+1]=clones
    for ordinal, renderer in enumerate(document["slot"]["rendererMappings"]):
        rename = f"animatorEditor.SetFrameName(id=targetFrame{ordinal}, name={Q(renderer['targetRendererName'])})"
        require(lines.count(rename) == 1, "Renderer rename point missing")
        state = renderer["stateKind"]
        if state == "half" and policy == DEFAULT_HALF_POLICY:
            source_index = input_indices[renderer["fbxInput"]]
            replacement = [line for line in lines if line.startswith(f"meshId{ordinal}=animatorEditor.ReplaceMeshRenderer(")]
            require(len(replacement) == 1, "Half mesh replacement point missing or ambiguous")
            replace_at = lines.index(replacement[0])
            import_report = paths["reports"] / "candidate-half-import-v001-half.tsv"
            lines.insert(replace_at, f"PrepareCandidateImportedHalfSkinV001(imported=workspace{source_index}.Imported, "
                + f"meshIndex={renderer['importedMeshIndex']}, normalImported=workspace{normal_index}.Imported, "
                + f"normalMeshIndex={normal['importedMeshIndex']}, halfVertexMapTsv={Q(mapping)}, reportTsv={Q(import_report)})")
            lines.insert(replace_at + 2, f"RestoreCandidateImportedHalfSkinV001(imported=workspace{source_index}.Imported, "
                + f"meshIndex={renderer['importedMeshIndex']})")
        report = paths["reports"] / f"candidate-skin-v002-{multi.report_key(renderer)}.tsv"
        partition_args = f', runtimeRigImported=workspace{normal_index}.Imported, affineAuxiliary=True' if multi.enabled(document) else ''
        lines.insert(lines.index(rename) + 1, f"{skin_entry}(editor=animatorEditor, "
            + f"imported=workspace{input_indices[renderer['fbxInput']]}.Imported, meshIndex={renderer['importedMeshIndex']}, "
            + f"rendererName={Q(renderer['targetRendererName'])}, rigRootName={Q(document['slot']['donorRigFrameName'])}, "
            + f"weightPolicy={Q('SOURCE_NORMAL' if state == 'normal' else policy)}, normalImported=workspace{normal_index}.Imported, "
            + f"normalMeshIndex={normal['importedMeshIndex']}, halfVertexMapTsv={Q(mapping if state == 'half' else '')}{native_args}{partition_args}, tolerance=0.001, reportTsv={Q(report)})")
    scripts["02_structure_mesh_textures.sb3.txt"] = "\n".join(lines) + "\n"
    normals = scripts["06_fresh_reopen_normals.sb3.txt"].splitlines()
    normals.insert(0, f"LoadPlugin({Q(CANDIDATE_COMPAT_PLUGIN)})")
    normals.insert(0, f"LoadPlugin({Q(SKIN_PLUGIN)})")
    for index in reversed(range(len(normals))):
        if ".CalculateNormals(" in normals[index]:
            editor = normals[index].split(".CalculateNormals(")[0]
            mesh_id = normals[index].split("id=", 1)[1].split(",", 1)[0]
            report = paths["reports"] / f"p4_candidate_zero_normal_repair_{index:02d}.tsv"
            normals.insert(index + 1, f"RepairZeroLengthNormalsV001(editor={editor}, meshId={mesh_id}, reportTsv={Q(report)})")
    save_index = next(i for i, line in enumerate(normals) if line.startswith("unityEditor.SaveUnity3d("))
    bounds_lines = []
    for renderer in document["slot"]["rendererMappings"]:
        witness = paths["reports"] / f"candidate-skin-v002-{multi.report_key(renderer)}.tsv"
        tangent_report = paths["reports"] / f"candidate-tangents-v002-{multi.report_key(renderer)}.tsv"
        bounds_lines.append(f"RepairCandidateTangentsFromSourceWitnessV002(editor=animatorEditor, rendererName={Q(renderer['targetRendererName'])}, expectedReportTsv={Q(witness)}, reportTsv={Q(tangent_report)})")
        report = paths["reports"] / f"candidate-bounds-v002-{multi.report_key(renderer)}.tsv"
        bounds_lines.append(f"RefreshCandidateRendererBoundsV002(editor=animatorEditor, rendererName={Q(renderer['targetRendererName'])}, reportTsv={Q(report)})")
        if native_bind_tsv is not None:
            bind_report = paths["reports"] / f"native-bind-space-v001-{multi.report_key(renderer)}.tsv"
            bounds_lines.append(f"EncodeCandidateNativeBindSpaceV001(editor=animatorEditor, rendererName={Q(renderer['targetRendererName'])}, "
                + f"rigRootName={Q(document['slot']['donorRigFrameName'])}, nativeBindAuthorityTsv={Q(native_bind_tsv)}, "
                + f"expectedReportTsv={Q(witness)}, reportTsv={Q(bind_report)})")
    normals[save_index:save_index] = bounds_lines
    scripts["06_fresh_reopen_normals.sb3.txt"] = "\n".join(normals) + "\n"
    audit, _ = fresh_audit_lines(document, "parser", paths["reports"])
    lines = scripts["08_one_fresh_reopen_audit.sb3.txt"].splitlines()
    lines.insert(0, f"LoadPlugin({Q(SKIN_PLUGIN)})")
    lines[-1:-1] = audit
    scripts["08_one_fresh_reopen_audit.sb3.txt"] = "\n".join(lines) + "\n"
    return scripts
