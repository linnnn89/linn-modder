"""Adapt an approved candidate recipe to a new export, without project-specific code.

Geometry and material-slot order may change. Appearance and runtime bone policy
are inherited only when their source evidence is unchanged. All missing recipe
parameters are reported together before creating any files or starting tools.
"""
from __future__ import annotations

import copy
import json
import math
import re
import shutil
from collections import Counter
from pathlib import Path

from .runtime_candidate_p35_v002 import candidate_row, load_candidate, require_p4_policy
from .clothing_state_semantics_v002 import native_state_policy
from .native_rig_authority_v001 import native_rig_parameters
from .auxiliary_runtime_coverage_v001 import SCHEMA as AUXILIARY_COVERAGE_SCHEMA, positive_weighted_paths, resolve_native_paths, validate_auxiliary_runtime_coverage
from .util import read_json, require_file, sha256_file
from .runtime_native_binding_v001 import resolve_runtime_native_paths


class CandidateRecipeError(ValueError):
    def __init__(self, issues: list[dict]):
        self.issues = issues
        super().__init__(json.dumps({"status": "CANDIDATE_RECIPE_PARAMETERS_REQUIRED", "issues": issues}, ensure_ascii=False))


def _pin_json(pin: dict) -> dict:
    return read_json(require_file(Path(pin["path"]), sha256=pin["sha256"], label="candidate recipe input"))


def _issue(issues: list, slot: str, code: str, field: str, detail: str) -> None:
    issues.append({"slot": slot, "code": code, "field": field, "detail": detail})


def _native_rig_recipe(p4: dict, row: dict, issues: list, slot_id: str) -> None:
    """Resolve only declared source parameters; never infer a native matrix."""
    authority = p4["candidateAuthority"]
    try:
        native_rig_parameters(authority)
        if authority.get("nativeRigSources") is not None:
            # These sources are intentionally re-derived for the new candidate
            # normal FBX during prepare. A prior prepared pin is not reusable.
            authority.pop("nativeRigAuthority", None)
            authority.pop("skinV002", None)
        elif authority.get("nativeRigAuthority") is not None:
            native = _pin_json(authority["nativeRigAuthority"])
            for field, normal_field in (("normalFbx", "fbx"), ("normalPreparedSkin", "preparedSkin")):
                if native[field]["sha256"].upper() != row["normal"][normal_field]["sha256"].upper():
                    _issue(issues, slot_id, "NATIVE_RIG_AUTHORITY_STALE", "candidateAuthority.nativeRigSources",
                           "normal input changed; supply declared nativeRigSources or a new matching nativeRigAuthority")
                    break
    except (ValueError, KeyError, OSError, TypeError) as exc:
        _issue(issues, slot_id, "NATIVE_RIG_PARAMETERS_REQUIRED", "candidateAuthority", str(exc))


def _auxiliary_coverage(p4: dict, slot: dict, skins: dict, mapping_text: str,
                        issues: list, slot_id: str) -> dict:
    """Keep explicit legacy permission, but never call it a native coverage PASS."""
    previous = [i["code"] for i in issues if i.get("slot") == slot_id
                and i["code"] in {"NATIVE_RIG_PARAMETERS_REQUIRED", "NATIVE_RIG_AUTHORITY_STALE"}]
    if previous:
        return {"schema": AUXILIARY_COVERAGE_SCHEMA, "slot": slot_id,
                "status": "NOT_CHECKED_NATIVE_PARAMETERS_INVALID", "issues": [],
                "blockedByExistingIssues": previous, "sourceModified": False}
    authority = p4.get("candidateAuthority", {})
    root = p4["slot"]["donorRigFrameName"]
    try:
        native = resolve_runtime_native_paths(authority, root)
        if native is None and authority.get("rigCoordinatePolicy") == "LEGACY_SOURCE_FBX_V002":
            coverage = {"schema": AUXILIARY_COVERAGE_SCHEMA,
                        "status": "NOT_CHECKED_RUNTIME_NATIVE_AUTHORITY_REQUIRED", "sourceModified": False,
                        "issues": [{"code": "RUNTIME_NATIVE_AUTHORITY_REQUIRED", "field": "candidateAuthority",
                                    "detail": "Explicit legacy recipe has no proven native full-path authority; previous permission is unchanged"}]}
        else:
            coverage = validate_auxiliary_runtime_coverage(skins=skins, rig_root=root,
                runtime=slot.get("runtime", {}), mapping_text=mapping_text, native_paths=native)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        coverage = {"schema": AUXILIARY_COVERAGE_SCHEMA, "status": "FAIL", "sourceModified": False,
                    "issues": [{"code": "RUNTIME_NATIVE_AUTHORITY_REQUIRED", "field": "candidateAuthority", "detail": str(exc)}]}
    coverage["slot"] = slot_id
    coverage["issues"] = [{**item, "slot": slot_id} for item in coverage.get("issues", [])]
    legacy = authority.get("rigCoordinatePolicy") == "LEGACY_SOURCE_FBX_V002"
    if legacy and coverage.get("status") == "NOT_CHECKED_RUNTIME_NATIVE_AUTHORITY_REQUIRED":
        coverage["blocking"] = False
        coverage["qualification"] = "LEGACY_PERMISSION_UNCHANGED; NOT_A_NATIVE_COVERAGE_PASS"
    else:
        issues.extend(coverage["issues"])
    return coverage


def _skin(row: dict, state: str) -> dict:
    renderers = _pin_json(row[state]["preparedSkin"])["renderers"]
    if len(renderers) != 1:
        raise ValueError("candidate recipe currently requires one prepared renderer per state")
    return renderers[0]


def _export(row: dict, state: str) -> dict:
    # The exporter ABI places this record beside the pinned skin authority.
    record = read_json(Path(row[state]["preparedSkin"]["path"]).with_name("export-record.json"))
    if Path(record["export"]["fbx"]).resolve() != Path(row[state]["fbx"]["path"]).resolve():
        raise ValueError("export-record FBX is not the receipt FBX")
    return record


def _rooted(path: str, root: str) -> str:
    parts = path.split("/")
    if parts.count(root) != 1:
        raise ValueError(f"rig root {root!r} is not unique in {path!r}")
    return "/".join(parts[parts.index(root):])


def _safe_native_pruned_paths(p4: dict, slot: dict, old_rig: dict, rig: dict,
                              new_weighted: set[str], root: str) -> set[str]:
    """Accept only dependency-free native branches pruned after a weight edit.

    Coordinate authority is re-derived from pinned native sources downstream.
    This is not permission to add bones, change parents/rest, or remove implants.
    """
    authority = p4.get("candidateAuthority", {})
    runtime = slot.get("runtime", {})
    if (not authority.get("nativeRigSources")
            or authority.get("rigCoordinatePolicy") == "LEGACY_SOURCE_FBX_V002"
            or runtime.get("implantCount") != 0 or runtime.get("dynamicBoneCount") != 0):
        return set()
    old_paths, paths = set(old_rig), set(rig)
    removed = old_paths - paths
    if not removed or not paths <= old_paths or root not in paths:
        return set()
    if removed & new_weighted or any(not p.rsplit("/", 1)[-1].startswith("cf_") for p in removed):
        return set()
    if any(p.startswith(removed_path + "/") for p in paths for removed_path in removed):
        return set()
    if any(old_rig[p].get("parentPath") != rig[p].get("parentPath") for p in paths):
        return set()
    return removed


def _source_rig_closure_change(receipt: dict, old_inventory: dict, new_inventory: dict,
                               slot_id: str, old_rig: dict, rig: dict, root: str, tolerance: float) -> dict | None:
    """Prove changed export subsets belong to the same complete source rig.

    Source inventory captures renderer_authority before preparation/pruning;
    its V004 rig_rest_fingerprint visits every rig.data.bones entry. Export
    palettes or matching cf_* names cannot substitute for that evidence.
    This proof does not grant permission to remove any live P5 dependency.
    """
    changed = set(old_rig) ^ set(rig)
    if receipt.get("schema") != "kkchara.p35-runtime-candidate-receipt.v2" or not changed:
        return None
    proof = {"schema": "kkchara.source-rig-closure-change.v1", "slot": slot_id,
             "status": "NOT_PROVEN", "addedExportPaths": sorted(set(rig) - set(old_rig)),
             "removedExportPaths": sorted(set(old_rig) - set(rig)), "tolerance": tolerance,
             "sourceModified": False, "runtimeDependencyChecksWaived": False}

    def rows_by_path(rows):
        if not isinstance(rows, list) or not rows:
            raise ValueError("complete source rig rows are missing")
        result = {}
        for row in rows:
            path, parent, matrix = row["path"], row["parentPath"], row["matrix"]
            if (not isinstance(path, str) or not path or path != path.strip("/")
                    or any(part in ("", ".", "..") for part in path.split("/"))
                    or path in result or parent != path.rpartition("/")[0]):
                raise ValueError("source rig path/parent is invalid or duplicated")
            if (not isinstance(matrix, list) or len(matrix) != 4
                    or any(not isinstance(r, list) or len(r) != 4 for r in matrix)
                    or any(isinstance(v, bool) or not math.isfinite(float(v)) for r in matrix for v in r)):
                raise ValueError("source/export rig matrix must be a finite 4x4")
            result[path] = row
        return result

    def compare(left, right, *, subset=False):
        if not set(left) <= set(right) or (not subset and set(left) != set(right)):
            raise ValueError("source rig full paths differ or export is outside the source rig")
        maximum = 0.0
        for path, row in left.items():
            other = right[path]
            if row["parentPath"] != other["parentPath"]:
                raise ValueError("source/export parent differs: " + path)
            delta = max(abs(float(a) - float(b)) for ar, br in zip(row["matrix"], other["matrix"]) for a, b in zip(ar, br))
            if delta > tolerance:
                raise ValueError("source/export rest matrix differs: " + path)
            maximum = max(maximum, delta)
        return maximum

    def source_rows(inventory):
        if inventory.get("schema") not in ("kkchara.p35-candidate-source-inventory.v1",
                                            "kkchara.p35-candidate-source-inventory.v2"):
            raise ValueError("complete pre-export source inventory schema is required")
        renderers = inventory["states"]["normal"][slot_id]["renderers"]
        if not isinstance(renderers, list) or not renderers:
            raise ValueError("complete source renderer inventory is missing")
        first = None
        for renderer in renderers:
            if renderer.get("fingerprintAlgorithms", {}).get("rigRestFingerprint") != "KKCHARA_RIG_REST_FULL_PATH_PARENT_RELATIVE_F32_V004_SHA256":
                raise ValueError("source rig rows lack the complete V004 capture ABI")
            rows = rows_by_path(renderer["rigRestRows"])
            if any(row["parentPath"] and row["parentPath"] not in rows for row in rows.values()):
                raise ValueError("complete source rig has a missing ancestor")
            if first is None:
                first = rows
            else:
                compare(first, rows)
        return first, len(renderers)

    try:
        if not math.isfinite(tolerance) or tolerance <= 0:
            raise ValueError("source rig tolerance must be finite and positive")
        old_source, old_count = source_rows(old_inventory)
        new_source, new_count = source_rows(new_inventory)
        source_delta = compare(old_source, new_source)
        source_rooted = {_rooted(path, root): row for path, row in new_source.items() if root in path.split("/")}
        if root not in source_rooted or len(source_rooted) != sum(root in path.split("/") for path in new_source):
            raise ValueError("complete source rig root is missing or ambiguous")
        exported_deltas = []
        for exported in (old_rig, rig):
            checked = rows_by_path(list(exported.values()))
            exported_deltas.append(compare(checked, new_source, subset=True))
            if any(_rooted(row["path"], root) != key for key, row in exported.items()):
                raise ValueError("exported closure key differs from the source full path")
        proof.update(status="PASS_SAME_COMPLETE_SOURCE_RIG_EXPORT_CLOSURE_CHANGE",
            completeSourceBoneCount=len(new_source), sourceRootedBoneCount=len(source_rooted),
            oldSourceRendererCount=old_count, newSourceRendererCount=new_count,
            sourceRestMaxDelta=source_delta, exportToSourceRestMaxDelta=max(exported_deltas),
            exportedClosureCounts={"old": len(old_rig), "new": len(rig)})
    except (KeyError, ValueError, TypeError, IndexError) as exc:
        proof["reason"] = str(exc)
    return proof


def _material_value(value):
    if isinstance(value, dict):
        return {k: _material_value(v) for k, v in value.items() if k != "path"}
    if isinstance(value, list):
        return [_material_value(v) for v in value]
    return value


def _source_materials(rows: list) -> dict:
    result = {}
    for row in rows:
        batch = _source_materials(row) if isinstance(row, list) else {row["name"]: _material_value(row)}
        for name, material in batch.items():
            if name in result and result[name] != material:
                raise ValueError(f"source material name has conflicting renderer appearances: {name}")
            result[name] = material
    return result


def _inventory_materials(inventory: dict, row: dict, state: str, slot_id: str) -> dict:
    """Use a declared normal alias, never fabricate missing half inventory."""
    source_state = state
    if state == "half" and row.get("statePolicy") == "ON_OFF_ONLY":
        half = row["half"]
        if (half.get("sourceState") != "normal" or half.get("reusedNormal") is not True
                or half.get("onOffOnly") is not True
                or half["fbx"] != row["normal"]["fbx"]
                or half["preparedSkin"] != row["normal"]["preparedSkin"]):
            raise ValueError("ON_OFF_ONLY requires an explicit exact normal source alias for half inventory")
        source_state = "normal"
    return _source_materials(inventory["states"][source_state][slot_id]["materials"])


def _runtime_weight_skins(receipt: dict, row: dict, skins: dict) -> dict:
    # V1's previous normal+half gate is deliberately unchanged. V2 declares
    # whether source-half weights will actually reach the runtime renderer.
    if (receipt.get("schema") == "kkchara.p35-runtime-candidate-receipt.v2"
            and (row.get("statePolicy") == "ON_OFF_ONLY"
                 or row.get("halfWeightPolicy") == "REUSE_NORMAL_VERTEX_MAP")):
        return {"normal": skins["normal"]}
    return skins


def _texture_map(record: dict) -> dict:
    result = {}
    for row in record["preparation"]["materials"]:
        path = Path(row["texture"])
        match = re.fullmatch(r"tex_(\d+)", path.stem)
        if not match or not path.is_file() or row["material"] in result:
            raise ValueError(f"exported texture is missing or ambiguous: {row}")
        result[row["material"]] = (int(match[1]), path)
    return result


def _source_rig_tolerance(receipt: dict) -> float:
    check = receipt['sourceRigCheck']
    if (receipt.get('schema') == 'kkchara.p35-runtime-candidate-receipt.v2'
            and check.get('status') == 'NORMAL_ONLY_NO_HALF_SOURCE_EVALUATION'
            and check.get('halfSourceRead') is False and check.get('runtimeRig') == 'normal'
            and receipt.get('slots') and all(row.get('statePolicy') == 'ON_OFF_ONLY' for row in receipt['slots'])):
        # V002 deliberately does not compare a nonexistent half source. Recipe
        # comparisons still use its declared 0.001 full-rig/rest ABI tolerance.
        return 0.001
    return float(check['tolerance'])


def _diagnostics(p4: dict, inputs: dict, old_inputs: dict, issues: list, slot_id: str) -> None:
    stage = "02_structure_mesh_textures.sb3.txt"
    rows = p4["allowedWarnings"].get(stage, [])
    dynamic = re.compile(r"^Warning! (?:Mesh .+ (?:has a non-Identity transformation!|is not triangulated\.|is split by material\()|Tangents are generated automatically\.)")
    axes = [r for r in rows if "has a non-Identity transformation!" in r["exact"]]
    generated = Counter()
    for input_id, (skin, record) in inputs.items():
        previous_skin, previous_record = old_inputs[input_id]
        hierarchy_fields = ("rootMode", "rootBone", "frameHierarchyRoot")
        if (record["export"]["settings"] != previous_record["export"]["settings"]
                or any(record.get(field) != previous_record.get(field) for field in hierarchy_fields)):
            _issue(issues, slot_id, "IMPORT_PROFILE_CHANGED", f"fbxInputs.{input_id}", "FBX export axis/scale/root settings differ; supply a qualified import profile")
        name = skin["importedMeshName"]
        previous_name = previous_skin["importedMeshName"]
        matched = [r for r in axes if r["exact"].startswith(f"Warning! Mesh {previous_name} has ")]
        if len(matched) != 1:
            _issue(issues, slot_id, "IMPORT_DIAGNOSTIC_UNCOVERED", f"fbxInputs.{input_id}", "template has no unique exact axis diagnostic for the prepared renderer")
        else:
            warning = matched[0]["exact"].replace(f"Mesh {previous_name} has ", f"Mesh {name} has ", 1)
            generated[warning] += len(skin["materialSlots"])
        generated["Warning! Tangents are generated automatically."] += 1
        if any(len(polygon["vertices"]) != 3 for polygon in skin["submeshPolygonMembership"]):
            generated[f"Warning! Mesh {name} is not triangulated. It gets triangulated now."] += 1
        count = len(skin["materialSlots"])
        if count > 1:
            generated[f"Warning! Mesh {name} is split by material({count})!"] += 1
    p4["allowedWarnings"][stage] = [r for r in rows if not dynamic.match(r["exact"])] + [
        {"exact": exact, "count": count, "reason": "Derived from the pinned prepared renderer and the unchanged qualified FBX import profile."}
        for exact, count in sorted(generated.items())
    ]


def _plan(template: dict, receipt_pin: dict, changed_slots: list[str]) -> tuple[list, list]:
    issues, plans = [], []
    selected = set(changed_slots)
    if not selected or len(selected) != len(changed_slots):
        _issue(issues, "", "SLOT_SELECTION_INVALID", "changed_slots", "select at least one distinct slot")
    slots = {row["id"]: row for row in template["slots"]}
    for slot_id in sorted(selected - slots.keys()):
        _issue(issues, slot_id, "SLOT_TEMPLATE_MISSING", "changed_slots", "no qualified slot template")
    try:
        receipt = load_candidate(receipt_pin)
        new_inventory = _pin_json(receipt["sourceInventory"])
    except (ValueError, KeyError, OSError, RuntimeError) as exc:
        _issue(issues, "", "CANDIDATE_RECEIPT_INVALID", "candidateReceipt", str(exc))
        return plans, issues
    old_receipts = {}
    for slot_id in sorted(selected & slots.keys()):
        slot = slots[slot_id]
        try:
            if slot['route'] == 'LOCAL_ROOT_ACCESSORY':
                from .local_accessory_candidate_v001 import validate_slot, validate_p4
                validate_slot(slot)
                validate_p4(_pin_json(slot['p4JobSeed']))
                # Separate immutable technical receipt owns this accessory;
                # the clothing export receipt must never stand in for it.
                continue
            p4 = copy.deepcopy(_pin_json(slot["p4JobSeed"]))
            p5 = copy.deepcopy(_pin_json(slot["p5JobSeed"]))
            old_pin = slot["p3Authority"]["receipt"]
            old_key = (old_pin["path"], old_pin["sha256"])
            if old_key not in old_receipts:
                old_receipt = _pin_json(old_pin)
                old_receipts[old_key] = (old_receipt, _pin_json(old_receipt["sourceInventory"]))
            old_receipt, old_inventory = old_receipts[old_key]
            row = candidate_row(receipt, slot_id)
            old_row = next(r for r in old_receipt["slots"] if r["id"] == slot_id)
            require_p4_policy(row,
                half_weight_policy=p4["candidateAuthority"].get("halfWeightPolicy", "REUSE_NORMAL_VERTEX_MAP"),
                supported_states=native_state_policy(p4["slot"]["gameCategory"])["supportedStateKinds"])
            _native_rig_recipe(p4, row, issues, slot_id)
            if row["makerCategory"] != slot["maker"]["category"] or row["makerSlot"] != p4["slot"]["gameCategory"]:
                _issue(issues, slot_id, "MAKER_ASSIGNMENT_CHANGED", "maker", "update category/template recipe before changing slots")
            skins = {state: _skin(row, state) for state in ("normal", "half")}
            runtime_skins = _runtime_weight_skins(receipt, row, skins)
            old_skins = {state: _skin(old_row, state) for state in ("normal", "half")}
            records = {state: _export(row, state) for state in skins}
            old_records = {state: _export(old_row, state) for state in skins}
            textures = {state: _texture_map(records[state]) for state in skins}
            old_textures = {state: _texture_map(old_records[state]) for state in skins}
            material_rows = {}
            for renderer in p4["slot"]["rendererMappings"]:
                for material in renderer["submeshMaterials"]:
                    material_rows.setdefault(material["sourceP3MaterialName"], material)
            source_map = {m.get("targetMaterialName"): m for m in p4.get("materialContract", {}).get("sourceMap", [])}
            for name, material in material_rows.items():
                authority = source_map.get(material["materialName"])
                required = ("sourceBundle", "sourceBundleSha256", "sourceMaterialName", "sourceMaterialPathId",
                            "semanticMaterialId", "nonTextureAppearanceFingerprint", "fullAppearanceFingerprint", "textureMode")
                missing = [field for field in required if not authority or field not in authority]
                if missing:
                    _issue(issues, slot_id, "EXACT_MATERIAL_PARAMETERS_MISSING", f"materialContract.sourceMap.{name}", ", ".join(missing))
            for state in skins:
                names = skins[state]["materialSlots"]
                for name in sorted(set(names) - material_rows.keys()):
                    _issue(issues, slot_id, "MATERIAL_PARAMETERS_MISSING", f"{state}.materials.{name}", "provide shader, texture, surface/cull intent and ExactMaterial sourceMap")
                old_materials = _inventory_materials(old_inventory, old_row, state, slot_id)
                new_materials = _inventory_materials(new_inventory, row, state, slot_id)
                for name in sorted(set(names) & old_materials.keys()):
                    if new_materials.get(name) != old_materials[name]:
                        _issue(issues, slot_id, "MATERIAL_AUTHORITY_STALE", f"{state}.materials.{name}", "source appearance changed; refresh the ExactMaterial source authority")
                for name in sorted(set(names) & textures[state].keys() & old_textures[state].keys()):
                    if sha256_file(textures[state][name][1]) != sha256_file(old_textures[state][name][1]):
                        _issue(issues, slot_id, "TEXTURE_AUTHORITY_STALE", f"{state}.materials.{name}", "exported texture changed; update the sourceMap before building")
            root = p4["slot"]["donorRigFrameName"]
            old_rig = {_rooted(r["path"], root): r for r in old_skins["normal"]["rigRestRows"] if root in r["path"].split("/")}
            rig = {_rooted(r["path"], root): r for r in skins["normal"]["rigRestRows"] if root in r["path"].split("/")}
            if receipt.get("schema") == "kkchara.p35-runtime-candidate-receipt.v2":
                new_weighted = set().union(*(positive_weighted_paths(skin, root)[0]
                                            for skin in runtime_skins.values()))
            else:
                new_weighted = {_rooted(path, root) for state in runtime_skins
                                for path in runtime_skins[state].get("orderedPaletteFullPaths", [])}
            mapping_path = require_file(Path(p5["implantMappingTsv"]), sha256=p5["implantMappingSha256"], label="candidate implant mapping")
            mapping_text = mapping_path.read_text(encoding="utf-8-sig")
            pruned = (_safe_native_pruned_paths(p4, slot, old_rig, rig, new_weighted, root)
                      if not mapping_text.strip() else set())
            tolerance = _source_rig_tolerance(receipt)
            closure_proof = _source_rig_closure_change(receipt, old_inventory, new_inventory,
                                                      slot_id, old_rig, rig, root, tolerance)
            proved_closure_changes = set()
            if closure_proof is not None:
                closure_proof.update(oldSourceInventory=old_receipt["sourceInventory"],
                                     newSourceInventory=receipt["sourceInventory"])
                if closure_proof["status"] == "PASS_SAME_COMPLETE_SOURCE_RIG_EXPORT_CLOSURE_CHANGE":
                    proved_closure_changes = rig.keys() ^ old_rig.keys()
            for path in sorted((rig.keys() ^ old_rig.keys()) - pruned - proved_closure_changes):
                _issue(issues, slot_id, "RUNTIME_BONE_PARAMETERS_MISSING", "rigRestRows", f"added/removed full bone path: {path}; update implant/dynamics profile")
            for path in sorted(rig.keys() & old_rig.keys()):
                if max(abs(float(a) - float(b)) for ar, br in zip(rig[path]["matrix"], old_rig[path]["matrix"]) for a, b in zip(ar, br)) > tolerance:
                    _issue(issues, slot_id, "RUNTIME_REST_PROFILE_CHANGED", "rigRestRows", f"rest matrix changed beyond {tolerance}: {path}")
            mappings = []
            for line in mapping_text.splitlines():
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                columns = line.split("\t")
                if len(columns) != 3:
                    raise ValueError(f"invalid implant mapping row: {line}")
                source, destination = columns[1:]
                matches = [path for path in rig if path == source]
                if len(matches) != 1 or destination not in rig:
                    _issue(issues, slot_id, "IMPLANT_PATH_MISSING", "implantMappingTsv", f"source/destination not in receipt rig: {source} -> {destination}")
                else:
                    mappings.append("\t".join((columns[0], matches[0], destination)))
            auxiliary_coverage = _auxiliary_coverage(p4, slot, runtime_skins, mapping_text, issues, slot_id)
            input_states, input_data, old_input_data = {}, {}, {}
            for item in p4["fbxInputs"]:
                matching = [state for state in skins if old_row[state]["fbx"]["sha256"] == item["sha256"]]
                state = item["id"] if item["id"] in matching else (matching[0] if matching else None)
                if state is None:
                    _issue(issues, slot_id, "FBX_INPUT_PROFILE_MISSING", f"fbxInputs.{item['id']}", "input cannot be traced to the prior candidate state")
                    continue
                input_states[item["id"]] = state
                input_data[item["id"]] = skins[state], records[state]
                old_input_data[item["id"]] = old_skins[state], old_records[state]
            for renderer in p4["slot"]["rendererMappings"]:
                state = input_states.get(renderer["fbxInput"])
                if state is None:
                    continue
                rows = []
                for index, name in enumerate(skins[state]["materialSlots"]):
                    if name in material_rows:
                        material = copy.deepcopy(material_rows[name])
                        material["submesh"] = index
                        rows.append(material)
                renderer["submeshMaterials"] = rows
                renderer["expectedSubmeshCount"] = len(rows)
            p4["expected"]["totalSubmeshCount"] = sum(len(r["submeshMaterials"]) for r in p4["slot"]["rendererMappings"])
            for texture in p4["textures"]:
                input_id = texture["fbxInput"]
                state = input_states.get(input_id)
                if state is None:
                    continue
                names = [name for name, material in material_rows.items() if material["textureAssetName"] == texture["assetName"]]
                indices = {textures[state][name][0] for name in names if name in textures[state]}
                # An approved override import may intentionally read a different
                # texture index; map that index by its prior source material.
                old_matches = [name for name, pair in old_textures[state].items() if pair[0] == texture["importedTextureIndex"]]
                mapped = {textures[state][name][0] for name in old_matches if name in textures[state]}
                if len(mapped) != 1:
                    _issue(issues, slot_id, "TEXTURE_BINDING_AMBIGUOUS", f"textures.{texture['assetName']}", f"material texture indices unresolved: {sorted(indices)}")
                else:
                    texture["importedTextureIndex"] = mapped.pop()
            _diagnostics(p4, input_data, old_input_data, issues, slot_id)
            p4["candidateAuthority"]["receipt"] = copy.deepcopy(receipt_pin)
            plans.append({"id": slot_id, "row": row, "p4": p4, "p5": p5, "inputStates": input_states,
                          "oldRow": old_row, "oldTextures": old_textures, "textures": textures,
                          "nativePrunedPaths": sorted(pruned),
                          "runtimeWeightStates": list(runtime_skins),
                          "sourceRigClosureChange": closure_proof,
                          "auxiliaryCoverage": auxiliary_coverage,
                          "mapping": "\n".join(mappings) + ("\n" if mappings else "")})
        except (ValueError, KeyError, OSError, RuntimeError, StopIteration, IndexError, TypeError) as exc:
            _issue(issues, slot_id, "RECIPE_INPUT_INVALID", "slotRecipe", str(exc))
    return plans, issues


def collect_recipe_issues(template_doc: dict, candidate_receipt_pin: dict, changed_slots: list[str]) -> list[dict]:
    """Return all discovered incompatible/missing parameters without writing files."""
    return _plan(template_doc, candidate_receipt_pin, changed_slots)[1]


def _json_new(path: Path, value: dict) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return {"path": str(path), "sha256": sha256_file(path)}


def adapt_candidate_job(template_doc: dict, candidate_receipt_pin: dict, output_root: Path, changed_slots: list[str]) -> dict:
    """Create changed-slot input/seed files; leave unrelated slot documents identical."""
    plans, issues = _plan(template_doc, candidate_receipt_pin, changed_slots)
    if issues:
        raise CandidateRecipeError(issues)
    recipe_root = Path(output_root).resolve() / "recipe"
    if recipe_root.exists():
        raise FileExistsError(recipe_root)
    document = copy.deepcopy(template_doc)
    slots = {row["id"]: row for row in document["slots"]}
    for plan in plans:
        slot_id, p4, p5 = plan["id"], plan["p4"], plan["p5"]
        _json_new(recipe_root / "auxiliary-runtime-coverage" / f"{slot_id}.json", {
            **plan["auxiliaryCoverage"], "candidateReceipt": candidate_receipt_pin})
        if plan["sourceRigClosureChange"] is not None:
            _json_new(recipe_root / "source-rig-closure-change" / f"{slot_id}.json", {
                **plan["sourceRigClosureChange"], "candidateReceipt": candidate_receipt_pin})
        if plan["nativePrunedPaths"]:
            _json_new(recipe_root / "native-pruning" / f"{slot_id}.json", {
                "candidateReceipt": candidate_receipt_pin,
                "removedPaths": plan["nativePrunedPaths"],
                "reason": "Native-only pruning with no remaining weighted, descendant, implant or dynamic dependency."})
        for item in p4["fbxInputs"]:
            state = plan["inputStates"][item["id"]]
            old_stage = Path(item["path"]).parent.parent / "textures"
            source = Path(plan["row"][state]["fbx"]["path"])
            target = recipe_root / "inputs" / slot_id / item["id"] / "fbx" / source.name
            target.parent.mkdir(parents=True, exist_ok=False)
            shutil.copy2(source, target)
            image_root = target.parent.parent / "textures"
            image_root.mkdir()
            for image in (source.parent.parent / "textures").iterdir():
                if image.is_file():
                    shutil.copy2(image, image_root / image.name)
            for name, (old_index, old_image) in plan["oldTextures"][state].items():
                staged_image = old_stage / old_image.name
                if staged_image.is_file() and sha256_file(staged_image) != sha256_file(old_image):
                    new_image = plan["textures"][state][name][1]
                    shutil.copy2(staged_image, image_root / new_image.name)
            item.update(path=str(target), sha256=plan["row"][state]["fbx"]["sha256"])
        p4["outputRoot"] = str(recipe_root / "p4-output" / slot_id)
        mapping = recipe_root / "p5" / slot_id / "implant-mapping.tsv"
        mapping.parent.mkdir(parents=True, exist_ok=True)
        with mapping.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(plan["mapping"])
        p5.update(implantMappingTsv=str(mapping), implantMappingSha256=sha256_file(mapping))
        p5["outputRoot"] = str(recipe_root / "p5-output" / slot_id)
        p5["reportPath"] = str(Path(p5["outputRoot"]) / "report.json")
        p5["unityLogPath"] = str(Path(p5["outputRoot"]) / "unity.log")
        slot = slots[slot_id]
        # Unity's generated output uses the current template root as its asset
        # filename; old P5 seed filenames and old Maker MainData are not authority.
        from .unity_plan_v001 import _safe_asset
        slot["maker"]["mainData"] = _safe_asset(p4["slot"]["templateRootName"])
        slot["maker"].setdefault("extra", {})["StateType"] = (1 if p4.get("candidateAuthority", {}).get("statePolicy") == "ON_OFF_ONLY"
            else native_state_policy(p4["slot"]["gameCategory"])["runtimeStateType"])
        slot["p4JobSeed"] = _json_new(recipe_root / "p4" / f"{slot_id}.json", p4)
        slot["p5JobSeed"] = _json_new(recipe_root / "p5" / slot_id / "p5-components-job.json", p5)
        slot["p3Authority"]["receipt"] = copy.deepcopy(candidate_receipt_pin)
        for state in ("normal", "half"):
            slot["states"][state]["fbx"] = plan["row"][state]["fbx"]["path"]
    document["paths"]["outputDirectory"] = str(Path(output_root).resolve() / "package")
    return document
