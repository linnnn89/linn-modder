"""Blender background: read configured FBX model matrices without importing it."""
import importlib.util
import json
import math
import sys
from pathlib import Path

from io_scene_fbx import parse_fbx
from mathutils import Euler, Matrix, Vector


def main():
    job_path, output = map(Path, sys.argv[sys.argv.index("--") + 1:])
    if output.exists():
        raise ValueError("Refusing existing transform output")
    job = json.loads(job_path.read_text(encoding="utf-8-sig"))
    backend = job["backend"]
    source = Path(job["inputs"]["fbx"])
    legacy = Path(__file__).resolve().parent.parent / "KKCharaHeadSb3BuilderV001" / "inspect_fbx_model_transforms.py"
    spec = importlib.util.spec_from_file_location("accepted_fbx_helpers", legacy)
    helpers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helpers)
    root, version = parse_fbx.parse(str(source))
    objects = next(e for e in root.elems if e.id == b"Objects")
    links = next(e for e in root.elems if e.id == b"Connections")
    elements = {e.props[0]: e for e in objects.elems if e.id == b"Model"}
    names = {key: e.props[1].split(b"\x00", 1)[0].decode() for key, e in elements.items()}
    parents = {e.props[1]: e.props[2] for e in links.elems
               if e.id == b"C" and e.props[0] == b"OO" and e.props[1] in elements
               and (e.props[2] in elements or e.props[2] == 0)}
    local, world = {}, {}
    for key, element in elements.items():
        p = helpers.properties(element)
        for prop in ("RotationOffset", "RotationPivot", "ScalingOffset", "ScalingPivot",
                     "PreRotation", "PostRotation", "GeometricTranslation", "GeometricRotation"):
            if any(abs(x) > 1e-10 for x in p.get(prop, [0, 0, 0])):
                raise ValueError(f"Unsupported nonzero {prop} on {names[key]}")
        if p.get("GeometricScaling", [1, 1, 1]) != [1, 1, 1] or p.get("RotationOrder", [0])[0] != 0:
            raise ValueError("Unsupported FBX transform mode: " + names[key])
        local[key] = Matrix.LocRotScale(Vector(p.get("Lcl Translation", [0, 0, 0])),
            Euler(tuple(math.radians(v) for v in p.get("Lcl Rotation", [0, 0, 0])), "XYZ"),
            Vector(p.get("Lcl Scaling", [1, 1, 1])))

    def matrix(key):
        if key not in world:
            parent = parents.get(key, 0)
            world[key] = matrix(parent) @ local[key] if parent else local[key].copy()
        return world[key]

    rig_ids = [key for key, name in names.items() if name == backend["rigRoot"]]
    if len(rig_ids) != 1:
        raise ValueError("Expected exactly one configured rig root")
    scale = matrix(rig_ids[0]).to_scale()
    factor = sum(scale) / 3
    if factor <= 0 or not math.isfinite(factor) or max(abs(v-factor) for v in scale) > factor * 1e-6:
        raise ValueError("Expected uniform positive root scale")
    targets = [m["source"] for m in backend["meshes"]]
    result = {"source": str(source), "fbx_version": version, "armature_root": backend["rigRoot"],
              "measured_export_to_donor_scale": factor,
              "matrix_layout": "column-vector rows; transpose for SlimDX", "models": {}}
    for target in targets:
        matches = [key for key, name in names.items() if name == target]
        if len(matches) != 1:
            raise ValueError("Expected exactly one configured FBX mesh: " + target)
        normalized = Matrix.Scale(1 / factor, 4) @ matrix(matches[0])
        result["models"][target] = {"normalized_matrix": helpers.rows(normalized),
                                     "normalized_linear": helpers.rows(normalized.to_3x3())}
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("HEAD_JOB_TRANSFORMS_READY " + str(output))


if __name__ == "__main__":
    main()
