"""Pinned, geometry-preserving H04 weights and local corner-normal finishing.

No reparenting, transforms, mesh join, UV edits or source-group deletion.
Run in Blender with -- --job <json>. Audit reopens input and output separately.
"""
import bpy
import numpy as np
import json, sys, hashlib
from pathlib import Path


def require(value, message):
    if not value:
        raise RuntimeError(message)


def read_job():
    args = sys.argv[sys.argv.index('--') + 1:]
    path = Path(args[args.index('--job') + 1])
    job = json.loads(path.read_text(encoding='utf-8'))
    require(job['schema'] == 'kkchara.headmod.seam-finish-job.v20', 'Wrong job schema')
    return job


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def array(data, prop, width, dtype=np.float32):
    a = np.empty(len(data) * width, dtype=dtype)
    data.foreach_get(prop, a)
    return a.reshape(-1, width)


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-30)


def raw_normals(mesh):
    attr = mesh.attributes.get('custom_normal')
    if not attr:
        return None
    require(attr.data_type == 'INT16_2D' and attr.domain == 'CORNER', 'Unsupported normal codec')
    return array(attr.data, 'value', 2, np.int32)


def weights(obj):
    names = [g.name for g in obj.vertex_groups]
    return [{names[g.group]:g.weight for g in v.groups} for v in obj.data.vertices]


def hash_array(a):
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def snapshot():
    result = {}
    for o in bpy.context.scene.objects:
        item = {'type':o.type, 'parent':o.parent.name if o.parent else None,
                'matrix':[list(r) for r in o.matrix_world], 'dataName':o.data.name if o.data else None,
                'modifiers':[(m.name,m.type,m.object.name if m.type == 'ARMATURE' and m.object else None) for m in o.modifiers]}
        if o.type == 'MESH':
            m = o.data
            item.update(vertices=hash_array(array(m.vertices,'co',3)),
                topology=hash_array(array(m.loops,'vertex_index',1,np.int32)),
                edges=hash_array(array(m.edges,'vertices',2,np.int32)),
                polygonSizes=hash_array(array(m.polygons,'loop_total',1,np.int32)),
                UV={u.name:hash_array(array(u.data,'uv',2)) for u in m.uv_layers},
                materialSlots=[x.name if x else None for x in m.materials],
                materialIds=hash_array(array(m.polygons,'material_index',1,np.int32)),
                smooth=hash_array(array(m.polygons,'use_smooth',1,np.bool_)),
                normals=hash_array(array(m.corner_normals,'vector',3)),
                normalRaw=hash_array(raw_normals(m)) if m.has_custom_normals else None,
                groupNames=[g.name for g in o.vertex_groups], weights=weights(o),
                keys={k.name:{'coords':hash_array(array(k.data,'co',3)), 'relative':k.relative_key.name,
                    'value':k.value,'mute':k.mute,'group':k.vertex_group,'min':k.slider_min,'max':k.slider_max}
                    for k in m.shape_keys.key_blocks} if m.shape_keys else {})
        elif o.type == 'ARMATURE':
            item['bones'] = {b.name:{'parent':b.parent.name if b.parent else None,
                'rest':[list(r) for r in b.matrix_local], 'pose':[list(r) for r in o.pose.bones[b.name].matrix_basis]} for b in o.data.bones}
        result[o.name] = item
    return result


def mesh_field(obj, alias_pairs, seam, rings):
    mesh = obj.data
    count = len(mesh.vertices)
    # Only explicitly proven aliases are identified; no global proximity merge.
    rep = np.arange(count)
    for a,b in alias_pairs:
        require(np.linalg.norm(mesh.vertices[a].co-mesh.vertices[b].co) < 1e-7, 'Alias coordinates drifted')
        rep[rep == rep[b]] = rep[a]
    members = {}
    for i,r in enumerate(rep):
        members.setdefault(int(r), []).append(i)
    adjacency = {r:set() for r in members}
    for e in mesh.edges:
        a,b = (int(rep[x]) for x in e.vertices)
        if a != b:
            adjacency[a].add(b); adjacency[b].add(a)
    levels = {int(rep[i]):0 for i in seam}
    front = set(levels)
    for distance in range(1, rings+1):
        front = {n for v in front for n in adjacency[v] if n not in levels}
        levels.update({v:distance for v in front})
    band = sorted(i for r in levels for i in members[r])
    original = array(mesh.corner_normals, 'vector', 3).astype(np.float64)
    matrix = np.asarray(obj.matrix_world, dtype=np.float64)[:3,:3]
    local = array(mesh.vertices,'co',3).astype(np.float64)
    world = local @ matrix.T
    normals = unit(original @ np.linalg.inv(matrix))
    sums = np.zeros((count,3))
    for p in mesh.polygons:
        ids = list(p.vertices); xyz = world[ids]
        area = .5*np.linalg.norm(np.sum(np.cross(xyz, np.roll(xyz,-1,axis=0)),axis=0))
        for li in p.loop_indices:
            sums[mesh.loops[li].vertex_index] += normals[li]*area
    values = {r:unit(np.sum(sums[vs],axis=0)) for r,vs in members.items()}
    require(all(np.linalg.norm(v) > .99 for v in values.values()), 'Zero area-weighted normal')
    return {'obj':obj,'rep':rep,'members':members,'adjacency':adjacency,'levels':levels,
            'band':band,'original':original,'raw':raw_normals(mesh),'values':values,'matrix':matrix}


def finish_normals(target, official, handoff, params):
    ts,os = handoff['targetCanonicalSeam'],handoff['officialTopSeam']
    require(len(ts) == len(os) and len(set(ts)) == len(ts) and len(set(os)) == len(os), 'Invalid ordered seam')
    for a,b in zip(ts,os):
        require((target.matrix_world@target.data.vertices[a].co-official.matrix_world@official.data.vertices[b].co).length < 1e-7, 'Seam is not coincident')
    fields = [mesh_field(target,handoff['targetAliasPairs'],ts,params['rings']),
              mesh_field(official,handoff['officialBackMidlineAliases'],os,params['rings'])]
    require(not set(fields[1]['band']).intersection(handoff['fixedNativeBoundary']), 'Normal band reaches protected native boundary')
    fixed = [{},{}]; before=[]
    for a,b in zip(ts,os):
        ar,br = int(fields[0]['rep'][a]),int(fields[1]['rep'][b])
        an,bn = fields[0]['values'][ar],fields[1]['values'][br]
        before.append(float(np.degrees(np.arctan2(np.linalg.norm(np.cross(an,bn)),np.dot(an,bn)))))
        common = an+bn
        common = unit(common) if np.linalg.norm(common)>1e-10 else an
        fixed[0][ar] = common; fixed[1][br] = common
    report = {'beforePairAnglesDegrees':before,'objects':{}}
    for field,pins in zip(fields,fixed):
        values = field['values']; values.update(pins)
        for iteration in range(params['iterations']):
            updated = {}
            for v in field['levels']:
                if v in pins:
                    continue
                neighbors = np.sum([values[n] for n in sorted(field['adjacency'][v])],axis=0)
                mixed = (1-params['strength'])*values[v]+params['strength']*unit(neighbors)
                updated[v] = unit(mixed) if np.linalg.norm(mixed)>1e-10 else values[v]
            values.update(updated)
        obj = field['obj']; mesh = obj.data
        sharp_attr = mesh.attributes.get('sharp_edge')
        sharp_before = array(sharp_attr.data,'value',1,np.bool_).ravel() if sharp_attr else None
        lv = array(mesh.loops,'vertex_index',1,np.int32).ravel()
        mask = np.isin(lv,field['band'])
        submitted = np.zeros((len(lv),3)) if field['raw'] is None else field['original'].copy()
        for li in np.flatnonzero(mask):
            submitted[li] = unit(values[int(field['rep'][lv[li]])] @ field['matrix'])
        mesh.normals_split_custom_set(submitted.tolist())
        sharp_after = mesh.attributes.get('sharp_edge')
        if sharp_before is not None:
            sharp_after.data.foreach_set('value',sharp_before)
        elif sharp_after is not None:
            mesh.attributes.remove(sharp_after)
        # Blender's setter can re-encode untouched corners. Restore the exact input
        # short2 values outside the band; zero means original geometric normal.
        raw = raw_normals(mesh)
        raw[~mask] = field['raw'][~mask] if field['raw'] is not None else 0
        mesh.attributes['custom_normal'].data.foreach_set('value',raw.ravel())
        mesh.update()
        after = array(mesh.corner_normals,'vector',3)
        tolerance = 0.0 if field['raw'] is not None else 2*np.finfo(np.float32).eps
        require(float(np.max(np.abs(after[~mask]-field['original'][~mask]))) <= tolerance,
            f"Outside-band normal changed on {obj.name}: max {np.max(np.abs(after[~mask]-field['original'][~mask]))}, corners {np.count_nonzero(np.any(after[~mask]!=field['original'][~mask],axis=1))}")
        report['objects'][obj.name] = {'bandVertices':field['band'],
            'bandVertexCount':len(field['band']),'bandCornerCount':int(mask.sum()),
            'originalHadCustomNormals':field['raw'] is not None,
            'outsideNormalComponentTolerance':float(tolerance),
            'inputNormalDigest':hash_array(field['original'].astype(np.float32)),
            'outsideNormalMaxComponentChange':float(np.max(np.abs(after[~mask]-field['original'][~mask])))}
    return report


def main():
    job = read_job(); output = Path(job['outputBlend'])
    require(not output.exists(), 'Refusing to overwrite output')
    require(digest(job['inputBlend']) == job['inputSha256'], 'Input hash mismatch')
    require(Path(bpy.data.filepath).resolve() == Path(job['inputBlend']).resolve(), 'Wrong open scene')
    require(bpy.context.mode == 'OBJECT', 'Object mode required')
    handoff = json.loads(Path(job['inputHandoff']).read_text(encoding='utf-8'))
    require(handoff['currentCandidateSha256'] == job['inputSha256'], 'Handoff is not for this input')
    target,official,brow = [bpy.data.objects[job[k]] for k in ['targetObject','officialObject','browObject']]
    provenance = {o.name:{'groupNames':[g.name for g in o.vertex_groups],'weights':weights(o)} for o in [target,official,brow]}
    for obj in [target,brow]:
        group = obj.vertex_groups.get('cf_J_FaceBase') or obj.vertex_groups.new(name='cf_J_FaceBase')
        group.add(list(range(len(obj.data.vertices))),1.,'REPLACE')
    seam = handoff['officialTopSeam']
    for group in official.vertex_groups:
        group.remove(seam)
    base = official.vertex_groups.get('cf_J_FaceBase') or official.vertex_groups.new(name='cf_J_FaceBase')
    base.add(seam,1.,'REPLACE')
    result = finish_normals(target,official,handoff,job['normalTransition'])
    result.update(schema='kkchara.headmod.seam-finish-build.v20',status='BUILT_PENDING_FRESH_OPEN',
        inputBlend=job['inputBlend'],inputSha256=job['inputSha256'],outputBlend=str(output),
        normalParameters=job['normalTransition'],originalWeightProvenance=provenance,
        officialSeamCount=len(seam), sourceWeightsPreservedExceptFaceBase=True,
        standardGroupsPending=True,bindingPending=True,UV4Pending=True,joinedOrWelded=False)
    output.parent.mkdir(parents=True,exist_ok=True)
    bpy.context.view_layer.update()
    bpy.ops.wm.save_as_mainfile(filepath=str(output),check_existing=False)
    result['outputSha256'] = digest(output)
    Path(job['buildReport']).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ['originalWeightProvenance','objects','beforePairAnglesDegrees']},ensure_ascii=False))


if __name__ == '__main__':
    main()
