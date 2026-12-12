import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

MODULE = Path(__file__).resolve().parents[1] / "repair_null_weights_v001.py"
spec = importlib.util.spec_from_file_location("null_repair", MODULE)
repair = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repair)


class PlannerTests(unittest.TestCase):
    def test_only_existing_recipients_and_unaffected_preserved(self):
        original = [{"Bad": .2, "Left": .3, "Right": .5}, {"Left": 1.0}]
        plan = repair.plan_weights(original, ["Bad"], {"Left", "Right"})
        self.assertEqual(plan["affectedVertices"], [0])
        self.assertEqual(plan["weights"], [{"Left": .375, "Right": .625}, {"Left": 1.0}])
        self.assertEqual(original[0]["Bad"], .2)

    def test_zero_valid_recipient_refused(self):
        with self.assertRaisesRegex(repair.RepairError, "no existing valid recipient"):
            repair.plan_weights([{"Bad": 1.0}], ["Bad"], {"Left"})

    def test_too_many_influences_not_pruned(self):
        with self.assertRaisesRegex(repair.RepairError, "more than four"):
            repair.plan_weights([{**{str(i): .15 for i in range(5)}, "Bad": .25}], ["Bad"], {str(i) for i in range(5)})

    def test_undeclared_unresolved_weight_not_removed(self):
        with self.assertRaisesRegex(repair.RepairError, "undeclared unresolved"):
            repair.plan_weights([{"Bad": .1, "OtherBad": .1, "Good": .8}], ["Bad"], {"Good"})

    def test_no_positive_invalid_weight_refused(self):
        with self.assertRaisesRegex(repair.RepairError, "absent/zero"):
            repair.plan_weights([{"Bad": 0.0, "Good": 1.0}], ["Bad"], {"Good"})

    def test_nan_negative_and_large_weights_refused(self):
        for value in [float("nan"), -.1, 1.1, float("inf"), True]:
            with self.subTest(value=value), self.assertRaises(repair.RepairError):
                repair.plan_weights([{"Bad": value, "Good": 1.0}], ["Bad"], {"Good"})

    def test_other_zero_memberships_kept(self):
        plan = repair.plan_weights([{"Bad": .2, "Good": .8, "Mask": 0.0}], ["Bad"], {"Good"})
        self.assertEqual(plan["weights"][0], {"Good": 1.0, "Mask": 0.0})

    def test_unrelated_non_normalization_refused(self):
        with self.assertRaisesRegex(repair.RepairError, "unrelated non-normalized"):
            repair.plan_weights([{"Bad": .2, "Good": .8}, {"Good": .5}], ["Bad"], {"Good"})


class JobTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        source_dir = self.root / "source"
        source_dir.mkdir()
        self.source = source_dir / "source.blend"
        self.source.write_bytes(b"test source, not a Blender fixture")
        self.evidence = self.root / "evidence.json"
        self.report = {"reports": [{"renderer": "GarmentRenderer", "nullBones": [
            {"name": "Missing", "index": 7, "path": "root/Missing", "positiveVertices": 2}]}]}
        self.evidence.write_text(json.dumps(self.report), encoding="utf-8")
        self.job = {"schema": repair.SCHEMA, "strategy": repair.STRATEGY,
                    "sourceBlend": {"path": str(self.source), "sha256": repair.sha256(self.source)},
                    "outputBlend": str(self.root / "new-output" / "repaired.blend"),
                    "targets": [{"objectName": "Garment", "armatureObject": "Rig", "invalidGroups": [
                        {"name": "Missing", "renderer": "GarmentRenderer", "paletteIndex": 7,
                         "bonePath": "root/Missing", "evidence": {"path": str(self.evidence),
                                                                  "sha256": repair.sha256(self.evidence)}}]}]}

    def tearDown(self):
        self.temp.cleanup()

    def test_valid_job_no_writes(self):
        source, output = repair.validate_job(self.job)
        self.assertEqual(source, self.source)
        self.assertFalse(output.parent.exists())

    def test_evidence_exact_join_required(self):
        for field, value in [("renderer", "Wrong"), ("paletteIndex", 8), ("name", "Other"), ("bonePath", "else/Missing")]:
            job = copy.deepcopy(self.job)
            job["targets"][0]["invalidGroups"][0][field] = value
            with self.subTest(field=field), self.assertRaises(repair.RepairError):
                repair.validate_job(job)

    def test_zero_evidence_not_authority(self):
        self.report["reports"][0]["nullBones"][0]["positiveVertices"] = 0
        self.evidence.write_text(json.dumps(self.report), encoding="utf-8")
        self.job["targets"][0]["invalidGroups"][0]["evidence"]["sha256"] = repair.sha256(self.evidence)
        with self.assertRaisesRegex(repair.RepairError, "no proven positive"):
            repair.validate_job(self.job)

    def test_synthetic_evidence_cannot_masquerade_as_runtime(self):
        self.report["evidenceKind"] = "SYNTHETIC_NOT_RUNTIME_PROOF"
        self.evidence.write_text(json.dumps(self.report), encoding="utf-8")
        self.job["targets"][0]["invalidGroups"][0]["evidence"]["sha256"] = repair.sha256(self.evidence)
        with self.assertRaisesRegex(repair.RepairError, "explicitly synthetic"):
            repair.validate_job(self.job)
        self.job["qualificationOnly"] = "SYNTHETIC_NOT_RUNTIME_PROOF"
        repair.validate_job(self.job)

    def test_duplicate_report_refused(self):
        self.report["reports"].append(copy.deepcopy(self.report["reports"][0]))
        self.evidence.write_text(json.dumps(self.report), encoding="utf-8")
        self.job["targets"][0]["invalidGroups"][0]["evidence"]["sha256"] = repair.sha256(self.evidence)
        with self.assertRaisesRegex(repair.RepairError, "renderer missing/ambiguous"):
            repair.validate_job(self.job)

    def test_conflicting_duplicate_palette_index_refused(self):
        self.report["reports"][0]["nullBones"].append(
            {"name": "Other", "index": 7, "path": "root/Other", "positiveVertices": 5})
        self.evidence.write_text(json.dumps(self.report), encoding="utf-8")
        self.job["targets"][0]["invalidGroups"][0]["evidence"]["sha256"] = repair.sha256(self.evidence)
        with self.assertRaisesRegex(repair.RepairError, "palette entry missing/ambiguous"):
            repair.validate_job(self.job)

    def test_bad_pin_source_or_evidence_refused(self):
        for pin in [self.job["sourceBlend"], self.job["targets"][0]["invalidGroups"][0]["evidence"]]:
            before = pin["sha256"]
            pin["sha256"] = "0" * 64
            with self.assertRaisesRegex(repair.RepairError, "SHA256 mismatch"):
                repair.validate_job(self.job)
            pin["sha256"] = before

    def test_existing_directory_and_source_overwrite_refused(self):
        Path(self.job["outputBlend"]).parent.mkdir()
        with self.assertRaisesRegex(repair.RepairError, "must be new"):
            repair.validate_job(self.job)
        self.job["outputBlend"] = str(self.source)
        with self.assertRaisesRegex(repair.RepairError, "overlaps source"):
            repair.validate_job(self.job)

    def test_unknown_policy_duplicate_target_refused(self):
        self.job["strategy"] = "NEAREST_POINT"
        with self.assertRaises(repair.RepairError):
            repair.validate_job(self.job)
        self.job["strategy"] = repair.STRATEGY
        self.job["targets"].append(copy.deepcopy(self.job["targets"][0]))
        with self.assertRaisesRegex(repair.RepairError, "Duplicate"):
            repair.validate_job(self.job)


if __name__ == "__main__":
    unittest.main()
