"""Background KKLive vertex-weight preview. Independent of the frozen Maker client ABI."""
from __future__ import annotations
import argparse
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import time
import uuid

from . import maker_control

ACTIONS = ('inventory', 'begin', 'status', 'apply', 'undo', 'export', 'restore', 'capture')
WEIGHT = struct.Struct('<4i4f')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_baseline(path):
    data = Path(path).read_bytes()
    if data[:8] != b'KKWMSH01' or len(data) < 20:
        raise ValueError('Unsupported rest-mesh snapshot')
    nv, nb, ns = struct.unpack_from('<3i', data, 8)
    if not 0 < nv <= 500000 or not 0 < nb <= 10000 or not 0 < ns <= 4096:
        raise ValueError('Invalid snapshot dimensions')
    off = 20
    def rows(fmt, count):
        nonlocal off
        row = struct.Struct(fmt)
        result = [row.unpack_from(data, off + i * row.size) for i in range(count)]
        off += row.size * count
        return result
    vertices = rows('<3f', nv)
    binds = rows('<16f', nb)
    submeshes = []
    for _ in range(ns):
        topology, count = rows('<2i', 1)[0]
        if not 0 <= count <= 12000000:
            raise ValueError('Invalid index count')
        indices = [v[0] for v in rows('<i', count)]
        if any(i < 0 or i >= nv for i in indices):
            raise ValueError('Index out of range')
        submeshes.append(dict(topology=topology, indices=indices))
    skin = rows('<4i4f', nv)
    if off != len(data):
        raise ValueError('Trailing/incomplete mesh data')
    if any(not math.isfinite(f) for row in vertices + binds for f in row):
        raise ValueError('Nonfinite geometry')
    return dict(vertexCount=nv, boneCount=nb, vertices=vertices, bindposes=binds,
                submeshes=submeshes, skin=skin, sha256=sha(data))


def read_patch(path, bone_count=None):
    data = Path(path).read_bytes()
    if data[:8] != b'KKWPAT01' or len(data) < 16:
        raise ValueError('Unsupported weight patch')
    nv, count = struct.unpack_from('<2i', data, 8)
    if not 0 < nv <= 500000 or not 0 <= count <= nv or len(data) != 16 + count * 36:
        raise ValueError('Invalid patch length/count')
    result = {}
    for offset in range(16, len(data), 36):
        vertex, *row = struct.unpack_from('<i4i4f', data, offset)
        if vertex in result or not 0 <= vertex < nv:
            raise ValueError('Duplicate/invalid vertex')
        validate_row(row, bone_count)
        result[vertex] = tuple(row)
    return nv, result


def validate_row(row, bone_count=None):
    if len(row) != 8 or any(type(i) is not int or i < 0 or (bone_count and i >= bone_count) for i in row[:4]):
        raise ValueError('Invalid palette indices')
    values = row[4:]
    if any(not math.isfinite(w) or not 0 <= w <= 1 for w in values) or abs(sum(values) - 1) > 1e-5:
        raise ValueError('Weights must be finite, positive and normalized')
    ids = [i for i, w in zip(row[:4], values) if w > 0]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate positive bone lane')


def write_patch(path, vertex_count, changes, bone_count=None):
    if not changes:
        raise ValueError('Empty edit selection')
    data = bytearray(struct.pack('<8sii', b'KKWPAT01', vertex_count, len(changes)))
    for vertex, row in sorted(changes.items()):
        if type(vertex) is not int or not 0 <= vertex < vertex_count:
            raise ValueError('Invalid vertex ID')
        validate_row(row, bone_count)
        data += struct.pack('<i4i4f', vertex, *row)
    with Path(path).open('xb') as f:
        f.write(data)
    return sha(data)


def normalize(influences):
    """Merge, retain the four strongest influences, normalize once before float32 encoding."""
    rows = sorted(((int(i), float(w)) for i, w in influences.items() if w > 0), key=lambda x: (-x[1], x[0]))[:4]
    total = sum(w for _, w in rows)
    if total <= 0 or not math.isfinite(total):
        raise ValueError('No positive finite weight')
    return tuple([i for i, _ in rows] + [0] * (4-len(rows)) + [w/total for _, w in rows] + [0.] * (4-len(rows)))


def select_vertices(mesh, *, ids=None, bounds=None, submesh=None, bone=None, minimum_weight=0., weld=False):
    """Intersections in sharedMesh rest space, independent of camera/occlusion; optional UV-seam expansion."""
    selected = set(range(mesh['vertexCount'])) if ids is None else set(ids)
    if any(type(i) is not int or not 0 <= i < mesh['vertexCount'] for i in selected):
        raise ValueError('Invalid vertex ID')
    if submesh is not None:
        if type(submesh) is not int or not 0 <= submesh < len(mesh['submeshes']):
            raise ValueError('Invalid submesh')
        selected &= set(mesh['submeshes'][submesh]['indices'])
    if bounds is not None:
        if len(bounds) != 6 or any(not math.isfinite(x) for x in bounds) or any(bounds[i] > bounds[i+3] for i in range(3)):
            raise ValueError('Bounds need xmin ymin zmin xmax ymax zmax in mesh rest space')
        selected = {i for i in selected if all(bounds[d] <= mesh['vertices'][i][d] <= bounds[d+3] for d in range(3))}
    if bone is not None:
        if type(bone) is not int or not 0 <= bone < mesh['boneCount']:
            raise ValueError('Invalid bone')
        selected = {i for i in selected if sum(w for b,w in zip(mesh['skin'][i][:4],mesh['skin'][i][4:]) if b == bone) > minimum_weight}
    if weld:
        # Exact duplicated rest positions only: no nearest-neighbour correspondence or garment-to-garment transfer.
        points = {mesh['vertices'][i] for i in selected}
        selected |= {i for i,p in enumerate(mesh['vertices']) if p in points}
    if not selected:
        raise ValueError('Selection is empty')
    return sorted(selected)


def edit_weights(mesh, selected, *, influences=None, strength=1., smooth_iterations=0):
    if not math.isfinite(strength) or not 0 < strength <= 1 or not 0 <= smooth_iterations <= 100:
        raise ValueError('Invalid strength/iterations')
    skin = list(mesh['skin'])
    def mapping(row):
        return {b:w for b,w in zip(row[:4],row[4:]) if w > 0}
    if smooth_iterations:
        if influences is not None:
            raise ValueError('Choose explicit weights or smoothing')
        edges = {i:set() for i in selected}
        for sub in mesh['submeshes']:
            if sub['topology'] != 0:
                raise ValueError('Smoothing currently requires triangle topology')
            indices = sub['indices']
            for at in range(0,len(indices),3):
                tri = indices[at:at+3]
                for i in tri:
                    if i in edges: edges[i].update(j for j in tri if j != i)
        for _ in range(smooth_iterations):
            next_skin = list(skin)
            for i in selected:
                neighbours = edges[i]
                if not neighbours: continue
                values = {b:w*(1-strength) for b,w in mapping(skin[i]).items()}
                for j in neighbours:
                    for b,w in mapping(skin[j]).items(): values[b] = values.get(b,0) + strength*w/len(neighbours)
                next_skin[i] = normalize(values)
            skin = next_skin
    else:
        if not influences or any(not math.isfinite(w) or w < 0 for w in influences.values()):
            raise ValueError('Explicit nonnegative influences required')
        target = mapping(normalize(influences))
        for i in selected:
            values = {b:w*(1-strength) for b,w in mapping(skin[i]).items()}
            for b,w in target.items(): values[b] = values.get(b,0) + strength*w
            skin[i] = normalize(values)
    changes = {i:skin[i] for i in selected}
    for row in changes.values(): validate_row(row,mesh['boneCount'])
    return changes


def call(game_root, action, payload=None, *, timeout=30):
    if action not in ACTIONS:
        raise ValueError('Unknown weight action')
    data = dict(payload or {})
    allowed = {'character','expectedCharacterInstanceId','expectedCharacterFullname','rendererPath',
               'expectedRendererInstanceId','expectedMeshInstanceId','weightSessionId','expectedWeightRevision',
               'weightLeaseSeconds','patchPath','patchSha256','ownerId'}
    if set(data)-allowed: raise ValueError('Unknown weight fields: '+str(set(data)-allowed))
    current = maker_control.call(game_root, 'status', {'character':data.get('character','chaF_001')}, timeout=timeout)
    command = 'weight-'+action
    if command not in current['capabilities']: raise RuntimeError('Install KKLive Maker 0.15+ weight service')
    for key, value in [('character',current['character']),('expectedCharacterInstanceId',current['characterInstanceId']),
                       ('expectedCharacterFullname',current['characterFullname'])]: data.setdefault(key,value)
    if action == 'apply':
        p = Path(data['patchPath']).resolve(); read_patch(p)
        data['patchPath'] = str(p); data.setdefault('patchSha256',sha(p.read_bytes()))
    identifier = str(uuid.uuid4())
    data.update(schema=maker_control.SCHEMA,requestId=identifier,action=command,
                createdAtUtc=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z'))
    root = maker_control.control_root(game_root)
    dest = root/'requests'/f'{identifier}.json'; temp=dest.with_suffix('.tmp')
    raw = json.dumps(data,ensure_ascii=False,allow_nan=False).encode('utf-8')
    if len(raw)>65536: raise ValueError('Command exceeds 64 KiB; use binary patch payload')
    with temp.open('xb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
    os.link(temp,dest);temp.unlink()
    output = root/'responses'/f'{identifier}.json'; deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if output.exists():
            try: response=json.loads(output.read_text(encoding='utf-8-sig'))
            except (ValueError,PermissionError): time.sleep(.05);continue
            if response.get('schema') != maker_control.RESPONSE or response.get('requestId') != identifier or response.get('action') != command:
                raise RuntimeError('Weight response identity mismatch: '+str(output))
            if response.get('status') != 'ok': raise maker_control.MakerResponseError(response, output)
            if response.get('outputPath') and sha(Path(response['outputPath']).read_bytes()).lower()!=response['sha256'].lower():
                raise RuntimeError('Output checksum mismatch')
            response['receiptPath']=str(output); return response
        time.sleep(.05)
    raise TimeoutError('Unknown outcome; inspect request receipt before retrying: '+str(output))


def session_payload(response):
    s = response['weights']
    return dict(character=response['character'],expectedCharacterInstanceId=response['characterInstanceId'],
                expectedCharacterFullname=response['characterFullname'],weightSessionId=s['sessionId'],expectedWeightRevision=s['revision'])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=ACTIONS+('prepare',))
    p.add_argument('--game-root',default=os.environ.get('KK_GAME_ROOT', '.'))
    p.add_argument('--job',type=Path)
    p.add_argument('--session',type=Path,help='Previous begin/apply response: pins card, session and revision')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--timeout',type=float,default=30)
    args=p.parse_args(argv)
    job=json.loads(args.job.read_text(encoding='utf-8-sig')) if args.job else {}
    previous=json.loads(args.session.read_text(encoding='utf-8-sig')) if args.session else None
    if args.action=='prepare':
        mesh=read_baseline(job.pop('baselinePath'))
        if job.get('currentPatch'):
            nv, rows=read_patch(job.pop('currentPatch'),mesh['boneCount'])
            if nv!=mesh['vertexCount']: raise ValueError('Current patch vertex count differs')
            for i,row in rows.items():mesh['skin'][i]=row
        selected=select_vertices(mesh,**job.pop('selection'))
        if 'influences' in job:job['influences']={int(i):w for i,w in job['influences'].items()}
        changes=edit_weights(mesh,selected,**job)
        checksum=write_patch(args.output,mesh['vertexCount'],changes,mesh['boneCount'])
        print(json.dumps(dict(patchPath=str(args.output.resolve()),patchSha256=checksum,vertices=len(changes))))
        return
    payload=session_payload(previous) if previous else {}
    payload.update(job)
    result=call(args.game_root,args.action,payload,timeout=args.timeout)
    with args.output.open('x',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps(result,ensure_ascii=True,indent=2))


if __name__=='__main__': main()
