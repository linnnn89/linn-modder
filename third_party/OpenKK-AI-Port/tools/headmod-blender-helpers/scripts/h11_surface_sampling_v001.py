"""Complete sclera coverage and carrier protrusion sampling for H11 neutral fit."""
import bpy,math
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from build_h05_standard_uv_bind_v002 import evaluated_world

VIEWS=[('front',(0,-1,0)),('left50',(-math.sin(math.radians(50)),-math.cos(math.radians(50)),0)),('right50',(math.sin(math.radians(50)),-math.cos(math.radians(50)),0)),('left65',(-math.sin(math.radians(65)),-math.cos(math.radians(65)),0)),('right65',(math.sin(math.radians(65)),-math.cos(math.radians(65)),0)),('high',(0,-1,.6)),('low',(0,-1,-.6))]
def tree(points,polys):return BVHTree.FromPolygons(points.tolist(),polys,all_triangles=False,epsilon=0.)
def hitdepth(t,start,direction):
 h=t.ray_cast(start,direction,2.);return h[3] if h[0] is not None else float('inf')
def prepare(face,side,resolution=80,margin=.016):
 co=evaluated_world(face);m=face.data;sgn=1 if side=='L' else -1
 whitepolys=[tuple(p.vertices) for p in m.polygons if m.materials[p.material_index].name=='sirome' and co[list(p.vertices),0].mean()*sgn>0]
 skinpolys=[tuple(p.vertices) for p in m.polygons if m.materials[p.material_index].name in ['face01','黑眼圈','eyeline']]
 white=tree(co,whitepolys);skin=tree(co,skinpolys);wv=co[sorted({v for p in whitepolys for v in p})];out={}
 for name,view in VIEWS:
  d=-Vector(view).normalized();u=d.cross(Vector((0,0,1))).normalized();up=u.cross(d).normalized();xy=np.column_stack([wv@np.asarray(u),wv@np.asarray(up)]);lo=xy.min(0)-margin;hi=xy.max(0)+margin
  starts=[];sw=[];ss=[]
  for x in np.linspace(lo[0],hi[0],resolution):
   for y in np.linspace(lo[1],hi[1],resolution):
    start=u*float(x)+up*float(y)-d*.6;starts.append(start);sw.append(hitdepth(white,start,d));ss.append(hitdepth(skin,start,d))
  sw=np.asarray(sw);ss=np.asarray(ss);visible=np.isfinite(sw)&(ss>=sw)
  out[name]={'starts':starts,'direction':d,'white':sw,'skin':ss,'visible':visible,'bounds':[lo.tolist(),hi.tolist()],'resolution':resolution,'u':np.asarray(u),'up':np.asarray(up)}
 return out
def evaluate(points,polys,prepared,details=False):
 pt=tree(points,polys);out={}
 for name,row in prepared.items():
  dp=np.asarray([hitdepth(pt,s,row['direction']) for s in row['starts']]);dw=row['white'];ds=row['skin'];vis=row['visible'];ph=np.isfinite(dp);covered=vis&ph&(dp<dw);wrong=vis&ph&(dp>=dw);missing=vis&~ph
  skinfirst=np.isfinite(ds)&(ds<dw);protrude=ph&skinfirst&(dp<ds-1e-7);outside=ph&~np.isfinite(dw)&(dp<ds-1e-7)
  count=int(vis.sum());gaps=dw[covered]-dp[covered];xy=np.column_stack([points@row['u'],points@row['up']]);bounds=row['bounds'];inside=bool(np.all(xy.min(0)>np.asarray(bounds[0])) and np.all(xy.max(0)<np.asarray(bounds[1])))
  out[name]={'visibleScleraSamples':count,'coveredInFront':int(covered.sum()),'missingCarrier':int(missing.sum()),'carrierBehindWhite':int(wrong.sum()),'coveragePercent':100*int(covered.sum())/count if count else 0.,'carrierInFrontOfSkin':int(protrude.sum()),'carrierOutsideWhiteUnoccluded':int(outside.sum()),'minimumFrontClearance':float(gaps.min()) if len(gaps) else None,'carrierProjectionInsideSampleBounds':inside}
  if details:out[name]['samplesPerGrid']=len(dp)
 return out
