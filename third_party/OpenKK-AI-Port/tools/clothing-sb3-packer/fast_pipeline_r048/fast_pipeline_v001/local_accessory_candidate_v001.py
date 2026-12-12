"""Typed local accessory candidates, distinct from production P3 acceptance.

The existing V014 structure/rebase and fresh-runtime-rest audit own P4. This
adapter validates the technical receipt and native anchor facts before using
that script generator; it never fabricates R006 production delivery receipts.
"""
import importlib.util,sys,copy
from pathlib import Path
import numpy as np
from .util import read_json,require_file,sha256_file,atomic_json_new
PACKER_ROOT=Path(__file__).resolve().parents[2]
PIPELINE_ROOT=Path(__file__).resolve().parents[1]
DEPS_ROOT=PACKER_ROOT/'deps'
SCHEMA='kkchara.kklive.p4-accessory-job.candidate-v1'
AFFINE_INNER='__kk_native_affine_inner'
AFFINE_PLUGIN=PIPELINE_ROOT/'sb3_plugin/KKCharaAccessoryAffineV021R022.dll'
SKIN_CLOSURE_PLUGIN=PIPELINE_ROOT/'sb3_plugin/KKCharaAccessorySkinClosureV030.dll'
def require(v,m):
 if not v:raise ValueError(m)
def pin_path(p):return {'path':str(Path(p).resolve()),'sha256':sha256_file(Path(p))}
def checked(p):return require_file(Path(p['path']),sha256=p['sha256'])

def validate_staged_fbx(path,source_pin):
 # SB3 consumes a byte-identical staging copy. Its path is deliberately new,
 # while both the receipt source and the copy must retain the pinned bytes.
 checked(source_pin)
 require_file(Path(path),sha256=source_pin['sha256'])
def module(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def producer():return module(DEPS_ROOT/'KKCharaP35LocalAccessoryCandidateV001/contract.py','kk_local_candidate_contract_v001')
def runtime():
 return module(DEPS_ROOT/'KKCharaAccessoryRuntimeV014/runtime_parent_contract_v014.py','kk_local_candidate_runtime_v014')
def load_row(descriptor,slot_id):
 d=producer().validate_receipt(descriptor);rows=[r for r in d['slots'] if r['id']==slot_id]
 require(len(rows)==1,'Local candidate slot is absent or ambiguous');return d,rows[0]
def validate_slot(slot):
 require('acceptedP4' not in slot,'A new accessory candidate cannot reuse an old accepted P4 payload')
 d,r=load_row(slot['p3Authority']['receipt'],slot['id'])
 require(slot['route']=='LOCAL_ROOT_ACCESSORY' and slot['runtime']['parent']==r['makerParent'],'Local accessory route/parent changed')
 require(slot['maker']['category']==r['makerCategory'],'Local accessory Maker category changed')
 require(slot['runtime']['implantCount']==0 and slot['runtime']['rootPolicy']=='SELF_CONTAINED_NO_IMPLANTS','Local accessory must not implant body bones')
 require(slot['axisContract']=={'p3':'R006_AXIS_NEUTRAL','p4RendererHost':'IDENTITY','runtimeRotationCompensation':[0,0,0]},'Axis-neutral accessory contract required')
 for state in ('normal','half'):
  require(pin_path(slot['states'][state]['fbx'])==r['fbx'],'Accessory FBX differs from technical receipt')
 return {'status':'PASS_LOCAL_ACCESSORY_CANDIDATE_INPUT','receipt':slot['p3Authority']['receipt'],'p3FinalVisualAccepted':False}
def anchor_rows(capture_pin,catalog_pin,anchors):
 capture=read_json(checked(capture_pin));catalog=read_json(checked(catalog_pin));result=[]
 require(capture['schema']=='kkchara.native-body-snapshot.v1','Native body snapshot required')
 require(catalog['schema']=='kkchara.koikatu-native-template-structure-catalog.v1','Native anchor template catalog required')
 for name in anchors:
  nodes=[n for root in catalog['roots'] for n in root['nodes'] if n['path'].endswith('/'+name)]
  require(len(nodes)==1,'Native Maker anchor missing/ambiguous: '+name);node=nodes[0]
  parent_path=node['path'].rpartition('/')[0].split('/cf_j_root/',1)[1]
  parents=[b for b in capture['bones'] if b['path'].endswith('/cf_j_root/'+parent_path)]
  require(len(parents)==1,'Captured native parent path missing/ambiguous')
  parent=parents[0];x,y,z,w=node['localRotation'];q=np.array([x,y,z,w],float)
  require(abs(float(q@q)-1)<1e-5,'Native anchor quaternion must be unit')
  rot=np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
   [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
   [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])
  local=np.eye(4);local[:3,:3]=rot@np.diag(node['localScale']);local[:3,3]=node['localPosition']
  world=np.array(parent['currentRootMatrix']).reshape(4,4)@local
  inverse=np.linalg.inv(world)
  result.append({'makerParentAnchor':name,'nativeTemplatePath':node['path'],'capturedParentPath':parent['path'],
   'runtimeAnchorWorldMatrix':world.T.reshape(-1).tolist(),'payloadRootLocalMatrix':inverse.T.reshape(-1).tolist()})
 return result
def validate_native(descriptor):
 d=read_json(checked(descriptor));require(d['schema']=='kkchara.candidate-native-maker-anchor.v1','Typed native anchor facts required')
 expected=anchor_rows(d['capture'],d['catalog'],[r['makerParentAnchor'] for r in d['anchors']])
 require(d['anchors']==expected,'Native anchor facts differ from pinned capture/template')
 return d
def validate_p4(d):
 require(d['schema']==SCHEMA and d['candidateAuthority']['p3FinalVisualAccepted'] is False,'Only explicit accessory candidates supported')
 require(d['packageAllowed'] is False and d['deployAllowed'] is False,'P4 candidate stage boundary changed')
 _,r=load_row(d['candidateAuthority']['receipt'],d['candidateAuthority']['slotId'])
 require(len(d['items'])==1,'One local root per accessory slot required');item=d['items'][0]
 validate_staged_fbx(item['fbx'],r['fbx'])
 require(item['categoryNo']==r['makerCategory'],'P4 category differs')
 require(item['gameCategory']==r['makerSlot'] and item['parentAnchor']==r['makerParent'],'P4 Maker mapping differs')
 require(len(item['renderers'])==1 and item['renderers'][0]['p3ImportedMeshName']==r['renderer'],'P4 renderer ownership differs')
 require(len(item.get('importFrames',[]))==1 and item['importFrames'][0]['destinationParentPath']=='N_move',
  'Local accessory candidate requires one receipt-owned rig below N_move; numeric frame indices are not rig authority')
 native_pin={'path':d['nativeMakerAnchorAuthority'],'sha256':d['nativeMakerAnchorAuthoritySha256']}
 native=validate_native(native_pin);anchor=next(x for x in native['anchors'] if x['makerParentAnchor']==r['makerParent'])
 rp=item['runtimeParent']
 require(rp['makerParentAnchor']==r['makerParent'] and rp['payloadRootName']=='__kk_runtime_parent_rebase','Runtime parent differs')
 require(rp.get('affineFactorMode')=='TWO_TRS_NATIVE_ANCHOR_INVERSE_V021','Native anchor requires the lossless two-TRS route')
 prefix='N_move/__kk_runtime_parent_rebase/'+AFFINE_INNER+'/'
 for renderer in item['renderers']:
  require(renderer['resultRendererPath']==prefix+renderer['targetRendererName'],'Affine renderer hierarchy differs')
 require(item['lifecycle']['normalRendererPaths']==[x['resultRendererPath'] for x in item['renderers']],'Accessory lifecycle paths differ')
 require(rp['payloadRootLocalMatrix']==anchor['payloadRootLocalMatrix'],'Only proven native Maker-anchor inverse is permitted')
 require(rp['sourcePlacementAnchorName']==r['rootBone'],'Source placement must remain distinct from native anchor')
 desired=read_json(checked({'path':rp['p3RuntimeParentAuthority'],'sha256':rp['p3RuntimeParentAuthoritySha256']}))
 skin=read_json(checked(r['preparedSkin']))['renderers'][0]
 require(desired['candidateReceipt']==d['candidateAuthority']['receipt'],'Desired rest must refer to this candidate')
 dr=desired['renderers'][0]
 require(dr['rendererId']==r['renderer'] and dr['positiveWeightFingerprint']==skin['positiveWeightFingerprint'],'Desired-rest skin witness differs')
 require(dr['desiredRestWorldMatrixSb3RowVector']==np.eye(4).reshape(-1).tolist(),'R006 raw payload host must be identity')
 require_file(Path(d['runtimeParentPluginDll']),sha256=d['runtimeParentPluginSha256'])
 require(Path(d['runtimeParentPluginDll']).resolve()==AFFINE_PLUGIN.resolve(),'Accessory candidate requires the pinned affine runtime implementation')
 by_target={m['materialName']:m['semanticMaterialId'] for m in item['materials']}
 maps=d['materialContract']['sourceMap'];require({m['targetMaterialName'] for m in maps}==set(by_target),'Exact source map must cover every accessory material')
 for m in maps:
  require(m['semanticMaterialId']==by_target[m['targetMaterialName']],'Accessory material semantics differ')
  authority=read_json(checked(m['sourceAppearanceAuthority']))
  require(authority['status']=='PASS_KKCHARA_MATERIAL_SOURCE_AUTHORITY_V003','Real canonical material source required')
  row=next(v for v in authority['materials'] if v['sourceMaterialPathId']==m['sourceMaterialPathId'])
  for k in ('sourceMaterialName','nonTextureAppearanceFingerprint','fullAppearanceFingerprint'):require(m[k]==row[k],'Exact material authority differs: '+k)
  require(m['sourceBundle']==authority['sourceBundle'] and m['sourceBundleSha256']==authority['sourceBundleSha256'],'Source bundle differs')
  require_file(Path(m['sourceBundle']),sha256=m['sourceBundleSha256'])
 base=runtime().base_v1(d);base.pop('candidateAuthority',None)
 runtime().legacy.validate_p4_accessory_job(base,verify_files=True,require_output_absent=False)
 return r
def _preserve_rig_ancestry(scripts,d,row):
 """Keep mesh-host neutrality and bone ancestry as separate, mandatory gates."""
 from .runtime_candidate_p4_v003 import SKIN_PLUGIN
 from .sb3_plan_v001 import _q
 item=d['items'][0];reports=Path(d['outputRoot'])/'reports'
 key='02_structure_mesh_textures.sb3.txt';lines=scripts[key].splitlines()
 indices=[i for i,line in enumerate(lines) if line.startswith('AddAccessoryImportedFrameV001(')]
 require(len(indices)==1,'Expected exactly one legacy rig import to replace with named full-ancestry import')
 lines[indices[0]]=('AddAccessoryRigPreserveAncestryV029(editor=accessoryEditor0, imported=fbx0, rootName='+
  _q(row['rootBone'])+', destinationParentPath="N_move", reportTsv='+_q(reports/'accessory-rig-ancestry-v029.tsv')+')')
 lines[1:1]=['LoadPlugin('+_q(SKIN_PLUGIN)+')','LoadPlugin('+_q(SKIN_CLOSURE_PLUGIN)+')']
 def audit(phase):
  return 'AuditAccessoryRestSkinClosureV029(editor=accessoryEditor0, rendererName='+_q(item['renderers'][0]['targetRendererName'])+', reportTsv='+_q(reports/('accessory-skin-closure-v029-'+phase+'.tsv'))+')'
 at=next(i for i,line in enumerate(lines) if 'unityEditor.SaveUnity3d' in line)
 lines.insert(at,audit('presave'));scripts[key]='\n'.join(lines)+'\n'
 key='08_one_fresh_reopen_audit.sb3.txt';lines=scripts[key].splitlines()
 lines[1:1]=['LoadPlugin('+_q(SKIN_PLUGIN)+')','LoadPlugin('+_q(SKIN_CLOSURE_PLUGIN)+')']
 at=next(i for i,line in enumerate(lines) if line.startswith('Log("PASS_'))
 lines.insert(at,audit('fresh'));scripts[key]='\n'.join(lines)+'\n'
 return scripts

def make_scripts(d):
 row=validate_p4(d)
 scripts=runtime().make_scripts(d)
 # Reuse the clothing producer's exact all-vertex root-local envelope. The
 # legacy SB3 two-corner approximation can produce negative extents for a
 # rotated local accessory root.
 from .runtime_candidate_p4_v003 import SKIN_PLUGIN
 from .sb3_plan_v001 import _q
 # Normal/tangent edits invoke SB3's bounding-box recomputation again, so
 # refresh at the final mesh edit boundary, immediately before its save.
 key='06_fresh_reopen_normals.sb3.txt';lines=scripts[key].splitlines()
 lines.insert(1,'LoadPlugin('+_q(SKIN_PLUGIN)+')')
 bounds=[]
 for i,item in enumerate(d['items']):
  for r in item['renderers']:
   report=Path(d['outputRoot'])/'reports'/('candidate-bounds-v002-'+item['id']+'.tsv')
   bounds.append('RefreshCandidateRendererBoundsV002(editor=accessoryEditor'+str(i)+', rendererName='+_q(r['targetRendererName'])+', reportTsv='+_q(report)+')')
 at=next(i for i,line in enumerate(lines) if 'unityEditor.SaveUnity3d' in line)
 lines[at:at]=bounds;scripts[key]='\n'.join(lines)+'\n'
 for name,script in scripts.items():
  for method in ('RebaseAccessoryPayloadToNativeMakerAnchor','AuditAccessoryPayloadNativeMakerAnchor','AuditAccessoryRendererRuntimeRestWorld'):
   script=script.replace(method+'V014(',method+'V021(')
  script=script.replace('_fresh_v014.tsv','_fresh_v021.tsv').replace('_presave_v014.tsv','_presave_v021.tsv')
  scripts[name]=script
 return _preserve_rig_ancestry(scripts,d,row)
