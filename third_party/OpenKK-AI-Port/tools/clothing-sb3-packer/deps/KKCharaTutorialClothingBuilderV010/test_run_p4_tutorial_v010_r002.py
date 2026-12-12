from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest


ROOT = Path(r"<OPENKK_ROOT>")
TOOL = ROOT / "toolchain" / "KKCharaTutorialClothingBuilderV010"
FIXTURE = ROOT / "tests" / "test_kklive_tutorial_clothing_v010_closed_authority.py"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


sys.path.insert(0, str(TOOL))
import release_identity_v010 as IDENTITY
import tutorial_clothing_v010 as CORE

R002 = load(TOOL / "run_p4_tutorial_v010_r002.py", "run_p4_tutorial_v010_r002_test")
FIX = load(FIXTURE, "v010_r001_fixture_for_atomic_r002")


def write_json(path: Path, value: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def write_core_valid_result(job_path: Path) -> dict:
    document = json.loads(job_path.read_text(encoding="utf-8-sig"))
    audit = CORE.validate_p4_job(document, verify_files=True, require_output_absent=False)
    paths = CORE._p4_paths(document)
    paths["final"].parent.mkdir(parents=True, exist_ok=True)
    paths["final"].write_bytes(b"V010_R002_CORE_API_REGRESSION_BUNDLE")
    if document["schema"] == CORE.P4_JOB_SCHEMA_V3:
        schema = CORE.P4_STRUCTURE_SCHEMA_V3
        status = CORE.P4_STRUCTURE_STATUS_V3
        result_path = paths["root"] / "p4-structure-authority-result-v3.json"
    else:
        schema = CORE.P4_STRUCTURE_SCHEMA_V4
        status = CORE.P4_STRUCTURE_STATUS_V4
        result_path = paths["root"] / "p4-structure-authority-result-v4.json"
    release = IDENTITY.verify_release_manifest()
    receipt = {
        **audit,
        "schema": schema,
        "status": status,
        "resultMarker": status,
        "finalBundle": str(paths["final"].resolve()),
        "finalBundleSha256": IDENTITY.sha256_file(paths["final"]),
        "finalBundleBytes": paths["final"].stat().st_size,
        "finalMaterialClosureVerified": False,
        "p5Allowed": False,
        "requiresExactMaterialClosure": True,
        "stages": [{"status": "PASS_R002_CORE_API_REGRESSION"}],
        "packageAllowed": False,
        "deployAllowed": False,
        "p4JobAuthority": IDENTITY.file_descriptor(job_path.resolve()),
        "toolReleaseManifest": release["manifest"],
        "toolEntry": release["entry"],
        "sourceInputClosure": CORE._collect_p4_source_input_closure(document),
    }
    write_json(result_path, receipt)
    CORE.validate_p4_structure_authority_result(receipt, verify_files=True)
    return {
        **audit,
        "status": status,
        "resultMarker": status,
        "finalBundle": str(paths["final"].resolve()),
        "finalMaterialClosureVerified": False,
        "p5Allowed": False,
        "requiresExactMaterialClosure": True,
        "stages": receipt["stages"],
        "authorityResult": str(result_path.resolve()),
        "authorityResultSha256": IDENTITY.sha256_file(result_path),
    }


def prepared_job(tmp_path: Path) -> Path:
    document = FIX.v3_job(tmp_path / "fixture")
    return write_json(tmp_path / "p4-v010-r002-job.json", document)


def test_release_reopens_immutable_r001_core():
    release = R002.verify_release_manifest()
    assert release["status"] == R002.RELEASE_STATUS
    assert release["underlyingManifest"] == R002.pin(R002.CORE_MANIFEST)
    assert release["underlyingEntry"] == R002.pin(R002.CORE_ENTRY)


def test_atomic_build_uses_real_core_prepare_and_reopens_child(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    job = prepared_job(tmp_path)
    calls: list[Path] = []

    def fake_sb3_run(path: Path) -> dict:
        calls.append(path.resolve())
        prepared = Path(json.loads(path.read_text(encoding="utf-8-sig"))["outputRoot"]) / R002.PREPARED_NAME
        assert prepared.is_file()
        R002._verify_prepared_receipt(path.resolve(), R002._read_object(path), require_stage_outputs_absent=True)
        return write_core_valid_result(path.resolve())

    monkeypatch.setattr(CORE, "run_p4_job", fake_sb3_run)
    result = R002.build_job(job)
    assert calls == [job.resolve()]
    assert result["status"] == CORE.P4_STRUCTURE_STATUS_V3
    assert result["adapterStatus"] == R002.ADAPTER_RESULT_STATUS
    assert Path(result["childReceipt"]["path"]).is_file()
    assert Path(result["adapterReceipt"]["path"]).is_file()
    assert Path(result["finalBundle"]["path"]).is_file()
    assert R002.audit_existing(job)["terminalStatus"] == CORE.P4_STRUCTURE_STATUS_V3


def test_prepared_script_tamper_fails_before_core_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    job = prepared_job(tmp_path)
    document = R002._read_object(job)
    CORE.prepare_p4_job(job)
    _root, prepared_path, _result_path = R002._output_paths(document)
    R002._write_json_new(prepared_path, R002._prepared_receipt(job, document))
    script = CORE._p4_paths(document)["scripts"] / "01_clone_template.sb3.txt"
    script.write_text(script.read_text(encoding="utf-8") + "// tampered\n", encoding="utf-8")
    called = False

    def forbidden_run(_path: Path) -> dict:
        nonlocal called
        called = True
        raise AssertionError("core run must not execute after prepared-script tamper")

    monkeypatch.setattr(CORE, "run_p4_job", forbidden_run)
    with pytest.raises(RuntimeError, match="script content changed"):
        R002._verify_prepared_receipt(job, document, require_stage_outputs_absent=True)
    assert called is False


def test_audit_existing_rejects_adapter_result_child_pin_tamper(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    job = prepared_job(tmp_path)
    monkeypatch.setattr(CORE, "run_p4_job", lambda path: write_core_valid_result(path.resolve()))
    result = R002.build_job(job)
    adapter_path = Path(result["adapterReceipt"]["path"])
    recorded = json.loads(adapter_path.read_text(encoding="utf-8-sig"))
    recorded["childReceipt"]["sha256"] = "0" * 64
    adapter_path.write_text(json.dumps(recorded, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="adapter result changed"):
        R002.audit_existing(job)


def test_build_is_fail_if_output_root_exists(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    job = prepared_job(tmp_path)
    document = R002._read_object(job)
    Path(document["outputRoot"]).mkdir(parents=True)
    called = False

    def forbidden_run(_path: Path) -> dict:
        nonlocal called
        called = True
        raise AssertionError("core run must not execute for an existing output root")

    monkeypatch.setattr(CORE, "run_p4_job", forbidden_run)
    with pytest.raises(FileExistsError):
        R002.build_job(job)
    assert called is False
