"""Complete Maker head import and engineering export; source objects are never transformed."""
from pathlib import Path
import json,collections
import bpy,numpy as np
from mathutils import Matrix,Vector
from .head_binary import read_mesh,skin_matrix

def import_result(result_path):
    result_path=Path(result_path).resolve();P=result_path.parent
    result=json.loads(result_path.read_text(encoding='utf-8-sig'))
    if result.get('schema')!='kkchara.head-cut-fit-result.v1' or not result.get('completeHead'):
        raise ValueError('A completed head-fit result is required')
    if bpy.context.mode!='OBJECT':raise ValueError('Return to Object Mode before importing the head')
    for filename in ['head-fit-engineering.blend','head-fit-complete.fbx','head-fit-pupils.fbx','head-fit-engineering-report.json']:
        if (P/filename).exists():raise FileExistsError('Engineering export already exists: '+str(P/filename))
    job=json.loads(Path(result['jobPath']).read_text(encoding='utf-8-sig'))
    capture=Path(result['completeHead']);S=json.loads(capture.read_text(encoding='utf-8-sig'))
    if S.get('schema')!='kkchara.maker-head-complete.v2':raise ValueError('Unsupported head capture schema')
    if capture.parent!=P:raise ValueError('Keep result, complete capture and binary files together')
    C=np.array([[-1.,0,0],[0,0,-1.],[0,1.,0]]);C4=np.eye(4);C4[:3,:3]=C
    T=dict(unityToBlender=C.tolist(),translation=job.get('sourceWorldTranslation',[0,0,0]))
    FIT=dict(capture=capture.name,regions={'neck':job['fixedNeckIndices']})
    selected=list(bpy.context.selected_objects);active=bpy.context.view_layer.objects.active
    for obj in selected:obj.select_set(False)
    scene=bpy.context.scene;scene.unit_settings.system='METRIC';scene.unit_settings.scale_length=1
    col=bpy.data.collections.new('KKLive_HeadCutFit_COMPLETE');scene.collection.children.link(col)
    arm=bpy.data.objects.new('Armature',bpy.data.armatures.new('Maker_fitted_native_skeleton'));col.objects.link(arm);arm.show_in_front=True
    bpy.context.view_layer.objects.active=arm;arm.select_set(True);bpy.ops.object.mode_set(mode='EDIT');bn={}
    for b in S['bones']:
        assert b['name'] not in [a.name for a in bn.values()]
        eb=arm.data.edit_bones.new(b['name']);M=np.array(b['toHead']).reshape(4,4);head=C@M[:3,3];direction=C@M[:3,:3]@np.array([0,.008,0]);eb.head=head;eb.tail=head+direction;eb.align_roll(Vector(C@M[:3,:3]@np.array([0,0,1])));bn[b['path']]=eb
    for b in S['bones']:
        if b['parent'] in bn:bn[b['path']].parent=bn[b['parent']]
    bpy.ops.object.mode_set(mode='OBJECT');bone_names={b['path']:b['name'] for b in S['bones']}
    materials={};records=[];max_skin=0;total_frames=0
    def material(data,name):
        key=json.dumps(data,sort_keys=True) if data else name
        if key in materials:return materials[key]
        mat=bpy.data.materials.new(name);mat.use_nodes=True;bs=mat.node_tree.nodes.get('Principled BSDF');bs.inputs['Roughness'].default_value=.65
        if data:
            mat['UnityShader']=data['shader'];mat['UnityMaterialRecord']=json.dumps(data,ensure_ascii=False)
            color=next((x['value'] for x in data['colors'] if x['property']=='_Color'),[.65,.58,.55,1]);bs.inputs['Base Color'].default_value=(*color[:3],1)
            tex=next((x for x in data['textures'] if x['property']=='_MainTex'),None)
            if tex:
                img=bpy.data.images.load(str(P/tex['file']),check_existing=True);img.pack();node=mat.node_tree.nodes.new('ShaderNodeTexImage');node.image=img
                mat.node_tree.links.new(node.outputs['Color'],bs.inputs['Base Color'])
                if any(x in data['shader'].lower() for x in ['alpha','eye','mayuge','namida','line']):
                    mat.node_tree.links.new(node.outputs['Alpha'],bs.inputs['Alpha']);mat.surface_render_method='DITHERED'
        materials[key]=mat;return mat
    for rec in S['meshes']:
        d=read_mesh(P/rec['file']);skin=skin_matrix(S,rec,d);neutral=np.array(rec['bakedVertices']).reshape(-1,3)
        calc=np.einsum('nij,nj->ni',skin[:,:3,:3],d['vertices'])+skin[:,:3,3];error=np.max(np.linalg.norm(calc-neutral,axis=1));max_skin=max(max_skin,float(error));assert error<1e-6,(rec['name'],error)
        verts=neutral@C.T;tris=[];matids=[]
        for index,sub in enumerate(d['triangles']):
            tri=sub.reshape(-1,3)[:,::-1];tris.extend(tri.tolist());matids.extend([index]*len(tri))
        mesh=bpy.data.meshes.new(rec['name']);mesh.from_pydata(verts.tolist(),[],tris);mesh.update();obj=bpy.data.objects.new(rec['name']+'_0',mesh);col.objects.link(obj);obj.parent=arm
        for slot,name in enumerate(rec['materials']):mesh.materials.append(material(rec['materialData'][slot],name))
        mesh.polygons.foreach_set('material_index',matids);mesh.polygons.foreach_set('use_smooth',[True]*len(mesh.polygons))
        loops=np.array([v.vertex_index for v in mesh.loops])
        for channel,uv in enumerate(d['uv']):
            if not len(uv):continue
            layer=mesh.uv_layers.new(name='map'+str(channel));layer.data.foreach_set('uv',uv[loops,:2].ravel())
            if np.max(np.abs(uv[:,2:]))>0:
                attr=mesh.attributes.new('UNITY_UV'+str(channel)+'_ZW','FLOAT2','POINT');attr.data.foreach_set('vector',uv[:,2:].ravel())
        if len(d['colors']):
            layer=mesh.color_attributes.new(name='UnityVertexColor',type='FLOAT_COLOR',domain='POINT');layer.data.foreach_set('color',d['colors'].ravel())
        if len(d['normals']):
            normal=np.einsum('nij,nj->ni',skin[:,:3,:3],d['normals'])@C.T;normal/=np.maximum(np.linalg.norm(normal,axis=1,keepdims=True),1e-15);mesh.normals_split_custom_set_from_vertices(normal.tolist())
        for path in rec['bones']:obj.vertex_groups.new(name=bone_names[path])
        for v in range(len(verts)):
            for i,w in zip(d['weightIndices'][v],d['weights'][v]):
                if w>0:obj.vertex_groups[int(i)].add([v],float(w),'ADD')
        modifier=obj.modifiers.new('Native fitted rest binding','ARMATURE');modifier.object=arm
        obj['originalRenderer']=rec['name'];obj['originalActive']=rec['active'];obj['originalEnabled']=rec['enabled'];obj['rawCaptureFile']=rec['file'];obj['originalRootBone']=rec['rootBone']
        obj['fitGeometry']='Native sliders + ABMX baked into new rest basis; source geometry is not modified'
        if d['shapes']:
            obj.shape_key_add(name='Basis')
            for shape in d['shapes']:
                assert len(shape['frames'])==1,'Multi-frame shape requires explicit Blender driver conversion; raw frames remain preserved'
                f=shape['frames'][0];delta=np.einsum('nij,nj->ni',skin[:,:3,:3],f['positions'])@C.T
                key=obj.shape_key_add(name=shape['name']);key.data.foreach_set('co',(verts+delta).ravel());key.value=0;total_frames+=1
            obj.data.shape_keys['UnityFrameWeights']=json.dumps({x['name']:[f['weight'] for f in x['frames']] for x in d['shapes']})
        # Lower open-edge candidates aid inspection; they are not an anatomically certified neck root.
        if rec['name']=='cf_O_face':
            edges=collections.Counter(e for face in mesh.polygons for e in face.edge_keys);boundary=sorted({i for e,n in edges.items() if n==1 for i in e});low=[i for i in boundary if verts[i,2]<-.015]
            group=obj.vertex_groups.new(name='REVIEW_neck_boundary_candidates');group.add(low,1,'REPLACE')
            obj['neckBoundaryCandidateIndices']=json.dumps(low);obj['neckTopology']='Uncut original native head boundary; review group contains lower boundary candidates, not a certified native neck root or an approved cut'
            fixed=FIT['regions']['neck'];group=obj.vertex_groups.new(name='NATIVE_NECK_ROOT_FIXED');group.add(fixed,1,'REPLACE')
            obj['fixedNativeNeckRootIndices']=json.dumps(fixed);obj['neckTopology']='Original native neck boundary indices from the qualified topology profile; no cut or weld'
        obj.hide_render=not(rec['active'] and rec['enabled']) or rec['name'].startswith('Highlight_')
        records.append(dict(object=obj.name,sourceRenderer=rec['name'],vertices=len(verts),triangles=len(tris),shapeKeys=len(d['shapes']),uvChannels=[len(u) for u in d['uv']],boneGroups=len(rec['bones']),active=rec['active'],enabled=rec['enabled'],skinReconstructionMaxM=float(error)))
    arm['capture']=FIT['capture'];arm['unityToBlender']=json.dumps(T['unityToBlender']);arm['sourceWorldTranslation']=T['translation']
    arm['sourceLabel']=job.get('sourceLabel','');arm['reviewStatus']='CUT_FIT_INPUT_PENDING_VISUAL';arm['geometrySpace']='cf_j_head local, Blender meters'
    bpy.context.view_layer.update()
    for area in bpy.context.screen.areas:
        if area.type=='VIEW_3D':
            area.spaces.active.region_3d.view_distance=.45;area.spaces.active.region_3d.view_location=Vector((0,0,.075));area.spaces.active.clip_start=.001
    engineering_scene=bpy.data.scenes.new('Maker_head_cut_fit_engineering')
    engineering_scene.unit_settings.system='METRIC';engineering_scene.unit_settings.scale_length=1
    engineering_scene.collection.children.link(col)
    # Materialize the new scene's view-layer bases before Blender 5.2 copies it.
    engineering_scene.view_layers[0].update()
    bpy.data.libraries.write(str(P/'head-fit-engineering.blend'),{engineering_scene},fake_user=True,compress=True)
    bpy.data.scenes.remove(engineering_scene)
    def export(path,only_pupils=False):
        bpy.ops.object.select_all(action='DESELECT');arm.select_set(True);bpy.context.view_layer.objects.active=arm
        for obj in col.objects:
            if obj.type=='MESH' and (not only_pupils or obj.get('originalRenderer') in ['cf_Ohitomi_L02','cf_Ohitomi_R02']):obj.select_set(True)
        bpy.ops.export_scene.fbx(filepath=str(path),use_selection=True,object_types={'ARMATURE','MESH'},use_mesh_modifiers=False,add_leaf_bones=False,bake_anim=False,axis_forward='-Z',axis_up='Y',path_mode='COPY',embed_textures=True,apply_scale_options='FBX_SCALE_UNITS',use_custom_props=True)
    export(P/'head-fit-complete.fbx');export(P/'head-fit-pupils.fbx',True)
    report=dict(schema='kkchara.maker-head-engineering-export.v1',capture=FIT['capture'],meshes=records,bones=len(S['bones']),totalShapeFrames=total_frames,skinReconstructionMaxM=max_skin,sourceScale=[1,1,1],sourceGeometryEdited=False,neck='Complete original native head/neck, uncut, with boundary review group',pupils='Independent L02/R02 meshes and separate skinned FBX',materialLimit='FBX uses a PBR preview; native Shader Forge and plugin shader behavior are retained as metadata/card, not reproduced by FBX',binaryCapture='All source vertex normals/tangents, all shape delta normals/tangents, original binding matrices, 4 UV channels including absent channels, and current renderer flags retained in raw capture')
    (P/'head-fit-engineering-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print('EXPORT_COMPLETE',len(records),len(S['bones']),total_frames,max_skin)
    arm.location=Vector(T['translation'])
    for obj in col.objects:
        if obj.type=='MESH':obj.hide_set(not(obj['originalActive'] and obj['originalEnabled']) or obj['originalRenderer'].startswith('Highlight_'))
    for obj in list(bpy.context.selected_objects):obj.select_set(False)
    for obj in selected:obj.select_set(True)
    if active is not None:bpy.context.view_layer.objects.active=active
    return report
