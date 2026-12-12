using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using SB3Utility;
using SlimDX;
using UnityPlugin;

namespace KKCharaCandidateSkinV002
{
    public static partial class Plugins
    {
        private const string NativeBindPolicy = "BIND_SPACE_POLICY\tP0_NATIVE_BIND_REFERENCE_PRESERVING_V001";

        private static string Digest(byte[] data)
        {
            using (SHA256 sha = SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(data)).Replace("-", "");
        }

        // Protect every byte outside position/normal/tangent streams, plus the
        // original indices and weights. This includes all UV sets and colors.
        private static string ProtectedGeometry(UnityPlugin.Mesh mesh)
        { return Digest(ProtectedGeometryBytes(mesh)); }

        private static byte[] ProtectedGeometryBytes(UnityPlugin.Mesh mesh)
        {
            byte[] data = (byte[])mesh.m_VertexData.m_DataSize.Clone();
            // Unity 5.6 uses channel 7 for tangents in this serialized ABI;
            // older layouts use channel 5. Never exclude a UV channel merely
            // because an older SB3 source revision called that index tangent.
            var channels = mesh.m_VertexData.m_Channels;
            bool tangent7 = channels.Count > 7 && channels[7].dimension == 4;
            bool tangent5 = channels.Count > 5 && channels[5].dimension == 4;
            Require(tangent7 != tangent5, "Unsupported/ambiguous tangent channel layout");
            int tangentChannel = tangent7 ? 7 : 5;
            for (int ch = 0; ch < mesh.m_VertexData.m_Channels.Count; ch++)
            {
                if (ch != 0 && ch != 1 && ch != tangentChannel) continue;
                var channel = mesh.m_VertexData.m_Channels[ch];
                if (channel.dimension == 0) continue;
                Require(channel.format == 0, "Native bind conversion requires float32 direction/position channels");
                var stream = mesh.m_VertexData.m_Streams[channel.stream];
                for (int v = 0; v < mesh.m_VertexData.m_VertexCount; v++)
                    Array.Clear(data, checked((int)(stream.offset + v * stream.stride + channel.offset)), channel.dimension * 4);
            }
            using (MemoryStream bytes = new MemoryStream())
            using (BinaryWriter writer = new BinaryWriter(bytes))
            {
                writer.Write(mesh.m_VertexData.m_VertexCount);
                writer.Write(data.Length); writer.Write(data);
                writer.Write(mesh.m_IndexBuffer.Length); writer.Write(mesh.m_IndexBuffer);
                writer.Write(mesh.m_Skin.Count);
                foreach (var skin in mesh.m_Skin) for (int i = 0; i < 4; i++)
                { writer.Write(skin.boneIndex[i]); writer.Write(skin.weight[i]); }
                foreach (var hash in mesh.m_BoneNameHashes) writer.Write(hash);
                writer.Flush(); return bytes.ToArray();
            }
        }

        private class NativeBindData
        {
            public Dictionary<int, Matrix> original = new Dictionary<int, Matrix>();
            public Dictionary<int, Matrix> target = new Dictionary<int, Matrix>();
            public Dictionary<int, Matrix> reference = new Dictionary<int, Matrix>();
            public Dictionary<long, string[]> vertices = new Dictionary<long, string[]>();
            public int bodyBindCount;

            public Matrix Blend(Operations.vVertex vertex, bool native)
            {
                Matrix result = new Matrix();
                for (int i = 0; i < 4; i++)
                {
                    float w = vertex.weights[i];
                    if (w == 0) continue;
                    int b = vertex.boneIndices[i];
                    Require(w > 0 && Finite(w) && original.ContainsKey(b), "Invalid native bind skin influence");
                    Matrix product = Matrix.Transpose(native ? target[b] : original[b]) * reference[b];
                    for (int r = 0; r < 4; r++) for (int c = 0; c < 4; c++) result[r,c] += w * product[r,c];
                }
                return result;
            }

            public Matrix Conversion(Operations.vVertex vertex)
            {
                Matrix result = Blend(vertex, false) * Inverse(Blend(vertex, true));
                Delta(result, result); // reject nonfinite arithmetic
                return result;
            }
        }

        private static NativeBindData ReadNativeBind(string authorityTsv, string[] witness, byte[] embedded)
        {
            string[] lines = embedded == null ? File.ReadAllLines(authorityTsv) : Encoding.UTF8.GetString(embedded).Split(new string[] { "\r\n", "\n" }, StringSplitOptions.None);
            Require(lines.Length > 1 && lines[0] == "path\tbindPoseUnityColumnVector\treferenceWorldUnityColumnVector", "Unknown native bind authority TSV");
            Dictionary<string, string[]> source = new Dictionary<string, string[]>(StringComparer.Ordinal);
            for (int i = 1; i < lines.Length; i++)
            {
                if (String.IsNullOrWhiteSpace(lines[i])) continue;
                string[] fields = lines[i].Split('\t');
                Require(fields.Length == 3 && !source.ContainsKey(fields[0]), "Invalid/duplicate P0 full path");
                source.Add(fields[0], fields);
            }
            NativeBindData data = new NativeBindData();
            foreach (string line in witness)
            {
                string[] b = Columns(line, "BONE");
                if (b != null)
                {
                    int index = Int32.Parse(b[1], CultureInfo.InvariantCulture);
                    Matrix original = ParseMatrix(b[4]);
                    data.original.Add(index, original);
                    string[] row;
                    bool found = source.TryGetValue(b[2], out row);
                    data.reference.Add(index, found ? Matrix.Transpose(ParseMatrix(row[2])) : ParseMatrix(b[3]));
                    bool body = found && row[1].Length > 0;
                    data.target.Add(index, body ? ParseMatrix(row[1]) : original);
                    if (body) data.bodyBindCount++;
                }
                string[] v = Columns(line, "BIND_SPACE_VERTEX");
                if (v != null)
                {
                    Require(v.Length == 6, "Invalid original direction witness");
                    data.vertices.Add(VertexKey(Int32.Parse(v[1]), Int32.Parse(v[2])), v);
                }
            }
            // A dynamic skirt partition may use auxiliary bones exclusively.
            // Such bones deliberately retain the original reference/bind pair.
            Require(data.original.Count > 0 && data.original.Count == data.target.Count && data.original.Count == data.reference.Count,
                "Native bind witness has an empty or incomplete garment palette");
            return data;
        }

        private static NativeBindData ValidateNativeBindWitness(SkinnedMeshRenderer renderer, string[] witness)
        {
            if (Array.IndexOf(witness, NativeBindPolicy) < 0) return null;
            string[] source = null, protectedRow = null, embeddedRow = null;
            foreach (string line in witness)
            {
                string[] row = Columns(line, "BIND_SPACE_AUTHORITY");
                if (row != null) { Require(source == null, "Duplicate bind authority"); source = row; }
                row = Columns(line, "BIND_SPACE_PROTECTED_GEOMETRY");
                if (row != null) { Require(protectedRow == null, "Duplicate geometry signature"); protectedRow = row; }
                row = Columns(line, "BIND_SPACE_SOURCE_DATA");
                if (row != null) { Require(embeddedRow == null, "Duplicate retained bind source"); embeddedRow = row; }
            }
            Require(embeddedRow != null && embeddedRow.Length == 2, "Native bind witness must retain its original authority bytes after scratch cleanup");
            byte[] embedded = Convert.FromBase64String(embeddedRow[1]);
            Require(source != null && source.Length == 3 && Digest(embedded) == source[2], "Native bind source changed");
            Require(protectedRow != null && protectedRow[1] == ProtectedGeometry(renderer.m_Mesh.instance), "Native bind encoding changed weights, indices, UV, colors or triangles");
            NativeBindData data = ReadNativeBind(source[1], witness, embedded);
            Require(data.vertices.Count == renderer.m_Mesh.instance.m_VertexData.m_VertexCount, "Native bind witness must cover every stored vertex");
            return data;
        }

        private static void TransformBindDirections(Matrix conversion, Vector3 oldNormal, Vector4 oldTangent,
            out Vector3 normal, out Vector4 tangent)
        {
            normal = Vector3.TransformNormal(oldNormal, conversion);
            Require(normal.LengthSquared() > 1e-16f, "Native bind conversion produced a zero normal"); normal.Normalize();
            Vector3 t = Vector3.TransformNormal(new Vector3(oldTangent.X, oldTangent.Y, oldTangent.Z), conversion);
            t -= Vector3.Dot(t, normal) * normal;
            Require(t.LengthSquared() > 1e-16f, "Native bind conversion produced a zero tangent"); t.Normalize();
            tangent = new Vector4(t, oldTangent.W);
        }

        private static Vector3 AuditNativeBindVertex(NativeBindData data, Operations.vVertex actual, int submesh, int vertex, Vector3 expectedOldPosition)
        {
            string[] row = data.vertices[VertexKey(submesh, vertex)];
            Vector3 oldPosition = ParseVector(row[3]);
            Require((oldPosition - expectedOldPosition).Length() <= 0.000002f, "Native bind input no longer derives from P3 reference geometry");
            Matrix conversion = data.Conversion(actual);
            Vector3 expected = Vector3.TransformCoordinate(oldPosition, conversion);
            Require((actual.position - expected).Length() <= 0.000002f, "Native bind vertex is not the inverse-skinned original reference vertex");
            Vector3 n; Vector4 t;
            TransformBindDirections(conversion, ParseVector(row[4]), ParseTangent(row[5]), out n, out t);
            Require((actual.normal - n).Length() <= 0.00002f && (actual.tangent - t).Length() <= 0.00002f, "Native bind normal/tangent map changed");
            return expected;
        }

        [Plugin]
        public static void EncodeCandidateNativeBindSpaceV001(AnimatorEditor editor, string rendererName,
            string rigRootName, string nativeBindAuthorityTsv, string expectedReportTsv, string reportTsv)
        {
            string[] witness = File.ReadAllLines(expectedReportTsv);
            Require(Array.IndexOf(witness, NativeBindPolicy) < 0, "Native bind conversion cannot be applied twice");
            AuditSkin(editor, rigRootName, rendererName, witness);
            SkinnedMeshRenderer renderer = Renderer(editor, rendererName);
            Require(renderer.m_Mesh.instance.m_Shapes.channels.Count == 0, "Native bind conversion currently requires the declared STATIC_BASIS_ONLY mesh export");
            NativeBindData data = ReadNativeBind(nativeBindAuthorityTsv, witness, null);
            byte[] beforeBytes = ProtectedGeometryBytes(renderer.m_Mesh.instance);
            string before = Digest(beforeBytes);
            Operations.vMesh geometry = new Operations.vMesh(renderer, true, false);
            List<string> rows = new List<string>(witness);
            rows.RemoveAll(delegate(string line) { return line.StartsWith("#status\t", StringComparison.Ordinal); });
            rows.Add(NativeBindPolicy);
            rows.Add("BIND_SPACE_AUTHORITY\t" + Path.GetFullPath(nativeBindAuthorityTsv) + "\t" + Digest(File.ReadAllBytes(nativeBindAuthorityTsv)));
            rows.Add("BIND_SPACE_SOURCE_DATA\t" + Convert.ToBase64String(File.ReadAllBytes(nativeBindAuthorityTsv)));
            rows.Add("BIND_SPACE_PROTECTED_GEOMETRY\t" + before);
            for (int s = 0; s < geometry.submeshes.Count; s++)
            for (int v = 0; v < geometry.submeshes[s].vertexList.Count; v++)
            {
                Operations.vVertex value = geometry.submeshes[s].vertexList[v];
                rows.Add("BIND_SPACE_VERTEX\t" + s + "\t" + v + "\t" + VectorText(value.position) + "\t" + VectorText(value.normal) + "\t" + TangentText(value.tangent));
                Matrix conversion = data.Conversion(value);
                Vector3 n; Vector4 t;
                TransformBindDirections(conversion, value.normal, value.tangent, out n, out t);
                value.position = Vector3.TransformCoordinate(value.position, conversion);
                value.normal = n; value.tangent = t;
            }
            for (int b = 0; b < renderer.m_Bones.Count; b++) renderer.m_Mesh.instance.m_BindPose[b] = data.target[b];
            geometry.Flush();
            byte[] afterBytes = ProtectedGeometryBytes(renderer.m_Mesh.instance);
            if (before != Digest(afterBytes))
            {
                List<string> differences = new List<string>();
                for (int i = 0; i < Math.Min(beforeBytes.Length, afterBytes.Length) && differences.Count < 24; i++)
                    if (beforeBytes[i] != afterBytes[i]) differences.Add(i + ":" + beforeBytes[i] + ">" + afterBytes[i]);
                string channels = "";
                for (int i = 0; i < renderer.m_Mesh.instance.m_VertexData.m_Channels.Count; i++)
                { var ch = renderer.m_Mesh.instance.m_VertexData.m_Channels[i]; channels += " ch"+i+"="+ch.stream+","+ch.offset+","+ch.dimension+","+ch.format; }
                throw new InvalidDataException("Native bind conversion changed protected geometry; byte lengths=" + beforeBytes.Length + "/" + afterBytes.Length + " first differences=" + String.Join(";", differences.ToArray()) + channels);
            }
            SetCandidateRendererBounds(renderer, geometry, Transform.WorldTransform(RendererTransform(renderer)));
            rows.Add("#nativeBodyBindCount\t" + data.bodyBindCount);
            rows.Add("#preservedAuxiliaryBindCount\t" + (data.target.Count - data.bodyBindCount));
            rows.AddRange(AuditSkin(editor, rigRootName, rendererName, rows.ToArray()));
            rows.Add("#nativeBindStatus\tPASS_P0_NATIVE_BIND_REFERENCE_PRESERVING_V001");
            rows.Add("#status\tPASS_CANDIDATE_RENDERER_SKIN_WORLD_CLOSURE_V002");
            // Preserve the original unconverted source witness beside the new one.
            Require(!File.Exists(expectedReportTsv + ".before-native-bind"), "Original native bind witness backup exists");
            File.Copy(expectedReportTsv, expectedReportTsv + ".before-native-bind");
            WriteReport(expectedReportTsv, rows);
            WriteReport(reportTsv, new List<string> { "#renderer\t" + rendererName, "#nativeBodyBindCount\t" + data.bodyBindCount, "#protectedGeometrySha256\t" + before, "#status\tPASS_P0_NATIVE_BIND_REFERENCE_PRESERVING_V001" });
        }
    }
}
