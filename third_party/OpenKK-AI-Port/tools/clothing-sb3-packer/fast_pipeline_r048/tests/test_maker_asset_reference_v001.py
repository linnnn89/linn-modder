import sys, tempfile, unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fast_pipeline_v001.maker_asset_reference_v001 import validate_maker_prefab_reference
from fast_pipeline_v001.package_v001 import build_zipmod


class MakerAssetReferenceTests(unittest.TestCase):
    def rows(self, *names):
        return [{'assetPath': name, 'pathId': i+1, 'type': 'GameObject'} for i, name in enumerate(names)]

    def test_stale_top_and_bottom_names_are_rejected(self):
        for old, actual in [('SSR4_TOP','p_o_top_tsyatu01'), ('p_o_bot_pants03','p_o_bot_pants01')]:
            with self.subTest(old=old), patch('fast_pipeline_v001.maker_asset_reference_v001._prefab_entries',
                    return_value=self.rows('assets/generated/'+actual+'.prefab')):
                with self.assertRaisesRegex(ValueError, 'MAKER_PREFAB_REFERENCE_INVALID'):
                    validate_maker_prefab_reference(Path('bundle'), 'garment', old)
                result = validate_maker_prefab_reference(Path('bundle'), 'garment', actual)
                self.assertTrue(result['assetPath'].endswith(actual+'.prefab'))

    def test_ambiguous_basename_requires_full_asset_path(self):
        with patch('fast_pipeline_v001.maker_asset_reference_v001._prefab_entries',
                return_value=self.rows('assets/a/item.prefab','assets/b/item.prefab')):
            with self.assertRaisesRegex(ValueError, 'matches=2'):
                validate_maker_prefab_reference(Path('bundle'), 'item', 'item')
            validate_maker_prefab_reference(Path('bundle'), 'item', 'assets/a/item.prefab')

    def test_non_prefab_target_type_rejected(self):
        with patch('fast_pipeline_v001.maker_asset_reference_v001._prefab_entries',
                return_value=[{'assetPath':'assets/item.prefab','type':'Texture2D','pathId':1}]):
            with self.assertRaises(ValueError):
                validate_maker_prefab_reference(Path('bundle'), 'item', 'item')

    def test_native_named_gameobject_container_needs_no_prefab_extension(self):
        reader=SimpleNamespace(type=SimpleNamespace(name='GameObject'),path_id=31)
        with tempfile.TemporaryDirectory() as tmp, patch('UnityPy.load',
                return_value=SimpleNamespace(container={'p_cf_head_00':reader})):
            bundle=Path(tmp)/'native.unity3d';bundle.write_bytes(b'container-fixture')
            result=validate_maker_prefab_reference(bundle,'head','p_cf_head_00')
            self.assertEqual(31,result['pathId'])

    def test_bad_reference_cannot_publish_zip_including_reused_bundle(self):
        with tempfile.TemporaryDirectory() as tmp, patch('fast_pipeline_v001.maker_asset_reference_v001._prefab_entries', return_value=[]):
            root=Path(tmp); bundle=root/'reused.unity3d';bundle.write_bytes(b'existing-bundle')
            out=root/'candidate.zipmod'
            with self.assertRaisesRegex(ValueError, 'MAKER_PREFAB_REFERENCE_INVALID'):
                build_zipmod(output=out, identity={'guid':'x','modName':'x','version':'1','author':'x'},
                    slots=[{'id':'x','maker':{'mainData':'missing'}}],bundles={'x':bundle},list_ids={'x':1})
            self.assertFalse(out.exists())

    def test_real_bundle_can_be_moved_and_deleted_after_inspection(self):
        source=Path(__file__).resolve().parents[1]/'qualification/input-contract-r029/openkk_exusiai_ncv_fast_v001_top.unity3d'
        if not source.is_file(): self.skipTest('Real bundle fixture is not installed')
        with tempfile.TemporaryDirectory() as tmp:
            bundle=Path(tmp)/'metadata-probe.unity3d';bundle.write_bytes(source.read_bytes())
            validate_maker_prefab_reference(bundle,'top','p_o_top_tsyatu01')
            moved=bundle.with_name('relocated.unity3d');bundle.rename(moved);moved.unlink()

if __name__ == '__main__': unittest.main()
