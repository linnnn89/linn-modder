"""Independent accessory dynamics: admission, immutable plan, mandatory P5 audit."""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)) if str(ROOT) not in sys.path else None

from fast_pipeline_v001.contracts import (
    PipelineContractError, _validate_p5_authority, _validate_runtime,
)
from fast_pipeline_v001.unity_plan_v001 import prepare_unity_batch
from fast_pipeline_v001.util import read_json, sha256_file


def dynamic_row(index: int) -> dict:
    curve = {"preWrapMode": "ClampForever", "postWrapMode": "ClampForever", "keys": [
        {"time": 0, "value": 1, "inTangent": 0, "outTangent": 0},
        {"time": 1, "value": 0.5, "inTangent": 0, "outTangent": 0},
    ]}
    return {
        "ownerPath": "N_move", "rootPath": f"N_move/chain_{index}",
        "updateRate": 60, "damping": 0.15 + index * 0.01, "elasticity": 0.1,
        "stiffness": 0.12, "inert": 0.05, "radius": 0.02, "endLength": 0.05,
        **{name + "Distrib": copy.deepcopy(curve) for name in
           ("damping", "elasticity", "stiffness", "inert", "radius")},
        "endOffset": [0, -0.02, 0], "gravity": [0, -0.001, 0], "force": [0, 0, 0],
        "colliderPaths": ["N_move/collider"], "exclusionPaths": [f"N_move/chain_{index}/excluded"],
        "notRollPaths": [f"N_move/chain_{index}/tip"], "freezeAxis": "None",
        "distantDisable": False, "referenceObjectPath": "N_move", "distanceToObject": 20,
    }


class DynamicAccessoryP5Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def fixture(self, count):
        plan = self.write("dynamic.json", {"schema": "kkchara.p5-dynamic-plan.v2",
                                           "dynamicBones": [dynamic_row(i) for i in range(count)]})
        seed = self.write("p5.json", {
            "schema": "kkchara.unity.p5-components-job.v2", "stage": "P5_COMPONENTS_RAW",
            "rootPolicy": "SELF_CONTAINED_NO_IMPLANTS", "expectedImplantCount": 0,
            "expectedDynamicBoneCount": count, "dynamicPlanJson": str(plan),
            "dynamicPlanSha256": sha256_file(plan),
        })
        return {
            "id": "dynamic_accessory", "route": "LOCAL_ROOT_ACCESSORY",
            "p5JobSeed": {"path": str(seed), "sha256": sha256_file(seed)},
            "runtime": {"parent": "a_n_headtop", "rootPolicy": "SELF_CONTAINED_NO_IMPLANTS",
                        "implantCount": 0, "dynamicBoneCount": count, "dynamicBoneRequired": count > 0},
            "maker": {"mainAB": "chara/accessory/dynamic_fixture.unity3d"},
        }

    def build_plan(self, slot, *, hair=False, name="run"):
        p4 = {"schema": "kkchara.kklive.p4-accessory-job.v4", "items": [{
            "targetRootName": "dynamic_fixture", "renderers": [{"targetRendererName": "mesh"}],
            "lifecycle": {"requireChaCustomHair": hair},
        }]}
        return prepare_unity_batch(
            document={"tools": {"unityExe": "Unity.exe"}, "execution": {}, "slots": [slot]},
            p4_documents={slot["id"]: p4}, p4_bundles={slot["id"]: self.root / "p4.unity3d"},
            final_bundles={slot["id"]: self.root / "final.unity3d"}, temp_root=self.root / name,
            run_token=name,
        )

    def test_zero_one_four_pass_public_runtime_and_preserve_full_plan_into_p5(self):
        for count, hair in ((0, False), (1, False), (4, True)):
            with self.subTest(count=count, hair=hair):
                slot = self.fixture(count)
                seed = read_json(Path(slot["p5JobSeed"]["path"]))
                plan_bytes = Path(seed["dynamicPlanJson"]).read_bytes()
                _validate_runtime(slot, 0)
                _validate_p5_authority(slot, 0)
                result = self.build_plan(slot, hair=hair, name=f"run{count}")
                template = next((self.root / f"run{count}/unity-jobs").glob("*-p5.template.json"))
                actual = read_json(template)
                for key in ("rootPolicy", "expectedImplantCount", "expectedDynamicBoneCount",
                            "dynamicPlanJson", "dynamicPlanSha256"):
                    self.assertEqual(seed[key], actual[key])
                self.assertEqual(plan_bytes, Path(actual["dynamicPlanJson"]).read_bytes())
                self.assertEqual(int(hair), actual["expectedChaCustomHairCount"])
                self.assertEqual(1, actual["expectedChaAccessoryCount"])
                self.assertEqual({}, result["p5Normalizations"])
                self.assertIn(slot["id"], result["p5Jobs"])
                self.assertIn(slot["id"], result["postExactJobs"])

    def test_public_schema_does_not_conflate_implants_and_dynamics(self):
        schema = read_json(ROOT / "schema/kkchara-p3-to-zipmod-fast-pipeline-job.v1.schema.json")
        conditional = next(row for row in schema["$defs"]["slot"]["allOf"]
                           if row.get("if", {}).get("properties", {}).get("route", {}).get("const") == "LOCAL_ROOT_ACCESSORY")
        properties = conditional["then"]["properties"]["runtime"]["properties"]
        self.assertEqual({"const": 0}, properties["implantCount"])
        self.assertNotIn("const", properties["dynamicBoneCount"])
        self.assertEqual(0, properties["dynamicBoneCount"]["minimum"])

    def test_implants_still_rejected(self):
        slot = self.fixture(1)
        slot["runtime"]["implantCount"] = 1
        with self.assertRaisesRegex(PipelineContractError, "without implants"):
            _validate_runtime(slot, 0)
        with self.assertRaisesRegex(PipelineContractError, "without implants"):
            self.build_plan(slot)

    def test_dynamics_optional_unless_explicitly_required(self):
        static = self.fixture(0)
        static["runtime"].pop("dynamicBoneRequired")
        _validate_p5_authority(static, 0)
        self.build_plan(static, name="optional_static")
        for requirement in (True, "false", 0):
            with self.subTest(requirement=requirement):
                slot = self.fixture(0)
                slot["runtime"]["dynamicBoneRequired"] = requirement
                with self.assertRaises(PipelineContractError):
                    _validate_p5_authority(slot, 0)
                with self.assertRaises(PipelineContractError):
                    self.build_plan(slot, name="default" + str(requirement))

    def test_dynamic_plan_missing_hash_tamper_and_count_mismatch_fail(self):
        for mode in ("missing", "hash", "count", "zero_hides_plan"):
            with self.subTest(mode=mode):
                slot = self.fixture(1)
                path = Path(slot["p5JobSeed"]["path"])
                seed = read_json(path)
                if mode == "missing":
                    seed.pop("dynamicPlanJson")
                elif mode == "hash":
                    seed["dynamicPlanSha256"] = "0" * 64
                elif mode == "count":
                    seed["expectedDynamicBoneCount"] = slot["runtime"]["dynamicBoneCount"] = 4
                else:
                    seed["expectedDynamicBoneCount"] = slot["runtime"]["dynamicBoneCount"] = 0
                    slot["runtime"]["dynamicBoneRequired"] = False
                self.write(path.name, seed)
                with self.assertRaises((ValueError, FileNotFoundError)):
                    _validate_p5_authority(slot, 0)

    def test_foreign_owner_root_and_auxiliary_references_fail(self):
        for field, value in (
            ("ownerPath", "."), ("rootPath", "cf_j_root/hair"),
            ("rootPath", "N_move/../foreign"), ("rootPath", "N_move_evil/hair"),
            ("rootPath", "N_move"), ("colliderPaths", ["cf_j_root/collider"]),
            ("exclusionPaths", ["N_move/../foreign"]), ("notRollPaths", ["foreign"]),
            ("referenceObjectPath", "cf_j_root"),
        ):
            with self.subTest(field=field, value=value):
                slot = self.fixture(1)
                seed = read_json(Path(slot["p5JobSeed"]["path"]))
                plan = read_json(Path(seed["dynamicPlanJson"]))
                plan["dynamicBones"][0][field] = value
                self.write("dynamic.json", plan)
                seed["dynamicPlanSha256"] = sha256_file(Path(seed["dynamicPlanJson"]))
                self.write("p5.json", seed)
                with self.assertRaisesRegex(PipelineContractError, "N_move"):
                    _validate_p5_authority(slot, 0)

    def test_duplicate_roots_fail(self):
        slot = self.fixture(4)
        seed = read_json(Path(slot["p5JobSeed"]["path"]))
        plan = read_json(Path(seed["dynamicPlanJson"]))
        plan["dynamicBones"][1]["rootPath"] = plan["dynamicBones"][0]["rootPath"]
        self.write("dynamic.json", plan)
        seed["dynamicPlanSha256"] = sha256_file(Path(seed["dynamicPlanJson"]))
        self.write("p5.json", seed)
        with self.assertRaisesRegex(PipelineContractError, "duplicate DynamicBone root"):
            _validate_p5_authority(slot, 0)

    def test_missing_distribution_curve_fails_before_unity(self):
        slot = self.fixture(1)
        seed = read_json(Path(slot['p5JobSeed']['path']))
        plan = read_json(Path(seed['dynamicPlanJson']))
        plan['dynamicBones'][0].pop('dampingDistrib')
        self.write('dynamic.json', plan)
        seed['dynamicPlanSha256'] = sha256_file(Path(seed['dynamicPlanJson']))
        self.write('p5.json', seed)
        with self.assertRaisesRegex(PipelineContractError, 'dampingDistrib'):
            _validate_p5_authority(slot, 0)

    def test_legacy_normalization_cannot_strip_or_rewrite_dynamics_even_if_authorized(self):
        for count in (1, 4):
            for target in (0, count):
                with self.subTest(count=count, target=target):
                    slot = self.fixture(count)
                    seed_path = Path(slot["p5JobSeed"]["path"])
                    seed = read_json(seed_path)
                    seed.update(rootPolicy="DYNAMIC_SUBSET_OF_IMPLANTS", expectedImplantCount=count)
                    self.write("p5.json", seed)
                    slot["runtime"]["dynamicBoneCount"] = target
                    # Even an explicit static override cannot strip a non-empty
                    # pinned legacy dynamic plan.
                    slot["runtime"]["dynamicBoneRequired"] = target > 0
                    slot["p5Normalization"] = {"authorized": True}
                    before = Path(seed["dynamicPlanJson"]).read_bytes()
                    with self.assertRaisesRegex(PipelineContractError, "static-only"):
                        _validate_p5_authority(slot, 0)
                    with self.assertRaisesRegex(PipelineContractError, "static-only"):
                        self.build_plan(slot, name=f"bad{count}_{target}")
                    self.assertEqual(before, Path(seed["dynamicPlanJson"]).read_bytes())


if __name__ == "__main__":
    unittest.main()
