"""Independent H10 provenance, state-transition, backing and occlusion audit."""
import bpy,json,sys
import numpy as np
from pathlib import Path
from mathutils import Vector
from mathutils.bvhtree import BVHTree
sys.path.insert(0,str(Path(__file__).parent))
import build_h04_seam_finish_v020 as b
import build_h10_conforming_special_v001 as build
from build_h07_mapped_join_weld_v001 import edge_usage
from audit_h09_component_material_parts_v001 import freeze,materials,images,evaluated_synced
from audit_h05_standard_uv_bind_v002 import evaluated_keys
from build_h05_standard_uv_bind_v002 import evaluated_world

def world(co,M):return co.astype(float)@M[:3,:3].T+M[:3,3]

def main():
 j=build.read_job();r=json.loads(Path(j['buildReport']).read_text(encoding='utf-8'));h=json.loads(Path(j['inputHandoff']).read_text(encoding='utf-8'));kn=j['specialKey'];names=[j['faceObject']]+j['normalEyeObjects']
 b.require(not Path(j['freshOpenAudit']).exists(),'Audit output exists')
 bpy.ops.wm.open_mainfile(filepath=j['inputBlend'],load_ui=False,use_scripts=False)
 before=b.snapshot();source={n:freeze(bpy.data.objects[n]) for n in names};sm=materials();si=images();orphan_images={i.name for i in bpy.data.images if i.users==0};eb=evaluated_synced(names,list(source[j['faceObject']]['keys']));brow_before=evaluated_keys([j['browObject']])[j['browObject']]
 bpy.ops.wm.open_mainfile(filepath=j['preJoinBlend'],load_ui=False,use_scripts=False)
 b.require(b.digest(j['preJoinBlend'])==r['preJoinSha256'],'PreJoin changed')
 f=bpy.data.objects[j['foundationObject']];pre=freeze(f);b.require(not pre['keys'],'Construction foundation must have no keys')
 b.require(len(f.modifiers)==1 and f.modifiers[0].type=='DATA_TRANSFER','Expected one live data transfer')
 dt=f.modifiers[0];b.require(dt.object.name==j['faceObject'] and dt.data_types_loops=={'CUSTOM_NORMAL','UV'} and dt.data_types_polys=={'SMOOTH'} and dt.mix_factor==1.,'Wrong live transfer fields/source')
 b.require(list(pre['UV'])==['map0','map1','map2','map3'],'PreJoin UV4 missing')
 b.require(np.array_equal(pre['coords'],np.asarray(r['foundationWorkingCoordinates'],dtype=np.float32)),'PreJoin/Joined working cover geometry mismatch')
 prepared={n:freeze(bpy.data.objects[n]) for n in names};expected_objects=set(before)|{j['foundationObject']};b.require(set(b.snapshot())==expected_objects,'Unexpected PreJoin object set')
 face0=source[j['faceObject']];face1=prepared[j['faceObject']];M=face0['world'];hide=np.asarray(j['hideWorldOffset']);local_hide=np.linalg.inv(M[:3,:3])@hide
 allowed=set(j.get('faceEyeOverlayVertices',[]))
 for spec in j['eyePatches']:allowed.update(spec['vertices'] if j.get('foundationSurfaceMode')=='BOUNDARY_MVC_DEPTH' else spec['inner'])
 outside=[v for v in range(len(face0['coords'])) if v not in allowed]
 b.require(np.array_equal(face0['keys'][kn][outside],face1['keys'][kn][outside]),'f21 changed outside eye construction scope')
 for spec,center in zip(j['eyePatches'],r['collapseCentersLocal']):
  inner=spec['inner'];outer=spec['outer'];expected=np.asarray(center)+j['collapseScale']*(face0['coords'][inner]-np.asarray(center))
  ew=world(expected,M);aw=world(face1['keys'][kn][inner],M)
  b.require(np.max(np.abs(ew[:,[0,2]]-aw[:,[0,2]]))<j['worldTolerance'],'Eye collapse X/Z incorrect')
  b.require(np.array_equal(face0['coords'][outer],face1['keys'][kn][outer]),'Eye outer anchors moved')
 overlay=j.get('faceEyeOverlayVertices',[])
 b.require(np.array_equal(face1['keys'][kn][overlay],face0['coords'][overlay]+local_hide.astype(np.float32)),'Eye overlay f21 hide differs')
 for n in names:
  aa=prepared[n];bb=source[n]
  for key in bb['keys']:
   if key!=kn:b.require(np.array_equal(aa['keys'][key],bb['keys'][key]),f'PreJoin ordinary key changed: {n} {key}')
  b.require(aa['faces']==bb['faces'] and aa['weights']==bb['weights'] and np.array_equal(aa['normals'],bb['normals']),'PreJoin original geometry data changed')
  for un in bb['UV']:b.require(np.array_equal(aa['UV'][un],bb['UV'][un]),'PreJoin original UV changed')
  if n!=j['faceObject']:
   d=np.linalg.inv(bb['world'][:3,:3])@hide
   expected=bb['coords']+d.astype(np.float32)
   if n in j.get('normalEyeLateralHide',{}):
    rule=j['normalEyeLateralHide'][n];ew=world(expected,bb['world']);x=ew[:,0];mask=np.abs(x)>rule['threshold'];ew[mask,0]=np.sign(x[mask])*(rule['threshold']+(np.abs(x[mask])-rule['threshold'])*rule['excessScale'])
    expected[mask]=((ew[mask]-bb['world'][:3,3])@np.linalg.inv(bb['world'][:3,:3]).T).astype(np.float32)
   b.require(np.array_equal(aa['keys'][kn],expected),f'Normal eye hide incorrect: {n}')
 bpy.ops.wm.open_mainfile(filepath=j['outputBlend'],load_ui=False,use_scripts=False)
 b.require(b.digest(j['outputBlend'])==r['outputSha256'],'Joined changed')
 obj=bpy.data.objects[j['faceObject']];a=freeze(obj);after=b.snapshot();am=materials();ai=images()
 b.require(set(after)==set(before)-set(j['normalEyeObjects']),'Unexpected Joined scene objects')
 b.require(all(m.type!='DATA_TRANSFER' for m in obj.modifiers),'Joined has live/self data transfer')
 for n,item in before.items():
  if n in names:continue
  b.require(after[n]==item,f'Protected mouth/brow/rig/effect/companion changed: {n}')
 for n,data in sm.items():
  if n in am:b.require(am[n]==data,f'Original shader changed: {n}')
 for n,data in si.items():
  if n not in ai:b.require(n in orphan_images,f'Referenced source image lost: {n}')
  else:b.require(ai[n]==data,f'Original image changed: {n}')
 for field in ['parent','matrix','modifiers']:b.require(after[j['faceObject']][field]==before[j['faceObject']][field],'Joined binding or transform changed')
 b.require(list(a['keys'])==list(face0['keys']) and a['keyMeta']==face0['keyMeta'],'Joined key metadata differs')
 b.require(list(a['UV'])==list(face0['UV']) and all(k.value==0 for k in obj.data.shape_keys.key_blocks),'Joined UV layout or neutral state differs')
 for block in r['joinedSources'][:-1]:
  n=block['object'];s=source[n];prep=prepared[n];vs=slice(block['vertexStart'],block['vertexStart']+block['vertexCount']);ps=slice(block['polygonStart'],block['polygonStart']+block['polygonCount']);ls=slice(block['cornerStart'],block['cornerStart']+block['cornerCount'])
  b.require(np.array_equal(a['coords'][vs],s['coords']),'Joined original Basis changed')
  b.require(a['faces'][ps]==[tuple(block['vertexStart']+v for v in p) for p in s['faces']],'Joined topology/source mapping differs')
  b.require(a['weights'][vs]==s['weights'],'Joined weights differ')
  for key in s['keys']:b.require(np.array_equal(a['keys'][key][vs],prep['keys'][key]),f'Joined source key differs: {n} {key}')
  for un in s['UV']:b.require(np.array_equal(a['UV'][un][ls],s['UV'][un]),f'Joined source UV differs: {n} {un}')
  b.require(np.array_equal(a['normals'][ls],s['normals']) and np.array_equal(a['raw'][ls],s['raw']),'Original normals/raw changed')
  actual_materials=[a['materials'][i] for i in a['materialIds'][ps]];expected_materials=[s['materials'][i] for i in s['materialIds']];b.require(actual_materials==expected_materials,'Original material assignment changed')
 foundation=r['joinedSources'][-1];start=foundation['vertexStart'];work=np.asarray(r['foundationWorkingCoordinates'],dtype=np.float32)
 b.require(len(a['coords'])==start+len(work),'Unexpected new geometry')
 b.require(np.array_equal(a['keys'][kn][start:],work) and np.array_equal(a['coords'][start:],work+local_hide.astype(np.float32)),'Special cover 0/1 placement incorrect')
 for key in a['keys']:
  if key!=kn:b.require(np.array_equal(a['keys'][key][start:],a['coords'][start:]),'Special cover not hidden in ordinary key')
 b.require(all(a['materials'][i]==j['specialMaterial'] for i in a['materialIds'][foundation['polygonStart']:]),'Special material assignment incorrect')
 uses=edge_usage(a['faces'])
 for edge in h['sharedSeamEdges']:b.require(len(uses[tuple(sorted(edge))])==2,'Head/neck seam altered')
 ring=h['nativeBoundaryMapped'];b.require(all(len(uses[tuple(sorted((x,y)))])==1 for x,y in zip(ring,ring[1:])),'Body attachment altered')
 ewblock=next(x for x in r['joinedSources'] if x['object']=='EyeWhite');front=np.asarray(h['eyeWhiteFrontVertices'])+ewblock['vertexStart'];back=np.asarray(h['eyeWhiteBackingVertices'])+ewblock['vertexStart'];back_error=0.
 for key,coords in a['keys'].items():
  delta=(coords[back].astype(float)-coords[front].astype(float))@M[:3,:3].T;back_error=max(back_error,float(np.max(np.linalg.norm(delta-np.asarray(h['backingWorldOffset']),axis=1))))
 b.require(back_error<j['worldTolerance'],'Sclera/backing relationship changed')
 ea=evaluated_keys([j['faceObject']])[j['faceObject']];max_eval=0.
 for block in r['joinedSources'][:-1]:
  n=block['object'];vs=slice(block['vertexStart'],block['vertexStart']+block['vertexCount'])
  for key,coords in eb[n].items():
   if key!=kn:max_eval=max(max_eval,float(np.max(np.linalg.norm(ea[key][vs]-coords,axis=1))))
 b.require(max_eval<j['worldTolerance'],'Ordinary evaluated coordinates changed')
 basis=evaluated_world(obj);obj.data.shape_keys.key_blocks[kn].value=1.;special_world=evaluated_world(obj);obj.data.shape_keys.key_blocks[kn].value=0.;returned=evaluated_world(obj);b.require(np.array_equal(basis,returned),'0 -> 1 -> 0 does not restore Basis')
 brow_after=evaluated_keys([j['browObject']])[j['browObject']]
 b.require(all(np.array_equal(brow_after[k],co) for k,co in brow_before.items()),'Brow evaluated coordinates changed')
 # Occluder uses skin and the unique cover, excluding moved eye-skin overlays.
 face_block=r['joinedSources'][0];overlayset=set(overlay)
 occluder=[p for p in a['faces'][:face_block['polygonCount']] if not set(p).intersection(overlayset)]+a['faces'][foundation['polygonStart']:]
 tree=BVHTree.FromPolygons(special_world.tolist(),occluder,all_triangles=False,epsilon=0.)
 eye_ids=[];eye_polys=[]
 for block in r['joinedSources'][1:-1]:eye_ids.extend(range(block['vertexStart'],block['vertexStart']+block['vertexCount']));eye_polys+=a['faces'][block['polygonStart']:block['polygonStart']+block['polygonCount']]
 samples=np.concatenate([special_world[eye_ids],np.asarray([special_world[list(p)].mean(0) for p in eye_polys]),special_world[overlay]])
 visibility={}
 for name,direction in [('front',(0,-1,0)),('left',(-1.3,-2,.35)),('right',(1.3,-2,.35)),('high',(0,-2,1)),('low',(0,-2,-.7))]:
  d=Vector(direction).normalized();bad=[]
  for i,p in enumerate(samples):
   hit=tree.ray_cast(Vector(p)+d,-d,1.0001)
   if hit[0] is None or hit[3]>=.999999:bad.append(i)
  visibility[name]={'sampleCount':len(samples),'unoccludedSamples':len(bad),'firstUnoccludedSampleIds':bad[:30]}
 result={'schema':'kkchara.headmod.conforming-special-foundation-audit.v1','status':'PASS_H10_DATA_AND_STATE_PENDING_VISIBILITY' if any(v['unoccludedSamples'] for v in visibility.values()) else 'PASS_H10_CONFORMING_SPECIAL_AND_OCCLUSION',
  'inputBlend':j['inputBlend'],'preJoin':j['preJoinBlend'],'candidate':j['outputBlend'],'candidateSha256':r['outputSha256'],'counts':r['counts'],'foundationVertices':len(work),'foundationPolygons':foundation['polygonCount'],
  'originalBasisAndNonSpecialKeysPreserved':True,'ordinaryEvaluatedMaximumWorldError':max_eval,'originalUVWeightsNormalsRawAndMaterialsPreserved':True,'preJoinNoKeysLiveTransferVerified':True,'joinedNoLiveTransfer':True,
  'specialKey':kn,'specialCoverWorldTravel':hide.tolist(),'normalEyeBaseWorldTravel':hide.tolist(),'normalEyeLateralHide':j.get('normalEyeLateralHide',{}),'returnToBasisExactly':True,'scleraBackingMaximumWorldError':back_error,'seamEdgesPreserved':len(h['sharedSeamEdges']),'nativeAttachmentVerticesPreserved':len(set(ring)),
  'occlusion':visibility,'originalSkinMaterialsAndReferencedImagesPreserved':True,'unreferencedImagesDroppedOnSave':sorted(set(si)-set(ai)),'userVisualAcceptancePending':True,'runtimeTested':False}
 Path(j['freshOpenAudit']).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
