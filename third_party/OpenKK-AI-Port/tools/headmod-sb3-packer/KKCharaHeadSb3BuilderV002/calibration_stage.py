"""Solve bounded local KKLive response samples; never guesses slider semantics."""
from pathlib import Path
import json
import numpy as np
from head_builder import require, keys, path, dump
from runtime_profile import validate_parameter, number


def source_ratios(source):
    required = ['headWidthM', 'headHeightM', 'headDepthM', 'totalHeightM', 'neckGapM', 'heightBasis']
    keys(source, required, required, 'source measurements')
    for key in required[:-1]: require(number(source[key]) > 0, 'Source measurement must be positive')
    require(source['heightBasis'] in ('bare-body', 'shoe-ground-estimate'), 'Declare the height uncertainty basis')
    h = source['headHeightM']
    return dict(headsTall=source['totalHeightM']/h, widthToHeight=source['headWidthM']/h,
                depthToHeight=source['headDepthM']/h, neckGapToHeadHeight=source['neckGapM']/h,
                heightBasis=source['heightBasis'])


def load_job(filename, output_override=None, check_files=True):
    filename = Path(filename).resolve(); j = json.loads(filename.read_text(encoding='utf-8-sig'))
    required = ['schema', 'name', 'outputDirectory', 'source', 'measurementDefinition', 'metrics', 'controls', 'baseline', 'samples']
    keys(j, required + ['notes'], required, 'calibration')
    require(j['schema'] == 'kkchara.head-calibration.v1', 'Unsupported calibration schema')
    source_ratios(j['source'])
    require(isinstance(j['measurementDefinition'], str) and j['measurementDefinition'].strip(), 'Describe coordinate space, pose and landmarks')
    require(j['metrics'] and j['controls'], 'Empty calibration')
    names = [m['name'] for m in j['metrics']]; require(len(set(names)) == len(names), 'Duplicate metric')
    for m in j['metrics']:
        keys(m, ['name', 'target', 'tolerance', 'unit'], ['name', 'target', 'tolerance', 'unit'], 'metric')
        number(m['target']); require(number(m['tolerance']) > 0, 'Positive metric tolerance required')
        require(m['unit'] in ('m', 'ratio', 'maker'), 'Explicit metric unit required')
    require(set(j['baseline']) == set(names), 'Baseline metric set mismatch')
    for v in j['baseline'].values(): number(v)
    seen = set()
    for c in j['controls']:
        keys(c, ['name', 'binding', 'value', 'lower', 'upper'], ['name', 'binding', 'value', 'lower', 'upper'], 'control')
        validate_parameter(dict(binding=c['binding'], value=c['value']))
        require(number(c['lower']) <= c['value'] <= number(c['upper']) and c['lower'] < c['upper'], 'Invalid control bounds')
        token = json.dumps(c['binding'], sort_keys=True)
        require(c['name'] not in seen and token not in seen, 'Duplicate control'); seen.update([c['name'], token])
    cnames = {c['name'] for c in j['controls']}
    for s in j['samples']:
        keys(s, ['control', 'value', 'metrics'], ['control', 'value', 'metrics'], 'one-control sample')
        require(s['control'] in cnames and set(s['metrics']) == set(names), 'Sample control/metrics mismatch')
        number(s['value'])
        for v in s['metrics'].values(): number(v)
    j['outputDirectory'] = str(Path(output_override).resolve()) if output_override else path(j['outputDirectory'], filename.parent)
    return j


def solve(j):
    names = [m['name'] for m in j['metrics']]
    y0 = np.array([j['baseline'][n] for n in names], float)
    target = np.array([m['target'] for m in j['metrics']], float)
    tol = np.array([m['tolerance'] for m in j['metrics']], float)
    columns = []; sample_error = {}
    for c in j['controls']:
        samples = [s for s in j['samples'] if s['control'] == c['name']]
        require(samples, 'No samples for ' + c['name'])
        dx = np.array([s['value'] - c['value'] for s in samples], float)
        require(np.dot(dx, dx) > 1e-18, 'Samples do not perturb control: ' + c['name'])
        dy = np.array([[s['metrics'][n] for n in names] for s in samples]) - y0
        slope = dx @ dy / np.dot(dx, dx)
        require(np.linalg.norm(slope/tol) > 1e-8, 'Unresponsive control; remove it or measure another channel: ' + c['name'])
        columns.append(slope)
        sample_error[c['name']] = float(np.max(abs((dy - dx[:, None]*slope)/tol)))
    jac = np.array(columns).T; a = jac/tol[:, None]; b = (target-y0)/tol
    require(np.linalg.matrix_rank(a) == len(columns), 'Indistinguishable controls; fit native controls then residuals separately')
    lo = np.array([c['lower']-c['value'] for c in j['controls']]); hi = np.array([c['upper']-c['value'] for c in j['controls']])
    x = np.clip(np.linalg.lstsq(a, b, rcond=None)[0], lo, hi)
    converged = False
    for iteration in range(10000):
        previous = x.copy()
        for i in range(len(x)):
            residual = b-a@x+a[:, i]*x[i]
            x[i] = np.clip(a[:, i]@residual/(a[:, i]@a[:, i]), lo[i], hi[i])
        if np.max(abs(x-previous)) < 1e-11:
            converged = True; break
    require(converged, 'Bounded solver did not converge')
    predicted = y0+jac@x
    params = [dict(binding=c['binding'], value=float(c['value']+dx)) for c, dx in zip(j['controls'], x)]
    for row in params: validate_parameter(row)
    return dict(status='CALIBRATION_CANDIDATE_REQUIRES_KKLIVE_RESAMPLE', parameters=params,
                sourceRatios=source_ratios(j['source']), measurementDefinition=j['measurementDefinition'],
                metrics=[dict(name=n, target=float(t), predicted=float(p), error=float(p-t), withinTolerance=bool(abs(p-t)<=q)) for n,t,p,q in zip(names,target,predicted,tol)],
                jacobian=jac.tolist(), sampleNonlinearityInToleranceUnits=sample_error,
                allPredictedWithinTolerance=bool(np.all(abs(predicted-target)<=tol)),
                runtimeVerified=False, visualAccepted=False,
                note='Local response prediction only. Apply through existing KKLive, read back quantized parameters and actual matrices, then resample if necessary.')


def plan(j):
    return dict(status='PLANNED_NOT_EXECUTED', sourceRatios=source_ratios(j['source']), metrics=j['metrics'], controls=j['controls'], output=j['outputDirectory'])


def build(j):
    result = solve(j); out = Path(j['outputDirectory'])
    require(not out.exists(), 'Refusing existing output directory')
    out.mkdir(parents=True); dump(out/'resolved-job.json', j); dump(out/'build-result.json', result)
    return result
