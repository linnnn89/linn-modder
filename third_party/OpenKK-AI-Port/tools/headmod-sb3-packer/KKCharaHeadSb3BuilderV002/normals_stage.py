"""Opt-in relative expression shading repair; UnityPy reads, SB3 writes."""
from pathlib import Path
import json
import struct
import sys
import numpy as np
from head_builder import require, keys, path, dump, run, quote

ROOT = Path(__file__).resolve().parent


def load_job(filename, output_override=None, check_files=True):
    filename = Path(filename).resolve(); j = json.loads(filename.read_text(encoding='utf-8-sig'))
    required = ['schema','name','sourceBundle','outputDirectory','outputBundleName','bundleDirectory','meshNames','sb3Root','readerPython']
    keys(j,required,required,'normals job'); require(j['schema']=='kkchara.head-relative-shading.v1','Unsupported shading schema')
    for k in ('sourceBundle','sb3Root','readerPython'): j[k]=path(j[k],filename.parent)
    j['outputDirectory']=str(Path(output_override).resolve()) if output_override else path(j['outputDirectory'],filename.parent)
    require(j['meshNames'] and len(j['meshNames'])==len(set(j['meshNames'])),'Explicit unique mesh names required')
    require(Path(j['outputBundleName']).name==j['outputBundleName'] and not any(c in j['outputBundleName'] for c in '/\\'),'Plain output bundle name required')
    directory = Path(j['bundleDirectory'])
    require(not directory.is_absolute() and not directory.drive and '..' not in directory.parts and directory.parts and directory.parts[0] == 'abdata', 'bundleDirectory must stay under output/abdata')
    if check_files:
        for p in [j['sourceBundle'],j['readerPython'],str(Path(j['sb3Root'])/'SB3UtilityScript.exe')]: require(Path(p).is_file(),'Input missing: '+p)
    return j


def plan(j):
    return dict(status='PLANNED_NOT_EXECUTED',source=j['sourceBundle'],meshes=j['meshNames'],
                policy='relative-geometry-preserve-basis',output=j['outputDirectory'],positionsChanged=False)


def unit(v, fallback):
    lengths=np.linalg.norm(v,axis=1); good=np.isfinite(lengths)&(lengths>1e-12)
    result=np.array(fallback,copy=True);result[good]=v[good]/lengths[good,None]
    require(np.isfinite(result).all(),'Nonfinite normal/tangent');return result


def geometric_normals(p,tri,fallback):
    faces=np.cross(p[tri[:,1]]-p[tri[:,0]],p[tri[:,2]]-p[tri[:,0]])
    sums=np.zeros_like(p)
    for corner in range(3):np.add.at(sums,tri[:,corner],faces)
    return unit(sums,fallback)


def tangent_field(p,uv,tri,normals):
    e1=p[tri[:,1]]-p[tri[:,0]];e2=p[tri[:,2]]-p[tri[:,0]]
    d1=uv[tri[:,1]]-uv[tri[:,0]];d2=uv[tri[:,2]]-uv[tri[:,0]]
    det=d1[:,0]*d2[:,1]-d1[:,1]*d2[:,0];valid=np.abs(det)>1e-12;ts=np.zeros_like(e1)
    ts[valid]=(e1[valid]*d2[valid,1,None]-e2[valid]*d1[valid,1,None])/det[valid,None]
    acc=np.zeros_like(p)
    for corner in range(3):np.add.at(acc,tri[:,corner],ts)
    acc-=normals*(normals*acc).sum(1)[:,None]
    axes=np.eye(3)[np.argmin(abs(normals),axis=1)];fallback=np.cross(normals,axes)
    fallback/=np.linalg.norm(fallback,axis=1)[:,None]
    return unit(acc,fallback)


def reconstruct(p,n,tan,uv,tri,displacements):
    require(np.isfinite(p).all() and np.isfinite(n).all() and np.all(np.linalg.norm(n,axis=1)>1e-8),'Invalid Basis geometry/normals')
    base_geom=geometric_normals(p,tri,n);base_t=tangent_field(p,uv,tri,n)
    bad=~np.isfinite(tan).all(axis=1)|(np.linalg.norm(tan[:,:3],axis=1)<1e-8)
    fixed=tan.copy();fixed[bad,:3]=base_t[bad]
    fixed[bad,3]=np.where(np.isfinite(tan[bad,3])&(abs(tan[bad,3])>.5),np.sign(tan[bad,3]),-1)
    result=[];static_counts=[]
    for dp in displacements:
        require(np.isfinite(dp).all(),'Nonfinite expression displacement')
        gp=geometric_normals(p+dp,tri,n);target_n=unit(n+gp-base_geom,n);dn=target_n-n
        gt=tangent_field(p+dp,uv,tri,target_n);target_t=fixed[:,:3]+gt-base_t
        target_t-=target_n*(target_n*target_t).sum(1)[:,None]
        dt=unit(target_t,fixed[:,:3])-fixed[:,:3]
        static=np.linalg.norm(gp-base_geom,axis=1)<1e-12
        dn[static]=0;dt[static&(np.linalg.norm(gt-base_t,axis=1)<1e-12)]=0
        result.append(np.concatenate([dn,dt],axis=1).astype('<f4'));static_counts.append(int(static.sum()))
    return fixed,bad,np.concatenate(result),static_counts


def read_meshes(bundle,names):
    import UnityPy
    env=UnityPy.load(str(bundle));found={}
    for obj in env.objects:
        if obj.type.name!='Mesh':continue
        m=obj.read()
        if m.m_Name in names and m.m_Shapes.shapes:
            require(m.m_Name not in found,'Ambiguous Mesh name: '+m.m_Name);found[m.m_Name]=obj
    require(set(found)==set(names),'Missing requested Mesh');return env,found


def prepare(j):
    from UnityPy.helpers.MeshHelper import MeshHandler
    out=Path(j['outputDirectory']);patches=out/'patches';patches.mkdir()
    _,objects=read_meshes(j['sourceBundle'],j['meshNames']);reports=[]
    for name,obj in objects.items():
        tree=obj.read_typetree();sh=tree['m_Shapes'];h=MeshHandler(obj.read());h.process()
        p=np.array(h.m_Vertices,float);n=np.array(h.m_Normals,float);tan=np.array(h.m_Tangents,float);uv=np.array(h.m_UV0,float)
        tri=np.concatenate([np.array(t,int) for t in h.get_triangles()]);dps=[]
        require(sh['shapes'],'Selected mesh has no expression frames: '+name)
        cursor=0
        for frame in sh['shapes']:
            require(frame['firstVertex']==cursor,'Frame ranges must be contiguous and ordered')
            cursor+=frame['vertexCount']
            rows=sh['vertices'][frame['firstVertex']:frame['firstVertex']+frame['vertexCount']]
            require(len(rows)==len(p) and all(v['index']==i for i,v in enumerate(rows)),'Only dense frame-index layout supported')
            dps.append(np.array([[v['vertex'][k] for k in 'xyz'] for v in rows]))
        fixed,bad,deltas,static=reconstruct(p,n,tan,uv,tri,dps)
        require(len(deltas)==len(sh['vertices']),'Frame ranges must cover the full delta array')
        payload=bytearray(struct.pack('<Iqiii',0x484E5231,obj.path_id,len(p),len(deltas),int(bad.sum())))
        for i in np.flatnonzero(bad):payload.extend(struct.pack('<i4f',int(i),*fixed[i]))
        payload.extend(deltas.tobytes());(patches/(str(obj.path_id)+'.meshpatch')).write_bytes(payload)
        reports.append(dict(mesh=name,pathID=obj.path_id,frames=len(dps),repairedBasisTangents=int(bad.sum()),staticNeighborhoods=static))
    dump(out/'prepared.json',dict(meshes=reports))


def verify(j):
    out=Path(j['outputDirectory']);old,src=read_meshes(j['sourceBundle'],j['meshNames'])
    new,dst=read_meshes(out/j['bundleDirectory']/j['outputBundleName'],j['meshNames'])
    old_objects={o.path_id:o for o in old.objects};new_objects={o.path_id:o for o in new.objects}
    require(old_objects.keys()==new_objects.keys(),'Serialized object set changed')
    selected={o.path_id for o in src.values()};unchanged=0
    for pid,obj in old_objects.items():
        if pid not in selected:
            require(obj.get_raw_data()==new_objects[pid].get_raw_data(),'Unrelated serialized object changed');unchanged+=1
    for name,obj in src.items():
        before=obj.read_typetree();after=dst[name].read_typetree()
        require(obj.path_id==dst[name].path_id,'Mesh identity changed')
        payload=(out/'patches'/(str(obj.path_id)+'.meshpatch')).read_bytes()
        magic,pid,nv,nd,nt=struct.unpack_from('<Iqiii',payload)
        # Header is 4+8+4+4+4 = 24 bytes.
        offset=24+nt*20
        expected=np.frombuffer(payload,dtype='<f4',offset=offset).reshape(nd,6)
        actual=np.array([[v[k][a] for k in ('normal','tangent') for a in 'xyz'] for v in after['m_Shapes']['vertices']],dtype='<f4')
        require(np.array_equal(actual,expected),'Saved relative shading differs from patch')
        for a,b in zip(after['m_Shapes']['vertices'],before['m_Shapes']['vertices']): a['normal']=b['normal'];a['tangent']=b['tangent']
        # Only declared invalid Basis tangent components may change in vertex bytes.
        vd=after['m_VertexData'];original=before['m_VertexData'];raw=bytearray(vd['m_DataSize']);oldraw=bytes(original['m_DataSize'])
        from UnityPy.helpers.MeshHelper import MeshHandler
        h=MeshHandler(dst[name].read());h.process()
        vertex_data=dst[name].read().m_VertexData
        channel=vertex_data.m_Channels[7]
        streams=vertex_data.m_Streams or h.get_streams(vertex_data.m_Channels, vertex_data.m_VertexCount)
        stream=streams[channel.stream]
        for i in range(nt):
            record=struct.unpack_from('<i4f',payload,24+20*i);v=record[0]
            require(np.allclose(h.m_Tangents[v],record[1:],atol=0,rtol=0),'Saved Basis tangent mismatch')
            start=int(stream.offset)+v*int(stream.stride)+channel.offset
            raw[start:start+16]=oldraw[start:start+16]
        vd['m_DataSize']=list(raw) if isinstance(original['m_DataSize'],list) else bytes(raw)
        require(after==before,'Protected Mesh fields changed: '+name)
    dump(out/'verified.json',dict(status='PASS_RELATIVE_SHADING_SAVED_PAYLOAD',unchangedObjects=unchanged,positionsUVWeightsAndBindingsPreserved=True))


def build(j):
    out=Path(j['outputDirectory']);require(not out.exists(),'Refusing existing output directory');out.mkdir(parents=True)
    bundle=out/j['bundleDirectory']/j['outputBundleName'];bundle.parent.mkdir(parents=True,exist_ok=True)
    job=out/'resolved-job.json';dump(job,j);result=dict(status='RUNNING')
    try:
        run([j['readerPython'],__file__,'prepare',job],out/'prepare.log')
        run(['powershell.exe','-NoProfile','-File',ROOT/'compile_relative_shading.ps1','-Sb3Root',j['sb3Root'],'-OutputDll',out/'RelativeShading.dll'],out/'compile.log')
        header='\n'.join(['LoadPlugin(PluginDirectory+"UnityPlugin.dll")','LoadPlugin(PluginDirectory+"SB3UtilityPlugins.dll")','LoadPlugin('+quote(out/'RelativeShading.dll')+')'])
        body='\nhead=OpenUnity3d(path='+quote(j['sourceBundle'])+')\nApplyHeadRelativeShading(parser=head,patchDirectory='+quote(out/'patches')+',reportPath='+quote(out/'native-patch.json')+')\nSaveHeadRelativeShading(parser=head,path='+quote(bundle)+')\n'
        script=out/'patch.sb3.txt';script.write_text(header+body,encoding='utf-8')
        run([Path(j['sb3Root'])/'SB3UtilityScript.exe',script],out/'native.log',j['sb3Root'])
        require((out/'native-patch.json').is_file() and bundle.is_file(),'Native patch/save incomplete')
        reopen=out/'reopen.sb3.txt';reopen.write_text(header+'\nhead=OpenUnity3d(path='+quote(bundle)+')\nVerifyHeadRelativeShading(parser=head,patchDirectory='+quote(out/'patches')+',reportPath='+quote(out/'native-reopen.json')+')\n',encoding='utf-8')
        run([Path(j['sb3Root'])/'SB3UtilityScript.exe',reopen],out/'reopen.log',j['sb3Root'])
        require((out/'native-reopen.json').is_file(),'Fresh native verification incomplete')
        run([j['readerPython'],__file__,'verify',job],out/'verify.log')
        result.update(status='READY_FOR_RELATIVE_SHADING_REVIEW',bundle=str(bundle),runtimeVerified=False,visualAccepted=False)
    except Exception as error:
        result.update(status='FAILED',error=str(error));raise
    finally:dump(out/'build-result.json',result)
    return result


if __name__=='__main__':
    j=json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig'))
    {'prepare':prepare,'verify':verify}[sys.argv[1]](j)
