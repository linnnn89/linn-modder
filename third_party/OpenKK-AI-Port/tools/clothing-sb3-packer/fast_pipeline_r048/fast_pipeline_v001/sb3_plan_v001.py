from __future__ import annotations

import importlib.util
import json
import math
import re
import shutil
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType
from typing import Any

from .r006_gate_v001 import validate_accepted_r006
from .package_v001 import discover_bundle_sidecars
from .unity_plan_v001 import UNITY_PROJECT, _root_and_counts, prepare_unity_batch
from .util import (
    atomic_json_new,
    normalized_zip_path,
    read_json,
    require_file,
    run_process_bounded,
    sha256_file,
)


CLOTHING_ROOT = Path(r"tools/clothing-sb3-packer/deps/KKCharaTutorialClothingBuilderV010").resolve()
ACCESSORY_CORE = Path(r"tools/p0-kklive-blender-addon\tutorial_accessory.py").resolve()
ACCESSORY_V014 = Path(r"tools/clothing-sb3-packer/deps/KKCharaAccessoryRuntimeV014\runtime_parent_contract_v014.py").resolve()
ACCESSORY_V014_R006 = Path(
    r"tools/clothing-sb3-packer/deps/KKCharaAccessoryRuntimeV014\runtime_parent_contract_v014_r006.py"
).resolve()
COPY_PLUGIN = Path(r"tools/p0-kklive-blender-addon\sb3_plugins\KKLiveP4MaterialPasteV002.dll").resolve()
APPEARANCE_PLUGIN = Path(
    r"tools/clothing-sb3-packer/deps/KKCharaExactMaterialClosureV003R006\KKLiveMaterialAppearanceClosureV003R006R004.dll"
).resolve()
PROCESS_PLUGIN = Path(__file__).resolve().parents[1] / "sb3_plugin" / "KKCharaFastPipelineProcessV001.dll"
TIMING_PLUGIN = Path(__file__).resolve().parents[1] / "sb3_plugin" / "KKCharaFastPipelineTimingV001.dll"
EXACT_COMMIT_PLUGIN = Path(__file__).resolve().parents[1] / "sb3_plugin" / "KKCharaExactCommitV001.dll"
SAVE_ARGS = (
    'keepBackup=False, backupExtension=".unit-y3d", background=False, '
    "clearMainAsset=True, pathIDsMode=-1, compressionLevel=2, compressionBufferSize=262144"
)
TERMINAL_MARKER = "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_SB3_V001"


def _q(value: object) -> str:
    return json.dumps(str(value), ensure_ascii=False)


def _load(path: Path, name: str, *, add_root: Path | None = None) -> ModuleType:
    root = str(add_root or path.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load reusable pure script generator: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _p4_scripts(document: dict[str, Any]) -> dict[str, str]:
    schema = str(document.get("schema", ""))
    if schema == 'kkchara.kklive.p4-accessory-job.candidate-v1':
        from .local_accessory_candidate_v001 import make_scripts
        return make_scripts(document)
    if schema == "kkchara.p4-runtime-candidate-job.v1":
        from .runtime_candidate_p4_v003 import make_scripts
        return make_scripts(document)
    if schema in {
        "kkchara.kklive.p4-accessory-job.v1",
        "kkchara.kklive.p4-accessory-job.v2",
        "kkchara.kklive.p4-accessory-job.v3",
    }:
        core = _load(
            ACCESSORY_CORE,
            "kkchara_live.tutorial_accessory",
            add_root=ACCESSORY_CORE.parents[1],
        )
        core.validate_p4_accessory_job(document, verify_files=True, require_output_absent=False)
        return core.make_p4_accessory_scripts(document)
    if schema.startswith("kkchara.kklive.p4-accessory-job"):
        r006 = _load(
            ACCESSORY_V014_R006,
            "kkchara_fast_accessory_v014_r006",
            add_root=ACCESSORY_V014_R006.parent,
        )
        release = Path(str(document.get("p3ReleaseManifest", ""))).resolve()
        if release == r006.P3_R006_MANIFEST:
            r006.validate_axis_neutral_preflight(document)
            with r006._predecessor_r006_scope(document):
                mode = r006.predecessor._p3_mode(document)
                with r006.predecessor._core_compatibility_view(document, mode):
                    r006.predecessor.core.validate_job(
                        document, verify_files=True, require_output_absent=False,
                    )
                    return r006.predecessor.core.make_scripts(document)
        module = _load(ACCESSORY_V014, "kkchara_fast_accessory_v014", add_root=ACCESSORY_V014.parent)
        module.validate_job(document, verify_files=True, require_output_absent=False)
        return module.make_scripts(document)
    if schema == "kkchara.kklive.p4-tutorial-job.v1":
        core = _load(
            CLOTHING_ROOT / "tutorial_clothing_v010.py",
            "kkchara_fast_clothing_v010_legacy_core",
            add_root=CLOTHING_ROOT,
        )
        core.validate_p4_job(document, verify_files=True, require_output_absent=False)
        return core.make_p4_scripts(document)
    wrapper = _load(
        CLOTHING_ROOT / "run_p4_tutorial_v010_r004.py",
        "kkchara_fast_clothing_v010_r004",
        add_root=CLOTHING_ROOT,
    )
    with wrapper._r004_core(document) as (core, _identity, _r002, _r003):
        core.validate_p4_job(document, verify_files=True, require_output_absent=False)
        return core.make_p4_scripts(document)


def _r006_accessory_preflight(document: dict[str, Any]) -> dict[str, Any] | None:
    if not str(document.get("schema", "")).startswith("kkchara.kklive.p4-accessory-job"):
        return None
    module = _load(
        ACCESSORY_V014_R006,
        "kkchara_fast_accessory_v014_r006_preflight",
        add_root=ACCESSORY_V014_R006.parent,
    )
    if Path(str(document.get("p3ReleaseManifest", ""))).resolve() != module.P3_R006_MANIFEST:
        return None
    return module.validate_axis_neutral_preflight(document)


def _is_internal_stage_open(line: str, output_root: Path) -> bool:
    if "=OpenUnity3d(path=" not in line:
        return False
    match = re.search(r"OpenUnity3d\(path=(\"(?:[^\"\\]|\\.)*\")\)", line)
    if not match:
        return False
    try:
        path = Path(json.loads(match.group(1))).resolve()
        path.relative_to(output_root.resolve())
        return True
    except (ValueError, json.JSONDecodeError):
        return False


def _consolidate_p4(
    *, scripts: dict[str, str], output_root: Path, slot_ordinal: int,
) -> tuple[list[str], Path, list[Path]]:
    lines: list[str] = []
    texture_vars: dict[str, str] = {}
    loaded_plugins: set[str] = set()
    saved_paths: list[Path] = []
    reports: set[Path] = set()
    audit_script = ""
    bundle_open_ordinal = 0
    for name in sorted(scripts):
        if name.startswith("03_"):
            continue
        if name.startswith("08_"):
            audit_script = scripts[name]
        stage_variables: list[str] = []
        stage_parsers: list[str] = []
        for raw in scripts[name].splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith("LoadPlugin("):
                if line in loaded_plugins:
                    continue
                loaded_plugins.add(line)
            save_match = re.search(r"SaveUnity3d\(path=(\"(?:[^\"\\]|\\.)*\")", line)
            if save_match:
                save_path = Path(json.loads(save_match.group(1))).resolve()
                try:
                    save_path.relative_to(output_root.resolve())
                except ValueError as exc:
                    raise ValueError(f"P4 stage attempted to save outside its output root: {save_path}") from exc
                saved_paths.append(save_path)
            for report_match in re.finditer(
                r"(?:reportTsv|reportPath|reportJson)=(\"(?:[^\"\\]|\\.)*\")", line,
            ):
                report_path = Path(json.loads(report_match.group(1))).resolve()
                try:
                    report_path.relative_to(output_root.resolve())
                except ValueError:
                    continue
                reports.add(report_path)
            tokens = sorted(set(re.findall(r"__(?:ACCESSORY_)?TEXTURE_EDITOR_INDEX_\d+__", line)))
            for token in tokens:
                variable = texture_vars.get(token)
                if variable is None:
                    index = int(re.search(r"(\d+)", token).group(1))
                    variable = f"fastTextureIndex{slot_ordinal}_{index}"
                    texture_vars[token] = variable
                    # Texture asset names occur in the preceding script and are
                    # stable; replace the old probe token with a direct in-process
                    # ComponentIndex lookup extracted from the generator output.
                    asset_pattern = re.compile(rf"assetName[^\n]*")
                    del asset_pattern
                line = line.replace(token, variable)
            is_bundle_open = re.match(r"^[A-Za-z_][A-Za-z0-9_]*=OpenUnity3d\(", line)
            if is_bundle_open:
                bundle_open_ordinal += 1
                open_key = f"slot={slot_ordinal:03d} open={bundle_open_ordinal:03d}"
                lines.append(f'Log("FAST_P4_BUNDLE_OPEN_BEGIN {open_key}")')
            lines.append(line)
            if is_bundle_open:
                lines.append(f'Log("FAST_P4_BUNDLE_OPEN_END {open_key}")')
            assignment = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=", line)
            if assignment and assignment.group(1) not in stage_variables:
                stage_variables.append(assignment.group(1))
            parser_assignment = re.match(
                r"^([A-Za-z_][A-Za-z0-9_]*)=OpenUnity3d\(", line,
            )
            if parser_assignment and parser_assignment.group(1) not in stage_parsers:
                stage_parsers.append(parser_assignment.group(1))
        # Every generator script was originally a separate SB3 process.  At the
        # same boundary in the resident process, release all parser streams and
        # variable roots so the following fresh reopen cannot observe stale
        # cabinets, component indices, or managed editor objects.
        for variable in reversed(stage_parsers):
            lines.append(f"DisposeSb3StreamOwnerV001(value={variable})")
        for variable in reversed(stage_variables):
            lines.append(f"{variable}=0")
        if stage_parsers:
            lines.append("CollectReleasedSb3ObjectsV001()")
    if not saved_paths:
        raise ValueError("P4 generator emitted no staged SaveUnity3d output")
    final_stage = saved_paths[-1]
    audit_open_paths = {
        Path(json.loads(match.group(1))).resolve()
        for match in re.finditer(r"OpenUnity3d\(path=(\"(?:[^\"\\]|\\.)*\")", audit_script)
    }
    if not audit_script or final_stage not in audit_open_paths:
        raise ValueError("P4 stage 08 does not freshly reopen the final staged bundle")
    validate_stage_report_registrations(sorted(reports), "P4/P4.2")
    lines.append(f'Log("PASS_FAST_P4_IN_MEMORY_SLOT_{slot_ordinal:03d}")')
    return lines, final_stage, sorted(reports)


def _dedupe_plugin_loads(lines: list[str]) -> list[str]:
    result: list[str] = []
    loaded: set[str] = set()
    for line in lines:
        if line.startswith("LoadPlugin("):
            if line in loaded:
                continue
            loaded.add(line)
        result.append(line)
    return result


def _texture_names(p4: dict[str, Any]) -> list[str]:
    if str(p4.get("schema", "")).startswith("kkchara.kklive.p4-accessory-job"):
        return [row["assetName"] for item in p4["items"] for row in item["textures"]]
    textures = p4.get("textures")
    if not isinstance(textures, list):
        textures = p4.get("contract", {}).get("textures", [])
    return [row["assetName"] for row in textures]


def _inject_texture_indices(lines: list[str], p4: dict[str, Any], slot_ordinal: int) -> list[str]:
    names = _texture_names(p4)
    result: list[str] = []
    emitted: set[str] = set()
    for line in lines:
        variables = re.findall(rf"fastTextureIndex{slot_ordinal}_(\d+)", line)
        for raw_index in variables:
            variable = f"fastTextureIndex{slot_ordinal}_{raw_index}"
            if variable in emitted:
                continue
            index = int(raw_index)
            if index >= len(names):
                raise ValueError("Generated P4 texture probe index is outside the declared texture array")
            component_variable = variable + "Component"
            result.append(
                f"{component_variable}=unityEditor.ComponentIndex(name={_q(names[index])}, clsIDname=\"Texture2D\")"
            )
            result.append(
                f"{variable}=EncodeTextureEditorIndexV001(componentIndex={component_variable})"
            )
            emitted.add(variable)
        result.append(line)
    return result


def _renderer_rows(p4: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if str(p4.get("schema", "")).startswith("kkchara.kklive.p4-accessory-job"):
        for item in p4["items"]:
            for renderer in item["renderers"]:
                material_rows = sorted(renderer["submeshMaterials"], key=lambda row: row["submesh"])
                expected = int(renderer.get("expectedSubmeshCount", len(material_rows)))
                if len(material_rows) != expected or [int(row["submesh"]) for row in material_rows] != list(range(expected)):
                    raise ValueError(f"Renderer submesh material authority is not contiguous: {renderer['targetRendererName']}")
                result.append(
                    {
                        "rendererName": renderer["targetRendererName"],
                        "rendererPath": renderer.get("resultRendererPath", renderer["targetFramePath"]),
                        "rendererKind": renderer["expectedKind"],
                        "materials": [row["materialName"] for row in material_rows],
                        "semantics": [
                            row.get(
                                "semanticMaterialId",
                                "legacy." + re.sub(r"[^A-Za-z0-9_.-]+", "_", str(row["materialName"])),
                            )
                            for row in material_rows
                        ],
                    }
                )
        if not result:
            raise ValueError("Accessory P4 renderer authority is empty; ExactMaterial binding cannot be audited")
        return result
    if p4.get("schema") == "kkchara.kklive.p4-tutorial-job.v1":
        slot = p4.get("slot")
        expected_row = p4.get("expected")
        material_rows = p4.get("submeshMaterials")
        if (
            not isinstance(slot, dict)
            or not isinstance(expected_row, dict)
            or not isinstance(material_rows, list)
            or not material_rows
        ):
            raise ValueError("Legacy V1 P4 renderer/submesh authority is incomplete")
        target_name = slot.get("targetRendererName")
        target_path = slot.get("targetFramePath")
        if (
            not isinstance(target_name, str)
            or not target_name
            or not isinstance(target_path, str)
            or "/" not in target_path
            or expected_row.get("finalRendererCount") != 1
            or expected_row.get("finalRendererName") != target_name
        ):
            raise ValueError("Legacy V1 P4 final renderer authority is inconsistent")
        ordered = sorted(material_rows, key=lambda row: row.get("submesh", -1))
        expected_count = expected_row.get("submeshCount")
        if (
            isinstance(expected_count, bool)
            or not isinstance(expected_count, int)
            or expected_count <= 0
            or len(ordered) != expected_count
            or [row.get("submesh") for row in ordered] != list(range(expected_count))
            or any(not isinstance(row.get("materialName"), str) or not row["materialName"] for row in ordered)
        ):
            raise ValueError("Legacy V1 P4 renderer submesh material authority is not contiguous")
        return [
            {
                "rendererName": target_name,
                "rendererPath": target_path.rsplit("/", 1)[0] + "/" + target_name,
                "rendererKind": "SkinnedMeshRenderer",
                "materials": [row["materialName"] for row in ordered],
                "semantics": [
                    row.get(
                        "semanticMaterialId",
                        "legacy."
                        + re.sub(r"[^A-Za-z0-9_.-]+", "_", str(row["materialName"])),
                    )
                    for row in ordered
                ],
            }
        ]
    renderers = p4.get("slot", {}).get("rendererMappings")
    if not isinstance(renderers, list):
        renderers = p4.get("contract", {}).get("renderers", [])
    for renderer in renderers:
        parent = renderer["targetFramePath"].rsplit("/", 1)[0]
        material_rows = sorted(renderer["submeshMaterials"], key=lambda row: row["submesh"])
        expected = int(renderer.get("expectedSubmeshCount", len(material_rows)))
        if len(material_rows) != expected or [int(row["submesh"]) for row in material_rows] != list(range(expected)):
            raise ValueError(f"Renderer submesh material authority is not contiguous: {renderer['targetRendererName']}")
        result.append(
            {
                "rendererName": renderer["targetRendererName"],
                "rendererPath": parent + "/" + renderer["targetRendererName"],
                "rendererKind": "SkinnedMeshRenderer",
                "materials": [row["materialName"] for row in material_rows],
                "semantics": [
                    row.get(
                        "semanticMaterialId",
                        "legacy." + re.sub(r"[^A-Za-z0-9_.-]+", "_", str(row["materialName"])),
                    )
                    for row in material_rows
                ],
            }
        )
    if not result:
        raise ValueError("P4 renderer authority is empty; ExactMaterial binding cannot be audited")
    return result


def _patch_p4_inputs(
    p4: dict[str, Any], slot: dict[str, Any], *, stage_root: Path | None = None,
) -> None:
    """Apply the accepted/new P3.5 FBX paths to a read-only parameter seed."""
    normal = slot["states"]["normal"].get("fbx")
    half = slot["states"]["half"].get("fbx")
    if not normal or not half:
        raise ValueError(f"Slot {slot['id']} lacks resolved normal/half FBX inputs")
    if p4.get('candidateAuthority', {}).get('rendererPartition'):
        # R041: every compact FBX has its own pinned source. The legacy ordinal
        # normal/half rewrite would replace chunks by the oversized union mesh.
        for row in p4['fbxInputs']:
            source = require_file(Path(row['path']), sha256=row['sha256'])
            if stage_root is not None:
                folder=stage_root.resolve()/'inputs';folder.mkdir(parents=True,exist_ok=True)
                target=folder/(row['id']+'-'+source.name)
                if target.exists(): raise FileExistsError(target)
                shutil.copyfile(source,target)
                require_file(target,sha256=row['sha256']);row['path']=str(target)
        return
    if stage_root is not None:
        inputs_root = stage_root.resolve() / "inputs"
        inputs_root.mkdir(parents=True, exist_ok=True)
        staged: dict[tuple[str, str], str] = {}
        values: list[str] = []
        for state, raw in (("normal", normal), ("half", half)):
            source = Path(str(raw)).resolve()
            source_hash = sha256_file(source)
            key = (str(source).casefold(), source_hash)
            destination = staged.get(key)
            if destination is None:
                target = inputs_root / f"{state}-{source_hash[:12]}-{source.name}"
                if target.exists():
                    raise ValueError(f"fail-if-exists staged P3 FBX: {target}")
                shutil.copyfile(source, target)
                if sha256_file(source) != source_hash or sha256_file(target) != source_hash:
                    raise ValueError(f"P3 FBX changed while staging a read-only SB3 input: {source}")
                destination = str(target)
                staged[key] = destination
            values.append(destination)
        normal, half = values
    if str(p4.get("schema", "")).startswith("kkchara.kklive.p4-accessory-job"):
        # Every supported accessory seed has exactly one FBX input.  It cannot
        # truthfully consume two different state files, so fail closed instead
        # of silently discarding the half-state authority.
        if Path(normal).resolve() != Path(half).resolve() or sha256_file(Path(normal)) != sha256_file(Path(half)):
            raise ValueError(f"Single-input accessory P4 seed requires identical normal/half FBX: {slot['id']}")
        for item in p4["items"]:
            item["fbx"] = normal
            sha = p4.get("sha256")
            if isinstance(sha, dict):
                sha[f"item.{item['id']}.fbx"] = sha256_file(Path(normal))
        row = slot.get("_resolvedP3Row")
        closure = slot.get("_resolvedP3Closure")
        if row is not None or closure is not None:
            if not isinstance(row, dict) or not isinstance(closure, dict) or len(p4["items"]) != 1:
                raise ValueError(f"Fresh accessory P3 closure is incomplete or ambiguous: {slot['id']}")
            # Legacy ACCESSORY_CLOTHES seeds predate the R006 runtime-parent and
            # material-handoff closure.  Their P3 cache authority is still
            # pinned independently, while the seed's own SHA map is updated
            # above.  R006 LOCAL_ROOT must always carry the complete closure.
            if p4["items"][0].get("route") == "ACCESSORY_CLOTHES":
                return
            receipt = closure.get("deliveryReceipt")
            tool = closure.get("receiptTool")
            if not isinstance(receipt, dict) or not isinstance(tool, dict):
                raise ValueError(f"Fresh accessory P3 closure lacks receipt/tool pins: {slot['id']}")
            release_manifest = Path(str(tool.get("releaseManifest", ""))).resolve()
            release_sha = str(tool.get("releaseManifestSha256", "")).upper()
            require_file(release_manifest, sha256=release_sha, label="fresh P3 release manifest")
            p4["p3ReleaseManifest"] = str(release_manifest)
            p4["p3ReleaseManifestSha256"] = release_sha
            p4["p3DeliveryReceipt"] = str(Path(str(receipt["path"])).resolve())
            p4["p3DeliveryReceiptSha256"] = str(receipt["sha256"]).upper()
            runtime_path = Path(str(row.get("runtimeParentAuthority", ""))).resolve()
            runtime_sha = str(row.get("runtimeParentAuthoritySha256", "")).upper()
            require_file(runtime_path, sha256=runtime_sha, label="fresh P3 runtime-parent authority")
            runtime = p4["items"][0].get("runtimeParent")
            if not isinstance(runtime, dict):
                raise ValueError(f"Accessory P4 seed lacks runtimeParent authority: {slot['id']}")
            runtime["p3RuntimeParentAuthority"] = str(runtime_path)
            runtime["p3RuntimeParentAuthoritySha256"] = runtime_sha
            material_path = Path(str(row.get("materialHandoff", ""))).resolve()
            material_sha = str(row.get("materialHandoffSha256", "")).upper()
            require_file(material_path, sha256=material_sha, label="fresh P3 material handoff")
            material_contract = p4.get("materialContract")
            if not isinstance(material_contract, dict):
                raise ValueError(f"Accessory P4 seed lacks materialContract authority: {slot['id']}")
            material_contract["p3MaterialHandoff"] = str(material_path)
            material_contract["p3MaterialHandoffSha256"] = material_sha
        return
    if p4.get("schema") == "kkchara.kklive.p4-tutorial-job.v1":
        if normal != half:
            raise ValueError(f"Legacy single-state P4 seed requires identical normal/half FBX: {slot['id']}")
        p4["fbx"] = normal
        sha = p4.get("sha256")
        if not isinstance(sha, dict):
            raise ValueError(f"Legacy P4 seed lacks its SHA authority map: {slot['id']}")
        sha["fbx"] = sha256_file(Path(normal))
        return
    inputs = p4.get("fbxInputs")
    if not isinstance(inputs, list):
        inputs = p4.get("contract", {}).get("fbxInputs", [])
    if not inputs:
        raise ValueError(f"Clothing P4 seed has no fbxInputs: {slot['id']}")
    for index, row in enumerate(inputs):
        input_id = str(row.get("id", "")).casefold()
        resolved = half if "half" in input_id or (len(inputs) > 1 and index == 1) else normal
        row["path"] = resolved
        row["sha256"] = sha256_file(Path(resolved))


def _validate_direct_exact_bindings(
    rows: list[dict[str, Any]], p4: dict[str, Any], slot_id: str,
) -> list[dict[str, Any]]:
    renderers = _renderer_rows(p4)
    expected: dict[tuple[str, int], tuple[str, str]] = {}
    for renderer in renderers:
        path = str(renderer["rendererPath"]).replace("\\", "/").strip("/")
        for submesh, (material, semantic) in enumerate(zip(renderer["materials"], renderer["semantics"])):
            expected[(path, submesh)] = (str(material), str(semantic))
    actual: dict[tuple[str, int], tuple[str, str]] = {}
    for index, row in enumerate(rows):
        path = str(row.get("rendererPath", "")).replace("\\", "/").strip("/")
        submesh = row.get("submesh")
        if isinstance(submesh, bool) or not isinstance(submesh, int) or submesh < 0:
            raise ValueError(f"Direct ExactMaterial submesh is invalid for {slot_id}[{index}]")
        key = (path, submesh)
        if key in actual:
            raise ValueError(f"Direct ExactMaterial binding is duplicated for {slot_id}: {key}")
        actual[key] = (str(row["targetMaterialName"]), str(row["semanticMaterialId"]))
    if actual != expected:
        missing = sorted(set(expected) - set(actual))
        extra = sorted(set(actual) - set(expected))
        wrong = sorted(key for key in set(actual) & set(expected) if actual[key] != expected[key])
        raise ValueError(
            f"Direct ExactMaterial bindings differ from P4 renderer/submesh authority for {slot_id}: "
            f"missing={missing[:3]} extra={extra[:3]} wrong={wrong[:3]}"
        )
    return renderers


def _exact_monobehaviour_warning_contract(
    counts: Any, *, slot_id: str, required: bool = False,
) -> dict[str, Any]:
    """Close the legacy ExactMaterial warning allowance into one slot group.

    The accepted material-appearance jobs declare warning totals for the old
    separate-process copy/stage/bind/audit phases.  In the resident pipeline,
    SB3 opens the source parser lazily: opening the handle is quiet, while the
    bind window visits the unavailable script metadata twice (lazy source
    materialization plus binding/finalization) and the fresh audit visits it
    once.  Only the qualified shape below is accepted: no copy/stage warnings
    and equal bind/audit PathID sets.
    """
    phase_names = ("copy", "stage", "bind", "audit")
    if counts is None:
        if required:
            raise ValueError(
                f"ExactMaterial warning-count authority is absent for slot {slot_id}"
            )
        normalized = {name: 0 for name in phase_names}
    else:
        if not isinstance(counts, dict) or set(counts) != set(phase_names):
            raise ValueError(
                f"ExactMaterial warning-count authority must contain exactly {phase_names} "
                f"for slot {slot_id}"
            )
        normalized = {}
        for name in phase_names:
            value = counts[name]
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(
                    f"ExactMaterial warning count {name} must be a nonnegative integer "
                    f"for slot {slot_id}"
                )
            normalized[name] = value
    if normalized["copy"] != 0 or normalized["stage"] != 0:
        raise ValueError(
            f"ExactMaterial copy/stage MonoBehaviour warnings are not qualified for slot {slot_id}"
        )
    if normalized["bind"] != normalized["audit"]:
        raise ValueError(
            f"ExactMaterial bind/audit MonoBehaviour warning counts differ for slot {slot_id}"
        )
    unique_paths = normalized["bind"]
    phase_contracts = [
        {"name": "SOURCE_OPEN", "uniquePathCount": 0, "occurrencesPerPath": 0},
        {
            "name": "BIND",
            "uniquePathCount": unique_paths,
            "occurrencesPerPath": 2 if unique_paths else 0,
        },
        {
            "name": "FRESH_AUDIT",
            "uniquePathCount": unique_paths,
            "occurrencesPerPath": 1 if unique_paths else 0,
        },
    ]
    return {
        "phaseCounts": normalized,
        "uniquePathCount": unique_paths,
        "occurrencesPerPath": 3 if unique_paths else 0,
        "residentPhases": phase_contracts,
    }


def _p5_monobehaviour_warning_contract(
    slot: dict[str, Any], p4: dict[str, Any],
) -> dict[str, Any] | None:
    """Derive the resident warning boundary from the P5 component authority."""
    reference = slot.get("p5JobSeed")
    if not isinstance(reference, dict) or not isinstance(reference.get("path"), str):
        return None
    seed = read_json(Path(reference["path"]))
    if seed.get("schema") != "kkchara.unity.p5-components-job.v2":
        raise ValueError(f"Unsupported P5 warning-count authority for slot {slot['id']}")
    root_counts = _root_and_counts(slot, p4, seed)
    runtime = slot.get("runtime")
    if isinstance(runtime, dict):
        implant_count = runtime.get("implantCount")
        dynamic_bone_count = runtime.get("dynamicBoneCount")
    else:
        implant_count = seed.get("expectedImplantCount")
        dynamic_bone_count = seed.get("expectedDynamicBoneCount")
    component_counts = {
        "chaClothes": root_counts.get("expectedChaClothesCount"),
        "chaAccessory": root_counts.get("expectedChaAccessoryCount"),
        "chaCustomHair": root_counts.get("expectedChaCustomHairCount"),
        "implant": implant_count,
        "dynamicBone": dynamic_bone_count,
    }
    for name, value in component_counts.items():
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(
                f"P5 warning-count authority {name} must be a nonnegative integer "
                f"for slot {slot['id']}"
            )
    unique_paths = sum(component_counts.values())
    return _exact_monobehaviour_warning_contract(
        {"copy": 0, "stage": 0, "bind": unique_paths, "audit": unique_paths},
        slot_id=slot["id"],
        required=True,
    )


def _normalize_exact(slot: dict[str, Any], p4: dict[str, Any]) -> dict[str, Any]:
    material = slot["exactMaterial"]
    material_contract = p4.get("materialContract")
    p5_warning_contract = _p5_monobehaviour_warning_contract(slot, p4)
    warning_contract = p5_warning_contract or _exact_monobehaviour_warning_contract(
        None, slot_id=slot["id"]
    )
    rows: list[dict[str, Any]] = []
    direct = bool(material.get("mappings"))
    if direct:
        rows = [dict(row) for row in material["mappings"]]
    elif material.get("jobSeed") is not None:
        seed = read_json(Path(material["jobSeed"]["path"]))
        legacy_warning_contract = _exact_monobehaviour_warning_contract(
            seed.get("expectedMonoBehaviourLoadWarningCounts"),
            slot_id=slot["id"],
            required=seed.get("schema") == "kkchara.material-appearance-closure-job.v2",
        )
        if (
            p5_warning_contract is not None
            and legacy_warning_contract["uniquePathCount"]
            != p5_warning_contract["uniquePathCount"]
        ):
            raise ValueError(
                "ExactMaterial warning-count authority differs from the P5 component "
                f"authority for slot {slot['id']}: "
                f"exact={legacy_warning_contract['uniquePathCount']} "
                f"p5={p5_warning_contract['uniquePathCount']}"
            )
        warning_contract = p5_warning_contract or legacy_warning_contract
        if seed.get("schema") == "kkchara.material-appearance-closure-job.v2":
            sources = []
            for source in seed["sources"]:
                materials = []
                for row in source["materials"]:
                    ordinal = sum(len(existing["materials"]) for existing in sources) + len(materials)
                    materials.append(
                        {
                            **row,
                            "semanticMaterialId": "legacy." + re.sub(r"[^A-Za-z0-9_.-]+", "_", row["targetMaterialName"]),
                            "textureOverrides": row.get("textureOverrides", []),
                            "stagingMaterialName": "__kkfast_staging_legacy_" + str(ordinal),
                        }
                    )
                sources.append({**source, "materials": materials})
            seed_renderers = [
                {
                    "rendererName": row["rendererName"],
                    "rendererPath": row["rendererName"],
                    "rendererKind": "SkinnedMeshRenderer",
                    "materials": row["materialNames"],
                    "semantics": ["legacy." + re.sub(r"[^A-Za-z0-9_.-]+", "_", value) for value in row["materialNames"]],
                }
                for row in seed["rendererMaterialMappings"]
            ]
            renderers = _renderer_rows(p4)
            seed_bindings = {
                row["rendererName"]: tuple(row["materials"]) for row in seed_renderers
            }
            p4_bindings = {
                row["rendererName"]: tuple(row["materials"]) for row in renderers
            }
            if seed_bindings != p4_bindings:
                raise ValueError(
                    f"ExactMaterial jobSeed renderer/material bindings differ from P4 for slot {slot['id']}"
                )
            for source in sources:
                require_file(Path(source["sourceBundle"]), sha256=source["sourceBundleSha256"], label="exact source bundle")
            return {
                "sources": sources,
                "renderers": renderers,
                "fingerprintPlans": False,
                "monoBehaviourLoadWarningContract": warning_contract,
            }
        if seed.get("materialContract", {}).get("sourceMap"):
            rows = [dict(row) for row in seed["materialContract"]["sourceMap"]]
        else:
            raise ValueError(f"No exact material authority can be normalized for slot {slot['id']}")
    elif material.get("authority") == "P4_MATERIAL_CONTRACT_SOURCE_MAP":
        if not isinstance(material_contract, dict) or not isinstance(material_contract.get("sourceMap"), list):
            raise ValueError(f"P4 exact-material sourceMap authority is absent for slot {slot['id']}")
        rows = [dict(row) for row in material_contract["sourceMap"]]
    else:
        raise ValueError(f"No exact material authority can be normalized for slot {slot['id']}")
    renderers = _validate_direct_exact_bindings(rows, p4, slot["id"]) if direct else _renderer_rows(p4)
    grouped: dict[str, dict[str, Any]] = {}
    for ordinal, row in enumerate(rows):
        bundle = str(Path(row["sourceBundle"]).resolve())
        key = bundle.casefold()
        expected_sha = str(row.get("sourceBundleSha256") or "").upper()
        if not expected_sha:
            raise ValueError(f"ExactMaterial source bundle is not SHA-pinned: {bundle}")
        group = grouped.get(key)
        if group is None:
            require_file(Path(bundle), sha256=expected_sha, label="exact source bundle")
            digest = expected_sha
            group = {
                "sourceId": f"source_{len(grouped):03d}",
                "sourceBundle": bundle,
                "sourceBundleSha256": digest,
                "materials": [],
            }
            grouped[key] = group
        elif expected_sha != group["sourceBundleSha256"]:
            raise ValueError(f"ExactMaterial rows disagree on source bundle SHA-256: {bundle}")
        target = row["targetMaterialName"]
        group["materials"].append(
            {
                "sourceMaterialName": row["sourceMaterialName"],
                "sourceMaterialPathId": int(row["sourceMaterialPathId"]),
                "targetMaterialName": target,
                "semanticMaterialId": row.get("semanticMaterialId", "semantic." + str(ordinal)),
                "textureOverrides": row.get("textureOverrides", []),
                "stagingMaterialName": "__kkfast_staging_" + group["sourceBundleSha256"][:10] + "_" + str(ordinal),
                "fingerprintAlgorithm": row.get("fingerprintAlgorithm"),
                "nonTextureAppearanceFingerprint": row.get("nonTextureAppearanceFingerprint"),
                "fullAppearanceFingerprint": row.get("fullAppearanceFingerprint"),
                "surfaceIntent": row.get("surfaceIntent"),
                "cullAuthority": row.get("cullAuthority"),
                "cullProperty": row.get("cullProperty", ""),
                "cullExpectedValue": row.get("cullExpectedValue"),
            }
        )
    return {
        "sources": list(grouped.values()),
        "renderers": renderers,
        "monoBehaviourLoadWarningContract": warning_contract,
        "fingerprintPlans": all(
            row.get("fullAppearanceFingerprint") and row.get("nonTextureAppearanceFingerprint")
            for source in grouped.values() for row in source["materials"]
        ),
    }


def _renderer_csv(renderers: list[dict[str, Any]]) -> str:
    return ";".join(row["rendererName"] + "=" + "|".join(row["materials"]) for row in renderers)


def _override_csv(materials: list[dict[str, Any]]) -> str:
    rows = []
    for row in materials:
        if row.get("textureOverrides"):
            values = "|".join(item["property"] + "@" + item["targetTextureName"] for item in row["textureOverrides"])
            rows.append(row["targetMaterialName"] + "=" + values)
    return ";".join(rows)


def _final_bundle_path(temp_root: Path, slot: dict[str, Any]) -> Path:
    """Keep streamed SB3 resources beneath their original ``abdata`` shape."""
    relative = normalized_zip_path(str(slot["maker"]["mainAB"]))
    return temp_root / "final-bundles" / "abdata" / Path(*relative.split("/"))


def _release_target_parser_lines() -> list[str]:
    return [
        "DisposeSb3StreamOwnerV001(value=parser)",
        "unityEditor=0",
        "parser=0",
    ]


def _timed_lines(name: str, lines: list[str], path: Path | None) -> list[str]:
    if path is None:
        return lines
    return [f"BeginFastStageTimerV001(name={_q(name)})", *lines,
            f"EndFastStageTimerV001(name={_q(name)}, reportPath={_q(path)})"]


def _exact_material_batches(exact: dict[str, Any]) -> list[list[tuple[int, int, dict[str, Any]]]]:
    """Batch only independent material identities, preserving source/target order.

    Shared source names, same-source fanout and cross-row source/target aliases
    retain separate commit boundaries. Shader staging commits on demand when
    a newly created R004 shader marker still needs a serialized PathID.
    """
    batches: list[list[tuple[int, int, dict[str, Any]]]] = []
    batch: list[tuple[int, int, dict[str, Any]]] = []
    names: set[str] = set()
    for source_index, source in enumerate(exact["sources"]):
        for material_index, row in enumerate(source["materials"]):
            row_names = {row[key] for key in (
                "sourceMaterialName", "targetMaterialName", "stagingMaterialName")}
            if names.intersection(row_names):
                batches.append(batch)
                batch, names = [], set()
            batch.append((source_index, material_index, row))
            names.update(row_names)
    if batch:
        batches.append(batch)
    return batches


def _exact_lines(
    *, slot: dict[str, Any], exact: dict[str, Any], raw_bundle: Path, final_bundle: Path,
    evidence: Path, slot_ordinal: int, p4: dict[str, Any], timing_path: Path | None = None,
    texture_source_bundle: Path | None = None,
) -> tuple[list[str], list[Path]]:
    evidence.mkdir(parents=True, exist_ok=True)
    warning_contract = exact["monoBehaviourLoadWarningContract"]
    warning_marker = (
        f"slot={slot_ordinal:03d} "
        f"expectedUnique={int(warning_contract['uniquePathCount'])} "
        f"expectedMultiplicity={int(warning_contract['occurrencesPerPath'])}"
    )
    expected_unique = int(warning_contract["uniquePathCount"])
    phase_contracts = {
        str(row["name"]): row for row in warning_contract["residentPhases"]
    }
    def phase_marker(kind: str, phase: str) -> str:
        contract = phase_contracts[phase]
        return (
            f'Log("FAST_EXACT_MONOBEHAVIOUR_PHASE_{kind} '
            f'slot={slot_ordinal:03d} phase={phase} '
            f'expectedUnique={int(contract["uniquePathCount"])} '
            f'expectedMultiplicity={int(contract["occurrencesPerPath"])}")'
        )
    lines = [
        f'Log("FAST_EXACT_MONOBEHAVIOUR_GROUP_BEGIN {warning_marker}")',
        f"parser=OpenUnity3d(path={_q(raw_bundle)})",
        "unityEditor=Unity3dEditor(parser=parser)",
        phase_marker("BEGIN", "SOURCE_OPEN"),
    ]
    reports: list[Path] = []
    texture_names = sorted({item['targetTextureName'] for source in exact['sources']
                            for row in source['materials'] for item in row.get('textureOverrides', [])})
    texture_parser = f"p4TextureParser{slot_ordinal}"
    if texture_names and texture_source_bundle is not None:
        if any(',' in name for name in texture_names):
            raise ValueError('Declared texture names cannot contain CSV separators')
        texture_report = evidence / 'restore-p4-texture-payload.tsv'
        reports.append(texture_report)
        lines.extend([
            f"{texture_parser}=OpenUnity3d(path={_q(texture_source_bundle)})",
            f"RestoreDeclaredP4TexturesR048(parser=parser, sourceParser={texture_parser}, namesCsv={_q(','.join(texture_names))}, reportPath={_q(texture_report)}, auditOnly=False)",
        ])
    staging_names: list[str] = []
    target_names: list[str] = []
    declared_targets = {row['targetMaterialName'] for source in exact['sources']
                        for row in source['materials']}
    for source_index, source in enumerate(exact["sources"]):
        source_parser = f"sourceParser{slot_ordinal}_{source_index}"
        lines.append(f"{source_parser}=OpenUnity3d(path={_q(source['sourceBundle'])})")
    lines.append(phase_marker("END", "SOURCE_OPEN"))
    def commit() -> list[str]:
        return _timed_lines(f"slot{slot_ordinal}.exact.saveReopen", [
            f"unityEditor.SaveUnity3d({SAVE_ARGS})", *_release_target_parser_lines(),
            f"parser=OpenUnity3d(path={_q(raw_bundle)})", "unityEditor=Unity3dEditor(parser=parser)",
        ], timing_path)

    for batch in _exact_material_batches(exact):
        copy_lines: list[str] = []
        stage_rows: list[list[str]] = []
        apply_lines: list[str] = []
        for source_index, material_index, row in batch:
            source_parser = f"sourceParser{slot_ordinal}_{source_index}"
            prefix = f"{source_index:03d}-{material_index:03d}"
            source_id = str(row["sourceMaterialPathId"])
            copied = row["sourceMaterialName"]
            staging = copied + "=" + row["stagingMaterialName"]
            # Paste temporarily renames an existing same-name target regardless
            # of which row owns it. Restore every declared target identity, also
            # when this source is fanned out to another target in a later batch.
            identity = copied + "=" + copied if copied in declared_targets else ""
            staging_target = row["stagingMaterialName"] + "=" + row["targetMaterialName"]
            copy_report = evidence / f"{prefix}-copy.tsv"
            shader_report = evidence / f"{prefix}-shader.tsv"
            finalize_report = evidence / f"{prefix}-copy-finalize.tsv"
            prepare_report = evidence / f"{prefix}-prepare.tsv"
            apply_report = evidence / f"{prefix}-apply.tsv"
            reports.extend((shader_report, finalize_report, prepare_report, apply_report))
            copy_lines.append(
                "CopyExactMaterialPathIdsLikeTutorialPasteV002("
                f"targetParser=parser, sourceParser={source_parser}, materialPathIdsCsv={_q(source_id)}, reportPath={_q(copy_report)})"
            )
            stage_rows.append([
                "RehydrateOrReuseCopiedShaderClosuresFromSourceV003R006R004("
                f"parser=parser, sourceParser={source_parser}, sourceMaterialPathIdsCsv={_q(source_id)}, copiedMaterialNamesCsv={_q(copied)}, reportPath={_q(shader_report)})",
                "FinalizeExactMaterialCopyEvidenceV003("
                f"parser=parser, copiedMaterialNamesCsv={_q(copied)}, primitiveReportPath={_q(copy_report)}, reportPath={_q(finalize_report)})",
                "PrepareCopiedAppearanceStagingV003R006("
                f"parser=parser, sourceToStagingCsv={_q(staging)}, identitySourceToTargetCsv={_q(identity)}, reportPath={_q(prepare_report)})",
            ])
            apply_lines.append(
                "ApplyAppearanceMaterialGroupWithoutAnimatorV003("
                f"parser=parser, sourceToTargetCsv={_q(staging_target)}, textureOverridesCsv={_q(_override_csv([row]))}, reportPath={_q(apply_report)})"
            )
            staging_names.append(row["stagingMaterialName"])
            target_names.append(row["targetMaterialName"])
        lines.extend(_timed_lines(f"slot{slot_ordinal}.exact.copy", copy_lines, timing_path))
        lines.extend(commit())
        for stage_index, stage_lines in enumerate(stage_rows):
            if stage_index:
                lines.extend([
                    "unityEditor=CommitPendingExactShaderV001("
                    f"editor=unityEditor, timingName={_q(f'slot{slot_ordinal}.exact.saveReopen')}, "
                    f"timingPath={_q(timing_path or '')})",
                    "parser=ExactEditorParserV001(editor=unityEditor)",
                ])
            lines.extend(_timed_lines(f"slot{slot_ordinal}.exact.shaderStage", stage_lines, timing_path))
        lines.extend(commit())
        lines.extend(_timed_lines(f"slot{slot_ordinal}.exact.apply", apply_lines, timing_path))
        lines.extend(commit())
    bind_report = evidence / "bind-renderer-submeshes.tsv"
    shader_final_report = evidence / "finalize-shader-markers.tsv"
    cleanup_report = evidence / "cleanup-staging.tsv"
    reports.extend((bind_report, shader_final_report, cleanup_report))
    lines.extend(
        [
            phase_marker("BEGIN", "BIND"),
            "BindExistingAppearanceMaterialsWithoutAnimatorV002("
            f"parser=parser, rendererMaterialsCsv={_q(_renderer_csv(exact['renderers']))}, reportPath={_q(bind_report)})",
            "FinalizeRehydratedShaderMarkersV003R006R004("
            f"parser=parser, targetMaterialNamesCsv={_q(','.join(sorted(set(target_names))))}, reportPath={_q(shader_final_report)})",
            "CleanupObsoleteAppearanceMaterialsV003("
            f"editor=unityEditor, removableMaterialNamesCsv={_q(','.join(sorted(set(staging_names))))}, reportPath={_q(cleanup_report)})",
            f"unityEditor.SaveUnity3d(path={_q(final_bundle)}, {SAVE_ARGS})",
            phase_marker("END", "BIND"),
            *_release_target_parser_lines(),
            # Exactly one final-bundle fresh reopen for every slot.
            f"freshParser{slot_ordinal}=OpenUnity3d(path={_q(final_bundle)})",
            f"freshEditor{slot_ordinal}=Unity3dEditor(parser=freshParser{slot_ordinal})",
            phase_marker("BEGIN", "FRESH_AUDIT"),
        ]
    )
    for source_index, source in enumerate(exact["sources"]):
        for material_index, row in enumerate(source["materials"]):
            path_target = str(row["sourceMaterialPathId"]) + "=" + row["targetMaterialName"]
            audit_report = evidence / f"{source_index:03d}-{material_index:03d}-fresh-source-exact.tsv"
            reports.append(audit_report)
            lines.append(
                "AuditAppearanceMaterialsAgainstSourceWithoutAnimatorV002("
                f"parser=freshParser{slot_ordinal}, sourceParser=sourceParser{slot_ordinal}_{source_index}, "
                f"sourcePathIdToTargetCsv={_q(path_target)}, textureOverridesCsv={_q(_override_csv([row]))}, reportPath={_q(audit_report)})"
            )
    if texture_names and texture_source_bundle is not None:
        texture_audit = evidence / 'fresh-p4-texture-payload.tsv'
        reports.append(texture_audit)
        lines.append(f"RestoreDeclaredP4TexturesR048(parser=freshParser{slot_ordinal}, sourceParser={texture_parser}, namesCsv={_q(','.join(texture_names))}, reportPath={_q(texture_audit)}, auditOnly=True)")
        lines.append(f"DisposeSb3StreamOwnerV001(value={texture_parser})")
    renderer_audit = evidence / "fresh-renderer-submeshes.tsv"
    cleanup_audit = evidence / "fresh-cleanup.tsv"
    reports.extend((renderer_audit, cleanup_audit))
    lines.extend(
        [
            "AuditAppearanceRendererBindingsWithoutAnimatorV002("
            f"parser=freshParser{slot_ordinal}, rendererMaterialsCsv={_q(_renderer_csv(exact['renderers']))}, reportPath={_q(renderer_audit)})",
            "AuditAppearanceMaterialCleanupV003("
            f"parser=freshParser{slot_ordinal}, removableMaterialNamesCsv={_q(','.join(sorted(set(staging_names))))}, reportPath={_q(cleanup_audit)})",
            phase_marker("END", "FRESH_AUDIT"),
        ]
    )
    if slot["route"] == "LOCAL_ROOT_ACCESSORY":
        root_name = p4["items"][0]["targetRootName"]
        runtime_plugin = p4["runtimeParentPluginDll"]
        base_plugin = p4["accessoryRuntimePluginDll"]
        p5_none_report = evidence / "fresh-p5-self-contained.tsv"
        reports.append(p5_none_report)
        lines.extend(
            [
                f"LoadPlugin({_q(runtime_plugin)})",
                f"LoadPlugin({_q(base_plugin)})",
                f"PrehydrateAccessoryMonoBehavioursV004(sourceEditor=freshEditor{slot_ordinal})",
                f"freshAccessory{slot_ordinal}=OpenAccessoryAnimatorByRootNameV001(parser=freshParser{slot_ordinal}, rootName={_q(root_name)})",
                f"AuditAccessoryP5NoneV001(editor=freshAccessory{slot_ordinal}, reportTsv={_q(p5_none_report)})",
            ]
        )
    # Keep the boundary open through the post-Exact accessory hydrate.  A
    # final accessory bundle can report its unavailable MonoBehaviour while
    # the fresh parser is opened, before the later prehydrate call supplies
    # the controlled PathID closure.  The validator removes that explicitly
    # hydrated subset first, then applies the ExactMaterial N x multiplicity
    # contract to the remaining source diagnostics.
    lines.append(f'Log("FAST_EXACT_MONOBEHAVIOUR_GROUP_END {warning_marker}")')
    release_variables = [
        *( [f"freshAccessory{slot_ordinal}"] if slot["route"] == "LOCAL_ROOT_ACCESSORY" else [] ),
        f"freshEditor{slot_ordinal}",
        f"freshParser{slot_ordinal}",
        *(f"sourceParser{slot_ordinal}_{index}" for index in range(len(exact["sources"]))),
    ]
    for variable in release_variables:
        if "parser" in variable.casefold():
            lines.append(f"DisposeSb3StreamOwnerV001(value={variable})")
    lines.extend(f"{variable}=0" for variable in release_variables)
    lines.append("CollectReleasedSb3ObjectsV001()")
    lines.append(f'Log("PASS_FAST_EXACT_P5_SLOT_{slot_ordinal:03d}")')
    return lines, reports


def _expected_allowed_warnings(p4_documents: dict[str, dict[str, Any]]) -> Counter[str]:
    expected: Counter[str] = Counter()
    for document in p4_documents.values():
        groups = document.get("allowedWarnings", {})
        if not isinstance(groups, dict):
            continue
        for rows in groups.values():
            if not isinstance(rows, list):
                continue
            for row in rows:
                if isinstance(row, dict) and isinstance(row.get("exact"), str):
                    expected[row["exact"]] += int(row.get("count", 1))
        if document.get('schema') == 'kkchara.kklive.p4-accessory-job.candidate-v1':
            # A new local candidate has six P4 virtual-Animator opens plus
            # one after the raw P5 bundle is reopened by full ExactMaterial.
            # The runtime prefab still requires zero Animator components.
            for item in document['items']:
                expected['Warning! Avatar computed for Transform "' + item['targetRootName'] + '".'] += 1
    return expected


def validate_sb3_log(
    output: str,
    returncode: int,
    allowed: Counter[str],
    expected_controlled_hydrate_groups: int = 0,
    expected_exact_monobehaviour_groups: list[dict[str, int | str]] | None = None,
    terminal_marker: str = TERMINAL_MARKER,
    expected_p4_open_groups: list[str] | None = None,
) -> dict[str, Any]:
    lines = [line.strip().strip('"') for line in output.splitlines() if line.strip()]
    if returncode != 0 or lines.count(terminal_marker) != 1:
        tail = " | ".join(lines[-12:]) if lines else "<empty>"
        raise RuntimeError(
            "Resident SB3 process failed or lacks its exact terminal marker: "
            f"returncode={returncode}, terminalCount={lines.count(terminal_marker)}, tail={tail}"
        )
    non_identity = Counter(line for line in lines if "non-Identity transformation" in line)
    for line, count in non_identity.items():
        if line not in allowed or count > allowed[line]:
            raise RuntimeError(
                "Non-Identity transformation is not closed by an exact P4 clothing warning contract: "
                + line
            )
    allowed_lines = Counter(line for line in lines if line in allowed)
    for line, count in allowed_lines.items():
        if count > allowed[line]:
            raise RuntimeError(f"SB3 warning multiplicity exceeds its pinned contract: {line}")
    load_pattern = re.compile(
        r"^Failed to load MonoBehaviour (?P<component>\d+) PathID=(?P<path>-?\d+) : .+$"
    )
    hydrate_pattern = re.compile(
        r"^ACCESSORY_MONOBEHAVIOUR_CONTROLLED_HYDRATE_PASS "
        r"PathID=(?P<path>-?\d+) class=(?P<class>[A-Za-z_][A-Za-z0-9_.]*)$"
    )
    prehydrate_pattern = re.compile(
        r"^ACCESSORY_MONOBEHAVIOUR_PREHYDRATE_V004_PASS count=(?P<count>\d+)$"
    )
    template_hydrated_pattern = re.compile(
        r"^TEMPLATE_CLONE_V002_HYDRATED monoBehaviours=(?P<count>\d+)$"
    )
    template_preload_pattern = re.compile(
        r"^TEMPLATE_CLONE_V002_PRELOAD_PASS monoBehaviours=(?P<count>\d+)$"
    )
    template_fresh_reopen_marker = "TEMPLATE_CLONE_V002_FRESH_REOPEN_AUDIT_OK"
    exact_begin_pattern = re.compile(
        r"^FAST_EXACT_MONOBEHAVIOUR_GROUP_BEGIN slot=(?P<slot>\d{3}) "
        r"expectedUnique=(?P<unique>\d+) expectedMultiplicity=(?P<multiplicity>\d+)$"
    )
    exact_end_pattern = re.compile(
        r"^FAST_EXACT_MONOBEHAVIOUR_GROUP_END slot=(?P<slot>\d{3}) "
        r"expectedUnique=(?P<unique>\d+) expectedMultiplicity=(?P<multiplicity>\d+)$"
    )
    exact_phase_begin_pattern = re.compile(
        r"^FAST_EXACT_MONOBEHAVIOUR_PHASE_BEGIN slot=(?P<slot>\d{3}) "
        r"phase=(?P<phase>SOURCE_OPEN|BIND|FRESH_AUDIT) expectedUnique=(?P<unique>\d+) "
        r"expectedMultiplicity=(?P<multiplicity>\d+)$"
    )
    exact_phase_end_pattern = re.compile(
        r"^FAST_EXACT_MONOBEHAVIOUR_PHASE_END slot=(?P<slot>\d{3}) "
        r"phase=(?P<phase>SOURCE_OPEN|BIND|FRESH_AUDIT) expectedUnique=(?P<unique>\d+) "
        r"expectedMultiplicity=(?P<multiplicity>\d+)$"
    )
    exact_control_patterns = (
        exact_begin_pattern,
        exact_end_pattern,
        exact_phase_begin_pattern,
        exact_phase_end_pattern,
    )
    malformed_exact_controls = [
        line
        for line in lines
        if line.startswith("FAST_EXACT_MONOBEHAVIOUR_")
        and not any(pattern.fullmatch(line) for pattern in exact_control_patterns)
    ]
    if malformed_exact_controls:
        raise RuntimeError(
            f"Malformed ExactMaterial MonoBehaviour control marker: {malformed_exact_controls[0]}"
        )
    load_rows = [match for line in lines if (match := load_pattern.fullmatch(line))]
    hydrate_rows = [match for line in lines if (match := hydrate_pattern.fullmatch(line))]
    prehydrate_rows = [match for line in lines if (match := prehydrate_pattern.fullmatch(line))]
    if len(prehydrate_rows) != expected_controlled_hydrate_groups:
        raise RuntimeError(
            "Controlled accessory prehydrate group count differs from the generated script: "
            f"expected={expected_controlled_hydrate_groups} actual={len(prehydrate_rows)}"
        )
    expected_exact_groups = expected_exact_monobehaviour_groups or []
    pending_loads: list[re.Match[str]] = []
    pending_hydrates: list[re.Match[str]] = []
    hydrated_total = 0
    groups_seen = 0
    exact_group: dict[str, Any] | None = None
    exact_groups_seen: list[dict[str, Any]] = []
    source_unpack_spills: set[int] = set()
    p4_unpack_spills: set[int] = set()
    p4_open: str | None = None
    p4_open_groups: list[str] = []
    p4_open_pattern = re.compile(r"^FAST_P4_BUNDLE_OPEN_(BEGIN|END) (slot=\d{3} open=\d{3})$")
    template_closure_groups = 0
    last_template_hydrated_count: int | None = None
    prehydrated_template_count: int | None = None
    prehydrated_template_preloads = 0
    prehydrated_template_clone_seen = False

    def close_template_loads(*, marker: str, expected: int) -> None:
        nonlocal template_closure_groups
        if pending_hydrates:
            raise RuntimeError(f"Accessory hydrate diagnostics reached template closure {marker}")
        if len(pending_loads) != expected:
            raise RuntimeError(
                "Template-clone MonoBehaviour diagnostic count differs from its completion marker: "
                f"marker={marker} expected={expected} actual={len(pending_loads)} at nonempty log line {line_number}"
            )
        path_ids = [match.group("path") for match in pending_loads]
        if len(path_ids) != len(set(path_ids)):
            raise RuntimeError(f"Template-clone MonoBehaviour PathIDs are duplicated at {marker}")
        pending_loads.clear()
        template_closure_groups += 1

    for line_number, line in enumerate(lines, 1):
        p4_open_match = p4_open_pattern.fullmatch(line)
        if p4_open_match:
            action, key = p4_open_match.groups()
            if action == 'BEGIN':
                if p4_open is not None or exact_group is not None or key in p4_open_groups:
                    raise RuntimeError('P4 bundle-open boundary is nested or duplicated')
                p4_open = key
            else:
                if p4_open != key:
                    raise RuntimeError('P4 bundle-open BEGIN/END identity mismatch')
                p4_open_groups.append(key)
                p4_open = None
            continue
        if line == 'Warning! Unpacked file had to be swapped out to disk' and p4_open is not None:
            # UnityParser uses a disk stream for decompression >= 256 MiB.
            # Only the exact notification during a declared, closed OpenUnity3d
            # call is classified. P4 and final payload audits remain mandatory.
            p4_unpack_spills.add(line_number)
            continue
        if (line == "Warning! Unpacked file had to be swapped out to disk"
                and exact_group is not None and exact_group.get("phase") is not None
                and exact_group["phase"]["name"] == "SOURCE_OPEN"):
            # This announces SB3's disk-backed decompression storage, not lost
            # mesh data. Only classify it inside a subsequently closed source
            # open phase; all exact-payload and final reopen checks still run.
            source_unpack_spills.add(line_number)
            continue
        if line == 'PASS_FAST_PIPELINE_SB3_STREAM_OWNER_DISPOSE_V001':
            prehydrated_template_count = None
        exact_begin = exact_begin_pattern.fullmatch(line)
        if exact_begin:
            prehydrated_template_count = None
            if exact_group is not None:
                raise RuntimeError("ExactMaterial MonoBehaviour groups are nested")
            if pending_loads or pending_hydrates:
                raise RuntimeError(
                    "Controlled accessory diagnostics remain before an ExactMaterial group"
                )
            exact_group = {
                "slot": exact_begin.group("slot"),
                "uniquePathCount": int(exact_begin.group("unique")),
                "occurrencesPerPath": int(exact_begin.group("multiplicity")),
                "unphasedLoads": [],
                "phase": None,
                "phases": [],
            }
            if exact_group["occurrencesPerPath"] != (
                3 if exact_group["uniquePathCount"] else 0
            ):
                raise RuntimeError(
                    "ExactMaterial MonoBehaviour group multiplicity is not the three-phase contract"
                )
            continue
        exact_phase_begin = exact_phase_begin_pattern.fullmatch(line)
        if exact_phase_begin:
            if exact_group is None:
                raise RuntimeError("ExactMaterial MonoBehaviour phase BEGIN is outside a group")
            if exact_group["phase"] is not None:
                raise RuntimeError("ExactMaterial MonoBehaviour phases are nested")
            phase_name = exact_phase_begin.group("phase")
            group_unique = exact_group["uniquePathCount"]
            expected_phase_authority = {
                "SOURCE_OPEN": (0, 0),
                "BIND": (group_unique, 2 if group_unique else 0),
                "FRESH_AUDIT": (group_unique, 1 if group_unique else 0),
            }[phase_name]
            observed_phase_authority = (
                int(exact_phase_begin.group("unique")),
                int(exact_phase_begin.group("multiplicity")),
            )
            if (
                exact_phase_begin.group("slot") != exact_group["slot"]
                or observed_phase_authority != expected_phase_authority
            ):
                raise RuntimeError("ExactMaterial MonoBehaviour phase authority differs from its group")
            exact_group["phase"] = {
                "slot": exact_phase_begin.group("slot"),
                "name": phase_name,
                "uniquePathCount": int(exact_phase_begin.group("unique")),
                "occurrencesPerPath": int(exact_phase_begin.group("multiplicity")),
                "loads": [],
            }
            continue
        load_match = load_pattern.fullmatch(line)
        if load_match:
            if exact_group is not None:
                if exact_group["phase"] is not None:
                    exact_group["phase"]["loads"].append(load_match)
                else:
                    exact_group["unphasedLoads"].append(load_match)
            else:
                pending_loads.append(load_match)
            continue
        template_hydrated = template_hydrated_pattern.fullmatch(line)
        if template_hydrated:
            if exact_group is not None:
                raise RuntimeError("Template-clone HYDRATED marker is inside an ExactMaterial group")
            last_template_hydrated_count = int(template_hydrated.group("count"))
            if not pending_loads and prehydrated_template_count is not None:
                if pending_hydrates or prehydrated_template_clone_seen or last_template_hydrated_count != prehydrated_template_count:
                    raise RuntimeError('Template clone count differs from its open prehydrated source')
                prehydrated_template_clone_seen = True
                template_closure_groups += 1
                continue
            prehydrated_template_count = None
            close_template_loads(
                marker="TEMPLATE_CLONE_V002_HYDRATED",
                expected=last_template_hydrated_count,
            )
            continue
        template_preload = template_preload_pattern.fullmatch(line)
        if template_preload:
            if exact_group is not None:
                raise RuntimeError("Template-clone PRELOAD marker is inside an ExactMaterial group")
            # The accessory prehydrate step has already resolved and audited
            # these exact component identities. The following template pass
            # reports them again but correctly emits no new load failures.
            if not pending_loads and prehydrated_template_count is not None:
                if (pending_hydrates or int(template_preload.group('count')) != prehydrated_template_count
                        or prehydrated_template_preloads >= 2):
                    raise RuntimeError('Template preload count differs from its completed accessory prehydrate group')
                # The donor is inspected once by the outer open and once by
                # clone's own preload. Both are inside the same stream owner.
                prehydrated_template_preloads += 1
                template_closure_groups += 1
                continue
            prehydrated_template_count = None
            close_template_loads(
                marker="TEMPLATE_CLONE_V002_PRELOAD_PASS",
                expected=int(template_preload.group("count")),
            )
            continue
        if line == template_fresh_reopen_marker:
            prehydrated_template_count = None
            if exact_group is not None or last_template_hydrated_count is None:
                raise RuntimeError("Template-clone fresh-reopen marker lacks its HYDRATED authority")
            close_template_loads(
                marker=template_fresh_reopen_marker,
                expected=last_template_hydrated_count,
            )
            continue
        hydrate_match = hydrate_pattern.fullmatch(line)
        if hydrate_match:
            pending_hydrates.append(hydrate_match)
            continue
        prehydrate_match = prehydrate_pattern.fullmatch(line)
        if prehydrate_match:
            groups_seen += 1
            expected_in_group = int(prehydrate_match.group("count"))
            hydrated_total += expected_in_group
            if len(pending_hydrates) != expected_in_group:
                raise RuntimeError(
                    "Controlled accessory hydrate PASS count differs from its group total: "
                    f"group={groups_seen} expected={expected_in_group} actual={len(pending_hydrates)}"
                )
            hydrate_paths = [match.group("path") for match in pending_hydrates]
            if len(hydrate_paths) != len(set(hydrate_paths)):
                raise RuntimeError(f"Controlled accessory hydrate PathIDs are duplicated within group {groups_seen}")
            if exact_group is None:
                accessory_loads = pending_loads
            else:
                hydrated_path_set = set(hydrate_paths)
                accessory_loads = [
                    match
                    for match in exact_group["unphasedLoads"]
                    if match.group("path") in hydrated_path_set
                ]
                exact_group["unphasedLoads"] = [
                    match
                    for match in exact_group["unphasedLoads"]
                    if match.group("path") not in hydrated_path_set
                ]
            loads_by_path: dict[str, list[re.Match[str]]] = {}
            for match in accessory_loads:
                loads_by_path.setdefault(match.group("path"), []).append(match)
            if not set(loads_by_path) <= set(hydrate_paths):
                raise RuntimeError("MonoBehaviour load diagnostics are not closed by their controlled hydrate group")
            for path_id, matches in loads_by_path.items():
                if not 1 <= len(matches) <= 3 or len({match.group("component") for match in matches}) != 1:
                    raise RuntimeError(
                        f"Controlled MonoBehaviour load diagnostic multiplicity is invalid for PathID={path_id}"
                    )
            pending_loads.clear()
            pending_hydrates.clear()
            prehydrated_template_count = expected_in_group if exact_group is None else None
            prehydrated_template_preloads = 0
            prehydrated_template_clone_seen = False
            continue
        exact_phase_end = exact_phase_end_pattern.fullmatch(line)
        if exact_phase_end:
            if exact_group is None or exact_group["phase"] is None:
                raise RuntimeError("ExactMaterial MonoBehaviour phase END lacks BEGIN")
            phase = exact_group["phase"]
            if (
                exact_phase_end.group("slot") != phase["slot"]
                or exact_phase_end.group("phase") != phase["name"]
                or int(exact_phase_end.group("unique")) != phase["uniquePathCount"]
                or int(exact_phase_end.group("multiplicity")) != phase["occurrencesPerPath"]
            ):
                raise RuntimeError("ExactMaterial MonoBehaviour phase BEGIN/END values differ")
            phase_loads_by_path: dict[str, list[re.Match[str]]] = {}
            for match in phase["loads"]:
                phase_loads_by_path.setdefault(match.group("path"), []).append(match)
            if len(phase_loads_by_path) != phase["uniquePathCount"]:
                raise RuntimeError(
                    "ExactMaterial MonoBehaviour phase unique PathID count differs from its boundary: "
                    f"slot={phase['slot']} phase={phase['name']} "
                    f"expected={phase['uniquePathCount']} actual={len(phase_loads_by_path)}"
                )
            wrong_multiplicity_path = next(
                (
                    path_id
                    for path_id, matches in phase_loads_by_path.items()
                    if len(matches) != phase["occurrencesPerPath"]
                    or len({match.group("component") for match in matches}) != 1
                ),
                None,
            )
            if wrong_multiplicity_path is not None:
                raise RuntimeError(
                    "ExactMaterial MonoBehaviour phase diagnostic multiplicity/component is invalid: "
                    f"slot={phase['slot']} phase={phase['name']} PathID={wrong_multiplicity_path}"
                )
            exact_group["phases"].append(
                {
                    "name": phase["name"],
                    "pathComponents": {
                        path_id: matches[0].group("component")
                        for path_id, matches in phase_loads_by_path.items()
                    },
                    "loadDiagnosticCount": len(phase["loads"]),
                }
            )
            exact_group["phase"] = None
            continue
        exact_end = exact_end_pattern.fullmatch(line)
        if exact_end:
            if exact_group is None:
                raise RuntimeError("ExactMaterial MonoBehaviour group END lacks BEGIN")
            if exact_group["phase"] is not None:
                raise RuntimeError("ExactMaterial MonoBehaviour group ended inside a phase")
            if pending_hydrates:
                raise RuntimeError("Accessory hydrate diagnostics remain at ExactMaterial group END")
            end_values = {
                "slot": exact_end.group("slot"),
                "uniquePathCount": int(exact_end.group("unique")),
                "occurrencesPerPath": int(exact_end.group("multiplicity")),
            }
            begin_values = {key: exact_group[key] for key in end_values}
            if end_values != begin_values:
                raise RuntimeError("ExactMaterial MonoBehaviour group BEGIN/END values differ")
            if exact_group["unphasedLoads"]:
                raise RuntimeError(
                    "ExactMaterial group has unclosed, unphased MonoBehaviour diagnostics: "
                    f"slot={exact_group['slot']} count={len(exact_group['unphasedLoads'])}"
                )
            expected_phase_names = ["SOURCE_OPEN", "BIND", "FRESH_AUDIT"]
            actual_phase_names = [phase["name"] for phase in exact_group["phases"]]
            if actual_phase_names != expected_phase_names:
                raise RuntimeError(
                    "ExactMaterial MonoBehaviour phase order/closure differs from the resident contract: "
                    f"slot={exact_group['slot']} actual={actual_phase_names}"
                )
            path_component_maps = [
                phase["pathComponents"]
                for phase in exact_group["phases"]
                if phase["name"] != "SOURCE_OPEN"
            ]
            if any(mapping != path_component_maps[0] for mapping in path_component_maps[1:]):
                raise RuntimeError(
                    "ExactMaterial MonoBehaviour PathID/component sets differ across resident phases: "
                    f"slot={exact_group['slot']}"
                )
            exact_groups_seen.append(
                {
                    **begin_values,
                    "loadDiagnosticCount": sum(
                        phase["loadDiagnosticCount"] for phase in exact_group["phases"]
                    ),
                    "phaseCount": len(exact_group["phases"]),
                }
            )
            exact_group = None
            continue
    if exact_group is not None:
        raise RuntimeError("ExactMaterial MonoBehaviour group BEGIN lacks END")
    if p4_open is not None or p4_open_groups != (expected_p4_open_groups or []):
        raise RuntimeError('P4 bundle-open boundaries differ from the generated script')
    if pending_loads or pending_hydrates:
        raise RuntimeError("Controlled MonoBehaviour diagnostics remain after the final prehydrate group")
    observed_exact_authority = [
        {key: row[key] for key in ("slot", "uniquePathCount", "occurrencesPerPath")}
        for row in exact_groups_seen
    ]
    if observed_exact_authority != expected_exact_groups:
        raise RuntimeError(
            "ExactMaterial MonoBehaviour groups differ from the generated script: "
            f"expected={expected_exact_groups} actual={observed_exact_authority}"
        )
    if len(hydrate_rows) != hydrated_total:
        raise RuntimeError(
            "Controlled accessory hydrate PASS total differs from its group totals: "
            f"groupsTotal={hydrated_total} actual={len(hydrate_rows)}"
        )
    controlled_lines = {
        line
        for line in lines
        if (
            load_pattern.fullmatch(line)
            or hydrate_pattern.fullmatch(line)
            or prehydrate_pattern.fullmatch(line)
            or template_hydrated_pattern.fullmatch(line)
            or template_preload_pattern.fullmatch(line)
            or line == template_fresh_reopen_marker
            or exact_begin_pattern.fullmatch(line)
            or exact_end_pattern.fullmatch(line)
            or exact_phase_begin_pattern.fullmatch(line)
            or exact_phase_end_pattern.fullmatch(line)
        )
    }
    residual = []
    for line_number, line in enumerate(lines, 1):
        if line_number in source_unpack_spills or line_number in p4_unpack_spills:
            continue
        if line == terminal_marker or line.startswith("PASS_") or line in allowed or line in controlled_lines:
            continue
        if re.search(r"\b(?:warning|exception|failed|error|fatal)\b", line, re.IGNORECASE):
            residual.append(line)
    if residual:
        raise RuntimeError(f"Resident SB3 process emitted an unclassified diagnostic: {residual[0]}")
    return {
        "terminalMarker": terminal_marker,
        "sourceUnpackDiskStorageNotifications": len(source_unpack_spills),
        "p4UnpackDiskStorageNotifications": len(p4_unpack_spills),
        "controlledP4BundleOpenGroups": len(p4_open_groups),
        "monoBehaviourLoadDiagnostics": len(load_rows),
        "controlledAccessoryHydrateGroups": len(prehydrate_rows),
        "controlledAccessoryHydratedMonoBehaviours": len(hydrate_rows),
        "controlledTemplateCloneGroups": template_closure_groups,
        "controlledExactMonoBehaviourGroups": len(exact_groups_seen),
        "controlledExactMonoBehaviourPhases": sum(
            row["phaseCount"] for row in exact_groups_seen
        ),
        "controlledExactMonoBehaviourUniquePathIds": sum(
            row["uniquePathCount"] for row in exact_groups_seen
        ),
        "controlledExactMonoBehaviourLoadDiagnostics": sum(
            row["loadDiagnosticCount"] for row in exact_groups_seen
        ),
        "classifiedWarningCounts": dict(allowed_lines),
        "nonIdentityWarningCount": sum(non_identity.values()),
    }


def _expected_unity_diagnostics(document: dict[str, Any]) -> Counter[str]:
    return Counter(
        {
            str(row["exact"]): int(row.get("count", 1))
            for row in document.get("execution", {}).get("unityAllowedDiagnostics", [])
        }
    )


def validate_unity_log(path: Path, allowed: Counter[str]) -> dict[str, Any]:
    """Require one Unity terminal and classify every warning/error diagnostic."""
    lines = [
        line.strip()
        for line in path.read_text(encoding="utf-8-sig", errors="strict").splitlines()
        if line.strip()
    ]
    unity_terminal = "PASS_FAST_PIPELINE_UNITY_BATCH_V001"
    if lines.count(unity_terminal) != 1:
        raise RuntimeError("Unity log lacks exactly one fast-pipeline terminal marker")
    observed = Counter(line for line in lines if line in allowed)
    for line, count in observed.items():
        if count > allowed[line]:
            raise RuntimeError(f"Unity diagnostic multiplicity exceeds its pinned contract: {line}")
    diagnostic = re.compile(
        r"\b(?:warning|warnings|error|errors|failed|failure|fatal)\b|"
        r"\b[A-Za-z_][A-Za-z0-9_.]*Exception\b",
        re.IGNORECASE,
    )
    residual = [line for line in lines if line not in allowed and diagnostic.search(line)]
    if residual:
        raise RuntimeError(f"Unity emitted an unclassified diagnostic: {residual[0]}")
    return {
        "terminalMarker": unity_terminal,
        "classifiedDiagnosticCounts": dict(observed),
        "unclassifiedDiagnosticCount": 0,
    }


def _expected_stage_terminal(path: Path, stage: str) -> str:
    name = path.name.casefold()
    if stage == "ExactMaterial":
        exact = {
            "p4-texture-payload.tsv": "PASS_DECLARED_P4_TEXTURE_PAYLOAD_R048",
            "shader.tsv": "PASS_KKLIVE_SHADER_CLOSURE_REHYDRATE_V003_R006_R004",
            "copy-finalize.tsv": "PASS_KKLIVE_EXACT_MATERIAL_COPY_V003",
            "prepare.tsv": "PASS_KKLIVE_PREPARE_APPEARANCE_STAGING_V003_R006",
            "apply.tsv": "PASS_KKLIVE_APPLY_APPEARANCE_GROUP_V003",
            "bind-renderer-submeshes.tsv": "PASS_KKLIVE_BIND_EXISTING_APPEARANCE_MATERIALS_V002",
            "finalize-shader-markers.tsv": "PASS_KKLIVE_SHADER_MARKER_FINALIZE_V003_R006_R004",
            "cleanup-staging.tsv": "PASS_KKLIVE_APPEARANCE_CLEANUP_V003",
            "fresh-source-exact.tsv": "PASS_KKLIVE_APPEARANCE_SOURCE_AUDIT_V002",
            "fresh-renderer-submeshes.tsv": "PASS_KKLIVE_APPEARANCE_RENDERER_AUDIT_V002",
            "fresh-cleanup.tsv": "PASS_KKLIVE_APPEARANCE_CLEANUP_AUDIT_V003",
            "fresh-p5-self-contained.tsv": "PASS_ACCESSORY_P5_NOT_APPLICABLE",
        }
        for suffix, marker in exact.items():
            if name.endswith(suffix):
                return marker
    elif stage == "P4/P4.2":
        if name == "accessory-rig-ancestry-v029.tsv":
            return "PASS_CANDIDATE_IMPORTED_RIG_WORLD_CLOSURE_V002"
        if name.startswith("accessory-skin-closure-v029-"):
            return "PASS_ACCESSORY_REST_SKIN_CLOSURE_V029"
        if name == "candidate-half-import-v001-half.tsv":
            return "PASS_CANDIDATE_IMPORTED_HALF_SKIN_RESTORED_V001"
        if name == "candidate-rig-v002.tsv":
            return "PASS_CANDIDATE_IMPORTED_RIG_WORLD_CLOSURE_V002"
        if name.startswith("candidate-bounds-v002-"):
            return "PASS_CANDIDATE_RENDERER_BOUNDS_V002"
        if name.startswith("candidate-tangents-v002-"):
            return "PASS_CANDIDATE_SOURCE_TANGENT_REPAIR_V002"
        if name.startswith("native-bind-space-v001-"):
            return "PASS_P0_NATIVE_BIND_REFERENCE_PRESERVING_V001"
        if name.startswith("candidate-skin-v002-fresh-"):
            return "PASS_CANDIDATE_RENDERER_SKIN_FRESH_CLOSURE_V002"
        if name.startswith("candidate-skin-v002-"):
            return "PASS_CANDIDATE_RENDERER_SKIN_WORLD_CLOSURE_V002"
        if name.startswith("p4_candidate_zero_normal_repair_") and name.endswith(".tsv"):
            return "PASS_KKCHARA_CANDIDATE_ZERO_NORMAL_REPAIR_V001"
        if name.startswith("p4_") and name.endswith("_normals.tsv"):
            return "PASS_P4_NORMALS_FRESH_REOPEN_TANGENT_RESULT_RECORDED"
        patterns = (
            ("p4_template_clone_fresh", "PASS_TUTORIAL_TEMPLATE_CLONE_FRESH_REOPEN_V002"),
            ("p4_normals_fresh", "PASS_P4_NORMALS_FRESH_REOPEN_TANGENT_RESULT_RECORDED"),
            ("p4_mapped_half_runtime_rig_fresh", "PASS_P4_MAPPED_HALF_RENDERER_RUNTIME_RIG_AUDIT"),
            ("p42_lifecycle_fresh", "PASS_P42_LIFECYCLE_FRESH_REOPEN"),
            ("p42_lifecycle_presave", "PASS_P42_LIFECYCLE_BOUND_PRESAVE"),
            ("donor_pruned_", "PASS_ACCESSORY_LIFECYCLE_PRESAVE_V002"),
            ("runtime_parent_", "PASS_ACCESSORY_NATIVE_MAKER_REBASE_"),
            ("runtime_rest_", "PASS_ACCESSORY_RENDERER_RUNTIME_REST_WORLD_FRESH_V014"),
            ("template_material_shell", "PASS_ACCESSORY_TEMPLATE_MATERIAL_SHELL_V008"),
        )
        for token, marker in patterns:
            if token not in name:
                continue
            if token == "runtime_parent_":
                version = "V021" if name.endswith("_v021.tsv") else "V014"
                return marker + ("FRESH_" if "_fresh_" in name else "PRESAVE_") + version
            if token == "runtime_rest_" and name.endswith("_v021.tsv"):
                return "PASS_ACCESSORY_RENDERER_RUNTIME_REST_WORLD_FRESH_V021"
            return marker
        if name.startswith("p42_") and "_fresh" in name:
            return "PASS_ACCESSORY_P4_FRESH_V002"
        if name.startswith("p42_") and "_presave" in name:
            return "PASS_ACCESSORY_LIFECYCLE_PRESAVE_V002"
    raise RuntimeError(f"No exact terminal authority is registered for {stage} report: {path}")


def _validate_stage_report(path: Path, stage: str, expected: str | None = None) -> dict[str, Any]:
    lines = [line.strip() for line in path.read_text(encoding="utf-8-sig", errors="strict").splitlines() if line.strip()]
    terminal = [
        line for line in lines
        if re.fullmatch(r"(?:status=|#status\t)PASS_[A-Za-z0-9_]+", line)
    ]
    failures = [
        line for line in lines
        if "FAIL_" in line or line.startswith("failureStage=") or line.startswith("exceptionType=")
    ]
    if len(terminal) != 1 or failures or not lines or lines[-1] != terminal[0]:
        raise RuntimeError(f"{stage} report is not a closed terminal PASS: {path}")
    marker = terminal[0].split("\t", 1)[-1] if terminal[0].startswith("#status\t") else terminal[0][len("status="):]
    if expected is not None and marker != expected:
        raise RuntimeError(
            f"{stage} report terminal differs from its exact authority: {path}: {marker} != {expected}"
        )
    return {"path": str(path), "sha256": sha256_file(path), "terminal": marker, "bytes": path.stat().st_size}


def validate_stage_report_registrations(paths: list[Path], stage: str) -> dict[str, str]:
    """Check generated report names before starting SB3 or its Unity child."""
    registered: dict[str, str] = {}
    errors: list[str] = []
    for path in paths:
        try:
            registered[str(path)] = _expected_stage_terminal(path, stage)
        except RuntimeError as exc:
            errors.append(str(exc))
    if errors:
        raise RuntimeError("Generated stage report registration failed before execution:\n" + "\n".join(errors))
    return registered


def _validate_unity_report(
    path: Path, expected_slots: set[str], exact_material_mode: str,
    thumbnail_bundle: Path | None,
) -> dict[str, Any]:
    report = read_json(path)
    skip_exact = exact_material_mode == "SKIP_USE_RAW_P5_V001"
    if (
        report.get("schema") != "kkchara.fast-pipeline.unity-batch-report.v1"
        or report.get("status") != "PASS_FAST_PIPELINE_UNITY_BATCH_V001"
        or report.get("unityProcessCount") != 1
        or report.get("slotCount") != len(expected_slots)
        or report.get("materialStageMode") != exact_material_mode
        or report.get("residentUntilPostExactAudit") is not (not skip_exact)
        or report.get("geometryScaleWeightBindposeSourceFreezeMutationPerformed") is not False
    ):
        raise RuntimeError("Unity batch report does not satisfy its terminal boundary")
    rows = report.get("slots")
    if not isinstance(rows, list) or {str(row.get("id")) for row in rows if isinstance(row, dict)} != expected_slots:
        raise RuntimeError("Unity batch report slot closure differs from the plan")
    for row in rows:
        if (
            row.get("placeholderOnlyCleanup") is not True
            or row.get("dynamicBoneColliderPreserved") is not True
            or row.get("p5Built") is not True
            or row.get("postExactComponentsAudited") is not (not skip_exact)
            or row.get("postExactSkipped") is not skip_exact
        ):
            raise RuntimeError(f"Unity Bridge/P5 boundary failed for slot {row.get('id')}")
    if thumbnail_bundle is None:
        if report.get("thumbnailBuilt") is True:
            raise RuntimeError("Unity reported an unplanned Maker thumbnail")
    elif (
        report.get("thumbnailBuilt") is not True
        or Path(str(report.get("thumbnailBundle", ""))).resolve() != thumbnail_bundle.resolve()
        or str(report.get("thumbnailBundleSha256", "")).upper() != sha256_file(thumbnail_bundle)
    ):
        raise RuntimeError("Unity Maker thumbnail report does not match its output bundle")
    return report


def _validate_post_exact_report(path: Path, final_bundle: Path) -> dict[str, Any]:
    report = read_json(path)
    digest = sha256_file(final_bundle)
    if (
        report.get("schema") != "kkchara.unity.p5-post-exact-components-audit-report.v4"
        or report.get("status") != "PASS_P5_COMPONENTS_AND_P4_PAYLOAD_AFTER_EXACT_FRESH_REOPEN_V004"
        or Path(str(report.get("bundle", ""))).resolve() != final_bundle.resolve()
        or str(report.get("bundleSha256", "")).upper() != digest
        or report.get("rawP5RuntimeFingerprintPreserved") is not True
        or report.get("p4StructuralPayloadPreserved") is not True
        or report.get("dynamicBoneColliderPayloadPreserved") is not True
        or report.get("exactMaterialAuditedSeparatelyByResidentSb3") is not True
        or not isinstance(report.get("canonicalRendererBoundsFingerprintRawP5"), str)
        or not report.get("canonicalRendererBoundsFingerprintRawP5")
        or report.get("canonicalRendererBoundsFingerprintAcceptedP4")
        != report.get("canonicalRendererBoundsFingerprintRawP5")
        or isinstance(report.get("canonicalRendererBoundsCount"), bool)
        or not isinstance(report.get("canonicalRendererBoundsCount"), int)
        or report.get("canonicalRendererBoundsCount") < 0
        or report.get("canonicalRendererBoundsAuthorityPreserved") is not True
        or report.get("derivedBoundsPolicy") != "FIXED_ABSOLUTE_PER_COMPONENT_LE_1E-3"
        or report.get("derivedBoundsAbsoluteTolerance") != 0.001
        or isinstance(report.get("rendererBoundsMaxAbsDeltaAcceptedP4"), bool)
        or not isinstance(report.get("rendererBoundsMaxAbsDeltaAcceptedP4"), (int, float))
        or not math.isfinite(float(report.get("rendererBoundsMaxAbsDeltaAcceptedP4")))
        or report.get("rendererBoundsMaxAbsDeltaAcceptedP4") < 0
        or report.get("rendererBoundsMaxAbsDeltaAcceptedP4") > 0.001
        or isinstance(report.get("rendererBoundsMaxAbsDeltaPostExactBundle"), bool)
        or not isinstance(report.get("rendererBoundsMaxAbsDeltaPostExactBundle"), (int, float))
        or not math.isfinite(float(report.get("rendererBoundsMaxAbsDeltaPostExactBundle")))
        or report.get("rendererBoundsMaxAbsDeltaPostExactBundle") < 0
        or report.get("rendererBoundsMaxAbsDeltaPostExactBundle") > 0.001
        or isinstance(report.get("rendererBoundsMaxAbsDeltaOverall"), bool)
        or not isinstance(report.get("rendererBoundsMaxAbsDeltaOverall"), (int, float))
        or not math.isfinite(float(report.get("rendererBoundsMaxAbsDeltaOverall")))
        or report.get("rendererBoundsMaxAbsDeltaOverall")
        != max(
            report.get("rendererBoundsMaxAbsDeltaAcceptedP4"),
            report.get("rendererBoundsMaxAbsDeltaPostExactBundle"),
        )
        or report.get("rendererBoundsMaxAbsDeltaOverall") > 0.001
        or not isinstance(report.get("rendererBoundsWorstField"), str)
        or not report.get("rendererBoundsWorstField")
        or report.get("rendererBoundsAllGatesPassed") is not True
        or report.get("modelScaleMutationPerformed") is not False
        or report.get("packaged") is not False
        or report.get("deployed") is not False
    ):
        raise RuntimeError(f"Unity post-Exact component report is not closed: {path}")
    return {
        "path": str(path),
        "sha256": sha256_file(path),
        "terminal": report["status"],
        "bundleSha256": digest,
    }


def prepare_resident_sb3(
    *, document: dict[str, Any], temp_root: Path, run_token: str,
    package_identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    exact_material_mode = document["execution"].get(
        "exactMaterialMode", "FULL_EXACT_V003_R006_R007"
    )
    skip_exact = exact_material_mode == "SKIP_USE_RAW_P5_V001"
    required_plugins = (COPY_PLUGIN, PROCESS_PLUGIN, TIMING_PLUGIN) if skip_exact else (
        COPY_PLUGIN, APPEARANCE_PLUGIN, PROCESS_PLUGIN, TIMING_PLUGIN, EXACT_COMMIT_PLUGIN,
    )
    for plugin in required_plugins:
        require_file(plugin, label="resident SB3 plugin")
    p4_documents: dict[str, dict[str, Any]] = {}
    timing_path = temp_root / "reports" / "stage-timing.tsv"
    p4_bundles: dict[str, Path] = {}
    r006_gates: dict[str, dict[str, Any]] = {}
    r006_preflights: dict[str, dict[str, Any]] = {}
    p4_lines: list[str] = []
    p4_reports: list[Path] = []
    p4_job_pins: dict[str, dict[str, Any]] = {}
    for ordinal, slot in enumerate(document["slots"], 1):
        p4_original = read_json(Path(slot["p4JobSeed"]["path"]))
        p4 = json.loads(json.dumps(p4_original))
        p4_root = temp_root / "p4" / slot["id"]
        p4["outputRoot"] = str(p4_root)
        for directory in (p4_root, p4_root / "automation", p4_root / "reports", p4_root / "logs", p4_root / "abdata"):
            directory.mkdir(parents=True, exist_ok=True)
        _patch_p4_inputs(p4, slot, stage_root=p4_root)
        if p4.get("schema") == "kkchara.p4-runtime-candidate-job.v1":
            from .runtime_candidate_p4_v003 import prepare_document
            p4 = prepare_document(p4, blender_exe=document["tools"]["blenderExe"])
            state_type = p4["candidateAuthority"]["stateSemantics"]["runtimeStateType"]
            if slot["maker"].get("extra", {}).get("StateType", 0) != state_type:
                raise ValueError(f"Maker StateType differs from native renderer states for {slot['id']}: expected {state_type}")
            if p4["candidateAuthority"]["skinV002"].get("affineAuxiliaryHelpers"):
                from .native_aux_affine_v005 import prepare_implant_override
                p5_seed = read_json(Path(slot["p5JobSeed"]["path"]))
                override = prepare_implant_override(
                    p4, p5_seed, temp_root / "p4-jobs" / f"{ordinal:03d}-{slot['id']}-affine-p5-v005")
                p4["candidateAuthority"]["skinV002"]["p5ImplantMappingOverride"] = override
        p4_documents[slot["id"]] = p4
        p4_job_path = temp_root / "p4-jobs" / f"{ordinal:03d}-{slot['id']}.json"
        atomic_json_new(p4_job_path, p4)
        p4_job_pins[slot["id"]] = {"path": str(p4_job_path), "sha256": sha256_file(p4_job_path)}
        if slot.get("acceptedP4") is not None:
            gate = validate_accepted_r006(slot)
            r006_gates[slot["id"]] = gate
            p4_bundles[slot["id"]] = Path(gate["bundle"])
            continue
        r006_preflight = _r006_accessory_preflight(p4)
        if r006_preflight is not None:
            r006_preflights[slot["id"]] = r006_preflight
        scripts = _p4_scripts(p4)
        consolidated, bundle, reports = _consolidate_p4(
            scripts=scripts, output_root=p4_root, slot_ordinal=ordinal,
        )
        p4_bundles[slot["id"]] = bundle
        p4_reports.extend(reports)
        p4_lines.extend(_timed_lines(f"slot{ordinal}.p4", _inject_texture_indices(consolidated, p4, ordinal), timing_path))
    final_bundles: dict[str, Path] = {}
    exact_plans: dict[str, dict[str, Any]] = {}
    exact_summary: dict[str, Any] = {}
    expected_exact_monobehaviour_groups: list[dict[str, int | str]] = []
    for ordinal, slot in enumerate(document["slots"], 1):
        if skip_exact:
            exact_summary[slot["id"]] = {
                "mode": exact_material_mode,
                "status": "SKIPPED_BY_EXPLICIT_BUILD_AUTHORITY",
                "packageAuthority": "RAW_P5_FRESH_REOPENED_BY_P5_BUILDER_V001",
            }
            continue
        exact = _normalize_exact(slot, p4_documents[slot["id"]])
        final = _final_bundle_path(temp_root, slot)
        final.parent.mkdir(parents=True, exist_ok=True)
        final_bundles[slot["id"]] = final
        exact_plans[slot["id"]] = exact
        exact_summary[slot["id"]] = {
            "mode": exact_material_mode,
            "sourceCount": len(exact["sources"]),
            "materialCount": sum(len(source["materials"]) for source in exact["sources"]),
            "executionStrategy": "BATCH_COPY_APPLY_ON_DEMAND_SHADER_COMMIT_V002",
            "materialBatchCount": len(_exact_material_batches(exact)),
            "saveReopenCount": None,
            "saveReopenUpperBound": sum(len(batch) + 2 for batch in _exact_material_batches(exact)) + 1,
            "rendererCount": len(exact["renderers"]),
            "fullExactComparison": "SHADER_KEYWORDS_TEXTURES_ST_FLOATS_COLORS_RENDER_QUEUE_FLAGS_CULL_DOUBLE_SIDE",
            "freshFinalReopenCount": 1,
            "monoBehaviourLoadWarningContract": exact["monoBehaviourLoadWarningContract"],
        }
        expected_exact_monobehaviour_groups.append(
            {
                "slot": f"{ordinal:03d}",
                "uniquePathCount": int(
                    exact["monoBehaviourLoadWarningContract"]["uniquePathCount"]
                ),
                "occurrencesPerPath": int(
                    exact["monoBehaviourLoadWarningContract"]["occurrencesPerPath"]
                ),
            }
        )
    unity = prepare_unity_batch(
        document=document,
        p4_documents=p4_documents,
        p4_bundles=p4_bundles,
        final_bundles=final_bundles,
        temp_root=temp_root,
        run_token=run_token,
        package_identity=package_identity,
    )
    if skip_exact:
        final_bundles = dict(unity["rawBundles"])
    log_path = temp_root / "logs" / "unity-batch-v001.log"
    script_lines = [
        'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
        f"LoadPlugin({_q(COPY_PLUGIN)})",
        *([] if skip_exact else [f"LoadPlugin({_q(APPEARANCE_PLUGIN)})"]),
        f"LoadPlugin({_q(PROCESS_PLUGIN)})",
        f"LoadPlugin({_q(TIMING_PLUGIN)})",
        *([] if skip_exact else [f"LoadPlugin({_q(EXACT_COMMIT_PLUGIN)})"]),
        *p4_lines,
        'BeginFastStageTimerV001(name="unity.prepareThroughRawP5")',
        "StartUnityBatchV001("
        f"unityExe={_q(document['tools']['unityExe'])}, unityProject={_q(UNITY_PROJECT)}, "
        f"runtimeManifest={_q(unity['manifest'])}, hashPatchTsv={_q(unity['hashPatchTsv'])}, "
        f"readyPath={_q(unity['readyPath'])}, finalizeRequestPath={_q(unity['finalizeRequestPath'])}, "
        f"logPath={_q(log_path)}, timeoutSeconds={int(document['execution'].get('unityTimeoutSeconds', 900))})",
        f'EndFastStageTimerV001(name="unity.prepareThroughRawP5", reportPath={_q(timing_path)})',
    ]
    report_paths: list[Path] = []
    for ordinal, slot in enumerate(document["slots"], 1):
        if skip_exact:
            continue
        exact = exact_plans[slot["id"]]
        final = final_bundles[slot["id"]]
        evidence = temp_root / "reports" / "exact" / slot["id"]
        lines, reports = _exact_lines(
            slot=slot,
            exact=exact,
            raw_bundle=unity["rawBundles"][slot["id"]],
            final_bundle=final,
            evidence=evidence,
            slot_ordinal=ordinal,
            p4=p4_documents[slot["id"]],
            timing_path=timing_path,
            texture_source_bundle=p4_bundles[slot['id']],
        )
        script_lines.extend(_timed_lines(f"slot{ordinal}.exact.total", lines, timing_path))
        report_paths.extend(reports)
    validate_stage_report_registrations(report_paths, "ExactMaterial")
    script_lines.extend(_timed_lines("unity.postExactAndExit", [
        "FinishUnityBatchV001("
        f"postExactHashPatchTsv={_q(unity['postExactHashPatchTsv'])})"
    ], timing_path))
    script_lines.append(f'Log("{TERMINAL_MARKER}")')
    script_lines = _dedupe_plugin_loads(script_lines)
    expected_controlled_hydrate_groups = sum(
        line.startswith("PrehydrateAccessoryMonoBehavioursV004(") for line in script_lines
    )
    script_path = temp_root / "resident-fast-pipeline-v001.sb3.txt"
    script_path.write_text("\n".join(script_lines) + "\n", encoding="utf-8")
    return {
        "script": script_path,
        "p4Documents": p4_documents,
        "p4JobPins": p4_job_pins,
        "p4Bundles": p4_bundles,
        "p4Reports": p4_reports,
        "r006Gates": r006_gates,
        "r006Preflights": r006_preflights,
        "unity": unity,
        "unityLog": log_path,
        "finalBundles": final_bundles,
        "exactReports": report_paths,
        "exactSummary": exact_summary,
        "allowedWarnings": _expected_allowed_warnings(p4_documents),
        "unityAllowedDiagnostics": _expected_unity_diagnostics(document),
        "expectedControlledHydrateGroups": expected_controlled_hydrate_groups,
        "expectedExactMonoBehaviourGroups": expected_exact_monobehaviour_groups,
        "exactMaterialMode": exact_material_mode,
        "timingPath": timing_path,
    }


def run_resident_sb3(
    *, executable: Path, plan: dict[str, Any], log_path: Path, timeout_seconds: float,
) -> dict[str, Any]:
    returncode, raw_output = run_process_bounded(
        [str(executable), str(plan["script"])],
        cwd=executable.parent,
        timeout_seconds=timeout_seconds,
    )
    output = raw_output.decode("mbcs", errors="replace")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(output, encoding="utf-8")
    diagnostics = validate_sb3_log(
        output,
        returncode,
        plan["allowedWarnings"],
        int(plan["expectedControlledHydrateGroups"]),
        plan["expectedExactMonoBehaviourGroups"],
        expected_p4_open_groups=re.findall(
            r'Log\("FAST_P4_BUNDLE_OPEN_BEGIN (slot=\d{3} open=\d{3})"\)',
            Path(plan['script']).read_text(encoding='utf-8-sig'),
        ),
    )
    unity_diagnostics = validate_unity_log(plan["unityLog"], plan["unityAllowedDiagnostics"])
    missing = [str(path) for path in plan["finalBundles"].values() if not path.is_file()]
    if missing:
        raise RuntimeError(f"Resident SB3 PASS marker lacks final bundles: {missing}")
    missing_p4_reports = [str(path) for path in plan["p4Reports"] if not path.is_file()]
    if missing_p4_reports:
        raise RuntimeError(f"Resident SB3 PASS marker lacks P4/P4.2 reports: {missing_p4_reports[:3]}")
    p4_reports = [
        _validate_stage_report(path, "P4/P4.2", _expected_stage_terminal(path, "P4/P4.2"))
        for path in plan["p4Reports"]
    ]
    missing_reports = [str(path) for path in plan["exactReports"] if not path.is_file()]
    if missing_reports:
        raise RuntimeError(f"Resident SB3 PASS marker lacks exact reports: {missing_reports[:3]}")
    exact_reports = [
        _validate_stage_report(path, "ExactMaterial", _expected_stage_terminal(path, "ExactMaterial"))
        for path in plan["exactReports"]
    ]
    missing_post_exact = [
        str(path) for path in plan["unity"]["postExactReports"].values() if not path.is_file()
    ]
    if missing_post_exact:
        raise RuntimeError(f"Unity child PASS marker lacks post-Exact component reports: {missing_post_exact[:3]}")
    post_exact_reports = {
        slot_id: _validate_post_exact_report(path, plan["finalBundles"][slot_id])
        for slot_id, path in plan["unity"]["postExactReports"].items()
    }
    if not plan["unity"]["batchReport"].is_file():
        raise RuntimeError("Unity child PASS marker lacks its compact batch report")
    unity_report = _validate_unity_report(
        plan["unity"]["batchReport"], set(plan["finalBundles"]),
        plan["exactMaterialMode"], plan["unity"]["thumbnailBundle"],
    )
    final_bundle_sidecars = {
        slot_id: {
            kind: {
                "path": str(sidecar),
                "sha256": sha256_file(sidecar),
                "bytes": sidecar.stat().st_size,
            }
            for kind, sidecar in discover_bundle_sidecars(path).items()
        }
        for slot_id, path in plan["finalBundles"].items()
    }
    stage_timings: dict[str, float] = {}
    stage_counts: Counter[str] = Counter()
    for line in plan["timingPath"].read_text(encoding="utf-8-sig").splitlines():
        name, value = line.split("\t")
        stage_timings[name] = round(stage_timings.get(name, 0.0) + float(value), 6)
        stage_counts[name] += 1
    for ordinal, summary in enumerate(plan["exactSummary"].values(), 1):
        if "saveReopenUpperBound" in summary:
            # Every intermediate commit is timed; the final save/fresh audit
            # remains inside exact.total and contributes one more commit.
            summary["saveReopenCount"] = stage_counts[f"slot{ordinal}.exact.saveReopen"] + 1
    return {
        "status": TERMINAL_MARKER,
        "processCount": 1,
        "unityProcessCount": 1,
        "script": str(plan["script"]),
        "scriptSha256": sha256_file(plan["script"]),
        "log": str(log_path),
        "logSha256": sha256_file(log_path),
        "diagnostics": diagnostics,
        "unityDiagnostics": unity_diagnostics,
        "p4Reports": p4_reports,
        "unityReport": unity_report,
        "postExactReports": post_exact_reports,
        "p5Normalizations": plan["unity"]["p5Normalizations"],
        "exactReports": exact_reports,
        "finalBundles": {
            slot_id: {"path": str(path), "sha256": sha256_file(path), "bytes": path.stat().st_size}
            for slot_id, path in plan["finalBundles"].items()
        },
        "finalBundleSidecars": final_bundle_sidecars,
        "exactSummary": plan["exactSummary"],
        "exactMaterialMode": plan["exactMaterialMode"],
        "stageTimings": stage_timings,
        "thumbnailBundle": None if plan["unity"]["thumbnailBundle"] is None else {
            "path": str(plan["unity"]["thumbnailBundle"]),
            "sha256": sha256_file(plan["unity"]["thumbnailBundle"]),
            "bytes": plan["unity"]["thumbnailBundle"].stat().st_size,
        },
    }
