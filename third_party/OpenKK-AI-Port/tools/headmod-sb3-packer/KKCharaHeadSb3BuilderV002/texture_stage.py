"""H16 image preparation stage; geometry extraction is explicit and read-only."""
import copy
import json
import sys
from pathlib import Path

from head_builder import path, require, dump, run

ROOT = Path(__file__).resolve().parent
PREPARE = ROOT.parent / 'KKCharaheadmod/prepare_head_textures.py'


def load_job(job_path, output_override=None, check_files=True):
    source = Path(job_path).resolve()
    job = json.loads(source.read_text(encoding='utf-8-sig'))
    base = source.parent
    require(isinstance(job.get('character'), str) and job['character'].strip(), 'character required')
    require(not any(c in job['character'] for c in '/\\:\"\r\n') and job['character'] not in ['.', '..'], 'Invalid character prefix')
    mode = job.get('color_transform', 'ps_to_kk')
    require(mode in ['ps_to_kk', 'none'], 'Unknown color_transform')
    job['source'] = path(job['source'], base)
    job['output_directory'] = path(output_override, Path.cwd()) if output_override else path(job['output_directory'], base)
    files = [job['source'], str(PREPARE)]
    if mode == 'ps_to_kk':
        job['lut_cmd'] = path(job['lut_cmd'], base)
        files.append(job['lut_cmd'])
    geometry_source = job.get('geometrySource')
    require(bool(geometry_source) != bool(job.get('geometry')), 'Specify exactly one of geometry or geometrySource')
    if geometry_source:
        for key in ['blend', 'blender']:
            geometry_source[key] = path(geometry_source[key], base)
            files.append(geometry_source[key])
        objects = geometry_source.get('objects', [])
        require(objects and all(isinstance(o.get('name'), str) and o['name'] and
                                isinstance(o.get('uvLayer'), str) and o['uvLayer'] for o in objects), 'Explicit object names and UV layers required')
        require(len({o['name'] for o in objects}) == len(objects), 'Duplicate geometry object')
        require(set(job.get('skin_objects', ['Face'])) <= {o['name'] for o in objects}, 'Skin object not included in geometrySource')
        files.append(str(ROOT / 'read_uv_geometry.py'))
    else:
        job['geometry'] = path(job['geometry'], base)
        files.append(job['geometry'])
    # Parameter presence is checked before allocating an output or starting Blender.
    required = ['uv_padding_pixels', 'accessory_rectangles_xy', 'unused_fill_rgb',
                'detail_blue_base', 'detail_blue_features', 'features']
    if job.get('special_cleanup_enabled', True):
        required += ['lower_line_polygon_xy', 'lower_line_red_minus_green', 'lower_line_green_max', 'lower_line_padding_pixels']
    require(all(k in job for k in required), 'Missing texture preparation settings')
    for feature in job['features'] + job.get('feature_cutouts', []):
        require(feature['rx'] > 0 and feature['rz'] > 0, 'Feature radii must be positive')
    if check_files:
        for filename in files:
            require(Path(filename).is_file(), 'Input missing: ' + filename)
    return job


def plan(job):
    folder = Path(job['output_directory'])
    return {'status': 'PLANNED_NOT_EXECUTED', 'stage': 'textures', 'source': job['source'],
            'geometry': job.get('geometrySource', job.get('geometry')), 'output': str(folder),
            'textures': [str(folder / 'textures' / (job['character'] + suffix + '.png')) for suffix in ['_face', '_special', '_dm']],
            'colorTransform': job.get('color_transform', 'ps_to_kk'), 'writesBlend': False,
            'review': 'Inspect the three images before applying the materials stage.'}


def build(job):
    folder = Path(job['output_directory'])
    require(not folder.exists(), 'Refusing existing output directory: ' + str(folder))
    folder.mkdir(parents=True)
    result = {'status': 'RUNNING', 'stage': 'textures'}
    step = 'extract_geometry'
    try:
        resolved = copy.deepcopy(job)
        dump(folder / 'resolved-job.json', resolved)
        if job.get('geometrySource'):
            resolved['geometry'] = str(folder / 'uv-geometry.json')
            source = job['geometrySource']
            run([source['blender'], '--background', source['blend'], '--python', ROOT / 'read_uv_geometry.py',
                 '--', folder / 'resolved-job.json', resolved['geometry']], folder / 'extract.log')
            require(Path(resolved['geometry']).is_file(), 'Blender did not produce geometry')
        step = 'prepare_textures'
        resolved['output_directory'] = str(folder / 'textures')
        dump(folder / 'resolved-texture-recipe.json', resolved)
        run([sys.executable, PREPARE, folder / 'resolved-texture-recipe.json'], folder / 'prepare.log')
        report_path = folder / 'textures/texture-report.json'
        report = json.loads(report_path.read_text(encoding='utf-8-sig'))
        require(report.get('status') == 'PREPARED_HEAD_TEXTURES_V001', 'Texture preparation did not finish')
        require(report['alpha_preserved'] and report['special_outside_mask_difference'] == 0
                and report['used_or_padding_pixels_changed'] == 0, 'Texture pixel preservation checks failed')
        textures = plan(job)['textures']
        require(all(Path(p).is_file() and Path(p).stat().st_size > 0 for p in textures), 'Prepared texture missing')
        result.update(status='READY_FOR_TEXTURE_REVIEW', textures=textures, report=str(report_path))
    except Exception as exc:
        result.update(status='FAILED', step=step, error=str(exc))
        dump(folder / 'build-result.json', result)
        raise
    dump(folder / 'build-result.json', result)
    return result
