"""Independent fresh-open H12 scene, packed textures, normals and binding audit."""
import bpy,json,sys
import numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import build_h04_seam_finish_v020 as b
from build_h12_pupil_color_bake_v001 import job
from audit_h09_component_material_parts_v001 import materials,images
from audit_h05_standard_uv_bind_v002 import evaluated_keys
from build_h05_standard_uv_bind_v002 import evaluated_world

def flags():
 return {o.name:{'hide':o.hide_get(),'hideViewport':o.hide_viewport,'hideRender':o.hide_render,'hideSelect':o.hide_select,'collections':[c.name for c in o.users_collection],
  'uvActive':o.data.uv_layers.active.name if o.type=='MESH' and o.data.uv_layers.active else None,
  'uvRender':[u.name for u in o.data.uv_layers if u.active_render] if o.type=='MESH' else [],
  'activeKey':o.active_shape_key_index if o.type=='MESH' else None} for o in bpy.context.scene.objects}

def main():
 j=job();assert not Path(j['freshOpenAudit']).exists()
 r=json.loads(Path(j['buildReport']).read_text(encoding='utf-8'));assert b.digest(j['inputBlend'])==j['inputSha256'];assert b.digest(j['outputBlend'])==r['outputSha256']
 bpy.ops.wm.open_mainfile(filepath=j['inputBlend'],load_ui=False,use_scripts=False);bpy.context.view_layer.update()
 old=b.snapshot();oldflags=flags();oldmat=materials();oldim=images()
 used={m.name for o in bpy.context.scene.objects if o.type=='MESH' for m in o.data.materials if m}
 names=[s['object'] for s in j['pupils']];oldneutral={n:evaluated_world(bpy.data.objects[n]) for n in names}
 keynames=['Face','mayuge',j['sourceReference']];oldkeys=evaluated_keys(keynames)
 bpy.ops.wm.open_mainfile(filepath=j['outputBlend'],load_ui=False,use_scripts=False);bpy.context.view_layer.update()
 new=b.snapshot();newflags=flags();assert set(old)==set(new),'Scene object set changed'
 assert oldflags==newflags,'Visibility, collection, active key or UV flags changed'
 for n,data in old.items():
  allowed={'materialSlots','groupNames','weights'} if n in names else set()
  for f,value in data.items():
   if f not in allowed:assert value==new[n][f],(n,f)
 mat=materials();im=images()
 for n in used:assert n in mat and mat[n]==oldmat[n],('Protected material changed',n)
 for n,data in oldim.items():assert n in im and im[n]==data,('Protected image changed',n)
 newkeys=evaluated_keys(keynames);maxkey=max(float(np.max(np.linalg.norm(newkeys[n][k]-v,axis=1))) for n,ks in oldkeys.items() for k,v in ks.items());assert maxkey==0.
 report={'schema':'kkchara.headmod.pupil-color-bake-audit.v1','inputBlend':j['inputBlend'],'outputBlend':j['outputBlend'],'outputSha256':r['outputSha256'],
  'sceneObjectsPreserved':len(old),'allGeometryTopologyUVKeysNormalsAndRigExact':True,'originalReferenceAndMaterialsUnchanged':True,'protectedOriginalMaterials':len(used),'originalImagesPreserved':len(oldim),
  'visibilityAndUvFlagsPreserved':True,'sourceFaceBrowEvaluatedKeyMaximumWorldError':maxkey,'evaluatedKeyStatesCompared':sum(len(x) for x in oldkeys.values()),'pupils':{},'textures':{}}
 neutral={}
 for spec in j['pupils']:
  n=spec['object'];o=bpy.data.objects[n]
  assert len(o.data.vertices)==179 and len(o.data.polygons)==322 and o.data.shape_keys is None
  assert list(o.vertex_groups.keys())==['cf_J_FaceBase'] and all(len(v.groups)==1 and v.groups[0].weight==1 for v in o.data.vertices)
  assert o.parent==bpy.data.objects['Armature'] and any(m.type=='ARMATURE' and m.object==o.parent for m in o.modifiers)
  assert [m.name for m in o.data.materials]==[spec['material']] and all(p.material_index==0 for p in o.data.polygons)
  neutral[n]=evaluated_world(o);err=float(np.max(np.linalg.norm(neutral[n]-oldneutral[n],axis=1)));assert err<1e-7
  assert list(o.data.uv_layers.keys())==['map0','map1','map2']
  m=o.data.materials[0];tree=m.node_tree;s=next(n for n in tree.nodes if n.type=='BSDF_PRINCIPLED');t=next(n for n in tree.nodes if n.type=='TEX_IMAGE');uv=next(n for n in tree.nodes if n.type=='UVMAP');out=next(n for n in tree.nodes if n.type=='OUTPUT_MATERIAL')
  assert uv.uv_map=='map0' and t.image.name==spec['image']
  pairs={(l.from_node.name,l.from_socket.name,l.to_node.name,l.to_socket.name) for l in tree.links}
  assert {(uv.name,'UV',t.name,'Vector'),(t.name,'Color',s.name,'Base Color'),(t.name,'Alpha',s.name,'Alpha'),(s.name,'BSDF',out.name,'Surface')}==pairs
  assert m.surface_render_method=='DITHERED' and abs(s.inputs['Roughness'].default_value-.65)<1e-6 and s.inputs['Specular IOR Level'].default_value==0 and s.inputs['Emission Strength'].default_value==0
  img=t.image;path=Path(spec['texture']);assert b.digest(path)==r['pupils'][n]['textureSha256'];assert img.packed_file and bytes(img.packed_file.data)==path.read_bytes()
  assert img.colorspace_settings.name=='sRGB' and img.alpha_mode=='STRAIGHT' and list(img.size)==[j['resolution']]*2
  px=np.empty(j['resolution']**2*4,np.float32);img.pixels.foreach_get(px);a=px.reshape(-1,4)[:,3]
  assert np.isfinite(px).all() and a.min()==0 and a.max()==1 and .01<float(np.mean(a>.5))<.6
  report['pupils'][n]={'vertices':179,'polygons':322,'uvLayers':list(o.data.uv_layers.keys()),'shapeKeys':0,'uniqueWeightGroup':'cf_J_FaceBase','everyVertexWeight':1.,'neutralWorldMaximumError':err,'material':spec['material']}
  report['textures'][n]={'path':str(path),'sha256':b.digest(path),'size':list(img.size),'packedMatchesExternalBytes':True,'sRGB':True,'alphaMode':'STRAIGHT','alphaZeroPixels':int(np.count_nonzero(a==0)),'alphaNonzeroPixels':int(np.count_nonzero(a>.01)),'alphaOpaquePixels':int(np.count_nonzero(a>.5)),'alphaFraction':float(np.mean(a>.5))}
 bone=bpy.data.objects['Armature'].pose.bones['cf_J_FaceBase'];base=bone.matrix_basis.copy();bone.location.x+=.001;bpy.context.view_layer.update()
 for n in names:
  delta=evaluated_world(bpy.data.objects[n])-neutral[n];length=np.linalg.norm(delta,axis=1)
  assert np.max(np.abs(length-.001))<1e-7 and np.max(np.linalg.norm(delta-delta.mean(0),axis=1))<1e-7
  report['pupils'][n]['temporaryFaceBaseMovement']={'worldDeltaMean':delta.mean(0).tolist(),'distanceMin':float(length.min()),'distanceMax':float(length.max())}
 bone.matrix_basis=base;bpy.context.view_layer.update()
 for n in names:
  err=float(np.max(np.linalg.norm(evaluated_world(bpy.data.objects[n])-neutral[n],axis=1)));assert err<1e-8;report['pupils'][n]['restorationWorldError']=err
 report.update(status='PASS_H12_GEOMETRY_LUT_TEXTURE_BINDING',allNonPupilWeightsUnchanged=True,officialBoneCount=len(bpy.data.objects['Armature'].data.bones),faceVertices=len(bpy.data.objects['Face'].data.vertices),facePolygons=len(bpy.data.objects['Face'].data.polygons),temporaryPoseTestSaved=False,userVisualAcceptancePending=True,runtimeTested=False,newPupilExpressionsTested=False)
 Path(j['freshOpenAudit']).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
