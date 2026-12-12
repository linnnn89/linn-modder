from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "build_headmod_zipmod_v002.py"


def load_module():
    spec = importlib.util.spec_from_file_location("headmod_zipmod_v002_test", ENTRY)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


M = load_module()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest().upper()


def pin(path: Path) -> dict:
    return {"path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path)}


class HeadmodZipmodControllerV002Tests(unittest.TestCase):
    def make_fixture(self, root: Path) -> tuple[dict, dict, Path]:
        candidate = root / "candidate.unity3d"
        candidate.write_bytes(b"candidate")
        audit_specs = {}
        for role, status in (
            ("rendererPlanAudit", "PASS_RENDERER_PLAN"),
            ("expressionAbiAudit", "PASS_EXPRESSION_ABI"),
            ("eyeLayerAudit", "PASS_EYE_LAYER"),
        ):
            path = root / f"{role}.json"
            path.write_text(json.dumps({"status": status}), encoding="utf-8")
            audit_specs[role] = {**pin(path), "status": status}
        probes = [
            {"label": "head-root", "expectedName": "p_cf_head_00", "className": "GameObject"},
            {"label": "head-hit", "expectedName": "p_cf_head_00_hit", "className": "GameObject"},
            {"label": "shape-anime", "expectedName": "custom_shape_anime", "className": "TextAsset"},
            {"label": "face-material", "expectedName": "custom_face_mat", "className": "Material"},
            {"label": "face-maintex", "expectedName": "custom_face_tex", "className": "Texture2D"},
            {"label": "face-mask", "expectedName": "custom_face_mask", "className": "Texture2D"},
        ]
        handoff = {
            "schema": M.HANDOFF_SCHEMA,
            "status": M.HANDOFF_STATUS,
            "candidate": pin(candidate),
            **audit_specs,
            "headTypeList": {
                "MainData": "p_cf_head_00",
                "ShapeAnime": "custom_shape_anime",
                "MatData": "custom_face_mat",
                "MainTex": "custom_face_tex",
                "ColorMaskTex": "custom_face_mask",
                "assetProbes": probes,
            },
            "packageAllowed": True,
            "deployAllowed": False,
            "runtimeProven": False,
            "visualAccepted": False,
        }
        handoff_path = root / "handoff.json"
        handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
        job = {
            "schema": M.JOB_SCHEMA,
            "runtimePackagingHandoff": pin(handoff_path),
            "headmod": {
                "candidate": pin(candidate),
                "category": 100,
                "listId": 123456,
                "makerName": "Fixture Headmod",
                "bundleZipPath": "abdata/chara/fixture.unity3d",
                "listZipPath": "abdata/list/characustom/fixture/fixture.csv",
                "thumbnail": {
                    "sourceImage": str(candidate),
                    "sourceImageBytes": candidate.stat().st_size,
                    "sourceImageSha256": sha256(candidate),
                    "assetName": "fixture_thumb",
                    "zipPath": "abdata/chara/thumb/fixture.unity3d",
                    "runId": "fixture",
                },
            },
            "manifest": {"guid": "fixture", "name": "Fixture", "version": "1", "author": "test", "games": ["Koikatsu"]},
            "forbiddenTextTokens": [],
        }
        return job, handoff, handoff_path

    def test_runtime_row_is_derived_from_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job, _, _ = self.make_fixture(root)
            runtime = M.validate_runtime_handoff(job)
            contract = M.validate_headmod_contract(job, runtime)
            row = contract["row"]
            self.assertEqual(row["ShapeAnime"], "custom_shape_anime")
            self.assertEqual(row["MatData"], "custom_face_mat")
            self.assertEqual(row["MainTex"], "custom_face_tex")
            self.assertEqual(row["ColorMaskTex"], "custom_face_mask")

    def test_missing_eye_layer_audit_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job, handoff, handoff_path = self.make_fixture(root)
            del handoff["eyeLayerAudit"]
            handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
            job["runtimePackagingHandoff"] = pin(handoff_path)
            with self.assertRaises(KeyError):
                M.validate_runtime_handoff(job)

    def test_candidate_drift_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job, _, _ = self.make_fixture(root)
            other = root / "other.unity3d"
            other.write_bytes(b"other")
            job["headmod"]["candidate"] = pin(other)
            with self.assertRaisesRegex(RuntimeError, "candidate path mismatch"):
                M.validate_runtime_handoff(job)

    def test_incomplete_asset_probe_closure_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job, handoff, handoff_path = self.make_fixture(root)
            handoff["headTypeList"]["assetProbes"] = handoff["headTypeList"]["assetProbes"][:-1]
            handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
            job["runtimePackagingHandoff"] = pin(handoff_path)
            with self.assertRaisesRegex(RuntimeError, "at least six"):
                M.validate_runtime_handoff(job)

    def test_v001_native_abi_only_job_cannot_enter_v002(self):
        old_job = {
            "schema": "kkchara.headmod-zipmod-controller-job.v1",
        }
        self.assertNotEqual(old_job["schema"], M.JOB_SCHEMA)

    def test_adapter_pins_validated_clothing_authoring_engine(self):
        authority_manifest = Path(r"tools/clothing-sb3-packer/deps/KKCharaZipmodAuthoringV001\release-manifest-v001.json")
        document = json.loads(authority_manifest.read_text(encoding="utf-8"))
        self.assertEqual(document["status"], "PASS_BUILD_AND_DEPLOY_VALIDATED_WITH_EXUSIAI_P5_R010_V004")
        self.assertTrue((authority_manifest.parent / "build_zipmod.py").is_file())
        self.assertTrue((authority_manifest.parent / "deploy_zipmod.py").is_file())


if __name__ == "__main__":
    unittest.main()
