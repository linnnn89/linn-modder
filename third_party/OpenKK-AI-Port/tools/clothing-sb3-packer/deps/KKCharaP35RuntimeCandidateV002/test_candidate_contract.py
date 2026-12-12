import copy
import unittest
from unittest.mock import patch

from candidate_contract import compare_renderers, compare_rigs, validate_intake, compare_slot_sources


def matrix(z=0):
    return [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, z], [0, 0, 0, 1]]


def rig(z=0):
    return [{"path": "hips", "parentPath": "", "matrix": matrix(z)}]


def renderer():
    return {"geometryFingerprint": "geometry", "worldMatrix": matrix(),
            "topologyFingerprint": "topology", "positiveWeightFingerprint": "weights",
            "bonePaletteFingerprint": "palette", "bindposeFingerprint": "bindposes",
            "materialSlots": ["cloth"], "materialSourceFingerprint": "appearance",
            "orderedPaletteFullPaths": ["hips", "hips/waist"]}


def intake():
    return {"schema": "kkchara.p35-runtime-candidate-intake.v1", "mode": "RUNTIME_TEST_CANDIDATE_ONLY",
            "p3FinalVisualAccepted": False, "sourceThreadId": "test",
            "sources": {s: {"rigObject": "rig", "referenceCollection": "body"} for s in ("normal", "half")},
            "slots": [{"id": "skirt", "normalObjects": ["skirt"], "halfObjects": ["skirt"],
                       "relation": "TOPOLOGY_CHANGED", "makerCategory": 105, "makerSlot": "co_top",
                       "slotAssignmentPreservesSourceGarmentIdentity": True}]}


class CandidateTests(unittest.TestCase):
    def test_explicit_normal_only_attachment_keeps_independent_half_checks(self):
        slot = intake()['slots'][0]
        slot.update(normalObjects=['skirt','ring'], halfObjects=['skirt'], normalOnlyObjects=['ring'])
        result = compare_slot_sources(slot, [renderer(),renderer()], [renderer()])
        self.assertTrue(result['omittedObjectsNotExportedInHalf'])
        bad = renderer(); bad['orderedPaletteFullPaths'] = ['missing_from_normal']
        with self.assertRaises(ValueError): compare_slot_sources(slot,[renderer(),renderer()],[bad])
        slot['halfObjects'].append('ring')
        with self.assertRaises(ValueError): compare_slot_sources(slot,[renderer(),renderer()],[renderer(),renderer()])

    def test_unequal_ownership_without_explicit_declaration_still_fails(self):
        with self.assertRaises(ValueError):
            compare_slot_sources(intake()['slots'][0],[renderer(),renderer()],[renderer()])

    def test_cross_slot_assignment_not_false_garment_semantics(self):
        value = validate_intake(intake(), False)
        self.assertEqual(value["slots"][0]["id"], "skirt")
        self.assertEqual(value["slots"][0]["makerSlot"], "co_top")

    def test_original_top_can_occupy_shorts(self):
        value = intake()
        value["slots"][0].update(id="top", makerCategory=108, makerSlot="co_shorts")
        validate_intake(value, False)

    def test_no_visual_promotion(self):
        value = intake()
        value["p3FinalVisualAccepted"] = True
        with self.assertRaises(ValueError):
            validate_intake(value, False)

    def test_wrong_category_rejected(self):
        value = intake()
        value["slots"][0]["makerCategory"] = 108
        with self.assertRaises(ValueError):
            validate_intake(value, False)

    def test_duplicate_ownership_rejected(self):
        value = intake()
        value["slots"].append({**value["slots"][0], "id": "other"})
        with self.assertRaises(ValueError):
            validate_intake(value, False)

    def test_two_source_files_not_required_equal(self):
        value = intake()
        value["sources"]["normal"].update(blend={"path": "normal.blend", "sha256": "A"})
        value["sources"]["half"].update(blend={"path": "half.blend", "sha256": "B"})
        validate_intake(value, False)
        self.assertFalse(compare_rigs(rig(), rig())["sourceFileEqualityRequired"])

    def test_rig_drift_fails(self):
        with self.assertRaises(ValueError):
            compare_rigs(rig(), rig(0.01))

    def test_rig_001_tolerance(self):
        compare_rigs(rig(), rig(0.0009))

    def test_bone_parent_change_fails(self):
        other = rig()
        other[0]["parentPath"] = "different"
        with self.assertRaises(ValueError):
            compare_rigs(rig(), other)

    def test_nonfinite_rig_fails(self):
        with self.assertRaises(ValueError):
            compare_rigs(rig(), rig(float("nan")))

    def test_compact_half_palette_allowed(self):
        other = renderer()
        other.update(orderedPaletteFullPaths=["hips/waist"], topologyFingerprint="cropped", positiveWeightFingerprint="new-weights")
        compare_renderers([renderer()], [other], False)

    def test_foreign_half_bone_fails(self):
        other = renderer()
        other["orderedPaletteFullPaths"] = ["other/bone"]
        with self.assertRaises(ValueError):
            compare_renderers([renderer()], [other], False)

    def test_identical_half_reuse_checks_geometry_weights_transform_and_material(self):
        compare_renderers([renderer()], [renderer()], True)
        for key in ("geometryFingerprint", "positiveWeightFingerprint", "worldMatrix", "materialSourceFingerprint"):
            other = renderer()
            other[key] = "changed"
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare_renderers([renderer()], [other], True)


if __name__ == "__main__":
    unittest.main()
