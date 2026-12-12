"""Fresh-open H12 to H13 provenance, normal/key preservation and physical pupil keys."""
import bpy,json,sys
import numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import build_h04_seam_finish_v020 as b
from build_h13_export_hierarchy_v001 import job
from audit_h09_component_material_parts_v001 import freeze,materials,images,evaluated_synced
from audit_h05_standard_uv_bind_v002 import evaluated_keys
from build_h05_standard_uv_bind_v002 import evaluated_world
from build_h07_mapped_join_weld_v001 import edge_usage

def flags():
 return {o.name:{'hide':o.hide_get(),'hideRender':o.hide_render,'hideViewport':o.hide_viewport,'hideSelect':o.hide_select,'collections':[c.name for c in o.users_collection]} for o in bpy.context.scene.objects}

def main():
 j=job();assert not Path(j['freshOpenAudit']).exists();jr=json.loads(Path(j['joinReport']).read_text(encoding='utf-8'));pr=json.loads(Path(j['pupilKeyReport']).read_text(encoding='utf-8'));assert b.digest(j['inputBlend'])==j['inputSha256'] and b.digest(j['outputBlend'])==pr['outputSha256']
 bpy.ops.wm.open_mainfile(filepath=j['inputBlend'],load_ui=False,use_scripts=False);bpy.context.view_layer.update()
 old=b.snapshot();of=flags();omat=materials();oim=images();names=j['joinObjects'];src={n:freeze(bpy.data.objects[n]) for n in names};used={m.name for o in bpy.context.scene.objects if o.type=='MESH' for m in o.data.materials if m}
 oldEval=evaluated_synced(names,list(src[names[0]]['keys']));oldBrow=evaluated_keys(['mayuge'])['mayuge'];oldPupilWorld={n:evaluated_world(bpy.data.objects[n]) for n in j['pupilObjects'].values()}
 bpy.ops.wm.open_mainfile(filepath=j['outputBlend'],load_ui=False,use_scripts=False);bpy.context.view_layer.update();new=b.snapshot();nf=flags();face=bpy.data.objects[j['faceObject']];f=freeze(face)
 assert set(new)==set(old)-set(names[1:]);mat=materials();im=images();assert im==oim
 for n in used:assert mat[n]==omat[n],('Original material changed',n)
 for n,d in old.items():
  if n in names:continue
  allowed={'parent'} if n in j['referenceObjects'] else {'keys'} if n in j['pupilObjects'].values() else set()
  for field,value in d.items():
   if field not in allowed:assert new[n][field]==value,(n,field)
  expected=of[n].copy()
  if n in j['referenceObjects']:
   expected.update(hide=True,hideRender=True);assert new[n]['parent']==j['referenceRig']
  assert nf[n]==expected,(n,'visibility/collection')
 for field in ['parent','matrix','dataName','modifiers','groupNames']:assert new[face.name][field]==old[face.name][field],field
 assert nf[face.name]==of[face.name]
 vi=np.array(jr['vertexSourceIndices']);pi=np.array(jr['polygonSourceIndices']);li=np.array(jr['cornerSourceIndices']);ranges=jr['ranges']
 for v,total in [(vi,sum(len(s['coords']) for s in src.values())),(pi,sum(len(s['faces']) for s in src.values())),(li,sum(len(s['loopVertex']) for s in src.values()))]:assert np.array_equal(np.sort(v),np.arange(total))
 expectedCo=np.vstack([src[n]['coords'] for n in names])[vi];assert np.array_equal(f['coords'],expectedCo)
 assert list(f['keys'])==list(src[names[0]]['keys']) and f['keyMeta']==src[names[0]]['keyMeta']
 for key in f['keys']:assert np.array_equal(f['keys'][key],np.vstack([src[n]['keys'][key] for n in names])[vi]),key
 assert list(f['UV'])==list(src[names[0]]['UV'])
 for u in f['UV']:assert np.array_equal(f['UV'][u],np.vstack([src[n]['UV'][u] for n in names])[li]),u
 for field in ['normals','raw']:assert np.array_equal(f[field],np.vstack([src[n][field] for n in names])[li]),field
 sourceWeights=[w for n in names for w in src[n]['weights']];assert f['weights']==[sourceWeights[i] for i in vi]
 expectedPolys=[tuple(v+ranges[n]['vertexStart'] for v in p) for n in names for p in src[n]['faces']]
 for p,i in zip(f['faces'],pi):assert tuple(vi[list(p)])==expectedPolys[i]
 expectedLoops=np.concatenate([src[n]['loopVertex']+ranges[n]['vertexStart'] for n in names]);assert np.array_equal(vi[f['loopVertex']],expectedLoops[li])
 expectedMats=[src[n]['materials'][i] for n in names for i in src[n]['materialIds']];assert [f['materials'][i] for i in f['materialIds']]==[expectedMats[i] for i in pi]
 assert np.array_equal(f['smooth'],np.concatenate([src[n]['smooth'] for n in names])[pi])
 sharp={tuple(sorted((int(a)+ranges[n]['vertexStart'],int(c)+ranges[n]['vertexStart']))):bool(v) for n in names for (a,c),v in zip(src[n]['edges'],src[n]['sharp'])}
 assert len(f['edges'])==len(sharp)
 for (a,c),v in zip(f['edges'],f['sharp']):assert sharp[tuple(sorted((int(vi[a]),int(vi[c]))))]==v
 evalNow=evaluated_keys([face.name,'mayuge']);maxEval=0.
 for key,co in evalNow[face.name].items():maxEval=max(maxEval,float(np.max(np.linalg.norm(co-np.vstack([oldEval[n][key] for n in names])[vi],axis=1))))
 assert maxEval==0.
 for key,co in oldBrow.items():assert np.array_equal(evalNow['mayuge'][key],co)
 handoff=json.loads(Path(j['inputHandoff']).read_text(encoding='utf-8'));usage=edge_usage(f['faces']);assert all(len(usage[tuple(sorted(e))])==2 for e in handoff['sharedSeamEdges'])
 assert np.array_equal(vi[:len(src[names[0]]['coords'])],np.arange(len(src[names[0]]['coords'])))
 records={(r['side'],r['key']):r for r in pr['records']};pupils={};eyeKeys=[k for k in f['keys'] if k.startswith(j['eyeKeyPrefix'])]
 for side,n in j['pupilObjects'].items():
  o=bpy.data.objects[n];t=freeze(o);M=t['world'];inv=np.linalg.inv(M[:3,:3]);assert list(t['keys'])==['Basis']+eyeKeys and np.array_equal(t['keys']['Basis'],t['coords'])
  keyError=0.
  for key in eyeKeys:
   expected=(t['coords'].astype(float)+inv@np.array(records[(side,key)]['worldTranslation'])).astype(np.float32);assert np.array_equal(t['keys'][key],expected)
   delta=(t['keys'][key].astype(float)-t['coords'].astype(float))@M[:3,:3].T;keyError=max(keyError,float(np.max(np.linalg.norm(delta-np.array(records[(side,key)]['worldTranslation']),axis=1))))
  assert t['groupNames']==['cf_J_FaceBase'] and all(w=={'cf_J_FaceBase':1.0} for w in t['weights'])
  assert len(t['coords'])==179 and len(t['faces'])==322 and list(t['UV'])==['map0','map1','map2']
  if j['previewDrivers']:
   drivers=o.data.shape_keys.animation_data.drivers;assert len(drivers)==len(eyeKeys)
   for key in eyeKeys:
    fc=next(d for d in drivers if d.data_path==o.data.shape_keys.key_blocks[key].path_from_id('value'));assert fc.driver.type=='AVERAGE' and len(fc.driver.variables)==1
    target=fc.driver.variables[0].targets[0];assert target.id==face.data.shape_keys and target.data_path==face.data.shape_keys.key_blocks[key].path_from_id('value') and not fc.mute
  neutralError=float(np.max(np.linalg.norm(evaluated_world(o)-oldPupilWorld[n],axis=1)));assert neutralError<1e-7
  pupils[n]={'keysIncludingBasis':len(t['keys']),'vertices':179,'polygons':322,'UV':list(t['UV']),'weight':'cf_J_FaceBase=1','physicalKeyMaximumWorldTranslationError':keyError,'neutralWorldError':neutralError,'previewDrivers':len(eyeKeys)}
 assert sorted(c.name for c in bpy.data.objects[j['officialRig']].children)==sorted(j['exportObjects'][1:])
 assert all(bpy.data.objects[n].hide_get() and bpy.data.objects[n].hide_render for n in j['referenceObjects'])
 assert all(k.value==0 for k in face.data.shape_keys.key_blocks)
 result={'schema':'kkchara.headmod.export-hierarchy-audit.v1','status':'PASS_H13_PROVENANCE_KEYS_NORMALS_HIERARCHY','inputBlend':j['inputBlend'],'outputBlend':j['outputBlend'],'outputSha256':pr['outputSha256'],'Face':{'vertices':len(f['coords']),'polygons':len(f['faces']),'corners':len(f['loopVertex']),'keysIncludingBasis':len(f['keys']),'UV':list(f['UV']),'materials':f['materials'],'groupCount':len(f['groupNames'])},'allOriginalJoinedVerticesPolygonsCornersOnce':True,'originalKeyCoordinatesUvWeightsNormalsMaterialsExact':True,'originalFaceVertexIndicesPreserved':True,'maximumJoinedKeyWorldError':maxEval,'browAndOriginalReferencesPreserved':True,'originalMaterialsAndImagesPreserved':True,'referenceParentAndVisibilityChanges':j['referenceObjects'],'originalRigBones':{n:len(bpy.data.objects[n].data.bones) for n in [j['officialRig'],j['referenceRig']]},'sharedNeckEdgesPreserved':len(handoff['sharedSeamEdges']),'nativeAttachmentUniqueVerticesPreserved':len(set(handoff['nativeBoundaryMapped'])),'pupils':pupils,'semanticExpressionCount':92,'nonBasisMeshChannelCount':140,'exportObjects':j['exportObjects'],'fbxExported':False,'runtimeTested':False,'userVisualAcceptancePending':True}
 Path(j['freshOpenAudit']).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
