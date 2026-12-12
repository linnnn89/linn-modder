"""Build V011 with the two ray-identified mouth-lining leak triangles restored to recipe strength."""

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
V9 = load_module(SCRIPT_DIRECTORY / "build_h02_mouth_tongue_final_v009.py", "h02_v011_v9")

JOB_SCHEMA = "kkchara.headmod.h02-mouth-tongue-final-job.v11"
CALIBRATION_REVISION = "MOUTH_TONGUE_RECIPE_AND_SPATIAL_CALIBRATION_V011"
BUILD_STATUS = "CANDIDATE_H02_V011_MOUTH_TONGUE_FORMAL_RENDER_FRESH_OPEN_READY_FOR_USER_REVIEW_NOT_SB3_ACCEPTED"


def derive_targets(face, config: dict):
    targets, report = V9.V8.derive_targets(face, config)
    basis = V9.COMMON.key_coordinates(face.data.shape_keys.key_blocks["Basis"])
    source_f24 = V9.COMMON.key_coordinates(
        face.data.shape_keys.key_blocks["kuti_face.f24_optongue_op_0"]
    )
    leak_vertices = np.asarray(config["mouthInteriorLeakVertices"], dtype=np.int64)
    if len(leak_vertices) != int(config["expectedMouthInteriorLeakVertices"]):
        raise RuntimeError(f"Unexpected V011 mouth-lining leak count: {len(leak_vertices)}")
    targets["kuti_face.f24_optongue_op_0"][leak_vertices] = (
        basis[leak_vertices]
        + float(config["mouthInteriorLeakRecipeGain"])
        * (source_f24[leak_vertices] - basis[leak_vertices])
    )
    report["revision"] = CALIBRATION_REVISION
    report["mouthInteriorLeakCorrection"] = {
        "materialName": config["mouthInteriorMaterialName"],
        "vertexCount": int(len(leak_vertices)),
        "vertices": leak_vertices.tolist(),
        "sourceRecipeGain": float(config["mouthInteriorLeakRecipeGain"]),
        "identifiedBy": "formal profile material-color render plus camera-ray polygon audit",
        "purpose": "keep the two f24 mouth-lining triangles inside the lower lip without changing the central cavity",
    }
    return targets, report


original_write_json = V9.COMMON.write_json


def write_json_v11(path, payload):
    if payload.get("schema") == "kkchara.headmod.h02-mouth-tongue-final-build-report.v9":
        payload["schema"] = "kkchara.headmod.h02-mouth-tongue-final-build-report.v11"
    original_write_json(path, payload)


V9.JOB_SCHEMA = JOB_SCHEMA
V9.CALIBRATION_REVISION = CALIBRATION_REVISION
V9.BUILD_STATUS = BUILD_STATUS
V9.derive_targets = derive_targets
V9.COMMON.write_json = write_json_v11


if __name__ == "__main__":
    V9.main()
