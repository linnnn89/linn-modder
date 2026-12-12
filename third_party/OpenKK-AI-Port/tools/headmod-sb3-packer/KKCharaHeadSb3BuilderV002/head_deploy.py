"""Head-only cold deployment with native corroboration of Windows kernel entries.

The clothing deployer is unchanged. ZIP construction/CRC belongs to its pinned
package receipt; this entry owns identity conflicts, process gates and publication.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

FAST = Path(__file__).resolve().parent.parent / 'KKCharaP3ToZipmodFastPipelineV001'
sys.path.insert(0, str(FAST))
from fast_pipeline_v001.deploy_v001 import DEFAULT_BLOCKED
from fast_pipeline_v001.util import sha256_file, is_within, deployment_directory
from zipmod_index import ZipmodIndex


def kernel_identities(rows):
    """Only corroborated OS pseudo-process identities have no executable file."""
    if not isinstance(rows, list):
        raise RuntimeError('Native process identity query did not return an array')
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            raise RuntimeError('Malformed native process identity row')
        pid, parent, session = row.get('ProcessId'), row.get('ParentProcessId'), row.get('SessionId')
        name, exe = row.get('Name'), row.get('ExecutablePath')
        if type(pid) is not int or type(parent) is not int or type(session) is not int:
            raise RuntimeError('Incomplete native process identity')
        if session != 0 or exe not in (None, ''):
            continue
        if ((pid == 0 and parent == 0 and name == 'System Idle Process') or
            (pid == 4 and parent == 0 and name == 'System') or
            (pid > 4 and parent == 4 and name == 'Secure System')):
            result[pid] = name
    return result


def windows_kernel_identities():
    if sys.platform != 'win32':
        return {}
    command = (
        "$ErrorActionPreference='Stop'; "
        "[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false); "
        "$kernelRows=@(Get-CimInstance Win32_Process -Filter 'ProcessId = 0 OR ProcessId = 4 OR ParentProcessId = 4' "
        "| Select-Object ProcessId,ParentProcessId,Name,ExecutablePath,SessionId); "
        "ConvertTo-Json -InputObject $kernelRows -Compress"
    )
    try:
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
            capture_output=True, text=True, encoding='utf-8-sig', errors='strict', check=True,
            timeout=20, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return kernel_identities(json.loads(result.stdout))
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        raise RuntimeError('Native process identity query failed; gate is closed') from exc


def process_gate(game_root, blocked=DEFAULT_BLOCKED):
    import psutil
    game_root = Path(game_root).resolve()
    blocked = {s.casefold() for s in blocked}
    hits, kernels = [], None
    try:
        for process in psutil.process_iter(('pid', 'name', 'exe')):
            try:
                info = process.info
                if not isinstance(info, dict) or type(info.get('pid')) is not int:
                    raise RuntimeError('Process identity is unknown; gate is closed')
                pid, name, exe = info['pid'], info.get('name'), info.get('exe')
                if not isinstance(name, str) or not name.strip() or not isinstance(exe, str) or not exe.strip():
                    # Do not ignore arbitrary inaccessible/unknown processes. CIM must
                    # establish the exact no-image kernel identity for the same PID.
                    if kernels is None:
                        kernels = windows_kernel_identities()
                    native_name = kernels.get(pid)
                    if native_name and (not name or name == native_name) and not exe:
                        if native_name.casefold() in blocked:
                            hits.append({'pid':pid, 'name':native_name, 'exe':None})
                        continue
                    raise RuntimeError(f'Process {pid} name/executable is unknown; gate is closed')
                path = Path(exe).resolve()
                if name.casefold() in blocked or is_within(path, game_root):
                    hits.append({'pid':pid, 'name':name, 'exe':str(path)})
            except psutil.NoSuchProcess:
                continue
    except (psutil.AccessDenied, OSError) as exc:
        raise RuntimeError('Process inspection inaccessible; gate is closed') from exc
    return hits


def publish_new(source, target, game_root, expected_sha256):
    source, target = Path(source).resolve(), Path(target).resolve()
    deployment_directory(Path(game_root), target.parent)
    if not is_within(target.parent, Path(game_root).resolve()/'mods'):
        raise ValueError('Deployment target must remain under gameRoot/mods')
    if target.exists():
        raise FileExistsError(target)
    if sha256_file(source).casefold() != expected_sha256.casefold():
        raise RuntimeError('Package differs from its successful receipt')
    hits = process_gate(game_root)
    if hits:
        raise RuntimeError(f'Cold deployment process gate is closed: {hits}')
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.with_name(target.name + '.deploying-' + os.urandom(6).hex())
    staged_identity = None
    try:
        with source.open('rb') as reader, staging.open('xb') as writer:
            shutil.copyfileobj(reader, writer, 1024*1024)
            writer.flush(); os.fsync(writer.fileno())
        st = staging.stat(); staged_identity = (st.st_dev, st.st_ino)
        if sha256_file(staging).casefold() != expected_sha256.casefold():
            raise RuntimeError('Staging package hash differs')
        hits = process_gate(game_root)
        if hits:
            raise RuntimeError(f'Process started before publication: {hits}')
        if target.exists():
            raise FileExistsError(target)
        # Windows rename refuses an existing destination, including concurrent arrivals.
        os.rename(staging, target)
        if sha256_file(target).casefold() != expected_sha256.casefold():
            raise RuntimeError('Published package hash differs')
    except Exception:
        if not staging.exists() and target.is_file() and staged_identity:
            st = target.stat()
            if ((st.st_dev, st.st_ino) == staged_identity and
                sha256_file(target).casefold() == expected_sha256.casefold()):
                target.unlink()
        raise
    finally:
        if staging.exists():
            staging.unlink()
    return {'status':'PASS_HEAD_ATOMIC_COLD_DEPLOY_V001','target':str(target),
            'sha256':expected_sha256.upper(),'bytes':target.stat().st_size,
            'sourceRemoved':False,'processGateHits':[]}


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def deploy(job_path):
    job = read(job_path)
    if job.get('schema') != 'kkchara.head-cold-deploy.v1' or job.get('deploymentAuthorized') is not True:
        raise ValueError('Explicit head deployment job/authorization is required')
    authorization = read(job['authorizationReceipt'])
    if 'deployment' not in authorization.get('authorizedStages', []):
        raise ValueError('Authorization receipt does not include deployment')
    receipt = read(job['packageReceipt']); config = read(job['packageConfig'])
    package = receipt['zipmod']; source = Path(package['path'])
    if receipt.get('status') != 'READY_FOR_ZIPMOD_REVIEW' or package.get('status') != 'PASS_FAST_PIPELINE_ZIPMOD_FRESH_REOPEN_V001':
        raise ValueError('Completed head package receipt is required')
    if package['sha256'].casefold() != sha256_file(source).casefold() or source.stat().st_size != package['bytes']:
        raise ValueError('Package changed after construction')
    info = ZipmodIndex.inspect_archive(source)
    guid, pair = config['identity']['guid'], ('100', receipt['listId'])
    if info.guid != guid or [(e.category,e.list_id) for e in info.maker_entries] != [pair]:
        raise ValueError('Unexpected head identity')
    game = Path(job['gameRoot']).resolve(); output = Path(job['outputDirectory']).resolve()
    target = deployment_directory(game, job.get('targetDirectory'))/source.name
    if output.exists() or target.exists():
        raise FileExistsError('Deployment output or target already exists')
    hits = process_gate(game)
    if hits:
        raise RuntimeError(f'Cold deployment process gate is closed: {hits}')
    import zipfile
    with zipfile.ZipFile(source) as z:
        entries = {n.replace('\\','/').casefold() for n in z.namelist() if n.casefold() != 'manifest.xml'}
    count, conflicts, failures = 0, [], []
    for installed in (game/'mods').rglob('*'):
        if not installed.is_file() or installed.suffix.casefold() not in ('.zipmod','.zip'):
            continue
        count += 1
        try:
            installed_info = ZipmodIndex.inspect_archive(installed)
            if (installed_info.guid or '').casefold() == guid.casefold():
                conflicts.append({'path':str(installed),'kind':'guid'})
            if pair in {(e.category,e.list_id) for e in installed_info.maker_entries}:
                conflicts.append({'path':str(installed),'kind':'category-id'})
            with zipfile.ZipFile(installed) as z:
                overlap = entries & {n.replace('\\','/').casefold() for n in z.namelist()}
            if overlap:
                conflicts.append({'path':str(installed),'kind':'archive-path','entries':sorted(overlap)})
        except Exception as exc:
            failures.append({'path':str(installed),'error':str(exc)})
    for entry in entries:
        if (game/'mods'/entry).exists():
            conflicts.append({'path':str(game/'mods'/entry),'kind':'loose-path'})
    output.mkdir(parents=True)
    scan = {'scannedArchives':count,'conflicts':conflicts,'unreadable':failures}
    (output/'collision-scan.json').write_text(json.dumps(scan,ensure_ascii=False,indent=2),encoding='utf-8')
    if conflicts or failures:
        raise RuntimeError('Deployment conflict scan did not pass')
    result = publish_new(source,target,game,package['sha256'])
    result.update(schema='kkchara.head-deployment-result.v1',
        status='ZIP_INSTALLED_AWAITING_CLEAN_SESSION_RUNTIME_REVIEW', deployed=True,
        makerName=receipt['makerName'],listId=receipt['listId'],category=100,guid=guid,
        packageReceipt=str(job['packageReceipt']),authorizationReceipt=str(job['authorizationReceipt']),
        collisionScan=str(output/'collision-scan.json'),sourcePackage=str(source),
        runtimeProven=False,sideloaderResolved=False,visualAccepted=False,cardFilesModified=0,
        rollback='With game closed, remove only the target file recorded in this receipt; existing packages were not overwritten.')
    (output/'deployment-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return result


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description='Deploy one audited head ZIP after explicit authorization and closed-process checks.')
    parser.add_argument('--job', required=True)
    args=parser.parse_args()
    print(json.dumps(deploy(args.job),ensure_ascii=False))
