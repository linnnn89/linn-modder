"""Fixed P3.5 producer routing; no Blender, Unity, game, or real subprocess."""
from __future__ import annotations

import copy
import json
import sys
import types
from pathlib import Path
from unittest.mock import Mock

import pytest

TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001 import candidate_iteration_v001 as iteration


@pytest.fixture
def producers(tmp_path, monkeypatch):
    roots = (tmp_path / "producer-v001", tmp_path / "producer-v002")
    for version, root in enumerate(roots, 1):
        root.mkdir()
        (root / "run_candidate.py").write_text("# Fixed test runner; never executed.\n", encoding="utf-8")
        (root / "candidate_contract.py").write_text(
            f"VERSION = {version}\n"
            "def validate_intake(document, verify_files=True):\n"
            "    assert verify_files is False\n"
            "    if document['producer'] != VERSION:\n"
            "        raise ValueError('wrong producer contract')\n"
            "    return document\n", encoding="utf-8")
    monkeypatch.setattr(iteration, "P35_PRODUCER_ROOTS", roots)
    monkeypatch.setattr(iteration, "ROOT", tmp_path)
    monkeypatch.setattr(iteration, "progress", Mock())
    monkeypatch.setattr(iteration.subprocess, "run", Mock(side_effect=AssertionError("Real process forbidden")))
    return roots


def profile_for(root, version):
    intake = root / "intake.json"
    intake.write_text(json.dumps({"producer": version, "sources": {}}), encoding="utf-8")
    seed = root / "seed.json"
    seed.write_text("{}", encoding="utf-8")
    template = root / "template.json"
    template.write_text(json.dumps({
        "slots": [{"id": "top", "p4JobSeed": iteration.pin(seed), "p5JobSeed": iteration.pin(seed)}],
        "tools": {key: str(root / "run_candidate.py") for key in
                  ("blenderExe", "unityExe", "sb3UtilityScriptExe")}}), encoding="utf-8")
    return {"schema": iteration.SCHEMA, "pipelineTemplate": iteration.pin(template),
            "baseReceipt": iteration.pin(seed), "outputParent": str(root / "runs"),
            "cacheRoot": str(root / "cache"), "export": {
                "intake": iteration.pin(intake), "rootClosure": None,
                "tool": {"runner": iteration.pin(root / "run_candidate.py"),
                         "contract": iteration.pin(root / "candidate_contract.py")}}}


def test_declared_producer_roots_are_fixed_absolute_paths():
    assert iteration.P35_PRODUCER_ROOTS == (
        Path("tools/clothing-sb3-packer/deps/KKCharaP35RuntimeCandidateV001"),
        Path("tools/clothing-sb3-packer/deps/KKCharaP35RuntimeCandidateV002"))


@pytest.mark.parametrize("version", [1, 2])
def test_exact_runner_selects_own_contract(producers, version):
    root = producers[version - 1]
    profile = profile_for(root, version)
    assert iteration._producer_root(profile) == root
    assert iteration.preflight_intake(profile, {"producer": version}) is True
    with pytest.raises(ValueError, match="wrong producer contract"):
        iteration.preflight_intake(profile, {"producer": 3 - version})


def test_missing_runner_uses_legacy_v001(producers):
    profile = profile_for(producers[0], 1)
    del profile["export"]["tool"]["runner"]
    assert iteration._producer_root(profile) == producers[0]
    assert iteration.preflight_intake(profile, {"producer": 1})


@pytest.mark.parametrize("runner", [None, {}, {"path": ""}, {"path": "run_candidate.py"},
                                     {"path": 42}, "arbitrary"])
def test_malformed_or_relative_runner_is_rejected(producers, runner):
    profile = {"export": {"tool": {"runner": runner}}}
    with pytest.raises(ValueError, match="fixed absolute"):
        iteration._producer_root(profile)


def test_arbitrary_existing_runner_is_rejected_even_with_valid_pin(producers):
    profile = profile_for(producers[0], 1)
    other = producers[0] / "other.py"
    other.write_text("raise AssertionError('must not import')", encoding="utf-8")
    profile["export"]["tool"]["runner"] = iteration.pin(other)
    with pytest.raises(ValueError, match="only fixed V001/V002"):
        iteration.preflight_intake(profile, {"producer": 1})


def test_contract_imports_are_isolated_from_shared_module_and_sys_path(producers, monkeypatch):
    wrong = types.ModuleType("candidate_contract")
    wrong.validate_intake = Mock(side_effect=AssertionError("Shared module is forbidden"))
    monkeypatch.setitem(sys.modules, "candidate_contract", wrong)
    previous_path = list(sys.path)
    for version in (1, 2, 1, 2):
        assert iteration.preflight_intake(profile_for(producers[version - 1], version), {"producer": version})
    assert sys.path == previous_path
    assert sys.modules["candidate_contract"] is wrong
    wrong.validate_intake.assert_not_called()


def test_contract_pin_must_belong_to_selected_producer(producers, monkeypatch):
    profile = profile_for(producers[0], 1)
    profile["export"]["tool"]["contract"] = iteration.pin(producers[1] / "candidate_contract.py")
    loader = Mock(side_effect=AssertionError("Contract must not be imported"))
    monkeypatch.setattr(iteration.importlib.util, "spec_from_file_location", loader)
    with pytest.raises(ValueError, match="does not belong"):
        iteration.preflight_intake(profile, {"producer": 1})
    loader.assert_not_called()


@pytest.mark.parametrize("tool", ["runner", "contract"])
def test_changed_tool_pin_blocks_contract_import(producers, monkeypatch, tool):
    profile = profile_for(producers[0], 1)
    profile["export"]["tool"][tool]["sha256"] = "0" * 64
    loader = Mock(side_effect=AssertionError("Unpinned code must not be imported"))
    monkeypatch.setattr(iteration.importlib.util, "spec_from_file_location", loader)
    with pytest.raises(ValueError):
        iteration.preflight_intake(profile, {"producer": 1})
    loader.assert_not_called()


def test_collect_preflight_uses_v002_contract(producers, monkeypatch):
    profile = profile_for(producers[1], 2)
    monkeypatch.setattr(iteration, "validate_runtime_release", Mock(return_value=True))
    result = iteration.collect_preflight(profile, ["top"], deployment=False)
    assert result["status"] == "PREFLIGHT_READY", result["issues"]
    assert result["checks"]["exportProducer"] == str(producers[1])
    assert result["checks"]["intakeShape"] is True
    iteration.subprocess.run.assert_not_called()


@pytest.mark.parametrize("version", [1, 2])
def test_obtain_export_executes_only_selected_fixed_runner(producers, monkeypatch, version):
    root = producers[version - 1]
    profile = profile_for(root, version)
    run_root = root / "run"
    run_root.mkdir()
    def process(argv, **kwargs):
        assert argv[1] == str(root / "run_candidate.py")
        assert argv[-2:] == ["--slots", "top"]
        output = run_root / "p35"
        output.mkdir()
        (output / "candidate-receipt.json").write_text("{}", encoding="utf-8")
        return types.SimpleNamespace(returncode=0)
    invoked = Mock(side_effect=process)
    monkeypatch.setattr(iteration.subprocess, "run", invoked)
    validate = Mock(return_value={})
    monkeypatch.setattr(iteration, "validate_export_match", validate)
    result = iteration.obtain_export(profile, ["top"], run_root, fresh=True)
    assert result["cacheHit"] is False
    invoked.assert_called_once()
    validate.assert_called_once_with(profile, result["receipt"], ["top"])


def test_unknown_runner_is_rejected_before_cache_hit(producers, monkeypatch):
    root = producers[0]
    profile = profile_for(root, 1)
    profile["export"]["tool"]["runner"] = iteration.pin(root / "candidate_contract.py")
    profile["export"]["cachedReceipt"] = {"path": "unused", "sha256": "0" * 64}
    validate = Mock(return_value={})
    monkeypatch.setattr(iteration, "validate_export_match", validate)
    with pytest.raises(ValueError, match="Unsupported P3.5 producer"):
        iteration.obtain_export(profile, ["top"], root / "run", fresh=False)
    validate.assert_not_called()
    iteration.subprocess.run.assert_not_called()


def test_obtain_export_preserves_pin_check_before_cache_or_process(producers, monkeypatch):
    root = producers[0]
    profile = profile_for(root, 1)
    profile["export"]["tool"]["runner"]["sha256"] = "0" * 64
    validate = Mock(return_value={})
    monkeypatch.setattr(iteration, "validate_export_match", validate)
    with pytest.raises(ValueError):
        iteration.obtain_export(profile, ["top"], root / "run", fresh=False)
    validate.assert_not_called()
    iteration.subprocess.run.assert_not_called()


@pytest.mark.parametrize("field", ["intake", "rootClosure", "runner", "contract", "otherTool", "slots"])
def test_export_key_keeps_full_producer_and_input_identity(producers, field):
    profile = profile_for(producers[0], 1)
    key = iteration.export_key(profile, ["top", "gloves"])
    assert key == iteration.export_key(profile, ["gloves", "top"])
    changed = copy.deepcopy(profile)
    selected = ["top", "gloves"]
    if field in {"intake", "rootClosure"}:
        changed["export"][field] = {"path": "different", "sha256": "A" * 64}
    elif field == "slots":
        selected = ["top"]
    else:
        changed["export"]["tool"][field] = {"path": str(producers[1] / "different.py"), "sha256": "B" * 64}
    assert iteration.export_key(changed, selected) != key

