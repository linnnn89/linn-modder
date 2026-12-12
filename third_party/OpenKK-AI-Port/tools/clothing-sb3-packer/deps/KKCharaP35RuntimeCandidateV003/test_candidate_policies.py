import copy
import unittest

from candidate_contract import (NORMAL_WEIGHT_MAP, SCHEMA, STRICT_HALF, compare_renderers,
                                compare_rigs, compare_slot_sources, half_weight_policy,
                                normal_alias, required_source_states, slot_source_states,
                                state_map, validate_intake)
from run_candidate import blender_command
from test_candidate_contract import intake, matrix, renderer, rig


def skin(paths, *, weights="weights", topology="topology", z=0):
    return {"topologyFingerprint": topology, "positiveWeightFingerprint": weights,
            "orderedPaletteFullPaths": paths,
            "rigRestRows": [{"path": path, "parentPath": "", "matrix": matrix()} for path in paths],
            "bindposes": [{"bonePath": path, "matrix": matrix(z)} for path in paths]}


class ExplicitPolicyTests(unittest.TestCase):
    def test_v2_intake_accepts_bra_and_explicit_mapping(self):
        value = intake()
        value["schema"] = SCHEMA
        value["slots"][0].update(id="originalTop", makerCategory=107, makerSlot="co_bra",
                                  halfWeightPolicy=NORMAL_WEIGHT_MAP)
        validate_intake(value, False)

    def test_unknown_policy_rejected(self):
        for field, value in [("halfWeightPolicy", "AUTO_GUESS"), ("statePolicy", "FILL_HALF")]:
            document = intake()
            document["slots"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_intake(document, False)

    def test_default_remains_strict(self):
        slot = intake()["slots"][0]
        self.assertEqual(half_weight_policy(slot), STRICT_HALF)
        other = renderer()
        other["orderedPaletteFullPaths"] = ["foreign"]
        with self.assertRaises(ValueError):
            compare_slot_sources(slot, [renderer()], [other])
        with self.assertRaises(ValueError):
            compare_slot_sources(slot, [renderer(), renderer()], [renderer()])

    def test_explicit_map_accepts_different_source_counts_and_palettes(self):
        slot = {**intake()["slots"][0], "halfWeightPolicy": NORMAL_WEIGHT_MAP}
        other = renderer()
        other["orderedPaletteFullPaths"] = ["leg", "old-half-auxiliary"]
        check = compare_slot_sources(slot, [renderer()] * 7, [other])
        self.assertFalse(check["declaredIdenticalVerified"])
        self.assertIsNone(check["halfPaletteContainedInNormal"])
        self.assertEqual(check["requiredP4Policy"], NORMAL_WEIGHT_MAP)
        self.assertFalse(check["runtimeBindposeValidated"])

    def test_identical_claim_still_checks_all_fields_under_explicit_map(self):
        slot = {**intake()["slots"][0], "halfWeightPolicy": NORMAL_WEIGHT_MAP,
                "relation": "IDENTICAL_GEOMETRY_WEIGHTS_TRANSFORMS"}
        self.assertTrue(compare_slot_sources(slot, [renderer()], [renderer()])["declaredIdenticalVerified"])
        for key in ("geometryFingerprint", "worldMatrix", "topologyFingerprint", "positiveWeightFingerprint",
                    "bonePaletteFingerprint", "bindposeFingerprint", "materialSlots", "materialSourceFingerprint"):
            half = renderer()
            half[key] = "changed"
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare_slot_sources(slot, [renderer()], [half])
        with self.assertRaises(ValueError):
            compare_slot_sources(slot, [renderer()] * 2, [renderer()])

    def test_dual_map_requires_actual_half(self):
        slot = {**intake()["slots"][0], "halfWeightPolicy": NORMAL_WEIGHT_MAP}
        with self.assertRaises(ValueError):
            compare_slot_sources(slot, [renderer()])

    def test_source_rig_still_rejects_different_paths_parents_rest(self):
        variants = [rig(.01), [{"path": "other", "parentPath": "", "matrix": matrix()}],
                    [{"path": "hips", "parentPath": "different", "matrix": matrix()}]]
        for half in variants:
            with self.subTest(half=half), self.assertRaises(ValueError):
                compare_rigs(rig(), half)


class OnOffTests(unittest.TestCase):
    def slot(self):
        return {**intake()["slots"][0], "id": "gloves", "makerCategory": 109, "makerSlot": "co_gloves",
                "statePolicy": "ON_OFF_ONLY", "halfWeightPolicy": NORMAL_WEIGHT_MAP,
                "normalObjects": ["Part" + str(i) for i in range(7)], "halfObjects": ["OldUnused"]}

    def test_on_off_has_seven_sources_but_no_half_evaluation(self):
        slot = self.slot()
        document = intake()
        document["slots"] = [slot]
        validate_intake(document, False)
        self.assertEqual(slot_source_states(slot), ("normal",))
        self.assertEqual(required_source_states([slot]), ("normal",))
        check = compare_slot_sources(slot, [renderer()] * 7)
        self.assertTrue(check["onOffOnly"])
        self.assertFalse(check["halfSourceRead"])
        self.assertFalse(check["declaredIdenticalVerified"])

    def test_unused_half_objects_are_not_selected_or_ownership_validated(self):
        document = intake()
        document["slots"] = [self.slot()]
        # It is a compatibility placeholder, not an object we may inspect.
        document["slots"][0]["halfObjects"] = ["OldUnused", "OldUnused"]
        validate_intake(document, False)
        del document["slots"][0]["halfObjects"]
        validate_intake(document, False)

    def test_mixed_slots_keep_real_half_for_dual_only(self):
        dual = intake()["slots"][0]
        self.assertEqual(required_source_states([self.slot(), dual]), ("normal", "half"))
        half_ids = [s["id"] for s in [self.slot(), dual] if "half" in slot_source_states(s)]
        self.assertEqual(half_ids, ["skirt"])

    def test_normal_alias_keeps_exact_source_and_payload(self):
        normal = {"fbx": {"path": "normal.fbx", "sha256": "x"}, "technicalEvidence": {"path": "n.json"},
                  "preparedSkin": {"path": "skin.json"}, "source": {"path": "normal.blend"},
                  "reusedNormal": False, "timings": {"export": 1}}
        before = copy.deepcopy(normal)
        half = normal_alias(normal, on_off=True)
        for key in ("fbx", "technicalEvidence", "preparedSkin", "source"):
            self.assertEqual(half[key], normal[key])
        self.assertTrue(half["reusedNormal"])
        self.assertTrue(half["onOffOnly"])
        self.assertEqual(half["sourceState"], "normal")
        self.assertEqual(normal, before)

    def test_on_off_state_map_is_real_identity_not_old_half(self):
        normal = skin(["hips", "hips/waist"])
        mapping = state_map(normal, copy.deepcopy(normal), self.slot())
        self.assertEqual(mapping["schema"], "kkchara.p35-candidate-state-map.v2")
        self.assertEqual(mapping["halfToNormalPaletteIndices"], [0, 1])
        self.assertTrue(mapping["normalAliasIdentityVerified"])
        self.assertFalse(mapping["halfSourceRead"])
        with self.assertRaises(ValueError):
            state_map(normal, skin(["different"]), self.slot())


class StateMapTests(unittest.TestCase):
    def test_normal_weight_map_preserves_actual_fingerprints_without_fake_indices(self):
        slot = {"halfWeightPolicy": NORMAL_WEIGHT_MAP}
        normal, half = skin(["hips"], weights="NORMAL", topology="N"), skin(["other"], weights="HALF", topology="H", z=.2)
        mapping = state_map(normal, half, slot, compare_rigs(rig(), rig()))
        self.assertEqual(mapping["schema"], "kkchara.p35-candidate-state-map.v2")
        self.assertEqual(mapping["normalWeightsFingerprint"], "NORMAL")
        self.assertEqual(mapping["halfWeightsFingerprint"], "HALF")
        self.assertEqual(mapping["normalTopologyFingerprint"], "N")
        self.assertEqual(mapping["halfTopologyFingerprint"], "H")
        self.assertNotIn("halfToNormalPaletteIndices", mapping)
        self.assertTrue(mapping["p4NormalWeightMappingRequired"])
        self.assertFalse(mapping["runtimeBindposeValidated"])

    def test_normal_weight_map_requires_full_source_rig_proof(self):
        for proof in (None, {}, {"sameFullPathsAndParents": True, "boneCount": 2,
                               "restMatrixMaxDelta": .002, "tolerance": .002}):
            with self.subTest(proof=proof), self.assertRaises(ValueError):
                state_map(skin(["hips"]), skin(["hips"]), {"halfWeightPolicy": NORMAL_WEIGHT_MAP}, proof)

    def test_legacy_strict_map_keeps_subset_indices_and_rejects_bindpose_drift(self):
        normal = skin(["hips", "hips/waist"])
        half = skin(["hips/waist"])
        mapping = state_map(normal, half)
        self.assertEqual(mapping["schema"], "kkchara.p35-candidate-state-map.v1")
        self.assertEqual(mapping["halfToNormalPaletteIndices"], [1])
        with self.assertRaises(ValueError):
            state_map(normal, skin(["foreign"]))
        with self.assertRaises(ValueError):
            state_map(normal, skin(["hips/waist"], z=.01))

    def test_legacy_nonfinite_bindpose_fails(self):
        normal, half = skin(["hips"]), skin(["hips"])
        half["bindposes"][0]["matrix"][3][3] = float("nan")
        with self.assertRaises(ValueError):
            state_map(normal, half)

    def test_runner_disables_autoexec_and_uses_v002_entry(self):
        argv = blender_command("Blender.exe", "job.json")
        for required in ("--background", "--factory-startup", "--disable-autoexec", "--python-exit-code"):
            self.assertIn(required, argv)
        self.assertIn("KKCharaP35RuntimeCandidateV002", argv[argv.index("--python") + 1])


if __name__ == "__main__":
    unittest.main()
