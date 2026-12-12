using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SlimDX;
using UnityPlugin;

namespace KKCharaHeadSb3V001
{
    // Work in final Unity vertex order and space. Vertices split at a seam
    // deliberately have separate incident triangles and separate Basis normals.
    internal sealed class HeadMorphSurface
    {
        // Keep small eyelid/lip displacements when adding them to Basis
        // coordinates. The SB3 stream itself is float32.
        struct Vector3D
        {
            public readonly double X, Y, Z;
            public Vector3D(double x, double y, double z) { X = x; Y = y; Z = z; }
            public double LengthSquared { get { return X * X + Y * Y + Z * Z; } }
            public static Vector3D operator +(Vector3D a, Vector3D b)
            { return new Vector3D(a.X + b.X, a.Y + b.Y, a.Z + b.Z); }
            public static Vector3D operator -(Vector3D a, Vector3D b)
            { return new Vector3D(a.X - b.X, a.Y - b.Y, a.Z - b.Z); }
            public static Vector3D operator /(Vector3D a, double k)
            { return new Vector3D(a.X / k, a.Y / k, a.Z / k); }
            public static Vector3D CrossProduct(Vector3D a, Vector3D b)
            { return new Vector3D(a.Y * b.Z - a.Z * b.Y, a.Z * b.X - a.X * b.Z, a.X * b.Y - a.Y * b.X); }
        }

        readonly Vector3D[] basis, authored, basisGeometry;
        readonly int[] triangles;

        static Vector3D Wide(Vector3 v) { return new Vector3D(v.X, v.Y, v.Z); }
        static Vector3D UnitOr(Vector3D v, Vector3D fallback)
        {
            double length = Math.Sqrt(v.LengthSquared);
            if (double.IsNaN(length) || double.IsInfinity(length))
                throw new InvalidDataException("Non-finite head morph geometry");
            return length > 1e-12 ? v / length : fallback;
        }

        public HeadMorphSurface(Vector3[] positions, Vector3[] normals, int[] indices)
        {
            basis = positions.Select(Wide).ToArray();
            authored = normals.Select(Wide).ToArray();
            triangles = indices;
            basisGeometry = GeometricNormals(basis);
        }

        public Vector3 BasisGeometryAt(int index)
        {
            var n = basisGeometry[index];
            return new Vector3((float)n.X, (float)n.Y, (float)n.Z);
        }

        public static HeadMorphSurface FromRenderer(SkinnedMeshRenderer renderer)
        {
            var parts = new Operations.vMesh(renderer, true, false).submeshes;
            var vertices = parts.SelectMany(s => s.vertexList).ToArray();
            var indices = new List<int>();
            int offset = 0;
            foreach (var part in parts)
            {
                foreach (var face in part.faceList)
                    foreach (int index in face.index) indices.Add(offset + index);
                offset += part.vertexList.Count;
            }
            return new HeadMorphSurface(vertices.Select(v => v.position).ToArray(),
                vertices.Select(v => v.normal).ToArray(), indices.ToArray());
        }

        Vector3D[] GeometricNormals(Vector3D[] points)
        {
            var sums = new Vector3D[points.Length];
            for (int i = 0; i < triangles.Length; i += 3)
            {
                int a = triangles[i], b = triangles[i + 1], c = triangles[i + 2];
                var area = Vector3D.CrossProduct(points[b] - points[a], points[c] - points[a]);
                sums[a] += area;
                sums[b] += area;
                sums[c] += area;
            }
            for (int i = 0; i < points.Length; i++) sums[i] = UnitOr(sums[i], authored[i]);
            return sums;
        }

        // The FBX SDK's key normals can be absolute control-point directions,
        // even for untouched split vertices. Derive shading from the same
        // positional morph that Unity will apply, keeping the authored Basis.
        public void WriteFrame(List<BlendShapeVertex> records, int first)
        {
            var points = new Vector3D[basis.Length];
            for (int i = 0; i < points.Length; i++)
                points[i] = basis[i] + Wide(records[first + i].vertex);
            var geometry = GeometricNormals(points);
            for (int i = 0; i < points.Length; i++)
            {
                var difference = geometry[i] - basisGeometry[i];
                var dn = difference.LengthSquared <= 1e-24 ? new Vector3D() :
                    UnitOr(authored[i] + difference, authored[i]) - authored[i];
                records[first + i].normal = new Vector3((float)dn.X, (float)dn.Y, (float)dn.Z);
            }
        }
    }

    public static class HeadMorphNormalAudit
    {
        const double StationarySquared = 1e-16;
        const double UnitMinSquared = 0.98 * 0.98, UnitMaxSquared = 1.02 * 1.02;

        public sealed class FrameFailure
        {
            public string mesh, channel, reason;
            public long meshPathID;
            public int frame, count;
            public uint firstVertexIndex;
        }
        public sealed class Result
        {
            public int meshesWithFrames, frames, records, stationaryNearUnitRecords;
            public readonly List<FrameFailure> failures = new List<FrameFailure>();
            public int anomalousFrames { get { return failures.Count; } }
        }

        static bool Finite(Vector3 v)
        {
            return !(float.IsNaN(v.X) || float.IsNaN(v.Y) || float.IsNaN(v.Z) ||
                     float.IsInfinity(v.X) || float.IsInfinity(v.Y) || float.IsInfinity(v.Z));
        }

        static Vector3 BasisNormal(Mesh mesh, uint index)
        {
            var data = mesh.m_VertexData;
            var channel = data.m_Channels[1]; // Unity 5 normal semantic
            if (channel.dimension != 3 || (channel.format != 0 && channel.format != 1))
                throw new InvalidDataException("Cannot read Basis normal for mesh " + mesh.m_Name);
            var stream = data.m_Streams[channel.stream];
            int p = checked((int)(stream.offset + index * stream.stride + channel.offset));
            if (channel.format == 0) return new Vector3(BitConverter.ToSingle(data.m_DataSize, p),
                BitConverter.ToSingle(data.m_DataSize, p + 4), BitConverter.ToSingle(data.m_DataSize, p + 8));
            return new Vector3(new Half { RawValue = BitConverter.ToUInt16(data.m_DataSize, p) },
                new Half { RawValue = BitConverter.ToUInt16(data.m_DataSize, p + 2) },
                new Half { RawValue = BitConverter.ToUInt16(data.m_DataSize, p + 4) });
        }

        // A genuine unit-length DELTA is possible (a 60-degree turn). Only
        // classify it as an absolute vector if Basis + delta is not a unit
        // target normal, allowing for quantized Basis streams.
        internal static bool InvalidUnitDelta(Vector3 basis, Vector3 delta)
        {
            if (!Finite(basis) || basis.LengthSquared() < 1e-12f) return true;
            return Math.Abs((Vector3.Normalize(basis) + delta).Length() - 1.0) > 0.05;
        }

        public static Result Inspect(UnityParser parser)
        {
            var summary = new Result();
            foreach (var raw in parser.Cabinet.Components.Where(c => c.classID1 == UnityClassID.Mesh).ToArray())
            {
                var pending = raw as NotLoaded;
                var mesh = (Mesh)(pending == null ? raw : pending.replacement ?? pending.file.LoadComponent(pending.pathID));
                if (mesh.m_Shapes.shapes.Count == 0) continue;
                InspectMesh(mesh, summary);
            }
            return summary;
        }

        internal static void InspectMesh(Mesh mesh, Result summary)
        {
            var data = mesh.m_Shapes;
            summary.meshesWithFrames++;
            for (int fi = 0; fi < data.shapes.Count; fi++)
            {
                var shape = data.shapes[fi];
                if ((long)shape.firstVertex + shape.vertexCount > data.vertices.Count)
                    throw new InvalidDataException("Invalid morph range: " + mesh.m_Name + " frame " + fi);
                summary.frames++;
                FrameFailure failure = null;
                for (uint j = 0; j < shape.vertexCount; j++)
                {
                    var v = data.vertices[(int)(shape.firstVertex + j)];
                    summary.records++;
                    string reason = null;
                    if (v.index >= mesh.m_VertexData.m_VertexCount || !Finite(v.vertex) || !Finite(v.normal))
                        reason = "invalid vertex index or non-finite delta";
                    else if (v.vertex.LengthSquared() <= StationarySquared &&
                             v.normal.LengthSquared() >= UnitMinSquared && v.normal.LengthSquared() <= UnitMaxSquared)
                    {
                        summary.stationaryNearUnitRecords++;
                        if (InvalidUnitDelta(BasisNormal(mesh, v.index), v.normal))
                            reason = "stationary vertex has near-unit deltaNormal incompatible with Basis";
                    }
                    if (reason == null) continue;
                    if (failure == null)
                    {
                        var channel = data.channels.FirstOrDefault(c => fi >= c.frameIndex && fi - c.frameIndex < c.frameCount);
                        failure = new FrameFailure { mesh = mesh.m_Name, meshPathID = mesh.pathID, frame = fi,
                            channel = channel == null ? null : channel.name, firstVertexIndex = v.index, reason = reason };
                        summary.failures.Add(failure);
                    }
                    failure.count++;
                }
            }
        }
    }
}
