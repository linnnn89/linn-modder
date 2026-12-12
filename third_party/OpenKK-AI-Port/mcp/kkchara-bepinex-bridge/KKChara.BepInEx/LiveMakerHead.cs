using System;
using System.IO;
using System.Linq;
using KKAPI.Maker;
using KK_Plugins.MaterialEditor;
using MEObject = KK_Plugins.MaterialEditor.MaterialEditorCharaController.ObjectType;
using MEProperty = MaterialEditorAPI.MaterialAPI.RendererProperties;
using System.Collections.Generic;
using System.Text;
using UnityEngine;

namespace KKChara.BepInEx
{
    [Serializable] public sealed class MakerHeadBone {
        public string name, path, parent;
        public float[] localMatrix, toHead, world;
    }
    [Serializable] public sealed class MakerHeadMesh {
        public string name, path, meshName, file, rootBone;
        public bool active, enabled, skinned;
        public int vertices, subMeshes, blendShapes;
        public float[] toHead, bakedVertices, currentWeights;
        public string[] bones, materials, shaders;
        public MakerHeadMaterial[] materialData;
        public MakerHeadFrame[] frames;
    }
    [Serializable] public sealed class MakerHeadFrame { public string name; public float[] weights; }
    [Serializable] public sealed class MakerHeadTexture { public string property, name, file; public int width,height; public float[] scale,offset; }
    [Serializable] public sealed class MakerHeadColor { public string property; public float[] value; }
    [Serializable] public sealed class MakerHeadMaterial { public string name,shader; public int renderQueue; public string[] keywords; public MakerHeadTexture[] textures; public MakerHeadColor[] colors; }
    [Serializable] public sealed class MakerHeadSnapshot {
        public string schema="kkchara.maker-head-complete.v2", frame="cf_j_head local / Unity meters; bakedVertices = neutral linear skinning; binary BakeMesh arrays retain Unity raw output", character, framePath;
        public int headId, gameFrame;
        public float[] face, body, frameToWorld;
        public MakerHeadMesh[] meshes;
        public MakerHeadBone[] bones;
    }
    public sealed partial class LiveMakerControl {
        private GameObject policyHead;
        private bool ownsTongue;
        private float nextPolicyCheck;
        private string lastPolicyError;

        internal static bool NativePupil(Renderer r)
        {
            return r.name.StartsWith("cf_Ohitomi_L02",StringComparison.OrdinalIgnoreCase)
                || r.name.StartsWith("cf_Ohitomi_R02",StringComparison.OrdinalIgnoreCase);
        }

        internal static string TonguePolicy(ChaControl cha)
        {
            if (cha.objHead == null) return "";
            var face = cha.objHead.GetComponentsInChildren<Renderer>(true).FirstOrDefault(r => r.name == "cf_O_face");
            if (face == null) return "";
            return face.sharedMaterials.Where(m => m != null).Select(m => m.GetTag("KKCharaNativeTongue",false,""))
                .FirstOrDefault(p => p != "") ?? "";
        }

        private void ApplyTonguePolicy(ChaControl cha, string policy)
        {
            if (policy != "hide" && !ownsTongue) return;
            var editor = MaterialEditorPlugin.GetCharaController(cha);
            if (editor == null) throw new InvalidOperationException("MaterialEditor character controller is unavailable");
            foreach (var r in cha.GetComponentsInChildren<Renderer>(true).Where(r => r.name == "o_tang"))
            {
                var saved = editor.GetRendererPropertyValue(0,MEObject.Character,r,MEProperty.Enabled,cha.gameObject);
                if (policy == "hide")
                {
                    if (saved != "0")
                    {
                        bool previous=r.enabled;
                        try
                        {
                            // ME persists changes relative to the original property, including prefab-disabled tongues.
                            r.enabled=true;
                            editor.SetRendererProperty(0,MEObject.Character,r,MEProperty.Enabled,"0",cha.gameObject,true);
                        }
                        catch { r.enabled=previous; throw; }
                    }
                    r.enabled=false;
                    if (editor.GetRendererPropertyValue(0,MEObject.Character,r,MEProperty.Enabled,cha.gameObject)!="0")
                        throw new InvalidOperationException("MaterialEditor did not retain o_tang Enabled=0");
                }
                else if (saved=="0")
                    editor.RemoveRendererProperty(0,MEObject.Character,r,MEProperty.Enabled,cha.gameObject,true);
            }
            ownsTongue=policy=="hide";
        }

        private void LateUpdate()
        {
            var cha=MakerAPI.InsideMaker ? MakerAPI.GetCharacterControl() : null;
            if (cha==null || cha.objHead==null || !cha.loadEnd)
            {
                policyHead=null;
                if (cha==null) ownsTongue=false;
                return;
            }
            bool changed=policyHead!=cha.objHead;
            if (changed || Time.unscaledTime>=nextPolicyCheck)
            {
                nextPolicyCheck=Time.unscaledTime+.5f;
                policyHead=cha.objHead;
                string policy=TonguePolicy(cha);
                try { ApplyTonguePolicy(cha,policy); lastPolicyError=null; }
                catch(Exception error)
                {
                    if(lastPolicyError!=error.Message) Debug.LogError("KKLive head policy: "+error.Message);
                    lastPolicyError=error.Message;
                }
            }
        }

        private static string HPath(Transform t) {
            if(t==null)return ""; var a=new List<string>();
            while(t!=null){a.Add(t.name);t=t.parent;}a.Reverse();return string.Join("/",a.ToArray());
        }
        private static float[] HMatrix(Matrix4x4 m) {var a=new float[16];for(int r=0;r<4;r++)for(int c=0;c<4;c++)a[r*4+c]=m[r,c];return a;}
        private static void HVec(BinaryWriter w,Vector3[] v) {w.Write(v.Length);foreach(var p in v){w.Write(p.x);w.Write(p.y);w.Write(p.z);}}
        private static Vector3[] HNeutral(Mesh mesh,SkinnedMeshRenderer skin,Matrix4x4 map,Transform frame) {
            var vertices=mesh.vertices;var output=new Vector3[vertices.Length];
            if(skin==null){for(int i=0;i<vertices.Length;i++)output[i]=map.MultiplyPoint3x4(vertices[i]);return output;}
            var bones=skin.bones;var bindposes=mesh.bindposes;var weights=mesh.boneWeights;
            if(weights.Length!=vertices.Length||bindposes.Length!=bones.Length)throw new InvalidOperationException("Incomplete skin/bindpose data: "+skin.name);
            var matrices=new Matrix4x4[bones.Length];for(int i=0;i<bones.Length;i++)matrices[i]=frame.worldToLocalMatrix*bones[i].localToWorldMatrix*bindposes[i];
            for(int i=0;i<vertices.Length;i++){var w=weights[i];var p=vertices[i];output[i]=matrices[w.boneIndex0].MultiplyPoint3x4(p)*w.weight0+matrices[w.boneIndex1].MultiplyPoint3x4(p)*w.weight1+matrices[w.boneIndex2].MultiplyPoint3x4(p)*w.weight2+matrices[w.boneIndex3].MultiplyPoint3x4(p)*w.weight3;}
            return output;
        }
        private static MakerHeadMaterial HMaterial(Material material,string folder,string prefix,int slot,Dictionary<int,string> files) {
            if(material==null)return null;
            var props=new List<string>(new[]{"_MainTex","_MainTex2","_MainTex3","_BumpMap","_NormalMap","_ColorMask","_DetailMask","_AlphaMask","_LineMask","_AnotherRamp","_Ramp","_overtex1","_overtex2","_overtex3","_DetailMainTex","_DetailNormalMap","_SpecGlossMap","_MetallicGlossMap","_EmissionMap"});
            var method=typeof(Material).GetMethod("GetTexturePropertyNames",Type.EmptyTypes);
            if(method!=null){var found=method.Invoke(material,null) as string[];if(found!=null)props=new List<string>(found);}
            var textures=new List<MakerHeadTexture>();
            foreach(var property in props){if(!material.HasProperty(property))continue;var tex=material.GetTexture(property);if(tex==null)continue;
                string file;if(!files.TryGetValue(tex.GetInstanceID(),out file)){
                    file=prefix+"-texture-"+files.Count.ToString("D3")+".png";
                    var temporary=RenderTexture.GetTemporary(tex.width,tex.height,0,RenderTextureFormat.ARGB32);var previous=RenderTexture.active;Texture2D readable=null;
                    try{Graphics.Blit(tex,temporary);RenderTexture.active=temporary;readable=new Texture2D(tex.width,tex.height,TextureFormat.RGBA32,false);readable.ReadPixels(new Rect(0,0,tex.width,tex.height),0,0);readable.Apply(false,false);WriteNew(Path.Combine(folder,file),readable.EncodeToPNG());}
                    finally{RenderTexture.active=previous;if(readable!=null)UnityEngine.Object.Destroy(readable);RenderTexture.ReleaseTemporary(temporary);}
                    files.Add(tex.GetInstanceID(),file);
                }
                var scale=material.GetTextureScale(property);var offset=material.GetTextureOffset(property);
                textures.Add(new MakerHeadTexture{property=property,name=tex.name,file=file,width=tex.width,height=tex.height,scale=new[]{scale.x,scale.y},offset=new[]{offset.x,offset.y}});
            }
            var colors=new List<MakerHeadColor>();foreach(var property in new[]{"_Color","_Color2","_Color3","_Color4","_ShadowColor","_SpecColor","_RimColor","_EmissionColor"})if(material.HasProperty(property)){var color=material.GetColor(property);colors.Add(new MakerHeadColor{property=property,value=new[]{color.r,color.g,color.b,color.a}});}
            return new MakerHeadMaterial{name=material.name,shader=material.shader==null?"":material.shader.name,renderQueue=material.renderQueue,keywords=material.shaderKeywords,textures=textures.ToArray(),colors=colors.ToArray()};
        }
        private static void HeadExport(LiveMakerRequest q,LiveMakerResponse response,ChaControl cha) {
            if(string.IsNullOrEmpty(q.path)||!Path.IsPathRooted(q.path)||!q.path.EndsWith(".json",StringComparison.OrdinalIgnoreCase)||File.Exists(q.path))
                throw new InvalidOperationException("Head capture requires a new absolute JSON path.");
            var folder=Path.GetDirectoryName(q.path);if(!Directory.Exists(folder))throw new DirectoryNotFoundException(folder);
            Transform frame=null;foreach(var t in cha.GetComponentsInChildren<Transform>(true))if(t.name=="cf_j_head"){if(frame!=null)throw new InvalidOperationException("Ambiguous head frame");frame=t;}
            if(frame==null||cha.objHead==null)throw new InvalidOperationException("Head/frame missing");
            bool full=q.action=="head-export";
            var textureFiles=new Dictionary<int,string>();
            var records=new List<MakerHeadMesh>();var palette=new Dictionary<string,Transform>();
            var all=cha.objHead.GetComponentsInChildren<Renderer>(true);
            foreach(var renderer in all) {
                var skin=renderer as SkinnedMeshRenderer;var filter=renderer.GetComponent<MeshFilter>();
                var mesh=skin!=null?skin.sharedMesh:filter!=null?filter.sharedMesh:null;
                if(mesh==null||mesh.vertexCount==0)continue;
                var map=frame.worldToLocalMatrix*renderer.localToWorldMatrix;
                var old=new float[mesh.blendShapeCount];var baked=new Mesh();
                try {
                    if(skin!=null){for(int i=0;i<old.Length;i++){old[i]=skin.GetBlendShapeWeight(i);skin.SetBlendShapeWeight(i,0);}skin.BakeMesh(baked);}
                    else {baked.vertices=mesh.vertices;baked.normals=mesh.normals;}
                    var positions=HNeutral(mesh,skin,map,frame);var flat=new float[positions.Length*3];
                    for(int i=0;i<positions.Length;i++){var p=positions[i];flat[i*3]=p.x;flat[i*3+1]=p.y;flat[i*3+2]=p.z;}
                    var bs=skin!=null?skin.bones:new Transform[0];var names=new string[bs.Length];
                    for(int i=0;i<bs.Length;i++) {
                        if(bs[i]==null)throw new InvalidOperationException("Null skin bone: "+renderer.name);
                        names[i]=HPath(bs[i]);for(var t=bs[i];t!=null;t=t.parent)palette[HPath(t)]=t;
                    }
                    var mats=renderer.sharedMaterials;var mn=new string[mats.Length];var shaders=new string[mats.Length];
                    for(int i=0;i<mats.Length;i++){mn[i]=mats[i]==null?"":mats[i].name;shaders[i]=mats[i]==null||mats[i].shader==null?"":mats[i].shader.name;}
                    var frames=new MakerHeadFrame[mesh.blendShapeCount];
                    for(int i=0;i<frames.Length;i++){var weights=new float[mesh.GetBlendShapeFrameCount(i)];for(int f=0;f<weights.Length;f++)weights[f]=mesh.GetBlendShapeFrameWeight(i,f);frames[i]=new MakerHeadFrame{name=mesh.GetBlendShapeName(i),weights=weights};}
                    var rec=new MakerHeadMesh{name=renderer.name,path=HPath(renderer.transform),meshName=mesh.name,active=renderer.gameObject.activeInHierarchy,enabled=renderer.enabled,skinned=skin!=null,vertices=mesh.vertexCount,subMeshes=mesh.subMeshCount,blendShapes=mesh.blendShapeCount,toHead=HMatrix(map),bakedVertices=flat,currentWeights=old,bones=names,rootBone=skin==null?"":HPath(skin.rootBone),materials=mn,shaders=shaders,frames=frames};
                    if(full) {
                        rec.materialData=new MakerHeadMaterial[mats.Length];for(int slot=0;slot<mats.Length;slot++)rec.materialData[slot]=HMaterial(mats[slot],folder,Path.GetFileNameWithoutExtension(q.path),slot,textureFiles);
                        rec.file=Path.GetFileNameWithoutExtension(q.path)+"-mesh-"+records.Count.ToString("D3")+".bin";
                        using(var stream=new FileStream(Path.Combine(folder,rec.file),FileMode.CreateNew,FileAccess.Write))using(var w=new BinaryWriter(stream)) {
                            w.Write(0x48454144);w.Write(1);HVec(w,mesh.vertices);HVec(w,mesh.normals);HVec(w,baked.vertices);HVec(w,baked.normals);
                            var tang=mesh.tangents;w.Write(tang.Length);foreach(var t in tang){w.Write(t.x);w.Write(t.y);w.Write(t.z);w.Write(t.w);}
                            for(int u=0;u<4;u++){var uv=new List<Vector4>();mesh.GetUVs(u,uv);w.Write(uv.Count);foreach(var t in uv){w.Write(t.x);w.Write(t.y);w.Write(t.z);w.Write(t.w);}}
                            var colors=mesh.colors;w.Write(colors.Length);foreach(var t in colors){w.Write(t.r);w.Write(t.g);w.Write(t.b);w.Write(t.a);}
                            w.Write(mesh.subMeshCount);for(int sub=0;sub<mesh.subMeshCount;sub++){var tri=mesh.GetTriangles(sub);w.Write(tri.Length);foreach(int i in tri)w.Write(i);}
                            var bw=mesh.boneWeights;w.Write(bw.Length);foreach(var t in bw){w.Write(t.boneIndex0);w.Write(t.boneIndex1);w.Write(t.boneIndex2);w.Write(t.boneIndex3);w.Write(t.weight0);w.Write(t.weight1);w.Write(t.weight2);w.Write(t.weight3);}
                            var bp=mesh.bindposes;w.Write(bp.Length);foreach(var t in bp)foreach(float x in HMatrix(t))w.Write(x);
                            w.Write(mesh.blendShapeCount);var dv=new Vector3[mesh.vertexCount];var dn=new Vector3[mesh.vertexCount];var dt=new Vector3[mesh.vertexCount];
                            for(int i=0;i<mesh.blendShapeCount;i++){w.Write(mesh.GetBlendShapeName(i));w.Write(frames[i].weights.Length);for(int f=0;f<frames[i].weights.Length;f++){w.Write(frames[i].weights[f]);mesh.GetBlendShapeFrameVertices(i,f,dv,dn,dt);HVec(w,dv);HVec(w,dn);HVec(w,dt);}}
                        }
                    }
                    records.Add(rec);
                } finally {if(skin!=null)for(int i=0;i<old.Length;i++)skin.SetBlendShapeWeight(i,old[i]);UnityEngine.Object.Destroy(baked);}
            }
            var bones=new List<MakerHeadBone>();var paths=new List<string>(palette.Keys);paths.Sort(StringComparer.Ordinal);
            foreach(var path in paths){var t=palette[path];bones.Add(new MakerHeadBone{name=t.name,path=path,parent=HPath(t.parent),localMatrix=HMatrix(Matrix4x4.TRS(t.localPosition,t.localRotation,t.localScale)),toHead=HMatrix(frame.worldToLocalMatrix*t.localToWorldMatrix),world=HMatrix(t.localToWorldMatrix)});}
            var doc=new MakerHeadSnapshot{character=cha.chaFile.parameter.fullname,headId=cha.chaFile.custom.face.headId,gameFrame=Time.frameCount,framePath=HPath(frame),frameToWorld=HMatrix(frame.localToWorldMatrix),face=(float[])cha.chaFile.custom.face.shapeValueFace.Clone(),body=(float[])cha.chaFile.custom.body.shapeValueBody.Clone(),meshes=records.ToArray(),bones=bones.ToArray()};
            if(doc.meshes.Length==0)throw new InvalidOperationException("No head renderers found");
            var bytes=Encoding.UTF8.GetBytes(SerializeDto(doc));WriteNew(q.path,bytes);response.outputPath=q.path;response.sha256=Hash(bytes);
        }
    }
}
