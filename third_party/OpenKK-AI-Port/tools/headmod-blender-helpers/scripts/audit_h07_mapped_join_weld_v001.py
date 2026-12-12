"""Reopen exact H07 output and compare mapped data against accepted H05."""
import bpy,json,sys,math
import numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import build_h04_seam_finish_v020 as b
import build_h07_mapped_join_weld_v001 as build
from build_h05_standard_uv_bind_v002 import evaluated_world
from audit_h05_standard_uv_bind_v002 import evaluated_keys


def world(coords,matrix):
    return coords.astype(float)@matrix[:3,:3].T+matrix[:3,3]


def main():
    job=build.read_job();report=json.loads(Path(job['buildReport']).read_text(encoding='utf-8'));h=json.loads(Path(job['inputHandoff']).read_text(encoding='utf-8'))
    b.require(Path(bpy.data.filepath).resolve()==Path(job['outputBlend']).resolve(),'Wrong fresh-open scene')
    b.require(b.digest(job['outputBlend'])==report['outputSha256'],'Output hash mismatch')
    b.require(b.digest(job['inputBlend'])==job['inputSha256'],'Accepted input changed')
    b.require(job['officialObject'] not in bpy.data.objects,'Separate official object remains')
    face=bpy.data.objects[job['targetObject']];after=build.capture(face);scene_after=b.snapshot()
    after_materials=[m.name for m in face.data.materials]
    ea=evaluated_keys([job['targetObject'],job['browObject']])
    rig=bpy.data.objects[job['officialRig']];pb=rig.pose.bones['cf_J_FaceBase'];mode=pb.rotation_mode;basis=pb.matrix_basis.copy()
    rest=evaluated_world(face);pb.rotation_mode='XYZ';pb.rotation_euler=(0,math.radians(10),0);bpy.context.view_layer.update()
    posed=evaluated_world(face);delta=np.asarray(rig.matrix_world@pb.matrix@rig.data.bones[pb.name].matrix_local.inverted()@rig.matrix_world.inverted())
    count=report['counts']['targetPreserved'];motion_error=float(np.max(np.linalg.norm(posed[:count]-world(rest[:count],delta),axis=1)))
    pb.rotation_mode=mode;pb.matrix_basis=basis;bpy.context.view_layer.update()
    b.require(motion_error<=job['worldTolerance'],'Merged target FaceBase response changed')
    bpy.ops.wm.open_mainfile(filepath=job['inputBlend'],load_ui=False,use_scripts=False)
    target=bpy.data.objects[job['targetObject']];official=bpy.data.objects[job['officialObject']]
    t,o=build.capture(target),build.capture(official);scene_before=b.snapshot();before_materials=[m.name for m in target.data.materials]
    eb=evaluated_keys([job['targetObject'],job['browObject']])
    tm=np.asarray(report['targetOldToNew']);om=np.asarray(report['officialOldToNew']);kt=report['preservedTargetOriginalIndices'];ko=report['appendedOfficialOriginalIndices'];split=report['targetOriginalLoopCount'];pf=report['targetOriginalPolygonCount']
    rtm,rom,rkt,rko=build.make_maps(t,o,h,job['worldTolerance'])
    b.require(np.array_equal(tm,rtm) and np.array_equal(om,rom) and kt==rkt and ko==rko,'Reported mapping differs from accepted handoff')
    b.require(set(scene_after)==set(scene_before)-{job['officialObject']},'Unexpected scene object changes')
    for name,item in scene_before.items():
        if name in [job['targetObject'],job['officialObject']]:continue
        b.require(item==scene_after[name],f'Companion/rig/brow changed: {name}')
    for field in ['parent','matrix','modifiers','dataName']:
        b.require(scene_after[job['targetObject']][field]==scene_before[job['targetObject']][field],f'Face {field} changed')
    b.require(after_materials==before_materials,'Target material slots changed')
    expected_faces=[tuple(int(tm[v]) for v in p) for p in t['faces']]+[tuple(int(om[v]) for v in p) for p in o['faces']]
    b.require(after['faces']==expected_faces,'Mapped polygon topology mismatch')
    b.require(len(after['coords'])==len(kt)+len(ko),'Unexpected vertices')
    b.require(np.array_equal(after['coords'][tm],t['coords']),'Target vertices changed')
    original_world=world(o['coords'],o['world']);actual_world=world(after['coords'][om],after['world'])
    official_world_error=float(np.max(np.linalg.norm(original_world-actual_world,axis=1)))
    native_error=float(np.max(np.linalg.norm(original_world[h['fixedNativeBoundary']]-actual_world[h['fixedNativeBoundary']],axis=1)))
    b.require(official_world_error<=job['worldTolerance'],'Official geometry drifted beyond coordinate conversion precision')
    b.require(list(after['keys'])==list(t['keys']) and after['keyMeta']==t['keyMeta'],'Target key metadata changed')
    for key,coords in t['keys'].items():
        b.require(np.array_equal(after['keys'][key][tm],coords),f'Mapped target key changed: {key}')
        b.require(np.array_equal(after['keys'][key][len(kt):],after['coords'][len(kt):]),f'Appended official points not static: {key}')
    expected_weights=[t['weights'][i] for i in kt]+[o['weights'][i] for i in ko]
    b.require(after['weights']==expected_weights,'Welded shared/native weight semantics changed')
    for u in ['map0','map1','map2','map3']:
        b.require(np.array_equal(after['UV'][u][:split],t['UV'][u]) and np.array_equal(after['UV'][u][split:],o['UV'][u]),f'Corner UV changed: {u}')
    skin=before_materials.index(job['skinMaterial'])
    b.require(np.array_equal(after['materialIds'][:pf],t['materialIds']) and np.all(after['materialIds'][pf:]==skin),'Official skin or original material assignment incorrect')
    usages=build.edge_usage(after['faces']);seam_edges=[tuple(e) for e in report['sharedSeamEdges']]
    b.require(len(seam_edges)==68,'Current case requires 68 seam edges')
    for edge in seam_edges:b.require(len(usages[edge])==2 and sum(i<pf for i in usages[edge])==1,f'Unclosed or nonmanifold seam {edge}')
    mid=[int(om[pair[0]]) for pair in h['officialBackMidlineAliases']]+[int(om[h['officialTopSeam'][0]])]
    for aa,cc in zip(mid,mid[1:]):b.require(len(usages[tuple(sorted((aa,cc)))])==2,'Back midline not welded')
    native_ring=[int(om[i]) for i in h['fixedNativeBoundary']]
    native_edges={tuple(sorted((aa,cc))) for aa,cc in zip(native_ring,native_ring[1:])}
    b.require(len(set(native_ring))==104 and all(len(usages[e])==1 for e in native_edges),'Native body attachment hole was incorrectly closed')
    seam=set(report['sharedSeamVertices']);preserve=~np.isin(tm[t['loopVertex']],list(seam))
    b.require(np.array_equal(after['normals'][:split][preserve],t['normals'][preserve]),'Outside target decoded normals changed')
    b.require(np.array_equal(after['raw'][:split][preserve],t['raw'][preserve]),'Outside target raw normal payload changed')
    normals_o=b.unit(o['normals'].astype(float)@np.linalg.inv(o['world'][:3,:3])@t['world'][:3,:3])
    expected_normals=np.concatenate([t['normals'],normals_o]);actual_normals=b.unit(after['normals'].astype(float))
    angles=np.degrees(np.arctan2(np.linalg.norm(np.cross(actual_normals,b.unit(expected_normals)),axis=1),np.sum(actual_normals*b.unit(expected_normals),axis=1)))
    b.require(float(angles.max())<=job['normalTransferToleranceDegrees'],'Normal transfer drift')
    # Each shared vertex carries one identity across both sets of polygons.
    wn=b.unit(after['normals'].astype(float)@np.linalg.inv(after['world'][:3,:3]));pair_angles=[]
    for v in seam:
        tn=wn[:split][after['loopVertex'][:split]==v];on=wn[split:][after['loopVertex'][split:]==v]
        cross=np.cross(tn[:,None,:],on[None,:,:]);dot=np.sum(tn[:,None,:]*on[None,:,:],axis=-1)
        pair_angles.append(float(np.degrees(np.arctan2(np.linalg.norm(cross,axis=-1),dot)).max()))
    b.require(max(pair_angles)<=job['normalTransferToleranceDegrees'],'Welded seam corner normals diverge')
    key_errors={name:{key:float(np.max(np.linalg.norm(ea[name][key][tm if name==job['targetObject'] else np.arange(len(eb[name][key]))]-eb[name][key],axis=1))) for key in eb[name]} for name in eb}
    max_key=max(v for row in key_errors.values() for v in row.values());b.require(max_key<=job['worldTolerance'],'Welded evaluated key differs')
    # Geometry is mapped without smoothing; check the small conversion cannot invert donor triangles.
    dots=[];areas=[]
    for p in o['faces']:
        old=original_world[list(p)];new=actual_world[list(p)]
        oc=np.cross(old[1]-old[0],old[2]-old[0]);nc=np.cross(new[1]-new[0],new[2]-new[0])
        dots.append(float(np.dot(b.unit(oc),b.unit(nc))));areas.append(float(np.linalg.norm(nc)/2))
    b.require(min(dots)>0.999 and min(areas)>1e-10,'Donor triangle inverted/degenerate')
    result={'schema':'kkchara.headmod.mapped-join-weld-audit.v1','status':'PASS_H07_MAPPED_JOIN_WELD_DATA_AND_BINDING',
        'candidate':job['outputBlend'],'candidateSha256':report['outputSha256'],'inputSha256':job['inputSha256'],
        'counts':report['counts'],'sharedSeamVertices':len(seam),'sharedSeamEdgesTwoIncidentFaces':len(seam_edges),
        'backMidlineEdgesWelded':len(mid)-1,'nativeAttachmentUniqueVertices':len(set(native_ring)),
        'nativeAttachmentMaximumWorldDrift':native_error,'officialGeometryMaximumWorldDrift':official_world_error,
        'targetAllOriginalKeyCoordinatesPreservedThroughMap':True,'targetKeyCount':len(t['keys'])-1,'browKeyCount':len(eb[job['browObject']])-1,
        'allEvaluatedKeyMaximumWorldError':max_key,'appendedOfficialVerticesStaticInEveryKey':len(ko),
        'targetOutsideSeamOriginalCornerNormalsAndRawPreserved':int(preserve.sum()),
        'normalTransferMaximumAngleDegrees':float(angles.max()),'weldedSeamMaximumCornerAngleDegrees':max(pair_angles),
        'fourUVCornerArraysPreserved':True,'sharedTargetAndNonseamOfficialWeightsCorrect':True,
        'officialTrianglesAssignedTargetSkin':len(o['faces']),'originalMaterialSlotsAndOtherFaceAssignmentsPreserved':True,
        'FaceBase10DegreeTargetMaximumErrorWorld':motion_error,'officialMinimumTriangleAreaWorld':min(areas),'officialMinimumTriangleNormalDot':min(dots),
        'browRigsAndSourceCompanionsUnchanged':True,'joinedOrWelded':True,'userVisualAcceptancePending':True,'runtimeTested':False}
    Path(job['freshOpenAudit']).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
