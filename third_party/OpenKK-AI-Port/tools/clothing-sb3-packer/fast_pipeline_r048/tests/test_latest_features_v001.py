from __future__ import annotations

import copy
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001.contracts import PipelineContractError, _validate_p5_authority
from fast_pipeline_v001.sb3_plan_v001 import (
    _expected_stage_terminal,
    _normalize_exact,
    _validate_stage_report,
)
from fast_pipeline_v001.unity_plan_v001 import (
    _root_and_counts,
    _unity_asset_tokens,
    prepare_unity_batch,
)
from fast_pipeline_v001.util import read_json, run_process_bounded, sha256_file
from zipmod_index import AllocationConflict, ReservationRequest, ZipmodIndex


class CompensatingAllocationRegressionTests(unittest.TestCase):
    def test_compensate_commit_releases_claims_but_preserves_stable_guid(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            index = ZipmodIndex(Path(directory) / "index.sqlite3")
            request = ReservationRequest(
                display_namespace="character:exusiai",
                stable_guid_owner="openkk:exusiai",
                guid_template="com.openkk.exusiai.{display:03d}",
                mod_name_template="Exusiai {display:03d}",
                list_categories={"121": 1},
                minimum_list_id=910001,
            )

            first = index.reserve(request)
            index.commit(first.token)
            compensated = index.compensate_commit(first.token)

            self.assertEqual("ABORTED", compensated.state)
            self.assertEqual(
                "stable_guid_owner",
                index.conflict({"guid": first.guid})[0]["source"],
            )
            with self.assertRaisesRegex(AllocationConflict, "only a committed reservation"):
                index.compensate_commit(first.token)

            retry = index.reserve(request)
            self.assertEqual(first.guid, retry.guid)
            self.assertEqual(first.display_no, retry.display_no)
            self.assertEqual(first.mod_name, retry.mod_name)
            self.assertEqual(first.list_ids, retry.list_ids)
            index.abort(retry.token)


class LocalRootP5NormalizationRegressionTests(unittest.TestCase):
    @staticmethod
    def _normalization() -> dict[str, object]:
        return {
            "schema": "kkchara.p5-normalization-authority.v1",
            "mode": "LEGACY_IMPLANTS_TO_SELF_CONTAINED_NO_IMPLANTS_V001",
            "sourceRootPolicy": "DYNAMIC_SUBSET_OF_IMPLANTS",
            "sourceImplantCount": 9,
            "sourceDynamicBoneCount": 0,
            "targetRootPolicy": "SELF_CONTAINED_NO_IMPLANTS",
            "targetImplantCount": 0,
            "targetDynamicBoneCount": 0,
            "authorized": True,
            "reason": "  Close the accepted legacy red-cloak authority.  ",
        }

    @staticmethod
    def _seed(path: Path) -> None:
        path.write_text(
            json.dumps(
                {
                    "schema": "kkchara.unity.p5-components-job.v2",
                    "rootPolicy": "DYNAMIC_SUBSET_OF_IMPLANTS",
                    "expectedImplantCount": 9,
                    "expectedDynamicBoneCount": 0,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    def _slot(self, seed: Path) -> dict[str, object]:
        return {
            "id": "wing_red_cloak",
            "route": "LOCAL_ROOT_ACCESSORY",
            "p5JobSeed": {"path": str(seed), "sha256": sha256_file(seed)},
            "runtime": {
                "parent": "a_n_back",
                "rootPolicy": "SELF_CONTAINED_NO_IMPLANTS",
                "implantCount": 0,
                "dynamicBoneCount": 0,
            },
            "p5Normalization": self._normalization(),
        }

    def test_authorized_normalization_is_validated_and_materialized_in_unity_plan(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed = root / "p5-seed.json"
            self._seed(seed)
            slot = self._slot(seed)

            _validate_p5_authority(slot, 0)
            self.assertEqual(
                "Close the accepted legacy red-cloak authority.",
                slot["p5Normalization"]["reason"],
            )

            document = {
                "tools": {"unityExe": r"<UNITY56_DIR>"},
                "execution": {},
                "slots": [
                    {
                        **slot,
                        "maker": {"mainAB": "chara/accessory/wing_red_cloak.unity3d"},
                    }
                ],
            }
            p4 = {
                "schema": "kkchara.kklive.p4-accessory-job.v4",
                "items": [
                    {
                        "targetRootName": "exusiai_wing_red_cloak",
                        "renderers": [{"targetRendererName": "wing_red_cloak_renderer"}],
                        "lifecycle": {"requireChaCustomHair": False},
                    }
                ],
            }
            plan = prepare_unity_batch(
                document=document,
                p4_documents={"wing_red_cloak": p4},
                p4_bundles={"wing_red_cloak": root / "p4.unity3d"},
                final_bundles={"wing_red_cloak": root / "final.unity3d"},
                temp_root=root / "run",
                run_token="normalization-regression",
            )

            normalization = plan["p5Normalizations"]["wing_red_cloak"]
            self.assertEqual(
                ("DYNAMIC_SUBSET_OF_IMPLANTS", 9, 0), tuple(normalization["source"])
            )
            self.assertEqual(
                ("SELF_CONTAINED_NO_IMPLANTS", 0, 0), tuple(normalization["target"])
            )
            p5_template = next((root / "run" / "unity-jobs").glob("*-p5.template.json"))
            materialized = read_json(p5_template)
            self.assertEqual("SELF_CONTAINED_NO_IMPLANTS", materialized["rootPolicy"])
            self.assertEqual(0, materialized["expectedImplantCount"])
            self.assertEqual(0, materialized["expectedDynamicBoneCount"])
            self.assertEqual(0, materialized["expectedAnimatorCount"])
            self.assertEqual(b"", Path(materialized["implantMappingTsv"]).read_bytes())
            self.assertEqual([], read_json(Path(materialized["dynamicPlanJson"]))["dynamicBones"])

    def test_clothing_bridge_uses_serialized_unity_animator_count(self) -> None:
        slot = {"route": "CLOTHING"}
        p4 = {
            "contract": {
                "renderers": [
                    {"stateField": "rendNormal01"},
                    {"stateField": "rendNormal02"},
                ]
            },
            "slot": {"templateRootName": "SSR4_TOP"},
        }
        # The frozen seed's one belonged to its old Unity review prefab.  The
        # freshly completed SB3 P4 bundle consumed by Bridge V008 has zero.
        counts = _root_and_counts(
            slot,
            p4,
            {"expectedRendererCount": 2, "expectedAnimatorCount": 1},
        )
        self.assertEqual(0, counts["expectedAnimatorCount"])

    def test_all_bridge_routes_replace_stale_prefab_animator_authority(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            slots = []
            p4_documents = {}
            p4_bundles = {}
            final_bundles = {}
            for ordinal, route in enumerate(
                ("CLOTHING", "LOCAL_ROOT_ACCESSORY", "ACCESSORY_CLOTHES"),
                1,
            ):
                slot_id = f"route_{ordinal}"
                seed = root / f"{slot_id}-p5.json"
                seed.write_text(
                    json.dumps(
                        {
                            "schema": "kkchara.unity.p5-components-job.v2",
                            "rootPolicy": "SELF_CONTAINED_NO_IMPLANTS",
                            "expectedImplantCount": 0,
                            "expectedDynamicBoneCount": 0,
                            "expectedAnimatorCount": 1,
                            "expectedRendererCount": 1,
                        }
                    )
                    + "\n",
                    encoding="utf-8",
                )
                slots.append(
                    {
                        "id": slot_id,
                        "route": route,
                        "p5JobSeed": {"path": str(seed), "sha256": sha256_file(seed)},
                        "runtime": {
                            "parent": "a_n_back",
                            "rootPolicy": "SELF_CONTAINED_NO_IMPLANTS",
                            "implantCount": 0,
                            "dynamicBoneCount": 0,
                        },
                        "maker": {"mainAB": f"chara/accessory/{slot_id}.unity3d"},
                    }
                )
                if route == "CLOTHING":
                    p4_documents[slot_id] = {
                        "contract": {"renderers": [{"stateField": "rendNormal01"}]},
                        "slot": {"templateRootName": slot_id},
                    }
                else:
                    p4_documents[slot_id] = {
                        "schema": "kkchara.kklive.p4-accessory-job.v4",
                        "items": [
                            {
                                "targetRootName": slot_id,
                                "renderers": [{"targetRendererName": slot_id + "_renderer"}],
                                "lifecycle": {"requireChaCustomHair": False},
                            }
                        ],
                    }
                p4_bundles[slot_id] = root / f"{slot_id}-p4.unity3d"
                final_bundles[slot_id] = root / f"{slot_id}-final.unity3d"

            prepare_unity_batch(
                document={
                    "tools": {"unityExe": r"<UNITY56_DIR>"},
                    "execution": {},
                    "slots": slots,
                },
                p4_documents=p4_documents,
                p4_bundles=p4_bundles,
                final_bundles=final_bundles,
                temp_root=root / "run",
                run_token="animator-input-authority-regression",
            )
            bridge_jobs = list((root / "run" / "unity-jobs").glob("*-bridge.template.json"))
            p5_jobs = list((root / "run" / "unity-jobs").glob("*-p5.template.json"))
            self.assertEqual(3, len(bridge_jobs))
            self.assertEqual(3, len(p5_jobs))
            self.assertTrue(all(read_json(path)["expectedAnimatorCount"] == 0 for path in bridge_jobs))
            self.assertTrue(all(read_json(path)["expectedAnimatorCount"] == 0 for path in p5_jobs))

    def test_generated_unity_asset_tokens_are_bounded_and_unique(self) -> None:
        very_long_run = "character-build-" + "x" * 240
        long_slot = "slot_" + "y" * 90
        run_one, slot_one = _unity_asset_tokens(very_long_run, long_slot, 1)
        run_two, slot_two = _unity_asset_tokens(very_long_run, long_slot, 2)
        self.assertEqual(run_one, run_two)
        self.assertNotEqual(slot_one, slot_two)
        self.assertLessEqual(len(run_one), 14)
        self.assertLessEqual(len(slot_one), 34)

    def test_missing_wrong_or_non_local_normalization_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            seed = Path(directory) / "p5-seed.json"
            self._seed(seed)
            valid = self._slot(seed)

            cases = []
            missing = copy.deepcopy(valid)
            missing.pop("p5Normalization")
            cases.append((missing, "p5Normalization must be an object"))
            unauthorized = copy.deepcopy(valid)
            unauthorized["p5Normalization"]["authorized"] = False
            cases.append((unauthorized, "authorized must equal True"))
            wrong_source = copy.deepcopy(valid)
            wrong_source["p5Normalization"]["sourceImplantCount"] = 8
            cases.append((wrong_source, "sourceImplantCount must equal 9"))
            non_local = copy.deepcopy(valid)
            non_local["route"] = "ACCESSORY_CLOTHES"
            cases.append((non_local, "pinned P5 seed runtime authority differs"))

            for candidate, pattern in cases:
                with self.subTest(pattern=pattern):
                    with self.assertRaisesRegex(PipelineContractError, pattern):
                        _validate_p5_authority(candidate, 0)


class DirectExactAuthorityRegressionTests(unittest.TestCase):
    @staticmethod
    def _p4() -> dict[str, object]:
        return {
            "schema": "kkchara.kklive.p4-tutorial-job.v4.v010",
            "slot": {
                "rendererMappings": [
                    {
                        "targetFramePath": "Root/RendererHost/template_frame",
                        "targetRendererName": "DirectRenderer",
                        "expectedSubmeshCount": 1,
                        "submeshMaterials": [
                            {
                                "submesh": 0,
                                "materialName": "DirectTarget",
                                "semanticMaterialId": "semantic.direct",
                            }
                        ],
                    }
                ]
            },
            "materialContract": {
                "sourceMap": [
                    {
                        "sourceBundle": "must-not-be-used.unity3d",
                        "sourceBundleSha256": "0" * 64,
                        "sourceMaterialName": "P4Source",
                        "sourceMaterialPathId": 900,
                        "targetMaterialName": "P4Target",
                    }
                ]
            },
        }

    @staticmethod
    def _mapping(bundle: Path) -> dict[str, object]:
        return {
            "rendererPath": "Root/RendererHost/DirectRenderer",
            "submesh": 0,
            "semanticMaterialId": "semantic.direct",
            "sourceBundle": str(bundle),
            "sourceBundleSha256": sha256_file(bundle),
            "sourceMaterialName": "DirectSource",
            "sourceMaterialPathId": 42,
            "targetMaterialName": "DirectTarget",
        }

    def test_direct_mappings_take_precedence_over_job_seed_and_p4_source_map(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "direct-source.unity3d"
            source.write_bytes(b"direct-exact-source")
            slot = {
                "id": "direct_slot",
                "exactMaterial": {
                    "mode": "FULL_EXACT_V003_R006_R007",
                    "mappings": [self._mapping(source)],
                    "jobSeed": {"path": str(root / "must-not-be-read.json")},
                    "authority": "P4_MATERIAL_CONTRACT_SOURCE_MAP",
                },
            }

            normalized = _normalize_exact(slot, self._p4())

            self.assertEqual(str(source.resolve()), normalized["sources"][0]["sourceBundle"])
            self.assertEqual("DirectSource", normalized["sources"][0]["materials"][0]["sourceMaterialName"])
            self.assertEqual("DirectTarget", normalized["renderers"][0]["materials"][0])
            self.assertEqual("semantic.direct", normalized["renderers"][0]["semantics"][0])

    def test_direct_mappings_use_the_current_p5_component_warning_authority(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "direct-source.unity3d"
            source.write_bytes(b"direct-exact-source")
            p5_seed = root / "p5-components-job.json"
            p5_seed.write_text(
                json.dumps(
                    {
                        "schema": "kkchara.unity.p5-components-job.v2",
                        "expectedRootName": "Root",
                        "expectedRendererCount": 1,
                        "expectedImplantCount": 51,
                        "expectedDynamicBoneCount": 0,
                    }
                ),
                encoding="utf-8",
            )
            slot = {
                "id": "direct_slot",
                "route": "CLOTHING",
                "runtime": {
                    "rootPolicy": "DYNAMIC_SUBSET_OF_IMPLANTS",
                    "implantCount": 51,
                    "dynamicBoneCount": 0,
                },
                "p5JobSeed": {"path": str(p5_seed)},
                "exactMaterial": {"mappings": [self._mapping(source)]},
            }

            normalized = _normalize_exact(slot, self._p4())

            warning = normalized["monoBehaviourLoadWarningContract"]
            self.assertEqual(52, warning["uniquePathCount"])
            self.assertEqual(3, warning["occurrencesPerPath"])
            self.assertEqual(104, warning["residentPhases"][1]["uniquePathCount"] * 2)

    def test_direct_renderer_or_submesh_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "direct-source.unity3d"
            source.write_bytes(b"direct-exact-source")
            valid = self._mapping(source)

            cases = (
                ("renderer", {**valid, "rendererPath": "Root/WrongRenderer"}),
                ("submesh", {**valid, "submesh": 1}),
            )
            for label, mapping in cases:
                with self.subTest(binding=label):
                    slot = {
                        "id": "direct_slot",
                        "exactMaterial": {"mappings": [mapping]},
                    }
                    with self.assertRaisesRegex(
                        ValueError,
                        "Direct ExactMaterial bindings differ from P4 renderer/submesh authority",
                    ):
                        _normalize_exact(slot, self._p4())


class ExactTerminalAuthorityRegressionTests(unittest.TestCase):
    def test_candidate_zero_normal_repair_has_the_exact_p4_terminal(self) -> None:
        report = Path("p4_candidate_zero_normal_repair_00.tsv")
        self.assertEqual(
            "PASS_KKCHARA_CANDIDATE_ZERO_NORMAL_REPAIR_V001",
            _expected_stage_terminal(report, "P4/P4.2"),
        )

    def test_accessory_renderer_normals_report_has_the_exact_p4_terminal(self) -> None:
        report = Path("p4_fixture_renderer_0_normals.tsv")
        self.assertEqual(
            "PASS_P4_NORMALS_FRESH_REOPEN_TANGENT_RESULT_RECORDED",
            _expected_stage_terminal(report, "P4/P4.2"),
        )

    def test_generic_pass_for_the_wrong_exact_stage_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "000-fresh-cleanup.tsv"
            report.write_text("field=value\n#status\tPASS_WRONG_STAGE\n", encoding="utf-8")
            expected = _expected_stage_terminal(report, "ExactMaterial")
            self.assertEqual("PASS_KKLIVE_APPEARANCE_CLEANUP_AUDIT_V003", expected)

            with self.assertRaisesRegex(RuntimeError, "differs from its exact authority"):
                _validate_stage_report(report, "ExactMaterial", expected)


class BoundedProcessRegressionTests(unittest.TestCase):
    def test_timeout_bounds_the_external_stage(self) -> None:
        started = time.monotonic()
        with self.assertRaisesRegex(TimeoutError, "exceeded its 0.200s"):
            run_process_bounded(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                cwd=TOOL_ROOT,
                timeout_seconds=0.2,
            )
        self.assertLess(time.monotonic() - started, 5.0)


if __name__ == "__main__":
    unittest.main()
