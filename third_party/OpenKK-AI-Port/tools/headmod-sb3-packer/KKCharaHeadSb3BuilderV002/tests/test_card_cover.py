import copy
import io
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import card_cover
import runtime_profile as profile
from kkchara.card import load_card


class StudentCoverTests(unittest.TestCase):
    def job(self, output):
        job = profile.load_job(ROOT / 'examples/ema-runtime-profile.json', check_files=False)
        fixture = os.environ.get('KK_HEADMOD_TEST_CARD', str(ROOT.parents[1] /
            'artifacts/sakuraba-ema-koikatu-port/47-card-cover-20260907-v001/source-card.png'))
        job.update(templateCard=fixture, outputDirectory=str(output), parameters=[], appearance=[], accessoryGuards=[])
        return job

    def test_default_cover_preserves_payload_portrait_and_all_pixels_except_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self.job(Path(tmp) / 'first')
            self.assertEqual(job['cardCover'], {'mode': 'student-id'})
            source = load_card(job['templateCard'])
            original = Path(job['templateCard']).read_bytes()
            result = profile.build(job); destination = Path(result['card'])
            actual = load_card(str(destination))
            self.assertEqual(destination.read_bytes()[len(actual.image):], original[len(source.image):])
            self.assertEqual(actual.face_image, source.face_image)
            before = np.asarray(Image.open(io.BytesIO(source.face_image)).convert('RGBA'))
            after = np.asarray(Image.open(io.BytesIO(actual.image)).convert('RGBA'))
            self.assertEqual(before.shape, after.shape)
            y, x = np.where(np.any(before != after, axis=2))
            self.assertGreater(len(x), 20)
            self.assertGreater(int(y.min()), before.shape[0] * .85)
            self.assertLess(int(x.max()), before.shape[1] * .4)
            self.assertEqual(result['cardCover']['watermark'], 'openkk')
            # Rebuild from an already processed card: raw portrait prevents double stamping.
            job.update(templateCard=str(destination), outputDirectory=str(Path(tmp) / 'second'))
            again = profile.build(job)
            self.assertEqual(Path(again['card']).read_bytes(), destination.read_bytes())

    def test_explicit_preserve_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self.job(Path(tmp) / 'output'); job['cardCover'] = {'mode': 'preserve'}
            result = profile.build(job)
            self.assertEqual(Path(result['card']).read_bytes(), Path(job['templateCard']).read_bytes())

    def test_default_still_applies_with_character_parameter_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = self.job(Path(tmp) / 'output')
            source = load_card(job['templateCard']); before = copy.deepcopy(source['Custom'].data)
            value = .25 if before['face']['shapeValueFace'][0] != .25 else .75
            job['parameters'] = [dict(binding=dict(kind='face', index=0), value=value)]
            result = profile.build(job); actual = load_card(result['card'])
            before['face']['shapeValueFace'][0] = value
            self.assertTrue(profile.equal_serialized(actual['Custom'].data, before))
            self.assertEqual(actual.face_image, source.face_image)
            self.assertNotEqual(actual.image, source.image)
            self.assertFalse(result['cardPayloadByteIdentical'])

    def test_missing_portrait_requires_explicit_source_or_preserve(self):
        source = SimpleNamespace(image=b'original', face_image=None)
        with self.assertRaisesRegex(ValueError, 'Missing PNG student portrait'):
            card_cover.prepare(source, {})
        self.assertEqual(card_cover.prepare(source, {'mode': 'preserve'})[0], b'original')
        with self.assertRaisesRegex(ValueError, 'portraitPath requires'):
            card_cover.validate(dict(mode='preserve', portraitPath='x.png'), ROOT)


if __name__ == '__main__':
    unittest.main()
