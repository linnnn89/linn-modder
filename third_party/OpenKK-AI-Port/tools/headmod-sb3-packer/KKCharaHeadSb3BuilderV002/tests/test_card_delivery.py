import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import card_delivery as delivery
import runtime_profile as profile


class DeliveryTests(unittest.TestCase):
    def config(self, root, **extra):
        return delivery.resolve(delivery.validate(dict(characterName='Fuyutsuki', gameRoot=str(root), **extra), root))

    def test_next_version_uses_both_locations_and_exact_character(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); cfg = self.config(root)
            a, b = delivery.destinations(cfg); a.mkdir(parents=True); b.mkdir(parents=True)
            (a/'Fuyutsuki_v2.png').write_bytes(b'a'); (b/'fuyutsuki_v9.png').write_bytes(b'b')
            (b/'Other_v90.png').write_bytes(b'c')
            self.assertEqual(delivery.filename(self.config(root, versioned=True)), 'Fuyutsuki_v10.png')

    def test_default_same_name_replaces_both_copies_and_keeps_numbered_cards(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); cfg = self.config(root)
            self.assertEqual(delivery.filename(cfg), 'Fuyutsuki.png')
            source = root/'source.png'; source.write_bytes(b'old')
            first = delivery.publish(source,cfg)
            archived = delivery.destinations(cfg)[0]/'Fuyutsuki_v44.png'; archived.write_bytes(b'archive')
            source.write_bytes(b'new')
            second = delivery.publish(source,cfg)
            self.assertEqual(first['cards'],second['cards'])
            self.assertEqual([r['status'] for r in second['files']],['REPLACED','REPLACED'])
            self.assertTrue(all(Path(p).read_bytes()==b'new' for p in second['cards']))
            self.assertEqual(archived.read_bytes(),b'archive')

    def test_invalid_names_versions_and_conflicting_explicit_card_name(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name in ['../x', 'x/y', 'CON', 'x.', 'x:y', ' ']:
                with self.assertRaises(ValueError): delivery.validate(dict(characterName=name, gameRoot=d), root)
            for version in [0, -1, True, 'v2']:
                with self.assertRaises(ValueError): self.config(root, iteration=version)
            job = self.job(root); job['cardName'] = 'unrelated.png'; p=root/'job.json';p.write_text(json.dumps(job))
            with self.assertRaisesRegex(ValueError, 'conflicts'): profile.load_job(p)

    def test_versioned_flag_overrides_current_same_name_filename(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);job=self.job(root);job['delivery'].pop('iteration')
            job['cardName']='Fuyutsuki.png'
            path=root/'job.json';path.write_text(json.dumps(job))
            self.assertEqual(profile.load_job(path, check_files=False)['cardName'],'Fuyutsuki.png')
            self.assertEqual(profile.load_job(path, check_files=False, versioned=True)['cardName'],'Fuyutsuki_v1.png')

    def test_both_copies_are_identical_and_repeated_publish_is_noop(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); src=root/'source.png'; src.write_bytes(b'card-payload'); cfg=self.config(root, iteration=1)
            first=delivery.publish(src,cfg); self.assertTrue(first['gameWritten'])
            self.assertTrue(all(Path(p).read_bytes()==src.read_bytes() for p in first['cards']))
            second=delivery.publish(src,cfg); self.assertFalse(second['gameWritten'])
            self.assertTrue(all(r['status']=='UNCHANGED' for r in second['files']))

    def test_second_destination_conflict_prevents_first_copy(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);src=root/'source.png';src.write_bytes(b'new');cfg=self.config(root,iteration=1)
            a,b=[p/delivery.filename(cfg) for p in delivery.destinations(cfg)]
            b.parent.mkdir(parents=True);b.write_bytes(b'existing')
            with self.assertRaisesRegex(ValueError,'conflict'):delivery.publish(src,cfg)
            self.assertFalse(a.exists());self.assertEqual(b.read_bytes(),b'existing')

    def test_failed_second_write_rolls_back_only_own_first_copy(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);src=root/'source.png';src.write_bytes(b'card');cfg=self.config(root,iteration=1)
            real=delivery.os.link;count=0
            def fail_second(s,t):
                nonlocal count
                count+=1
                if count==2:raise OSError('disk write failed')
                real(s,t)
            with patch.object(delivery.os,'link',side_effect=fail_second):
                with self.assertRaises(OSError):delivery.publish(src,cfg)
            self.assertTrue(all(not (p/delivery.filename(cfg)).exists()for p in delivery.destinations(cfg)))
            self.assertEqual(src.read_bytes(),b'card')

    def test_failed_replacement_restores_the_original_first_copy(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);src=root/'source.png';src.write_bytes(b'old');cfg=self.config(root)
            plan=delivery.publish(src,cfg)
            a,b=map(Path,plan['cards'])
            src.write_bytes(b'new')
            real=Path.replace
            def fail_second(staged,dest):
                if Path(dest) == b: raise OSError('second location locked')
                return real(staged,dest)
            with patch.object(Path,'replace',new=fail_second):
                with self.assertRaisesRegex(OSError,'second location locked'):delivery.publish(src,cfg)
            self.assertEqual((a.read_bytes(), b.read_bytes()),(b'old',b'old'))

    def job(self,root):
        source=os.environ.get('KK_HEADMOD_TEST_CARD','<KK_GAME_ROOT>/UserData/chara/female/Fuyutsuki_v1.png')
        return dict(schema=profile.SCHEMA,name='Final card delivery',templateCard=source,outputDirectory=str(root/'build'),
                    parameters=[],appearance=[],accessoryGuards=[],cardCover={'mode':'preserve'},
                    delivery=dict(characterName='Fuyutsuki',iteration=1,gameRoot=str(root)))

    def test_real_card_build_naming_roundtrip_dual_save_and_zipmod_reuse(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);job=self.job(root);folder=root/'mods/openkk/Fuyutsuki';folder.mkdir(parents=True)
            bundle=folder/'existing.zipmod'
            with zipfile.ZipFile(bundle,'w')as z:z.writestr('manifest.xml','<manifest><guid>test.delivery</guid></manifest>')
            before=bundle.read_bytes();job['delivery']['zipmods']=[str(bundle)]
            p=root/'job.json';p.write_text(json.dumps(job));resolved=profile.load_job(p)
            planned=profile.plan(resolved);self.assertFalse(Path(resolved['outputDirectory']).exists())
            self.assertEqual(Path(planned['card']).name,'Fuyutsuki_v1.png')
            result=profile.build(resolved)
            self.assertEqual(result['delivery']['status'],'PASS_DUAL_LOCATION_CARD_DELIVERY')
            for target in result['delivery']['cards']:
                self.assertEqual(Path(target).read_bytes(),Path(job['templateCard']).read_bytes())
            self.assertEqual(bundle.read_bytes(),before);self.assertFalse(result['zipmodChanged'])


if __name__=='__main__':unittest.main()
