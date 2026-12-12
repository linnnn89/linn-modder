import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import msgpack
from kkchara.card import load_card

ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import runtime_profile as profile
import shoe_binding as shoes


class ShoeBindingTests(unittest.TestCase):
    def fixture(self):
        return os.environ.get('KK_HEADMOD_TEST_CARD', str(ROOT.parents[1] /
            'artifacts/sakuraba-ema-koikatu-port/47-card-cover-20260907-v001/source-card.png'))

    def job(self, tmp):
        config = dict(schema=profile.SCHEMA, name='shoe test', templateCard=self.fixture(),
            outputDirectory=str(Path(tmp)/'output'), cardName='test.png', parameters=[],
            accessoryGuards=[], appearance=[], cardCover=dict(mode='preserve'),
            shoeBinding=dict(mode='same-as-indoor', coordinates='all'))
        filename = Path(tmp)/'job.json'; filename.write_text(json.dumps(config), encoding='utf-8')
        return profile.load_job(filename)

    def test_real_build_syncs_all_outfits_and_preserves_other_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self.job(tmp); original = Path(self.fixture()).read_bytes()
            source = load_card(self.fixture()); result = profile.build(job); actual = load_card(result['card'])
            self.assertTrue(result['shoeBinding']['changed']); self.assertFalse(result['cardPayloadByteIdentical'])
            self.assertEqual(actual.image, source.image); self.assertEqual(actual.face_image, source.face_image)
            self.assertEqual(actual.unknown_blockdata, source.unknown_blockdata)
            expected_coords = copy.deepcopy(source['Coordinate'].data)
            for co in expected_coords: co['clothes']['parts'][8] = copy.deepcopy(co['clothes']['parts'][7])
            self.assertTrue(profile.equal_serialized(actual['Coordinate'].data, expected_coords))
            for name in ('Custom', 'Parameter', 'Status'):
                self.assertTrue(profile.equal_serialized(actual[name].data, source[name].data))
            for k, v in source['KKEx'].data.items():
                if k not in (shoes.ME, shoes.RESOLVER):
                    self.assertTrue(profile.equal_serialized(actual['KKEx'].data[k], v), k)
            source_info = source['KKEx'].data[shoes.RESOLVER][1]['info']
            actual_info = actual['KKEx'].data[shoes.RESOLVER][1]['info']
            outer = [msgpack.unpackb(b,raw=False) for b in actual_info if
                     'ClothesShoesOuter' in msgpack.unpackb(b,raw=False)['Property']]
            self.assertEqual(len(outer), len(expected_coords))
            for ci, row in enumerate(outer):
                self.assertEqual(row['Property'],f'outfit{ci}.ChaFileClothes.ClothesShoesOuter')
                self.assertEqual(row['Slot'],expected_coords[ci]['clothes']['parts'][7]['id'])
                self.assertEqual(row['CategoryNo'],112)
            self.assertEqual([b for b in actual_info if 'ClothesShoesOuter' not in
                msgpack.unpackb(b,raw=False)['Property']], source_info)
            old_me=source['KKEx'].data[shoes.ME][1]; new_me=actual['KKEx'].data[shoes.ME][1]
            self.assertEqual(old_me['TextureDictionary'],new_me['TextureDictionary'])
            for name, rows in old_me.items():
                if not isinstance(rows,list): continue
                self.assertEqual([r for r in new_me[name] if not (r.get('ObjectType')==1 and r.get('Slot')==8)],rows)
                for ci in range(len(expected_coords)):
                    expected=[dict(r,Slot=8) for r in rows if shoes.scoped(r,ci,7)]
                    actual_rows=[r for r in new_me[name] if shoes.scoped(r,ci,8)]
                    self.assertEqual(actual_rows,expected)
            self.assertEqual(Path(self.fixture()).read_bytes(),original)
            # A second finalization must neither duplicate rows nor reserialize unchanged payload.
            job.update(templateCard=result['card'],outputDirectory=str(Path(tmp)/'repeat'))
            second=profile.build(job)
            self.assertFalse(second['shoeBinding']['changed'])
            self.assertEqual(Path(second['card']).read_bytes(),Path(result['card']).read_bytes())

    def test_full_me_rows_copy_and_stale_outdoor_settings_are_removed(self):
        card=load_card(self.fixture()); me=card['KKEx'].data[shoes.ME][1]
        common=dict(ObjectType=1,CoordinateIndex=0,Slot=7)
        additions={
            'RendererPropertyList':dict(RendererName='shoe_mesh',Property=0,Value='True',ValueOriginal='False'),
            'MaterialShaderList':dict(MaterialName='shoe',ShaderName='shader',ShaderNameOriginal='old',RenderQueue=2450,RenderQueueOriginal=2000),
            'MaterialFloatPropertyList':dict(MaterialName='shoe',Property='Gloss',Value='0.2',ValueOriginal='0.7'),
            'MaterialColorPropertyList':dict(MaterialName='shoe',Property='Color',Value=[1.,.8,.7,1.],ValueOriginal=[0.,0.,0.,1.])}
        for name,row in additions.items():
            me.setdefault(name,[]).append(dict(common,**row))
            me[name].append(dict(common,Slot=8,**dict(row,Value='obsolete')))
        texture=next(r for r in me['MaterialTexturePropertyList'] if shoes.scoped(r,0,7))
        texture.update(Offset=[.2,.3],Scale=[.8,.9],OffsetOriginal=[0.,0.],ScaleOriginal=[1.,1.])
        other_coords=copy.deepcopy(card['Coordinate'].data[1:]); before=copy.deepcopy(me)
        shoes.apply(card,dict(mode='same-as-indoor',coordinates=[0]))
        self.assertEqual(card['Coordinate'].data[1:],other_coords)
        for name,rows in before.items():
            if not isinstance(rows,list): continue
            expected=[dict(r,Slot=8) for r in rows if shoes.scoped(r,0,7)]
            self.assertEqual([r for r in me[name] if shoes.scoped(r,0,8)],expected)
        self.assertEqual(me['TextureDictionary'],before['TextureDictionary'])

    def test_source_identity_failure_produces_no_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            job=self.job(tmp); card=load_card(self.fixture())
            card['Coordinate'].data[0]['clothes']['parts'][7]['id']+=1
            bad=Path(tmp)/'bad-source.png'; card.save(str(bad)); job['templateCard']=str(bad)
            with self.assertRaisesRegex(ValueError,'stable Sideloader'):
                profile.build(job)
            self.assertFalse(Path(job['outputDirectory']).exists())

    def test_missing_source_reference_is_not_guessed(self):
        card=load_card(self.fixture()); info=card['KKEx'].data[shoes.RESOLVER][1]['info']
        info[:]=[b for b in info if msgpack.unpackb(b,raw=False)['Property']!='outfit0.ChaFileClothes.ClothesShoesInner']
        with self.assertRaisesRegex(ValueError,'category-112'):
            shoes.apply(card,dict(mode='same-as-indoor',coordinates=[0]))

    def test_preserve_keeps_distinct_shoes_and_me(self):
        card=load_card(self.fixture()); before=copy.deepcopy(card['KKEx'].data); co=copy.deepcopy(card['Coordinate'].data)
        self.assertFalse(shoes.apply(card,dict(mode='preserve'))['changed'])
        self.assertEqual(card['KKEx'].data,before); self.assertEqual(card['Coordinate'].data,co)

    def test_invalid_coordinate_selection_rejected(self):
        for value in ([],[0,0],[-1],[True]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                shoes.validate(dict(mode='same-as-indoor',coordinates=value))


if __name__=='__main__':unittest.main()
