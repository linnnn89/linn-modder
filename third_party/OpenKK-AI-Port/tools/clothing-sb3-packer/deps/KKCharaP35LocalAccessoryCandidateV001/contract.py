"""Explicit, non-production local accessory candidate evidence boundary."""
import hashlib,json
from pathlib import Path
SCHEMA='kkchara.p35-local-accessory-candidate-receipt.v1'
PASS='PASS_P35_LOCAL_ACCESSORY_CANDIDATE_TECHNICAL_NOT_ACCEPTED_V001'
def require(value,message):
 if not value:raise ValueError(message)
def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def pin(path):
 p=Path(path).resolve()
 with p.open('rb') as f:h=hashlib.file_digest(f,'sha256').hexdigest().upper()
 return {'path':str(p),'sha256':h}
def checked(row):
 require(pin(row['path'])==row,'Pinned local accessory input changed: '+row['path']);return Path(row['path'])
def write(path,value):
 p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('x',encoding='utf-8') as f:json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False)
 return pin(p)
def validate_receipt(descriptor):
 d=read(checked(descriptor));require(d['schema']==SCHEMA and d['status']==PASS,'Not a successful local accessory candidate')
 for k,v in {'productionAuthority':False,'p3FinalVisualAccepted':False,'p4RuntimeTestAllowed':True,'sourceFilesMutated':False,'deployed':False,'scaleBoundaryCount':1,'runtimeRotationCompensation':False}.items():require(d.get(k) is v if isinstance(v,bool) else d.get(k)==v,'Candidate boundary changed: '+k)
 checked(d['sourcePreparation'])
 for p in d['tool'].values():checked(p)
 require(len({r['id'] for r in d['slots']})==len(d['slots']),'Duplicate accessory slots')
 for row in d['slots']:
  for k in ('source','fbx','preparedSkin','technicalEvidence'):checked(row[k])
  e=read(row['technicalEvidence']['path']);require(e['status']=='PASS_LOCAL_ACCESSORY_TECHNICAL' and e['p3FinalVisualAccepted'] is False,'Accessory technical gate failed')
  require(e['fbx']==row['fbx'] and e['preparedSkin']==row['preparedSkin'],'Accessory evidence ownership differs')
  require(len(e['freshImports'])==2 and all(all(i['checks'].values()) for i in e['freshImports']),'Two successful fresh imports required')
  require(e['freshImports'][0]['observedFingerprint']==e['freshImports'][1]['observedFingerprint'],'Fresh import inconsistency')
  require(row['rootBone']!='cf_j_root' and row['route']=='LOCAL_ROOT_ACCESSORY','Invalid ordinary accessory root')
 return d
