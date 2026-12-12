"""Derived P5 implant routes for lossless native-parent/auxiliary TRS helpers.

Only generated mapping files change. Source bone identities, accepted P3 data,
the reusable P5 seed, and public component counts remain untouched.
"""
from __future__ import annotations

import copy
from pathlib import Path

from .util import atomic_json_new, atomic_write_new, read_json, require_file, sha256_file

HELPER_PREFIX = "__kk_aux_affine__"
PLAN_SCHEMA = "kkchara.native-aux-affine-helper-plan.v5"
HELPER_FIELDS = ("sourceRootPath", "nativeParentPath", "helperPath", "physicalRootPath")


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _path(value):
    _require(isinstance(value, str) and bool(value) and value == value.strip()
             and "\\" not in value and not any(c in value for c in "\t\r\n"),
             "Affine helper bone path is invalid")
    _require(all(part and part not in (".", "..") for part in value.split("/")),
             "Affine helper bone path must be canonical and root-relative")
    return value


def _helper(source):
    source = _path(source)
    _require("/" in source, "Affine auxiliary root requires a native parent")
    parent, name = source.rsplit("/", 1)
    helper = parent + "/" + HELPER_PREFIX + name
    return {"sourceRootPath": source, "nativeParentPath": parent,
            "helperPath": helper, "physicalRootPath": helper + "/" + name}


def _helpers(rows):
    _require(isinstance(rows, list), "affineAuxiliaryHelpers must be a list")
    result, seen = [], set()
    for row in rows:
        _require(isinstance(row, dict) and set(row) == set(HELPER_FIELDS),
                 "Affine helper plan fields differ")
        expected = _helper(row["sourceRootPath"])
        _require(not any(part.startswith(HELPER_PREFIX) for part in expected["sourceRootPath"].split("/")),
                 "Affine helper reserved source-name prefix collision")
        _require(row == expected, "Affine helper paths do not match the declared logical root")
        _require(row["sourceRootPath"] not in seen, "Duplicate affine auxiliary root")
        seen.add(row["sourceRootPath"])
        result.append(expected)
    return sorted(result, key=lambda row: row["sourceRootPath"])


def plan_auxiliary_helpers(native_authority: dict) -> list[dict]:
    """Plan one fixed helper at each native-to-source-auxiliary boundary."""
    native_rows = native_authority["rows"]
    aux_rows = native_authority["auxiliarySourceWorldPreservedPaths"]
    _require(isinstance(native_rows, list) and isinstance(aux_rows, list), "Native/auxiliary authority lists are required")
    native = [_path(row["path"]) for row in native_rows]
    auxiliary = [_path(path) for path in aux_rows]
    all_paths = native + auxiliary
    _require(len(all_paths) == len(set(all_paths)), "Duplicate or overlapping native/auxiliary paths")
    _require(not any(part.startswith(HELPER_PREFIX) for path in all_paths for part in path.split("/")),
             "Affine helper reserved source-name prefix collision")
    natives, sources = set(native), set(all_paths)
    helpers = []
    for path in auxiliary:
        row = _helper(path)
        _require(row["nativeParentPath"] in sources, "Auxiliary parent is absent from native/source authority")
        if row["nativeParentPath"] in natives:
            helpers.append(row)
    return _helpers(helpers)


def _contract(document):
    value = document.get("candidateAuthority", {}).get("skinV002", {})
    _require(isinstance(value, dict), "Prepared candidate skin contract must be an object")
    return value


def _pin(value, label):
    _require(isinstance(value, dict) and "path" in value and "sha256" in value, label + " pin is missing")
    path = require_file(Path(value["path"]), sha256=value["sha256"], label=label)
    return {"path": str(path), "sha256": sha256_file(path)}


def _seed_mapping(seed):
    return _pin({"path": seed["implantMappingTsv"], "sha256": seed["implantMappingSha256"]}, "original implant mapping")


def _count(value, label):
    _require(isinstance(value, int) and not isinstance(value, bool) and value >= 0, label + " must be a nonnegative integer")
    return value


def _derive_mapping(seed, helpers, source_pin):
    _count(seed["expectedDynamicBoneCount"], "DynamicBone count")
    count = _count(seed["expectedImplantCount"], "Implant count")
    lookup = {row["sourceRootPath"]: row for row in helpers}
    result, seen, mapped = [], set(), set()
    for raw in Path(source_pin["path"]).read_text(encoding="utf-8-sig").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        columns = raw.strip().split("\t")
        _require(len(columns) == 3 and all(columns), "Invalid original implant mapping row")
        owner, source, destination = columns
        _path(source)
        _path(destination)
        if owner != ".":
            _path(owner)
        _require(source != destination and source not in seen, "Duplicate or self-targeted original implant source")
        seen.add(source)
        if source in lookup:
            helper = lookup[source]
            _require(destination == helper["nativeParentPath"], "Affine implant destination must equal the direct native parent")
            source = helper["helperPath"]
            mapped.add(helper["sourceRootPath"])
        result.append("\t".join((owner, source, destination)))
    _require(len(result) == count, "Original implant mapping count differs from the unchanged P5 seed")
    _require(mapped == set(lookup), "Every affine helper requires its original auxiliary-root implant mapping: "
             + ", ".join(sorted(set(lookup) - mapped)))
    return ("\n".join(result) + ("\n" if result else "")), count


def _derive_dynamics(seed, helpers, mapping_pin):
    """Keep the authored simulation root; map references across fixed helpers."""
    count = _count(seed['expectedDynamicBoneCount'], 'DynamicBone count')
    if count == 0:
        return None
    source = _pin({'path': seed['dynamicPlanJson'], 'sha256': seed['dynamicPlanSha256']}, 'source dynamic plan')
    plan = read_json(Path(source['path']))
    _require(plan.get('schema') == 'kkchara.p5-dynamic-plan.v2' and isinstance(plan.get('dynamicBones'), list), 'Expected V2 dynamic plan')
    _require(len(plan['dynamicBones']) == count, 'Dynamic plan count differs; no static fallback')
    implants = {}
    for raw in Path(mapping_pin['path']).read_text(encoding='utf-8-sig').splitlines():
        if raw.strip() and not raw.lstrip().startswith('#'):
            owner, root, destination = raw.strip().split('\t')
            implants[root] = owner
    def remap(path):
        if path in (None, '', '.'):
            return path
        _path(path)
        matches = [h for h in helpers if path == h['sourceRootPath'] or path.startswith(h['sourceRootPath'] + '/')]
        _require(len(matches) <= 1, 'Overlapping affine helper boundaries')
        if not matches:
            return path
        h = matches[0]
        return h['physicalRootPath'] + path[len(h['sourceRootPath']):]
    result = copy.deepcopy(plan)
    seen = set()
    for row in result['dynamicBones']:
        logical = _path(row['rootPath'])
        _require(logical not in seen, 'Duplicate DynamicBone root')
        seen.add(logical)
        _require(logical in implants and row['ownerPath'] == implants[logical], 'Dynamic root/owner must match its source implant')
        _require(not row.get('implantRootPath'), 'Input plan must use logical roots, not a pre-derived implant root')
        for field in ['rootPath', 'ownerPath', 'referenceObjectPath']:
            if field in row:
                row[field] = remap(row[field])
        for field in ['colliderPaths', 'exclusionPaths', 'notRollPaths']:
            _require(isinstance(row.get(field), list), 'Dynamic reference list is required: ' + field)
            row[field] = [remap(p) for p in row[field]]
        helper = next((h for h in helpers if h['sourceRootPath'] == logical), None)
        if helper:
            row['implantRootPath'] = helper['helperPath']
    return source, result


def prepare_implant_override(p4_document, p5_seed, output_root: Path) -> dict | None:
    """Write a new derived mapping; never edit the accepted/reusable seed."""
    helpers = _helpers(_contract(p4_document).get("affineAuxiliaryHelpers", []))
    if not helpers:
        return None
    source = _seed_mapping(p5_seed)
    content, count = _derive_mapping(p5_seed, helpers, source)
    dynamics = _derive_dynamics(p5_seed, helpers, source)
    output_root = Path(output_root).resolve()
    plan_path = output_root / "native-aux-affine-helper-plan-v005.json"
    mapping_path = output_root / "native-aux-affine-implant-mapping-v005.tsv"
    _require(not plan_path.exists() and not mapping_path.exists(), "Affine helper outputs must be new")
    atomic_json_new(plan_path, {"schema": PLAN_SCHEMA, "helpers": helpers, "mappingCount": count})
    atomic_write_new(mapping_path, content.encode("utf-8"))
    result = {"sourceMapping": source, "derivedMapping": {"path": str(mapping_path), "sha256": sha256_file(mapping_path)},
            "helperPlan": {"path": str(plan_path), "sha256": sha256_file(plan_path)}, "mappingCount": count}
    if dynamics:
        dynamic_path = output_root / 'native-aux-affine-dynamic-plan-v047.json'
        atomic_json_new(dynamic_path, dynamics[1])
        result['sourceDynamics'] = dynamics[0]
        result['derivedDynamics'] = {'path': str(dynamic_path), 'sha256': sha256_file(dynamic_path)}
    return result


def apply_implant_override(p5_seed, p4_document) -> dict:
    """Re-derive/verify the override, then change only a fresh seed copy."""
    contract = _contract(p4_document)
    helpers = _helpers(contract.get("affineAuxiliaryHelpers", []))
    override = contract.get("p5ImplantMappingOverride")
    result = copy.deepcopy(p5_seed)
    if not helpers:
        _require(override is None, "An implant override requires the prepared affine helper plan")
        return result
    _require(isinstance(override, dict), "Affine helpers require a prepared P5 implant mapping override")
    source = _seed_mapping(p5_seed)
    _require(_pin(override.get("sourceMapping"), "override source mapping") == source,
             "Affine override source mapping does not match the P5 seed")
    content, count = _derive_mapping(p5_seed, helpers, source)
    plan_pin = _pin(override.get("helperPlan"), "affine helper plan")
    plan = read_json(Path(plan_pin["path"]))
    _require(plan == {"schema": PLAN_SCHEMA, "helpers": helpers, "mappingCount": count},
             "Pinned helper plan differs from the prepared P4 plan")
    _require(_count(override.get("mappingCount"), "Override mapping count") == count,
             "Affine override count differs from the unchanged P5 seed")
    derived = _pin(override.get("derivedMapping"), "derived implant mapping")
    _require(Path(derived["path"]).read_bytes() == content.encode("utf-8"),
             "Derived implant mapping differs from exact helper-plan derivation")
    result.update(implantMappingTsv=derived["path"], implantMappingSha256=derived["sha256"])
    dynamics = _derive_dynamics(p5_seed, helpers, source)
    if dynamics:
        _require(_pin(override.get('sourceDynamics'), 'override source dynamics') == dynamics[0], 'Dynamic source differs from pinned seed')
        dyn = _pin(override.get('derivedDynamics'), 'derived dynamics')
        _require(read_json(Path(dyn['path'])) == dynamics[1], 'Derived dynamics differ from exact path derivation')
        result.update(dynamicPlanJson=dyn['path'], dynamicPlanSha256=dyn['sha256'])
    else:
        _require(not override.get('derivedDynamics'), 'Static seed cannot consume a dynamic override')
    return result
