from __future__ import annotations

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from fast_pipeline_v001 import orchestrator
from fast_pipeline_v001.sb3_plan_v001 import (
    _consolidate_p4,
    _exact_monobehaviour_warning_contract,
    _exact_lines,
    _final_bundle_path,
    _inject_texture_indices,
    _patch_p4_inputs,
    _validate_post_exact_report,
    validate_sb3_log,
    validate_unity_log,
)
from fast_pipeline_v001.orchestrator import _rewrite_retained_paths
from fast_pipeline_v001.util import sha256_file


class AccessoryInputClosureTests(unittest.TestCase):
    def test_single_input_accessory_rejects_distinct_half_state(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            normal = root / "normal.fbx"
            half = root / "half.fbx"
            normal.write_bytes(b"normal")
            half.write_bytes(b"half")
            p4 = {
                "schema": "kkchara.kklive.p4-accessory-job.v1",
                "sha256": {},
                "items": [{"id": "fixture", "route": "ACCESSORY_CLOTHES", "fbx": "old"}],
            }
            slot = {
                "id": "fixture",
                "states": {"normal": {"fbx": str(normal)}, "half": {"fbx": str(half)}},
            }
            with self.assertRaisesRegex(ValueError, "identical normal/half"):
                _patch_p4_inputs(p4, slot)

    def test_accepted_v001_cf_j_root_accessory_clothes_uses_its_pinned_cache_closure(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            fbx = root / "shared.fbx"
            fbx.write_bytes(b"shared")
            p4 = {
                "schema": "kkchara.kklive.p4-accessory-job.v1",
                "sha256": {},
                "items": [{"id": "fixture", "route": "ACCESSORY_CLOTHES", "fbx": "old"}],
            }
            slot = {
                "id": "fixture",
                "states": {"normal": {"fbx": str(fbx)}, "half": {"fbx": str(fbx)}},
                "_resolvedP3Row": {},
                "_resolvedP3Closure": {},
            }
            _patch_p4_inputs(p4, slot)
            self.assertEqual(p4["items"][0]["fbx"], str(fbx))
            self.assertIn("item.fixture.fbx", p4["sha256"])

    def test_staged_fbx_copy_preserves_the_source_and_pins_the_staged_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "accepted.fbx"
            source.write_bytes(b"immutable-accepted-p3-fbx")
            original = source.read_bytes()
            p4 = {
                "schema": "kkchara.kklive.p4-accessory-job.v1",
                "sha256": {},
                "items": [{"id": "fixture", "route": "ACCESSORY_CLOTHES", "fbx": "old"}],
            }
            slot = {
                "id": "fixture",
                "states": {"normal": {"fbx": str(source)}, "half": {"fbx": str(source)}},
            }

            _patch_p4_inputs(p4, slot, stage_root=root / "stage")

            staged = Path(p4["items"][0]["fbx"])
            self.assertEqual(original, source.read_bytes())
            self.assertEqual(original, staged.read_bytes())
            self.assertNotEqual(source.resolve(), staged.resolve())
            self.assertEqual(p4["sha256"]["item.fixture.fbx"], orchestrator.sha256_file(staged))

    def test_staged_fbx_copy_detects_source_mutation_during_copy(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "accepted.fbx"
            source.write_bytes(b"accepted-before-copy")
            p4 = {
                "schema": "kkchara.kklive.p4-accessory-job.v1",
                "sha256": {},
                "items": [{"id": "fixture", "route": "ACCESSORY_CLOTHES", "fbx": "old"}],
            }
            slot = {
                "id": "fixture",
                "states": {"normal": {"fbx": str(source)}, "half": {"fbx": str(source)}},
            }
            real_copy = __import__("shutil").copyfile

            def copy_then_mutate(source_path, target_path):
                result = real_copy(source_path, target_path)
                Path(source_path).write_bytes(b"mutated-during-copy")
                return result

            with mock.patch(
                "fast_pipeline_v001.sb3_plan_v001.shutil.copyfile",
                side_effect=copy_then_mutate,
            ):
                with self.assertRaisesRegex(ValueError, "changed while staging a read-only SB3 input"):
                    _patch_p4_inputs(p4, slot, stage_root=root / "stage")


class UnityDiagnosticClosureTests(unittest.TestCase):
    def test_p5_uses_bridge_canonical_bounds_with_fixed_0_001_per_component_tolerance(self) -> None:
        source_path = (
            Path(__file__).resolve().parents[1]
            / "unity-project"
            / "Assets"
            / "FastPipeline"
            / "Editor"
            / "KKCharaUnityP5ComponentsBuilderV002.cs"
        )
        source = source_path.read_text(encoding="utf-8")
        bridge = source_path.with_name("KKCharaSb3P4UnityPrefabBridgeV008.cs").read_text(encoding="utf-8")
        capture = "CaptureSkinnedRendererBoundsBeforeMeshRead(accepted)"
        for implementation in (source, bridge):
            self.assertIn('DerivedBoundsPolicy = "FIXED_ABSOLUTE_PER_COMPONENT_LE_1E-3"', implementation)
            self.assertIn("DerivedBoundsAbsoluteTolerance = 0.001d", implementation)
        self.assertIn("exceeded the fixed absolute 0.001 bounds tolerance at", source)
        self.assertIn('MeshBoundsPolicy = "FIXED_ABSOLUTE_PER_COMPONENT_LE_1E-6"', bridge)
        self.assertIn("MeshBoundsAbsoluteTolerance = 0.000001d", bridge)
        self.assertIn("AssertMeshBoundsWithinTolerance(acceptedMeshBounds", bridge)
        self.assertIn("report.meshBoundsAbsoluteTolerance = MeshBoundsAbsoluteTolerance", bridge)
        self.assertLess(source.index(capture), source.index("ValidateP4Input(working, job)"))
        self.assertIn("P4PayloadIdentity(working, acceptedSkinnedRendererBounds)", source)
        self.assertIn("BoundsVector(canonicalBounds.center)", source)
        self.assertNotIn("Vector(skinned.localBounds.center)", source)
        self.assertIn("rendererBoundsMaxAbsDeltaPostExactBundle", source)
        for component in (
            ".center.x", ".center.y", ".center.z",
            ".extents.x", ".extents.y", ".extents.z",
        ):
            self.assertIn(component, source)
        self.assertIn("contains NaN or Infinity", source)
        self.assertIn("contains a negative Bounds extent", source)
        self.assertGreaterEqual(source.count("rendererBoundsAllGatesPassed = true"), 3)
        self.assertIn("!raw.rendererBoundsAllGatesPassed", source)
        self.assertIn("CanonicalBoundsFingerprint(acceptedSkinnedRendererBounds)", source)
        self.assertIn("canonicalRendererBoundsAuthorityPreserved = true", source)
        self.assertNotIn("ValidateP4Input(accepted, job)", source)

    def test_bridge_persists_transient_unity_assets_only_after_destination_folder_exists(self) -> None:
        bridge_path = (
            Path(__file__).resolve().parents[1]
            / "unity-project"
            / "Assets"
            / "FastPipeline"
            / "Editor"
            / "KKCharaSb3P4UnityPrefabBridgeV008.cs"
        )
        bridge = bridge_path.read_text(encoding="utf-8")
        mesh_clone = bridge[
            bridge.index("Func<Mesh, string, Mesh> cloneMesh"):
            bridge.index("foreach (SkinnedMeshRenderer renderer")
        ]
        self.assertLess(
            mesh_clone.index("EnsureAssetFolder(assetFolder);"),
            mesh_clone.index("target = Object.Instantiate(source);")
        )
        self.assertIn("Create the transient clone only after the final destination folder exists", mesh_clone)

    def test_post_exact_bounds_delta_rejects_bool_nan_and_over_tolerance(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            bundle = root / "final.unity3d"
            bundle.write_bytes(b"qualified-final-bundle")
            report_path = root / "post-exact.json"
            report = {
                "schema": "kkchara.unity.p5-post-exact-components-audit-report.v4",
                "status": "PASS_P5_COMPONENTS_AND_P4_PAYLOAD_AFTER_EXACT_FRESH_REOPEN_V004",
                "bundle": str(bundle.resolve()),
                "bundleSha256": sha256_file(bundle),
                "rawP5RuntimeFingerprintPreserved": True,
                "p4StructuralPayloadPreserved": True,
                "dynamicBoneColliderPayloadPreserved": True,
                "exactMaterialAuditedSeparatelyByResidentSb3": True,
                "canonicalRendererBoundsFingerprintRawP5": "A" * 64,
                "canonicalRendererBoundsFingerprintAcceptedP4": "A" * 64,
                "canonicalRendererBoundsCount": 1,
                "canonicalRendererBoundsAuthorityPreserved": True,
                "derivedBoundsPolicy": "FIXED_ABSOLUTE_PER_COMPONENT_LE_1E-3",
                "derivedBoundsAbsoluteTolerance": 0.001,
                "rendererBoundsMaxAbsDeltaAcceptedP4": 0.0,
                "rendererBoundsMaxAbsDeltaOverall": 0.001,
                "rendererBoundsWorstField": "fixture:center.y",
                "rendererBoundsAllGatesPassed": True,
                "modelScaleMutationPerformed": False,
                "packaged": False,
                "deployed": False,
            }
            for invalid in (True, float("nan"), float("inf"), -0.0000001, 0.0010001):
                report["rendererBoundsMaxAbsDeltaPostExactBundle"] = invalid
                report_path.write_text(json.dumps(report), encoding="utf-8")
                with self.assertRaisesRegex(RuntimeError, "not closed"):
                    _validate_post_exact_report(report_path, bundle)
            report["rendererBoundsMaxAbsDeltaPostExactBundle"] = 0.001
            report_path.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(
                "PASS_P5_COMPONENTS_AND_P4_PAYLOAD_AFTER_EXACT_FRESH_REOPEN_V004",
                _validate_post_exact_report(report_path, bundle)["terminal"],
            )

    def test_unallowlisted_warning_fails_even_with_valid_terminal(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "unity.log"
            path.write_text(
                "warning: unclassified fixture\nPASS_FAST_PIPELINE_UNITY_BATCH_V001\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(RuntimeError, "unclassified diagnostic"):
                validate_unity_log(path, Counter())

    def test_exact_allowlist_is_count_bounded(self) -> None:
        line = "warning: pinned fixture"
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "unity.log"
            path.write_text(
                line + "\nPASS_FAST_PIPELINE_UNITY_BATCH_V001\n",
                encoding="utf-8",
            )
            report = validate_unity_log(path, Counter({line: 1}))
            self.assertEqual(report["unclassifiedDiagnosticCount"], 0)
            path.write_text(
                line + "\n" + line + "\nPASS_FAST_PIPELINE_UNITY_BATCH_V001\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(RuntimeError, "multiplicity"):
                validate_unity_log(path, Counter({line: 1}))


class Sb3DiagnosticClosureTests(unittest.TestCase):
    def test_missing_terminal_reports_return_code_and_bounded_tail(self) -> None:
        with self.assertRaisesRegex(
            RuntimeError,
            r"returncode=17, terminalCount=0, tail=.*specific parser failure",
        ):
            validate_sb3_log("specific parser failure\n", 17, Counter())

    def test_dynamic_monobehaviour_diagnostics_require_matching_controlled_hydrate(self) -> None:
        path_id = "-2481397286201507351"
        load = f"Failed to load MonoBehaviour 6 PathID={path_id} : localized type lookup"
        output = "\n".join(
            [
                load,
                load,
                load,
                f"ACCESSORY_MONOBEHAVIOUR_CONTROLLED_HYDRATE_PASS PathID={path_id} class=ChaAccessoryComponent",
                "ACCESSORY_MONOBEHAVIOUR_PREHYDRATE_V004_PASS count=1",
                "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_SB3_V001",
            ]
        )
        result = validate_sb3_log(
            output,
            0,
            Counter(),
            expected_controlled_hydrate_groups=1,
        )
        self.assertEqual(3, result["monoBehaviourLoadDiagnostics"])
        self.assertEqual(1, result["controlledAccessoryHydratedMonoBehaviours"])

        repeated_group = "\n".join(
            [
                output.rsplit("\n", 1)[0],
                f"ACCESSORY_MONOBEHAVIOUR_CONTROLLED_HYDRATE_PASS PathID={path_id} class=ChaAccessoryComponent",
                "ACCESSORY_MONOBEHAVIOUR_PREHYDRATE_V004_PASS count=1",
                "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_SB3_V001",
            ]
        )
        repeated = validate_sb3_log(
            repeated_group,
            0,
            Counter(),
            expected_controlled_hydrate_groups=2,
        )
        self.assertEqual(2, repeated["controlledAccessoryHydrateGroups"])

        mismatched = output.replace(f"PathID={path_id} class=", "PathID=99 class=")
        with self.assertRaisesRegex(RuntimeError, "not closed"):
            validate_sb3_log(
                mismatched,
                0,
                Counter(),
                expected_controlled_hydrate_groups=1,
            )

    def test_template_clone_completion_markers_close_only_their_exact_load_counts(self) -> None:
        first = "Failed to load MonoBehaviour 6 PathID=44 : localized type lookup"
        second = "Failed to load MonoBehaviour 7 PathID=521 : localized type lookup"
        output = "\n".join(
            [
                first,
                second,
                "TEMPLATE_CLONE_V002_HYDRATED monoBehaviours=2",
                first,
                second,
                "TEMPLATE_CLONE_V002_FRESH_REOPEN_AUDIT_OK",
                first,
                "TEMPLATE_CLONE_V002_PRELOAD_PASS monoBehaviours=1",
                "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_SB3_V001",
            ]
        )
        result = validate_sb3_log(output, 0, Counter())
        self.assertEqual(3, result["controlledTemplateCloneGroups"])

        with self.assertRaisesRegex(RuntimeError, "count differs"):
            validate_sb3_log(
                output.replace(
                    "TEMPLATE_CLONE_V002_PRELOAD_PASS monoBehaviours=1",
                    "TEMPLATE_CLONE_V002_PRELOAD_PASS monoBehaviours=2",
                ),
                0,
                Counter(),
            )

    def test_exact_material_monobehaviour_group_is_path_and_count_closed(self) -> None:
        loads = [
            "Failed to load MonoBehaviour 3 PathID=41 : localized type lookup",
            "Failed to load MonoBehaviour 5 PathID=-77 : localized type lookup",
        ]
        authority = [{"slot": "003", "uniquePathCount": 2, "occurrencesPerPath": 3}]
        output = "\n".join(
            [
                "FAST_EXACT_MONOBEHAVIOUR_GROUP_BEGIN slot=003 expectedUnique=2 expectedMultiplicity=3",
                "FAST_EXACT_MONOBEHAVIOUR_PHASE_BEGIN slot=003 phase=SOURCE_OPEN expectedUnique=0 expectedMultiplicity=0",
                "FAST_EXACT_MONOBEHAVIOUR_PHASE_END slot=003 phase=SOURCE_OPEN expectedUnique=0 expectedMultiplicity=0",
                "FAST_EXACT_MONOBEHAVIOUR_PHASE_BEGIN slot=003 phase=BIND expectedUnique=2 expectedMultiplicity=2",
                *(loads * 2),
                "FAST_EXACT_MONOBEHAVIOUR_PHASE_END slot=003 phase=BIND expectedUnique=2 expectedMultiplicity=2",
                "FAST_EXACT_MONOBEHAVIOUR_PHASE_BEGIN slot=003 phase=FRESH_AUDIT expectedUnique=2 expectedMultiplicity=1",
                *loads,
                "FAST_EXACT_MONOBEHAVIOUR_PHASE_END slot=003 phase=FRESH_AUDIT expectedUnique=2 expectedMultiplicity=1",
                "FAST_EXACT_MONOBEHAVIOUR_GROUP_END slot=003 expectedUnique=2 expectedMultiplicity=3",
                "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_SB3_V001",
            ]
        )

        result = validate_sb3_log(
            output,
            0,
            Counter(),
            expected_exact_monobehaviour_groups=authority,
        )

        self.assertEqual(1, result["controlledExactMonoBehaviourGroups"])
        self.assertEqual(3, result["controlledExactMonoBehaviourPhases"])
        self.assertEqual(2, result["controlledExactMonoBehaviourUniquePathIds"])
        self.assertEqual(6, result["controlledExactMonoBehaviourLoadDiagnostics"])

    def test_exact_material_group_rejects_wrong_unique_count_multiplicity_and_component(self) -> None:
        begin = "FAST_EXACT_MONOBEHAVIOUR_GROUP_BEGIN slot=001 expectedUnique=1 expectedMultiplicity=3"
        end = "FAST_EXACT_MONOBEHAVIOUR_GROUP_END slot=001 expectedUnique=1 expectedMultiplicity=3"
        terminal = "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_SB3_V001"
        authority = [{"slot": "001", "uniquePathCount": 1, "occurrencesPerPath": 3}]
        def phase(name: str, rows: list[str]) -> list[str]:
            unique, multiplicity = {
                "SOURCE_OPEN": (0, 0),
                "BIND": (1, 2),
                "FRESH_AUDIT": (1, 1),
            }[name]
            return [
                f"FAST_EXACT_MONOBEHAVIOUR_PHASE_BEGIN slot=001 phase={name} expectedUnique={unique} expectedMultiplicity={multiplicity}",
                *rows,
                f"FAST_EXACT_MONOBEHAVIOUR_PHASE_END slot=001 phase={name} expectedUnique={unique} expectedMultiplicity={multiplicity}",
            ]

        load3 = "Failed to load MonoBehaviour 3 PathID=1 : x"
        load4 = "Failed to load MonoBehaviour 4 PathID=1 : x"
        cases = [
            (
                "phase unique PathID count",
                [*phase("SOURCE_OPEN", []), *phase("BIND", []), *phase("FRESH_AUDIT", [load3])],
            ),
            (
                "multiplicity/component is invalid",
                [*phase("SOURCE_OPEN", []), *phase("BIND", [load3]), *phase("FRESH_AUDIT", [load3])],
            ),
            (
                "sets differ across resident phases",
                [*phase("SOURCE_OPEN", []), *phase("BIND", [load3, load3]), *phase("FRESH_AUDIT", [load4])],
            ),
        ]
        for expected_message, rows in cases:
            with self.subTest(expected_message=expected_message):
                with self.assertRaisesRegex(RuntimeError, expected_message):
                    validate_sb3_log(
                        "\n".join([begin, *rows, end, terminal]),
                        0,
                        Counter(),
                        expected_exact_monobehaviour_groups=authority,
                    )

    def test_zero_exact_group_allows_only_a_nested_accessory_hydrate_closure(self) -> None:
        path_id = "-2481397286201507351"
        load = f"Failed to load MonoBehaviour 6 PathID={path_id} : localized type lookup"
        output = "\n".join(
            [
                "FAST_EXACT_MONOBEHAVIOUR_GROUP_BEGIN slot=001 expectedUnique=0 expectedMultiplicity=0",
                "FAST_EXACT_MONOBEHAVIOUR_PHASE_BEGIN slot=001 phase=SOURCE_OPEN expectedUnique=0 expectedMultiplicity=0",
                "FAST_EXACT_MONOBEHAVIOUR_PHASE_END slot=001 phase=SOURCE_OPEN expectedUnique=0 expectedMultiplicity=0",
                "FAST_EXACT_MONOBEHAVIOUR_PHASE_BEGIN slot=001 phase=BIND expectedUnique=0 expectedMultiplicity=0",
                "FAST_EXACT_MONOBEHAVIOUR_PHASE_END slot=001 phase=BIND expectedUnique=0 expectedMultiplicity=0",
                "FAST_EXACT_MONOBEHAVIOUR_PHASE_BEGIN slot=001 phase=FRESH_AUDIT expectedUnique=0 expectedMultiplicity=0",
                "FAST_EXACT_MONOBEHAVIOUR_PHASE_END slot=001 phase=FRESH_AUDIT expectedUnique=0 expectedMultiplicity=0",
                load,
                load,
                load,
                f"ACCESSORY_MONOBEHAVIOUR_CONTROLLED_HYDRATE_PASS PathID={path_id} class=ChaAccessoryComponent",
                "ACCESSORY_MONOBEHAVIOUR_PREHYDRATE_V004_PASS count=1",
                "FAST_EXACT_MONOBEHAVIOUR_GROUP_END slot=001 expectedUnique=0 expectedMultiplicity=0",
                "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_SB3_V001",
            ]
        )
        result = validate_sb3_log(
            output,
            0,
            Counter(),
            expected_controlled_hydrate_groups=1,
            expected_exact_monobehaviour_groups=[
                {"slot": "001", "uniquePathCount": 0, "occurrencesPerPath": 0}
            ],
        )
        self.assertEqual(3, result["monoBehaviourLoadDiagnostics"])
        self.assertEqual(0, result["controlledExactMonoBehaviourLoadDiagnostics"])
        self.assertEqual(1, result["controlledAccessoryHydrateGroups"])

    def test_malformed_exact_control_marker_is_never_ignored(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "Malformed ExactMaterial"):
            validate_sb3_log(
                "FAST_EXACT_MONOBEHAVIOUR_GROUP_BEGIN slot=BAD expectedUnique=0 expectedMultiplicity=0\n"
                "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_SB3_V001\n",
                0,
                Counter(),
            )

    def test_monobehaviour_load_outside_all_controlled_groups_is_rejected(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "remain after the final prehydrate group"):
            validate_sb3_log(
                "Failed to load MonoBehaviour 3 PathID=1 : x\n"
                "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_SB3_V001\n",
                0,
                Counter(),
            )


class ExactMaterialPersistenceBoundaryTests(unittest.TestCase):
    def test_legacy_warning_counts_require_the_qualified_resident_shape(self) -> None:
        contract = _exact_monobehaviour_warning_contract(
            {"copy": 0, "stage": 0, "bind": 10, "audit": 10},
            slot_id="fixture",
            required=True,
        )
        self.assertEqual(10, contract["uniquePathCount"])
        self.assertEqual(3, contract["occurrencesPerPath"])
        self.assertEqual(
            [
                {"name": "SOURCE_OPEN", "uniquePathCount": 0, "occurrencesPerPath": 0},
                {"name": "BIND", "uniquePathCount": 10, "occurrencesPerPath": 2},
                {"name": "FRESH_AUDIT", "uniquePathCount": 10, "occurrencesPerPath": 1},
            ],
            contract["residentPhases"],
        )

        for counts, message in (
            ({"copy": 1, "stage": 0, "bind": 10, "audit": 10}, "copy/stage"),
            ({"copy": 0, "stage": 0, "bind": 10, "audit": 9}, "bind/audit"),
            ({"copy": 0, "stage": 0, "bind": True, "audit": 1}, "nonnegative integer"),
        ):
            with self.subTest(counts=counts):
                with self.assertRaisesRegex(ValueError, message):
                    _exact_monobehaviour_warning_contract(
                        counts,
                        slot_id="fixture",
                        required=True,
                    )

        with self.assertRaisesRegex(ValueError, "authority is absent"):
            _exact_monobehaviour_warning_contract(None, slot_id="fixture", required=True)

    def test_final_bundle_retains_the_abdata_resource_structure(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            path = _final_bundle_path(
                root,
                {"maker": {"mainAB": "chara/accessory/fixture.unity3d"}},
            )
            self.assertEqual(
                root / "final-bundles" / "abdata" / "chara" / "accessory" / "fixture.unity3d",
                path,
            )

    def test_duplicate_source_material_is_committed_and_reopened_per_target(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            row = {
                "sourceMaterialName": "Shared Source",
                "sourceMaterialPathId": 42,
                "semanticMaterialId": "fixture.shared",
                "textureOverrides": [],
            }
            exact = {
                "sources": [
                    {
                        "sourceBundle": str(root / "source.unity3d"),
                        "materials": [
                            {
                                **row,
                                "targetMaterialName": "Target Left",
                                "stagingMaterialName": "__stage_left",
                            },
                            {
                                **row,
                                "targetMaterialName": "Target Right",
                                "stagingMaterialName": "__stage_right",
                            },
                        ],
                    }
                ],
                "renderers": [],
                "monoBehaviourLoadWarningContract": {
                    "phaseCounts": {"copy": 0, "stage": 0, "bind": 0, "audit": 0},
                    "uniquePathCount": 0,
                    "occurrencesPerPath": 0,
                    "residentPhases": [
                        {"name": "SOURCE_OPEN", "uniquePathCount": 0, "occurrencesPerPath": 0},
                        {"name": "BIND", "uniquePathCount": 0, "occurrencesPerPath": 0},
                        {"name": "FRESH_AUDIT", "uniquePathCount": 0, "occurrencesPerPath": 0},
                    ],
                },
            }
            lines, reports = _exact_lines(
                slot={"route": "CLOTHING"},
                exact=exact,
                raw_bundle=root / "raw.unity3d",
                final_bundle=root / "final.unity3d",
                evidence=root / "evidence",
                slot_ordinal=3,
                p4={},
            )
            script = "\n".join(lines)

            self.assertEqual(script.count("CopyExactMaterialPathIdsLikeTutorialPasteV002("), 2)
            self.assertEqual(script.count('materialPathIdsCsv="42"'), 2)
            self.assertEqual(script.count("RehydrateOrReuseCopiedShaderClosuresFromSourceV003R006R004("), 2)
            self.assertEqual(script.count('sourceMaterialPathIdsCsv="42"'), 2)
            self.assertNotIn('sourceMaterialPathIdsCsv="42,42"', script)
            self.assertNotIn("42=Target Left;42=Target Right", script)
            self.assertEqual(script.count("unityEditor.SaveUnity3d("), 7)
            self.assertEqual(sum(line.startswith("parser=OpenUnity3d(path=") for line in lines), 7)
            self.assertEqual(
                len([path for path in reports if path.name.endswith("fresh-source-exact.tsv")]),
                2,
            )
            self.assertEqual(9, sum(line.startswith("DisposeSb3StreamOwnerV001(") for line in lines))
            self.assertEqual(
                'Log("FAST_EXACT_MONOBEHAVIOUR_GROUP_BEGIN slot=003 expectedUnique=0 expectedMultiplicity=0")',
                lines[0],
            )
            self.assertIn(
                'Log("FAST_EXACT_MONOBEHAVIOUR_GROUP_END slot=003 expectedUnique=0 expectedMultiplicity=0")',
                lines,
            )
            for variable in (
                "freshEditor3", "freshParser3", "sourceParser3_0"
            ):
                self.assertIn(variable + "=0", lines)
            self.assertEqual("CollectReleasedSb3ObjectsV001()", lines[-2])
            self.assertEqual('Log("PASS_FAST_EXACT_P5_SLOT_003")', lines[-1])


class ResidentP4ScriptBoundaryTests(unittest.TestCase):
    def test_every_parser_bearing_generator_script_disposes_zeros_and_collects_before_next_script(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            output_root = Path(raw).resolve()
            stage_one = output_root / "stage-one.unity3d"
            stage_two = output_root / "stage-two.unity3d"
            scripts = {
                "01_first.sb3.txt": "\n".join(
                    [
                        f'parserOne=OpenUnity3d(path="{(output_root / "input.unity3d").as_posix()}")',
                        "editorOne=Unity3dEditor(parser=parserOne)",
                        f'editorOne.SaveUnity3d(path="{stage_one.as_posix()}")',
                    ]
                ),
                "02_second.sb3.txt": "\n".join(
                    [
                        f'parserTwo=OpenUnity3d(path="{stage_one.as_posix()}")',
                        "editorTwo=Unity3dEditor(parser=parserTwo)",
                        f'editorTwo.SaveUnity3d(path="{stage_two.as_posix()}")',
                    ]
                ),
                "08_audit.sb3.txt": "\n".join(
                    [
                        f'auditParser=OpenUnity3d(path="{stage_two.as_posix()}")',
                        "auditEditor=Unity3dEditor(parser=auditParser)",
                    ]
                ),
            }

            lines, final_stage, _reports = _consolidate_p4(
                scripts=scripts,
                output_root=output_root,
                slot_ordinal=5,
            )

        self.assertEqual(stage_two, final_stage)
        for parser, editor, next_parser in (
            ("parserOne", "editorOne", "parserTwo"),
            ("parserTwo", "editorTwo", "auditParser"),
        ):
            dispose = lines.index(f"DisposeSb3StreamOwnerV001(value={parser})")
            zero_editor = lines.index(f"{editor}=0")
            zero_parser = lines.index(f"{parser}=0")
            collect = lines.index("CollectReleasedSb3ObjectsV001()", dispose)
            next_open = next(
                index for index, line in enumerate(lines) if line.startswith(next_parser + "=OpenUnity3d(")
            )
            self.assertLess(dispose, zero_editor)
            self.assertLess(zero_editor, zero_parser)
            self.assertLess(zero_parser, collect)
            self.assertLess(collect, next_open)
        audit_dispose = lines.index("DisposeSb3StreamOwnerV001(value=auditParser)")
        self.assertEqual("auditEditor=0", lines[audit_dispose + 1])
        self.assertEqual("auditParser=0", lines[audit_dispose + 2])
        self.assertEqual("CollectReleasedSb3ObjectsV001()", lines[audit_dispose + 3])
        self.assertEqual('Log("PASS_FAST_P4_IN_MEMORY_SLOT_005")', lines[-1])

    def test_generated_texture_probe_uses_checked_negative_editor_index_encoding_once(self) -> None:
        p4 = {
            "schema": "kkchara.kklive.p4-accessory-job.v1",
            "items": [{"textures": [{"assetName": "fixture_texture"}]}],
        }
        generated = _inject_texture_indices(
            [
                "BindTexture(editorIndex=fastTextureIndex9_0)",
                "AuditTexture(editorIndex=fastTextureIndex9_0)",
            ],
            p4,
            9,
        )

        self.assertEqual(
            'fastTextureIndex9_0Component=unityEditor.ComponentIndex(name="fixture_texture", clsIDname="Texture2D")',
            generated[0],
        )
        self.assertEqual(
            "fastTextureIndex9_0=EncodeTextureEditorIndexV001(componentIndex=fastTextureIndex9_0Component)",
            generated[1],
        )
        self.assertEqual(1, sum(line.startswith("fastTextureIndex9_0=") for line in generated))
        plugin = (
            Path(__file__).resolve().parents[1]
            / "sb3_plugin"
            / "KKCharaFastPipelineProcessV001.cs"
        ).read_text(encoding="utf-8-sig")
        self.assertIn("int encoded = checked(-componentIndex - 1);", plugin)
        self.assertIn('if (componentIndex < 0) throw new ArgumentOutOfRangeException("componentIndex");', plugin)


class DurableReceiptPathTests(unittest.TestCase):
    def test_nested_p3_batch_log_is_rewritten_to_retained_evidence(self) -> None:
        temporary = r"E:\\work\\logs\\blender-batch-v001.log"
        retained = r"E:\\out\\asset.evidence\\logs\\blender-batch-v001.log"
        value = {"batch": {"log": temporary}, "rows": [temporary, "unchanged"]}
        self.assertEqual(
            _rewrite_retained_paths(value, {temporary.casefold(): retained}),
            {"batch": {"log": retained}, "rows": [retained, "unchanged"]},
        )

    def test_sb3_workspace_uses_short_tool_owned_parent(self) -> None:
        candidate = orchestrator.WORK_PARENT / "r-12345678"
        with mock.patch.object(orchestrator, "same_volume_temp", return_value=candidate) as create:
            self.assertEqual(candidate, orchestrator._new_temp_root())
        create.assert_called_once_with(orchestrator.WORK_PARENT, "r-")
        self.assertLessEqual(len(str(candidate)), orchestrator.SB3_LEGACY_SAFE_WORK_ROOT_CHARS)


if __name__ == "__main__":
    unittest.main()
