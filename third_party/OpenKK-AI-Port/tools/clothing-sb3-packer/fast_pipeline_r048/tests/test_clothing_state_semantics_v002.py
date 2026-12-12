from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fast_pipeline_v001 import clothing_state_semantics_v002 as states
from fast_pipeline_v001.util import sha256_file


class ClothingStateSemanticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bundle = Path(self.tmp.name) / "native.unity3d"
        self.bundle.write_bytes(b"native state template")
        self.a = "cf_o_root/top/n_top_a"
        self.b = "cf_o_root/top/n_top_b"
        self.native = {"rootName": "native_top", "nodePaths": [self.a, self.b],
            "chaClothesComponentPathId": 7,
            "renderers": [{"path": self.a + "/renderer_a", "pathId": 11, "materials": ["shared_native"]},
                          {"path": self.b + "/renderer_b", "pathId": 22, "materials": ["shared_native"]}],
            "materialGroups": {"rendNormal01": [11, 22], "rendNormal02": []}}
        self.doc = {"donorBundle": str(self.bundle), "sha256": {"donorBundle": sha256_file(self.bundle)},
            "candidateAuthority": {"receipt": {"path": "frozen.json", "sha256": "A" * 64}},
            "slot": {"gameCategory": "co_top", "templateRootName": "native_top", "rigFbxInput": "normal",
                     "rendererMappings": [{"fbxInput": "normal", "stateField": "rendNormal01",
                         "targetRendererName": "source_normal", "targetFramePath": self.a + "/renderer_a"},
                         {"fbxInput": "half", "stateField": "rendNormal02", "targetRendererName": "source_half",
                          "targetFramePath": "cf_o_root/top/ema_half/renderer_a"}]}}
        patcher = mock.patch.object(states, "_inspect_native_template", side_effect=lambda *args: copy.deepcopy(self.native))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_native_both_states_use_first_material_group_and_existing_branches(self):
        before = copy.deepcopy(self.doc)
        result = states.normalize_state_semantics(self.doc)
        normal, half = result["slot"]["rendererMappings"]
        self.assertEqual(normal["stateKind"], "normal")
        self.assertEqual(half["stateKind"], "half")
        self.assertEqual(half["targetFramePath"], self.b + "/renderer_b")
        self.assertEqual([normal["materialGroup"], half["materialGroup"]], ["rendNormal01", "rendNormal01"])
        self.assertEqual(half["stateField"], "rendNormal01")
        proof = result["candidateAuthority"]["stateSemantics"]
        self.assertFalse(proof["materialGroupControlsVisibilityState"])
        self.assertEqual(proof["createdStateContainers"], [])
        self.assertEqual(before, self.doc)

    def test_explicit_onoff_keeps_one_native_host_and_removes_all_donor_payloads(self):
        self.doc['candidateAuthority']['statePolicy'] = 'ON_OFF_ONLY'
        self.doc['slot']['rendererMappings'] = self.doc['slot']['rendererMappings'][:1]
        result = states.normalize_state_semantics(self.doc)
        proof = result['candidateAuthority']['stateSemantics']
        self.assertEqual(proof['supportedStateKinds'], ['normal'])
        self.assertEqual(proof['runtimeStateType'], 1)
        self.assertEqual(proof['supportedGameStates'], [0, 3])
        self.assertEqual(result['slot']['donorRendererNames'], ['renderer_a', 'renderer_b'])
        self.assertEqual(len(result['slot']['rendererMappings']), 1)

    def test_missing_half_without_explicit_onoff_still_fails(self):
        self.doc['slot']['rendererMappings'] = self.doc['slot']['rendererMappings'][:1]
        with self.assertRaisesRegex(states.ClothingStateSemanticsError, 'CANDIDATE_STATE_PAIR_REQUIRED'):
            states.normalize_state_semantics(self.doc)

    def test_unknown_state_policy_fails(self):
        self.doc['candidateAuthority']['statePolicy'] = 'SKIP_ALL'
        with self.assertRaisesRegex(states.ClothingStateSemanticsError, 'UNSUPPORTED_CANDIDATE_STATE_POLICY'):
            states.normalize_state_semantics(self.doc)

    def test_explicit_second_material_group_does_not_reclassify_normal_as_half(self):
        self.doc["slot"]["rendererMappings"][0]["materialGroup"] = "rendNormal02"
        normal = states.normalize_state_semantics(self.doc)["slot"]["rendererMappings"][0]
        self.assertEqual(normal["stateKind"], "normal")
        self.assertEqual(normal["materialGroup"], "rendNormal02")
        self.assertEqual(normal["targetFramePath"], self.a + "/renderer_a")

    def test_explicit_state_kind_supports_nonstandard_fbx_ids(self):
        for index, kind in enumerate(("normal", "half")):
            self.doc["slot"]["rendererMappings"][index].update(stateKind=kind, fbxInput="input_" + kind)
        result = states.normalize_state_semantics(self.doc)
        self.assertEqual(result["slot"]["rendererMappings"][1]["stateKind"], "half")

    def test_legacy_state_field_alone_cannot_determine_visibility_state(self):
        self.doc["slot"]["rendererMappings"][1]["fbxInput"] = "unknown_input"
        with self.assertRaisesRegex(states.ClothingStateSemanticsError, "CANDIDATE_STATE_KIND_REQUIRED"):
            states.normalize_state_semantics(self.doc)

    def test_missing_half_branch_fails_without_inventing_container(self):
        self.native["nodePaths"].remove(self.b)
        with self.assertRaisesRegex(states.ClothingStateSemanticsError, "requires one existing 'n_top_b'"):
            states.normalize_state_semantics(self.doc)

    def test_category_is_not_silently_treated_as_top(self):
        self.doc["slot"]["gameCategory"] = "co_unknown"
        with self.assertRaisesRegex(states.ClothingStateSemanticsError, "UNSUPPORTED_CLOTHING_STATE_CATEGORY.*co_unknown"):
            states.normalize_state_semantics(self.doc)

    def test_public_policy_needs_no_template_probe(self):
        for category in ("co_top", "clothes_top", "co_bot", "co_bra", "co_shorts"):
            with self.subTest(category=category):
                self.assertEqual(states.native_state_policy(category), {
                    "runtimeStateType": 0, "supportedStateKinds": ["normal", "half"],
                    "supportedGameStates": [0, 1, 3]})
        for category in ("co_gloves", "co_socks", "co_shoes"):
            with self.subTest(category=category):
                self.assertEqual(states.native_state_policy(category), {
                    "runtimeStateType": 1, "supportedStateKinds": ["normal"],
                    "supportedGameStates": [0, 3]})
        states._inspect_native_template.assert_not_called()
        with self.assertRaisesRegex(states.ClothingStateSemanticsError, "UNSUPPORTED_CLOTHING_STATE_CATEGORY"):
            states.native_state_policy("co_unknown")

    def test_bra_native_fixture_preserves_top_branches_and_shared_material_group(self):
        # Read-only p_o_bra_01 donor inspection: both visibility states belong
        # to rendNormal01. This fixture proves normalization, not game behavior.
        self.a = "cf_o_root/clothes_00/under/bra/bra01/n_top_a"
        self.b = "cf_o_root/clothes_00/under/bra/bra01/n_top_b"
        self.doc["slot"].update(gameCategory="co_bra", templateRootName="p_o_bra_01")
        self.native.update(rootName="p_o_bra_01", nodePaths=[self.a, self.b],
            renderers=[{"path": self.a + "/o_bra_a", "pathId": 11, "materials": ["cf_m_bra_01"]},
                       {"path": self.b + "/o_bra_b", "pathId": 22, "materials": ["cf_m_bra_01"]}])
        before = copy.deepcopy(self.doc)
        result = states.normalize_state_semantics(self.doc)
        normal, half = result["slot"]["rendererMappings"]
        self.assertEqual([normal["targetFramePath"], half["targetFramePath"]],
                         [self.a + "/o_bra_a", self.b + "/o_bra_b"])
        self.assertEqual([normal["stateKind"], half["stateKind"]], ["normal", "half"])
        self.assertEqual([normal["stateField"], half["stateField"]], ["rendNormal01", "rendNormal01"])
        self.assertEqual([normal["materialGroup"], half["materialGroup"]], ["rendNormal01", "rendNormal01"])
        self.assertEqual(result["slot"]["donorRendererNames"], ["o_bra_a", "o_bra_b"])
        self.assertEqual(result["expected"]["rendererCount"], 2)
        proof = result["candidateAuthority"]["stateSemantics"]
        self.assertEqual(proof["stateBranches"], {"normal": self.a, "half": self.b})
        self.assertEqual(proof["nativeMaterialGroups"], {"rendNormal01": [11, 22], "rendNormal02": []})
        self.assertEqual(proof["runtimeStateType"], 0)
        self.assertEqual(proof["supportedGameStates"], [0, 1, 3])
        self.assertEqual(proof["omittedStates"], [])
        self.assertEqual(proof["createdStateContainers"], [])
        self.assertFalse(proof["materialGroupControlsVisibilityState"])
        self.assertEqual(before, self.doc)

    def set_bottom_template(self, category):
        self.doc["slot"]["gameCategory"] = category
        self.a = "cf_o_root/bottoms/n_bot_a"
        self.b = "cf_o_root/bottoms/n_bot_b"
        self.native["nodePaths"] = [self.a, self.b]
        for renderer, branch in zip(self.native["renderers"], (self.a, self.b)):
            renderer["path"] = branch + "/" + renderer["path"].rsplit("/", 1)[-1]

    def test_bottom_uses_its_actual_n_bot_branches(self):
        self.set_bottom_template("co_bot")
        result = states.normalize_state_semantics(self.doc)
        proof = result["candidateAuthority"]["stateSemantics"]
        self.assertEqual(proof["stateBranches"], {"normal": self.a, "half": self.b})
        self.assertEqual(proof["runtimeStateType"], 0)
        self.assertEqual(proof["requiredStates"], ["normal", "half"])
        self.assertEqual(proof["omittedStates"], [])

    def test_shorts_excludes_second_half_and_removes_all_donor_payloads(self):
        self.set_bottom_template("co_shorts")
        c = "cf_o_root/bottoms/n_bot_c"
        self.native["nodePaths"].append(c)
        self.native["renderers"].append({"path": c + "/renderer_c", "pathId": 33,
                                         "materials": ["shared_native"]})
        self.native["materialGroups"]["rendNormal01"].append(33)
        result = states.normalize_state_semantics(self.doc)
        proof = result["candidateAuthority"]["stateSemantics"]
        self.assertEqual(proof["runtimeStateType"], 0)
        self.assertEqual(proof["supportedGameStates"], [0, 1, 3])
        self.assertEqual(proof["supportedStateKinds"], ["normal", "half"])
        self.assertEqual(result["slot"]["donorRendererNames"], ["renderer_a", "renderer_b", "renderer_c"])
        self.assertEqual(result["expected"]["templateRendererCount"], 3)
        self.assertEqual(result["expected"]["rendererCount"], 2)
        self.assertEqual(proof["omittedStates"][0]["stateKind"], "half2")
        self.assertEqual(proof["omittedStates"][0]["gameState"], 2)
        self.assertEqual(proof["omittedStates"][0]["branchPath"], c)
        self.assertEqual(proof["createdStateContainers"], [])

    def set_normal_only_template(self, category):
        self.doc["slot"]["gameCategory"] = category
        self.native["renderers"] = self.native["renderers"][:1]
        self.native["materialGroups"]["rendNormal01"] = [11]
        # Root-controlled categories need no n_top/n_bot/ema_half container.
        self.native["nodePaths"] = ["", "cf_o_root", "cf_o_root/item"]
        self.native["renderers"][0]["path"] = "cf_o_root/item/native_renderer"

    def test_root_controlled_categories_omit_half_without_fake_container(self):
        for category in ("co_gloves", "co_socks", "co_shoes"):
            with self.subTest(category=category):
                self.set_normal_only_template(category)
                result = states.normalize_state_semantics(self.doc)
                proof = result["candidateAuthority"]["stateSemantics"]
                self.assertEqual(proof["runtimeStateType"], 1)
                self.assertEqual(proof["supportedStateKinds"], ["normal"])
                self.assertEqual(proof["requiredStates"], ["normal"])
                self.assertEqual(proof["stateBranches"], {"normal": ""})
                self.assertEqual(proof["visibilityMode"], "PREFAB_ROOT_GAME_STATE_ZERO")
                self.assertEqual(proof["omittedStates"][0]["stateKind"], "half")
                self.assertEqual(proof["createdStateContainers"], [])
                mapping, = result["slot"]["rendererMappings"]
                self.assertEqual(mapping["targetFramePath"], "cf_o_root/item/native_renderer")
                self.assertEqual(mapping["stateKind"], "normal")
                self.assertEqual(mapping["materialGroup"], "rendNormal01")

    def test_normal_only_filters_unused_fbx_texture_materials_and_expected(self):
        self.set_normal_only_template("co_socks")
        self.doc["fbxInputs"] = [{"id": name} for name in ("normal", "half", "textures")]
        for index, state in enumerate(("normal", "half")):
            self.doc["slot"]["rendererMappings"][index]["submeshMaterials"] = [
                {"submesh": 0, "materialName": state + "_mat", "textureAssetName": state + "_tex"}]
        self.doc["textures"] = [{"assetName": "normal_tex", "fbxInput": "textures"},
                                {"assetName": "half_tex", "fbxInput": "half"}]
        self.doc["materialContract"] = {"sourceMap": [
            {"targetMaterialName": "normal_mat"}, {"targetMaterialName": "half_mat"}]}
        self.doc["expected"] = {"rendererCount": 2, "totalSubmeshCount": 2,
                                "templateRendererCount": 7, "unrelated": "preserved"}
        before = copy.deepcopy(self.doc)
        result = states.normalize_state_semantics(self.doc)
        self.assertEqual([row["id"] for row in result["fbxInputs"]], ["normal", "textures"])
        self.assertEqual(result["candidateAuthority"]["stateSemantics"]["omittedFbxInputs"], ["half"])
        self.assertEqual(result["textures"], [{"assetName": "normal_tex", "fbxInput": "textures"}])
        self.assertEqual(result["materialContract"]["sourceMap"], [{"targetMaterialName": "normal_mat"}])
        self.assertEqual(result["expected"], {"rendererCount": 1, "totalSubmeshCount": 1,
                                             "templateRendererCount": 1, "unrelated": "preserved"})
        self.assertEqual(before, self.doc)

    def test_normal_only_still_requires_normal_input(self):
        self.set_normal_only_template("co_gloves")
        self.doc["slot"]["rendererMappings"] = self.doc["slot"]["rendererMappings"][1:]
        with self.assertRaisesRegex(states.ClothingStateSemanticsError, "CANDIDATE_STATE_PAIR_REQUIRED"):
            states.normalize_state_semantics(self.doc)

    def test_duplicate_donor_renderer_names_cannot_drive_legacy_removal(self):
        self.native["renderers"][1]["path"] = self.b + "/renderer_a"
        with self.assertRaisesRegex(states.ClothingStateSemanticsError, "DONOR_RENDERER_NAMES_AMBIGUOUS"):
            states.normalize_state_semantics(self.doc)

    def test_ambiguous_native_material_membership_needs_explicit_group(self):
        self.native["materialGroups"]["rendNormal02"] = [22]
        with self.assertRaisesRegex(states.ClothingStateSemanticsError, "NATIVE_MATERIAL_GROUP_AMBIGUOUS"):
            states.normalize_state_semantics(self.doc)

    def test_multiple_native_half_renderers_need_exact_selection(self):
        self.native["renderers"].append({"path": self.b + "/extra", "pathId": 33, "materials": ["extra"]})
        with self.assertRaisesRegex(states.ClothingStateSemanticsError, "STATE_TEMPLATE_RENDERER_AMBIGUOUS"):
            states.normalize_state_semantics(self.doc)
        self.doc["slot"]["rendererMappings"][1]["nativeRendererPath"] = self.b + "/renderer_b"
        result = states.normalize_state_semantics(self.doc)
        self.assertEqual(result["slot"]["rendererMappings"][1]["targetFramePath"], self.b + "/renderer_b")

    def test_changed_donor_is_rejected_before_reader(self):
        self.bundle.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Pinned native state template"):
            states.normalize_state_semantics(self.doc)
        states._inspect_native_template.assert_not_called()


if __name__ == "__main__":
    unittest.main()
