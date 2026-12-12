"""Separate clothing visibility states from ChaClothes material renderer groups.

Only category-specific, existing native state branches may receive a candidate.
This module reads the pinned donor and returns new configuration; it does not
clone state containers, modify the donor, or mutate source/candidate artifacts.
"""
from __future__ import annotations

import copy
from pathlib import Path

from .util import require_file


MATERIAL_GROUPS = ("rendNormal01", "rendNormal02")
# These are game category selectors, not substitute paths. Full paths and their
# actual renderer membership must be found in the hash-pinned native template.
CATEGORY_STATE_BRANCHES = {
    "co_top": {"normal": "n_top_a", "half": "n_top_b"},
    "clothes_top": {"normal": "n_top_a", "half": "n_top_b"},
    "co_bot": {"normal": "n_bot_a", "half": "n_bot_b"},
    "co_bra": {"normal": "n_top_a", "half": "n_top_b"},
    "co_shorts": {"normal": "n_bot_a", "half": "n_bot_b"},
    # ChaControl.UpdateVisible toggles these garment roots only at state 0.
    # None means the real prefab root, not a fabricated half-state node.
    "co_gloves": {"normal": None},
    # Qualified normal-only subset for a declared ON_OFF_ONLY hosiery input.
    # ChaControl also has S_PANST_NUGE; do not invent that optional half model.
    "co_panst": {"normal": "n_panst_a"},
    "co_socks": {"normal": None},
    "co_shoes": {"normal": None},
}


class ClothingStateSemanticsError(ValueError):
    pass


def _fail(code: str, message: str):
    raise ClothingStateSemanticsError(f"{code}: {message}")


def native_state_policy(category: str) -> dict:
    """Cheap category policy; actual host paths still require the donor probe.

    Qualified against local ChaReference.CreateReferenceInfo and
    ChaControl.UpdateVisible/AddClothesStateKindSub. StateType 0 enumerates
    game states 0/1/3; StateType 1 enumerates only 0/3. Shorts' n_bot_c is
    the optional second half-state (2), excluded by our two-state policy.
    """
    if category not in CATEGORY_STATE_BRANCHES:
        _fail("UNSUPPORTED_CLOTHING_STATE_CATEGORY", f"{category!r} has no qualified native state selectors")
    supported = list(CATEGORY_STATE_BRANCHES[category])
    return {"runtimeStateType": 0 if "half" in supported else 1,
            "supportedStateKinds": supported,
            "supportedGameStates": [0, 1, 3] if "half" in supported else [0, 3]}


def _inspect_native_template(bundle: Path, root_name: str) -> dict:
    try:
        import UnityPy
    except ImportError as exc:
        raise ClothingStateSemanticsError("NATIVE_TEMPLATE_READER_UNAVAILABLE: UnityPy is required") from exc
    environment = UnityPy.load(str(bundle))
    roots = []
    for reader in environment.objects:
        if reader.type.name == "GameObject":
            data = reader.read_typetree()
            if data["m_Name"] == root_name:
                roots.append((reader, data))
    if len(roots) != 1:
        _fail("NATIVE_TEMPLATE_ROOT_AMBIGUOUS", f"expected one {root_name!r}, found {len(roots)}")
    reader, root_data = roots[0]
    objects = reader.assets_file.objects

    def pointed(pointer: dict):
        if pointer.get("m_FileID") != 0 or pointer.get("m_PathID") not in objects:
            _fail("NATIVE_TEMPLATE_REFERENCE_UNRESOLVED", repr(pointer))
        return objects[pointer["m_PathID"]]

    def components(game_object: dict):
        return [pointed(row["component"]) for row in game_object["m_Component"]]

    root_transforms = [item for item in components(root_data) if item.type.name == "Transform"]
    if len(root_transforms) != 1:
        _fail("NATIVE_TEMPLATE_ROOT_TRANSFORM_INVALID", root_name)
    nodes = []
    renderers = []
    cha = []
    visited = set()

    def walk(transform_reader, parent_path: str):
        if transform_reader.path_id in visited:
            _fail("NATIVE_TEMPLATE_TRANSFORM_CYCLE", str(transform_reader.path_id))
        visited.add(transform_reader.path_id)
        transform = transform_reader.read_typetree()
        go = pointed(transform["m_GameObject"]).read_typetree()
        path = (parent_path + "/" if parent_path else "") + go["m_Name"]
        relative = path[len(root_name) + 1:] if path != root_name else ""
        nodes.append(relative)
        for component in components(go):
            if component.type.name in {"SkinnedMeshRenderer", "MeshRenderer"}:
                data = component.read_typetree()
                renderers.append({"path": relative, "pathId": component.path_id,
                                  "materials": [pointed(p).read_typetree()["m_Name"] for p in data["m_Materials"]]})
            elif component.type.name == "MonoBehaviour":
                data = component.read_typetree()
                script = pointed(data["m_Script"]).read_typetree()
                if script.get("m_ClassName") == "ChaClothesComponent":
                    cha.append((component.path_id, relative, data))
        for child in transform["m_Children"]:
            walk(pointed(child), path)

    walk(root_transforms[0], "")
    if len(cha) != 1 or cha[0][1] != "":
        _fail("NATIVE_TEMPLATE_CHA_OWNER_INVALID", "one ChaClothesComponent on the selected root is required")
    pid, _, serialized = cha[0]
    groups = {}
    for field in MATERIAL_GROUPS:
        if not isinstance(serialized.get(field), list):
            _fail("NATIVE_TEMPLATE_MATERIAL_GROUP_UNREADABLE", field)
        groups[field] = []
        for pointer in serialized[field]:
            component = pointed(pointer)
            if component.type.name not in {"SkinnedMeshRenderer", "MeshRenderer"}:
                _fail("NATIVE_TEMPLATE_MATERIAL_GROUP_INVALID", f"{field} points to {component.type.name}")
            groups[field].append(component.path_id)
    return {"rootName": root_name, "nodePaths": nodes, "renderers": renderers,
            "chaClothesComponentPathId": pid, "materialGroups": groups}


def normalize_state_semantics(document: dict) -> dict:
    """Return a P4 candidate document with independent stateKind/materialGroup.

    Existing candidate FBX ids ``normal``/``half`` are an unambiguous migration
    source for stateKind. Legacy stateField is not a clothing visibility state.
    Explicit materialGroup is retained; absent groups inherit the actual native
    renderer membership. stateField remains its legacy serialization alias.
    """
    result = copy.deepcopy(document)
    slot = result["slot"]
    category = slot["gameCategory"]
    policy = native_state_policy(category)
    declared_policy = result.get("candidateAuthority", {}).get("statePolicy")
    if declared_policy not in (None, "ON_OFF_ONLY"):
        _fail("UNSUPPORTED_CANDIDATE_STATE_POLICY", repr(declared_policy))
    if declared_policy == "ON_OFF_ONLY":
        policy = {"runtimeStateType": 1, "supportedStateKinds": ["normal"],
                  "supportedGameStates": [0, 3]}
    branches = CATEGORY_STATE_BRANCHES[category]
    donor_pin = {"path": str(Path(result["donorBundle"]).resolve()), "sha256": result["sha256"]["donorBundle"]}
    donor = require_file(Path(donor_pin["path"]), sha256=donor_pin["sha256"], label="native state template")
    native = _inspect_native_template(donor, slot["templateRootName"])
    native_states = {}
    for state, branch_name in branches.items():
        if branch_name is None:
            branch = ""
            renderers = list(native["renderers"])
        else:
            paths = [p for p in native["nodePaths"] if p and p.rsplit("/", 1)[-1] == branch_name]
            if len(paths) != 1:
                _fail("STATE_TEMPLATE_MISSING_OR_AMBIGUOUS_BRANCH",
                      f"{category} state={state} requires one existing {branch_name!r}; found {len(paths)} in {donor}")
            branch = paths[0]
            renderers = [r for r in native["renderers"] if r["path"].startswith(branch + "/")]
        if not renderers:
            _fail("STATE_TEMPLATE_RENDERER_MISSING", f"{state}: {branch}")
        native_states[state] = {"branchPath": branch, "renderers": renderers}
    used_paths = set()
    mapping_evidence = []
    retained_mappings = []
    omitted = []
    for mapping in slot["rendererMappings"]:
        state = mapping.get("stateKind")
        if state is None:
            state = mapping.get("fbxInput")
        if declared_policy == "ON_OFF_ONLY" and state == "half":
            omitted.append({"stateKind": "half", "reason": "EXPLICIT_ON_OFF_ONLY_NO_HALF_RUNTIME"})
            continue
        if state == "half" and "half" not in branches:
            omitted.append({"stateKind": "half", "gameState": 1,
                "targetRendererName": mapping.get("targetRendererName"), "fbxInput": mapping.get("fbxInput"),
                "reason": "QUALIFIED_PANTYHOSE_NORMAL_BRANCH_ONLY" if category == "co_panst" else "CATEGORY_ROOT_IS_VISIBLE_ONLY_AT_GAME_STATE_0"})
            continue
        if state not in branches:
            _fail("CANDIDATE_STATE_KIND_REQUIRED",
                  f"{mapping.get('targetRendererName')!r} needs stateKind in {list(branches)}; stateField cannot identify a visibility state")
        available = native_states[state]["renderers"]
        requested = mapping.get("nativeRendererPath")
        if requested:
            matches = [r for r in available if r["path"] == requested]
        elif len(available) == 1:
            matches = available
        else:
            matches = [r for r in available if r["path"] == mapping.get("targetFramePath")]
        if len(matches) != 1:
            _fail("STATE_TEMPLATE_RENDERER_AMBIGUOUS",
                  f"{state} requires a nativeRendererPath selected from {[r['path'] for r in available]}")
        native_renderer = matches[0]
        path = native_renderer["path"]
        clone_from = None
        if path in used_paths:
            if not result.get('candidateAuthority', {}).get('rendererPartition') or not mapping.get('candidateSlotId'):
                _fail("STATE_TEMPLATE_RENDERER_REUSED", path)
            clone_from = path
        used_paths.add(path)
        membership = [field for field in MATERIAL_GROUPS
                      if native_renderer["pathId"] in native["materialGroups"][field]]
        group = mapping.get("materialGroup")
        if group is None:
            if len(membership) != 1:
                _fail("NATIVE_MATERIAL_GROUP_AMBIGUOUS", f"{path} belongs to {membership}; materialGroup is required")
            group = membership[0]
        if group not in MATERIAL_GROUPS:
            _fail("UNSUPPORTED_MATERIAL_GROUP", repr(group))
        mapping.update(stateKind=state, materialGroup=group, stateField=group,
                       targetFramePath=path, nativeRendererPath=path)
        if clone_from:
            mapping['partitionCloneFrom'] = clone_from
            mapping['targetFramePath'] = path.rsplit('/',1)[0] + '/' + mapping['targetRendererName'] + '_host'
        retained_mappings.append(mapping)
        mapping_evidence.append({"targetRendererName": mapping["targetRendererName"], "stateKind": state,
            "stateBranchPath": native_states[state]["branchPath"], "nativeRendererPath": path,
            "nativeRendererPathId": native_renderer["pathId"], "nativeMaterials": native_renderer["materials"],
            "nativeMaterialGroups": membership, "materialGroup": group})
    if {m["stateKind"] for m in retained_mappings} != set(policy["supportedStateKinds"]):
        _fail("CANDIDATE_STATE_PAIR_REQUIRED", f"Required candidates: {policy['supportedStateKinds']}")
    if category == "co_shorts":
        half2 = [p for p in native["nodePaths"] if p and p.rsplit("/", 1)[-1] == "n_bot_c"]
        if len(half2) > 1:
            _fail("STATE_TEMPLATE_MISSING_OR_AMBIGUOUS_BRANCH", "multiple shorts n_bot_c branches")
        if half2:
            omitted.append({"stateKind": "half2", "gameState": 2, "branchPath": half2[0],
                "nativeRendererPaths": [r["path"] for r in native["renderers"] if r["path"].startswith(half2[0] + "/")],
                "reason": "SECOND_HALF_INPUT_NOT_DECLARED_AND_MAKER_STATE_TYPE_0_EXCLUDES_STATE_2"})
    slot["rendererMappings"] = retained_mappings
    # Remove every original donor renderer, including shorts' unused state-2
    # payload. Keep its real state container; the game may safely reference it.
    donor_names = [r["path"].rsplit("/", 1)[-1] for r in native["renderers"]]
    if len(donor_names) != len(set(donor_names)):
        _fail("DONOR_RENDERER_NAMES_AMBIGUOUS", "legacy renderer removal requires unique native names")
    slot["donorRendererNames"] = donor_names
    material_rows = [m for r in retained_mappings for m in r.get("submeshMaterials", [])]
    needed_texture_names = {m["textureAssetName"] for m in material_rows}
    if "textures" in result:
        result["textures"] = [r for r in result["textures"] if r["assetName"] in needed_texture_names]
    needed_inputs = {r["fbxInput"] for r in retained_mappings} | {slot["rigFbxInput"]}
    needed_inputs.update(r["fbxInput"] for r in result.get("textures", []))
    omitted_inputs = []
    if "fbxInputs" in result:
        omitted_inputs = [r["id"] for r in result["fbxInputs"] if r["id"] not in needed_inputs]
        result["fbxInputs"] = [r for r in result["fbxInputs"] if r["id"] in needed_inputs]
    source_map = result.get("materialContract", {}).get("sourceMap")
    if isinstance(source_map, list):
        material_names = {m["materialName"] for m in material_rows}
        result["materialContract"]["sourceMap"] = [r for r in source_map if r["targetMaterialName"] in material_names]
    result.setdefault("expected", {}).update(rendererCount=len(retained_mappings),
        templateRendererCount=len(native["renderers"]), totalSubmeshCount=len(material_rows))
    result.setdefault("candidateAuthority", {})["stateSemantics"] = {
        "schema": "kkchara.clothing-state-material-semantics.v2", "donorBundle": donor_pin,
        "rootName": native["rootName"], "category": category,
        "stateBranches": {state: row["branchPath"] for state, row in native_states.items()},
        "chaClothesComponentPathId": native["chaClothesComponentPathId"],
        "nativeMaterialGroups": native["materialGroups"], "rendererMappings": mapping_evidence,
        **policy, "requiredStates": policy["supportedStateKinds"], "omittedStates": omitted,
        "omittedFbxInputs": omitted_inputs,
        "removedDonorRendererNames": donor_names,
        "visibilityMode": "NATIVE_STATE_BRANCHES" if "half" in branches or category == "co_panst" else "PREFAB_ROOT_GAME_STATE_ZERO",
        "materialGroupControlsVisibilityState": False, "createdStateContainers": []}
    return result
