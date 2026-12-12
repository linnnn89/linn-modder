"""Fresh-open source preservation, donor rigidity, binding and complete coverage audit."""
import bpy,json,sys
import numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import build_h04_seam_finish_v020 as b
import build_h11_official_pupil_fit_v001 as build
from audit_h09_component_material_parts_v001 import freeze,materials,images
from audit_h05_standard_uv_bind_v002 import evaluated_keys
from build_h05_standard_uv_bind_v002 import evaluated_world
from build_h07_mapped_join_weld_v001 import edge_usage
import h11_surface_sampling_v001 as surface

def main():
 j=build.read_job();r=json.loads(Path(j['buildReport']).read_text(encoding='utf-8'));h=json.loads(Path(j['inputHandoff']).read_text(encoding='utf-8'));b.require(not Path(j['freshOpenAudit']).exists(),'Audit output exists')
 bpy.ops.wm.open_mainfile(filepath=j['inputBlend'],use_scripts=False,load_ui=False);b.require(b.digest(j['inputBlend'])==j['inputSha256'],'Input changed');src=freeze(bpy.data.objects[j['faceObject']]);before=b.snapshot();sm=materials();si=images();orphan={i.name for i in bpy.data.images if i.users==0};source_eval=evaluated_keys([j['faceObject']])[j['faceObject']];donors={}
 rig=bpy.data.objects[j['rigObject']]
 for spec in j['pupils']:
  prior=set(bpy.data.objects);bpy.ops.import_scene.fbx(filepath=spec['fbx'],use_anim=False,use_custom_normals=True);added=set(bpy.data.objects)-prior;ob=next(o for o in added if o.type=='MESH');arm=ob.parent;arm.scale=(1,1,1);bpy.context.view_layer.update();d=freeze(ob);bn=arm.data.bones[spec['bone']];d['boneWorld']=np.asarray(arm.matrix_world@bn.matrix_local);d['boneParent']=bn.parent.name;donors[spec['object']]=d
  for o in added:bpy.data.objects.remove(o,do_unlink=True)
 bpy.ops.wm.open_mainfile(filepath=j['outputBlend'],use_scripts=False,load_ui=False);b.require(b.digest(j['outputBlend'])==r['outputSha256'],'Output changed');after=b.snapshot();am=materials();ai=images();rig=bpy.data.objects[j['rigObject']];ref=bpy.data.objects[j['sourceIrisReference']]
 b.require(ref.hide_get() and ref.hide_render,'Original iris reference is not hidden');b.require(set(after)==set(before)|{j['sourceIrisReference']}|{p['object'] for p in j['pupils']},'Unexpected object set')
 for name,snap in before.items():
  if name in [j['faceObject'],j['rigObject']]:continue
  b.require(after[name]==snap,f'Protected scene object changed: {name}')
 for name,mat in sm.items():b.require(name in am and am[name]==mat,f'Original material changed/lost: {name}')
 for name,img in si.items():
  if name not in ai:b.require(name in orphan,'Referenced source image lost')
  else:b.require(ai[name]==img,'Original image changed')
 full={k:[] for k in ['sourceVertices','sourcePolygons','sourceCorners']};parts={};max_eval=0.
 ref.hide_set(False);ev=evaluated_keys([j['faceObject'],j['sourceIrisReference']]);ref.hide_set(True)
 for name,rec in r['sourceParts'].items():
  ob=bpy.data.objects[name];t=freeze(ob);v=rec['sourceVertices'];p=rec['sourcePolygons'];l=rec['sourceCorners']
  for k in full:full[k]+=rec[k]
  b.require(np.array_equal(t['coords'],src['coords'][v]),'Source Basis changed');b.require(t['keyMeta']==src['keyMeta'],'Source keys metadata changed');b.require(t['weights']==[src['weights'][i] for i in v],'Source weights changed')
  for k,co in t['keys'].items():
   b.require(np.array_equal(co,src['keys'][k][v]),f'Source key changed: {name} {k}');max_eval=max(max_eval,float(np.max(np.linalg.norm(ev[name][k]-source_eval[k][v],axis=1))))
  b.require(all(tuple(v[i] for i in poly)==src['faces'][pi] for poly,pi in zip(t['faces'],p)),'Source topology changed')
  b.require(np.array_equal(t['normals'],src['normals'][l]) and np.array_equal(t['raw'],src['raw'][l]),'Source custom normals changed')
  b.require(list(t['UV'])==list(src['UV']) and all(np.array_equal(x,src['UV'][n][l]) for n,x in t['UV'].items()),'Source UV changed')
  b.require([t['materials'][i] for i in t['materialIds']]==[src['materials'][src['materialIds'][i]] for i in p],'Source assigned material changed')
  for field in ['parent','matrix','modifiers']:b.require(after[name][field]==before[j['faceObject']][field],'Source binding/transform changed')
  parts[name]={'vertices':len(v),'polygons':len(p),'keysIncludingBasis':len(t['keys']),'UV':list(t['UV']),'materials':t['materials'],'storedDataPreservedExactly':True}
 for k,n in [('sourceVertices',len(src['coords'])),('sourcePolygons',len(src['faces'])),('sourceCorners',len(src['normals']))]:b.require(sorted(full[k])==list(range(n)),'Source coverage not exact once')
 b.require(max_eval<j['worldTolerance'],'Original evaluated expression changed')
 bnerr=max(float(np.max(np.abs(np.asarray(rig.matrix_world@rig.data.bones[n].matrix_local)-np.asarray(M)))) for n,M in r['originalBoneWorldMatrices'].items());b.require(bnerr<j['worldTolerance'],'Original bone rest matrix changed')
 expected_added={i['bone'] for i in r['imports'] if i['boneAdded']};b.require(set(rig.data.bones.keys())==set(r['originalBoneWorldMatrices'])|expected_added,'Unexpected bones added')
 for n in r['originalBoneWorldMatrices']:
  b.require(np.max(np.abs(np.asarray(rig.pose.bones[n].matrix_basis)-np.eye(4)))<1e-6,'Original bone pose not neutral')
 pupil_checks={}
 for spec,item in zip(j['pupils'],r['imports']):
  ob=bpy.data.objects[spec['object']];t=freeze(ob);d=donors[spec['object']];M=np.asarray(item['rigidWorldMatrix']);dw=build.world(d['coords'],d['world']);aw=build.world(t['coords'],t['world']);expected=build.world(dw,M);err=float(np.max(np.linalg.norm(aw-expected,axis=1)));b.require(err<j['worldTolerance'],'Official pupil fit differs from recorded rigid transform')
  dist0=np.linalg.norm(dw[:,None]-dw[None,:],axis=2);dist1=np.linalg.norm(aw[:,None]-aw[None,:],axis=2);dist_error=float(np.max(np.abs(dist1-dist0)));b.require(dist_error<j['worldTolerance'],'Official pupil shape or scale changed')
  b.require(t['faces']==d['faces'] and t['weights']==d['weights'] and t['groupNames']==d['groupNames'] and not t['keys'],'Official topology/weights/keys changed')
  b.require(list(t['UV'])==list(d['UV']) and all(np.array_equal(t['UV'][n],arr) for n,arr in d['UV'].items()),'Official UV changed')
  # Applying transforms re-encodes normals on these new carriers. Use the existing
  # H11 transform-audit tolerance (0.001 vector length); original Face stays exact.
  nd=b.unit(d['normals'].astype(float)@np.linalg.inv(d['world'][:3,:3]))@M[:3,:3].T;na=b.unit(t['normals'].astype(float)@np.linalg.inv(t['world'][:3,:3]));ne=float(np.max(np.linalg.norm(nd-na,axis=1)));b.require(ne<j.get('pupilNormalTolerance',.001),f'Official pupil transformed normal error: {ob.name} max={ne}')
  b.require(ob.location.length<1e-6 and max(abs(v) for v in ob.rotation_euler)<1e-6 and max(abs(v-1) for v in ob.scale)<1e-6,'Pupil transforms not applied');b.require(ob.parent==rig and sum(m.type=='ARMATURE' and m.object==rig for m in ob.modifiers)==1,'Pupil is not bound to official rig')
  bn=spec['bone'];be=float(np.max(np.abs(np.asarray(rig.matrix_world@rig.data.bones[bn].matrix_local)-d['boneWorld'])));b.require(be<j['worldTolerance'] and rig.data.bones[bn].parent.name==d['boneParent'],f'Added pupil bone differs from donor: {bn} error={be} parent={rig.data.bones[bn].parent.name} expectedParent={d["boneParent"]}')
  neutral=evaluated_world(ob);orig=rig.pose.bones[bn].matrix_basis.copy();rig.pose.bones[bn].location.x=.001;changed=evaluated_world(ob);moves=np.linalg.norm(changed-neutral,axis=1);b.require(moves.min()>.00099 and moves.max()<.00101,'Pupil bone response incorrect');rig.pose.bones[bn].matrix_basis=orig;restored=evaluated_world(ob);b.require(np.max(np.abs(neutral-restored))<1e-8,'Pupil pose did not restore')
  b.require(np.max(np.linalg.norm(neutral-aw,axis=1))<j['worldTolerance'],'Rebinding deformed pupil in neutral')
  pupil_checks[ob.name]={'vertices':len(t['coords']),'polygons':len(t['faces']),'UV':list(t['UV']),'keys':0,'rigidFitMaximumWorldError':err,'allPairDistancesMaximumError':dist_error,'normalMaximumWorldVectorError':ne,'bone':bn,'donorBoneMaximumWorldMatrixError':be,'boneTestMovementMin':float(moves.min()),'boneTestMovementMax':float(moves.max()),'testPoseSaved':False,'transformsApplied':True}
 face=bpy.data.objects[j['faceObject']];t=freeze(face);vm={v:i for i,v in enumerate(r['sourceParts'][face.name]['sourceVertices'])};uses=edge_usage(t['faces']);b.require(all(len(uses[tuple(sorted(vm[v] for v in e))])==2 for e in h['sharedSeamEdges']),'Original neck seam altered');ring=[vm[v] for v in h['nativeBoundaryMapped']];b.require(all(len(uses[tuple(sorted(e))])==1 for e in zip(ring,ring[1:])),'Body attachment altered')
 coverage={}
 for spec in j['pupils']:
  ob=bpy.data.objects[spec['object']];prep=surface.prepare(face,spec['side'],resolution=j.get('auditGridResolution',180));coverage[spec['side']]=surface.evaluate(evaluated_world(ob),[tuple(p.vertices) for p in ob.data.polygons],prep,True)
 bad=sum(v['carrierBehindWhite']+v['carrierInFrontOfSkin']+v['carrierOutsideWhiteUnoccluded'] for eye in coverage.values() for v in eye.values());bounded=all(v['carrierProjectionInsideSampleBounds'] for eye in coverage.values() for v in eye.values())
 result={'schema':'kkchara.headmod.official-pupil-fit-audit.v1','status':'PASS_H11_DATA_BINDING_AND_SAMPLED_LAYER_ORDER' if bad==0 and bounded else 'PASS_H11_DATA_BINDING_PENDING_FIT_CORRECTION','candidate':j['outputBlend'],'candidateSha256':r['outputSha256'],'parts':parts,'originalExpressionEvaluatedMaximumWorldError':max_eval,'originalBones':len(r['originalBoneWorldMatrices']),'originalBoneMaximumWorldMatrixError':bnerr,'addedBones':sorted(expected_added),'pupils':pupil_checks,'coverage':coverage,'sampledWrongLayerOrProtrusion':bad,'wholeCarrierInsideSamplingBounds':bounded,'sharedSeamEdgesPreserved':len(h['sharedSeamEdges']),'nativeAttachmentVerticesPreserved':len(set(ring)),'sourceReferenceHidden':True,'originalMaterialAndReferencedImagesPreserved':True,'userVisualAcceptancePending':True,'guiPointerPickingTested':False,'runtimeTested':False,'newPupilExpressionsTested':False}
 Path(j['freshOpenAudit']).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
