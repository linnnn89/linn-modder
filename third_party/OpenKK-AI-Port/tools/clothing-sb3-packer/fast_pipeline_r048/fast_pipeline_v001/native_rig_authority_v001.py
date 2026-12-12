"""Pinned current-character Unity bone authority for supported clothing slots.

Captured matrices are character-root-local meters, including runtime scale and
shear. They are not the orthonormal Blender EditBone display representation.
Only the unweighted cf_j_root scaffold may use the pinned official framework.
"""
from __future__ import annotations

import math
from pathlib import Path

from .util import atomic_json_new, atomic_write_new, read_json, require_file, sha256_file

SCHEMA = "kkchara.native-rig-authority.v1"
STATUS = "PASS_CURRENT_CHARACTER_NATIVE_RIG_AUTHORITY_V001"
CONVENTION = "SLIMDX_ROW_MAJOR_ROW_VECTOR_UNITY_CHARACTER_ROOT_LOCAL_METERS"
ROOT = "cf_j_root"
MAKER_CLOTHING_CATEGORIES = {"co_top": 105, "co_bot": 106, "co_bra": 107, "co_shorts": 108,
                             "co_gloves": 109, "co_panst": 110, "co_socks": 111, "co_shoes": 112}
DEFAULT_RIG_POLICY = "NATIVE_SEMANTIC_V004"
LEGACY_RIG_POLICY = "LEGACY_SOURCE_FBX_V002"
NATIVE_SOURCE_PIN_FIELDS = ("nativeCapture", "p2Report", "p3Manifest", "rootFrameworkCatalog")


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _matrix(value):
    rows = [list(value[index:index + 4]) for index in range(0, 16, 4)] if len(value) == 16 else value
    _require(len(rows) == 4 and all(len(row) == 4 for row in rows), "Authority matrix must be 4x4")
    result = [[float(v) for v in row] for row in rows]
    _require(all(math.isfinite(v) for row in result for v in row), "Authority matrix must be finite")
    _require(max(abs(result[3][i] - (1 if i == 3 else 0)) for i in range(4)) <= 1e-7, "Authority matrix must be affine")
    return result


def _mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _inverse(a):
    rows = [list(row) + [float(i == j) for j in range(4)] for i, row in enumerate(a)]
    for col in range(4):
        pivot = max(range(col, 4), key=lambda row: abs(rows[row][col]))
        _require(abs(rows[pivot][col]) > 1e-12, "Native authority matrix is singular")
        rows[pivot], rows[col] = rows[col], rows[pivot]
        value = rows[col][col]
        rows[col] = [v / value for v in rows[col]]
        for row in range(4):
            if row != col:
                value = rows[row][col]
                rows[row] = [v - value * w for v, w in zip(rows[row], rows[col])]
    return [row[4:] for row in rows]


def _delta(a, b):
    return max(abs(a[i][j] - b[i][j]) for i in range(4) for j in range(4))


def _identity():
    return [[float(i == j) for j in range(4)] for i in range(4)]


def _row_vector_flat(column_matrix):
    return [column_matrix[j][i] for i in range(4) for j in range(4)]


def _rooted(path):
    parts = path.strip("/").split("/")
    _require(parts.count(ROOT) == 1, "Native authority requires one declared cf_j_root segment: " + path)
    return "/".join(parts[parts.index(ROOT):])


def _pin(pin):
    path = require_file(Path(pin["path"]), sha256=pin["sha256"])
    return {"path": str(path), "sha256": sha256_file(path)}


def _same_hash(a, b, label):
    _require(str(a["sha256"]).upper() == str(b["sha256"]).upper(), label + " hash differs")


def native_rig_parameters(authority):
    """Cheap fail-closed configuration check, shared by recipe preflight/prepare."""
    policy = authority.get("rigCoordinatePolicy", DEFAULT_RIG_POLICY)
    _require(policy in (DEFAULT_RIG_POLICY, LEGACY_RIG_POLICY), "Unknown rigCoordinatePolicy")
    receipt = authority.get("nativeRigAuthority")
    sources = authority.get("nativeRigSources")
    if policy == LEGACY_RIG_POLICY:
        _require(receipt is None and sources is None, "Explicit legacy rig policy cannot ignore native authority parameters")
        return policy
    _require(receipt is not None or sources is not None,
             "NATIVE_RIG_PARAMETERS_REQUIRED: provide nativeRigAuthority or nativeRigSources (nativeCapture, p2Report, p3Manifest, rootFrameworkCatalog); no implicit legacy mirror route")
    if sources is not None:
        _require(isinstance(sources, dict), "nativeRigSources must be an object")
        missing = [field for field in NATIVE_SOURCE_PIN_FIELDS if field not in sources]
        _require(not missing, "nativeRigSources missing required pins: " + ", ".join(missing))
        for field in NATIVE_SOURCE_PIN_FIELDS:
            _pin(sources[field])
        if "frameworkPrefab" in sources:
            _require(isinstance(sources["frameworkPrefab"], str) and bool(sources["frameworkPrefab"]), "frameworkPrefab must name the pinned unweighted framework root")
    elif receipt is not None:
        _pin(receipt)
    return policy


def _framework_prefab(catalog, prefab=None):
    _require(catalog.get("schema") == "kkchara.koikatu-native-template-structure-catalog.v1", "Native framework catalog schema differs")
    if prefab is None:
        _require(len(catalog["roots"]) == 1, "Native framework prefab must be explicit when the pinned catalog has multiple roots")
        prefab = catalog["roots"][0]["name"]
    _require(isinstance(prefab, str) and bool(prefab), "Native framework prefab is required")
    return prefab


def _framework_root(catalog, prefab):
    prefab = _framework_prefab(catalog, prefab)
    selected = [root for root in catalog["roots"] if root["name"] == prefab]
    _require(len(selected) == 1, "Native framework prefab is missing or ambiguous")
    nodes = {row["path"]: row for row in selected[0]["nodes"]}
    _require(prefab in nodes and prefab + "/" + ROOT in nodes, "Native framework root is missing")
    # This narrow authority is a native unweighted root frame, never a donor
    # character shape. Nonidentity framework variants need explicit support.
    for path in (prefab, prefab + "/" + ROOT):
        node = nodes[path]
        _require(node["localPosition"] == [0, 0, 0] and node["localScale"] == [1, 1, 1]
                 and node["localRotation"][:3] == [0, 0, 0] and abs(node["localRotation"][3]) == 1,
                 "Unsupported nonidentity native root framework: " + path)
    return _identity()


def derive_native_rows(capture, p2_report, prepared_skin, framework_catalog, *, prefab=None):
    """Pure derivation; every source native path must have a real authority."""
    _require(capture.get("schema") == "kkchara.native-body-snapshot.v1", "Native capture schema differs")
    _require(capture.get("coordinateSpace") == "Unity/ChaControl-root-local; o_body_a raw bind vertices are already in body bind/root space",
             "Native capture coordinate domain is unqualified")
    _require(capture.get("poseMode") == "t-pose", "Native capture must be the declared current-character T-pose")
    capture_rows = {}
    for row in capture["bones"]:
        path = _rooted(row["path"])
        _require(path not in capture_rows, "Duplicate native captured full path: " + path)
        world = _matrix(row["currentRootMatrix"])
        _inverse(world)
        capture_rows[path] = (row, world)
    source_rows = {row["path"]: row for row in prepared_skin["rigRestRows"]}
    _require(len(source_rows) == len(prepared_skin["rigRestRows"]), "Duplicate prepared rig full path")
    source_worlds = {}

    def source_world(path):
        if path not in source_worlds:
            row = source_rows[path]
            parent = row["parentPath"]
            _require(not parent or parent in source_rows, "Prepared rig parent is missing")
            source_worlds[path] = _mul(source_world(parent), _matrix(row["matrix"])) if parent else _matrix(row["matrix"])
        return source_worlds[path]

    p2_native = {}
    for name, row in p2_report["nativeBones"].items():
        path = _rooted(row["path"])
        _require(path not in p2_native, "P2 full-path metadata is ambiguous")
        p2_native[path] = (name, row)
    targets = {}
    metadata_delta = 0.0
    auxiliaries = []
    for path, row in source_rows.items():
        if ROOT not in path.split("/"):
            continue
        relative = _rooted(path)
        name = path.rsplit("/", 1)[-1]
        if relative in capture_rows:
            _require(relative in p2_native, "Captured path is not declared P2/P3 native metadata: " + relative)
            _, declared = p2_native[relative]
            delta = _delta(source_world(path), _matrix(declared["matrix"]))
            _require(delta <= 0.001, "Prepared P3 native rest differs from pinned P2 representation: " + relative)
            metadata_delta = max(metadata_delta, delta)
            captured, world = capture_rows[relative]
            targets[relative] = {"path": relative, "worldMatrixRowMajor": _row_vector_flat(world),
                                 "authorityKind": "CURRENT_CHARACTER_CAPTURE_FULL_AFFINE", "sourcePath": captured["path"]}
        elif relative not in (ROOT, ROOT + "/cf_n_height"):
            _require(not name.startswith("cf_"), "Uncaptured native bone cannot be guessed: " + relative)
            auxiliaries.append(relative)
    _require(ROOT in [_rooted(p) for p in source_rows if ROOT in p.split("/")], "Prepared rig cf_j_root missing")
    prefab = _framework_prefab(framework_catalog, prefab)
    root_matrix = _framework_root(framework_catalog, prefab)
    targets[ROOT] = {"path": ROOT, "worldMatrixRowMajor": _row_vector_flat(root_matrix),
                     "authorityKind": "PINNED_OFFICIAL_UNWEIGHTED_ROOT_FRAMEWORK", "sourcePath": prefab + "/" + ROOT}
    height = ROOT + "/cf_n_height"
    if any(_rooted(path) == height for path in source_rows if ROOT in path.split("/")):
        children = [(row, matrix) for row, matrix in capture_rows.values() if _rooted(row["parentPath"]) == height]
        _require(children, "No captured child can establish current character height parent world")
        derived = [_mul(world, _inverse(_matrix(row["localMatrix"]))) for row, world in children]
        _require(all(_delta(derived[0], value) <= 0.001 for value in derived), "Captured children disagree on parent world")
        targets[height] = {"path": height, "worldMatrixRowMajor": _row_vector_flat(derived[0]),
                           "authorityKind": "CAPTURE_CHILD_WORLD_TIMES_INVERSE_LOCAL", "sourcePath": children[0][0]["parentPath"],
                           "derivedFromCapturedChild": children[0][0]["path"]}
    weighted = {_rooted(path) for path in prepared_skin["orderedPaletteFullPaths"]}
    _require(ROOT not in weighted, "Framework-only cf_j_root must not be a weighted bone")
    native_paths = {_rooted(path) for path in source_rows if ROOT in path.split("/") and path.rsplit("/", 1)[-1].startswith("cf_")}
    _require(native_paths <= targets.keys(), "Native target authority does not cover every actual cf_* path")
    return {"rows": [targets[path] for path in sorted(targets, key=lambda p: (p.count("/"), p))],
            "auxiliarySourceWorldPreservedPaths": sorted(auxiliaries), "nativeBoneCount": len(targets),
            "sourceNativeRepresentationMaxDelta": metadata_delta, "normalWeightedRootMustBeFramework": False}


def _p3_source_chain(manifest, source, p2_source, manifest_pin):
    """Resolve immutable P3 derivatives without replacing their current source."""
    deliverables = [row for row in manifest["deliverables"]
                    if row["role"] in ("clean_editable_weights", "normal")]
    _require(len(deliverables) == 1, "P3 clean source identity is ambiguous")
    _same_hash(source, deliverables[0], "Candidate P3 source")
    seen = {str(Path(manifest_pin["path"]).resolve()).casefold()}
    ancestry = []
    while "sourceP2" not in manifest:
        _require(manifest.get("P4Allowed") is True and manifest.get("p3FinalVisualAccepted") is False,
                 "P3 derivative must explicitly allow candidate P4 without claiming final acceptance")
        _require(isinstance(manifest.get("previousManifest"), dict), "P3 derivative has no pinned P2 provenance")
        previous = _pin(manifest["previousManifest"])
        identity = str(Path(previous["path"]).resolve()).casefold()
        _require(identity not in seen, "P3 provenance chain is cyclic")
        seen.add(identity)
        ancestry.append(previous)
        manifest = read_json(Path(previous["path"]))
    _same_hash(p2_source, _pin(manifest["sourceP2"]), "P3 source P2")
    return ancestry


def _derive_inputs(candidate_receipt_pin, slot_id, native_capture_pin, p2_report_pin, p3_manifest_pin, root_framework_catalog_pin,
                   *, framework_prefab=None):
    pins = {"candidateReceipt": _pin(candidate_receipt_pin), "nativeCapture": _pin(native_capture_pin),
            "p2Report": _pin(p2_report_pin), "p3Manifest": _pin(p3_manifest_pin), "rootFrameworkCatalog": _pin(root_framework_catalog_pin)}
    candidate = read_json(Path(pins["candidateReceipt"]["path"]))
    matches = [slot for slot in candidate["slots"] if slot["id"] == slot_id]
    _require(len(matches) == 1, "Candidate native clothing slot is missing or ambiguous")
    slot = matches[0]
    _require(slot["makerSlot"] in MAKER_CLOTHING_CATEGORIES and
             slot["makerCategory"] == MAKER_CLOTHING_CATEGORIES[slot["makerSlot"]],
             "Candidate Maker category/slot is not a supported native clothing assignment")
    normal = slot["normal"]
    fbx, skin_pin, source = (_pin(normal[key]) for key in ("fbx", "preparedSkin", "source"))
    capture = read_json(Path(pins["nativeCapture"]["path"]))
    p2 = read_json(Path(pins["p2Report"]["path"]))
    manifest = read_json(Path(pins["p3Manifest"]["path"]))
    _require(p2["pins"].get(pins["nativeCapture"]["path"], "").upper() == pins["nativeCapture"]["sha256"], "P2 did not pin this native capture")
    p2_source = _pin({"path": p2["output"], "sha256": p2["outputSHA256"]})
    ancestry = _p3_source_chain(manifest, source, p2_source, pins["p3Manifest"])
    if ancestry:
        pins["p3ManifestAncestry"] = ancestry
    catalog = read_json(Path(pins["rootFrameworkCatalog"]["path"]))
    framework_bundle = _pin({"path": catalog["input"], "sha256": catalog["inputSha256"]})
    skin = read_json(Path(skin_pin["path"]))["renderers"]
    _require(len(skin) == 1, "One normal prepared renderer required")
    derived = derive_native_rows(capture, p2, skin[0], catalog, prefab=framework_prefab)
    document = {"schema": SCHEMA, "status": STATUS, "slotId": slot_id,
            "makerSlot": slot["makerSlot"], "makerCategory": slot["makerCategory"],
            "normalFbx": fbx, "normalPreparedSkin": skin_pin, "sourceP3": source, "sourceP2": p2_source,
            "sourceAuthorityPins": pins | {"rootFrameworkBundle": framework_bundle},
            "matrixConvention": CONVENTION, "nativeScalePolicy": "PRESERVE_CAPTURE_CURRENT_ROOT_FULL_SCALE_AND_SHEAR",
            "sourceCoordinateUnits": "meters", "sourceModified": False, "templateCharacterShapeUsed": False,
            **derived}
    if framework_prefab is not None:
        # Shared unweighted root framework identity is deliberately separate
        # from the target Maker category and its lifecycle/template root.
        document["rootFrameworkPrefab"] = framework_prefab
    return document


def _tsv(document):
    return "path\tworldMatrixRowMajor\n" + "".join(row["path"] + "\t" + ",".join(format(value, ".17g") for value in row["worldMatrixRowMajor"]) + "\n" for row in document["rows"])


def build_native_rig_authority(*, candidate_receipt_pin, slot_id, native_capture_pin, p2_report_pin,
                               p3_manifest_pin, root_framework_catalog_pin, output_json: Path, output_tsv: Path,
                               framework_prefab=None):
    document = _derive_inputs(candidate_receipt_pin, slot_id, native_capture_pin, p2_report_pin, p3_manifest_pin, root_framework_catalog_pin,
                              framework_prefab=framework_prefab)
    _require(not Path(output_json).exists() and not Path(output_tsv).exists(), "Native authority outputs must be new")
    atomic_write_new(Path(output_tsv), _tsv(document).encode("utf-8"))
    document["targetRigTsv"] = {"path": str(Path(output_tsv).resolve()), "sha256": sha256_file(Path(output_tsv))}
    atomic_json_new(Path(output_json), document)
    return {"path": str(Path(output_json).resolve()), "sha256": sha256_file(Path(output_json))}


def validate_native_rig_authority(receipt_pin, *, normal_fbx_pin, normal_prepared_skin_pin):
    pin = _pin(receipt_pin)
    document = read_json(Path(pin["path"]))
    _require(document.get("schema") == SCHEMA and document.get("status") == STATUS, "Native rig authority schema/status differs")
    _same_hash(_pin(normal_fbx_pin), document["normalFbx"], "Normal FBX")
    _same_hash(_pin(normal_prepared_skin_pin), document["normalPreparedSkin"], "Normal prepared skin")
    pins = document["sourceAuthorityPins"]
    expected = _derive_inputs(pins["candidateReceipt"], document["slotId"], pins["nativeCapture"], pins["p2Report"], pins["p3Manifest"], pins["rootFrameworkCatalog"],
                              framework_prefab=document.get("rootFrameworkPrefab"))
    _require({k: v for k, v in document.items() if k != "targetRigTsv"} == expected, "Native authority differs from pinned captured sources")
    tsv = _pin(document["targetRigTsv"])
    _require(Path(tsv["path"]).read_text(encoding="utf-8") == _tsv(expected), "Native target TSV is not derived from pinned source matrices")
    return document
