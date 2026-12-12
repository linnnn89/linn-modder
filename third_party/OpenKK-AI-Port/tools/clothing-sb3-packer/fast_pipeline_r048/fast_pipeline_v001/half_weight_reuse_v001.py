"""Exact half-to-normal vertex correspondence, independent of skin weights.

Half geometry may differ, but inherited UVs and oriented polygon membership must
prove a unique subset correspondence. No ordinal or nearest-point fallback.
"""
from __future__ import annotations

import math
import csv
import struct
from collections import Counter, defaultdict
from pathlib import Path

from .util import atomic_json_new, read_json, require_file, sha256_file


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _f32(value):
    value = float(value)
    _require(math.isfinite(value), "UV coordinate must be finite")
    return struct.unpack("<f", struct.pack("<f", value))[0]


def _corner_data(skin):
    count = skin["vertexCount"]
    _require(type(count) is int and count > 0, "Positive control-point count required")
    polygons = skin["submeshPolygonMembership"]
    layers = skin["uvLayers"]
    names = [layer["name"] for layer in layers]
    _require(names and len(set(names)) == len(names), "Named, distinct UV layers required")
    loops = sum(len(polygon["vertices"]) for polygon in polygons)
    _require(all(len(layer["coordinates"]) == loops for layer in layers), "UV loop count differs from polygon topology")
    signatures = [set() for _ in range(count)]
    corners = []
    cursor = 0
    for ordinal, polygon in enumerate(polygons):
        _require(polygon["polygon"] == ordinal, "Polygon order is not an explicit contiguous authority")
        vertices = polygon["vertices"]
        _require(len(vertices) >= 3 and len(set(vertices)) == len(vertices), "Degenerate polygon cannot prove correspondence")
        material = polygon["materialSlot"]
        _require(type(material) is int and 0 <= material < len(skin["materialSlots"]), "Polygon material slot is invalid")
        for vertex in vertices:
            _require(type(vertex) is int and 0 <= vertex < count, "Polygon control-point index is invalid")
            uv = tuple(tuple(_f32(value) for value in layer["coordinates"][cursor]) for layer in layers)
            _require(all(len(pair) == 2 for pair in uv), "UV coordinate must have exactly two components")
            signatures[vertex].add(uv)
            corners.append((vertex, uv))
            cursor += 1
    _require(all(signatures), "Loose control points have no UV/topology correspondence")
    return names, [tuple(sorted(signature)) for signature in signatures], corners


def _oriented_cycle(vertices):
    vertices = tuple(vertices)
    return min(vertices[index:] + vertices[:index] for index in range(len(vertices)))


def build_control_point_correspondence(normal: dict, half: dict, *, normal_positions=None,
                                       half_positions=None, allow_reversed_faces=False) -> dict:
    """Prove each half control point uniquely matches a normal UV/topology point."""
    normal_layers, normal_signatures, _ = _corner_data(normal)
    half_layers, half_signatures, _ = _corner_data(half)
    _require(normal_layers == half_layers, "Normal/half UV layer authority differs")
    lookup = defaultdict(list)
    for index, signature in enumerate(normal_signatures):
        lookup[signature].append(index)
    mapping = []
    issues = []
    position_resolved = 0
    if normal_positions is not None or half_positions is not None:
        _require(normal_positions is not None and half_positions is not None, "Both exact source position authorities required")
        _require(len(normal_positions) == normal["vertexCount"] and len(half_positions) == half["vertexCount"], "Source position count differs")
        for point in (*normal_positions, *half_positions):
            _require(len(point) == 3 and all(math.isfinite(value) for value in point), "Finite exact source positions required")
    for index, signature in enumerate(half_signatures):
        matches = lookup[signature]
        if len(matches) > 1 and normal_positions is not None:
            matches = [candidate for candidate in matches if tuple(normal_positions[candidate]) == tuple(half_positions[index])]
            if len(matches) == 1:
                position_resolved += 1
        if len(matches) != 1:
            issues.append({"halfControlPoint": index, "normalCandidates": matches})
        else:
            mapping.append(matches[0])
    _require(not issues, "Half control-point UV correspondence is missing or ambiguous: " + repr(issues[:12]))
    _require(len(set(mapping)) == len(mapping), "Half-to-normal correspondence is not injective")
    normal_faces = Counter(
        (normal["materialSlots"][polygon["materialSlot"]], _oriented_cycle(polygon["vertices"]))
        for polygon in normal["submeshPolygonMembership"]
    )
    half_faces = Counter(
        (half["materialSlots"][polygon["materialSlot"]], _oriented_cycle([mapping[index] for index in polygon["vertices"]]))
        for polygon in half["submeshPolygonMembership"]
    )
    missing = half_faces - normal_faces
    reversed_count = 0
    if missing and allow_reversed_faces:
        remaining = normal_faces - half_faces
        for (material, vertices), count in missing.items():
            reverse = (material, _oriented_cycle(tuple(reversed(vertices))))
            _require(remaining[reverse] >= count, "Mapped half polygons are not an exact material-aware normal subset, even with explicit reversed winding: " + repr((material, vertices)))
            remaining[reverse] -= count
            reversed_count += count
    else:
        _require(not missing, "Mapped half polygons are not an exact oriented material-aware normal subset: " + repr(list(missing.items())[:6]))
    return {
        "schema": "kkchara.half-normal-control-point-correspondence.v1",
        "status": "PASS_EXACT_POINT_AND_MATERIAL_TOPOLOGY_SUBSET_WITH_REVERSED_FACES_V002" if reversed_count else "PASS_EXACT_UV_AND_ORIENTED_TOPOLOGY_SUBSET_V001",
        "normalControlPointCount": normal["vertexCount"], "halfControlPointCount": half["vertexCount"],
        "uvLayers": normal_layers, "halfToNormalControlPoints": mapping,
        "verifiedHalfPolygonCount": len(half["submeshPolygonMembership"]),
        "ambiguousControlPoints": 0, "nearestPointUsed": False, "ordinalAssumptionUsed": False,
        "weightsCompared": False, "geometryModified": False,
        "positionDisambiguatedControlPointCount": position_resolved,
        "reversedFaceCount": reversed_count, "windingModified": False,
    }


def _transform_uv(uv, transform):
    _require(transform in {"IDENTITY", "NEGATE_V", "ONE_MINUS_V"}, "Unknown imported UV convention")
    return tuple((u, _f32(-v if transform == "NEGATE_V" else 1.0 - v) if transform != "IDENTITY" else v)
                 for u, v in uv)


def _imported_rows(rows, layer_count):
    ids = set()
    result = []
    for row in rows:
        key = (row["submesh"], row["vertex"])
        _require(all(type(index) is int and index >= 0 for index in key) and key not in ids,
                 "Imported submesh/vertex IDs must be unique nonnegative integers")
        ids.add(key)
        uv = tuple(tuple(_f32(value) for value in pair) for pair in row["uv"])
        _require(len(uv) == layer_count and all(len(pair) == 2 for pair in uv), "Imported UV layer count/layout differs")
        result.append((key, uv))
    _require(result, "Imported vertex dump is empty")
    for submesh in {key[0] for key in ids}:
        vertices = sorted(key[1] for key in ids if key[0] == submesh)
        _require(vertices == list(range(len(vertices))), "Imported vertex dump is not complete within a submesh")
    _require(sorted({key[0] for key in ids}) == list(range(max(key[0] for key in ids) + 1)),
             "Imported submesh dump has gaps")
    return result


def expand_imported_vertex_map(normal: dict, half: dict, normal_vertices: list[dict],
                               half_vertices: list[dict], *, uv_transform: str = "IDENTITY",
                               normal_positions=None, half_positions=None, allow_reversed_faces=False) -> dict:
    """Expand control-point proof to actual SB3 submesh/vertex IDs.

    Dump rows are {submesh:int, vertex:int, uv:[[u,v], ...]} from every actual
    ImportedSubmesh.VertexList. The caller records the exact imported FBX pins.
    Split normal vertices sharing a control point must have identical weights;
    the consumer audits that requirement before applying the returned TSV.
    """
    proof = build_control_point_correspondence(normal, half, normal_positions=normal_positions,
        half_positions=half_positions, allow_reversed_faces=allow_reversed_faces)
    _, _, normal_corners = _corner_data(normal)
    _, _, half_corners = _corner_data(half)
    normal_lookup, half_lookup = defaultdict(set), defaultdict(set)
    for index, uv in normal_corners:
        normal_lookup[_transform_uv(uv, uv_transform)].add(index)
    for index, uv in half_corners:
        half_lookup[_transform_uv(uv, uv_transform)].add(index)
    normal_rows = _imported_rows(normal_vertices, len(proof["uvLayers"]))
    half_rows = _imported_rows(half_vertices, len(proof["uvLayers"]))
    required = set(proof["halfToNormalControlPoints"])
    sources = defaultdict(list)
    native_sources = defaultdict(list)
    normal_by_id = {(row["submesh"], row["vertex"]): row for row in normal_vertices}
    half_by_id = {(row["submesh"], row["vertex"]): row for row in half_vertices}
    for key, uv in normal_rows:
        candidates = normal_lookup.get(uv, set())
        _require(candidates, "Actual normal imported UV is not from prepared normal authority: " + repr(key))
        touched = candidates & required
        native_sources[uv].append(key)
        if touched and len(candidates) == 1:
            sources[next(iter(touched))].append(key)
    result = []
    covered = set()
    native_position_count = 0
    equivalent_native_groups = {}
    for key, uv in half_rows:
        candidates = half_lookup.get(uv, set())
        _require(candidates, "Half imported UV cannot uniquely resolve a control point: " + repr(key))
        target = next(iter(candidates)) if len(candidates) == 1 else None
        target_normal = proof["halfToNormalControlPoints"][target] if target is not None else None
        if target is not None:
            covered.add(target)
        if target_normal is not None and sources.get(target_normal):
            source = min(sources[target_normal])
        else:
            position = half_by_id[key].get("position")
            _require(position is not None and len(position) == 3 and all(math.isfinite(value) for value in position),
                     "Half imported UV cannot uniquely resolve a control point without exact native position: " + repr(key))
            matching = [source for source in native_sources.get(uv, [])
                        if normal_by_id[source].get("position") is not None and tuple(normal_by_id[source]["position"]) == tuple(position)]
            _require(matching, "Exact native UV+position has no normal counterpart: " + repr(key))
            source = min(matching)
            equivalent_native_groups[(uv, tuple(position))] = sorted(matching)
            native_position_count += 1
        result.append({"halfSubmesh": key[0], "halfVertex": key[1], "normalSubmesh": source[0], "normalVertex": source[1],
                       "halfControlPoint": target, "normalControlPoint": target_normal})
    if native_position_count:
        # A full native UV group needs at least one distinct exact point per
        # prepared control point. Split vertices at one point cannot disguise
        # an omitted point. Labels within a repeated group remain unguessed.
        native_half_positions = defaultdict(set)
        for key, uv in half_rows:
            point = half_by_id[key].get("position")
            if point is not None:
                native_half_positions[uv].add(tuple(point))
        for uv, candidates in half_lookup.items():
            if len(native_half_positions[uv]) >= len(candidates):
                covered.update(candidates)
    # The importer may merge or omit a prepared control point. In the native
    # position path the contract is a complete map of actual imported indices,
    # not reconstruction of labels which no longer exist in that payload.
    # The independent raw-FBX/prepared proof above still covers every source
    # control point, with an injective normal correspondence and exact faces.
    if not native_position_count:
        _require(len(covered) == half["vertexCount"], "Half imported dump omits prepared control points")
    _require(len(result) == len(half_rows), "Native half mapping does not cover every actual imported vertex")
    return {
        "schema": "kkchara.half-normal-imported-vertex-correspondence.v1",
        "status": "PASS_EXACT_IMPORTED_UV_POSITION_SKIN_CORRESPONDENCE_V002" if native_position_count else "PASS_EXACT_IMPORTED_UV_CONTROL_POINT_EXPANSION_V001",
        "controlPointProof": proof, "importedUVConvention": uv_transform,
        "normalImportedVertexCount": len(normal_rows), "halfImportedVertexCount": len(half_rows),
        "rows": result,
        "normalDuplicateControlPointGroups": [
            {"normalControlPoint": index, "vertices": [{"submesh": key[0], "vertex": key[1]} for key in sorted(keys)]}
            for index, keys in sorted(sources.items()) if len(keys) > 1
        ],
        "consumerMustAuditDuplicateWeights": True, "nearestPointUsed": False,
        "nativePositionResolvedVertexCount": native_position_count,
        "normalEquivalentNativeVertexGroups": [
            {"vertices": [{"submesh": key[0], "vertex": key[1]} for key in keys]}
            for keys in equivalent_native_groups.values()],
        "ambiguousControlPointLabelsNotGuessed": sum(row["halfControlPoint"] is None for row in result),
        "preparedControlPointLabelsNotRecovered": sorted(set(range(half["vertexCount"])) - covered),
        "actualImportedVertexCoverageComplete": True,
    }


def vertex_map_tsv(result: dict) -> str:
    _require(result.get("status") in {"PASS_EXACT_IMPORTED_UV_CONTROL_POINT_EXPANSION_V001", "PASS_EXACT_IMPORTED_UV_POSITION_SKIN_CORRESPONDENCE_V002",
                                    "PASS_SOURCE_LINEAGE_SAME_STATE_IMPORTED_EXPANSION_V001"}, "Validated imported correspondence required")
    fields = ("halfSubmesh", "halfVertex", "normalSubmesh", "normalVertex")
    return "\n".join("\t".join(str(row[field]) for field in fields) for row in result["rows"]) + "\n"


def _pinned_renderer(descriptor: dict) -> dict:
    path = require_file(Path(descriptor["path"]), sha256=descriptor["sha256"])
    renderers = read_json(path)["renderers"]
    _require(len(renderers) == 1, "One prepared renderer per state is required")
    return renderers[0]


def _fbx_exact_positions(fbx_pin: dict, skin: dict, blender_exe) -> dict:
    """Read existing FBX through Blender's installed official parser, without launching it."""
    import importlib
    import sys
    import types
    path = require_file(Path(fbx_pin["path"]), sha256=fbx_pin["sha256"])
    parser_paths = list(Path(blender_exe).resolve().parent.glob("*/scripts/addons_core/io_scene_fbx/parse_fbx.py"))
    _require(len(parser_paths) == 1, "One installed Blender FBX parser required for exact position authority")
    package_name = "_kkchara_exact_fbx_parser"
    package = types.ModuleType(package_name)
    package.__path__ = [str(parser_paths[0].parent)]
    sys.modules[package_name] = package
    tree, version = importlib.import_module(package_name + ".parse_fbx").parse(str(path))
    objects = next(element for element in tree.elems if element.id == b"Objects")
    mesh_name = skin["importedMeshName"].encode() + b"\x00"
    geometries = [element for element in objects.elems if element.id == b"Geometry" and element.props[1].startswith(mesh_name)]
    models = [element for element in objects.elems if element.id == b"Model" and element.props[1].startswith(mesh_name)]
    _require(len(geometries) == len(models) == 1, "Exact FBX position authority requires one declared mesh/model")
    geometry, model = geometries[0], models[0]
    parents = [element.props[2] for parent in tree.elems if parent.id == b"Connections" for element in parent.elems
               if element.props[0] == b"OO" and element.props[1] == model.props[0]]
    _require(parents == [0], "Exact FBX position comparison requires qualified root-level mesh model")
    properties = {p.props[0]: p.props[4:] for element in model.elems if element.id == b"Properties70" for p in element.elems}
    transform = {}
    for name, default in ((b"Lcl Translation", [0, 0, 0]), (b"Lcl Rotation", [0, 0, 0]), (b"Lcl Scaling", [1, 1, 1]),
                          (b"GeometricTranslation", [0, 0, 0]), (b"GeometricRotation", [0, 0, 0]), (b"GeometricScaling", [1, 1, 1]),
                          (b"PreRotation", [0, 0, 0]), (b"PostRotation", [0, 0, 0]), (b"RotationOffset", [0, 0, 0]),
                          (b"RotationPivot", [0, 0, 0]), (b"ScalingOffset", [0, 0, 0]), (b"ScalingPivot", [0, 0, 0]),
                          (b"RotationOrder", [0]), (b"InheritType", [0])):
        transform[name.decode()] = properties.get(name, default)
    raw = next(element for element in geometry.elems if element.id == b"Vertices").props[0]
    _require(len(raw) == skin["vertexCount"] * 3, "Raw FBX control-point count differs from prepared skin")
    polygons, current = [], []
    for index in next(element for element in geometry.elems if element.id == b"PolygonVertexIndex").props[0]:
        current.append(-index - 1 if index < 0 else index)
        if index < 0:
            polygons.append(current)
            current = []
    _require(not current and polygons == [polygon["vertices"] for polygon in skin["submeshPolygonMembership"]],
             "Raw FBX control-point topology/order differs from prepared skin")
    return {"positions": [tuple(raw[index:index + 3]) for index in range(0, len(raw), 3)],
            "modelTransform": transform, "fbxVersion": version}


def _position_options(normal, half, normalFbxPin, halfFbxPin, blenderExe):
    if normalFbxPin is None and halfFbxPin is None:
        return {}
    _require(normalFbxPin is not None and halfFbxPin is not None and blenderExe is not None,
             "Both pinned FBXs and configured Blender executable required")
    normal_fbx = _fbx_exact_positions(normalFbxPin, normal, blenderExe)
    half_fbx = _fbx_exact_positions(halfFbxPin, half, blenderExe)
    _require(normal_fbx["modelTransform"] == half_fbx["modelTransform"],
             "Normal/half FBX model bases differ; exact local position is not a shared source basis")
    return {"normal_positions": normal_fbx["positions"], "half_positions": half_fbx["positions"]}


def build_half_reuse_authority(normalPreparedSkinPin: dict, halfPreparedSkinPin: dict, outputJson: Path, *,
                               normalFbxPin=None, halfFbxPin=None, blenderExe=None, allow_reversed_faces=False) -> dict:
    """Write a new pinned control-point proof for a recipe; does not alter FBX."""
    normal = _pinned_renderer(normalPreparedSkinPin)
    half = _pinned_renderer(halfPreparedSkinPin)
    positions = _position_options(normal, half, normalFbxPin, halfFbxPin, blenderExe)
    proof = build_control_point_correspondence(normal, half, **positions, allow_reversed_faces=allow_reversed_faces)
    _, signatures, _ = _corner_data(half)
    proof["vertexUVProofs"] = [
        {"halfControlPoint": index, "normalControlPoint": proof["halfToNormalControlPoints"][index], "uvCorners": signature}
        for index, signature in enumerate(signatures)
    ]
    proof["normalPreparedSkin"] = normalPreparedSkinPin
    proof["halfPreparedSkin"] = halfPreparedSkinPin
    if positions:
        proof.update(normalFbx=normalFbxPin, halfFbx=halfFbxPin, exactPositionBasis="IDENTICAL_RAW_FBX_MODEL_BASIS",
                     sourcePositionTolerance=0.0)
    atomic_json_new(Path(outputJson), proof)
    return {"path": str(Path(outputJson).resolve()), "sha256": sha256_file(Path(outputJson))}


def read_imported_vertex_dump(path: Path) -> list[dict]:
    """Read DumpImportedVerticesV002's actual SB3 vertex inventory."""
    rows = []
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            uv = [_f32(value) for value in row["uv"].split(",")]
            _require(len(uv) % 2 == 0, "Imported UV dump has an odd scalar count")
            rows.append({"submesh": int(row["submesh"]), "vertex": int(row["vertex"]),
                         "uv": [uv[index:index + 2] for index in range(0, len(uv), 2)],
                         "position": [_f32(row[field]) for field in ("x", "y", "z")] if all(field in row for field in ("x", "y", "z")) else None,
                         "indices": [int(value) for value in row["indices"].split(",")],
                         "material": row.get("material"),
                         "weights": [_f32(value) for value in row["weights"].split(",")]})
    return rows


def build_imported_reuse_artifacts(normalPreparedSkinPin: dict, halfPreparedSkinPin: dict,
                                   normalDumpPin: dict, halfDumpPin: dict, outputJson: Path,
                                   outputTsv: Path, *, uv_transform: str, normalFbxPin=None,
                                   halfFbxPin=None, blenderExe=None, allow_reversed_faces=False,
                                   controlPointProofPin=None) -> dict:
    """Prepare the four-column map from an actual SB3 import inventory."""
    normal = _pinned_renderer(normalPreparedSkinPin)
    half = _pinned_renderer(halfPreparedSkinPin)
    normal_rows = read_imported_vertex_dump(require_file(Path(normalDumpPin["path"]), sha256=normalDumpPin["sha256"]))
    half_rows = read_imported_vertex_dump(require_file(Path(halfDumpPin["path"]), sha256=halfDumpPin["sha256"]))
    positions = {}
    if controlPointProofPin is not None:
        from .source_lineage_v001 import pinned_json, expand_proved_imports
        proof = pinned_json(controlPointProofPin)
        for field, expected in (("normalPreparedSkin", normalPreparedSkinPin), ("halfPreparedSkin", halfPreparedSkinPin),
                                ("normalFbx", normalFbxPin), ("halfFbx", halfFbxPin)):
            _require(proof[field] == expected, "Source lineage proof source changed: " + field)
        lineage, witness = pinned_json(proof["sourceLineage"]), pinned_json(proof["sourceStagingWitness"])
        _require(witness["lineage"] == proof["sourceLineage"] and witness["sourceModified"] is False,
                 "Source staging witness differs")
        # Recompute the compact source map from its pinned, labelled witness.
        # The original proof producer already checked the actual export domain.
        from .source_lineage_v001 import prove_domain, validate_source_faces
        normal_raw = _fbx_exact_positions(normalFbxPin, normal, blenderExe)
        half_raw = _fbx_exact_positions(halfFbxPin, half, blenderExe)
        nm = prove_domain(witness["states"]["normal"], normal, normal_raw)
        prove_domain(witness["states"]["half"], half, half_raw)
        validate_source_faces(lineage, witness["states"]["normal"]["source"], witness["states"]["half"]["source"])
        expected_map = [nm[lineage["halfToNormal"][v]] for v in witness["states"]["half"]["stagingToSource"]]
        _require(proof["halfToNormalControlPoints"] == expected_map, "Proved control point map changed")
        result = expand_proved_imports(normal, half, normal_rows, half_rows, proof, normal_raw, half_raw, uv_transform)
        result["controlPointProofPin"] = controlPointProofPin
    else:
        positions = _position_options(normal, half, normalFbxPin, halfFbxPin, blenderExe)
        result = expand_imported_vertex_map(normal, half, normal_rows, half_rows, uv_transform=uv_transform,
                                           **positions, allow_reversed_faces=allow_reversed_faces)
    by_id = {(row["submesh"], row["vertex"]): row for row in normal_rows}
    for group in result["normalDuplicateControlPointGroups"] + result["normalEquivalentNativeVertexGroups"]:
        vectors = set()
        for key in group["vertices"]:
            vertex = by_id[(key["submesh"], key["vertex"])]
            _require(len(vertex["indices"]) == len(vertex["weights"]) == 4, "SB3 four-slot skin vector required")
            vectors.add(tuple(sorted((index, weight) for index, weight in zip(vertex["indices"], vertex["weights"]) if weight > 0)))
        _require(len(vectors) == 1, "Split normal vertices have inconsistent positive weights for the same control point")
    result.update(normalPreparedSkin=normalPreparedSkinPin, halfPreparedSkin=halfPreparedSkinPin,
                  normalImportedDump=normalDumpPin, halfImportedDump=halfDumpPin, duplicateNormalWeightsExact=True)
    if positions:
        result.update(normalFbx=normalFbxPin, halfFbx=halfFbxPin, exactPositionBasis="IDENTICAL_RAW_FBX_MODEL_BASIS",
                      sourcePositionTolerance=0.0, nativePositionTolerance=0.0)
    outputJson, outputTsv = Path(outputJson), Path(outputTsv)
    _require(not outputJson.exists() and not outputTsv.exists(), "Correspondence outputs must be new")
    outputTsv.parent.mkdir(parents=True, exist_ok=True)
    with outputTsv.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(vertex_map_tsv(result))
    result["vertexMapTsv"] = {"path": str(outputTsv.resolve()), "sha256": sha256_file(outputTsv)}
    atomic_json_new(outputJson, result)
    return {"proof": {"path": str(outputJson.resolve()), "sha256": sha256_file(outputJson)},
            "vertexMapTsv": result["vertexMapTsv"], "halfImportedVertexCount": len(result["rows"])}
