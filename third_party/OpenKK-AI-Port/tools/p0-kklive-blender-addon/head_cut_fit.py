"""Guarded Maker head fitting for the optional H03 prefit branch."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import threading
import time
import uuid


def validate_job(path):
    path = Path(path).resolve()
    if path.suffix.lower() != '.json' or path.stat().st_size > 1024 * 1024:
        raise ValueError('Head fit requires a JSON job of at most 1 MiB')
    job = json.loads(path.read_text(encoding='utf-8-sig'))
    if job.get('schema') != 'kkchara.head-cut-fit-job.v1':
        raise ValueError('Expected kkchara.head-cut-fit-job.v1')
    if not job.get('controls') or not job.get('metrics') or not job.get('fixedNeckIndices'):
        raise ValueError('Head controls, semantic metrics and fixed neck indices are required')
    return path, job


def _call(game_root, action, payload, timeout):
    """Only the Maker queue is used; the body tracing queue can target another person."""
    root = Path(game_root) / 'UserData/KKChara/live/maker'
    identifier = str(uuid.uuid4())
    request = dict(payload, schema='kkchara.live-maker-command.v1', requestId=identifier,
                   createdAtUtc=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z'), action=action)
    dest = root / 'requests' / (identifier + '.json')
    tmp = dest.with_suffix('.tmp')
    with tmp.open('x', encoding='utf-8') as f:
        json.dump(request, f, ensure_ascii=False, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    os.link(tmp, dest)
    tmp.unlink()
    receipt = root / 'responses' / dest.name
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if receipt.exists():
            try:
                value = json.loads(receipt.read_text(encoding='utf-8-sig'))
            except (PermissionError, json.JSONDecodeError):
                time.sleep(.05)
                continue
            if (value.get('schema'), value.get('requestId'), value.get('action')) != ('kkchara.live-maker-response.v1', identifier, action):
                raise RuntimeError('Maker response identity differs')
            if value.get('status') != 'ok':
                raise RuntimeError(value.get('message', 'Maker command failed') + '\n' + str(receipt))
            if value.get('outputPath') and hashlib.sha256(Path(value['outputPath']).read_bytes()).hexdigest().lower() != value.get('sha256', '').lower():
                raise RuntimeError('Maker output checksum differs')
            return value
        time.sleep(.05)
    raise TimeoutError('Outcome unknown; inspect this receipt before another run: ' + str(receipt))


def run_fit(game_root, job_path, output_directory, character='chaF_001'):
    job_path, job = validate_job(job_path)
    folder = Path(output_directory).resolve()
    folder.mkdir(parents=True, exist_ok=False)
    saved_job = folder / 'input-job.json'
    saved_job.write_bytes(job_path.read_bytes())
    status = _call(game_root, 'status', {'character': character}, 15)
    if 'head-fit' not in status.get('capabilities', []):
        raise RuntimeError('Install KKLive Maker 0.17.0 or newer with head-fit support')
    payload = dict(character=status['character'], expectedCharacterInstanceId=status['characterInstanceId'],
                   expectedCharacterFullname=status['characterFullname'], expectedCameraInstanceId=status['cameraInstanceId'],
                   path=str(folder / 'fit-result.json'), jobPath=str(saved_job),
                   jobSha256=hashlib.sha256(saved_job.read_bytes()).hexdigest())
    receipt = _call(game_root, 'head-fit', payload, float(job.get('maxSeconds', 180)) + 90)
    (folder / 'fit-receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    return json.loads((folder / 'fit-result.json').read_text(encoding='utf-8-sig'))


def blender_classes():
    import bpy
    from bpy.props import StringProperty
    from bpy_extras.io_utils import ImportHelper

    class KKCHARA_OT_HeadCutFit(bpy.types.Operator, ImportHelper):
        bl_idname = 'kkchara.head_cut_fit'
        bl_label = '头模切割前快速求解'
        bl_description = '从目标语义作业计算 Maker 原生滑条与 ABMX，完整导出并恢复原卡；目标 Blender 网格保持原位'
        filename_ext = '.json'
        filter_glob: StringProperty(default='*.json', options={'HIDDEN'})

        def execute(self, context):
            try:
                path, _job = validate_job(self.filepath)
                folder = path.parent / ('head-fit-' + dt.datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6])
                self._state = {}
                game = str(context.scene.kkchara_live.game_root)
                self._started = time.monotonic()
                def work():
                    try:
                        self._state['result'] = run_fit(game, path, folder)
                    except Exception as exc:
                        self._state['error'] = str(exc)
                self._thread = threading.Thread(target=work, daemon=True)
                self._thread.start()
                self._timer = context.window_manager.event_timer_add(.3, window=context.window)
                context.window_manager.modal_handler_add(self)
                context.scene['KKLive_head_fit_output'] = str(folder)
                self.report({'INFO'}, '正在 Maker 内求解；完成后恢复原卡，结果保存在 ' + str(folder))
                return {'RUNNING_MODAL'}
            except Exception as exc:
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}

        def modal(self, context, event):
            if event.type != 'TIMER' or self._thread.is_alive():
                return {'PASS_THROUGH'}
            context.window_manager.event_timer_remove(self._timer)
            if 'error' in self._state:
                self.report({'ERROR'}, self._state['error'])
                return {'CANCELLED'}
            result = self._state['result']
            context.scene['KKLive_head_fit_result'] = json.dumps(result, ensure_ascii=False)
            if result['constraintsPassed']:
                self.report({'INFO'}, '切割约束通过，用时 %.1f 秒；可导入计算头部检查外观' % result['elapsedSeconds'])
            else:
                self.report({'WARNING'}, '已保存最佳候选，仍有约束未满足；请查看 fit-result.json')
            return {'FINISHED'}

    class KKCHARA_OT_ImportHeadCutFit(bpy.types.Operator, ImportHelper):
        bl_idname = 'kkchara.import_head_cut_fit'
        bl_label = '导入快速求解头部'
        bl_description = '选择 fit-result.json，导入完整计算头部，并输出独立瞳孔 FBX'
        filename_ext = '.json'
        filter_glob: StringProperty(default='*.json', options={'HIDDEN'})

        def execute(self, context):
            try:
                from .head_engineering import import_result
                result = import_result(self.filepath)
                self.report({'INFO'}, '已导入 %d 个网格；完整 FBX 与独立瞳孔已保存' % len(result['meshes']))
                return {'FINISHED'}
            except Exception as exc:
                self.report({'ERROR'}, str(exc))
                return {'CANCELLED'}

    return (KKCHARA_OT_HeadCutFit, KKCHARA_OT_ImportHeadCutFit)
