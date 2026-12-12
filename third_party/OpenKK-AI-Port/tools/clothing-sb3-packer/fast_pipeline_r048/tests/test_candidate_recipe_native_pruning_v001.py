"""Bounded tests for native-only, now-unreferenced export rig pruning."""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001 import candidate_recipe_v001 as recipe


class NativePruningTests(unittest.TestCase):
    def setUp(self):
        self.root = "cf_j_root"
        self.hips = self.root + "/cf_j_hips"
        self.kept = self.hips + "/cf_s_waist02"
        self.branch = self.hips + "/cf_j_forearm01_L"
        self.leaf = self.branch + "/cf_s_elboback_L"
        self.old_rig = {path: self.row(path) for path in
                        (self.root, self.hips, self.kept, self.branch, self.leaf)}
        self.rig = {path: copy.deepcopy(row) for path, row in self.old_rig.items()
                    if path not in (self.branch, self.leaf)}
        self.p4 = {"candidateAuthority": {
            "rigCoordinatePolicy": "NATIVE_SEMANTIC_V004",
            "nativeRigSources": {"nativeCapture": {"path": "not-read-by-pure-helper", "sha256": "A" * 64}},
        }}
        self.slot = {"runtime": {"implantCount": 0, "dynamicBoneCount": 0}}
        self.new_weighted = {self.kept}

    @staticmethod
    def row(path):
        return {"path": path, "parentPath": path.rpartition("/")[0],
                "matrix": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]}

    def evaluate(self):
        return recipe._safe_native_pruned_paths(
            self.p4, self.slot, self.old_rig, self.rig, self.new_weighted, self.root)

    def test_old_weighted_now_unweighted_native_branch_is_allowed(self):
        # The old palette may have used the leaf. Eligibility depends on the
        # current normal+half union supplied by the caller, not historical use.
        old_weighted = {self.kept, self.leaf}
        self.assertIn(self.leaf, old_weighted)
        self.assertNotIn(self.leaf, self.new_weighted)
        self.assertEqual(self.evaluate(), {self.branch, self.leaf})

    def test_allowed_call_does_not_mutate_inputs(self):
        before = copy.deepcopy((self.p4, self.slot, self.old_rig, self.rig, self.new_weighted))
        self.evaluate()
        self.assertEqual((self.p4, self.slot, self.old_rig, self.rig, self.new_weighted), before)

    def test_no_pruning_returns_empty(self):
        self.rig = copy.deepcopy(self.old_rig)
        self.assertEqual(self.evaluate(), set())

    def test_added_native_or_auxiliary_path_rejects_whole_prune(self):
        for name in ("cf_j_new", "source_aux"):
            with self.subTest(name=name):
                path = self.hips + "/" + name
                self.rig[path] = self.row(path)
                self.assertEqual(self.evaluate(), set())
                del self.rig[path]

    def test_deleted_auxiliary_path_rejects_whole_prune(self):
        path = self.branch + "/source_aux"
        self.old_rig[path] = self.row(path)
        self.assertEqual(self.evaluate(), set())

    def test_removed_bone_still_weighted_by_half_state_is_rejected(self):
        normal_weighted = {self.kept}
        half_weighted = {self.leaf}
        self.new_weighted = normal_weighted | half_weighted
        self.assertEqual(self.evaluate(), set())

    def test_retained_descendant_of_removed_parent_is_rejected(self):
        self.rig[self.leaf] = copy.deepcopy(self.old_rig[self.leaf])
        self.assertEqual(self.evaluate(), set())

    def test_changed_parent_of_common_path_is_rejected(self):
        self.rig[self.kept]["parentPath"] = self.root
        self.assertEqual(self.evaluate(), set())

    def test_root_removal_is_rejected(self):
        del self.rig[self.root]
        self.assertEqual(self.evaluate(), set())

    def test_explicit_legacy_policy_is_rejected(self):
        self.p4["candidateAuthority"]["rigCoordinatePolicy"] = "LEGACY_SOURCE_FBX_V002"
        self.assertEqual(self.evaluate(), set())

    def test_missing_native_sources_is_rejected_even_with_old_authority_pin(self):
        authority = self.p4["candidateAuthority"]
        del authority["nativeRigSources"]
        authority["nativeRigAuthority"] = {"path": "old-receipt", "sha256": "B" * 64}
        self.assertEqual(self.evaluate(), set())

    def test_missing_candidate_authority_is_rejected(self):
        self.p4 = {}
        self.assertEqual(self.evaluate(), set())

    def test_nonzero_runtime_counts_are_rejected(self):
        for field in ("implantCount", "dynamicBoneCount"):
            with self.subTest(field=field):
                self.slot["runtime"][field] = 1
                self.assertEqual(self.evaluate(), set())
                self.slot["runtime"][field] = 0

    def test_missing_runtime_count_is_not_zero(self):
        for field in ("implantCount", "dynamicBoneCount"):
            with self.subTest(field=field):
                del self.slot["runtime"][field]
                self.assertEqual(self.evaluate(), set())
                self.slot["runtime"][field] = 0

    def test_missing_runtime_section_is_rejected(self):
        self.slot = {}
        self.assertEqual(self.evaluate(), set())


if __name__ == "__main__":
    unittest.main()
