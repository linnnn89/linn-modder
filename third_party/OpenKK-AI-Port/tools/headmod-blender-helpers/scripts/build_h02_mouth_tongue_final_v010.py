"""Build V010 by retracting only the low side-wall mouth-lining vertices from V008."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np


def load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT_DIRECTORY = Path(__file__).resolve().parent
V9 = load_module(SCRIPT_DIRECTORY / "build_h02_mouth_tongue_final_v009.py", "h02_v010_v9")

JOB_SCHEMA = "kkchara.headmod.h02-mouth-tongue-final-job.v10"
CALIBRATION_REVISION = "MOUTH_TONGUE_RECIPE_AND_SPATIAL_CALIBRATION_V010"
BUILD_STATUS = "CANDIDATE_H02_V010_MOUTH_TONGUE_FORMAL_RENDER_FRESH_OPEN_READY_FOR_USER_REVIEW_NOT_SB3_ACCEPTED"


def derive_targets(face, config: dict):
    targets, report = V9.V8.derive_targets(face, config)
    basis = V9.COMMON.key_coordinates(face.data.shape_keys.key_blocks["Basis"])
    interior_all = V9.COMMON.material_vertices(face, config["mouthInteriorMaterialName"])
    interior = interior_all[
        (np.abs(basis[interior_all, 0]) > float(config["mouthInteriorMinimumAbsBasisX"]))
        & (basis[interior_all, 2] < float(config["mouthInteriorMaximumBasisZ"]))
    ]
    if len(interior) != int(config["expectedMouthInteriorVertices"]):
        raise RuntimeError(f"Unexpected V010 mouth side-wall count: {len(interior)}")
    for name in V9.RELATED_KEYS:
        targets[name][interior, 0] *= float(config["mouthInteriorXScale"])
        targets[name][interior, 1] += float(config["mouthInteriorYInset"])
    report["revision"] = CALIBRATION_REVISION
    report["mouthInterior"] = {
        "materialName": config["mouthInteriorMaterialName"],
        "vertexCount": int(len(interior)),
        "minimumAbsoluteBasisX": float(config["mouthInteriorMinimumAbsBasisX"]),
        "maximumBasisZ": float(config["mouthInteriorMaximumBasisZ"]),
        "xScale": float(config["mouthInteriorXScale"]),
        "yInset": float(config["mouthInteriorYInset"]),
        "purpose": "retract only the low mouth side wall seen outside the face in profile",
    }
    return targets, report


original_write_json = V9.COMMON.write_json


def write_json_v10(path, payload):
    if payload.get("schema") == "kkchara.headmod.h02-mouth-tongue-final-build-report.v9":
        payload["schema"] = "kkchara.headmod.h02-mouth-tongue-final-build-report.v10"
    original_write_json(path, payload)


V9.JOB_SCHEMA = JOB_SCHEMA
V9.CALIBRATION_REVISION = CALIBRATION_REVISION
V9.BUILD_STATUS = BUILD_STATUS
V9.derive_targets = derive_targets
V9.COMMON.write_json = write_json_v10


if __name__ == "__main__":
    V9.main()
