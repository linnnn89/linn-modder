"""Fresh-open H08/H09 audits against the accepted joined input."""
import bpy,json,sys,hashlib
import numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import build_h04_seam_finish_v020 as b
import build_h09_component_material_parts_v001 as build
from build_h07_mapped_join_weld_v001 import capture,edge_usage
from audit_h05_standard_uv_bind_v002 import evaluated_keys

def freeze(obj):
 d=capture(obj);d['materials']=[m.name for m in d['materials']];return d

def materials():
 def val(x):
  if isinstance(x,(float,int,str,bool)) or x is None:return x
  try:return list(x)
  except:return str(x)
 def tree(t):
  if t is None:return None
  nodes=[]
  for n in t.nodes:
   d={'name':n.name,'type':n.bl_idname,'inputs':{s.identifier:val(s.default_value) for s in n.inputs if hasattr(s,'default_value')},'mute':n.mute}
   for k in ['operation','blend_type','data_type','uv_map','vector_type','space','distribution','subsurface_method','extension','interpolation','projection']:
    if hasattr(n,k):d[k]=val(getattr(n,k))
   if n.type=='GROUP':d['group']=tree(n.node_tree)
   if n.type=='TEX_IMAGE':d['image']=n.image.name if n.image else None
   if n.type in ['RGB','VALUE']:d['outputs']=[val(s.default_value) for s in n.outputs]
   if n.type=='VALTORGB':d['ramp']=[(e.position,list(e.color)) for e in n.color_ramp.elements]
   if n.type=='CURVE_RGB':d['curve']=[[(p.location[:],p.handle_type) for p in c.points] for c in n.mapping.curves]
   nodes.append(d)
  return {'nodes':nodes,'links':sorted((l.from_node.name,l.from_socket.identifier,l.to_node.name,l.to_socket.identifier) for l in t.links)}
 return {m.name:{'diffuse':list(m.diffuse_color),'tree':tree(m.node_tree)} for m in bpy.data.materials}

def images():
 return {i.name:{'size':list(i.size),'space':i.colorspace_settings.name,'hash':hashlib.sha256(i.packed_file.data).hexdigest() if i.packed_file else None} for i in bpy.data.images if i.source=='FILE'}

def evaluated_synced(names,key_names):
 out={n:{} for n in names}
 for kn in key_names:
  if kn!='Basis':
   for n in names:bpy.data.objects[n].data.shape_keys.key_blocks[kn].value=1.
  bpy.context.view_layer.update();dg=bpy.context.evaluated_depsgraph_get()
  for n in names:
   obj=bpy.data.objects[n];ev=obj.evaluated_get(dg);mesh=ev.to_mesh();co=b.array(mesh.vertices,'co',3).astype(float);M=np.asarray(ev.matrix_world,dtype=float);ev.to_mesh_clear();out[n][kn]=co@M[:3,:3].T+M[:3,3]
  if kn!='Basis':
   for n in names:bpy.data.objects[n].data.shape_keys.key_blocks[kn].value=0.
 bpy.context.view_layer.update();return out

def main():
 j=build.read_job();r=json.loads(Path(j['buildReport']).read_text(encoding='utf-8'));h=json.loads(Path(j['inputHandoff']).read_text(encoding='utf-8'))
 b.require(not Path(j['freshOpenAudit']).exists(),'Audit output already exists')
 bpy.ops.wm.open_mainfile(filepath=j['inputBlend'],load_ui=False,use_scripts=False)
 before=b.snapshot();t=freeze(bpy.data.objects[j['sourceObject']]);source_mats=materials();source_images=images()
 protected_material_names={m.name for o in bpy.context.scene.objects if o.type=='MESH' for m in o.data.materials if m}
 source_mats={name:data for name,data in source_mats.items() if name in protected_material_names}
 eb=evaluated_keys([j['sourceObject'],j['browObject']]);result={'schema':'kkchara.headmod.component-material-parts-audit.v1','stages':{}}
 for stage,path,pin,recs in [('H08',j['h08Blend'],r['h08Sha256'],r['h08Parts']),('H09',j['outputBlend'],r['outputSha256'],r['parts'])]:
  b.require(b.digest(path)==pin,'Saved output changed')
  bpy.ops.wm.open_mainfile(filepath=path,load_ui=False,use_scripts=False)
  after=b.snapshot();mats=materials();b.require(images()==source_images,'Packed source images changed')
  used_after={m.name for o in bpy.context.scene.objects if o.type=='MESH' for m in o.data.materials if m}
  retired=[]
  for name,data in source_mats.items():
   if name not in mats:
    b.require(stage=='H09' and name not in used_after and name in {old for p in j['parts'] for old,new in p.get('materialMap',{}).items() if old!=new},f'Unplanned source material loss: {name}')
    retired.append(name)
   else:b.require(mats[name]==data,f'Source material changed: {name}')
  expected=set(before)|set(recs);b.require(set(after)==expected,'Unexpected scene object set')
  for name,data in before.items():
   if name==j['sourceObject']:continue
   expected_data=dict(data)
   if stage=='H09' and name==j['browObject']:expected_data['materialSlots']=[j['browMaterialMap'].get(m,m) for m in data['materialSlots']]
   b.require(after[name]==expected_data,f'Brow, rig or companion altered: {name}')
  coverage={k:[] for k in ['sourceVertices','sourcePolygons','sourceCorners']};parts={};max_back_offset=0.;max_back_deformation=0.;max_back_normal=0.
  for part in j['parts']:
   name=part['name'];rec=recs[name];obj=bpy.data.objects[name];a=freeze(obj)
   vs=rec['sourceVertices'];ps=rec['sourcePolygons'];ls=rec['sourceCorners'];bv=rec['backingSourceVertices'];bp=rec['backingSourcePolygons'];bl=rec['backingSourceCorners'];nv=len(vs);nl=len(ls)
   for field in coverage:coverage[field]+=rec[field]
   vm={v:i for i,v in enumerate(vs)};bm={v:nv+i for i,v in enumerate(bv)}
   b.require(a['faces']==[tuple(vm[v] for v in t['faces'][i]) for i in ps]+[tuple(bm[v] for v in t['faces'][i]) for i in bp],f'{name}: topology or winding changed')
   b.require(np.array_equal(a['coords'][:nv],t['coords'][vs]),f'{name}: original Basis changed')
   b.require(list(a['keys'])==list(t['keys']) and a['keyMeta']==t['keyMeta'],f'{name}: key metadata changed')
   for kn,co in t['keys'].items():b.require(np.array_equal(a['keys'][kn][:nv],co[vs]),f'{name}: key coordinates changed: {kn}')
   b.require(a['weights']==[t['weights'][v] for v in vs+bv] and a['groupNames']==t['groupNames'],f'{name}: original or backing weights changed')
   b.require(list(a['UV'])==list(t['UV']),f'{name}: UV ordering changed')
   for un in a['UV']:b.require(np.array_equal(a['UV'][un],t['UV'][un][ls+bl]),f'{name}: original/backing UV changed')
   b.require(np.array_equal(a['normals'][:nl],t['normals'][ls]) and np.array_equal(a['raw'][:nl],t['raw'][ls]),f'{name}: original corner normals changed')
   for field in ['parent','matrix','modifiers']:b.require(after[name][field]==before[j['sourceObject']][field],f'{name}: official binding/transform changed')
   b.require(list(obj.users_collection)==[bpy.context.scene.collection],f'{name}: unexpected collection hierarchy')
   b.require(obj.hide_select==False and obj.active_shape_key_index==0 and all(k.value==0 for k in obj.data.shape_keys.key_blocks),f'{name}: not an editable neutral state')
   material_names=[a['materials'][i] for i in a['materialIds']]
   mapping=part.get('materialMap',{}) if stage=='H09' else {}
   expected_names=[mapping.get(t['materials'][t['materialIds'][i]],t['materials'][t['materialIds'][i]]) for i in ps]+[j['backing']['material']]*len(bp)
   b.require(material_names==expected_names and set(a['materialIds'])==set(range(len(a['materials']))),f'{name}: material assignments or unused slots incorrect')
   if bv:
    b.require(stage=='H09' and name==j['backing']['object'],'Unexpected backing')
    world_offset=np.asarray(j['backing']['worldOffset']);local_offset=np.linalg.inv(t['world'][:3,:3])@world_offset
    for kn,co in t['keys'].items():
     expected_coords=co[bv]+local_offset.astype(np.float32)
     b.require(np.array_equal(a['keys'][kn][nv:],expected_coords),f'{name}: backing {kn} differs from source plus offset')
     d=(a['keys'][kn][nv:].astype(float)-co[bv].astype(float))@t['world'][:3,:3].T
     max_back_offset=max(max_back_offset,float(np.max(np.linalg.norm(d-world_offset,axis=1))))
     delta=a['keys'][kn][nv:].astype(float)-a['keys']['Basis'][nv:].astype(float)
     original=co[bv].astype(float)-t['keys']['Basis'][bv].astype(float)
     max_back_deformation=max(max_back_deformation,float(np.max(np.abs(delta-original))))
    max_back_normal=max(max_back_normal,float(np.max(np.abs(a['normals'][nl:]-t['normals'][bl]))))
    b.require(max_back_offset<=j['worldTolerance'] and max_back_normal<=j['backingNormalTolerance'],'Backing offset/normal exceeds tolerance')
   parts[name]={'vertices':len(a['coords']),'polygons':len(a['faces']),'originalVertices':nv,'backingVertices':len(bv),'backingPolygons':len(bp),'materials':a['materials'],'allKeys':len(a['keys']),'originalNormalMaximumError':0.0}
  for field,total in [('sourceVertices',len(t['coords'])),('sourcePolygons',len(t['faces'])),('sourceCorners',len(t['loopVertex']))]:b.require(sorted(coverage[field])==list(range(total)),f'Original {field} not covered exactly once')
  face=freeze(bpy.data.objects[j['sourceObject']]);fm={v:i for i,v in enumerate(recs[j['sourceObject']]['sourceVertices'])};usage=edge_usage(face['faces'])
  for a,c in h['sharedSeamEdges']:b.require(len(usage[tuple(sorted((fm[a],fm[c])))])==2,'Accepted neck seam split or opened')
  ring=[fm[v] for v in h['nativeBoundaryMapped']]
  b.require(all(len(usage[tuple(sorted((a,c)))])==1 for a,c in zip(ring,ring[1:])),'Native body attachment boundary altered')
  max_eval=0.
  if stage=='H09':
   ea=evaluated_synced(list(recs),list(t['keys']))
   for name,keys in ea.items():
    for kn,coords in keys.items():max_eval=max(max_eval,float(np.max(np.linalg.norm(coords[:len(recs[name]['sourceVertices'])]-eb[j['sourceObject']][kn][recs[name]['sourceVertices']],axis=1))))
   brow_eval=evaluated_keys([j['browObject']])[j['browObject']]
   for kn,coords in brow_eval.items():b.require(np.array_equal(coords,eb[j['browObject']][kn]),'Brow evaluated coordinates changed')
   b.require(max_eval<=j['worldTolerance'],'Split evaluated expressions changed')
   for spec in j['materialCopies']:b.require(mats[spec['name']]==source_mats[spec['source']],f'Material copy altered source nodes: {spec}')
  result['stages'][stage]={'blend':path,'sha256':pin,'parts':parts,'originalVerticesCoveredOnce':len(t['coords']),'originalPolygonsCoveredOnce':len(t['faces']),'originalCornersCoveredOnce':len(t['loopVertex']),
   'allOriginalShapeKeyCoordinatesPreserved':True,'UV4Preserved':True,'originalNormalsAndRawPreserved':True,'weightsAndBindingPreserved':True,'retainedSourceMaterialNodesAndImagesUnchanged':True,'replacedUnusedSourceMaterialsDroppedOnSave':retired,
   'sharedNeckSeamEdgesPreserved':len(h['sharedSeamEdges']),'nativeAttachmentUniqueVerticesPreserved':len(set(ring)),
   'backingOffsetMaximumWorldError':max_back_offset,'backingRelativeKeyDisplacementMaximumLocalError':max_back_deformation,'backingNormalMaximumVectorError':max_back_normal,
   'evaluatedOriginalKeyMaximumWorldError':max_eval if stage=='H09' else None,'browAndRigsAndCompanionsPreserved':True}
 result.update(status='PASS_H09_COMPONENT_SPLIT_BACKING_UV_KEYS_NORMALS',inputBlend=j['inputBlend'],candidate=j['outputBlend'],candidateSha256=r['outputSha256'],userVisualAcceptancePending=True,runtimeTested=False)
 Path(j['freshOpenAudit']).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({'status':result['status'],'H09':{k:v for k,v in result['stages']['H09'].items() if k!='parts'}},ensure_ascii=False))

if __name__=='__main__':main()
