"""Explicit P3 lineage and constructed cut-rim proof, never nearest-point matching."""
from collections import Counter, defaultdict
from pathlib import Path
import math
import subprocess

from .util import atomic_json_new, read_json, require_file, sha256_file
from .half_weight_reuse_v001 import _require, _oriented_cycle, _corner_data, _fbx_exact_positions, _imported_rows, _transform_uv

STATUS = 'PASS_SOURCE_LINEAGE_AND_CONSTRUCTED_HALF_RIMS_V001'
IMPORTED_STATUS = 'PASS_SOURCE_LINEAGE_SAME_STATE_IMPORTED_EXPANSION_V001'


def pinned_json(pin):
    return read_json(require_file(Path(pin['path']), sha256=pin['sha256']))


def descriptor(path):
    return {'path': str(Path(path).resolve()), 'sha256': sha256_file(Path(path))}


def close_vectors(a, b, tolerance=1e-6):
    import math
    _require(len(a) == len(b) and all(len(x) == len(y) for x, y in zip(a, b)), 'Vector layout differs')
    _require(all(math.isfinite(u) and math.isfinite(v) and abs(u-v) <= tolerance
                 for x, y in zip(a, b) for u, v in zip(x, y)), 'Source/staging/export vectors differ')


def face_uvs(skin):
    result, cursor = [], 0
    for p in skin['submeshPolygonMembership']:
        size = len(p['vertices'])
        result.append({l['name']: l['coordinates'][cursor:cursor+size] for l in skin['uvLayers']})
        cursor += size
    _require(all(len(l['coordinates']) == cursor for l in skin['uvLayers']), 'Incomplete face UV arrays')
    return result


def prove_domain(witness, prepared, raw):
    source, stage = witness['source'], witness['staging']
    point_map, face_map = witness['stagingToSource'], witness['stagingFacesToSource']
    _require(sorted(point_map) == list(range(len(source['positions']))), 'Staging labels are not a source permutation')
    _require(sorted(face_map) == list(range(len(source['submeshPolygonMembership']))), 'Face labels are not a source permutation')
    _require(len(point_map) == prepared['vertexCount'], 'Prepared point domain changed')
    close_vectors(stage['positions'], raw['positions'])
    _require(stage['submeshPolygonMembership'] == prepared['submeshPolygonMembership']
             and stage['materialSlots'] == prepared['materialSlots'], 'Labelled staging topology/material differs from export')
    _require([l['name'] for l in stage['uvLayers']] == [l['name'] for l in prepared['uvLayers']], 'Export UV layers differ')
    for a, b in zip(stage['uvLayers'], prepared['uvLayers']):
        close_vectors(a['coordinates'], b['coordinates'])
    suv, tuv = face_uvs(source), face_uvs(stage)
    for i, polygon in enumerate(stage['submeshPolygonMembership']):
        original = source['submeshPolygonMembership'][face_map[i]]
        _require([point_map[v] for v in polygon['vertices']] == original['vertices'], 'Staging point labels disagree with source face')
        _require(stage['materialSlots'][polygon['materialSlot']] == source['materialSlots'][original['materialSlot']], 'Source face material changed')
        _require(tuv[i].keys() == suv[face_map[i]].keys(), 'Source UV names differ')
        for layer in tuv[i]:
            close_vectors(tuv[i][layer], suv[face_map[i]][layer])
    return {source_id: staged_id for staged_id, source_id in enumerate(point_map)}


def validate_source_faces(lineage, normal, half):
    _require(lineage['schema'] == 'kkchara.p3.source-half-normal-lineage.v1'
             and lineage['normalVertexCount'] == len(normal['positions'])
             and lineage['halfVertexCount'] == len(half['positions'])
             and lineage['mappingComplete'] is True and lineage['injective'] is True,
             'Source lineage schema/count/coverage differs')
    mapping = lineage['halfToNormal']
    _require(len(mapping) == len(half['positions']) and len(set(mapping)) == len(mapping), 'Lineage must be complete and injective')
    _require(all(type(v) is int and 0 <= v < len(normal['positions']) for v in mapping), 'Invalid normal source index')
    vertices, faces = lineage['vertices'], lineage['faces']
    _require(len(vertices) == len(mapping) and len(faces) == len(half['submeshPolygonMembership']), 'Lineage record coverage differs')
    for i, v in enumerate(vertices):
        _require(v['halfVertex'] == i and v['normalVertex'] == mapping[i] and v['sourceObject'] == lineage['object'], 'Vertex lineage identity differs')
        h, n = v['halfExteriorVertex'], v['normalExteriorVertex']
        _require(type(h) is int and 0 <= h < len(mapping) and mapping[h] == n, 'Exterior parent mapping differs')
        if v['constructionLayer'] == 'V005_GENERATED_MAIN_CLOTH_LINING':
            _require(h != i and vertices[h]['constructionLayer'] == 'MAIN_CLOTH_EXTERIOR', 'Lining parent is not an exterior point')
        else:
            _require(v['constructionLayer'] in ('MAIN_CLOTH_EXTERIOR', 'RETAINED_ORIGINAL_COMPONENT') and h == i, 'Invalid vertex layer')
    nuv, huv = face_uvs(normal), face_uvs(half)
    exterior_edges = Counter()
    for record, poly in zip(faces, half['submeshPolygonMembership']):
        if record['faceRole'] == 0 and all(vertices[i]['constructionLayer'] == 'MAIN_CLOTH_EXTERIOR' for i in poly['vertices']):
            points = poly['vertices']
            exterior_edges.update(tuple(sorted((a, b))) for a, b in zip(points, points[1:] + points[:1]))
    rims, reversed_faces, used_normal = [], [], set()
    for i, (record, poly) in enumerate(zip(faces, half['submeshPolygonMembership'])):
        points = poly['vertices']
        mapped = [mapping[v] for v in points]
        material = half['materialSlots'][poly['materialSlot']]
        _require(record['halfFace'] == i and record['halfVertices'] == points and record['mappedNormalVertices'] == mapped,
                 'Face lineage indices differ')
        _require(record['materialSlot'] == poly['materialSlot'] and record['materialName'] == material and record['uv'] == huv[i],
                 'Face source material/UV differs')
        nface = record['normalSameVertexSetFace']
        if nface is not None:
            _require(type(nface) is int and 0 <= nface < len(normal['submeshPolygonMembership']) and nface not in used_normal, 'Invalid/reused normal face')
            used_normal.add(nface)
            np = normal['submeshPolygonMembership'][nface]
            same = _oriented_cycle(mapped) == _oriented_cycle(np['vertices'])
            reverse = _oriented_cycle(mapped[::-1]) == _oriented_cycle(np['vertices'])
            _require(same or reverse, 'Mapped face cycle differs')
            _require(record['orientationRelativeToNormal'] == ('SAME' if same else 'REVERSED_BY_HISTORICAL_HALF_FACE_NORMAL_RECALC'), 'Historical orientation evidence differs')
            _require(normal['materialSlots'][np['materialSlot']] == material, 'Mapped normal material differs')
            _require(nuv[nface].keys() == huv[i].keys(), 'Mapped UV layers differ')
            for layer in huv[i]:
                by_point = dict(zip(np['vertices'], nuv[nface][layer]))
                close_vectors([by_point[v] for v in mapped], huv[i][layer], 0.0)
            if not same:
                reversed_faces.append(i)
            continue
        _require(record['construction'] == 'V005_NEW_HALF_CUT_BOUNDARY_RIM'
                 and record['orientationRelativeToNormal'] == 'NEW_HALF_BOUNDARY_RIM'
                 and record['faceRole'] == 2 and len(points) == 4, 'Unproved new half face')
        a, b, bi, ai = points
        _require(all(vertices[v]['constructionLayer'] == 'MAIN_CLOTH_EXTERIOR' for v in (a, b))
                 and all(vertices[v]['constructionLayer'] == 'V005_GENERATED_MAIN_CLOTH_LINING' for v in (ai, bi))
                 and vertices[ai]['halfExteriorVertex'] == a and vertices[bi]['halfExteriorVertex'] == b,
                 'Rim is not exterior edge plus its paired lining edge')
        _require(exterior_edges[tuple(sorted((a, b)))] == 1, 'Rim edge is not an actual half exterior boundary')
        parent = record['normalParentExteriorFace']
        _require(type(parent) is int and 0 <= parent < len(normal['submeshPolygonMembership']), 'Missing normal exterior parent')
        np = normal['submeshPolygonMembership'][parent]
        edges = {tuple(sorted((x,y))) for x,y in zip(np['vertices'], np['vertices'][1:]+np['vertices'][:1])}
        _require(tuple(sorted((mapping[a], mapping[b]))) in edges and normal['materialSlots'][np['materialSlot']] == material,
                 'Rim edge/material not from declared normal exterior parent')
        for layer, uv in huv[i].items():
            by_point = dict(zip(np['vertices'], nuv[parent][layer]))
            close_vectors(uv, [by_point[mapping[a]], by_point[mapping[b]], by_point[mapping[b]], by_point[mapping[a]]], 0.0)
        rims.append(i)
    _require(rims == lineage['newHalfBoundaryRimFaces'] and reversed_faces == lineage['historicallyReversedFaces'], 'Face construction counts differ')
    return len(rims), len(reversed_faces)


def imported_positions(raw):
    """Root-level FBX S/R/T to the SB3 baked mesh domain, with bounded float error.

    This is a known transform, not a fitted alignment or nearest-point search.
    Unsupported pivot/geometric transforms stay rejected.
    """
    t = raw['modelTransform']
    for field, expected in (('GeometricTranslation', [0,0,0]), ('GeometricRotation', [0,0,0]),
                            ('GeometricScaling', [1,1,1]), ('PreRotation', [0,0,0]),
                            ('PostRotation', [0,0,0]), ('RotationOffset', [0,0,0]),
                            ('RotationPivot', [0,0,0]), ('ScalingOffset', [0,0,0]),
                            ('ScalingPivot', [0,0,0]), ('RotationOrder', [0])):
        _require(t[field] == expected, 'Unsupported FBX imported position transform: '+field)
    angles = [math.radians(v) for v in t['Lcl Rotation']]
    cx, cy, cz = [math.cos(v) for v in angles]
    sx, sy, sz = [math.sin(v) for v in angles]
    result = []
    for position in raw['positions']:
        x,y,z = [v*s for v,s in zip(position, t['Lcl Scaling'])]
        y,z = cx*y-sx*z, sx*y+cx*z
        x,z = cy*x+sy*z, -sy*x+cy*z
        x,y = cz*x-sz*y, sz*x+cz*y
        result.append(tuple(v+d for v,d in zip((x,y,z), t['Lcl Translation'])))
    return result


def expand_proved_imports(normal, half, normal_rows, half_rows, proof, normal_raw, half_raw, uv_transform):
    _require(proof['status'] == STATUS, 'Validated source lineage proof required')
    mapping = proof['halfToNormalControlPoints']
    _require(len(mapping) == half['vertexCount'] and len(set(mapping)) == len(mapping)
             and all(type(v) is int and 0 <= v < normal['vertexCount'] for v in mapping), 'Invalid proved point mapping')
    resolved, groups = {}, {}
    max_error = 0.0
    tolerance = 1e-6
    for state, skin, rows, raw in (('normal',normal,normal_rows,normal_raw), ('half',half,half_rows,half_raw)):
        names, _, corners = _corner_data(skin)
        _require(names == proof['uvLayers'], 'Proved UV layer layout changed')
        actual = _imported_rows(rows, len(names))
        positions = imported_positions(raw)
        lookup = defaultdict(set)
        cursor = 0
        for poly in skin['submeshPolygonMembership']:
            material = skin['materialSlots'][poly['materialSlot']]
            for index, uv in corners[cursor:cursor+len(poly['vertices'])]:
                lookup[(material, _transform_uv(uv, uv_transform))].add(index)
            cursor += len(poly['vertices'])
        by_id = {(r['submesh'], r['vertex']): r for r in rows}
        state_map, point_groups = {}, defaultdict(list)
        for key, uv in actual:
            row = by_id[key]
            position = row.get('position')
            _require(position is not None and len(position) == 3 and all(math.isfinite(v) for v in position), 'Finite imported position required')
            matches = [cp for cp in lookup.get((row.get('material'), uv), ())
                       if max(abs(a-b) for a,b in zip(positions[cp], position)) <= tolerance]
            _require(len(matches) == 1, state+' imported UV/material/same-state position is not unique: '+repr((key, matches[:8])))
            cp = matches[0]
            max_error = max(max_error, max(abs(a-b) for a,b in zip(positions[cp], position)))
            state_map[key] = cp
            point_groups[cp].append(key)
        _require(set(point_groups) == set(range(skin['vertexCount'])), state+' imported dump omits proved control points')
        resolved[state], groups[state] = state_map, point_groups
    rows = []
    for key, cp in resolved['half'].items():
        normal_cp = mapping[cp]
        source = min(groups['normal'][normal_cp])
        rows.append({'halfSubmesh':key[0], 'halfVertex':key[1], 'normalSubmesh':source[0], 'normalVertex':source[1],
                     'halfControlPoint':cp, 'normalControlPoint':normal_cp})
    return {'schema':'kkchara.half-normal-imported-vertex-correspondence.v1', 'status':IMPORTED_STATUS,
            'controlPointProof':proof, 'rows':rows, 'importedUVConvention':uv_transform,
            'normalImportedVertexCount':len(normal_rows), 'halfImportedVertexCount':len(half_rows),
            'normalDuplicateControlPointGroups':[
                {'normalControlPoint':cp,'vertices':[{'submesh':k[0],'vertex':k[1]} for k in keys]}
                for cp,keys in sorted(groups['normal'].items()) if len(keys)>1],
            'normalEquivalentNativeVertexGroups':[], 'consumerMustAuditDuplicateWeights':True,
            'nearestPointUsed':False, 'ordinalAssumptionUsed':False,
            'importedPositionBasis':'EACH_STATE_RAW_FBX_ROOT_SRT', 'importedPositionTolerance':tolerance,
            'maximumImportedPositionError':max_error, 'normalHalfPositionEqualityRequired':False,
            'actualImportedVertexCoverageComplete':True}


def build_proof(lineage_pin, receipt_pin, row, blender_exe, output):
    output = Path(output)
    lineage = pinned_json(lineage_pin)
    _require(lineage['indexDomain'] == 'BLENDER_OBJECT_LOCAL_MESH_VERTEX_INDEX_ZERO_BASED'
             and lineage['slot'] == row['id'] and lineage['halfWeightPolicyUnchanged'] == 'REUSE_NORMAL_VERTEX_MAP', 'Unsupported lineage domain/policy')
    for state in ('normal', 'half'):
        _require(lineage['sources'][state] == row[state]['source'], 'Lineage belongs to a different source')
        require_file(Path(row[state]['source']['path']), sha256=row[state]['source']['sha256'])
    for source in lineage['provenance'].values():
        require_file(Path(source['path']), sha256=source['sha256'])
    witness_path = output / 'source-staging-witness.json'
    script = Path(__file__).resolve().parents[1] / 'blender_lineage_witness_v001.py'
    job = output / 'source-staging-witness-job.json'
    atomic_json_new(job, {'receipt': receipt_pin, 'lineage': lineage_pin, 'output': str(witness_path)})
    process = subprocess.run([str(blender_exe), '--background', '--factory-startup', '--disable-autoexec', '--python-exit-code', '1', '--python', str(script), '--', str(job)],
                             capture_output=True, timeout=180)
    (output / 'source-staging-witness.log').write_bytes(process.stdout + process.stderr)
    _require(process.returncode == 0 and b'PASS_LABELLED_SOURCE_STAGING_LINEAGE_WITNESS_V001' in process.stdout,
             'Source/staging witness failed: ' + str(output / 'source-staging-witness.log'))
    witness = read_json(witness_path)
    skins, raw, maps = {}, {}, {}
    for state in ('normal', 'half'):
        skins[state] = pinned_json(row[state]['preparedSkin'])['renderers'][0]
        raw[state] = _fbx_exact_positions(row[state]['fbx'], skins[state], blender_exe)
        maps[state] = prove_domain(witness['states'][state], skins[state], raw[state])
    rims, reversed_faces = validate_source_faces(lineage, witness['states']['normal']['source'], witness['states']['half']['source'])
    mapping = [maps['normal'][lineage['halfToNormal'][v]] for v in witness['states']['half']['stagingToSource']]
    proof = {'schema': 'kkchara.half-normal-control-point-correspondence.v1', 'status': STATUS,
             'normalControlPointCount': skins['normal']['vertexCount'], 'halfControlPointCount': skins['half']['vertexCount'],
             'uvLayers': _corner_data(skins['normal'])[0], 'halfToNormalControlPoints': mapping,
             'verifiedHalfPolygonCount': len(lineage['faces']), 'constructedRimFaceCount': rims,
             'reversedFaceCount': reversed_faces, 'sourceLineage': lineage_pin, 'sourceStagingWitness': descriptor(witness_path),
             'normalFbx': row['normal']['fbx'], 'halfFbx': row['half']['fbx'],
             'normalPreparedSkin': row['normal']['preparedSkin'], 'halfPreparedSkin': row['half']['preparedSkin'],
             'ambiguousControlPoints': 0, 'nearestPointUsed': False, 'ordinalAssumptionUsed': False,
             'weightsCompared': False, 'geometryModified': False, 'windingModified': False}
    target = output / 'control-point-proof.json'
    atomic_json_new(target, proof)
    return descriptor(target)
