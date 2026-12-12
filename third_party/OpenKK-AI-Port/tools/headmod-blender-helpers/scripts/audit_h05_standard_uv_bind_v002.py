"""Fresh-open H05 check, including all 92 evaluated keys and FaceBase motion."""
import bpy,json,sys,math
import numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import build_h04_seam_finish_v020 as b
import build_h05_standard_uv_bind_v002 as build


def evaluated_keys(names):
    result={}
    for name in names:
        obj=bpy.data.objects[name];keys=obj.data.shape_keys.key_blocks
        b.require(all(k.value==0 for k in keys),'Saved expressions not neutral')
        result[name]={'Basis':build.evaluated_world(obj)}
        for key in list(keys)[1:]:
            key.value=1.
            result[name][key.name]=build.evaluated_world(obj)
            key.value=0.
    bpy.context.view_layer.update()
    return result


def uv_payload(names):
    return {name:{u.name:b.array(u.data,'uv',2).copy() for u in bpy.data.objects[name].data.uv_layers} for name in names}


def controller_check(job,handoff):
    face,brow,off=[bpy.data.objects[job[n]] for n in ['targetFaceObject','browObject','officialNeckObject']]
    rig=bpy.data.objects[job['officialRig']];bone=rig.pose.bones['cf_J_FaceBase']
    initial={o.name:build.evaluated_world(o) for o in [face,brow,off]}
    mode=bone.rotation_mode;original=bone.matrix_basis.copy();bone.rotation_mode='XYZ';bone.rotation_euler=(0.,math.radians(10),0.)
    bpy.context.view_layer.update()
    world_delta=np.asarray(rig.matrix_world @ bone.matrix @ rig.data.bones[bone.name].matrix_local.inverted() @ rig.matrix_world.inverted(),dtype=float)
    moved={o.name:build.evaluated_world(o) for o in [face,brow,off]}
    errors={o.name:float(np.max(np.linalg.norm(moved[o.name]-(initial[o.name]@world_delta[:3,:3].T+world_delta[:3,3]),axis=1))) for o in [face,brow]}
    gap=float(np.max(np.linalg.norm(moved[face.name][handoff['targetCanonicalSeam']]-moved[off.name][handoff['officialTopSeam']],axis=1)))
    bone.rotation_mode=mode;bone.matrix_basis=original;bpy.context.view_layer.update()
    b.require(max(errors.values())<=job['worldTolerance'] and gap<=job['worldTolerance'],'FaceBase motion/binding gap failed')
    return {'FaceBaseLocalYDegrees':10.,'targetExpectedRigidMotionMaximumErrorsWorld':errors,'posedSeamMaximumGapWorld':gap,'temporaryPoseSaved':False}


def main():
    job=build.read_job();report=json.loads(Path(job['buildReport']).read_text(encoding='utf-8'))
    h=json.loads(Path(job['inputHandoff']).read_text(encoding='utf-8'))
    b.require(Path(bpy.data.filepath).resolve()==Path(job['outputBlend']).resolve(),'Wrong fresh-open candidate')
    b.require(b.digest(job['outputBlend'])==report['outputSha256'],'Candidate hash mismatch')
    b.require(b.digest(job['inputBlend'])==job['inputSha256'],'Accepted input changed')
    names=[job[n] for n in ['targetFaceObject','browObject','officialNeckObject']]
    after=b.snapshot();ua=uv_payload(names);ea=evaluated_keys(names[:2])
    pose=controller_check(job,h)
    posed_rest={n:build.evaluated_world(bpy.data.objects[n]) for n in names}
    for n in names:
        obj=bpy.data.objects[n]
        mods=[m for m in obj.modifiers if m.type=='ARMATURE']
        b.require(obj.parent and obj.parent.name==job['officialRig'],'Parent not official Armature')
        b.require(len(mods)==1 and mods[0].object==obj.parent and mods[0].name=='Armature' and mods[0].show_render and mods[0].show_viewport,'Invalid single official binding')
        b.require([u.name for u in obj.data.uv_layers]==job['uvLayerNames'],'UV layer order mismatch')
        b.require(obj.data.uv_layers.active.name=='map0' and obj.data.uv_layers['map0'].active_render,'Wrong active UV')
        b.require(all(len(u.data)==len(obj.data.loops) for u in obj.data.uv_layers),'UV loop count mismatch')
    bpy.ops.wm.open_mainfile(filepath=job['inputBlend'],load_ui=False,use_scripts=False)
    before=b.snapshot();ub=uv_payload(names);eb=evaluated_keys(names[:2])
    b.require(before.keys()==after.keys(),'Object set changed')
    changed=[]
    for name,old in before.items():
        for field,value in old.items():
            if value!=after[name][field]:
                allowed=(name in names and field in ['dataName','UV','weights','groupNames']) or (name in names[:2] and field in ['parent','matrix','modifiers'])
                b.require(allowed,f'Unexpected {name}.{field} change');changed.append([name,field])
    expected_names=['Neck','Head','l','r','cf_J_FaceBase'];counts={}
    for n in names[:2]:
        obj=bpy.data.objects[n];expected,fallback=build.source_groups(obj,job['targetGroupRecipe'])
        b.require(after[n]['groupNames']==expected_names,'Target standard group order differs')
        b.require(after[n]['weights']==expected,'Standard target weight semantics differ')
        b.require(all(np.array_equal(ua[n][u],ub[n][job['targetSourceUV']]) for u in job['uvLayerNames']),'Original target UV not copied exactly')
        counts[n]={'counts':{g:sum(g in row for row in expected) for g in expected_names},'headFallbackVertices':len(fallback)}
    off=names[2]
    official_expected=[{n:v for n,v in row.items() if not n.startswith('H04_')} for row in before[off]['weights']]
    b.require(official_expected==after[off]['weights'],'Official native weights changed')
    b.require(after[off]['groupNames']==[n for n in before[off]['groupNames'] if not n.startswith('H04_')],'Official native groups changed')
    for u in ['map1','map2','map3']:
        b.require(np.array_equal(ua[off][u],ub[off][u]),'Official original UV123 changed')
    old=ub[off]['map0'].astype(float);lo=np.min(old,axis=0);hi=np.max(old,axis=0)
    tl=np.array(job['officialMap0TargetBounds']['minimum']);th=np.array(job['officialMap0TargetBounds']['maximum'])
    expected_uv=tl+(old-lo)/(hi-lo)*(th-tl)
    uv_error=float(np.max(np.abs(ua[off]['map0']-expected_uv)))
    b.require(uv_error<=job['uvTolerance'],'Official map0 remap mismatch')
    expression_errors={n:{key:float(np.max(np.linalg.norm(ea[n][key]-eb[n][key],axis=1))) for key in ea[n]} for n in names[:2]}
    max_expression=max(v for items in expression_errors.values() for v in items.values())
    b.require(max_expression<=job['worldTolerance'],'Evaluated expressions moved after binding')
    t=posed_rest[names[0]];o=posed_rest[off]
    gap=float(np.max(np.linalg.norm(t[h['targetCanonicalSeam']]-o[h['officialTopSeam']],axis=1)))
    native=build.evaluated_world(bpy.data.objects[off])[h['fixedNativeBoundary']]
    native_error=float(np.max(np.linalg.norm(o[h['fixedNativeBoundary']]-native,axis=1)))
    b.require(gap<=job['worldTolerance'] and native_error<=job['worldTolerance'],'Seam/native attachment changed')
    result={'schema':'kkchara.headmod.standard-uv-bind-audit.v2','status':'PASS_H05_STANDARD_GROUPS_UV4_OFFICIAL_BINDING',
        'candidate':job['outputBlend'],'candidateSha256':report['outputSha256'],'inputSha256':job['inputSha256'],
        'geometryAllLocalKeysNormalsRawMaterialsAndCompanionsPreserved':True,'expectedChangedFields':changed,
        'standardGroups':counts,'UVLayers':job['uvLayerNames'],'targetUVOriginalCopiesExact':True,'officialOriginalUV123Unchanged':True,
        'officialMap0MaximumArithmeticError':uv_error,'officialMap0Bounds':job['officialMap0TargetBounds'],
        'officialNativeWeightAssignmentsUnchanged':True,'allGameExpressionKeys':sum(len(ea[n])-1 for n in names[:2]),
        'allGameExpressionEvaluatedMaxWorldError':max_expression,'expressionErrorsWorld':expression_errors,
        'officialBindingPoseCheck':pose,'neutralSeamMaximumGapWorld':gap,'nativeAttachmentMaximumDriftWorld':native_error,
        'sourceRigCompanionsUnchanged':True,'packedSourceImages':sum(bool(i.packed_file) for i in bpy.data.images if i.source=='FILE'),
        'joinedOrWelded':False,'finalMaterialsUnified':False,'userVisualAcceptancePending':True,'runtimeTested':False}
    Path(job['freshOpenAudit']).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ['expressionErrorsWorld','expectedChangedFields']},ensure_ascii=False))


if __name__=='__main__':main()
