import copy
import json
import tempfile
import unittest
from pathlib import Path

from fast_pipeline_v001.native_aux_affine_v005 import (
    HELPER_PREFIX, plan_auxiliary_helpers, prepare_implant_override, apply_implant_override,
)
from fast_pipeline_v001.util import sha256_file


class NativeAuxAffineTests(unittest.TestCase):
    def setUp(self):
        self.authority = {"rows": [{"path": "rig"}, {"path": "rig/parent"}],
                          "auxiliarySourceWorldPreservedPaths": ["rig/parent/aux", "rig/parent/aux/child"]}
        self.helpers = plan_auxiliary_helpers(self.authority)

    def setup_seed(self, root, *, source="rig/parent/aux", destination="rig/parent", dynamics=0):
        mapping = root / "original.tsv"
        mapping.write_text(".\t" + source + "\t" + destination + "\n", encoding="utf-8")
        seed = {"implantMappingTsv": str(mapping), "implantMappingSha256": sha256_file(mapping),
                "expectedImplantCount": 1, "expectedDynamicBoneCount": dynamics,
                "rootPolicy": "DYNAMIC_SUBSET_OF_IMPLANTS", "unchanged": {"value": [1, 2]}}
        p4 = {"candidateAuthority": {"skinV002": {"affineAuxiliaryHelpers": copy.deepcopy(self.helpers)}}}
        return seed, p4

    def prepare(self, root, seed, p4):
        override = prepare_implant_override(p4, seed, root / "generated")
        p4["candidateAuthority"]["skinV002"]["p5ImplantMappingOverride"] = override
        return override

    def test_only_native_aux_boundary_and_logical_paths_preserved(self):
        self.assertEqual([{"sourceRootPath": "rig/parent/aux", "nativeParentPath": "rig/parent",
            "helperPath": "rig/parent/" + HELPER_PREFIX + "aux",
            "physicalRootPath": "rig/parent/" + HELPER_PREFIX + "aux/aux"}], self.helpers)
        self.assertEqual("rig/parent/aux/child", self.authority["auxiliarySourceWorldPreservedPaths"][1])

    def test_collision_or_unknown_parent_fails(self):
        for path, message in (("rig/parent/" + HELPER_PREFIX + "aux", "prefix collision"),
                              ("rig/missing/aux", "parent is absent")):
            with self.subTest(path=path):
                authority = copy.deepcopy(self.authority)
                authority["auxiliarySourceWorldPreservedPaths"].append(path)
                with self.assertRaisesRegex(ValueError, message):
                    plan_auxiliary_helpers(authority)

    def test_prepare_apply_changes_only_copy_mapping_and_keeps_count_owner_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed, p4 = self.setup_seed(root)
            original = copy.deepcopy(seed)
            original_bytes = Path(seed["implantMappingTsv"]).read_bytes()
            override = self.prepare(root, seed, p4)
            result = apply_implant_override(seed, p4)
            self.assertEqual(original, seed)
            self.assertEqual(original_bytes, Path(seed["implantMappingTsv"]).read_bytes())
            self.assertEqual(".\trig/parent/" + HELPER_PREFIX + "aux\trig/parent\n",
                             Path(result["implantMappingTsv"]).read_text())
            for key in seed.keys() - {"implantMappingTsv", "implantMappingSha256"}:
                self.assertEqual(seed[key], result[key])
            self.assertEqual(1, override["mappingCount"])
            result["unchanged"]["value"].append(3)
            self.assertEqual([1, 2], seed["unchanged"]["value"])

    def test_unmapped_helper_wrong_parent_and_dynamic_route_fail_before_output(self):
        for kwargs, message in (({"source": "rig/parent/unmapped"}, "Every affine helper"),
                                ({"destination": "rig"}, "direct native parent")):
            with self.subTest(kwargs=kwargs), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                seed, p4 = self.setup_seed(root, **kwargs)
                with self.assertRaisesRegex(ValueError, message):
                    prepare_implant_override(p4, seed, root / "generated")
                self.assertFalse((root / "generated").exists())

    def test_source_hash_must_be_valid(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed, p4 = self.setup_seed(root)
            Path(seed["implantMappingTsv"]).write_text("changed")
            with self.assertRaisesRegex(ValueError, "Pinned original implant mapping"):
                prepare_implant_override(p4, seed, root / "generated")

    def test_self_rehashed_derived_mapping_tamper_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed, p4 = self.setup_seed(root)
            override = self.prepare(root, seed, p4)
            path = Path(override["derivedMapping"]["path"])
            path.write_text(".\trig/parent/wrong\trig/parent\n", encoding="utf-8")
            override["derivedMapping"]["sha256"] = sha256_file(path)
            with self.assertRaisesRegex(ValueError, "exact helper-plan derivation"):
                apply_implant_override(seed, p4)

    def test_changed_source_identity_or_prepared_plan_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed, p4 = self.setup_seed(root)
            self.prepare(root, seed, p4)
            alternate = root / "same-content-new-source.tsv"
            alternate.write_bytes(Path(seed["implantMappingTsv"]).read_bytes())
            other = dict(seed, implantMappingTsv=str(alternate))
            with self.assertRaisesRegex(ValueError, "does not match the P5 seed"):
                apply_implant_override(other, p4)
            p4["candidateAuthority"]["skinV002"]["affineAuxiliaryHelpers"][0]["physicalRootPath"] += "_wrong"
            with self.assertRaisesRegex(ValueError, "paths do not match"):
                apply_implant_override(seed, p4)

    def test_no_helpers_is_noop_but_stale_override_is_rejected(self):
        seed = {"unchanged": [1]}
        p4 = {"candidateAuthority": {"skinV002": {"affineAuxiliaryHelpers": []}}}
        self.assertIsNone(prepare_implant_override(p4, seed, Path("unused")))
        self.assertEqual(seed, apply_implant_override(seed, p4))
        p4["candidateAuthority"]["skinV002"]["p5ImplantMappingOverride"] = {}
        with self.assertRaisesRegex(ValueError, "requires the prepared affine helper plan"):
            apply_implant_override(seed, p4)

    def test_count_and_missing_override_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed, p4 = self.setup_seed(root)
            with self.assertRaisesRegex(ValueError, "require a prepared"):
                apply_implant_override(seed, p4)
            override = self.prepare(root, seed, p4)
            override["mappingCount"] = 2
            with self.assertRaisesRegex(ValueError, "count differs"):
                apply_implant_override(seed, p4)


if __name__ == "__main__":
    unittest.main()
