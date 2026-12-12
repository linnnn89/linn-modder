using System;
using System.Collections.Generic;
using UnityEngine;

namespace KKChara.BepInEx
{
    public sealed partial class LiveMakerControl
    {
        private sealed class HFLocalPose {
            public Vector3[] position,scale;public Quaternion[] rotation;
            public HFLocalPose(Transform[] ts){position=new Vector3[ts.Length];scale=new Vector3[ts.Length];rotation=new Quaternion[ts.Length];for(int i=0;i<ts.Length;i++){position[i]=ts[i].localPosition;scale[i]=ts[i].localScale;rotation[i]=ts[i].localRotation;}}
        }
        private sealed class HFPredictor {
            public Transform[] transforms;public HFLocalPose baseline;
            public Dictionary<int,HFLocalPose> samples=new Dictionary<int,HFLocalPose>();
            public Dictionary<int,float> sampleSteps=new Dictionary<int,float>();
            public float[] nativeBaseline;
            private int[] parents;private Dictionary<Transform,int> ids=new Dictionary<Transform,int>();
            private Dictionary<string,int> named=new Dictionary<string,int>();
            private sealed class Skin {public Vector3[] vertices;public BoneWeight[] weights;public Matrix4x4[] bind,outside;public int[] bones;}
            private Dictionary<string,Skin> skins=new Dictionary<string,Skin>();
            public HFPredictor(Dictionary<string,SkinnedMeshRenderer> rs,Transform frame,float[] native) {
                nativeBaseline=(float[])native.Clone();var list=new List<Transform>(frame.GetComponentsInChildren<Transform>(true));
                list.Sort((a,b)=>Depth(a,frame).CompareTo(Depth(b,frame)));transforms=list.ToArray();parents=new int[transforms.Length];
                for(int i=0;i<transforms.Length;i++){ids[transforms[i]]=i;named[transforms[i].name]=i;parents[i]=transforms[i]==frame?-1:ids[transforms[i].parent];}
                baseline=new HFLocalPose(transforms);
                foreach(var item in rs){var r=item.Value;var mesh=r.sharedMesh;var bs=r.bones;var sk=new Skin{vertices=mesh.vertices,weights=mesh.boneWeights,bind=mesh.bindposes,bones=new int[bs.Length],outside=new Matrix4x4[bs.Length]};for(int i=0;i<bs.Length;i++){int k;sk.bones[i]=ids.TryGetValue(bs[i],out k)?k:-1;sk.outside[i]=frame.worldToLocalMatrix*bs[i].localToWorldMatrix;}skins[item.Key]=sk;}
            }
            private static int Depth(Transform t,Transform root){int n=0;for(;t!=null&&t!=root;t=t.parent)n++;return n;}
            public Dictionary<string,Vector3[]> Predict(HeadFitJob job,float[] x) {
                var pos=(Vector3[])baseline.position.Clone();var scale=(Vector3[])baseline.scale.Clone();var rot=(Quaternion[])baseline.rotation.Clone();
                foreach(var pair in samples){float factor=(x[pair.Key]-nativeBaseline[pair.Key])/sampleSteps[pair.Key];var p=pair.Value;for(int i=1;i<transforms.Length;i++){pos[i]+=(p.position[i]-baseline.position[i])*factor;scale[i]+=(p.scale[i]-baseline.scale[i])*factor;var a=p.rotation[i];var b=baseline.rotation[i];float sign=Quaternion.Dot(a,b)<0?-1:1;rot[i]=new Quaternion(rot[i].x+(a.x*sign-b.x)*factor,rot[i].y+(a.y*sign-b.y)*factor,rot[i].z+(a.z*sign-b.z)*factor,rot[i].w+(a.w*sign-b.w)*factor);}}
                for(int i=1;i<rot.Length;i++){var q=rot[i];float n=Mathf.Sqrt(q.x*q.x+q.y*q.y+q.z*q.z+q.w*q.w);rot[i]=new Quaternion(q.x/n,q.y/n,q.z/n,q.w/n);}
                foreach(var b in HFBones(job,x)){int i=named[b.bone];pos[i]+=new Vector3(b.position[0],b.position[1],b.position[2]);scale[i]=Vector3.Scale(scale[i],new Vector3(b.scale[0],b.scale[1],b.scale[2]));rot[i]=rot[i]*Quaternion.Euler(b.rotation[0],b.rotation[1],b.rotation[2]);}
                var world=new Matrix4x4[transforms.Length];world[0]=Matrix4x4.identity;for(int i=1;i<world.Length;i++)world[i]=world[parents[i]]*Matrix4x4.TRS(pos[i],rot[i],scale[i]);
                var points=new Dictionary<string,Vector3[]>();
                foreach(var pair in skins){var s=pair.Value;var mats=new Matrix4x4[s.bones.Length];for(int i=0;i<mats.Length;i++)mats[i]=(s.bones[i]>=0?world[s.bones[i]]:s.outside[i])*s.bind[i];var output=new Vector3[s.vertices.Length];for(int i=0;i<output.Length;i++){var p=s.vertices[i];var w=s.weights[i];output[i]=mats[w.boneIndex0].MultiplyPoint3x4(p)*w.weight0+mats[w.boneIndex1].MultiplyPoint3x4(p)*w.weight1+mats[w.boneIndex2].MultiplyPoint3x4(p)*w.weight2+mats[w.boneIndex3].MultiplyPoint3x4(p)*w.weight3;}points[pair.Key]=output;}
                return points;
            }
        }
    }
}
