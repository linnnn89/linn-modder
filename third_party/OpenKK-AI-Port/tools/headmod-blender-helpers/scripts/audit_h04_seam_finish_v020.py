"""Fresh-open, changed-scope verification for the H04 V020 finish job."""
import bpy, json, sys
import numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import build_h04_seam_finish_v020 as b


def normal_state(name):
    obj=bpy.data.objects[name]; m=obj.data
    matrix=np.asarray(obj.matrix_world,dtype=np.float64)[:3,:3]
    return {'corners':b.array(m.corner_normals,'vector',3), 'raw':b.raw_normals(m),
            'lv':b.array(m.loops,'vertex_index',1,np.int32).ravel(),
            'world':b.unit(b.array(m.corner_normals,'vector',3).astype(float) @ np.linalg.inv(matrix)),
            'vertices':np.asarray([list(obj.matrix_world@v.co) for v in m.vertices])}


def main():
    job=b.read_job(); report=json.loads(Path(job['buildReport']).read_text(encoding='utf-8'))
    handoff=json.loads(Path(job['inputHandoff']).read_text(encoding='utf-8'))
    b.require(b.digest(job['outputBlend'])==report['outputSha256'],'Candidate changed after build')
    b.require(b.digest(job['inputBlend'])==job['inputSha256'],'Accepted input changed')
    b.require(Path(bpy.data.filepath).resolve()==Path(job['outputBlend']).resolve(),'Wrong candidate open')
    names=[job[k] for k in ['targetObject','officialObject','browObject']]
    after=b.snapshot(); normals_after={name:normal_state(name) for name in names[:2]}
    packed=sum(bool(i.packed_file) for i in bpy.data.images if i.source=='FILE')
    collection_count=len(bpy.data.collections)
    bpy.ops.wm.open_mainfile(filepath=job['inputBlend'],load_ui=False,use_scripts=False)
    before=b.snapshot(); normals_before={name:normal_state(name) for name in names[:2]}
    b.require(before.keys()==after.keys(),'Scene object set changed')
    changes=[]
    for name,item in before.items():
        for field,value in item.items():
            if value!=after[name][field]:
                changes.append([name,field])
                allowed=(name in names and field in ['groupNames','weights']) or (name in names[:2] and field in ['normals','normalRaw'])
                b.require(allowed,f'Unexpected changed field {name}.{field}')
    for name in [names[0],names[2]]:
        b.require(after[name]['groupNames']==before[name]['groupNames']+['cf_J_FaceBase'],'Target auxiliary/source groups not retained')
        for old,new in zip(before[name]['weights'],after[name]['weights']):
            expected=dict(old);expected['cf_J_FaceBase']=1.
            b.require(expected==new,f'Unexpected source weight change {name}')
    off=names[1]; seam=set(handoff['officialTopSeam'])
    b.require(after[off]['groupNames']==before[off]['groupNames']+['cf_J_FaceBase'],'Official group set changed')
    for i,(old,new) in enumerate(zip(before[off]['weights'],after[off]['weights'])):
        b.require(new==({'cf_J_FaceBase':1.} if i in seam else old),f'Official weight mismatch {i}')
    nresults={}
    for name in names[:2]:
        old,new=normals_before[name],normals_after[name]
        mask=np.isin(new['lv'],report['objects'][name]['bandVertices'])
        diff=float(np.max(np.abs(old['corners'][~mask]-new['corners'][~mask])))
        tolerance=0. if old['raw'] is not None else 2*np.finfo(np.float32).eps
        b.require(diff<=tolerance,f'Outside normal change {name}: {diff}')
        expected_raw=old['raw'][~mask] if old['raw'] is not None else np.zeros_like(new['raw'][~mask])
        b.require(np.array_equal(new['raw'][~mask],expected_raw),'Outside raw payload changed')
        nresults[name]={'bandVertices':int(len(report['objects'][name]['bandVertices'])),
            'bandCorners':int(mask.sum()),'outsideCorners':int((~mask).sum()),
            'outsideMaximumNormalComponentChange':diff,'outsideRawPayloadChanges':0}
    # Measure every incident corner, not just a smoothed vertex average that could hide a split.
    pairs=[]; gaps=[]
    alias_map={a:[a,c] for a,c in handoff['targetAliasPairs']}
    t,o=normals_after[names[0]],normals_after[names[1]]
    for ti,oi in zip(handoff['targetCanonicalSeam'],handoff['officialTopSeam']):
        tn=t['world'][np.isin(t['lv'],alias_map.get(ti,[ti]))]; on=o['world'][o['lv']==oi]
        a=tn[:,None,:];c=on[None,:,:]
        angle=np.degrees(np.arctan2(np.linalg.norm(np.cross(a,c),axis=-1),np.sum(a*c,axis=-1)))
        pairs.append({'target':ti,'official':oi,'maximumIncidentCornerAngleDegrees':float(angle.max())})
        gaps.append(float(np.linalg.norm(t['vertices'][ti]-o['vertices'][oi])))
    maximum=max(x['maximumIncidentCornerAngleDegrees'] for x in pairs)
    b.require(maximum<=job['normalPairToleranceDegrees'],f'Seam normal mismatch {maximum}')
    b.require(max(gaps)<1e-7,'Seam opened')
    native=handoff['fixedNativeBoundary']
    b.require(np.array_equal(o['vertices'][native],normals_before[names[1]]['vertices'][native]),'Native boundary moved')
    result={'schema':'kkchara.headmod.seam-finish-audit.v20','status':'PASS_H04_SEAM_WEIGHTS_AND_NARROW_NORMALS',
        'candidate':job['outputBlend'],'candidateSha256':report['outputSha256'],
        'inputSha256':job['inputSha256'],'expectedChangedFields':changes,
        'meshGeometryUVKeysMaterialsRigsParentsModifiersUnchanged':True,
        'allGameExpressionKeysPreserved':sum(len(after[n]['keys'])-1 for n in [names[0],names[2]]),
        'gameExpressionValuesZero':all(k['value']==0 for n in [names[0],names[2]] for k in after[n]['keys'].values()),
        'officialExclusiveFaceBaseSeamVertices':len(seam),'officialOtherVertexWeightsUnchanged':len(after[off]['weights'])-len(seam),
        'targetAllFaceBaseOne':len(after[names[0]]['weights']),'browAllFaceBaseOne':len(after[names[2]]['weights']),
        'sourceAuxiliaryGroupsAndWeightsPreserved':True,'normalBand':nresults,
        'seamMaximumIncidentCornerAngleDegrees':maximum,'seamMaximumGapWorld':max(gaps),
        'seamPairs':pairs,'nativeBoundaryVerticesUnmoved':len(native),'packedSourceImages':packed,
        'customCollections':collection_count,'joinedOrWelded':False,
        'standardGroupsPending':True,'bindingPending':True,'UV4Pending':True,'userVisualAcceptancePending':True}
    b.require(result['allGameExpressionKeysPreserved']==92 and result['gameExpressionValuesZero'],'Game key invariant failed')
    Path(job['freshOpenAudit']).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ['seamPairs','expectedChangedFields']},ensure_ascii=False))


if __name__=='__main__':
    main()
