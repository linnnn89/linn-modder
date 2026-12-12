using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Reflection;
using System.Web.Script.Serialization;
using SB3Utility;
using UnityPlugin;
using SlimDX;

namespace KKCharaHeadSb3V001 {
public static class HeadBuilder {
    [Plugin] public static void SaveHeadV001(UnityParser parser,string path) {
        try {
            RefreshGameObjectPointers(parser);
            new Unity3dEditor(parser).SaveUnity3d(Path.GetFullPath(path),false,".unit-y3d",false,true,-1,2,262144);
        }
        catch(Exception ex){Report.ReportLog(ex.ToString());throw;}
    }
    static void RefreshGameObjectPointers(UnityParser p) {
        foreach(var c in p.Cabinet.Components.ToArray())if(c.classID1==UnityClassID.GameObject) {
            var go=(GameObject)Load(c);
            for(int i=0;i<go.m_Component.Count;i++) {
                var row=go.m_Component[i];
                if(row.Value.asset is NotLoaded) {
                    var component=Load(row.Value.asset);
                    if(component!=null)go.m_Component[i]=new KeyValuePair<UnityClassID,PPtr<Component>>(row.Key,new PPtr<Component>(component,p.Cabinet));
                }
            }
        }
        foreach(var mb in p.Cabinet.Components.OfType<MonoBehaviour>().ToArray())RefreshType(mb.Parser.type,p);
    }
    static void RefreshType(UType t,UnityParser p) {
        var ptr=t as UPPtr;
        if(ptr!=null) {
            if(ptr.Value!=null&&ptr.Value.m_FileID==0&&ptr.Value.asset is NotLoaded) {
                var loaded=Load(ptr.Value.asset);
                if(loaded!=null)ptr.Value=new PPtr<UnityPlugin.Object>(loaded,p.Cabinet);
            }
            return;
        }
        var arr=t as Uarray;if(arr!=null&&arr.Value!=null)foreach(var v in arr.Value)RefreshType(v,p);
        foreach(var v in t.Members)RefreshType(v,p);
    }
    static bool Live(Component c,UnityParser p) {
        var n=c as NotLoaded;if(n!=null)c=n.replacement;
        return c!=null&&p.Cabinet.Components.Contains(c);
    }
    static void Require(bool test,string msg){if(!test)throw new InvalidDataException(msg);}
    static Component Load(Component c) {
        var n=c as NotLoaded;
        if(n==null)return c;
        if(n.replacement!=null)return n.replacement;
        // Same type-tree hydration used by the P4.2/template clone code.
        if(n.classID2==UnityClassID.MonoBehaviour) {
            var b=new MonoBehaviour(n.file,n.pathID,n.classID1,n.classID2);
            var parser=n.file.Parser;
            var stream=parser.SourceStream??parser.Uncompressed;
            bool owns=stream==null;if(owns)stream=File.OpenRead(parser.FilePath);
            long previous=stream.Position;
            try {stream.Position=n.offset;b.LoadFrom(stream);}
            finally {if(owns)stream.Dispose();else stream.Position=previous;}
            n.file.ReplaceSubfile(n.file.Components.IndexOf(n),b,n);return b;
        }
        return n.file.LoadComponent(n.pathID);
    }
    static void Write(string path, object value) {
        Directory.CreateDirectory(Path.GetDirectoryName(path));
        var j=new JavaScriptSerializer(); j.MaxJsonLength=int.MaxValue;
        File.WriteAllText(path,j.Serialize(value),new System.Text.UTF8Encoding(false));
    }
    static string Name(Transform t) {return t.m_GameObject.instance.m_Name;}
    static UnityPlugin.Mesh MeshOf(SkinnedMeshRenderer r) {return (UnityPlugin.Mesh)Load(r.m_Mesh.asset);}
    static Matrix Mirror(Matrix m){var x=Matrix.Scaling(-1,1,1);return x*m*x;}
    static UType Member(UType t,string n){return t.Members.FirstOrDefault(v=>v.Name==n);}
    static Uarray ArrayField(UType t,string n){return (Uarray)Member(t,n).Members[0];}
    static Material FindMaterial(UnityParser p,string name) {
        foreach(var c in p.Cabinet.Components.ToArray())if(c.classID1==UnityClassID.Material) {
            var m=(Material)Load(c);if(m.m_Name==name)return m;
        }
        throw new Exception("Material not found: "+name);
    }
    static void SetTexture(Material m,string prop,Texture2D tex) {
        var matches=m.m_SavedProperties.m_TexEnvs.Where(x=>x.Key.name==prop).ToArray();
        Require(matches.Length==1,"Texture property missing: "+m.m_Name+"/"+prop);
        matches[0].Value.m_Texture=new PPtr<Texture2D>(tex,m.file);
    }
    static void ClearTextures(Material m) {
        foreach(var row in m.m_SavedProperties.m_TexEnvs)row.Value.m_Texture=new PPtr<Texture2D>((Texture2D)null);
    }
    static void SetColor(Material m,string prop,Color4 value) {
        var list=m.m_SavedProperties.m_Colors;
        for(int i=0;i<list.Count;i++)if(list[i].Key.name==prop)list[i]=new KeyValuePair<FastPropertyName,Color4>(list[i].Key,value);
    }
    static Texture2D AddTexture(UnityParser p,string path,string name) {
        var input=new ImportedTexture(path);input.Name=name+".png";
        var tex=p.AddTexture(input,false,false);tex.m_Name=name;return tex;
    }
    static Material CloneSpecial(UnityParser donor,UnityParser dest,string name,bool transparent,string transparentPath) {
        var source=FindMaterial(donor,name);
        // Resolve shader before Clone so its serialized dependencies are copied locally.
        if(source.m_Shader.asset!=null)source.m_Shader=new PPtr<Shader>((Shader)Load(source.m_Shader.asset));
        var m=source.Clone(dest.Cabinet,false);ClearTextures(m);
        if(transparent) {
            var tex=AddTexture(dest,transparentPath,"cf_t_hit_alp_zero");
            SetTexture(m,"_MainTex",tex);
            SetColor(m,"_Color",new Color4(0f,1f,1f,1f));
            SetColor(m,"_LineColor",new Color4(0f,0f,0f,0f));
        }
        return m;
    }
    static WorkspaceMesh MeshByName(ImportedEditor w,string n){return w.Meshes.Single(m=>m.Name==n);}
    static WorkspaceMorph MorphByName(ImportedEditor w,string n){return w.Morphs.Single(m=>m.Name.StartsWith(n+" ")||m.Name==n);}
    static Matrix MatrixFrom(object raw) {
        var a=((System.Collections.IEnumerable)raw).Cast<object>().Select(Convert.ToSingle).ToArray();
        Require(a.Length==16,"Expected 16 row-major matrix values");
        return new Matrix{M11=a[0],M12=a[1],M13=a[2],M14=a[3],M21=a[4],M22=a[5],M23=a[6],M24=a[7],M31=a[8],M32=a[9],M33=a[10],M34=a[11],M41=a[12],M42=a[13],M43=a[14],M44=a[15]};
    }
    static void NormalizeWorkspace(ImportedEditor w,string transformPath) {
        var j=new JavaScriptSerializer();j.MaxJsonLength=int.MaxValue;
        var info=j.Deserialize<Dictionary<string,object>>(File.ReadAllText(transformPath));
        float units=Convert.ToSingle(info["measured_export_to_donor_scale"]);
        Require(units>0,"Invalid input unit factor");
        var models=(Dictionary<string,object>)info["models"];
        foreach(var m in w.Meshes)foreach(var s in m.SubmeshList) {
            // The SB3 FBX importer has already baked Basis mesh TRS into positions.
            foreach(var v in s.VertexList)v.Position/=units;
            s.WorldCoords=false;
        }
        foreach(var morph in w.Morphs) {
            string mesh=morph.Name.Contains("[mayuge]")?"mayuge":"Face";
            var model=(Dictionary<string,object>)models[mesh];
            var rows=((System.Collections.IEnumerable)model["normalized_matrix"]).Cast<object>();
            var flat=rows.SelectMany(row=>((System.Collections.IEnumerable)row).Cast<object>()).ToArray();
            Matrix linear=Matrix.Transpose(MatrixFrom(flat));linear.M41=linear.M42=linear.M43=0;
            Matrix normal=Matrix.Transpose(Matrix.Invert(linear));
            // Imported Shape deltas, unlike Basis, remain in raw mesh coordinates.
            foreach(var k in morph.KeyframeList)foreach(var v in k.VertexList) {
                v.Position=Vector3.TransformNormal(v.Position,linear);
                v.Normal=Vector3.TransformNormal(v.Normal,normal);
                Vector3 t=Vector3.TransformNormal(new Vector3(v.Tangent.X,v.Tangent.Y,v.Tangent.Z),linear);
                v.Tangent=new Vector4(t,v.Tangent.W);
            }
        }
        Report.ReportLog("HEAD_UNIT_NORMALIZED units="+units+" basis=divide morph=mesh_linear");
    }
    static int Replace(AnimatorEditor e,WorkspaceMesh mesh,string target) {
        int rid=e.GetMeshRendererId(target);Require(rid>=0,"Renderer missing: "+target);
        e.RemoveMeshRenderer(rid);
        int fid=e.GetFrameId(target);Require(fid>=0,"Target frame missing: "+target);
        Matrix host=Transform.WorldTransform(e.Frames[fid]);
        Require((host-Matrix.Identity).ToArray().All(v=>Math.Abs(v)<1e-5),"Nonidentity target host needs explicit local mapping: "+target);
        foreach(var bone in mesh.BoneList) {
            string leaf=bone.Name.Substring(bone.Name.LastIndexOf('/')+1);
            var t=e.Frames.Single(f=>Name(f)==leaf);
            // Keep donor rest skeleton; build inverse binds in its actual units.
            bone.Matrix=Mirror(host*Matrix.Invert(Transform.WorldTransform(t)));
        }
        int id=e.ReplaceMeshRenderer(mesh,fid,false,"Replace","Replace",false);
        Require(id>=0,"ReplaceMeshRenderer failed: "+target);
        e.CalculateNormals(id,-1);e.CalculateTangents(id);
        var r=(SkinnedMeshRenderer)e.Meshes[id];MeshOf(r).m_Name=mesh.Name;
        return id;
    }
    static void Bind(AnimatorEditor e,int id,Material[] mats) {
        var r=(SkinnedMeshRenderer)e.Meshes[id];
        Require(MeshOf(r).m_SubMeshes.Count==mats.Length,"Material count differs from submeshes");
        r.m_Materials.Clear();foreach(var m in mats)r.m_Materials.Add(new PPtr<Material>(m,r.file));
    }
    static object CleanReferences(UnityParser p) {
        var rows=new List<object>();
        foreach(var c in p.Cabinet.Components.ToArray()) {
            if(c.classID2!=UnityClassID.MonoBehaviour)continue;
            var mb=(MonoBehaviour)Load(c); mb.Parser.UpdatePointers();
            var script=AssetCabinet.LoadMonoScript(mb);if(script==null)continue;
            if(script.m_ClassName=="FaceBlendShape") {
                foreach(string field in new[]{"EyesCtrl","MouthCtrl","EyebrowCtrl"}) {
                    var ctrl=Member(mb.Parser.type,field);if(ctrl==null)continue;
                    var array=ArrayField(ctrl,"FBSTarget");int before=array.Value.Length;
                    array.Value=array.Value.Where(t=>{var ptr=(UPPtr)Member(t,"ObjTarget");return ptr.Value!=null&&Live(ptr.Value.asset,p);}).ToArray();
                    rows.Add(new{field=field,before=before,after=array.Value.Length});
                }
            }
            if(script.m_ClassName=="ChaForegroundComponent") {
                var array=ArrayField(mb.Parser.type,"lstSrqcEyes");int before=array.Value.Length;
                array.Value=array.Value.Where(t=>{var ptr=(UPPtr)t;return ptr.Value!=null&&Live(ptr.Value.asset,p);}).ToArray();
                rows.Add(new{field="lstSrqcEyes",before=before,after=array.Value.Length});
            }
        }
        return rows;
    }
    static object BindCollider(AnimatorEditor e,int id) {
        var smr=(SkinnedMeshRenderer)e.Meshes[id];var go=smr.m_GameObject.instance;
        var c=Load(go.m_Component.Single(x=>x.Key==UnityClassID.MeshCollider).Value.asset);
        var generic=c as LoadedByTypeDefinition;Require(generic!=null,"MeshCollider type tree missing");
        var pointer=(UPPtr)Member(generic.parser.type,"m_Mesh");
        pointer.Value=new PPtr<UnityPlugin.Object>(MeshOf(smr),generic.file);
        return new{host=go.m_Name,renderer=smr.pathID,mesh=MeshOf(smr).pathID,collider=c.pathID};
    }
    [Plugin] public static void BuildHeadV001(UnityParser parser,UnityParser materialDonor,ImportedEditor workspace,string transformPath,string textureDir,string reportPath) {
        var editor=Open(parser,"p_cf_head_00");
        RefreshGameObjectPointers(parser);
        var face=MeshByName(workspace,"Face");Require(face.SubmeshList[0].Material=="faceA","Face primary skin must be first material");
        NormalizeWorkspace(workspace,transformPath);
        string transparentPath=Path.Combine(Path.GetDirectoryName(reportPath),"transparent.png");
        using(var bmp=new System.Drawing.Bitmap(2,2,System.Drawing.Imaging.PixelFormat.Format32bppArgb))bmp.Save(transparentPath,System.Drawing.Imaging.ImageFormat.Png);
        var special=CloneSpecial(materialDonor,parser,"cf_m_face_special",false,transparentPath);
        var invisible=CloneSpecial(materialDonor,parser,"cf_m_hit_alp",true,transparentPath);
        var faceMat=FindMaterial(parser,"cf_m_face_00");var whiteMat=FindMaterial(parser,"cf_m_sirome_00");
        var lineMat=FindMaterial(parser,"cf_m_eyeline_00_up");var browMat=FindMaterial(parser,"cf_m_mayuge_00");
        var tongueMat=FindMaterial(parser,"cf_m_tang");var toothMat=FindMaterial(parser,"cf_m_tooth");
        var atlas=AddTexture(parser,Path.Combine(textureDir,"Ex_facenew.png"),"Exusiai_face_base");
        foreach(var m in new[]{faceMat,lineMat,browMat,tongueMat,toothMat})SetTexture(m,"_MainTex",atlas);
        var pupilMaterials=new List<Material>();
        foreach(string side in new[]{"L","R"}) {
            var m=FindMaterial(parser,"cf_m_hitomi_00").Clone(parser.Cabinet,false);m.m_Name="cf_m_hitomi_00_"+side;
            SetTexture(m,"_MainTex",AddTexture(parser,Path.Combine(textureDir,"Exusiai_hitomi_"+side+"_KK.png"),"Exusiai_hitomi_"+side+"_KK"));pupilMaterials.Add(m);
        }
        string[] removed={"cf_O_canine","cf_O_tooth","cf_O_eyeline","cf_O_eyeline_low","cf_Ohitomi_L","cf_Ohitomi_R","o_tang"};
        foreach(string name in removed){int id=editor.GetFrameId(name);Require(id>=0,"Old child missing: "+name);editor.RemoveFrame(id);}
        var ui=new Unity3dEditor(parser);ui.BeginTransfer();
        int faceId=Replace(editor,face,"cf_O_face");
        Bind(editor,faceId,new[]{faceMat,whiteMat,lineMat,special,faceMat,tongueMat,toothMat,toothMat});
        var faceMorph=HeadMorphImport.Build(editor,faceId,face,new[]{MorphByName(workspace,"eye_face"),MorphByName(workspace,"kuti_face")},true);
        var brow=MeshByName(workspace,"mayuge");int browId=Replace(editor,brow,"cf_O_mayuge");Bind(editor,browId,new[]{browMat});
        var browMorph=HeadMorphImport.Build(editor,browId,brow,new[]{MorphByName(workspace,"mayuge")},true);
        int left=Replace(editor,MeshByName(workspace,"cf_Ohitomi_L02_0"),"cf_Ohitomi_L02");Bind(editor,left,new[]{pupilMaterials[0]});
        int right=Replace(editor,MeshByName(workspace,"cf_Ohitomi_R02_0"),"cf_Ohitomi_R02");Bind(editor,right,new[]{pupilMaterials[1]});
        var hit=Open(parser,"p_cf_head_00_hit");
        int hitId=Replace(hit,face,"cf_O_face_atari");Bind(hit,hitId,Enumerable.Repeat(invisible,face.SubmeshList.Count).ToArray());
        var collider=BindCollider(hit,hitId);
        var refs=CleanReferences(parser);ui.EndTransfer();
        Require(faceMorph.ChannelCount==75&&browMorph.ChannelCount==17,"Actual head source morph count changed");
        Write(reportPath,new{removed=removed,retainedParent="N_tonn_face",faceMorph=faceMorph,browMorph=browMorph,collider=collider,references=refs,
            status="BUILT_FOR_OFFLINE_REVIEW",runtimePatternTable="Native numeric patterns retained for later runtime mapping; current stage imports source morphs only"});
        Report.ReportLog("HEAD_BUILD_DONE "+reportPath);
    }
    public static AnimatorEditor Open(UnityParser p,string root) {
        foreach(var raw in p.Cabinet.Components.ToArray())if(raw.classID2==UnityClassID.MonoBehaviour)Load(raw);
        for(int i=0;i<p.Cabinet.Components.Count;i++) {
            var c=p.Cabinet.Components[i]; if(c.classID1!=UnityClassID.GameObject)continue;
            var g=(GameObject)Load(c);
            if(g.m_Name==root) return new AnimatorEditor(new Unity3dEditor(p).OpenVirtualAnimator(i));
        }
        throw new Exception("Root not found: "+root);
    }
    [Plugin] public static void InspectHeadV001(UnityParser parser,string reportPath) {
        var roots=new List<object>();
        foreach(string root in new[]{"p_cf_head_00","p_cf_head_00_hit"}) {
            AnimatorEditor e=Open(parser,root);
            var frames=new List<object>();
            foreach(var t in e.Frames)frames.Add(new{name=Name(t),path=e.GetTransformPath(t),id=t.pathID,
                pos=t.m_LocalPosition.ToString(),scale=t.m_LocalScale.ToString()});
            var meshes=new List<object>();
            foreach(var r in e.Meshes.OfType<SkinnedMeshRenderer>()) {
                var m=MeshOf(r);
                meshes.Add(new{name=r.m_GameObject.instance.m_Name,rendererPathID=r.pathID,meshPathID=m.pathID,
                    meshName=m.m_Name,verts=m.m_VertexData.m_VertexCount,submeshes=m.m_SubMeshes.Count,
                    boundsCenter=m.m_LocalAABB.m_Center.ToString(),boundsExtent=m.m_LocalAABB.m_Extent.ToString(),bones=r.m_Bones.Count,
                    materials=r.m_Materials.Select(x=>x.asset==null?"EXTERNAL:"+x.m_PathID:((Material)Load(x.asset)).m_Name).ToArray(),
                    shapes=m.m_Shapes.channels.Select(x=>x.name).ToArray()});
            }
            roots.Add(new{root=root,frames=frames,meshes=meshes});
        }
        var mats=new List<object>();
        foreach(var c in parser.Cabinet.Components.ToArray()) {
            if(c.classID1!=UnityClassID.Material)continue;
            var m=(Material)Load(c);
            mats.Add(new{name=m.m_Name,pathID=m.pathID,shaderFile=m.m_Shader.m_FileID,shaderPath=m.m_Shader.m_PathID,
                tex=m.m_SavedProperties.m_TexEnvs.Select(x=>new{property=x.Key.name,file=x.Value.m_Texture.m_FileID,path=x.Value.m_Texture.m_PathID}).ToArray(),
                colors=m.m_SavedProperties.m_Colors.Select(x=>new{property=x.Key.name,value=x.Value.ToString()}).ToArray(),
                floats=m.m_SavedProperties.m_Floats.Select(x=>new{property=x.Key.name,value=x.Value}).ToArray()});
        }
        Write(reportPath,new{roots=roots,materials=mats});
        Report.ReportLog("HEAD_INSPECT_DONE "+reportPath);
    }
    [Plugin] public static void InspectHeadWorkspaceV001(ImportedEditor workspace,string reportPath) {
        var meshes=workspace.Meshes.Select(m=>new{name=m.Name,submeshes=m.SubmeshList.Select(s=>new{material=s.Material,verts=s.VertexList.Count,faces=s.FaceList.Count,firstPosition=s.VertexList[0].Position.ToString()}).ToArray(),bones=m.BoneList.Select(b=>b.Name).ToArray()}).ToArray();
        var morphs=workspace.Morphs.Select(m=>new{name=m.Name,keys=m.KeyframeList.Select(k=>k.Name).ToArray()}).ToArray();
        Write(reportPath,new{meshes=meshes,morphs=morphs,
            roots=workspace.Frames.Select(f=>new{name=f.Name,matrix=f.Matrix.ToString()}).ToArray(),
            firstBone=workspace.Meshes[0].BoneList[0].Matrix.ToString(),
            firstMorph=workspace.Morphs[0].KeyframeList[1].VertexList[0].Position.ToString(),
            special=workspace.Morphs[0].KeyframeList.Where(k=>k.Name.Contains("special")).Select(k=>new{name=k.Name,count=k.VertexList.Count,max=k.VertexList.Max(v=>v.Position.Length()),first=k.VertexList[0].Position.ToString()}).ToArray()});
        Report.ReportLog("WORKSPACE_INSPECT_DONE "+reportPath);
    }
}
}
