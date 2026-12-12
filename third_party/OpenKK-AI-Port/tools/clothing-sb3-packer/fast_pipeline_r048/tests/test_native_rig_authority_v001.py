import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fast_pipeline_v001.native_rig_authority_v001 import (
    SCHEMA, STATUS, _derive_inputs, _tsv, derive_native_rows, validate_native_rig_authority,
    native_rig_parameters, MAKER_CLOTHING_CATEGORIES,
)
from fast_pipeline_v001.util import sha256_file


def matrix(scale=1.0, xyz=(0, 0, 0)):
    return [[scale, 0, 0, xyz[0]], [0, scale, 0, xyz[1]], [0, 0, scale, xyz[2]], [0, 0, 0, 1]]


def flat(m):
    return [v for row in m for v in row]


def pin(path):
    return {"path": str(path), "sha256": sha256_file(path)}


class NativeRigAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.path = "chaF_001/BodyTop/p_cf_body_bone/cf_j_root/cf_n_height/cf_j_hips"
        self.relative = "cf_j_root/cf_n_height/cf_j_hips"
        self.capture = {"schema": "kkchara.native-body-snapshot.v1", "poseMode": "t-pose",
            "coordinateSpace": "Unity/ChaControl-root-local; o_body_a raw bind vertices are already in body bind/root space",
            "bones": [{"name": "cf_j_hips", "path": self.path, "parentPath": self.path.rsplit("/", 1)[0],
                       "currentRootMatrix": flat(matrix(.888, (0, 1.776, 0))), "localMatrix": flat(matrix(1, (0, 2, 0)))}]}
        self.p2 = {"nativeBones": {"cf_j_hips": {"path": self.path, "matrix": matrix(1, (0, 0, 1.776))}}}
        self.skin = {"orderedPaletteFullPaths": ["p_cf_body_00/" + self.relative], "rigRestRows": [
            {"path": "p_cf_body_00", "parentPath": "", "matrix": matrix()},
            {"path": "p_cf_body_00/cf_j_root", "parentPath": "p_cf_body_00", "matrix": matrix()},
            {"path": "p_cf_body_00/cf_j_root/cf_n_height", "parentPath": "p_cf_body_00/cf_j_root", "matrix": matrix()},
            {"path": "p_cf_body_00/" + self.relative, "parentPath": "p_cf_body_00/cf_j_root/cf_n_height", "matrix": matrix(1, (0, 0, 1.776))},
            {"path": "p_cf_body_00/" + self.relative + "/Skirt_Root", "parentPath": "p_cf_body_00/" + self.relative, "matrix": matrix()},
        ]}
        self.catalog = {"schema": "kkchara.koikatu-native-template-structure-catalog.v1", "roots": [
            {"name": "p_o_top_tsyatu01", "nodes": [{"path": path, "localPosition": [0, 0, 0],
                "localRotation": [0, 0, 0, 1], "localScale": [1, 1, 1]}
                for path in ("p_o_top_tsyatu01", "p_o_top_tsyatu01/cf_j_root")]}]}

    def derive(self):
        return derive_native_rows(self.capture, self.p2, self.skin, self.catalog)

    def test_full_capture_scale_not_normalized_and_height_parent_is_derived(self):
        result = self.derive()
        rows = {row["path"]: row for row in result["rows"]}
        self.assertEqual(3, result["nativeBoneCount"])
        self.assertEqual(.888, rows[self.relative]["worldMatrixRowMajor"][0])
        self.assertEqual(1.776, rows[self.relative]["worldMatrixRowMajor"][13])
        self.assertEqual(.888, rows["cf_j_root/cf_n_height"]["worldMatrixRowMajor"][5])
        self.assertEqual(0, rows["cf_j_root/cf_n_height"]["worldMatrixRowMajor"][13])
        self.assertEqual("PINNED_OFFICIAL_UNWEIGHTED_ROOT_FRAMEWORK", rows["cf_j_root"]["authorityKind"])
        self.assertEqual([self.relative + "/Skirt_Root"], result["auxiliarySourceWorldPreservedPaths"])

    def test_capture_full_affine_shear_is_preserved_not_silently_orthogonalized(self):
        self.capture["bones"][0]["currentRootMatrix"][1] = .125
        rows = {row["path"]: row for row in self.derive()["rows"]}
        self.assertEqual(.125, rows[self.relative]["worldMatrixRowMajor"][4])

    def test_unknown_native_symbol_must_not_fall_back_to_auxiliary(self):
        self.skin["rigRestRows"][-1]["path"] = "p_cf_body_00/" + self.relative + "/cf_unknown"
        with self.assertRaisesRegex(ValueError, "cannot be guessed"):
            self.derive()

    def test_framework_is_for_unweighted_root_not_body_shape(self):
        self.skin["orderedPaletteFullPaths"].append("p_cf_body_00/cf_j_root")
        with self.assertRaisesRegex(ValueError, "must not be a weighted"):
            self.derive()

    def test_nonidentity_native_framework_cannot_be_replaced_with_constant_identity(self):
        self.catalog["roots"][0]["nodes"][1]["localScale"] = [.8, .8, .8]
        with self.assertRaisesRegex(ValueError, "Unsupported nonidentity"):
            self.derive()

    def test_p3_rest_must_match_pinned_native_metadata(self):
        self.skin["rigRestRows"][3]["matrix"][0][0] = .9
        with self.assertRaisesRegex(ValueError, "P3 native rest differs"):
            self.derive()

    def test_wrong_coordinate_space_fails(self):
        self.capture["coordinateSpace"] = "Unity/world"
        with self.assertRaisesRegex(ValueError, "coordinate domain"):
            self.derive()

    def test_any_named_supported_clothing_slot_uses_its_candidate_assignment(self):
        # Native co_bra_00 list declares category 107; the iteration below must
        # actually derive its authority, not merely follow a missing enum key.
        self.assertEqual(MAKER_CLOTHING_CATEGORIES["co_bra"], 107)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def save(name, value):
                path = root / name
                path.write_text(json.dumps(value), encoding="utf-8")
                return pin(path)

            capture_pin = save("capture.json", self.capture)
            p2_source = save("source-p2.blend", {})
            source = save("source-p3.blend", {})
            p2 = dict(self.p2, pins={capture_pin["path"]: capture_pin["sha256"]},
                      output=p2_source["path"], outputSHA256=p2_source["sha256"])
            p2_pin = save("p2.json", p2)
            manifest_pin = save("p3.json", {"sourceP2": p2_source,
                "deliverables": [dict(source, role="clean_editable_weights")]})
            fbx = save("normal.fbx", {})
            skin = save("skin.json", {"renderers": [self.skin]})
            bundle = save("framework.unity3d", {})
            catalog = dict(self.catalog, input=bundle["path"], inputSha256=bundle["sha256"])
            catalog_pin = save("catalog.json", catalog)
            slots = [{"id": "arbitrary-" + category, "makerSlot": category, "makerCategory": number,
                "normal": {"fbx": fbx, "preparedSkin": skin, "source": source}}
                for category, number in MAKER_CLOTHING_CATEGORIES.items()]
            receipt = save("candidate.json", {"slots": slots})
            for slot in slots:
                with self.subTest(slot=slot["id"]):
                    result = _derive_inputs(receipt, slot["id"], capture_pin, p2_pin, manifest_pin, catalog_pin,
                                            framework_prefab="p_o_top_tsyatu01")
                    self.assertEqual((slot["id"], slot["makerSlot"], slot["makerCategory"]),
                                     (result["slotId"], result["makerSlot"], result["makerCategory"]))
                    self.assertEqual("p_o_top_tsyatu01", result["rootFrameworkPrefab"])
                    self.assertFalse(result["templateCharacterShapeUsed"])
            slots[0]["makerCategory"] = 999
            receipt = save("candidate-wrong.json", {"slots": slots})
            with self.assertRaisesRegex(ValueError, "supported native clothing assignment"):
                _derive_inputs(receipt, slots[0]["id"], capture_pin, p2_pin, manifest_pin, catalog_pin)
            bra = copy.deepcopy(next(slot for slot in slots if slot["makerSlot"] == "co_bra"))
            for category, number in (("co_bra", 108), ("co_unknown", 107)):
                with self.subTest(invalid_assignment=(category, number)):
                    bra.update(makerSlot=category, makerCategory=number)
                    receipt = save("candidate-invalid-bra.json", {"slots": [bra]})
                    with self.assertRaisesRegex(ValueError, "supported native clothing assignment"):
                        _derive_inputs(receipt, bra["id"], capture_pin, p2_pin, manifest_pin, catalog_pin)

    def test_default_requires_authority_legacy_is_explicit_and_sources_require_all_pins(self):
        with self.assertRaisesRegex(ValueError, "NATIVE_RIG_PARAMETERS_REQUIRED"):
            native_rig_parameters({})
        self.assertEqual("LEGACY_SOURCE_FBX_V002", native_rig_parameters({"rigCoordinatePolicy": "LEGACY_SOURCE_FBX_V002"}))
        with self.assertRaisesRegex(ValueError, "missing required pins"):
            native_rig_parameters({"nativeRigSources": {}})
        with self.assertRaisesRegex(ValueError, "cannot ignore"):
            native_rig_parameters({"rigCoordinatePolicy": "LEGACY_SOURCE_FBX_V002", "nativeRigSources": {}})

    def test_framework_selection_is_from_catalog_not_a_top_name_default(self):
        catalog = copy.deepcopy(self.catalog)
        catalog["roots"][0]["name"] = "explicit_framework"
        for node in catalog["roots"][0]["nodes"]:
            node["path"] = node["path"].replace("p_o_top_tsyatu01", "explicit_framework")
        result = derive_native_rows(self.capture, self.p2, self.skin, catalog)
        root = next(r for r in result["rows"] if r["path"] == "cf_j_root")
        self.assertEqual("explicit_framework/cf_j_root", root["sourcePath"])
        catalog["roots"].append(copy.deepcopy(self.catalog["roots"][0]))
        with self.assertRaisesRegex(ValueError, "must be explicit"):
            derive_native_rows(self.capture, self.p2, self.skin, catalog)

    def test_validation_rederives_source_not_only_self_consistent_receipt_hashes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fbx, skin = root / "normal.fbx", root / "skin.json"
            fbx.write_bytes(b"same pinned FBX")
            skin.write_text("{}")
            expected = {"schema": SCHEMA, "status": STATUS, "slotId": "skirt", "normalFbx": pin(fbx),
                        "normalPreparedSkin": pin(skin), "sourceAuthorityPins": {key: {} for key in
                        ("candidateReceipt", "nativeCapture", "p2Report", "p3Manifest", "rootFrameworkCatalog")}, **self.derive()}
            document = copy.deepcopy(expected)
            document["rows"][-1]["worldMatrixRowMajor"][0] = 1.0
            tsv = root / "target.tsv"
            tsv.write_text(_tsv(document), encoding="utf-8")
            document["targetRigTsv"] = pin(tsv)
            receipt = root / "authority.json"
            receipt.write_text(json.dumps(document), encoding="utf-8")
            with patch("fast_pipeline_v001.native_rig_authority_v001._derive_inputs", return_value=expected):
                with self.assertRaisesRegex(ValueError, "differs from pinned captured sources"):
                    validate_native_rig_authority(pin(receipt), normal_fbx_pin=pin(fbx), normal_prepared_skin_pin=pin(skin))


if __name__ == "__main__":
    unittest.main()
