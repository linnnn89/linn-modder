from __future__ import annotations

import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fast_pipeline_v001 import runtime_candidate_p4_v003 as candidate
from fast_pipeline_v001.sb3_plan_v001 import _consolidate_p4, _expected_stage_terminal
from fast_pipeline_v001.util import read_json


ROOT = Path(__file__).resolve().parents[1]
FULL_RUN = ROOT / "qualification/runtime/ema-intake-v001/runs/run-20260904-194423-197797"
DUMPS = ROOT / "qualification/runtime/ema-intake-v001/diagnostic-tmp-skirt-20260905"


class CandidateNativeStateAndSkinTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.output = Path(self.directory.name) / "p4"
        self.seed = read_json(FULL_RUN / "recipe/p4/skirt.json")
        self.seed["outputRoot"] = str(self.output)
        self.seed["candidateAuthority"]["rigCoordinatePolicy"] = "LEGACY_SOURCE_FBX_V002"
        self.row = next(row for row in read_json(FULL_RUN / "p35/candidate-receipt.json")["slots"] if row["id"] == "skirt")
        # Script-wiring tests do not load or execute a compiled plugin. Keep the
        # descriptor/pin checks real while avoiding a dependency on compilation.
        self.half_import_plugin = Path(self.directory.name) / "KKCharaCandidateHalfImportV001.dll"
        self.half_import_plugin.write_bytes(b"SYNTHETIC_SCRIPT_WIRING_TEST_NOT_A_DLL")
        plugin_patch = mock.patch.object(candidate, "HALF_IMPORT_PLUGIN", self.half_import_plugin)
        plugin_patch.start()
        self.addCleanup(plugin_patch.stop)

    def _prepared(self, policy=None):
        document = copy.deepcopy(self.seed)
        if policy is not None:
            document["candidateAuthority"]["halfWeightPolicy"] = policy

        def inventory(*_args, **_kwargs):
            authority = self.output / "candidate-skin-inputs-v002"
            for state in ("normal", "half"):
                shutil.copyfile(DUMPS / f"{state}-import-vertices-v002.tsv", authority / f"{state}-vertices.tsv")
            return SimpleNamespace(returncode=0, stdout=b"PASS_CANDIDATE_SKIN_READONLY_INVENTORY_V002\n", stderr=b"")

        with mock.patch.object(candidate, "_candidate_inputs", return_value=self.row), \
             mock.patch.object(candidate, "require_file", side_effect=lambda path, **_: path), \
             mock.patch.object(candidate.subprocess, "run", side_effect=inventory) as process:
            result = candidate.prepare_document(document)
            self.assertEqual(1 if policy in (None, candidate.DEFAULT_HALF_POLICY) else 0, process.call_count)
        return result

    def _scripts(self, document):
        with mock.patch.object(candidate, "_candidate_inputs", return_value=self.row), \
             mock.patch.object(candidate, "require_file", side_effect=lambda path, **_: path):
            return candidate.make_scripts(document)

    def test_default_explicit_and_invalid_half_policies(self):
        self.assertEqual("REUSE_NORMAL_VERTEX_MAP", candidate.half_policy(self.seed))
        self.seed["candidateAuthority"]["halfWeightPolicy"] = "EXPLICIT_INDEPENDENT_HALF"
        self.assertEqual("EXPLICIT_INDEPENDENT_HALF", candidate.half_policy(self.seed))
        self.seed["candidateAuthority"]["halfWeightPolicy"] = "GUESS_FROM_NEAREST_VERTEX"
        with self.assertRaisesRegex(ValueError, "Unknown halfWeightPolicy"):
            candidate.half_policy(self.seed)

    def test_native_state_pair_keeps_one_material_group_and_default_source_weight_map(self):
        document = self._prepared()
        normal, half = document["slot"]["rendererMappings"]
        self.assertEqual(["normal", "half"], [normal["stateKind"], half["stateKind"]])
        self.assertEqual(["rendNormal01", "rendNormal01"], [normal["materialGroup"], half["materialGroup"]])
        self.assertIn("/n_top_a/", normal["targetFramePath"])
        self.assertIn("/n_top_b/", half["targetFramePath"])
        lifecycle = Path(document["lifecyclePlanTsv"]).read_text(encoding="utf-8")
        first_group = next(line for line in lifecycle.splitlines() if "\trendNormal01\tSET\t" in line)
        self.assertIn("ema_skirt_normal_v001", first_group)
        self.assertIn("ema_skirt_half_v001", first_group)
        self.assertIn("\trendNormal02\tCLEAR\t", lifecycle)
        scripts = self._scripts(document)
        structure = scripts["02_structure_mesh_textures.sb3.txt"]
        self.assertIn("AddCandidateRigPreserveWorldV002(", structure)
        self.assertNotIn("animatorEditor.AddFrame(srcFrame=", structure)
        self.assertNotIn("RebindTutorialHalfRendererToNormalRigV001", structure)
        self.assertNotIn("EnsureTutorialHalfStateHostByNormalCloneV001", structure)
        self.assertNotIn("ema_half", "\n".join(scripts.values()))
        finalizers = [line for line in structure.splitlines() if line.startswith("FinalizeCandidateRendererSkinV002(")]
        self.assertEqual(2, len(finalizers))
        self.assertIn('weightPolicy="SOURCE_NORMAL"', finalizers[0])
        self.assertIn('weightPolicy="REUSE_NORMAL_VERTEX_MAP"', finalizers[1])
        self.assertIn('normalImported=workspace0.Imported', finalizers[1])
        mapping = document["candidateAuthority"]["skinV002"]["reuse"]["vertexMapTsv"]["path"]
        self.assertIn("halfVertexMapTsv=" + json.dumps(mapping, ensure_ascii=False), finalizers[1])
        self.assertIn('halfVertexMapTsv=""', finalizers[0])
        normals = scripts["06_fresh_reopen_normals.sb3.txt"]
        self.assertEqual(2, normals.count("RefreshCandidateRendererBoundsV002("))
        self.assertEqual(2, normals.count("RepairCandidateTangentsFromSourceWitnessV002("))
        self.assertLess(normals.rindex(".CalculateTangents("), normals.index("RepairCandidateTangentsFromSourceWitnessV002("))
        self.assertLess(normals.rindex(".CalculateTangents("), normals.index("RefreshCandidateRendererBoundsV002("))
        self.assertLess(normals.rindex("RefreshCandidateRendererBoundsV002("), normals.index("unityEditor.SaveUnity3d("))

    def test_half_import_is_prepared_replaced_restored_then_finalized(self):
        document = self._prepared()
        structure = self._scripts(document)["02_structure_mesh_textures.sb3.txt"]
        lines = structure.splitlines()
        prepare = [i for i, line in enumerate(lines) if line.startswith("PrepareCandidateImportedHalfSkinV001(")]
        restore = [i for i, line in enumerate(lines) if line.startswith("RestoreCandidateImportedHalfSkinV001(")]
        self.assertEqual(1, len(prepare))
        self.assertEqual(1, len(restore))
        half_replace = next(i for i, line in enumerate(lines)
                            if line.startswith("meshId1=animatorEditor.ReplaceMeshRenderer("))
        half_rename = next(i for i, line in enumerate(lines)
                           if line.startswith("animatorEditor.SetFrameName(id=targetFrame1,"))
        half_finalize = next(i for i, line in enumerate(lines)
                             if line.startswith("FinalizeCandidateRendererSkinV002(")
                             and 'weightPolicy="REUSE_NORMAL_VERTEX_MAP"' in line)
        normal_finalize = next(i for i, line in enumerate(lines)
                               if line.startswith("FinalizeCandidateRendererSkinV002(")
                               and 'weightPolicy="SOURCE_NORMAL"' in line)
        self.assertEqual(half_replace - 1, prepare[0])
        self.assertEqual(half_replace + 1, restore[0])
        self.assertLess(normal_finalize, prepare[0])
        self.assertLess(restore[0], half_rename)
        self.assertLess(half_rename, half_finalize)
        plugin_load = "LoadPlugin(" + json.dumps(str(self.half_import_plugin), ensure_ascii=False) + ")"
        self.assertEqual(1, lines.count(plugin_load))
        self.assertLess(lines.index(plugin_load), prepare[0])
        self.assertEqual(candidate.descriptor(self.half_import_plugin),
                         document["candidateAuthority"]["skinV002"]["halfImportPlugin"])

    def test_half_import_uses_actual_normal_input_mesh_and_pinned_vertex_map(self):
        document = self._prepared()
        # Deliberately move normal away from workspace0/mesh0. A hard-coded
        # workspace or mesh index would silently import the wrong source skin.
        document["fbxInputs"].reverse()
        normal, half = document["slot"]["rendererMappings"]
        normal["importedMeshIndex"] = 3
        half["importedMeshIndex"] = 7
        input_indices = {item["id"]: index for index, item in enumerate(document["fbxInputs"])}
        normal_index, half_index = input_indices[normal["fbxInput"]], input_indices[half["fbxInput"]]
        self.assertNotEqual(0, normal_index)
        self.assertNotEqual(normal_index, half_index)
        structure = self._scripts(document)["02_structure_mesh_textures.sb3.txt"]
        prepare = next(line for line in structure.splitlines()
                       if line.startswith("PrepareCandidateImportedHalfSkinV001("))
        restore = next(line for line in structure.splitlines()
                       if line.startswith("RestoreCandidateImportedHalfSkinV001("))
        self.assertIn(f"imported=workspace{half_index}.Imported, meshIndex=7,", prepare)
        self.assertIn(f"normalImported=workspace{normal_index}.Imported, normalMeshIndex=3,", prepare)
        self.assertEqual(f"RestoreCandidateImportedHalfSkinV001(imported=workspace{half_index}.Imported, meshIndex=7)", restore)
        mapping = document["candidateAuthority"]["skinV002"]["reuse"]["vertexMapTsv"]["path"]
        self.assertIn("halfVertexMapTsv=" + json.dumps(mapping, ensure_ascii=False), prepare)

    def test_half_import_plugin_descriptor_is_required_and_cannot_change(self):
        document = self._prepared()
        for mutation in ("missing", "changed_sha", "changed_path"):
            with self.subTest(mutation=mutation):
                changed = copy.deepcopy(document)
                contract = changed["candidateAuthority"]["skinV002"]
                if mutation == "missing":
                    del contract["halfImportPlugin"]
                elif mutation == "changed_sha":
                    contract["halfImportPlugin"]["sha256"] = "0" * 64
                else:
                    contract["halfImportPlugin"]["path"] = "different-plugin.dll"
                with self.assertRaisesRegex(ValueError, "Half import preparation plugin changed or missing"):
                    self._scripts(changed)
        self.half_import_plugin.write_bytes(b"CHANGED_SYNTHETIC_PLUGIN")
        with self.assertRaisesRegex(ValueError, "Half import preparation plugin changed or missing"):
            self._scripts(document)

    def test_half_import_rejects_changed_vertex_map_and_correspondence_proof(self):
        document = self._prepared()
        for field in ("vertexMapTsv", "proof"):
            with self.subTest(pin=field):
                changed = copy.deepcopy(document)
                changed["candidateAuthority"]["skinV002"]["reuse"][field]["sha256"] = "0" * 64
                with self.assertRaisesRegex(ValueError, "Pinned P3.5 candidate closure is missing or changed"):
                    self._scripts(changed)

    def test_half_import_restore_report_participates_in_p4_closure(self):
        document = self._prepared()
        scripts = self._scripts(document)
        _, _, reports = _consolidate_p4(scripts=scripts, output_root=self.output, slot_ordinal=1)
        restored = [path for path in reports if path.name == "candidate-half-import-v001-half.tsv"]
        self.assertEqual(1, len(restored))
        self.assertEqual("PASS_CANDIDATE_IMPORTED_HALF_SKIN_RESTORED_V001",
                         _expected_stage_terminal(restored[0], "P4/P4.2"))

    def test_explicit_independent_half_avoids_map_but_preserves_new_skin_finalizer(self):
        document = self._prepared("EXPLICIT_INDEPENDENT_HALF")
        self.assertNotIn("reuse", document["candidateAuthority"]["skinV002"])
        self.assertNotIn("halfImportPlugin", document["candidateAuthority"]["skinV002"])
        scripts = self._scripts(document)
        structure = scripts["02_structure_mesh_textures.sb3.txt"]
        self.assertNotIn("PrepareCandidateImportedHalfSkinV001(", structure)
        self.assertNotIn("RestoreCandidateImportedHalfSkinV001(", structure)
        self.assertNotIn("KKCharaCandidateHalfImportV001.dll", structure)
        half = next(line for line in scripts["02_structure_mesh_textures.sb3.txt"].splitlines()
                    if line.startswith("FinalizeCandidateRendererSkinV002(") and 'rendererName="ema_skirt_half_v001"' in line)
        self.assertIn('weightPolicy="EXPLICIT_INDEPENDENT_HALF"', half)
        self.assertIn('halfVertexMapTsv=""', half)

    def test_native_rig_requires_explicit_pin_and_routes_both_states(self):
        from fast_pipeline_v001 import native_rig_authority_v001 as authority
        receipt_path = Path(self.directory.name) / "native-receipt.json"
        tsv_path = Path(self.directory.name) / "native-rig.tsv"
        receipt_path.write_text(json.dumps({"rows": [], "auxiliarySourceWorldPreservedPaths": []}), encoding="utf-8")
        tsv_path.write_text("path\tworldMatrixRowMajor\n", encoding="utf-8")
        receipt_pin, tsv_pin = candidate.descriptor(receipt_path), candidate.descriptor(tsv_path)
        self.seed["candidateAuthority"]["nativeRigAuthority"] = receipt_pin
        self.seed["candidateAuthority"].pop("rigCoordinatePolicy")
        native = {"targetRigTsv": tsv_pin, "slotId": "skirt", "makerSlot": "co_top", "makerCategory": 105,
                  "rows": [], "auxiliarySourceWorldPreservedPaths": []}
        with mock.patch.object(authority, "validate_native_rig_authority", return_value=native) as validate:
            document = self._prepared("EXPLICIT_INDEPENDENT_HALF")
        validate.assert_called_once_with(receipt_pin, normal_fbx_pin=self.row["normal"]["fbx"],
                                         normal_prepared_skin_pin=self.row["normal"]["preparedSkin"])
        structure = self._scripts(document)["02_structure_mesh_textures.sb3.txt"]
        self.assertEqual(candidate.NATIVE_GEOMETRY_BASIS, document["candidateAuthority"]["skinV002"]["nativeGeometryBasis"])
        self.assertEqual(1, structure.count("AddCandidateRigNativeSemanticWorldV004("))
        self.assertEqual(2, structure.count("FinalizeCandidateRendererNativeSemanticSkinV004("))
        self.assertNotIn("AddCandidateRigNativeWorldV003(", structure)
        self.assertNotIn("FinalizeCandidateRendererNativeSkinV003(", structure)
        self.assertEqual(3, structure.count("nativeRigAuthorityTsv=" + json.dumps(str(tsv_path), ensure_ascii=False)))
        self.assertNotIn("AddCandidateRigPreserveWorldV002(", structure)
        self.assertNotIn("FinalizeCandidateRendererSkinV002(", structure)
        wrong_basis = copy.deepcopy(document)
        wrong_basis["candidateAuthority"]["skinV002"]["nativeGeometryBasis"] = "MIRROR_X"
        with self.assertRaisesRegex(ValueError, "Prepared native geometry basis changed"):
            self._scripts(wrong_basis)
        del wrong_basis["candidateAuthority"]["skinV002"]["nativeGeometryBasis"]
        with self.assertRaisesRegex(ValueError, "Prepared native geometry basis changed"):
            self._scripts(wrong_basis)
        document["candidateAuthority"]["nativeRigAuthority"] = {**receipt_pin, "sha256": "0" * 64}
        with self.assertRaisesRegex(ValueError, "Prepared native rig authority changed"):
            self._scripts(document)

    def test_missing_default_native_authority_stops_before_output_or_external_process(self):
        self.seed["candidateAuthority"].pop("rigCoordinatePolicy")
        with mock.patch.object(candidate.subprocess, "run") as external:
            with self.assertRaisesRegex(ValueError, "NATIVE_RIG_PARAMETERS_REQUIRED"):
                candidate.prepare_document(self.seed)
        external.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_declared_sources_automatically_derive_current_slot_authority_and_route_v004(self):
        from fast_pipeline_v001 import native_rig_authority_v001 as authority
        path = Path(self.directory.name) / "pinned-source.json"
        path.write_text(json.dumps({"rows": [], "auxiliarySourceWorldPreservedPaths": []}), encoding="utf-8")
        source_pin = candidate.descriptor(path)
        sources = {key: source_pin for key in authority.NATIVE_SOURCE_PIN_FIELDS}
        sources["frameworkPrefab"] = "shared_unweighted_framework"
        self.seed["candidateAuthority"].pop("rigCoordinatePolicy")
        self.seed["candidateAuthority"]["nativeRigSources"] = sources
        native = {"targetRigTsv": source_pin, "slotId": "skirt", "makerSlot": "co_top", "makerCategory": 105,
                  "rows": [], "auxiliarySourceWorldPreservedPaths": []}
        with mock.patch.object(authority, "build_native_rig_authority", return_value=source_pin) as build, \
             mock.patch.object(authority, "validate_native_rig_authority", return_value=native):
            document = self._prepared("EXPLICIT_INDEPENDENT_HALF")
        self.assertEqual(self.seed["candidateAuthority"]["receipt"], build.call_args.kwargs["candidate_receipt_pin"])
        self.assertEqual("skirt", build.call_args.kwargs["slot_id"])
        self.assertEqual("shared_unweighted_framework", build.call_args.kwargs["framework_prefab"])
        self.assertEqual(sources, document["candidateAuthority"]["skinV002"]["nativeRigSources"])
        structure = self._scripts(document)["02_structure_mesh_textures.sb3.txt"]
        self.assertIn("AddCandidateRigNativeSemanticWorldV004(", structure)
        self.assertEqual(2, structure.count("FinalizeCandidateRendererNativeSemanticSkinV004("))
        incomplete = copy.deepcopy(document)
        del incomplete["candidateAuthority"]["nativeRigAuthority"]
        for key in ("nativeRigAuthority", "nativeRigTsv", "nativeGeometryBasis"):
            del incomplete["candidateAuthority"]["skinV002"][key]
        with self.assertRaisesRegex(ValueError, "never fall back to legacy"):
            self._scripts(incomplete)
        document["candidateAuthority"]["nativeRigSources"]["frameworkPrefab"] = "changed"
        with self.assertRaisesRegex(ValueError, "source parameters changed"):
            self._scripts(document)

    def test_auxiliary_native_boundary_routes_both_states_to_v005_and_rejects_plan_changes(self):
        from fast_pipeline_v001 import native_rig_authority_v001 as authority
        receipt_path = Path(self.directory.name) / "native-aux-receipt.json"
        tsv_path = Path(self.directory.name) / "native-rig.tsv"
        tsv_path.write_text("path\tworldMatrixRowMajor\n", encoding="utf-8")
        native = {"targetRigTsv": candidate.descriptor(tsv_path), "slotId": "skirt", "makerSlot": "co_top",
                  "makerCategory": 105, "rows": [{"path": "cf_j_root"}],
                  "auxiliarySourceWorldPreservedPaths": ["cf_j_root/ClothAux", "cf_j_root/ClothAux/Tip"]}
        receipt_path.write_text(json.dumps(native), encoding="utf-8")
        self.seed["candidateAuthority"]["nativeRigAuthority"] = candidate.descriptor(receipt_path)
        self.seed["candidateAuthority"].pop("rigCoordinatePolicy")
        with mock.patch.object(authority, "validate_native_rig_authority", return_value=native):
            document = self._prepared("EXPLICIT_INDEPENDENT_HALF")
        structure = self._scripts(document)["02_structure_mesh_textures.sb3.txt"]
        self.assertEqual(1, structure.count("AddCandidateRigNativeAffineWorldV005("))
        self.assertEqual(2, structure.count("FinalizeCandidateRendererNativeAffineSkinV005("))
        self.assertNotIn("AddCandidateRigNativeSemanticWorldV004(", structure)
        self.assertEqual(1, len(document["candidateAuthority"]["skinV002"]["affineAuxiliaryHelpers"]))
        self.assertEqual(candidate.NATIVE_GEOMETRY_BASIS, document["candidateAuthority"]["skinV002"]["nativeGeometryBasis"])
        document["candidateAuthority"]["skinV002"]["affineAuxiliaryHelpers"] = []
        with self.assertRaisesRegex(ValueError, "Prepared affine helper plan changed"):
            self._scripts(document)

    def test_native_tsv_cannot_silently_enable_native_mode(self):
        document = self._prepared("EXPLICIT_INDEPENDENT_HALF")
        document["candidateAuthority"]["skinV002"]["nativeRigTsv"] = {"path": "unowned.tsv", "sha256": "0" * 64}
        with self.assertRaisesRegex(ValueError, "explicit pinned authority"):
            self._scripts(document)

    def test_native_geometry_basis_requires_explicit_native_authority(self):
        document = self._prepared("EXPLICIT_INDEPENDENT_HALF")
        document["candidateAuthority"]["skinV002"]["nativeGeometryBasis"] = candidate.NATIVE_GEOMETRY_BASIS
        with self.assertRaisesRegex(ValueError, "Native geometry basis requires an explicit pinned authority"):
            self._scripts(document)

    def test_native_on_off_categories_do_not_import_or_map_an_artificial_half(self):
        from fast_pipeline_v001.unity_plan_v001 import _root_and_counts
        for slot_id in ("gloves", "socks", "shoes"):
            with self.subTest(slot=slot_id):
                seed = read_json(FULL_RUN / f"recipe/p4/{slot_id}.json")
                seed["outputRoot"] = str(self.output / slot_id)
                seed["candidateAuthority"]["rigCoordinatePolicy"] = "LEGACY_SOURCE_FBX_V002"
                with mock.patch.object(candidate.subprocess, "run") as external:
                    document = candidate.prepare_document(seed)
                external.assert_not_called()
                self.assertFalse(document["candidateAuthority"]["skinV002"]["hasHalfOffRenderer"])
                self.assertNotIn("reuse", document["candidateAuthority"]["skinV002"])
                self.assertNotIn("halfImportPlugin", document["candidateAuthority"]["skinV002"])
                self.assertEqual(["normal"], [r["stateKind"] for r in document["slot"]["rendererMappings"]])
                self.assertEqual(["normal"], [r["id"] for r in document["fbxInputs"]])
                scripts = candidate.make_scripts(document)
                structure = scripts["02_structure_mesh_textures.sb3.txt"]
                self.assertEqual(1, structure.count("FinalizeCandidateRendererSkinV002("))
                self.assertNotIn("PrepareCandidateImportedHalfSkinV001(", structure)
                self.assertNotIn("RestoreCandidateImportedHalfSkinV001(", structure)
                self.assertNotIn("KKCharaCandidateHalfImportV001.dll", structure)
                self.assertNotIn("ema_half", structure)
                counts = _root_and_counts({"id": slot_id}, document, {})
                self.assertEqual((1, 1, 0), tuple(counts[k] for k in ("expectedRendererCount", "expectedRendNormal01Count", "expectedRendNormal02Count")))
                _consolidate_p4(scripts=scripts, output_root=Path(document["outputRoot"]), slot_ordinal=1)

    def test_fresh_audit_is_in_generated_plan_and_has_registered_terminal(self):
        document = self._prepared("EXPLICIT_INDEPENDENT_HALF")
        scripts = self._scripts(document)
        audit = scripts["08_one_fresh_reopen_audit.sb3.txt"]
        self.assertEqual(2, audit.count("AuditCandidateRendererSkinV002("))
        _, _, reports = _consolidate_p4(scripts=scripts, output_root=self.output, slot_ordinal=1)
        fresh = [path for path in reports if path.name.startswith("candidate-skin-v002-fresh-")]
        self.assertEqual(2, len(fresh))
        for path in fresh:
            self.assertEqual("PASS_CANDIDATE_RENDERER_SKIN_FRESH_CLOSURE_V002",
                             _expected_stage_terminal(path, "P4/P4.2"))
        rig = next(path for path in reports if path.name == "candidate-rig-v002.tsv")
        self.assertEqual("PASS_CANDIDATE_IMPORTED_RIG_WORLD_CLOSURE_V002", _expected_stage_terminal(rig, "P4/P4.2"))


if __name__ == "__main__":
    unittest.main()
