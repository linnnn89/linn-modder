"""Read back a reloaded Maker Mesh and compare it with a saved runtime weight export."""
import argparse,json
from pathlib import Path
from . import weight_control as w
from .weight_bundle import load_export,equivalent_weight


def verify(game_root,export_path,renderer_path=None,expected_fullname=None):
    meta,baseline,patch=load_export(export_path)
    fullname=expected_fullname or meta['characterFullname']
    inventory=w.call(game_root,'inventory',dict(expectedCharacterFullname=fullname))
    if inventory['weights']['active']:raise RuntimeError('Restore the preview before verifying deployed Mesh data')
    path=renderer_path or meta['rendererPath']
    matches=[r for r in inventory['weightRenderers'] if r['path']==path]
    if len(matches)!=1:raise ValueError('Renderer path changed; select its exact new path from weight-inventory')
    target=matches[0]
    session=w.call(game_root,'begin',dict(expectedCharacterInstanceId=inventory['characterInstanceId'],
        expectedCharacterFullname=fullname,rendererPath=target['path'],
        expectedRendererInstanceId=target['rendererInstanceId'],expectedMeshInstanceId=target['meshInstanceId']))
    try:
        current=w.read_baseline(session['weights']['baselinePath'])
        for key in ('vertices','bindposes','submeshes'):
            if current[key]!=baseline[key]:raise ValueError('Loaded Mesh '+key+' differ from exported baseline')
        if session['weights']['boneNames']!=meta['boneNames']:raise ValueError('Loaded runtime palette differs')
        expected=list(baseline['skin'])
        for i,row in patch.items():expected[i]=row
        if len(current['skin'])!=len(expected) or any(not equivalent_weight(a,b) for a,b in zip(current['skin'],expected)):
            raise ValueError('Game weights differ from export. Check cached assets / loaded card; registry reload alone is insufficient.')
        return dict(schema='kkchara.weight-runtime-readback.v1',status='RUNTIME_WEIGHT_READBACK_VERIFIED',
            exportPath=str(Path(export_path).resolve()),exportSha256=w.sha(Path(export_path).read_bytes()),
            inventoryReceipt=inventory['receiptPath'],captureReceipt=session['receiptPath'],rendererPath=path,
            sourceCharacterFullname=meta['characterFullname'],verifiedCharacterFullname=fullname,
            changedVertices=len(patch),allRestVerticesUnchanged=True,allWeightsMatch=True,
            poseAndClippingAcceptance='NOT_CLAIMED')
    finally:
        w.call(game_root,'restore',w.session_payload(session))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--game-root',default=os.environ.get('KK_GAME_ROOT', '.'))
    p.add_argument('--export',dest='export_path',type=Path,required=True);p.add_argument('--renderer-path')
    p.add_argument('--expected-fullname',help='Explicit current card identity when verifying a different test card')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args(argv)
    if a.output.exists():raise FileExistsError('Use a new readback output')
    result=verify(a.game_root,a.export_path,a.renderer_path,a.expected_fullname)
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))


if __name__=='__main__':main()
