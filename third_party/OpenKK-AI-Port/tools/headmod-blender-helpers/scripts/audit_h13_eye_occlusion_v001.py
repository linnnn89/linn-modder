"""All eye keys/intermediate weights: actual evaluated pupil drivers and layer samples."""
import bpy,json,sys
import numpy as np
from pathlib import Path
from mathutils import Vector
from mathutils.bvhtree import BVHTree
sys.path.insert(0,str(Path(__file__).parent))
import build_h04_seam_finish_v020 as b
from build_h13_export_hierarchy_v001 import job
from h11_surface_sampling_v001 import VIEWS
from build_h05_standard_uv_bind_v002 import evaluated_world
from build_h13_pupil_companion_keys_v001 import alpha_sample_mask

def main():
 j=job();assert not Path(j['eyeAudit']).exists();r=json.loads(Path(j['pupilKeyReport']).read_text(encoding='utf-8'));assert b.digest(j['outputBlend'])==r['outputSha256']
 bpy.ops.wm.open_mainfile(filepath=j['outputBlend'],load_ui=False,use_scripts=False);bpy.context.view_layer.update()
 face=bpy.data.objects[j['faceObject']];keys=[k for k in face.data.shape_keys.key_blocks if k.name.startswith(j['eyeKeyPrefix'])];bary=np.array(j['sampleBarycentric']);dirs=[Vector(v).normalized() for n,v in VIEWS]
 polys={kind:[list(p.vertices) for p in face.data.polygons if face.data.materials[p.material_index].name in mats] for kind,mats in [('skin',j['skinMaterials']+[j['specialMaterial']]),('white',j['whiteMaterials']),('lash',j['lashMaterials'])]}
 infos={}
 for side,name in j['pupilObjects'].items():
  o=bpy.data.objects[name];m=o.data;img=next(n.image for n in m.materials[0].node_tree.nodes if n.type=='TEX_IMAGE');pixels=np.empty(len(img.pixels),np.float32);img.pixels.foreach_get(pixels);alpha=pixels.reshape(img.size[1],img.size[0],4)[:,:,3];uv=b.array(m.uv_layers['map0'].data,'uv',2)
  samples=[];opaque=[]
  for p in m.polygons:
   for weights in bary:
    sampleuv=weights@uv[list(p.loop_indices)];x=int(np.clip(sampleuv[0]*img.size[0],0,img.size[0]-1));y=int(np.clip(sampleuv[1]*img.size[1],0,img.size[1]-1));samples.append((list(p.vertices),weights));opaque.append(alpha[y,x]>.95)
  infos[side]={'name':name,'indices':np.array([x[0] for x in samples]),'bary':np.array([x[1] for x in samples]),'opaque':alpha_sample_mask(o,bary,j.get('closedAlphaThreshold',.01))}
 records=[];driverError=0.
 states=[(None,0.)]+[(k,v) for k in keys for v in j['eyeAuditMixWeights']]
 for key,value in states:
  if key:key.value=value
  bpy.context.view_layer.update();xyz=evaluated_world(face);trees={n:BVHTree.FromPolygons(xyz.tolist(),p) for n,p in polys.items()}
  for side,info in infos.items():
   o=bpy.data.objects[info['name']];kn=key.name if key else 'Basis';expected=value if key else 0.
   if key:
    actual=o.data.shape_keys.key_blocks[key.name].value;driverError=max(driverError,abs(actual-expected));assert abs(actual-expected)<1e-6
   world=evaluated_world(o);points=(world[info['indices']]*info['bary'][:,:,None]).sum(1);closed=bool(key and kn in j['closedKeys'][side] and value==1.)
   if not closed or j.get('closedSurfaceMode')=='textureAlpha':points=points[info['opaque']]
   views={}
   for (view,_),d in zip(VIEWS,dirs):
    visible=0;outside=0;whiteBeforePupil=0;maxoutside=0.
    for p in points:
     point=Vector(p.tolist());origin=point+d*.5;direction=-d
     sd=trees['skin'].ray_cast(origin,direction,2)[3];sd=float('inf') if sd is None else sd
     if sd<.5-2e-6:continue
     ld=trees['lash'].ray_cast(origin,direction,2)[3];ld=float('inf') if ld is None else ld
     if not closed and ld<.5-2e-6:continue
     visible+=1
     wd=trees['white'].ray_cast(origin,direction,2)[3];wd=float('inf') if wd is None else wd
     if wd<.5-2e-6:whiteBeforePupil+=1
     if wd>=min(sd,ld)+2e-6:
      outside+=1;maxoutside=max(maxoutside,max(0,min(sd,ld)-.5) if np.isfinite(min(sd,ld)) else 1.)
    views[view]={'visibleSamples':visible,'outsideWhiteOpeningSamples':outside,'whiteBeforePupilSamples':whiteBeforePupil,'maximumOutsideDepth':maxoutside}
   records.append({'key':kn,'value':value,'side':side,'closedState':closed,'surfaceSamples':len(points),'views':views})
  if key:key.value=0.
  if key and value==1.:print('CHECKED '+key.name,flush=True)
 bpy.context.view_layer.update()
 closedbad=[r for r in records if r['closedState'] and any(v['visibleSamples'] for v in r['views'].values())]
 specialtransition=[r for r in records if r['key']==j['specialKey'] and r['value']<1.]
 openbad=[r for r in records if not r['closedState'] and r not in specialtransition and any(v['outsideWhiteOpeningSamples'] for v in r['views'].values())]
 orderbad=[r for r in records if not r['closedState'] and any(v['whiteBeforePupilSamples'] for v in r['views'].values())]
 result={'schema':'kkchara.headmod.eye-companion-occlusion-audit.v1','candidate':j['outputBlend'],'sha256':b.digest(j['outputBlend']),'eyeKeyCount':len(keys),'mixWeights':j['eyeAuditMixWeights'],'views':[n for n,v in VIEWS],'maximumDriverValueError':driverError,'closedFailures':closedbad,'openIntermediateOutside':openbad,'openIntermediateWhiteBeforePupil':orderbad,'records':records,'status':'PASS_H13_SAMPLED_CLOSURE_AND_OPENING_CONTAINMENT' if not closedbad and not openbad else 'H13_EYE_SAMPLE_REVIEW_REQUIRED','scope':'Finite geometry samples. Full official carrier sampled at final closed states, texture-opaque samples in open/intermediate states. Actual face and pupil evaluated meshes used. White-before-pupil counts are reported separately: retreat can place pupils behind sclera during closure; these counts are not proof of pupil protrusion. Rendering/user review and FBX/SB3/game checks remain separate.'}
 result['specialTransitionSamples']=specialtransition
 result['closureSurfaceMode']=j.get('closedSurfaceMode','fullCarrier')
 result['closureAlphaThreshold']=j.get('closedAlphaThreshold')
 if j.get('closedSurfaceMode')=='textureAlpha':result['scope']='Finite samples on texture-visible pupil area using bilinear image Alpha > threshold, all 24 eye keys and four weights. Transparent carrier margins do not force large retreats. Original H12 neutral geometry is preserved. Complete opaque final closure, ordinary opening containment and special transitions are reported separately; this is not a whole-surface or all-space intersection proof.'
 result['specialTransitionInterpretation']='f21 intermediate values intentionally withdraw normal sclera while moving foundation forward; normal-sclera containment is not used as a failure criterion. All intermediate samples retained and rendered for review; complete final f21 skin occlusion is required.'
 Path(j['eyeAudit']).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({k:v for k,v in result.items() if k not in ['records','closedFailures','openIntermediateOutside','openIntermediateWhiteBeforePupil','specialTransitionSamples']},ensure_ascii=False));print('FAILURE COUNTS',len(closedbad),len(openbad),len(orderbad))

if __name__=='__main__':main()
