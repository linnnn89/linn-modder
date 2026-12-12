from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001 import candidate_recipe_v001 as recipe


class CandidateRecipeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.old_pin = self.make_receipt("old")
        self.new_pin = self.make_receipt("new")
        self.old = recipe.read_json(Path(self.old_pin["path"]))
        p4 = {
            "slot": {"gameCategory": "co_top", "templateRootName": "new_native_top", "donorRigFrameName": "cf_j_root", "rendererMappings": [
                {"fbxInput": state, "submeshMaterials": [self.material("A", 0), self.material("B", 1)]}
                for state in ("normal", "half")
            ]},
            "fbxInputs": [{"id": state, **self.old["slots"][0][state]["fbx"]} for state in ("normal", "half")],
            "textures": [{"fbxInput": "normal", "importedTextureIndex": i, "assetName": name, "fileName": name + ".png"}
                         for i, name in enumerate(("A", "B"))],
            "expected": {},
            "allowedWarnings": {"02_structure_mesh_textures.sb3.txt": [
                {"exact": "Warning! Mesh M_Body has a non-Identity transformation! s=(X:1 Y:1 Z:1) r=(X:-90.00001 Y:0 Z:0) t=(X:0 Y:0 Z:0)", "count": 4, "reason": "qualified"},
                {"exact": 'Warning! Avatar computed for Transform "template".', "count": 1, "reason": "qualified"}
            ]},
            "candidateAuthority": {"receipt": self.old_pin, "rigCoordinatePolicy": "LEGACY_SOURCE_FBX_V002"},
            "materialContract": {"sourceMap": [{"targetMaterialName": name, "sourceBundle": "source", "sourceBundleSha256": "S",
                "sourceMaterialName": name, "sourceMaterialPathId": i, "semanticMaterialId": name,
                "nonTextureAppearanceFingerprint": "N", "fullAppearanceFingerprint": "F", "textureMode": "SOURCE_EXACT"}
                for i, name in enumerate(("A", "B"))]},
        }
        mapping = self.root / "mapping.tsv"
        mapping.write_text("", encoding="utf-8")
        p5 = {"implantMappingTsv": str(mapping), "implantMappingSha256": recipe.sha256_file(mapping)}
        slot = {"id": "garment", "route": "CLOTHING", "maker": {"category": 105, "mainData": "stale_top"}, "p4JobSeed": self.save(self.root / "p4.json", p4),
                "p5JobSeed": self.save(self.root / "p5.json", p5), "p3Authority": {"receipt": self.old_pin},
                "states": {state: {"fbx": self.old["slots"][0][state]["fbx"]["path"]} for state in ("normal", "half")}}
        self.template = {"slots": [slot, {"id": "unchanged", "pinned": {"anything": 5}}], "paths": {"outputDirectory": "old", "indexPath": "shared.sqlite"}}
        self.load = patch.object(recipe, "load_candidate", side_effect=recipe._pin_json)
        self.row = patch.object(recipe, "candidate_row", side_effect=lambda receipt, slot: next(r for r in receipt["slots"] if r["id"] == slot))
        self.load.start()
        self.row.start()
        self.addCleanup(self.load.stop)
        self.addCleanup(self.row.stop)

    @staticmethod
    def material(name, index):
        return {"submesh": index, "materialName": name, "sourceP3MaterialName": name, "textureAssetName": name, "semanticMaterialId": name}

    @staticmethod
    def save(path, doc):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
        return {"path": str(path), "sha256": recipe.sha256_file(path)}

    def make_receipt(self, label, order=("A", "B"), quad=False, extra_bone=False, changed_material=False):
        folder = self.root / label
        states = {}
        for state in ("normal", "half"):
            root = folder / state
            fbx = root / "fbx" / (state + ".fbx")
            fbx.parent.mkdir(parents=True, exist_ok=True)
            fbx.write_bytes((label + state).encode())
            images = root / "textures"
            images.mkdir(exist_ok=True)
            materials = []
            for index, name in enumerate(order):
                image = images / f"tex_{index:02d}.png"
                image.write_bytes(name.encode())
                materials.append({"material": name, "texture": str(image)})
            identity = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
            skin = {"importedMeshName": "M_Body", "materialSlots": list(order),
                    "submeshPolygonMembership": [{"vertices": [0, 1, 2, 3] if quad else [0, 1, 2]}],
                    "rigRestRows": [{"path": "wrapper/cf_j_root", "matrix": identity}]}
            if extra_bone:
                skin["rigRestRows"].append({"path": "wrapper/cf_j_root/new_auxiliary", "matrix": identity})
            skin_pin = self.save(root / "evidence" / "candidate-skin-authority.json", {"renderers": [skin]})
            self.save(root / "evidence" / "export-record.json", {"export": {"fbx": str(fbx), "settings": {"axisForward": "-Z"}}, "preparation": {"materials": materials}})
            states[state] = {"fbx": {"path": str(fbx), "sha256": recipe.sha256_file(fbx)}, "preparedSkin": skin_pin}
        inventory = {"states": {state: {"garment": {"materials": [{"name": name, "roughness": 0.2 if changed_material else 1.0} for name in order]}} for state in states}}
        inventory_pin = self.save(folder / "inventory.json", inventory)
        return self.save(folder / "receipt.json", {"slots": [{"id": "garment", "makerCategory": 105, "makerSlot": "co_top", **states}],
                         "sourceInventory": inventory_pin, "sourceRigCheck": {"tolerance": 0.001}})

    def make_v2_receipt(self, *, on_off_only=False, reuse_normal=False):
        document = recipe._pin_json(self.new_pin)
        document["schema"] = "kkchara.p35-runtime-candidate-receipt.v2"
        row = document["slots"][0]
        row.update(statePolicy="ON_OFF_ONLY" if on_off_only else "NORMAL_AND_HALF",
                   halfWeightPolicy="REUSE_NORMAL_VERTEX_MAP" if reuse_normal else "EXPLICIT_INDEPENDENT_HALF")
        # Explicit vectors satisfy the V2 positive-weight reader; this small
        # fixture remains an isolated legacy source, not native rig evidence.
        for state in ("normal", "half"):
            skin = recipe._pin_json(row[state]["preparedSkin"])
            skin["renderers"][0].update(vertexCount=1, orderedPaletteFullPaths=["wrapper/cf_j_root"],
                positiveWeightVectors=[[{"paletteIndex": 0, "weight": 1.0}]])
            row[state]["preparedSkin"] = self.save(Path(row[state]["preparedSkin"]["path"]), skin)
        if on_off_only:
            row["half"] = dict(copy.deepcopy(row["normal"]), sourceState="normal", reusedNormal=True,
                               onOffOnly=True, aliasReason="ON_OFF_ONLY_NO_HALF_RUNTIME_STATE")
            row.update(makerCategory=111, makerSlot="co_socks", onOffOnly=True)
            inventory = recipe._pin_json(document["sourceInventory"])
            del inventory["states"]["half"]["garment"]
            document["sourceInventory"] = self.save(self.root / "v2-inventory.json", inventory)
            p4 = recipe._pin_json(self.template["slots"][0]["p4JobSeed"])
            p4["slot"]["gameCategory"] = "co_socks"
            self.template["slots"][0]["maker"]["category"] = 111
            self.template["slots"][0]["p4JobSeed"] = self.save(self.root / "v2-p4.json", p4)
        return self.save(self.root / "v2-receipt.json", document)

    def half_auxiliary_skin_reader(self):
        original_skin = recipe._skin

        def read(row, state):
            skin = original_skin(row, state)
            identity = skin["rigRestRows"][0]["matrix"]
            root, hips, auxiliary = "wrapper/cf_j_root", "wrapper/cf_j_root/hips", "wrapper/cf_j_root/hips/auxiliary"
            skin["rigRestRows"] = [
                {"path": root, "parentPath": "wrapper", "matrix": identity},
                {"path": hips, "parentPath": root, "matrix": identity},
                {"path": auxiliary, "parentPath": hips, "matrix": identity}]
            half_source_weights = state == "half" and not row["half"].get("reusedNormal")
            skin.update(vertexCount=1, orderedPaletteFullPaths=[hips, auxiliary], positiveWeightVectors=[[
                {"paletteIndex": 0, "weight": 0.0 if half_source_weights else 1.0},
                {"paletteIndex": 1, "weight": 1.0 if half_source_weights else 0.0}]])
            return skin

        return read

    def test_only_changed_slot_is_adapted_and_material_order_is_from_new_skin(self):
        pin = self.make_receipt("reordered", order=("B", "A"), quad=True)
        before = copy.deepcopy(self.template)
        result = recipe.adapt_candidate_job(self.template, pin, self.root / "run", ["garment"])
        self.assertEqual(before, self.template)
        self.assertEqual(before["slots"][1], result["slots"][1])
        self.assertEqual('new_native_top', result['slots'][0]['maker']['mainData'])
        self.assertEqual(0, result["slots"][0]["maker"]["extra"]["StateType"])
        self.assertEqual("shared.sqlite", result["paths"]["indexPath"])
        p4 = recipe._pin_json(result["slots"][0]["p4JobSeed"])
        self.assertEqual(["B", "A"], [r["sourceP3MaterialName"] for r in p4["slot"]["rendererMappings"][0]["submeshMaterials"]])
        self.assertEqual([1, 0], [t["importedTextureIndex"] for t in p4["textures"]])
        warnings = {r["exact"]: r["count"] for r in p4["allowedWarnings"]["02_structure_mesh_textures.sb3.txt"]}
        self.assertEqual(2, warnings["Warning! Mesh M_Body is not triangulated. It gets triangulated now."])
        self.assertEqual(2, warnings["Warning! Mesh M_Body is split by material(2)!"])
        output_path = self.root / "run/recipe/auxiliary-runtime-coverage/garment.json"
        self.assertTrue(output_path.is_file())
        coverage = recipe.read_json(output_path)
        self.assertEqual("NOT_CHECKED_RUNTIME_NATIVE_AUTHORITY_REQUIRED", coverage["status"])
        self.assertFalse(coverage["blocking"])

    def test_all_missing_appearance_and_bone_parameters_are_reported_before_write(self):
        pin = self.make_receipt("incompatible", order=("A", "C"), extra_bone=True, changed_material=True)
        with self.assertRaises(recipe.CandidateRecipeError) as caught:
            recipe.adapt_candidate_job(self.template, pin, self.root / "run", ["garment"])
        codes = {r["code"] for r in caught.exception.issues}
        self.assertTrue({"MATERIAL_PARAMETERS_MISSING", "MATERIAL_AUTHORITY_STALE", "RUNTIME_BONE_PARAMETERS_MISSING"} <= codes)
        self.assertFalse((self.root / "run").exists())

    def test_unqualified_import_axis_fails_without_widening_diagnostics(self):
        row = recipe._pin_json(self.new_pin)["slots"][0]
        path = Path(row["normal"]["preparedSkin"]["path"]).with_name("export-record.json")
        record = recipe.read_json(path)
        record["export"]["settings"]["axisForward"] = "X"
        self.save(path, record)
        issues = recipe.collect_recipe_issues(self.template, self.new_pin, ["garment"])
        self.assertIn("IMPORT_PROFILE_CHANGED", [r["code"] for r in issues])

    def test_receipt_pin_mismatch_is_structured(self):
        bad = {**self.new_pin, "sha256": "0" * 64}
        issues = recipe.collect_recipe_issues(self.template, bad, ["garment"])
        self.assertEqual("CANDIDATE_RECEIPT_INVALID", issues[0]["code"])

    def test_existing_recipe_output_is_not_overwritten(self):
        output = self.root / "run"
        recipe.adapt_candidate_job(self.template, self.new_pin, output, ["garment"])
        with self.assertRaises(FileExistsError):
            recipe.adapt_candidate_job(self.template, self.new_pin, output, ["garment"])

    def test_default_missing_native_authority_is_reported_before_recipe_write(self):
        p4 = recipe._pin_json(self.template["slots"][0]["p4JobSeed"])
        p4["candidateAuthority"].pop("rigCoordinatePolicy")
        self.template["slots"][0]["p4JobSeed"] = self.save(self.root / "native-missing.json", p4)
        issues = recipe.collect_recipe_issues(self.template, self.new_pin, ["garment"])
        self.assertIn("NATIVE_RIG_PARAMETERS_REQUIRED", [r["code"] for r in issues])
        self.assertNotIn("RUNTIME_NATIVE_AUTHORITY_REQUIRED", [r["code"] for r in issues])
        self.assertNotIn("RECIPE_INPUT_INVALID", [r["code"] for r in issues])
        self.assertFalse((self.root / "run").exists())

    def test_declared_native_sources_clear_stale_derived_pin_for_current_export(self):
        from fast_pipeline_v001.native_rig_authority_v001 import NATIVE_SOURCE_PIN_FIELDS
        p4 = recipe._pin_json(self.template["slots"][0]["p4JobSeed"])
        p4["candidateAuthority"].pop("rigCoordinatePolicy")
        sources = {field: self.old_pin for field in NATIVE_SOURCE_PIN_FIELDS}
        p4["candidateAuthority"].update(nativeRigSources=sources, nativeRigAuthority={"path": "stale", "sha256": "0" * 64}, skinV002={"stale": True})
        self.template["slots"][0]["p4JobSeed"] = self.save(self.root / "native-sources.json", p4)
        # This test verifies only clearing stale derived pins. Its deliberately
        # tiny receipt stand-ins are not real native rig/path evidence.
        with patch.object(recipe, "_auxiliary_coverage", return_value={
                "schema": recipe.AUXILIARY_COVERAGE_SCHEMA, "status": "NOT_CHECKED_ISOLATED_PIN_HANDOFF_TEST", "issues": []}):
            result = recipe.adapt_candidate_job(self.template, self.new_pin, self.root / "run", ["garment"])
        authority = recipe._pin_json(result["slots"][0]["p4JobSeed"])["candidateAuthority"]
        self.assertEqual(sources, authority["nativeRigSources"])
        self.assertNotIn("nativeRigAuthority", authority)
        self.assertNotIn("skinV002", authority)

    def test_explicit_old_native_receipt_fails_early_when_normal_input_changes(self):
        p4 = recipe._pin_json(self.template["slots"][0]["p4JobSeed"])
        p4["candidateAuthority"].pop("rigCoordinatePolicy")
        p4["candidateAuthority"]["nativeRigAuthority"] = self.save(self.root / "native-receipt.json", {
            "normalFbx": self.old["slots"][0]["normal"]["fbx"],
            "normalPreparedSkin": self.old["slots"][0]["normal"]["preparedSkin"]})
        self.template["slots"][0]["p4JobSeed"] = self.save(self.root / "native-old.json", p4)
        issues = recipe.collect_recipe_issues(self.template, self.new_pin, ["garment"])
        self.assertIn("NATIVE_RIG_AUTHORITY_STALE", [r["code"] for r in issues])

    def test_existing_positive_auxiliary_in_both_old_and_new_skins_blocks_missing_implant(self):
        original_skin = recipe._skin
        auxiliary = "cf_j_root/hips/cf_custom_existing"

        def weighted_skin(row, state):
            value = original_skin(row, state)
            identity = value["rigRestRows"][0]["matrix"]
            value["rigRestRows"] = [
                {"path": "wrapper/cf_j_root", "parentPath": "wrapper", "matrix": identity},
                {"path": "wrapper/cf_j_root/hips", "parentPath": "wrapper/cf_j_root", "matrix": identity},
                {"path": "wrapper/" + auxiliary, "parentPath": "wrapper/cf_j_root/hips", "matrix": identity}]
            value.update(vertexCount=1, orderedPaletteFullPaths=["wrapper/" + auxiliary],
                         positiveWeightVectors=[[{"paletteIndex": 0, "weight": 1.0}]])
            return value

        self.template["slots"][0]["runtime"] = {"rootPolicy": "DYNAMIC_SUBSET_OF_IMPLANTS", "implantCount": 0}
        # Native pin parsing is covered independently. Inject its exact resolved
        # paths here, so this integration fixture does not fabricate a schema.
        with patch.object(recipe, "_native_rig_recipe"), patch.object(recipe, "resolve_runtime_native_paths", return_value={"cf_j_root", "cf_j_root/hips"}), patch.object(recipe, "_skin", side_effect=weighted_skin):
            issues = recipe.collect_recipe_issues(self.template, self.new_pin, ["garment"])
            self.assertIn("AUXILIARY_IMPLANT_PARAMETERS_MISSING", [item["code"] for item in issues])
            self.assertTrue(all(item["slot"] == "garment" for item in issues))
            self.assertFalse(any(item["code"] == "RUNTIME_BONE_PARAMETERS_MISSING" for item in issues))
            with self.assertRaises(recipe.CandidateRecipeError):
                recipe.adapt_candidate_job(self.template, self.new_pin, self.root / "blocked", ["garment"])
        self.assertFalse((self.root / "blocked").exists())

    def test_half_only_existing_auxiliary_is_included_by_recipe_gate(self):
        captured = []

        def verifier(**kwargs):
            captured.append(kwargs)
            return {"schema": recipe.AUXILIARY_COVERAGE_SCHEMA, "status": "FAIL", "issues": [
                {"code": "AUXILIARY_IMPLANT_PARAMETERS_MISSING", "field": "positiveWeightPaths", "detail": "half-only existing bone"}]}

        with patch.object(recipe, "_native_rig_recipe"), patch.object(recipe, "resolve_runtime_native_paths", return_value={"cf_j_root"}), patch.object(recipe, "validate_auxiliary_runtime_coverage", side_effect=verifier):
            issues = recipe.collect_recipe_issues(self.template, self.new_pin, ["garment"])
        self.assertEqual({"normal", "half"}, set(captured[0]["skins"]))
        self.assertIn("AUXILIARY_IMPLANT_PARAMETERS_MISSING", [item["code"] for item in issues])

    def test_v2_on_off_alias_uses_normal_inventory_and_only_normal_runtime_weights(self):
        pin = self.make_v2_receipt(on_off_only=True)
        plans, issues = recipe._plan(self.template, pin, ["garment"])
        self.assertEqual([], issues)
        self.assertEqual(["normal"], plans[0]["runtimeWeightStates"])
        self.assertEqual({"normal", "half"}, set(plans[0]["inputStates"].values()))
        inventory = recipe._pin_json(recipe._pin_json(pin)["sourceInventory"])
        self.assertNotIn("garment", inventory["states"]["half"])
        adapted = recipe.adapt_candidate_job(self.template, pin, self.root / "on-off-run", ["garment"])
        self.assertEqual(1, adapted["slots"][0]["maker"]["extra"]["StateType"])

    def test_v2_normal_reuse_excludes_old_half_auxiliary_and_zero_palette_weights(self):
        pin = self.make_v2_receipt(reuse_normal=True)
        self.template["slots"][0]["runtime"] = {"rootPolicy": "DYNAMIC_SUBSET_OF_IMPLANTS", "implantCount": 0}
        with patch.object(recipe, "_native_rig_recipe"), patch.object(recipe, "resolve_runtime_native_paths",
                return_value={"cf_j_root", "cf_j_root/hips"}), patch.object(recipe, "_skin",
                side_effect=self.half_auxiliary_skin_reader()), patch.object(recipe, "_safe_native_pruned_paths", return_value=set()) as pruning:
            plans, issues = recipe._plan(self.template, pin, ["garment"])
        self.assertEqual([], issues)
        self.assertEqual(["normal"], plans[0]["runtimeWeightStates"])
        coverage = plans[0]["auxiliaryCoverage"]
        self.assertEqual("PASS", coverage["status"])
        self.assertEqual([], coverage["auxiliaryWeightedPaths"])
        self.assertEqual({"normal"}, set(coverage["weightEvidence"]))
        self.assertEqual({"cf_j_root/hips"}, pruning.call_args.args[4])

    def test_v2_independent_half_still_requires_half_auxiliary_coverage(self):
        pin = self.make_v2_receipt()
        self.template["slots"][0]["runtime"] = {"rootPolicy": "DYNAMIC_SUBSET_OF_IMPLANTS", "implantCount": 0}
        with patch.object(recipe, "_native_rig_recipe"), patch.object(recipe, "resolve_runtime_native_paths",
                return_value={"cf_j_root", "cf_j_root/hips"}), patch.object(recipe, "_skin",
                side_effect=self.half_auxiliary_skin_reader()):
            plans, issues = recipe._plan(self.template, pin, ["garment"])
        self.assertEqual(["normal", "half"], plans[0]["runtimeWeightStates"])
        self.assertIn("AUXILIARY_IMPLANT_PARAMETERS_MISSING", [item["code"] for item in issues])

    def test_v2_reuse_still_checks_half_material_and_export_profile(self):
        pin = self.make_v2_receipt(reuse_normal=True)
        document = recipe._pin_json(pin)
        inventory = recipe._pin_json(document["sourceInventory"])
        inventory["states"]["half"]["garment"]["materials"][0]["roughness"] = 0.4
        document["sourceInventory"] = self.save(self.root / "changed-half-inventory.json", inventory)
        pin = self.save(self.root / "changed-half-receipt.json", document)
        path = Path(document["slots"][0]["half"]["preparedSkin"]["path"]).with_name("export-record.json")
        exported = recipe.read_json(path)
        exported["export"]["settings"]["axisForward"] = "X"
        self.save(path, exported)
        issues = recipe.collect_recipe_issues(self.template, pin, ["garment"])
        self.assertIn("MATERIAL_AUTHORITY_STALE", [item["code"] for item in issues])
        self.assertIn("IMPORT_PROFILE_CHANGED", [item["code"] for item in issues])

    def test_v2_p4_policy_mismatch_is_rejected_before_recipe_write(self):
        pin = self.make_v2_receipt(reuse_normal=True)
        p4 = recipe._pin_json(self.template["slots"][0]["p4JobSeed"])
        p4["candidateAuthority"]["halfWeightPolicy"] = "EXPLICIT_INDEPENDENT_HALF"
        self.template["slots"][0]["p4JobSeed"] = self.save(self.root / "wrong-half-policy.json", p4)
        issues = recipe.collect_recipe_issues(self.template, pin, ["garment"])
        self.assertTrue(any("P4 proved vertex mapping" in item["detail"] for item in issues))
        self.assertFalse((self.root / "run").exists())

    def test_v2_on_off_cannot_use_half_runtime_category_or_implicit_inventory_alias(self):
        pin = self.make_v2_receipt(on_off_only=True)
        document = recipe._pin_json(pin)
        document["slots"][0]["half"].pop("sourceState")
        pin = self.save(self.root / "implicit-alias.json", document)
        issues = recipe.collect_recipe_issues(self.template, pin, ["garment"])
        self.assertTrue(any("explicit exact normal source alias" in item["detail"] for item in issues))
        p4 = recipe._pin_json(self.template["slots"][0]["p4JobSeed"])
        p4["slot"]["gameCategory"] = "co_top"
        self.template["slots"][0]["p4JobSeed"] = self.save(self.root / "wrong-state-category.json", p4)
        issues = recipe.collect_recipe_issues(self.template, pin, ["garment"])
        self.assertTrue(any("cannot create a runtime half renderer" in item["detail"] for item in issues))

    def test_v2_normal_reuse_does_not_relax_runtime_rest_or_bone_migration(self):
        self.new_pin = self.make_receipt("changed-rig-v2", extra_bone=True)
        pin = self.make_v2_receipt(reuse_normal=True)
        document = recipe._pin_json(pin)
        row = document["slots"][0]
        skin = recipe._pin_json(row["normal"]["preparedSkin"])
        skin["renderers"][0]["rigRestRows"][0]["matrix"][0][0] = 0.9
        row["normal"]["preparedSkin"] = self.save(Path(row["normal"]["preparedSkin"]["path"]), skin)
        pin = self.save(self.root / "changed-rest-v2.json", document)
        issues = recipe.collect_recipe_issues(self.template, pin, ["garment"])
        self.assertTrue({"RUNTIME_BONE_PARAMETERS_MISSING", "RUNTIME_REST_PROFILE_CHANGED"}
                        <= {item["code"] for item in issues})

    def test_v2_complete_source_closure_proof_is_recorded_but_missing_p5_root_still_blocks(self):
        pin = self.make_v2_receipt(reuse_normal=True)
        old_document, new_document = recipe._pin_json(self.old_pin), recipe._pin_json(pin)
        identity = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
        paths = ["wrapper", "wrapper/cf_j_root", "wrapper/cf_j_root/old_auxiliary"]
        full_rows = [{"path": p, "parentPath": p.rpartition("/")[0], "matrix": identity} for p in paths]
        for document, old in ((old_document, True), (new_document, False)):
            row = document["slots"][0]
            for state in ("normal", "half"):
                skin = recipe._pin_json(row[state]["preparedSkin"])
                skin["renderers"][0]["rigRestRows"] = copy.deepcopy(full_rows[1:] if old else full_rows[1:2])
                row[state]["preparedSkin"] = self.save(Path(row[state]["preparedSkin"]["path"]), skin)
            inventory = recipe._pin_json(document["sourceInventory"])
            inventory["schema"] = "kkchara.p35-candidate-source-inventory.v1" if old else "kkchara.p35-candidate-source-inventory.v2"
            inventory["states"]["normal"]["garment"]["renderers"] = [{"rigRestRows": full_rows,
                "fingerprintAlgorithms": {"rigRestFingerprint": "KKCHARA_RIG_REST_FULL_PATH_PARENT_RELATIVE_F32_V004_SHA256"}}]
            document["sourceInventory"] = self.save(self.root / ("closure-old-inventory.json" if old else "closure-new-inventory.json"), inventory)
        old_pin = self.save(self.root / "closure-old-receipt.json", old_document)
        pin = self.save(self.root / "closure-new-receipt.json", new_document)
        self.template["slots"][0]["p3Authority"]["receipt"] = old_pin
        adapted = recipe.adapt_candidate_job(self.template, pin, self.root / "closure-run", ["garment"])
        evidence = recipe.read_json(self.root / "closure-run/recipe/source-rig-closure-change/garment.json")
        self.assertEqual("PASS_SAME_COMPLETE_SOURCE_RIG_EXPORT_CLOSURE_CHANGE", evidence["status"])
        self.assertEqual(["cf_j_root/old_auxiliary"], evidence["removedExportPaths"])
        self.assertFalse(evidence["runtimeDependencyChecksWaived"])
        self.assertEqual(pin, adapted["slots"][0]["p3Authority"]["receipt"])
        mapping = self.root / "stale-implant.tsv"
        mapping.write_text(".\tcf_j_root/old_auxiliary\tcf_j_root\n", encoding="utf-8")
        p5 = {"implantMappingTsv": str(mapping), "implantMappingSha256": recipe.sha256_file(mapping)}
        self.template["slots"][0]["p5JobSeed"] = self.save(self.root / "stale-p5.json", p5)
        plans, issues = recipe._plan(self.template, pin, ["garment"])
        self.assertEqual("PASS_SAME_COMPLETE_SOURCE_RIG_EXPORT_CLOSURE_CHANGE", plans[0]["sourceRigClosureChange"]["status"])
        self.assertIn("IMPLANT_PATH_MISSING", [item["code"] for item in issues])


class SourceRigClosureProofTests(unittest.TestCase):
    def setUp(self):
        self.root = "cf_j_root"
        self.receipt = {"schema": "kkchara.p35-runtime-candidate-receipt.v2"}
        paths = ["wrapper", "wrapper/cf_j_root", "wrapper/cf_j_root/hips",
                 "wrapper/cf_j_root/hips/old_aux", "wrapper/cf_j_root/hips/new_aux"]
        self.rows = [{"path": path, "parentPath": path.rpartition("/")[0],
                      "matrix": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]} for path in paths]
        renderer = {"rigRestRows": self.rows, "fingerprintAlgorithms": {
            "rigRestFingerprint": "KKCHARA_RIG_REST_FULL_PATH_PARENT_RELATIVE_F32_V004_SHA256"}}
        self.old_inventory = {"schema": "kkchara.p35-candidate-source-inventory.v1",
                              "states": {"normal": {"garment": {"renderers": [copy.deepcopy(renderer)]}}}}
        self.new_inventory = copy.deepcopy(self.old_inventory)
        self.new_inventory["schema"] = "kkchara.p35-candidate-source-inventory.v2"
        self.new_inventory["states"]["normal"]["garment"]["renderers"].append(copy.deepcopy(renderer))
        self.old_rig = {recipe._rooted(r["path"], self.root): copy.deepcopy(r) for r in self.rows[1:4]}
        self.rig = {recipe._rooted(r["path"], self.root): copy.deepcopy(r) for r in self.rows[1:3] + self.rows[4:]}

    def evaluate(self):
        return recipe._source_rig_closure_change(self.receipt, self.old_inventory, self.new_inventory,
                                                "garment", self.old_rig, self.rig, self.root, 0.001)

    def test_same_complete_rig_allows_auxiliary_closure_additions_and_removals(self):
        before = copy.deepcopy((self.old_inventory, self.new_inventory, self.old_rig, self.rig))
        proof = self.evaluate()
        self.assertEqual("PASS_SAME_COMPLETE_SOURCE_RIG_EXPORT_CLOSURE_CHANGE", proof["status"])
        self.assertEqual(["cf_j_root/hips/new_aux"], proof["addedExportPaths"])
        self.assertEqual(["cf_j_root/hips/old_aux"], proof["removedExportPaths"])
        self.assertEqual(5, proof["completeSourceBoneCount"])
        self.assertEqual(2, proof["newSourceRendererCount"])
        self.assertEqual(0, proof["sourceRestMaxDelta"])
        self.assertEqual(before, (self.old_inventory, self.new_inventory, self.old_rig, self.rig))

    def test_v1_does_not_get_the_v2_closure_permission(self):
        self.receipt["schema"] = "kkchara.p35-runtime-candidate-receipt.v1"
        self.assertIsNone(self.evaluate())

    def test_missing_complete_source_inventory_cannot_be_replaced_by_palette_names(self):
        del self.new_inventory["states"]["normal"]["garment"]["renderers"]
        self.assertEqual("NOT_PROVEN", self.evaluate()["status"])

    def test_missing_source_capture_abi_rejects_unqualified_rows(self):
        del self.new_inventory["states"]["normal"]["garment"]["renderers"][0]["fingerprintAlgorithms"]
        self.assertEqual("NOT_PROVEN", self.evaluate()["status"])

    def test_source_path_parent_matrix_nan_and_secondary_renderer_mismatch_reject(self):
        original = copy.deepcopy(self.new_inventory)
        for kind in ("path", "parent", "matrix", "nan", "duplicate", "secondary"):
            with self.subTest(kind=kind):
                self.new_inventory = copy.deepcopy(original)
                renderers = self.new_inventory["states"]["normal"]["garment"]["renderers"]
                rows = renderers[1 if kind == "secondary" else 0]["rigRestRows"]
                if kind == "path":
                    rows.pop()
                elif kind == "parent":
                    rows[-1]["parentPath"] = "wrapper/cf_j_root"
                elif kind == "duplicate":
                    rows.append(copy.deepcopy(rows[-1]))
                else:
                    rows[-1]["matrix"][0][0] = float("nan") if kind == "nan" else 1.1
                self.assertEqual("NOT_PROVEN", self.evaluate()["status"])

    def test_export_outside_source_or_export_rest_difference_is_not_covered(self):
        key = "cf_j_root/hips/new_aux"
        self.rig[key]["matrix"][0][0] = 1.1
        self.assertEqual("NOT_PROVEN", self.evaluate()["status"])
        self.rig[key]["matrix"][0][0] = 1
        row = self.rig.pop(key)
        row["path"] = "wrapper/cf_j_root/hips/cf_fake_native"
        self.rig["cf_j_root/hips/cf_fake_native"] = row
        self.assertEqual("NOT_PROVEN", self.evaluate()["status"])

    def test_finite_matrix_delta_inside_declared_tolerance_is_accepted(self):
        self.rig["cf_j_root/hips/new_aux"]["matrix"][0][0] += 0.0005
        self.assertEqual("PASS_SAME_COMPLETE_SOURCE_RIG_EXPORT_CLOSURE_CHANGE", self.evaluate()["status"])


class ExistingCandidateRecipeTests(unittest.TestCase):
    def test_latest_six_slot_template_has_no_new_auxiliary_gate_rejection(self):
        path = TOOL_ROOT / "qualification/runtime/ema-intake-v001/socks-physical-fusion-v001/pipeline-template-v002.json"
        if not path.is_file():
            self.skipTest("local six-slot template unavailable")
        document = recipe.read_json(path)
        summaries = []
        for slot in document["slots"]:
            plans, issues = recipe._plan(document, slot["p3Authority"]["receipt"], [slot["id"]])
            self.assertEqual(1, len(plans), issues)
            coverage = plans[0]["auxiliaryCoverage"]
            self.assertEqual("PASS", coverage["status"], coverage["issues"])
            self.assertEqual([], coverage["issues"])
            self.assertEqual({"normal", "half"}, set(coverage["weightEvidence"]))
            summaries.append({"slot": slot["id"], "status": coverage["status"],
                              "positiveBones": len(coverage["weightedPaths"]),
                              "auxiliaryBones": len(coverage["auxiliaryWeightedPaths"]),
                              "independentRoots": len(coverage["validImplantRoots"]),
                              "otherIssueCodes": sorted({i["code"] for i in issues})})
        print("LATEST_SIX_SLOT_AUXILIARY_COVERAGE=" + json.dumps(summaries, ensure_ascii=False))

    def test_old_implicit_six_slot_fixture_requires_explicit_native_parameters(self):
        path = TOOL_ROOT / "qualification/runtime/ema-candidate-v002/runtime-test-build-v004/pipeline-job.json"
        if not path.is_file():
            self.skipTest("local qualified integration fixture unavailable")
        document = recipe.read_json(path)
        pin = document["slots"][0]["p3Authority"]["receipt"]
        issues = recipe.collect_recipe_issues(document, pin, [row["id"] for row in document["slots"]])
        self.assertEqual({"NATIVE_RIG_PARAMETERS_REQUIRED"}, {r["code"] for r in issues})

    def test_real_top_recipe_passes_existing_p4_script_generation(self):
        path = TOOL_ROOT / "qualification/runtime/ema-candidate-v002/runtime-test-build-v004/pipeline-job.json"
        if not path.is_file():
            self.skipTest("local qualified integration fixture unavailable")
        from fast_pipeline_v001.runtime_candidate_p4_v002 import make_scripts
        document = recipe.read_json(path)
        pin = document["slots"][0]["p3Authority"]["receipt"]
        original_read = recipe._pin_json

        def explicit_legacy(pin):
            value = original_read(pin)
            if "candidateAuthority" in value:
                value["candidateAuthority"]["rigCoordinatePolicy"] = "LEGACY_SOURCE_FBX_V002"
            return value

        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(recipe, "_pin_json", side_effect=explicit_legacy):
                adapted = recipe.adapt_candidate_job(document, pin, Path(temporary), ["top"])
            slot = next(r for r in adapted["slots"] if r["id"] == "top")
            scripts = make_scripts(recipe._pin_json(slot["p4JobSeed"]))
            self.assertIn("08_one_fresh_reopen_audit.sb3.txt", scripts)
            self.assertIn("RepairZeroLengthNormalsV001", scripts["06_fresh_reopen_normals.sb3.txt"])


if __name__ == "__main__":
    unittest.main()
