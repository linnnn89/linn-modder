using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using SB3Utility;
using UnityPlugin;
using SlimDX;
public static class RelativeShading {
    static Component Load(Component c) { var p=c as NotLoaded;return p==null?c:p.replacement??p.file.LoadComponent(p.pathID); }
    static Vector3 ReadVector(BinaryReader r) { return new Vector3(r.ReadSingle(),r.ReadSingle(),r.ReadSingle()); }
    static bool Finite(float f) { return !float.IsNaN(f)&&!float.IsInfinity(f); }
    [Plugin]
    public static void ApplyHeadRelativeShading(UnityParser parser,string patchDirectory,string reportPath) {
        Process(parser,patchDirectory,reportPath,false);
    }
    [Plugin]
    public static void VerifyHeadRelativeShading(UnityParser parser,string patchDirectory,string reportPath) { Process(parser,patchDirectory,reportPath,true); }
    static void Process(UnityParser parser,string patchDirectory,string reportPath,bool verify) {
        var rows=new List<object>();
        foreach(string path in Directory.GetFiles(patchDirectory,"*.meshpatch").OrderBy(p=>p)) {
            using(var stream=File.OpenRead(path)) using(var reader=new BinaryReader(stream)) {
                if(reader.ReadUInt32()!=0x484E5231)throw new InvalidDataException("patch magic");
                long id=reader.ReadInt64();int count=reader.ReadInt32(),deltas=reader.ReadInt32(),tangents=reader.ReadInt32();
                var mesh=(UnityPlugin.Mesh)Load(parser.Cabinet.Components.Single(c=>c.pathID==id));
                if(mesh.m_VertexData.m_VertexCount!=count||mesh.m_Shapes.vertices.Count!=deltas)throw new InvalidDataException("mesh layout");
                var channel=mesh.m_VertexData.m_Channels[7];
                if(channel.dimension!=4||channel.format!=0)throw new InvalidDataException("tangent channel");
                var layout=mesh.m_VertexData.m_Streams[channel.stream];
                for(int i=0;i<tangents;i++) {
                    int v=reader.ReadInt32();if(v<0||v>=count)throw new InvalidDataException("tangent vertex");
                    for(int j=0;j<4;j++) {
                        float value=reader.ReadSingle();if(!Finite(value))throw new InvalidDataException("tangent finite");
                        int offset=(int)layout.offset+v*(int)layout.stride+channel.offset+4*j;
                    if(verify) { if(BitConverter.ToSingle(mesh.m_VertexData.m_DataSize,offset)!=value)throw new InvalidDataException("saved tangent mismatch"); }
                    else Buffer.BlockCopy(BitConverter.GetBytes(value),0,mesh.m_VertexData.m_DataSize,offset,4);
                    }
                }
                for(int i=0;i<deltas;i++) {
                    var delta=mesh.m_Shapes.vertices[i];var normal=ReadVector(reader);var tangent=ReadVector(reader);
                    if(verify && (delta.normal!=normal || delta.tangent!=tangent))throw new InvalidDataException("saved delta mismatch");
                    delta.normal=normal;delta.tangent=tangent;
                    if(!Finite(delta.normal.X)||!Finite(delta.normal.Y)||!Finite(delta.normal.Z)||!Finite(delta.tangent.X)||!Finite(delta.tangent.Y)||!Finite(delta.tangent.Z))throw new InvalidDataException("nonfinite delta");
                    mesh.m_Shapes.vertices[i]=delta;
                }
                if(stream.Position!=stream.Length)throw new InvalidDataException("trailing patch bytes");
                rows.Add(new {pathID=id,mesh=mesh.m_Name,vertices=count,deltaRecords=deltas,repairedTangents=tangents});
            }
        }
        if(rows.Count==0)throw new InvalidDataException("empty patch set");
        File.WriteAllText(reportPath,new JavaScriptSerializer().Serialize(rows));
    }
    [Plugin]
    public static void SaveHeadRelativeShading(UnityParser parser,string path) {
        new Unity3dEditor(parser).SaveUnity3d(Path.GetFullPath(path),false,".unit-y3d",false,false,-1,2,262144);
    }
}
