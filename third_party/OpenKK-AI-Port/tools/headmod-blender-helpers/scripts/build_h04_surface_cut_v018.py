"""Exact surface clipping for H04 feedback: no surviving source vertex is moved.

Generated vertices carry barycentric provenance for keys, weights, UV and normals.
The official rear cap is a tangent-matched geometric trim, not a displacement.
"""
import bpy,numpy as np,json,hashlib,sys,time
from pathlib import Path
from collections import Counter
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_h04_official_neck_splice_v005 import component_ids
import argparse
parser=argparse.ArgumentParser(description='Exact headmod surface cut; immutable input and barycentric data.')
parser.add_argument('--job',required=True,type=Path)
args=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
jobpath=args.job.resolve();cfg=json.loads(jobpath.read_text(encoding='utf-8'))
assert cfg['schema']=='kkchara.headmod.surface-cut-job.v18'
assert Path(bpy.data.filepath).resolve()==Path(cfg['inputBlend']).resolve()
assert hashlib.sha256(Path(cfg['inputBlend']).read_bytes()).hexdigest()==cfg['inputSha256']
O=Path(cfg['outputDirectory']);out=O/cfg['outputFilename'];START=time.perf_counter()
assert not out.exists() and not (O/'build-report.json').exists()
O.mkdir(parents=True,exist_ok=True)
names=cfg['objects']

def step(t):
 t=max(0,min(1,float(t)));return t*t*t*(10+t*(-15+6*t))
def height(y):
 c=cfg['upperCut'];return c['slope']*y+c['interceptFront']+(c['interceptRear']-c['interceptFront'])*step((y-c['smoothingYStart'])/(c['smoothingYEnd']-c['smoothingYStart']))
Q=np.array(cfg['rearCap']['bottomWorld']);P=np.array(cfg['rearCap']['topWorld']);m0=cfg['rearCap']['bottomDYDZ'];m1=cfg['rearCap']['topDYDZ'];L=P[2]-Q[2]
def cap(z):
 if z<=Q[2]:return Q[1]+m0*(z-Q[2])
 if z>=P[2]:return P[1]+m1*(z-P[2])
 t=(z-Q[2])/L;return (2*t**3-3*t*t+1)*Q[1]+(t**3-2*t*t+t)*L*m0+(-2*t**3+3*t*t)*P[1]+(t**3-t*t)*L*m1
def chin_floor(y):
 c=cfg['chinTrim'];a=c['startY'];b=c['endY'];L=b-a
 if y>=a:return c['startZ']+c['startDZDY']*(y-a)
 if y<=b:return c['endZ']+c['endDZDY']*(y-b)
 t=(y-a)/L
 return (2*t**3-3*t*t+1)*c['startZ']+(t**3-2*t*t+t)*L*c['startDZDY']+(-2*t**3+3*t*t)*c['endZ']+(t**3-t*t)*L*c['endDZDY']

def field(p,n):
 if n=="chin":return 1. if p[1]>=cfg["chinTrim"]["startY"] else p[2]-chin_floor(p[1])
 if n=='source':return p[2]-height(p[1])
 if n=='upper':return height(p[1])-p[2]
 return 1. if p[2]<Q[2]-1e-10 else cap(p[2])-p[1]
def array(data,prop='co',width=3):
 a=np.empty(len(data)*width,np.float32);data.foreach_get(prop,a);return a.reshape(-1,width)
def clean(d):
 d={int(i):float(w) for i,w in d.items() if abs(w)>1e-11};total=sum(d.values());return {i:w/total for i,w in d.items()}
def mix(a,b,t):
 d={i:(1-t)*w for i,w in a.items()}
 for i,w in b.items():d[i]=d.get(i,0)+t*w
 return clean(d)
def key(d):return tuple((i,round(w,9)) for i,w in sorted(d.items()))
def point(d,w):return sum((w[i]*v for i,v in d.items()),np.zeros(3))
def clip(poly,w,fieldname):
 result=[]
 for a,b in zip(poly[-1:]+poly[:-1],poly):
  pa=point(a,w);pb=point(b,w);fa=field(pa,fieldname);fb=field(pb,fieldname);ina=fa>=-1e-11;inb=fb>=-1e-11
  if ina!=inb:
   lo=0.;hi=1.
   for _ in range(40):
    t=(lo+hi)*.5;fm=field(pa+(pb-pa)*t,fieldname)
    if (fm>=0)==ina:lo=t
    else:hi=t
   result.append(mix(a,b,(lo+hi)*.5))
  if inb:result.append(b)
 unique=[]
 for v in result:
  if not unique or key(v)!=key(unique[-1]):unique.append(v)
 if len(unique)>1 and key(unique[0])==key(unique[-1]):unique.pop()
 return unique
def subdiv(tri,n):
 if n==0:return [tri]
 a,b,c=tri;ab=mix(a,b,.5);bc=mix(b,c,.5);ca=mix(c,a,.5)
 out=[]
 for t in [[a,ab,ca],[ab,b,bc],[ca,bc,c],[ab,bc,ca]]:out+=subdiv(t,n-1)
 return out
report={'schema':'kkchara.headmod.surface-cut-report.v18','inputBlend':cfg['inputBlend'],'objects':{},'configuration':cfg,'originalVertexDisplacements':0}
for label,name in [('target',names['target']),('official',names['official'])]:
 obj=bpy.data.objects[name];mesh=obj.data;co=array(mesh.vertices);mat=np.array(obj.matrix_world);world=co@mat[:3,:3].T+mat[:3,3];comp=component_ids(mesh)
 normals=array(mesh.corner_normals,'vector');uvs={u.name:array(u.data,'uv',2) for u in mesh.uv_layers}
 groupnames=[g.name for g in obj.vertex_groups];weights=[{g.group:g.weight for g in v.groups} for v in mesh.vertices]
 oldkeys=[]
 if label=='target':
  for k in mesh.shape_keys.key_blocks:oldkeys.append({'name':k.name,'coords':array(k.data),'value':k.value,'min':k.slider_min,'max':k.slider_max,'relative':k.relative_key.name,'interpolation':k.interpolation})
 verts=[];lookup={};faces=[];polyids=[];cornernorms=[];corneruv={n:[] for n in uvs};mats=[];smooth=[];surfacearea=0.
 def vid(v):
  k=key(v)
  if k not in lookup:lookup[k]=len(verts);verts.append(v)
  return lookup[k]
 for poly in mesh.polygons:
  cid=comp[poly.vertices[0]]
  if label=='official' and cid!=cfg['officialMainComponent']:continue
  ps=list(poly.vertices);ls=list(poly.loop_indices)
  if label=='target' and cid!=cfg['sourceBackComponent']:
   pieces=[([{i:1.} for i in ps],ps,ls)]
  else:
   pieces=[]
   for t in range(1,len(ps)-1):
    ids=[ps[0],ps[t],ps[t+1]];loops=[ls[0],ls[t],ls[t+1]]
    for tri in subdiv([{i:1.} for i in ids],cfg['officialSubdivisionLevels'] if label=='official' else 0):
     cp=clip(tri,world,'source' if label=='target' else 'upper')
     if label=='official' and len(cp)>=3:cp=clip(cp,world,'rear')
     if label=='official' and len(cp)>=3:cp=clip(cp,world,'chin')
     if len(cp)>=3:pieces.append((cp,ids,loops))
  for pp,originalids,originalloops in pieces:
   points=[point(v,world) for v in pp]
   area=sum(np.linalg.norm(np.cross(points[i]-points[0],points[i+1]-points[0]))*.5 for i in range(1,len(points)-1))
   if area<1e-13:continue
   face=[vid(v) for v in pp]
   if len(set(face))<3:continue
   faces.append(face);polyids.append(poly.index);surfacearea+=float(area);mats.append(poly.material_index);smooth.append(poly.use_smooth)
   lm={i:l for i,l in zip(originalids,originalloops)}
   for v in pp:
    n=sum((normals[lm[i]]*w for i,w in v.items()),np.zeros(3));n/=max(np.linalg.norm(n),1e-12);cornernorms.append(n.tolist())
    for uv in uvs:corneruv[uv].append(sum((uvs[uv][lm[i]]*w for i,w in v.items()),np.zeros(2)))
 ids=np.zeros((len(verts),3),np.int32);ww=np.zeros((len(verts),3),np.float64)
 for j,d in enumerate(verts):
  assert len(d)<=3
  for k,(i,w) in enumerate(d.items()):ids[j,k]=i;ww[j,k]=w
 newcoords=(co[ids]*ww[...,None]).sum(1).astype(np.float32)
 data=bpy.data.meshes.new(name+'_H04_smooth_cut');data.from_pydata(newcoords,[],faces);data.update()
 for m in mesh.materials:data.materials.append(m)
 for p,mi,sm in zip(data.polygons,mats,smooth):p.material_index=mi;p.use_smooth=sm
 for n,values in corneruv.items():u=data.uv_layers.new(name=n);u.data.foreach_set('uv',np.array(values,np.float32).ravel())
 obj.data=data
 for g in list(obj.vertex_groups):obj.vertex_groups.remove(g)
 groups=[obj.vertex_groups.new(name=n) for n in groupnames]
 for j,d in enumerate(verts):
  val={}
  for i,w in d.items():
   for g,v in weights[i].items():val[g]=val.get(g,0)+w*v
  for g,v in val.items():
   if v!=0:groups[g].add([j],v,'REPLACE')
 for info in oldkeys:
  k=obj.shape_key_add(name=info['name'],from_mix=False);coords=(info['coords'][ids]*ww[...,None]).sum(1).astype(np.float32);k.data.foreach_set('co',coords.ravel());k.slider_min=info['min'];k.slider_max=info['max'];k.value=info['value'];k.interpolation=info['interpolation']
 if oldkeys:
  for info in oldkeys:obj.data.shape_keys.key_blocks[info['name']].relative_key=obj.data.shape_keys.key_blocks[info['relative']]
 data.normals_split_custom_set(cornernorms);data.update()
 originalids=[next(iter(d)) if len(d)==1 and next(iter(d.values()))==1 else -1 for d in verts]
 if label=='target':
  sourceids=list(obj['h01_source_vertex_ids']);sourcepolys=list(obj['h01_source_polygon_ids'])
  obj['h01_source_vertex_ids']=[int(sourceids[i]) if i>=0 else -1 for i in originalids];obj['h01_source_polygon_ids']=[int(sourcepolys[i]) for i in polyids]
 obj['h04_h03_vertex_ids']=originalids;obj['h04_h03_polygon_ids']=polyids
 # Actual open edges and the subset created by the cut fields.
 ec=Counter(tuple(sorted(e)) for p in data.polygons for e in p.edge_keys);newworld=newcoords@mat[:3,:3].T+mat[:3,3]
 bd=[list(e) for e,c in ec.items() if c==1]
 cuts=[e for e in bd if (all(abs(field(newworld[i],'source' if label=='target' else 'upper'))<3e-6 for i in e) or (label=='official' and all(newworld[i,2]>=Q[2]-1e-6 and abs(newworld[i,1]-cap(newworld[i,2]))<3e-6 for i in e)))]
 chin_edges=[e for e in bd if label=='official' and all(newworld[i,1]<cfg['chinTrim']['startY']+1e-6 and abs(newworld[i,2]-chin_floor(newworld[i,1]))<3e-6 for i in e)]
 cuts+= [e for e in chin_edges if e not in cuts]
 group=obj.vertex_groups.new(name='H04_TargetCut' if label=='target' else 'H04_OfficialCut');group.add(sorted({i for e in cuts for i in e}),1,'REPLACE')
 report['objects'][label]={'originalObject':name,'originalVertexCount':len(co),'vertexCount':len(verts),'polygonCount':len(faces),'surfaceAreaWorld':surfacearea,
  'originalVertexIds':originalids,'vertexSourceIds':ids.tolist(),'vertexSourceWeights':ww.tolist(),'polygonSourceIds':polyids,'boundaryEdges':bd,'cutBoundaryEdges':cuts,
  'generatedVertices':sum(i<0 for i in originalids),'retainedOriginalVertices':sum(i>=0 for i in originalids),'originalGroupNames':groupnames,
  'chinTrimBoundaryEdges':chin_edges,'customNormalsInput':cornernorms,'originalFaceSourceNormalsMapped':True,'targetKeys':len(oldkeys)-1 if oldkeys else 0}
 np.savez_compressed(O/(label+'-provenance.npz'),sourceIds=ids,sourceWeights=ww,polygonSourceIds=np.array(polyids),world=newworld,local=newcoords)
 print(label,len(verts),len(faces),'cut edges',len(cuts),'area',surfacearea,flush=True)
 # Remove detached original mesh and original source keys; original file is untouched.
 if mesh.users==0:bpy.data.meshes.remove(mesh)
target=bpy.data.objects[names['target']];target.name=names['outputTarget'];target.data.name=names['outputTarget'];brow=bpy.data.objects[names['brow']];brow.name=names['outputBrow'];brow.data.name=names.get('outputBrowMesh',names['outputBrow']);donor=bpy.data.objects[names['official']]
original_official=set(report['objects']['official']['originalVertexIds'])
assert set(cfg['nativeLowerBoundaryOriginalVertexIds'])<=original_official, 'Native neck attachment point would be removed'
report['job']=str(jobpath)
report['jobSha256']=hashlib.sha256(jobpath.read_bytes()).hexdigest()
bpy.ops.object.select_all(action='DESELECT')
for o in bpy.context.scene.objects:
 o.hide_select=o!=donor;o.lock_location=(o!=donor,)*3;o.lock_rotation=(o!=donor,)*3;o.lock_scale=(o!=donor,)*3
 if o not in [target,brow,donor]:o.hide_set(True)
donor.hide_set(False);donor.hide_viewport=False;donor.hide_render=False;donor.display_type='SOLID';donor.color=(.24,.58,.73,1);donor.select_set(True);bpy.context.view_layer.objects.active=donor
for o in [target,donor]:o.data.use_mirror_x=False;o.data.use_mirror_y=False;o.data.use_mirror_z=False
bpy.context.scene.tool_settings.use_snap=True;bpy.context.scene.tool_settings.snap_elements={'VERTEX'}
for scr in bpy.data.screens:
 for a in scr.areas:
  if a.type=='VIEW_3D':
   sp=a.spaces.active;sp.shading.color_type='TEXTURE';sp.overlay.show_overlays=True;sp.show_gizmo=True;sp.show_gizmo_object_translate=True
   sp.region_3d.view_location=Vector((0,-.006,.025));sp.region_3d.view_distance=.25;sp.region_3d.view_rotation=Vector((1,0,0)).to_track_quat('-Z','Y');sp.region_3d.view_perspective='ORTHO'
bpy.context.scene['h04_stage']='v003 exact surface cut, local chin trim added; previous rear profile and source geometry unchanged; no snap or weld'
bpy.data.orphans_purge(do_recursive=True)
bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True)
report.update({'outputBlend':str(out),'outputSha256':hashlib.sha256(out.read_bytes()).hexdigest(),'elapsedSeconds':time.perf_counter()-START,'status':'BUILT_H04_SURFACE_CUT_V18_REVIEW_CANDIDATE','userAccepted':False,'snapOrWeldPerformed':False})
(O/'build-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print('H04_SMOOTH_CUT_SAVED',report['elapsedSeconds'],flush=True)
