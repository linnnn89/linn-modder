import copy
import json

import pytest

from fast_pipeline_v001.native_rig_authority_v001 import _p3_source_chain
from fast_pipeline_v001.util import sha256_file


def save(root, name, value):
    path = root / name
    path.write_text(json.dumps(value), encoding="utf-8")
    return {"path": str(path), "sha256": sha256_file(path)}


def fixture(root):
    p2 = save(root, "p2.blend", {"model": "p2"})
    p3 = save(root, "p3.blend", {"model": "p3"})
    base = save(root, "base.json", {"sourceP2": p2})
    prior = save(root, "prior.json", {"P4Allowed": True, "p3FinalVisualAccepted": False,
                                       "previousManifest": base})
    current = {"P4Allowed": True, "p3FinalVisualAccepted": False, "previousManifest": prior,
               "deliverables": [{"role": "normal", **p3}]}
    current_pin = save(root, "current.json", current)
    return current, p3, p2, current_pin


def test_current_normal_and_pinned_p2_ancestry_are_separate(tmp_path):
    args = fixture(tmp_path)
    chain = _p3_source_chain(*args)
    assert [row["path"].rsplit("\\", 1)[-1].rsplit("/", 1)[-1] for row in chain] == ["prior.json", "base.json"]


def test_legacy_direct_source_remains_supported(tmp_path):
    manifest, source, p2, pin = fixture(tmp_path)
    manifest = {"sourceP2": p2, "deliverables": [{"role": "clean_editable_weights", **source}]}
    assert _p3_source_chain(manifest, source, p2, pin) == []


@pytest.mark.parametrize("corruption", ["missing", "stale", "wrong_p2", "wrong_source", "ambiguous",
                                        "review", "p4_denied", "promoted", "cycle"])
def test_provenance_failures_are_not_bypassed(tmp_path, corruption):
    manifest, source, p2, pin = fixture(tmp_path)
    if corruption == "missing":
        del manifest["previousManifest"]
    elif corruption == "stale":
        manifest["previousManifest"]["sha256"] = "0" * 64
    elif corruption == "wrong_p2":
        p2 = save(tmp_path, "other.blend", {"model": "other"})
    elif corruption == "wrong_source":
        source = save(tmp_path, "other.blend", {"model": "other"})
    elif corruption == "ambiguous":
        manifest["deliverables"].append({"role": "clean_editable_weights", **source})
    elif corruption == "review":
        manifest["deliverables"][0]["role"] = "review"
    elif corruption == "p4_denied":
        manifest["P4Allowed"] = False
    elif corruption == "promoted":
        manifest["p3FinalVisualAccepted"] = True
    elif corruption == "cycle":
        # The pin resolves to the already visited manifest; no traversal allowed.
        manifest["previousManifest"] = copy.deepcopy(pin)
    with pytest.raises(ValueError):
        _p3_source_chain(manifest, source, p2, pin)
