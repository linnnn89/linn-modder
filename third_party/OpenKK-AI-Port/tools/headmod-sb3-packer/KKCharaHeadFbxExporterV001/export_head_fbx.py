"""Independent head FBX profile; no P3 clothing job, gate, or runtime import.

P3 reference: KKCharaP3FbxExporterV004 -> V001 export_slot(): background
Blender, explicit selection and native FBX. The head profile is implemented
here independently: scale 100, preserve shape keys, no rig pruning/normalizing.
Never save the loaded source blend. Re-import the emitted FBX in a fresh scene.
"""
import argparse
import json
import re
import sys
import traceback
from pathlib import Path

import bpy
import numpy as np

OBJECTS = ("Armature", "Face", "mayuge", "cf_Ohitomi_L02_0", "cf_Ohitomi_R02_0")
SCALE = 100.0  # FBX dialog Scale, applied exactly once; NOT P3's 0.01.
OPTIONS = dict(
    use_selection=True, object_types={"ARMATURE", "MESH"},
    global_scale=SCALE, apply_unit_scale=True, apply_scale_options="FBX_SCALE_NONE",
    axis_forward="-Z", axis_up="Y", bake_space_transform=False,
    use_mesh_modifiers=False, mesh_smooth_type="OFF", use_triangles=False,
    use_tspace=False, use_armature_deform_only=False, armature_nodetype="NULL",
    add_leaf_bones=False, bake_anim=False, path_mode="RELATIVE", embed_textures=False,
    use_custom_props=False,
)


def require(test, message):
    if not test:
        raise RuntimeError(message)


def values(items, prop, width, dtype=np.float64):
    a = np.empty(len(items) * width, dtype=dtype)
    items.foreach_get(prop, a)
    return a.reshape((-1, width))


def world_points(obj, points):
    m = np.asarray(obj.matrix_world, dtype=np.float64)
    return points @ m[:3, :3].T + m[:3, 3]


def snapshot(obj, bones):
    me = obj.data
    keys = me.shape_keys.key_blocks if me.shape_keys else []
    coords = world_points(obj, values(me.vertices, "co", 3))
    normals = values(me.corner_normals, "vector", 3)
    normals = normals @ np.linalg.inv(np.asarray(obj.matrix_world)[:3, :3])
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-20)
    return dict(
        vertices=len(me.vertices), polygons=len(me.polygons), coords=coords,
        shape_keys={k.name: world_points(obj, values(k.data, "co", 3)) for k in keys[1:]},
        uv={u.name: values(u.data, "uv", 2) for u in me.uv_layers},
        materials=[m.name if m else None for m in me.materials],
        material_indices=values(me.polygons, "material_index", 1, np.int32),
        loop_vertices=values(me.loops, "vertex_index", 1, np.int32),
        polygon_sizes=values(me.polygons, "loop_total", 1, np.int32),
        normals=normals,
        bone_weights=[{obj.vertex_groups[g.group].name: float(g.weight)
                       for g in v.groups if g.weight > 0 and obj.vertex_groups[g.group].name in bones}
                      for v in me.vertices],
        helper_groups=[g.name for g in obj.vertex_groups if g.name not in bones],
    )


def safe_name(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', Path(name).stem).rstrip(' .') or 'image'


def prepare_material_handoff(objects, folder):
    """Export used image assets. Adapt known MMD base maps only in RAM.

    FBX cannot serialize MMD node groups. Keep names and per-face assignments;
    export a simple base-color/alpha preview, retaining all original image roles
    in the report for the subsequent SB3 material assignment step.
    """
    folder.mkdir()
    materials = list(dict.fromkeys(slot.material for obj in objects if obj.type == 'MESH'
                                  for slot in obj.material_slots if slot.material))
    exported, material_info = {}, []
    for material in materials:
        nodes = material.node_tree.nodes if material.node_tree else []
        image_nodes = [(n.name, n.image) for n in nodes if n.type == 'TEX_IMAGE' and n.image]
        for node_name, img in image_nodes:
            if img.name in exported:
                continue
            require(img.source in {'FILE', 'GENERATED'}, f'Unsupported image source: {img.name}: {img.source}')
            path = folder / (safe_name(img.name) + '.png')
            if path.name in {Path(p).name for p in exported.values()}:
                path = folder / (safe_name(img.name) + f'_{len(exported)}.png')
            copy = img.copy()
            copy.file_format = 'PNG'
            copy.save(filepath=str(path), save_copy=True)
            bpy.data.images.remove(copy)
            require(path.is_file() and path.stat().st_size > 0, f'Image export failed: {path}')
            exported[img.name] = str(path)
        mmd = material.node_tree.nodes.get('mmd_base_tex') if material.node_tree else None
        base_image = mmd.image if mmd and mmd.image else None
        if not base_image:
            for node in nodes:
                if node.type == 'BSDF_PRINCIPLED':
                    links = node.inputs['Base Color'].links
                    if links and links[0].from_node.type == 'TEX_IMAGE':
                        base_image = links[0].from_node.image
        info = dict(name=material.name, temporary_mmd_base_adapter=bool(mmd and mmd.image),
                    base_color_file=exported.get(base_image.name) if base_image else None,
                    images=[dict(node=n, image=i.name, file=exported[i.name]) for n, i in image_nodes])
        if mmd and mmd.image:
            base_image = mmd.image
            color = tuple(material.diffuse_color)
            material.node_tree.nodes.clear()
            output = material.node_tree.nodes.new('ShaderNodeOutputMaterial')
            bsdf = material.node_tree.nodes.new('ShaderNodeBsdfPrincipled')
            bsdf.inputs['Base Color'].default_value = color
            bsdf.inputs['Roughness'].default_value = 1.0
            tex = material.node_tree.nodes.new('ShaderNodeTexImage')
            tex.image = base_image
            uv = material.node_tree.nodes.new('ShaderNodeUVMap')
            users = [o for o in objects if o.type == 'MESH' and
                     any(s.material == material for s in o.material_slots)]
            # Use the render UV, not whichever UV happens to be selected in the UI.
            uv_names = {u.name for o in users for u in o.data.uv_layers if u.active_render}
            require(len(uv_names) == 1, f'{material.name}: ambiguous active UV for MMD base map')
            uv.uv_map = next(iter(uv_names))
            links = material.node_tree.links
            links.new(uv.outputs['UV'], tex.inputs['Vector'])
            links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
            links.new(tex.outputs['Alpha'], bsdf.inputs['Alpha'])
            links.new(bsdf.outputs['BSDF'], output.inputs['Surface'])
        material_info.append(info)
    # Make native FBX reference the exported files, never the old absolute paths.
    for name, path in exported.items():
        img = bpy.data.images.get(name)
        # Packed data remains in memory; changing filepath here is staging-only.
        img.filepath = path
        img.filepath_raw = path
    return material_info


def roundtrip(fbx, before, bone_rest, unit_length, materials):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(fbx), global_scale=1.0,
                             use_custom_normals=True, use_anim=False,
                             automatic_bone_orientation=False, ignore_leaf_bones=False)
    meshes = {o.name: o for o in bpy.context.scene.objects if o.type == 'MESH'}
    rigs = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE']
    require(set(meshes) == set(before), f'Unexpected FBX mesh selection: {list(meshes)}')
    require(len(rigs) == 1, f'Expected one exported armature, got {len(rigs)}')
    rig = rigs[0]
    bone_names = set(bone_rest)
    require(set(rig.data.bones.keys()) == bone_names, 'Exported bone set changed')
    actual = {}
    expected_multiplier = SCALE * unit_length
    bone_head_error = 0.0
    for bone in rig.data.bones:
        source_bone = bone_rest[bone.name]
        require((bone.parent.name if bone.parent else None) == source_bone['parent'],
                f'{bone.name}: bone parent changed')
        head = np.asarray(rig.matrix_world @ bone.head_local) / expected_multiplier
        bone_head_error = max(bone_head_error, float(np.max(np.abs(head - source_bone['head']))))
    require(bone_head_error < 3e-6, f'Bone rest head error: {bone_head_error}')
    for info in materials:
        if not info['base_color_file']:
            continue
        mat = bpy.data.materials.get(info['name'])
        require(mat and mat.node_tree, f'Missing imported material: {info["name"]}')
        images = [n.image for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image]
        paths = [Path(bpy.path.abspath(img.filepath)).resolve() for img in images]
        target = Path(info['base_color_file']).resolve()
        require(target in paths and target.is_file(), f'{info["name"]}: missing FBX base image {target}')
    for name, source in before.items():
        obj = meshes[name]
        mods = [m for m in obj.modifiers if m.type == 'ARMATURE']
        require(len(mods) == 1 and mods[0].object == rig, f'{name}: missing skin binding')
        result = snapshot(obj, bone_names)
        for field in ('vertices', 'polygons', 'materials'):
            require(source[field] == result[field], f'{name}: {field} changed')
        for field in ('loop_vertices', 'polygon_sizes', 'material_indices'):
            require(np.array_equal(source[field], result[field]), f'{name}: {field} changed')
        require(list(source['shape_keys']) == list(result['shape_keys']), f'{name}: Shape Key names/order changed')
        require(list(source['uv']) == list(result['uv']), f'{name}: UV names/order changed')
        pos_error = float(np.max(np.abs(result['coords'] / expected_multiplier - source['coords'])))
        require(pos_error < 3e-6, f'{name}: wrong scale/geometry, normalized error {pos_error}')
        key_error = max((float(np.max(np.abs(result['shape_keys'][k] / expected_multiplier - v)))
                         for k, v in source['shape_keys'].items()), default=0.0)
        require(key_error < 3e-6, f'{name}: Shape Key coordinate error {key_error}')
        uv_error = max((float(np.max(np.abs(result['uv'][k] - v))) for k, v in source['uv'].items()), default=0.0)
        require(uv_error < 1e-6, f'{name}: UV coordinate error {uv_error}')
        normal_error = float(np.max(np.abs(source['normals'] - result['normals'])))
        require(normal_error < 2e-3, f'{name}: corner normal error {normal_error}')
        weight_error = 0.0
        for a, b in zip(source['bone_weights'], result['bone_weights']):
            require(a.keys() == b.keys(), f'{name}: bone influences changed')
            weight_error = max(weight_error, max((abs(a[g] - b[g]) for g in a), default=0.0))
        require(weight_error < 1e-6, f'{name}: bone weight error {weight_error}')
        src_size = np.ptp(source['coords'], axis=0)
        dst_size = np.ptp(result['coords'], axis=0)
        actual[name] = dict(vertices=result['vertices'], polygons=result['polygons'],
                            non_basis_keys=len(result['shape_keys']), uv=list(result['uv']),
                            materials=result['materials'], source_world_size=src_size.tolist(),
                            imported_world_size=dst_size.tolist(), measured_size_ratio=(dst_size/src_size).tolist(),
                            normalized_position_error=pos_error, normalized_key_error=key_error,
                            uv_error=uv_error, world_normal_error=normal_error, bone_weight_error=weight_error)
    return dict(status='PASS', armature=rig.name, bone_count=len(bone_names),
                bone_head_error=bone_head_error, base_color_texture_paths='PASS',
                expected_world_multiplier=expected_multiplier,
                total_non_basis_keys=sum(v['non_basis_keys'] for v in actual.values()), meshes=actual)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    source = Path(bpy.data.filepath).resolve()
    fbx = Path(args.output).resolve()
    require(source.is_file() and source.suffix.lower() == '.blend', 'Load an existing .blend first')
    require(fbx.suffix.lower() == '.fbx', 'Output must end in .fbx')
    report_path = fbx.with_suffix('.report.json')
    texture_folder = fbx.parent / (fbx.stem + '.textures')
    for path in (fbx, report_path, texture_folder):
        require(not path.exists(), f'Refusing overwrite: {path}')
    fbx.parent.mkdir(parents=True, exist_ok=True)
    report = dict(tool='KKCharaHeadFbxExporterV001', source=str(source), output=str(fbx),
                  status='RUNNING', source_blend_saved=False,
                  options={k: sorted(v) if isinstance(v, set) else v for k, v in OPTIONS.items()},
                  warnings=['Blender round-trip is NOT SB3/donor scale or in-game acceptance.',
                            'MMD toon/sphere shaders are not FBX shaders; assign KK materials in SB3.',
                            'Non-bone helper groups stay in the source blend; FBX skin only carries actual bones.'])
    try:
        if bpy.context.object and bpy.context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        objects = [bpy.context.scene.objects.get(n) for n in OBJECTS]
        require(all(objects), f'Missing standard objects: {[n for n, o in zip(OBJECTS, objects) if o is None]}')
        rig = objects[0]
        require(rig.type == 'ARMATURE', 'Armature must be an armature object')
        require(rig.parent is None, 'Official armature must be a scene root')
        bones = set(rig.data.bones.keys())
        require('cf_J_FaceBase' in bones, 'Official rig lacks cf_J_FaceBase')
        # Export rest geometry, not the live UI expression/pose. Source disk stays untouched.
        rig.data.pose_position = 'REST'
        for obj in objects[1:]:
            require(obj.type == 'MESH' and obj.parent == rig, f'{obj.name}: expected mesh under Armature')
            mods = [m for m in obj.modifiers if m.type == 'ARMATURE']
            require(len(mods) == 1 and mods[0].object == rig, f'{obj.name}: incorrect Armature modifier')
            require(not any(m.type != 'ARMATURE' and (m.show_viewport or m.show_render) for m in obj.modifiers),
                    f'{obj.name}: active non-armature modifier needs explicit preparation before export')
            if obj.data.shape_keys:
                require(obj.data.shape_keys.use_relative, f'{obj.name}: absolute Shape Keys unsupported')
                for key in obj.data.shape_keys.key_blocks:
                    key.value = 0.0
                obj.active_shape_key_index = 0
                obj.show_only_shape_key = False
        for obj in bpy.context.view_layer.objects:
            obj.select_set(False)
        for obj in objects:
            obj.hide_viewport = False
            obj.hide_select = False
            obj.hide_set(False)
            obj.select_set(True)
        bpy.context.view_layer.objects.active = bpy.data.objects['Face']
        bpy.context.view_layer.update()
        require(set(o.name for o in bpy.context.selected_objects) == set(OBJECTS), 'Selection differs from whitelist')
        unit = bpy.context.scene.unit_settings
        unit_length = unit.scale_length if unit.system != 'NONE' else 1.0
        report.update(selected=list(OBJECTS), active='Face', scene_unit_length=unit_length,
                      expected_import_multiplier=SCALE * unit_length)
        before = {o.name: snapshot(o, bones) for o in objects[1:]}
        bone_rest = {b.name: dict(parent=b.parent.name if b.parent else None,
                                  head=np.asarray(rig.matrix_world @ b.head_local)) for b in rig.data.bones}
        report['non_bone_helper_groups_not_in_fbx_skin'] = {n: v['helper_groups'] for n, v in before.items()}
        report['materials'] = prepare_material_handoff(objects, texture_folder)
        result = bpy.ops.export_scene.fbx(filepath=str(fbx), **OPTIONS)
        require('FINISHED' in result and fbx.is_file(), 'Native FBX export failed')
        report['roundtrip'] = roundtrip(fbx, before, bone_rest, unit_length, report['materials'])
        report['status'] = 'PASS'
        print('HEAD_FBX_PASS', str(fbx), 'keys=', report['roundtrip']['total_non_basis_keys'])
    except Exception:
        report['status'] = 'FAIL'
        report['error'] = traceback.format_exc()
        raise
    finally:
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
