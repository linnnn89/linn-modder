"""Read FBX model transforms without importing a scene or changing source files.

Run with Blender --background --python this_script -- input.fbx output.json.
The normalized matrices explicitly remove the measured Armature root scale.
They are for RAW-LOCAL morph deltas only. SB3's already-baked base positions
only need division by that scale and must not receive the matrix again.
"""
import json
import math
import sys
from pathlib import Path

from io_scene_fbx import parse_fbx
from mathutils import Euler, Matrix, Vector


def properties(element):
    return {
        p.props[0].decode(): [v.decode() if isinstance(v, bytes) else v for v in p.props[4:]]
        for container in element.elems if container.id == b"Properties70"
        for p in container.elems if p.id == b"P"
    }


def rows(matrix):
    return [list(row) for row in matrix]


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    source, output = map(Path, args)
    if output.exists():
        raise RuntimeError("Refusing to overwrite transform inspection: " + str(output))
    root, version = parse_fbx.parse(str(source))
    globals_ = properties(next(e for e in root.elems if e.id == b"GlobalSettings"))
    objects = next(e for e in root.elems if e.id == b"Objects")
    connections = next(e for e in root.elems if e.id == b"Connections")
    elements = {e.props[0]: e for e in objects.elems if e.id == b"Model"}
    names = {key: e.props[1].split(b"\x00", 1)[0].decode() for key, e in elements.items()}
    parents = {
        e.props[1]: e.props[2]
        for e in connections.elems
        if e.id == b"C" and e.props[0] == b"OO" and e.props[1] in elements
        and (e.props[2] in elements or e.props[2] == 0)
    }
    local, raw = {}, {}
    for key, element in elements.items():
        p = properties(element)
        # This read-only extractor is scoped to the current native Blender FBX.
        # Stop instead of guessing if an imported file uses unsupported pivots.
        for prop in ("RotationOffset", "RotationPivot", "ScalingOffset", "ScalingPivot",
                     "PreRotation", "PostRotation", "GeometricTranslation", "GeometricRotation"):
            if any(abs(x) > 1e-10 for x in p.get(prop, [0, 0, 0])):
                raise RuntimeError(f"Unsupported nonzero {prop} on {names[key]}")
        if p.get("GeometricScaling", [1, 1, 1]) != [1, 1, 1]:
            raise RuntimeError("Unsupported geometric scaling on " + names[key])
        if p.get("RotationOrder", [0])[0] != 0:
            raise RuntimeError("Expected XYZ Euler order on " + names[key])
        location = p.get("Lcl Translation", [0, 0, 0])
        rotation = p.get("Lcl Rotation", [0, 0, 0])
        scale = p.get("Lcl Scaling", [1, 1, 1])
        local[key] = Matrix.LocRotScale(
            Vector(location), Euler(tuple(math.radians(v) for v in rotation), "XYZ"),
            Vector(scale))
        raw[key] = dict(translation=location, rotation_degrees_xyz=rotation, scale=scale)
    world = {}

    def global_matrix(key):
        if key not in world:
            parent = parents.get(key, 0)
            world[key] = (global_matrix(parent) @ local[key]) if parent else local[key].copy()
        return world[key]

    rig_id = next(key for key, name in names.items() if name == "Armature")
    rig_scale = global_matrix(rig_id).to_scale()
    factor = sum(rig_scale) / 3
    if factor <= 0 or max(abs(v - factor) for v in rig_scale) > factor * 1e-6:
        raise RuntimeError("Expected positive uniform scene root scale")
    target_names = ("Face", "mayuge", "cf_Ohitomi_L02_0", "cf_Ohitomi_R02_0")
    result = dict(source=str(source), fbx_version=version, global_settings=globals_,
                  armature_root=names[rig_id], armature_scale=list(rig_scale),
                  measured_export_to_donor_scale=factor,
                  matrix_layout="row-major JSON, column-vector multiplication; transpose for SlimDX",
                  base_position_rule="SB3 base positions already baked: divide XYZ by measured scale only",
                  morph_delta_rule="multiply RAW LOCAL position delta by normalized_linear once; no translation",
                  models={})
    for key, name in names.items():
        if name not in target_names:
            continue
        matrix = global_matrix(key)
        normalized = Matrix.Scale(1 / factor, 4) @ matrix
        linear = normalized.to_3x3()
        sample = Vector((0, 0.03 / 1.192102313041687, 0))
        result["models"][name] = dict(
            model_id=key, parent=names.get(parents.get(key, 0), "<scene>"),
            raw_properties=raw[key], local_matrix=rows(local[key]), global_matrix=rows(matrix),
            normalized_matrix=rows(normalized), normalized_linear=rows(linear),
            raw_local_y_sample=list(sample), normalized_y_sample=list(linear @ sample))
    if set(result["models"]) != set(target_names):
        raise RuntimeError("Missing exported mesh model(s)")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("FBX_TRANSFORM_INSPECTION " + str(output))
    print(json.dumps({"scale": factor, "models": {
        name: {"parent": model["parent"], "linear": model["normalized_linear"],
               "sample_delta": model["normalized_y_sample"]}
        for name, model in result["models"].items()}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
