"""Backed-up atomic replacement of a qualified weight zipmod, followed by background Sideloader reload."""
import argparse
import json
import os
from pathlib import Path
import shutil
import uuid
from . import maker_control
from .weight_control import sha


def deploy(job):
    receipt_path=Path(job['receiptPath']).resolve()
    receipt=json.loads(receipt_path.read_text(encoding='utf-8-sig'))
    if receipt.get('status')!='WEIGHT_ONLY_FRESH_OPEN_VERIFIED':raise ValueError('Fresh-open weight bundle receipt required')
    source=Path(receipt['sourceZipmod']).resolve(); replacement=Path(receipt['outputZipmod']).resolve()
    mods=(Path(job['gameRoot']).resolve()/'mods').resolve()
    source.relative_to(mods)
    if receipt_path.is_relative_to(mods):raise ValueError('Build and rollback evidence must be outside mods')
    for p,expected in ((source,receipt['sourceZipmodSha256']),(replacement,receipt['outputZipmodSha256'])):
        if sha(p.read_bytes()).lower()!=expected.lower():raise ValueError('Deployment input checksum changed: '+str(p))
    guard={k:job[k] for k in ('character','expectedCharacterInstanceId','expectedCharacterFullname')}
    current=maker_control.call(job['gameRoot'],'status',guard)
    if 'zipmod-reload' not in current['capabilities']:raise RuntimeError('Background reload API unavailable')
    # Establish that no renderer-local weight clone can survive the asset refresh.
    from .weight_control import call as weight_call
    status=weight_call(job['gameRoot'],'status',guard)
    if status['weights']['active']:raise RuntimeError('Export and restore the current weight preview before deployment')
    output=receipt_path.parent/'deployment.json'
    if output.exists():raise FileExistsError('Deployment already has a receipt; inspect it before retrying')
    backup=receipt_path.parent/'before-deployment.zipmod'
    with backup.open('xb') as target,source.open('rb') as original:shutil.copyfileobj(original,target)
    if sha(backup.read_bytes()).lower()!=receipt['sourceZipmodSha256'].lower():raise ValueError('Backup checksum differs')
    temporary=source.with_name(source.name+'.'+uuid.uuid4().hex+'.weight-staging')
    with temporary.open('xb') as target,replacement.open('rb') as candidate:
        shutil.copyfileobj(candidate,target);target.flush();os.fsync(target.fileno())
    if sha(temporary.read_bytes()).lower()!=receipt['outputZipmodSha256'].lower():raise ValueError('Staged zipmod checksum differs')
    result=dict(schema='kkchara.weight-deployment.v1',source=str(source),backup=str(backup),
        sourceSha256=receipt['sourceZipmodSha256'],installedSha256=receipt['outputZipmodSha256'],
        status='STAGED',runtimeWeightReadback='NOT_YET_VERIFIED',uiInputSent=False)
    try:
        # Recheck immediately before the only installed-file replacement.
        maker_control.call(job['gameRoot'],'status',guard)
        if sha(source.read_bytes()).lower()!=receipt['sourceZipmodSha256'].lower():raise ValueError('Installed file changed during staging')
        os.replace(temporary,source)
        result['status']='INSTALLED_RELOAD_PENDING'
        output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        result['reload']=maker_control.call(job['gameRoot'],'zipmod-reload',guard,timeout=90,auto_guard=False)
        result['status']='INSTALLED_BACKGROUND_RELOAD_COMPLETE'
    except Exception as error:
        result['error']=str(error)
        # Unknown runtime outcomes are retained, with a verified original for deliberate rollback.
        raise
    finally:
        output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--job',type=Path,required=True)
    a=p.parse_args(argv);print(json.dumps(deploy(json.loads(a.job.read_text(encoding='utf-8-sig'))),ensure_ascii=True,indent=2))


if __name__=='__main__':main()
