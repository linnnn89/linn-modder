from pathlib import Path
import json,time
import numpy as np
from PIL import Image
import transfer as t

ROOT=Path(__file__).resolve().parent
ART=Path(os.environ.get('OPENKK_QUALIFY_ARTIFACT_DIR', '.'))
CONTROLLER=Path(os.environ.get('KK_GAME_ROOT', '.')) / 'UserData/KKChara/me-wearable-controller-v001'
run=ROOT/'qualification'/('runtime-'+str(time.time_ns()));run.mkdir(parents=True)
s=t.replay.Session(CONTROLLER,run)
v=s.call('inventory');t.replay.write(run/'before.json',v)
r=t.target(v,'chaF_001','Character',0,'cf_m_body','body')
baseline=json.loads((ART/'body-export-v001/result.json').read_text())
original=Path(baseline['bindings'][0]['path'])
assert next(p for p in r['target']['properties'] if p['name']=='MainTex')['textureOverridePresent'] is False
failed=[]
def reject(label, action, fields, message):
 try:s.call(action,fields)
 except RuntimeError as e:
  assert message in str(e),(label,str(e));failed.append(dict(case=label,error=str(e)))
 else:raise AssertionError('Invalid request unexpectedly passed: '+label)

fields=t.command_fields(s,v,r,'export-texture','MainTex')
reject('stale inventory','export-texture',dict(fields,textureColorSpace='srgb',expectedInventoryId='stale'),'expectedInventoryId')
reject('stale selection','export-texture',dict(fields,textureColorSpace='srgb',expectedSelectionDigest='stale'),'expectedSelectionDigest')
reject('missing colorspace','export-texture',fields,'textureColorSpace')
reject('ambiguous material','export-texture',dict(fields,textureColorSpace='srgb',materialId=''),'expectedTargetCount')
zero=s.call('resolve',dict(characterId=r['character']['characterId'],materialId=r['target']['materialId'],propertyName='SpecularPower',plannedAction='export-texture'))
assert zero['selection']['targetCount']==0
failed.append(dict(case='float is not a texture',targetCount=0))

transaction=None
try:
 imported=t.import_texture(s,v,r,'MainTex',original,CONTROLLER);transaction=imported['transactionId']
 after=s.call('inventory');r2=t.target(after,'chaF_001','Character',0,'cf_m_body','body')
 exported=t.export_texture(s,after,r2,'MainTex','srgb')
 t.replay.write(run/'imported-export.json',exported)
 a=np.array(Image.open(original).convert('RGBA'));b=np.array(Image.open(exported['bindings'][0]['path']).convert('RGBA'))
 assert a.shape==b.shape
 metrics=dict(maximumChannelDifference=int(np.max(abs(a.astype(int)-b.astype(int)))),meanChannelDifference=float(np.mean(abs(a.astype(int)-b.astype(int)))),alphaExactlyPreserved=bool(np.array_equal(a[:,:,3],b[:,:,3])))
 assert metrics['maximumChannelDifference']<=1 and metrics['alphaExactlyPreserved'],metrics
 assert r['target']['shader']==r2['target']['shader'] and r['target']['renderQueue']==r2['target']['renderQueue']
 assert [p for p in r['target']['properties'] if p['name']!='MainTex']==[p for p in r2['target']['properties'] if p['name']!='MainTex']
 bad=t.command_fields(s,after,r2,'set-texture','MainTex')
 reject('bad imported hash','set-texture',dict(bad,texturePath=imported['stagedPath'],textureSha256='0'*64),'SHA-256 mismatch')
finally:
 if transaction:
  now=s.call('inventory');s.call('revert-last',dict(expectedInventoryId=now['inventoryId'],transactionId=transaction))

restored=s.call('inventory');r3=t.target(restored,'chaF_001','Character',0,'cf_m_body','body')
assert not next(p for p in r3['target']['properties'] if p['name']=='MainTex')['textureOverridePresent']
restored_export=t.export_texture(s,restored,r3,'MainTex','srgb')
assert np.array_equal(a,np.array(Image.open(restored_export['bindings'][0]['path']).convert('RGBA')))
t.replay.write(run/'restored-inventory.json',restored)
result=dict(status='PASS_RUNTIME_TEXTURE_TRANSFER',version=v['bridgeVersion'],run=str(run),renderTextureExport=True,bodyImportReadback=True,roundtrip=metrics,negativeTests=failed,originalBodyTextureRestored=True,originalOverrideAbsenceRestored=True,cardSaved=False)
t.replay.write(ROOT/'qualification/runtime-result.json',result)
print(json.dumps(result,ensure_ascii=False,indent=2))
