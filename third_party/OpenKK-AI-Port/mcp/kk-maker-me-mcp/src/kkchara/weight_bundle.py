"""Write runtime weight-only patches into the original Unity 5.x Mesh, then a derivative zipmod."""
from __future__ import annotations
import argparse
import copy
import json
from pathlib import Path
import struct
import zipfile
from .weight_control import read_baseline, read_patch, sha


def load_export(path):
    meta=json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if meta.get('schema')!='kkchara.weight-session.v1' or not meta.get('patchPath'):
        raise ValueError('A weight-export metadata file is required')
    for key in ('baseline','patch'):
        if sha(Path(meta[key+'Path']).read_bytes()).lower()!=meta[key+'Sha256'].lower():
            raise ValueError(key+' checksum mismatch')
    baseline=read_baseline(meta['baselinePath'])
    nv,patch=read_patch(meta['patchPath'],baseline['boneCount'])
    if nv!=baseline['vertexCount'] or not patch:
        raise ValueError('Vertex count mismatch or empty patch')
    return meta,baseline,patch


def same_floats(a,b,tolerance=1e-7):
    return len(a)==len(b) and all(abs(x-y)<=tolerance for x,y in zip(a,b))


def skin_row(row):
    return tuple(row[f'boneIndex[{i}]'] for i in range(4))+tuple(row[f'weight[{i}]'] for i in range(4))


def equivalent_weight(a,b):
    # Unity may reorder the four lanes; vertex and bone palette order must still match exactly.
    da={i:w for i,w in zip(a[:4],a[4:]) if w>0}
    db={i:w for i,w in zip(b[:4],b[4:]) if w>0}
    return da.keys()==db.keys() and all(abs(da[k]-db[k])<=1e-7 for k in da)


def verify_mesh(obj,meta,baseline,patch):
    from UnityPy.helpers.MeshHelper import MeshHandler
    tree=obj.read_typetree()
    if 'm_Skin' not in tree or len(tree['m_Skin'])!=baseline['vertexCount']:
        raise ValueError('Legacy m_Skin layout/vertex count differs')
    if tree.get('m_MeshCompression',0)!=0:
        raise ValueError('Compressed mesh is unsupported for weight-only editing')
    binds=[[m[f'e{r}{c}'] for r in range(4) for c in range(4)] for m in tree['m_BindPose']]
    if len(binds)!=baseline['boneCount'] or any(not same_floats(a,b,1e-6) for a,b in zip(binds,baseline['bindposes'])):
        raise ValueError('Bindpose/palette order differs')
    names=meta['boneNames']
    if len(names)!=baseline['boneCount']:
        raise ValueError('Bone palette count differs')
    required={i for row in list(baseline['skin'])+list(patch.values()) for i,w in zip(row[:4],row[4:]) if w>0}
    # Imported SB3 hashes can describe old paths. The actual SMR m_Bones PPtrs own the skin ABI.
    objects=obj.assets_file.objects
    palettes=[]
    for renderer in objects.values():
        if renderer.type.name!='SkinnedMeshRenderer':continue
        rt=renderer.read_typetree(); ref=rt['m_Mesh']
        if ref['m_FileID']!=0 or ref['m_PathID']!=obj.path_id:continue
        palette=[]
        for ref in rt['m_Bones']:
            if ref['m_PathID']==0:palette.append(None);continue
            if ref['m_FileID']!=0 or ref['m_PathID'] not in objects:raise ValueError('External/unresolved palette reference')
            transform=objects[ref['m_PathID']].read_typetree(); go=transform['m_GameObject']
            if go['m_FileID']!=0 or go['m_PathID'] not in objects:raise ValueError('Unresolved bone GameObject')
            palette.append(objects[go['m_PathID']].read_typetree()['m_Name'])
        palettes.append(palette)
    if not palettes or any(len(p)!=len(names) for p in palettes):raise ValueError('No complete serialized Renderer palette')
    for i,name in enumerate(names):
        if name is None and i in required:
            raise ValueError('Required runtime bone is null')
        if name is not None and any(p[i]!=name for p in palettes):
            raise ValueError('Runtime/serialized bone index identity differs at '+str(i))
    mesh=obj.read(); handler=MeshHandler(mesh);handler.process()
    if len(handler.m_Vertices)!=baseline['vertexCount'] or any(not same_floats(a,b) for a,b in zip(handler.m_Vertices,baseline['vertices'])):
        raise ValueError('Rest positions/vertex order differ; posed geometry is never substituted')
    subs=tree['m_SubMeshes']
    if len(subs)!=len(baseline['submeshes']): raise ValueError('Submesh count differs')
    width=4 if tree.get('m_IndexFormat')==1 or tree.get('m_Use16BitIndices') is False else 2
    for sub,rest in zip(subs,baseline['submeshes']):
        first=sub['firstByte']//width; count=sub['indexCount']
        indices=list(handler.m_IndexBuffer[first:first+count])
        if sub['topology']!=rest['topology'] or indices!=rest['indices']:
            raise ValueError('Submesh topology/index order differs')
    if any(not equivalent_weight(skin_row(a),b) for a,b in zip(tree['m_Skin'],baseline['skin'])):
        raise ValueError('Original weights differ from captured baseline')
    return tree


def patch_bundle(source_bytes,exports, *, targets=None):
    import UnityPy
    env=UnityPy.load(source_bytes)
    before={(obj.assets_file.name,obj.path_id):(obj.type.name,obj.get_raw_data()) for obj in env.objects}
    replacements={}; receipts=[]
    for ordinal,export in enumerate(exports):
        meta,baseline,patch=load_export(export); matches=[]; reasons=[]
        for obj in env.objects:
            if obj.type.name!='Mesh': continue
            key=(obj.assets_file.name,obj.path_id)
            if targets and targets[ordinal] and key!=tuple(targets[ordinal]):continue
            try:tree=verify_mesh(obj,meta,baseline,patch)
            except (ValueError,AssertionError) as e:reasons.append(str(e));continue
            matches.append((obj,tree))
        if len(matches)!=1: raise ValueError(f'Exactly one original Mesh must match ({len(matches)} found): '+ '; '.join(sorted(set(reasons))))
        obj,original_tree=matches[0]; key=(obj.assets_file.name,obj.path_id)
        if key in replacements: raise ValueError('Multiple exports target the same Mesh; export one cumulative session')
        updated=copy.deepcopy(original_tree)
        for vertex,row in patch.items():
            for i in range(4):
                updated['m_Skin'][vertex][f'boneIndex[{i}]']=row[i]
                updated['m_Skin'][vertex][f'weight[{i}]']=row[i+4]
        obj.save_typetree(updated)
        replacements[key]=(original_tree,updated)
        receipts.append(dict(exportPath=str(Path(export).resolve()),exportSha256=sha(Path(export).read_bytes()),
            assetsFile=key[0],meshPathId=key[1],meshName=original_tree['m_Name'],
            vertices=baseline['vertexCount'],changedVertices=len(patch),boneCount=baseline['boneCount']))
    result=env.file.save(packer='lz4')
    fresh=UnityPy.load(result)
    after={(obj.assets_file.name,obj.path_id):obj for obj in fresh.objects}
    if after.keys()!=before.keys():raise ValueError('Serialized object identity set changed')
    for key,(kind,raw) in before.items():
        if key not in replacements:
            if after[key].type.name!=kind or after[key].get_raw_data()!=raw:
                raise ValueError('Unrelated serialized object bytes changed: '+str(key))
        else:
            original,updated=replacements[key]
            tree=after[key].read_typetree()
            if tree!=updated:raise ValueError('Fresh-open Mesh differs from intended weight-only payload')
            unrelated={k:v for k,v in tree.items() if k!='m_Skin'}
            if unrelated!={k:v for k,v in original.items() if k!='m_Skin'}:
                raise ValueError('Mesh geometry/material-independent fields changed')
    return result,dict(schema='kkchara.unity-weight-patch-receipt.v1',status='WEIGHT_ONLY_FRESH_OPEN_VERIFIED',
        sourceBundleSha256=sha(source_bytes),outputBundleSha256=sha(result),meshes=receipts,
        unrelatedObjectsByteIdentical=len(before)-len(replacements),geometryBindposesAndBlendshapesUnchanged=True,
        runtimePoseAcceptance=False)


def build(job):
    source=Path(job['sourceZipmod']); out=Path(job['outputDirectory'])
    source_bytes=source.read_bytes()
    if sha(source_bytes).lower()!=job['sourceZipmodSha256'].lower():raise ValueError('Source zipmod checksum mismatch')
    if out.exists():raise FileExistsError('Use a new output directory')
    entry=job['bundleEntry']
    with zipfile.ZipFile(source) as archive:
        if len(set(archive.namelist()))!=len(archive.namelist()):raise ValueError('Duplicate zip entries')
        if entry not in archive.namelist() or not entry.endswith('.unity3d'):raise ValueError('Exact unity3d entry required')
        result,receipt=patch_bundle(archive.read(entry),job['exports'],targets=job.get('meshTargets'))
        out.mkdir(parents=True)
        bundle=out/Path(entry).name;bundle.write_bytes(result)
        package=out/(source.stem+'-weights.zipmod')
        with zipfile.ZipFile(package,'x') as target:
            target.comment=archive.comment
            for info in archive.infolist():
                target.writestr(copy.copy(info),result if info.filename==entry else archive.read(info.filename))
        with zipfile.ZipFile(package) as check:
            if check.namelist()!=archive.namelist():raise ValueError('Zip entry order differs')
            for name in archive.namelist():
                expected=result if name==entry else archive.read(name)
                if check.read(name)!=expected:raise ValueError('Zip entry bytes differ: '+name)
    receipt.update(sourceZipmod=str(source.resolve()),sourceZipmodSha256=sha(source_bytes),bundleEntry=entry,
                   outputBundle=str(bundle.resolve()),outputZipmod=str(package.resolve()),outputZipmodSha256=sha(package.read_bytes()),
                   unchangedOtherZipEntries=True,deployed=False)
    (out/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    return receipt


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--job',type=Path,required=True)
    a=p.parse_args(argv);print(json.dumps(build(json.loads(a.job.read_text(encoding='utf-8-sig'))),ensure_ascii=True,indent=2))


if __name__=='__main__':main()
