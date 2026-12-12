"""Read explicit objects and UV layers in a background Blender process; never save blend."""
import json
import sys
from pathlib import Path

import bpy


def main():
    recipe_path, output_path = sys.argv[sys.argv.index('--') + 1:]
    cfg = json.loads(Path(recipe_path).read_text(encoding='utf-8-sig'))
    output = Path(output_path)
    if output.exists():
        raise FileExistsError(output)
    result = {'blend': bpy.data.filepath, 'objects': {}}
    for spec in cfg['geometrySource']['objects']:
        name = spec['name']
        obj = bpy.data.objects.get(name)
        if obj is None or obj.type != 'MESH':
            raise ValueError('Mesh object missing: ' + name)
        mesh = obj.data
        uv = mesh.uv_layers.get(spec['uvLayer'])
        if uv is None:
            raise ValueError('Explicit UV layer missing: ' + name + '/' + spec['uvLayer'])
        mesh.calc_loop_triangles()
        basis = mesh.shape_keys.key_blocks[0].data if mesh.shape_keys else mesh.vertices
        triangles = []
        for tri in mesh.loop_triangles:
            material = mesh.materials[tri.material_index] if tri.material_index < len(mesh.materials) else None
            if material is None:
                raise ValueError('Triangle has no material: ' + name)
            triangles.append({'vertices': list(tri.vertices), 'polygon': tri.polygon_index,
                              'material': material.name, 'uv': [list(uv.data[i].uv) for i in tri.loops]})
        result['objects'][name] = {'world': [list(obj.matrix_world @ p.co) for p in basis],
                                   'triangles': triangles, 'uv_layer': uv.name,
                                   'materials': [m.name if m else None for m in mesh.materials]}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result), encoding='utf-8')
    print('READ_ONLY_UV_EXTRACT', output)


if __name__ == '__main__':
    main()
