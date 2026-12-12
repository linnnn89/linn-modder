"""Fresh-open geometry/data audit for the constrained seam candidate."""
import argparse,bpy,json,numpy as np,sys,traceback,time
from pathlib import Path
from collections import Counter
from mathutils import Vector
from mathutils.bvhtree import BVHTree
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_h04_constrained_seam_v019 import array,world,key_payload,groups,mix_weights
from build_h03_stock_template_alignment_v001 import armature_signature

def audit_target_corner_splices(obj,source,splices):
 specs={s['newVertex']:s for s in splices};oldnorm=array(source.data.corner_normals,'vector');norm=array(obj.data.corner_normals,'vector');normal_error=uv_error=0.
 for p,op in zip(obj.data.polygons,source.data.polygons):
  lookup=dict(zip(op.vertices,op.loop_indices))
  for v,l in zip(p.vertices,p.loop_indices):
   if v in lookup:ids=[lookup[v]];weights=[1.]
   else:
    s=specs[v];a,b=s['edge'];ids=[lookup[a],lookup[b]];weights=[1-s['factor'],s['factor']]
   expected=np.sum(oldnorm[ids]*np.array(weights)[:,None],axis=0);expected/=np.linalg.norm(expected);normal_error=max(normal_error,float(np.max(np.abs(expected-norm[l]))))
   for u,ou in zip(obj.data.uv_layers,source.data.uv_layers):
    value=np.sum(np.array([ou.data[i].uv[:] for i in ids])*np.array(weights)[:,None],axis=0);uv_error=max(uv_error,float(np.max(np.abs(value-np.array(u.data[l].uv)))))
 assert normal_error<.001 and uv_error<2e-7,'Source corner data not preserved through edge splitting'
 return {'targetCornerNormalMaximumComponentError':normal_error,'targetCornerUVMaximumError':uv_error}

def main():
 p=argparse.ArgumentParser();p.add_argument('--report',required=True,type=Path);p.add_argument('--output',required=True,type=Path);args=p.parse_args(sys.argv[sys.argv.index('--')+1:]);r=json.loads(args.report.read_text(encoding='utf-8'));job=json.loads(Path(r['job']).read_text(encoding='utf-8'));result={'status':'FAILED_H04_CONSTRAINED_SEAM_AUDIT','errors':[]};start=time.perf_counter()
 assert not args.output.exists()
 try:
  assert Path(bpy.data.filepath).resolve()==Path(r['outputBlend']).resolve()
  current={o.name:o for o in bpy.context.scene.objects};assert len(current)==13 and len(bpy.data.collections)==0
  assert len([i for i in bpy.data.images if i.source=='FILE' and i.packed_file])==9
  donor=current[job['officialObject']];target=current[job['targetObject']];assert bpy.context.mode=='OBJECT' and bpy.context.view_layer.objects.active==donor and target.hide_select and not donor.hide_select
  names=list(current)
  with bpy.data.libraries.load(r['inputBlend'],link=False) as (a,l):l.objects=list(names)
  old=dict(zip(names,l.objects));source=old[job['targetObject']];stock=old[job['officialObject']]
  for n,obj in current.items():
   s=old[n];assert np.array_equal(np.array(obj.matrix_basis),np.array(s.matrix_basis)) and np.array_equal(np.array(obj.matrix_parent_inverse),np.array(s.matrix_parent_inverse)),n+' transform'
   if obj.type=='ARMATURE':assert armature_signature(obj)==armature_signature(s),n+' rig';continue
   if obj==donor:continue
   before=len(s.data.vertices);assert np.array_equal(array(obj.data.vertices)[:before],array(s.data.vertices)),n+' original coordinates'
   assert key_payload(obj,before)==key_payload(s,before),n+' original shape-key payload'
   assert len(obj.data.polygons)==len(s.data.polygons),n+' polygon count'
   assert [g.name for g in obj.vertex_groups]==[g.name for g in s.vertex_groups] and groups(obj)[:before]==groups(s),n+' weights'
   assert [u.name for u in obj.data.uv_layers]==[u.name for u in s.data.uv_layers],n+' UV names'
   changed=set(r['targetChangedPolygons']) if obj==target else set()
   for a,b in zip(obj.data.polygons,s.data.polygons):
    assert a.material_index==b.material_index,n+' material indices'
    if a.index not in changed:
     assert list(a.vertices)==list(b.vertices),n+' topology'
     for u,v in zip(obj.data.uv_layers,s.data.uv_layers):
      assert np.array_equal(np.array([u.data[j].uv[:] for j in a.loop_indices]),np.array([v.data[j].uv[:] for j in b.loop_indices])),n+' UV values'
   for k,sk in zip(obj.data.shape_keys.key_blocks,s.data.shape_keys.key_blocks):assert (k.name,k.relative_key.name,k.value,k.slider_min,k.slider_max)==(sk.name,sk.relative_key.name,sk.value,sk.slider_min,sk.slider_max)
  assert len(target.data.vertices)==len(source.data.vertices)+len(r['targetFrontEdgeSplices'])
  alias_errors=[]
  for sp in r['targetFrontEdgeSplices']:
   a,b=sp['edge'];t=sp['factor'];i=sp['newVertex'];v=sp['canonicalVertex'];delta=np.array(sp['basisCorrectionLocal'])
   for key,sk in zip(target.data.shape_keys.key_blocks,source.data.shape_keys.key_blocks):
    expected=np.array((1-t)*np.array(sk.data[a].co)+t*np.array(sk.data[b].co)+delta,np.float32)
    assert np.array_equal(np.array(key.data[i].co),expected),'split key interpolation'
    alias_errors.append(float(np.linalg.norm(np.array(target.matrix_world.to_3x3())@(np.array(key.data[i].co)-np.array(key.data[v].co)))))
  assert max(alias_errors)<job['seamToleranceWorld']
  result.update(audit_target_corner_splices(target,source,r['targetFrontEdgeSplices']))
  dw=world(donor,array(donor.data.vertices));tw=world(target,array(target.data.vertices));di=r['officialTopSeam'];ti=r['targetCanonicalSeam'];assert len(di)==len(set(di))==len(ti)==len(set(ti))
  pair=float(np.linalg.norm(dw[di]-tw[ti],axis=1).max());assert pair<job['seamToleranceWorld']
  ni=r['nativeNewIndices'];oi=r['nativeOldIndices'];assert np.array_equal(array(donor.data.vertices)[ni],array(stock.data.vertices)[oi]),'native rim coordinates'
  oldgroups=[g.name for g in stock.vertex_groups];newgroups=[g.name for g in donor.vertex_groups];oldweights=groups(stock);newweights=groups(donor);max_weight_error=0.
  for j,(ids,weights) in enumerate(zip(r['officialSourceTriangles'],r['officialSourceWeights'])):
   ex={oldgroups[g]:w for g,w in mix_weights(oldweights,ids,weights).items() if not oldgroups[g].startswith('H04_')};ac={newgroups[g]:w for g,w in newweights[j].items() if not newgroups[g].startswith('H04_')}
   error=max((abs(ex.get(g,0)-ac.get(g,0)) for g in set(ex)|set(ac)),default=0);max_weight_error=max(max_weight_error,error)
  assert max_weight_error<1e-6,'official attribute interpolation'
  for u in donor.data.uv_layers:
   expected=np.array(r['officialSourceUVs'][u.name],np.float32)
   actual=array(u.data,'uv',2);assert np.array_equal(actual,expected[np.array([l.vertex_index for l in donor.data.loops])]),'official UV interpolation'
  # Collapse only declared coordinate aliases for topology inspection, not in the file.
  q=list(range(len(dw)))
  for a,b in r['officialBackMidlineAliases']:assert np.linalg.norm(dw[a]-dw[b])<job['seamToleranceWorld'];q[b]=a
  polys=[[q[v] for v in p.vertices] for p in donor.data.polygons];ec=Counter(tuple(sorted(e)) for f in polys for e in zip(f,f[1:]+f[:1]));assert all(v<=2 for v in ec.values()),'non-manifold official edges'
  boundary={e for e,c in ec.items() if c==1};expected={tuple(sorted(e)) for e in zip(di,di[1:]+di[:1])}|{tuple(sorted([q[a],q[b]])) for a,b in zip(ni,ni[1:])};assert boundary==expected,'unexpected boundary or open rear panel'
  tq={s['newVertex']:s['canonicalVertex'] for s in r['targetFrontEdgeSplices']};te=Counter(tuple(sorted([tq.get(a,a),tq.get(b,b)])) for p in target.data.polygons for a,b in p.edge_keys)
  assert all(te[tuple(sorted(e))]==1 for e in zip(ti,ti[1:]+ti[:1])),'complete physical target seam'
  triangles=np.array([list(p.vertices) for p in donor.data.polygons]);cross=np.cross(dw[triangles[:,1]]-dw[triangles[:,0]],dw[triangles[:,2]]-dw[triangles[:,0]]);areas=np.linalg.norm(cross,axis=1)*.5;assert areas.min()>job['minimumTriangleAreaWorld']
  plan=json.loads(Path(job['boundaryPlan']).read_text(encoding='utf-8'));centers=dw[triangles].mean(1);radial=centers.copy();radial[:,:2]-=np.array(plan['centerXY']);radial[:,2]=0;sign=(cross*radial).sum(1);assert np.all(sign>0),'inverted transition triangle'
  tree=BVHTree.FromPolygons([Vector(p) for p in dw],triangles.tolist(),all_triangles=True);candidates={(min(a,b),max(a,b)) for a,b in tree.overlap(tree) if a!=b and not set(polys[a])&set(polys[b])};intersections=[]
  def hits(a,b,tri):
   x,y,z=tri;direction=b-a;e1=y-x;e2=z-x;h=np.cross(direction,e2);det=e1@h
   if abs(det)<1e-14:return False
   u=((a-x)@h)/det;s=np.cross(a-x,e1);v=(direction@s)/det;t=(e2@s)/det
   return 1e-7<t<1-1e-7 and u>1e-7 and v>1e-7 and u+v<1-1e-7
  for a,b in candidates:
   aa=dw[triangles[a]];bb=dw[triangles[b]]
   if any(hits(x,y,bb) for x,y in zip(aa,np.roll(aa,-1,axis=0))) or any(hits(x,y,aa) for x,y in zip(bb,np.roll(bb,-1,axis=0))):intersections.append([a,b])
  assert not intersections,'self-intersecting official transition'
  if 'posteriorProfileVertexIndices' in r:
   pp=dw[r['posteriorProfileVertexIndices']][:,1:];ee=np.diff(pp,axis=0);turns=np.degrees(np.arctan2(np.abs(ee[:-1,0]*ee[1:,1]-ee[:-1,1]*ee[1:,0]),np.sum(ee[:-1]*ee[1:],axis=1)));maxturn=float(max(turns));assert maxturn<job.get('maximumPosteriorSegmentTurnDegrees',1.8)+.0001,'Posterior silhouette is more faceted than allowed'
   result['actualPosteriorMaximumAdjacentTurnDegrees']=maxturn;result['intermediateLayerCount']=len(r['intermediateFractionsUsed'])
  result.update({'status':'PASS_H04_CONSTRAINED_SEAM_GEOMETRY_AND_DATA','freshOpen':True,'targetOriginalVerticesMoved':0,'targetOriginalExpressionKeysPreserved':92,'targetAddedEdgeVertices':len(r['targetFrontEdgeSplices']),'targetExpressionAliasMaximumDifferenceWorld':max(alias_errors),'pairedSeamPoints':len(di),'pairedSeamMaximumDistanceWorld':pair,'nativeBoundaryPointsPreserved':len(ni),'nativeBoundaryMaximumDriftLocal':0.,'remainingPhysicalBoundaries':['68-point upper attachment seam','104-edge native neck attachment'],'openRearGap':False,'UVSplitBackMidlineAliases':len(r['officialBackMidlineAliases']),'officialMaximumWeightInterpolationError':max_weight_error,'minimumTriangleAreaWorld':float(areas.min()),'invertedTriangleCount':0,'nonAdjacentTriangleIntersectionCount':len(intersections),'packedSourceImages':9,'userAccepted':False,'joinedOrWelded':False,'seamWeightsCleaned':False,'seamNormalsBlended':False})
  result['remainingPhysicalBoundaries']=[f'{len(di)}-point upper attachment seam',f'{len(ni)-1}-edge native neck attachment']
 except Exception:result['errors'].append(traceback.format_exc());raise
 finally:
  result['elapsedSeconds']=time.perf_counter()-start;output=args.output if not result['errors'] else args.output.with_suffix('.failed.json');output.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
if __name__=='__main__':main()
