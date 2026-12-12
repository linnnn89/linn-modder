"""Fit an explicitly classified head seam while preserving the native neck rim.

This route rebuilds only the official transition shell. It supports different
rim counts and a declared UV-split back midline; it never fan-snaps a whole
construction group. Source edge splits add vertices without moving old ones.
"""
import argparse,hashlib,json,sys,time
from pathlib import Path
from collections import Counter
import bpy,numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

def array(data,prop='co',width=3):
 a=np.empty(len(data)*width,np.float32);data.foreach_get(prop,a);return a.reshape(-1,width)
def world(obj,co):
 m=np.array(obj.matrix_world);return co@m[:3,:3].T+m[:3,3]
def key_payload(obj,count):
 h=hashlib.sha256()
 for k in obj.data.shape_keys.key_blocks:
  h.update(k.name.encode('utf-8'));h.update(array(k.data)[:count].tobytes())
 return h.hexdigest()
def groups(obj):return [{g.group:g.weight for g in v.groups} for v in obj.data.vertices]
def restore_groups(obj,names,values):
 for g in list(obj.vertex_groups):obj.vertex_groups.remove(g)
 gg=[obj.vertex_groups.new(name=n) for n in names]
 for i,weights in enumerate(values):
  for g,w in weights.items():
   if w:gg[g].add([i],float(w),'REPLACE')
def mix_weights(records,ids,weights):
 out={}
 for i,w in zip(ids,weights):
  for g,v in records[i].items():out[g]=out.get(g,0.)+v*w
 return out
def split_front_edges(obj,specs):
 if not specs:return [],[]
 m=obj.data;co=array(m.vertices);uv={u.name:array(u.data,'uv',2) for u in m.uv_layers};nn=array(m.corner_normals,'vector');gn=[g.name for g in obj.vertex_groups];gw=groups(obj)
 keys=[{'name':k.name,'co':array(k.data),'value':k.value,'relative':k.relative_key.name,'min':k.slider_min,'max':k.slider_max,'interpolation':k.interpolation,'vertexGroup':k.vertex_group} for k in m.shape_keys.key_blocks]
 additions=[];byedge={};receipt=[]
 for spec in specs:
  a,b=spec['edge'];t=float(spec['factor']);canonical=spec['canonicalVertex'];i=len(co)+len(additions);additions.append(co[canonical].copy());byedge[tuple(sorted([a,b]))]=(a,b,t,i)
  gw.append(mix_weights(gw,[a,b],[1-t,t]));delta=co[canonical]-((1-t)*co[a]+t*co[b]);receipt.append(dict(spec,newVertex=i,basisCorrectionLocal=delta.tolist()))
 faces=[];new_uv={n:[] for n in uv};normals=[];changed=[]
 for p in m.polygons:
  vertices=list(p.vertices);loops=list(p.loop_indices);f=[]
  for j,(v,l) in enumerate(zip(vertices,loops)):
   vn=vertices[(j+1)%len(vertices)];ln=loops[(j+1)%len(loops)];f.append(v);normals.append(nn[l])
   for n in uv:new_uv[n].append(uv[n][l])
   hit=byedge.get(tuple(sorted([v,vn])))
   if hit:
    a,b,t,i=hit;u=t if v==a else 1-t;f.append(i);z=(1-u)*nn[l]+u*nn[ln];normals.append(z/max(np.linalg.norm(z),1e-12))
    for n in uv:new_uv[n].append((1-u)*uv[n][l]+u*uv[n][ln])
    changed.append(p.index)
  faces.append(f)
 assert len(changed)==len(specs),'Front splits must each lie on one actual boundary edge'
 data=bpy.data.meshes.new(m.name+'_seam_splices');data.from_pydata(np.vstack([co,additions]),[],faces);data.update()
 for material in m.materials:data.materials.append(material)
 for p,s in zip(data.polygons,m.polygons):p.material_index=s.material_index;p.use_smooth=s.use_smooth
 for n,v in new_uv.items():u=data.uv_layers.new(name=n);u.data.foreach_set('uv',np.array(v,np.float32).ravel())
 obj.data=data;restore_groups(obj,gn,gw)
 for row in keys:
  values=list(row['co'])
  for s in receipt:
   a,b=s['edge'];t=s['factor'];values.append((1-t)*row['co'][a]+t*row['co'][b]+np.array(s['basisCorrectionLocal']))
  k=obj.shape_key_add(name=row['name'],from_mix=False);k.data.foreach_set('co',np.array(values,np.float32).ravel());k.value=row['value'];k.slider_min=row['min'];k.slider_max=row['max'];k.interpolation=row['interpolation'];k.vertex_group=row['vertexGroup']
 for row in keys:obj.data.shape_keys.key_blocks[row['name']].relative_key=obj.data.shape_keys.key_blocks[row['relative']]
 data.normals_split_custom_set([list(n) for n in normals]);data.update()
 for prop in ['h01_source_vertex_ids','h04_h03_vertex_ids']:
  if prop in obj:obj[prop]=list(obj[prop])+[-1]*len(additions)
 return receipt,changed
def sample_loop(points,parameters,q):
 pp=np.r_[parameters,1.];ww=np.vstack([points,points[0]])
 return np.c_[[np.interp(q,pp,ww[:,i]) for i in range(3)]].T
def zipper(lower,upper,ls,us):
 i=j=0;faces=[]
 while i<len(lower)-1 or j<len(upper)-1:
  if j==len(upper)-1 or (i<len(lower)-1 and ls[i+1]<us[j+1]-1e-12):
   faces.append([lower[i],lower[i+1],upper[j]]);i+=1
  elif i==len(lower)-1 or us[j+1]<ls[i+1]-1e-12:
   faces.append([lower[i],upper[j+1],upper[j]]);j+=1
  else:
   faces.extend([[lower[i],lower[i+1],upper[j+1]],[lower[i],upper[j+1],upper[j]]]);i+=1;j+=1
 return faces
def barycentric(p,a,b,c):
 v=b-a;w=c-a;r=p-a;vv=v@v;vw=v@w;ww=w@w;d=vv*ww-vw*vw
 assert d>1e-24,'Degenerate provenance triangle'
 y=(ww*(r@v)-vw*(r@w))/d;z=(vv*(r@w)-vw*(r@v))/d;x=np.clip([1-y-z,y,z],0,1);return x/x.sum()
def profile_samples(cap,seeds,maximum_turn,maximum_chord):
 q=np.array(cap['bottomWorld']);p=np.array(cap['topWorld']);h=p[2]-q[2]
 def point(t):return np.array([(2*t**3-3*t*t+1)*q[1]+(t**3-2*t*t+t)*h*cap['bottomDYDZ']+(-2*t**3+3*t*t)*p[1]+(t**3-t*t)*h*cap['topDYDZ'],q[2]+t*h])
 ts=sorted(set([0.,1.]+list(seeds)))
 for _ in range(12):
  points=np.array([point(t) for t in ts]);edges=np.diff(points,axis=0);angles=np.degrees(np.arctan2(np.abs(edges[:-1,0]*edges[1:,1]-edges[:-1,1]*edges[1:,0]),np.sum(edges[:-1]*edges[1:],axis=1)));chords=[abs(point((a+b)/2)[0]-(points[i,0]+points[i+1,0])/2) for i,(a,b) in enumerate(zip(ts,ts[1:]))];split={i for i,e in enumerate(chords) if e>maximum_chord}
  for i,e in enumerate(angles):
   if e>maximum_turn:split.update([i,i+1])
  if not split:return ts[1:-1],{'maximumAdjacentTurnDegrees':float(max(angles,default=0)),'maximumMidpointChordErrorWorld':float(max(chords,default=0)),'intermediateLayerCount':len(ts)-2}
  ts=sorted(set(ts+[(ts[i]+ts[i+1])/2 for i in split]));assert len(ts)<=258,'Posterior curve exceeds supported sampling budget'
 raise AssertionError('Posterior curve sampling did not converge')
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--job',required=True,type=Path);args=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []);job=json.loads(args.job.read_text(encoding='utf-8'));start=time.perf_counter()
 assert job['schema']=='kkchara.headmod.constrained-seam-job.v19'
 inp=Path(job['inputBlend']);out=Path(job['outputBlend']);reportpath=Path(job['buildReport']);assert Path(bpy.data.filepath).resolve()==inp.resolve();assert hashlib.sha256(inp.read_bytes()).hexdigest()==job['inputSha256'];assert not out.exists() and not reportpath.exists()
 plan=json.loads(Path(job['boundaryPlan']).read_text(encoding='utf-8'));target=bpy.data.objects[job['targetObject']];donor=bpy.data.objects[job['officialObject']]
 assert donor.data.shape_keys is None and not any(m.type=='MIRROR' for o in [target,donor] for m in o.modifiers)
 tolerance=float(job['seamToleranceWorld']);front=plan['targetFrontEdgeSplices']
 native=plan['nativeBottomChain'];canonical=plan['topCanonicalVertices']
 assert len(native)==len(set(native)) and len(canonical)==len(set(canonical))
 ec=Counter(tuple(sorted(e)) for p in donor.data.polygons for e in p.edge_keys)
 assert all(ec[tuple(sorted(e))]==1 for e in zip(native,native[1:])), 'Native rim must follow real boundary edges'
 dc0=array(donor.data.vertices);dw0=world(donor,dc0)
 assert np.linalg.norm(dw0[native[0]]-dw0[native[-1]])<tolerance, 'Only a declared coincident native endpoint pair is supported'
 tc0=array(target.data.vertices);tm=np.array(target.matrix_world.to_3x3());edges=Counter(tuple(sorted(e)) for p in target.data.polygons for e in p.edge_keys)
 bridge=set()
 for s in front:
  a,b=s['edge'];t=s['factor'];v=s['canonicalVertex']
  assert 0<t<1 and edges[tuple(sorted([a,b]))]==1, 'Front split must be inside a real boundary edge'
  for k in target.data.shape_keys.key_blocks:
   expected=(1-t)*np.array(k.data[a].co)+t*np.array(k.data[b].co)
   assert np.linalg.norm(tm@(expected-np.array(k.data[v].co)))<tolerance, 'Source seam aliases differ in an expression'
  bridge.update([tuple(sorted([a,v])),tuple(sorted([b,v]))])
 assert all(edges[tuple(sorted(e))]==1 or tuple(sorted(e)) in bridge for e in zip(canonical,canonical[1:]+canonical[:1])), 'Top loop must use real or explicitly split source edges'
 fractions=job['intermediateFractions'];assert fractions and list(fractions)==sorted(set(fractions)) and 0<fractions[0]<fractions[-1]<1
 count=len(target.data.vertices);before=key_payload(target,count);sourceco=array(target.data.vertices)
 splices,changed_polys=split_front_edges(target,plan['targetFrontEdgeSplices'])
 assert np.array_equal(array(target.data.vertices)[:count],sourceco) and key_payload(target,count)==before
 old=donor.data;dc=array(old.vertices);dw=world(donor,dc);dn=array(old.corner_normals,'vector');uvs={u.name:array(u.data,'uv',2) for u in old.uv_layers};gn=[g.name for g in donor.vertex_groups];gw=groups(donor)
 bottomids=plan['nativeBottomChain'];bottom=dw[bottomids];topids=plan['topCanonicalVertices'];top=world(target,array(target.data.vertices))[topids];bs=np.array(plan['bottomParameters']);ts=np.array(plan['topParameters']);ts[0]=0.;bs[0]=0.;bs[-1]=1.
 assert np.all(np.diff(bs)>0) and np.all(np.diff(ts)>0)
 # Explicit closed top and UV-split native rim; no nearest-point assignment.
 top_at_bottom=sample_loop(top,ts,bs);verts=list(bottom);local=list(dc[bottomids]);native_count=len(bottomids);rings=[list(range(native_count))];aliases=[[0,native_count-1]]
 rc=plan['rearCap'];Q=np.array(rc['bottomWorld']);P=np.array(rc['topWorld']);height=P[2]-Q[2]
 fractions,profile_quality=profile_samples(rc,job['intermediateFractions'],job.get('maximumPosteriorSegmentTurnDegrees',1.8),job.get('maximumPosteriorChordErrorWorld',.00002))
 for t in fractions:
  x=(1-t)*bottom+t*top_at_bottom
  # Carry the accepted posterior Y(Z) profile through the new transition shell.
  rear_y=(2*t**3-3*t*t+1)*Q[1]+(t**3-2*t*t+t)*height*rc['bottomDYDZ']+(-2*t**3+3*t*t)*P[1]+(t**3-t*t)*height*rc['topDYDZ']
  x[:,1]+=np.maximum(np.cos(bs*2*np.pi),0.)**2*(rear_y-((1-t)*Q[1]+t*P[1]))
  ring=list(range(len(verts),len(verts)+native_count));rings.append(ring);aliases.append([ring[0],ring[-1]]);verts+=list(x)
 top_ring=list(range(len(verts),len(verts)+len(top)));verts+=list(top);rings.append(top_ring+[top_ring[0]])
 faces=[]
 for j in range(len(rings)-1):faces+=zipper(rings[j],rings[j+1],bs,bs if j<len(rings)-2 else np.r_[ts,1.])
 verts=np.array(verts);inverse=np.linalg.inv(np.array(donor.matrix_world));alllocal=(verts@inverse[:3,:3].T+inverse[:3,3]).astype(np.float32);alllocal[:native_count]=dc[bottomids]
 # Transfer continuous attributes from the accepted official surface. The actual
 # native rim uses its exact old data; generated surface data has triangle provenance.
 tris=[];tri_loops=[];tri_material=[]
 for p in old.polygons:
  vv=list(p.vertices);ll=list(p.loop_indices)
  for j in range(1,len(vv)-1):tris.append([vv[0],vv[j],vv[j+1]]);tri_loops.append([ll[0],ll[j],ll[j+1]]);tri_material.append(p.material_index)
 tree=BVHTree.FromPolygons([Vector(v) for v in dw],tris,all_triangles=True)
 firstloop={}
 for p in old.polygons:
  for v,l in zip(p.vertices,p.loop_indices):firstloop.setdefault(v,l)
 newweights=[];newuv={n:[] for n in uvs};sources=[];weights=[];sample_mats=[]
 for j,p in enumerate(verts):
  if j<native_count:
   oi=bottomids[j];ii=[oi,oi,oi];ww=np.array([1.,0.,0.]);loops=[firstloop[oi]]*3;mi=0
  else:
   nearest,norm,ti,dist=tree.find_nearest(Vector(p));assert nearest is not None;ii=tris[ti];ww=barycentric(np.array(nearest),*dw[ii]);loops=tri_loops[ti];mi=tri_material[ti]
  sources.append(ii);weights.append(ww);newweights.append(mix_weights(gw,ii,ww));sample_mats.append(mi)
  for n in uvs:newuv[n].append(np.sum(uvs[n][loops]*ww[:,None],axis=0))
 data=bpy.data.meshes.new(old.name+'_constrained_fit');data.from_pydata(alllocal,[],faces);data.update()
 for m in old.materials:data.materials.append(m)
 for p in data.polygons:p.use_smooth=True;p.material_index=sample_mats[p.vertices[0]]
 for n,values in newuv.items():
  u=data.uv_layers.new(name=n);u.data.foreach_set('uv',np.array([values[l.vertex_index] for l in data.loops],np.float32).ravel())
 donor.data=data;restore_groups(donor,gn,newweights)
 for name,indices in [('H04_NativeNeckBoundary',list(range(native_count))),('H04_ExactTargetSeam',top_ring),('H04_RebuiltTransition',list(range(native_count,len(verts))))]:
  g=donor.vertex_groups.get(name) or donor.vertex_groups.new(name=name);g.add(indices,1.,'REPLACE')
 # Rebuilt geometry uses geometric smooth normals; seam normal transition is a later step.
 donor['h04_fit_source_vertex_ids']=[bottomids[j] if j<native_count else -1 for j in range(len(verts))]
 for stale in ['h04_h03_vertex_ids','h04_h03_polygon_ids']:
  if stale in donor:del donor[stale]
 for name in ['H04_OfficialCut']:
  if name in donor.vertex_groups:donor.vertex_groups.remove(donor.vertex_groups[name])
 bpy.context.view_layer.update();actual=world(donor,array(data.vertices));distances=np.linalg.norm(actual[top_ring]-top,axis=1)
 assert distances.max()<job['seamToleranceWorld'] and np.array_equal(array(data.vertices)[:native_count],dc[bottomids])
 cross=np.cross(actual[np.array(faces)[:,1]]-actual[np.array(faces)[:,0]],actual[np.array(faces)[:,2]]-actual[np.array(faces)[:,0]]);areas=np.linalg.norm(cross,axis=1)*.5;assert areas.min()>job['minimumTriangleAreaWorld']
 for obj in bpy.context.scene.objects:
  obj.hide_select=obj!=donor;obj.lock_location=(obj!=donor,)*3;obj.lock_rotation=(obj!=donor,)*3;obj.lock_scale=(obj!=donor,)*3
 bpy.ops.object.select_all(action='DESELECT');donor.hide_set(False);donor.select_set(True);bpy.context.view_layer.objects.active=donor
 bpy.context.scene['h04_stage']='Constrained official-only seam candidate; native rim fixed; source front edge splices only; no join/weld'
 report={'schema':'kkchara.headmod.constrained-seam-report.v19','status':'BUILT_H04_CONSTRAINED_SEAM_CANDIDATE','inputBlend':str(inp),'outputBlend':str(out),'job':str(args.job),'targetOldVertices':count,'targetOldKeyPayload':before,'targetNewVertices':len(target.data.vertices),'targetFrontEdgeSplices':splices,'targetChangedPolygons':changed_polys,'targetCanonicalSeam':topids,'officialTopSeam':top_ring,'nativeOldIndices':bottomids,'nativeNewIndices':list(range(native_count)),'officialBackMidlineAliases':aliases,'officialSourceTriangles':sources,'officialSourceWeights':np.array(weights).tolist(),'officialSourceUVs':{n:np.array(v).tolist() for n,v in newuv.items()},'officialVertices':len(verts),'officialPolygons':len(faces),'pairedSeamMaximumDistanceWorld':float(distances.max()),'minimumTriangleAreaWorld':float(areas.min()),'originalTargetPositionsMoved':0,'officialOriginalGeometry':'Only native attachment rim retained; transition surface rebuilt from explicit top/native loops and accepted posterior curve.','seamWeightsCleaned':False,'seamNormalsBlended':False,'joinedOrWelded':False,'userAccepted':False,'elapsedSeconds':time.perf_counter()-start}
 report.update({'intermediateFractionsUsed':fractions,'posteriorProfileQuality':profile_quality,'posteriorProfileVertexIndices':[ring[0] for ring in rings],'builder':str(Path(__file__).resolve()),'builderSha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()})
 out.parent.mkdir(parents=True,exist_ok=True);bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True);report['outputSha256']=hashlib.sha256(out.read_bytes()).hexdigest();reportpath.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({k:report[k] for k in ['status','officialVertices','officialPolygons','pairedSeamMaximumDistanceWorld','minimumTriangleAreaWorld','elapsedSeconds']}))
if __name__=='__main__':main()
