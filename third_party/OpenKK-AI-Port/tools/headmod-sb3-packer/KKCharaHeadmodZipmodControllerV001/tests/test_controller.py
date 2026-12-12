from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from build_headmod_zipmod import (  # noqa: E402
    RELEASE_SCHEMA,
    expected_head_row,
    validate_headmod_contract,
    validate_zipmod_authority,
)
from deploy_headmod_zipmod import (  # noqa: E402
    AUTHORIZATION_SCHEMA,
    AUTHORIZATION_STATUS,
    validate_deployment_authorization,
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


class ControllerTests(unittest.TestCase):
    def head_job(self, root: Path) -> dict:
        candidate = root / "head.unity3d"
        candidate.write_bytes(b"head")
        preview = root / "preview.png"
        preview.write_bytes(b"preview")
        return {
            "schema": "kkchara.headmod-zipmod-controller-job.v1",
            "headmod": {
                "candidate": {"path": str(candidate), "bytes": 4, "sha256": digest(candidate)},
                "category": 100,
                "listId": 987404,
                "makerName": "Example Headmod",
                "bundleZipPath": "abdata/chara/kkchara/example_head.unity3d",
                "listZipPath": "abdata/list/characustom/example/example.csv",
                "thumbnail": {
                    "sourceImage": str(preview),
                    "sourceImageBytes": preview.stat().st_size,
                    "sourceImageSha256": digest(preview),
                    "assetName": "example_thumb",
                    "zipPath": "abdata/chara/thumb/kkchara/example_thumb.unity3d",
                    "runId": "example",
                },
            },
            "manifest": {"guid": "com.example.headmod"},
            "package": {
                "output": str(root / "example.zipmod"),
                "controllerEvidence": str(root / "package-evidence.json"),
            },
            "deployment": {"targetDirectory": str(root / "mods")},
            "forbiddenTextTokens": ["afu", "sakuraba"],
        }

    def test_head_type_contract_is_canonical(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            job = self.head_job(Path(temporary))
            contract = validate_headmod_contract(job)
            row = expected_head_row(job)
            self.assertEqual(100, contract["category"])
            self.assertEqual("p_cf_head_00", row["MainData"])
            self.assertEqual("cf_anmShapeHead_00", row["ShapeAnime"])
            self.assertEqual("cf_m_face_00", row["MatData"])
            self.assertEqual("cf_face_00_t", row["MainTex"])
            self.assertEqual("cf_face_00_mc", row["ColorMaskTex"])

    def test_non_head_category_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            job = self.head_job(Path(temporary))
            job["headmod"]["category"] = 105
            with self.assertRaisesRegex(RuntimeError, "category must be 100"):
                validate_headmod_contract(job)

    def test_overbroad_forbidden_token_is_rejected_before_delegate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            job = self.head_job(Path(temporary))
            job["forbiddenTextTokens"] = ["ema"]
            with self.assertRaisesRegex(RuntimeError, "Forbidden token preflight"):
                validate_headmod_contract(job)

    def test_release_manifest_drift_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "build_zipmod.py").write_text("build", encoding="utf-8")
            (root / "deploy_zipmod.py").write_text("deploy", encoding="utf-8")
            manifest = root / "release.json"
            manifest.write_text(json.dumps({
                "schema": RELEASE_SCHEMA,
                "status": "READY",
                "files": [
                    {"path": "build_zipmod.py", "bytes": 5, "sha256": digest(root / "build_zipmod.py")},
                    {"path": "deploy_zipmod.py", "bytes": 6, "sha256": digest(root / "deploy_zipmod.py")},
                ],
            }), encoding="utf-8")
            manifest_hash = digest(manifest)
            (root / "build_zipmod.py").write_text("changed", encoding="utf-8")
            job = {"zipmodAuthority": {
                "root": str(root), "releaseManifest": str(manifest),
                "releaseManifestSha256": manifest_hash, "requiredReleaseStatus": "READY",
            }}
            with self.assertRaisesRegex(RuntimeError, "SHA-256 changed"):
                validate_zipmod_authority(job)

    def test_deploy_requires_exact_hash_authorization(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            job = self.head_job(root)
            package = Path(job["package"]["output"])
            package.write_bytes(b"zipmod")
            job_path = root / "job.json"
            job_path.write_text(json.dumps(job), encoding="utf-8")
            evidence_path = Path(job["package"]["controllerEvidence"])
            evidence = {"package": {"sha256": digest(package)}}
            evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
            authorization_path = root / "authorization.json"
            authorization_path.write_text(json.dumps({
                "schema": AUTHORIZATION_SCHEMA,
                "status": AUTHORIZATION_STATUS,
                "job": {"path": str(job_path), "sha256": digest(job_path)},
                "packageEvidence": {"path": str(evidence_path), "sha256": digest(evidence_path)},
                "package": {"path": str(package), "sha256": "0" * 64},
                "targetDirectory": job["deployment"]["targetDirectory"],
                "guid": job["manifest"]["guid"],
                "headTypeListId": job["headmod"]["listId"],
            }), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "package SHA-256 mismatch"):
                validate_deployment_authorization(job_path, job, evidence_path, evidence, authorization_path)


if __name__ == "__main__":
    unittest.main()
