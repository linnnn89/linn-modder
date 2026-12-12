import copy
import tempfile
import unittest
from pathlib import Path

from fast_pipeline_v001 import native_bind_space_v001 as native
from fast_pipeline_v001.util import atomic_json_new, sha256_file


class NativeBindAuthorityTests(unittest.TestCase):
    def setUp(self):
        identity = [1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]
        self.capture = {
            'schema': 'kkchara.native-body-snapshot.v1',
            'coordinateSpace': 'Unity/ChaControl-root-local; o_body_a raw bind vertices are already in body bind/root space',
            'bones': [dict(path='body/cf_j_root/skin', skinIndex=0, currentRootMatrix=identity, bindPose=identity),
                      dict(path='body/cf_j_root/helper', skinIndex=-1, currentRootMatrix=identity, bindPose=[])],
        }

    def test_original_bind_is_retained_independently_of_fitted_pose(self):
        self.capture['bones'][0]['currentRootMatrix'] = [2,0,0,3,0,1,0,1,0,0,1,0,0,0,0,1]
        rows = native.authority_text(self.capture).splitlines()
        self.assertEqual(rows[1].split('\t')[1], '1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1')
        self.assertEqual(rows[2].split('\t')[1], '')

    def test_duplicate_full_path_rejected(self):
        self.capture['bones'].append(copy.deepcopy(self.capture['bones'][0]))
        with self.assertRaisesRegex(ValueError, 'Duplicate'): native.authority_text(self.capture)

    def test_missing_body_bind_rejected(self):
        self.capture['bones'][0]['bindPose'] = []
        with self.assertRaisesRegex(ValueError, '4x4'): native.authority_text(self.capture)

    def test_singular_bind_rejected(self):
        self.capture['bones'][0]['bindPose'][0] = 0
        with self.assertRaisesRegex(ValueError, 'singular'): native.authority_text(self.capture)

    def test_unknown_coordinate_space_rejected(self):
        self.capture['coordinateSpace'] = 'renderer local'
        with self.assertRaisesRegex(ValueError, 'convention'): native.authority_text(self.capture)

    def test_pinned_authority_rederived_and_tamper_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'capture.json'
            atomic_json_new(source, self.capture)
            authority = {'bindSpacePolicy': native.POLICY, 'nativeRigSources': {'nativeCapture': {'path':str(source), 'sha256':sha256_file(source)}}}
            contract = {}
            native.prepare(authority, contract, root)
            path = native.validate(authority, contract)
            path.write_text(path.read_text().replace('cf_j_root/skin', 'cf_j_root/wrong'), encoding='utf-8')
            contract['nativeBindSpace']['tsv']['sha256'] = sha256_file(path)
            with self.assertRaisesRegex(ValueError, 'derive'): native.validate(authority, contract)

    def test_palette_limit_is_checked_at_actual_renderer_input(self):
        from fast_pipeline_v001.multi_renderer_v001 import validate_renderer_palette
        validate_renderer_palette(255, 'one_draw_mesh')
        for count in (0, 256, 345):
            with self.assertRaisesRegex(ValueError, 'not a game or shared skeleton limit'):
                validate_renderer_palette(count, 'one_draw_mesh')


if __name__ == '__main__': unittest.main()
