from __future__ import annotations

import copy
import importlib.util
import json
import os
from pathlib import Path

import pytest


ROOT = Path(r"tools/clothing-sb3-packer/deps/KKCharaAccessoryRuntimeV014")
ENTRY = ROOT / "runtime_parent_contract_v014_r005.py"
HEAD_JOB = ROOT / "regression" / "jobs" / "head-r003-v014-v003.json"
P3_R005_MANIFEST = ROOT.parent / "KKCharaP3FbxExporterV004" / "release-manifest-v005.json"

SPEC = importlib.util.spec_from_file_location("runtime_parent_contract_v014_r005", ENTRY)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def make_job(tmp_path: Path, *, p3_release: str = "R003") -> Path:
    document = read_json(HEAD_JOB)
    document["outputRoot"] = str(tmp_path / "output")
    if p3_release == "R005":
        old_receipt_path = Path(document["p3DeliveryReceipt"])
        receipt = read_json(old_receipt_path)
        receipt["tool"]["release"] = "R005"
        receipt["tool"]["releaseRegression"] = False
        receipt["tool"]["releaseManifest"] = str(P3_R005_MANIFEST)
        receipt["tool"]["releaseManifestSha256"] = MODULE.core.sha256(P3_R005_MANIFEST)
        receipt_path = tmp_path / "p3-r005-delivery-receipt.json"
        write_json(receipt_path, receipt)
        document["p3ReleaseManifest"] = str(P3_R005_MANIFEST)
        document["p3ReleaseManifestSha256"] = MODULE.core.sha256(P3_R005_MANIFEST)
        document["p3DeliveryReceipt"] = str(receipt_path)
        document["p3DeliveryReceiptSha256"] = MODULE.core.sha256(receipt_path)
    job_path = tmp_path / f"accessory-{p3_release.casefold()}-job.json"
    write_json(job_path, document)
    return job_path


def test_release_manifest_pins_immutable_r004_core() -> None:
    manifest = MODULE._verify_manifest()
    assert manifest["release"] == "R005"
    assert manifest["predecessor"]["entry"] == MODULE.pin(ROOT / "runtime_parent_contract_v014.py")
    assert manifest["predecessor"]["releaseManifest"] == MODULE.pin(ROOT / "release-manifest-v001.json")


def test_r005_header_view_prepares_with_real_immutable_core_api_without_rewriting_p3(tmp_path: Path) -> None:
    job_path = make_job(tmp_path, p3_release="R005")
    job = read_json(job_path)
    release_path = Path(job["p3ReleaseManifest"])
    receipt_path = Path(job["p3DeliveryReceipt"])
    before = (MODULE.core.sha256(release_path), MODULE.core.sha256(receipt_path))
    document, _audit, mode = MODULE._validate(job_path, require_output_absent=True)
    assert mode == "R005_READ_ONLY_HEADER_VIEW_FOR_IMMUTABLE_R004_CORE"
    with MODULE._core_compatibility_view(document, mode):
        prepared_result = MODULE.core.prepare_job(job_path)
    assert prepared_result["status"] == "PASS_P4_ACCESSORY_RUNTIME_PARENT_V014_PREPARED"
    prepared, scripts = MODULE._verify_prepared(job_path, document, mode)
    assert prepared.is_file()
    assert scripts
    assert before == (MODULE.core.sha256(release_path), MODULE.core.sha256(receipt_path))
    assert read_json(release_path)["release"] == "R005"
    assert read_json(receipt_path)["tool"]["release"] == "R005"


def test_partial_or_prepared_output_is_never_resumed(tmp_path: Path) -> None:
    job_path = make_job(tmp_path)
    document, _audit, mode = MODULE._validate(job_path, require_output_absent=True)
    with MODULE._core_compatibility_view(document, mode):
        MODULE.core.prepare_job(job_path)
    with pytest.raises((RuntimeError, ValueError, FileExistsError), match="output|exists|version"):
        MODULE.build_job(job_path)
    assert (Path(document["outputRoot"]) / MODULE.PREPARED_NAME).is_file()
    assert not (Path(document["outputRoot"]) / MODULE.CORE_RESULT_NAME).exists()


def test_r005_view_is_restored_after_scope(tmp_path: Path) -> None:
    job_path = make_job(tmp_path, p3_release="R005")
    document = read_json(job_path)
    mode = MODULE._p3_mode(document)
    original = MODULE.core.load_json
    with MODULE._core_compatibility_view(document, mode):
        assert MODULE.core.load_json is not original
        assert MODULE.core.load_json(Path(document["p3ReleaseManifest"]))["release"] == "R003"
    assert MODULE.core.load_json is original
    assert MODULE.core.load_json(Path(document["p3ReleaseManifest"]))["release"] == "R005"


@pytest.mark.skipif(os.environ.get("KKCHARA_RUN_REAL_SB3") != "1", reason="set KKCHARA_RUN_REAL_SB3=1 for release qualification")
def test_real_atomic_build_and_recursive_audit_use_unmocked_core_and_sb3(tmp_path: Path) -> None:
    job_path = make_job(tmp_path, p3_release="R005")
    result = MODULE.build_job(job_path)
    assert result["status"] == MODULE.TERMINAL_STATUS
    assert Path(result["receipt"]["path"]).name == MODULE.CORE_RESULT_NAME
    assert Path(result["atomicReceipt"]["path"]).name == MODULE.RESULT_NAME
    assert result["p3CompatibilityMode"] == "R005_READ_ONLY_HEADER_VIEW_FOR_IMMUTABLE_R004_CORE"
    audit = MODULE.audit_existing(job_path)
    assert audit["status"] == MODULE.TERMINAL_STATUS
    assert audit["atomicAuditStatus"] == MODULE.AUDIT_STATUS
    assert audit["receipt"] == result["receipt"]
    assert audit["atomicReceipt"] == result["atomicReceipt"]
