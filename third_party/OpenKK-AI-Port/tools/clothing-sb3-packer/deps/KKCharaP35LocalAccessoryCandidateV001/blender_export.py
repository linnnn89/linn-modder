"""Local-root technical lane using the unchanged R006 geometric primitive.

Never invokes the production acceptance runner or emits its READY receipt.
"""
import bpy,sys,json,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT.parent/'KKCharaP3FbxExporterV004'))
from contract import read,pin,checked,write,require,SCHEMA,PASS
import export_p3_fbx_v004_r006 as orientation
evaluation=orientation.r003.r002
core=orientation.evidence_core;legacy=core.legacy
# R006 changes only the disposable prepared renderer host, preserving world skin.
legacy.canonical_renderer_world_matrix=orientation._canonical_renderer_world_matrix_r006
EXPORT={'globalScale':0.01,'applyUnitScale':True,'applyScaleOptions':'FBX_SCALE_NONE','axisForward':'-Z','axisUp':'Y','bakeSpaceTransform':False,'useArmatureDeformOnly':False,'addLeafBones':False,'bakeAnimation':False}
def main():
 job=read(sys.argv[sys.argv.index('--')+1]);require(job['explicitUserAuthorization'] is True,'Explicit candidate authorization required')
 require(job['p3FinalVisualAccepted'] is False,'Candidate cannot assert acceptance')
 preparation=read(checked(job['sourcePreparation']));out=Path(job['outputRoot']);out.mkdir(exist_ok=False)
 results=[];start=time.perf_counter()
 for source in preparation['slots']:
  checked(source['blend']);bpy.ops.wm.open_mainfile(filepath=source['blend']['path'],load_ui=False,use_scripts=False)
  reference=job['bodyReference'];checked(reference['blend'])
  with bpy.data.libraries.load(reference['blend']['path'],link=False) as (available,requested):
   require(reference['object'] in available.objects,'Body reference missing')
   requested.objects=[reference['object']]
  bpy.data.collections[source['referenceCollection']].objects.link(requested.objects[0])
  meshes=[bpy.data.objects[n] for n in source['objects']];rig=legacy.unique_rig(meshes)
  require(rig.name==source['rigObject'] and rig.data.bones.get('cf_j_root') is None,'Ordinary accessory source must be self-contained')
  require(rig.data.pose_position=='REST','Accessory source must use rest pose')
  require(all(not m.data.shape_keys for m in meshes),'Prepare static geometry before accessory export')
  require(all(mod.type=='ARMATURE' for m in meshes for mod in m.modifiers if mod.show_viewport),'Unowned active geometry modifier')
  require(not any(b.constraints for b in rig.pose.bones),'Source local rig must be explicit, without live constraints')
  slot={'id':source['id'],'sourceAuthorityId':'source','route':'ACCESSORY_SKINNED_DYNAMIC','rootMode':'LOCAL_ROOT','rootBone':source['rootBone'],
   'rendererHostMatrixMode':'IDENTITY','outputMode':'PER_SOURCE_RENDERER','includeLocalRootSubtree':True,'includePositiveAuxiliarySubtrees':False,
   'outputStem':source['id'],'collection':source['collection'],'expectedMeshCount':len(meshes),
   'gameCategory':source['makerSlot'],'slotSemantic':'ACCESSORY','stateKind':'SINGLE',
   'renderers':[{'sourceObjects':source['objects'],'importedMeshName':'A_Payload','rendererId':'A_Payload'}]}
  positive=legacy.positive_weight_inventory(meshes,rig)['positiveBones'];closure=legacy.bone_closure(rig,slot,positive)
  for r in (slot,slot['renderers'][0]):r.update(expectedPositiveBoneCount=len(positive),expectedClosureBoneCount=len(closure))
  j={'sourceAuthorities':[{'id':'source','sourceBlend':source['blend']['path'],'sourceSha256':source['blend']['sha256'],'referenceCollection':source['referenceCollection']}],
   'outputRoot':str(out/'exports'),'export':EXPORT,'forbiddenNameTokens':[],'excludedCollections':[source['referenceCollection']]}
  pj,ps=core.legacy_projection(j,slot)
  legacy.export_slot(pj,ps);paths=legacy.paths_for(pj,ps)
  prepared_meshes=[o for o in bpy.context.scene.objects if o.type=='MESH'];require(len(prepared_meshes)==1,'Expected one declared accessory renderer')
  prepared=core.renderer_authority(prepared_meshes[0],legacy.unique_rig(prepared_meshes),'A_Payload')
  neutral=orientation._axis_neutral_host()
  require(orientation._matrix_delta(prepared_meshes[0].matrix_world,neutral)<1e-5,'Prepared host must be the derived R006 axis-neutral host')
  skin=write(paths['root']/'evidence/candidate-skin.json',{'schema':'kkchara.local-accessory-prepared-skin.v1','renderers':[prepared],'p3FinalVisualAccepted':False})
  imports=[]
  for ordinal in (1,2):
   bpy.ops.wm.read_factory_settings(use_empty=True);legacy.audit_slot(pj,ps,ordinal)
   mm=[o for o in bpy.context.scene.objects if o.type=='MESH'];require(len(mm)==1,'Unexpected imported accessory geometry')
   observed=core.renderer_authority(mm[0],legacy.unique_rig(mm),'A_Payload')
   equivalent,metrics=evaluation._physical_skin_closure_equivalence(prepared,observed)
   checks={'physicalRestBindposeClosure':equivalent}
   checks.update({k:prepared[k]==observed[k] for k in ('bonePaletteFingerprint','positiveWeightFingerprint','topologyFingerprint','materialSlots')})
   require(all(checks.values()),'Accessory fresh import failed: '+str(checks))
   imports.append({'ordinal':ordinal,'checks':checks,'metrics':metrics,'observedFingerprint':core.canonical_sha256(observed)})
  require(imports[0]['observedFingerprint']==imports[1]['observedFingerprint'],'Accessory imports differ')
  fbx=pin(paths['fbx'])
  evidence=write(paths['root']/'evidence/technical-candidate.json',{'status':'PASS_LOCAL_ACCESSORY_TECHNICAL','source':source['blend'],'fbx':fbx,'preparedSkin':skin,
   'freshImports':imports,'axisNeutralPolicy':'R006_DERIVED_FBX_AXIS_INVERSE_HOST_ONLY','p3FinalVisualAccepted':False})
  results.append({'id':source['id'],'route':'LOCAL_ROOT_ACCESSORY','source':source['blend'],'fbx':fbx,'preparedSkin':skin,'technicalEvidence':evidence,
   'rootBone':source['rootBone'],'makerParent':source['makerParent'],'makerCategory':source['makerCategory'],'makerSlot':source['makerSlot'],
   'renderer':'A_Payload','boneCount':len(closure),'sourceDynamicRootCandidates':source['sourceDynamicRootCandidates']})
  checked(source['blend'])
 write(out/'candidate-receipt.json',{'schema':SCHEMA,'status':PASS,'sourcePreparation':job['sourcePreparation'],'slots':results,
  'tool':{name:pin(path) for name,path in {'contract':ROOT/'contract.py','exporter':Path(__file__),'orientation':Path(orientation.__file__),'geometry':Path(legacy.__file__),'skin':Path(core.__file__),'evaluation':Path(evaluation.__file__)}.items()},
  'bodyReference':job['bodyReference'],'productionAuthority':False,'p3FinalVisualAccepted':False,'p4RuntimeTestAllowed':True,'sourceFilesMutated':False,'deployed':False,'scaleBoundaryCount':1,'runtimeRotationCompensation':False,'seconds':time.perf_counter()-start})
 print(PASS,flush=True)
if __name__=='__main__':main()
