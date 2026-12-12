using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using SB3Utility;

namespace KKCharaCandidateHalfImportV001
{
    public static class Plugins
    {
        private sealed class VertexSnapshot
        {
            public ImportedVertex Vertex;
            public float[] Weights;
            public byte[] Indices;
            public float[] ReplacementWeights;
            public byte[] ReplacementIndices;
        }

        private sealed class Snapshot
        {
            public ImportedMesh Mesh;
            public List<ImportedBone> BoneList;
            public ImportedBone[] Bones;
            public List<VertexSnapshot> Vertices;
            public string Report;
        }

        private static readonly Dictionary<ImportedMesh, Snapshot> Pending = new Dictionary<ImportedMesh, Snapshot>();
        private static readonly object Gate = new object();
        private static readonly CultureInfo Culture = CultureInfo.InvariantCulture;
        private static void Require(bool value, string message) { if (!value) throw new InvalidDataException(message); }
        private static bool Finite(float value) { return !Single.IsNaN(value) && !Single.IsInfinity(value); }
        private static string F(float value) { return value.ToString("R", Culture); }
        private static long Key(int submesh, int vertex) { return ((long)submesh << 32) | (uint)vertex; }

        private static ImportedMesh Mesh(IImported imported, int index)
        {
            Require(imported != null && imported.MeshList != null && index >= 0 && index < imported.MeshList.Count,
                    "Half-import source mesh index is invalid");
            ImportedMesh result = imported.MeshList[index];
            Require(result != null && result.BoneList != null && result.SubmeshList != null,
                    "Half-import source mesh payload is missing");
            return result;
        }

        private static string Weights(ImportedVertex vertex, int paletteCount)
        {
            Require(vertex != null && vertex.Weights != null && vertex.BoneIndices != null
                    && vertex.Weights.Length == 4 && vertex.BoneIndices.Length == 4,
                    "Normal source requires four explicit weights and bone indices");
            float sum = 0f;
            List<string> cells = new List<string>();
            for (int i = 0; i < 4; i++)
            {
                float weight = vertex.Weights[i];
                Require(Finite(weight) && weight >= 0f, "Normal source has negative/nonfinite weights");
                Require(weight == 0f || vertex.BoneIndices[i] < paletteCount, "Normal positive weight palette index is invalid");
                sum += weight;
                cells.Add((weight == 0f ? 0 : vertex.BoneIndices[i]).ToString(Culture));
                cells.Add(F(weight));
            }
            Require(Math.Abs(sum - 1f) <= 0.001f, "Normal source weights do not sum to one; implicit normalization is forbidden");
            return String.Join(",", cells.ToArray());
        }

        private static HashSet<ImportedVertex> ValidateNormal(ImportedMesh normal)
        {
            Require(normal.BoneList.Count > 0 && normal.BoneList.Count < 256, "Normal palette must contain 1..255 bones");
            HashSet<string> names = new HashSet<string>(StringComparer.Ordinal);
            foreach (ImportedBone bone in normal.BoneList)
            {
                Require(bone != null && !String.IsNullOrWhiteSpace(bone.Name) && names.Add(bone.Name),
                        "Normal palette has missing or duplicate bone paths");
                for (int r = 0; r < 4; r++) for (int c = 0; c < 4; c++)
                    Require(Finite(bone.Matrix[r, c]), "Normal bind matrix is nonfinite");
            }
            Dictionary<string, string> duplicateWeights = new Dictionary<string, string>(StringComparer.Ordinal);
            HashSet<ImportedVertex> vertices = new HashSet<ImportedVertex>();
            foreach (ImportedSubmesh part in normal.SubmeshList)
            {
                Require(part != null && part.VertexList != null, "Normal submesh vertices are missing");
                foreach (ImportedVertex vertex in part.VertexList)
                {
                    string weights = Weights(vertex, normal.BoneList.Count);
                    Require(vertex.UV != null, "Normal source UV evidence is missing");
                    List<string> cells = new List<string> { F(vertex.Position.X), F(vertex.Position.Y), F(vertex.Position.Z) };
                    foreach (float uv in vertex.UV) cells.Add(F(uv));
                    string key = String.Join(",", cells.ToArray());
                    if (duplicateWeights.ContainsKey(key))
                        Require(duplicateWeights[key] == weights, "Normal duplicate source vertices have conflicting weights");
                    else duplicateWeights.Add(key, weights);
                    vertices.Add(vertex);
                }
            }
            Require(vertices.Count > 0, "Normal source has no vertices");
            return vertices;
        }

        private static Dictionary<long, int[]> ReadMap(string path, ImportedMesh half, ImportedMesh normal)
        {
            Require(!String.IsNullOrWhiteSpace(path) && File.Exists(path), "Proved imported half-normal vertex map is required");
            string[] lines = File.ReadAllLines(path, Encoding.UTF8);
            Require(lines.Length > 0, "Half-normal vertex map is empty");
            string[] header = lines[0].TrimStart('\uFEFF').Split('\t');
            string[] names = { "halfSubmesh", "halfVertex", "normalSubmesh", "normalVertex" };
            int[] columns = new int[4];
            int firstValue;
            bool hasHeader = !Int32.TryParse(header[0], NumberStyles.None, Culture, out firstValue);
            for (int i = 0; i < 4; i++)
            {
                columns[i] = hasHeader ? Array.IndexOf(header, names[i]) : i;
                Require(columns[i] >= 0, "Half-normal vertex map column missing: " + names[i]);
            }
            Dictionary<long, int[]> result = new Dictionary<long, int[]>();
            for (int line = hasHeader ? 1 : 0; line < lines.Length; line++)
            {
                if (String.IsNullOrWhiteSpace(lines[line]) || lines[line].StartsWith("#", StringComparison.Ordinal)) continue;
                string[] cells = lines[line].Split('\t');
                int[] values = new int[4];
                for (int i = 0; i < 4; i++)
                    Require(columns[i] < cells.Length && Int32.TryParse(cells[columns[i]], NumberStyles.None, Culture, out values[i]),
                            "Invalid half-normal vertex map row " + line);
                Require(values[0] >= 0 && values[0] < half.SubmeshList.Count
                        && values[1] >= 0 && values[1] < half.SubmeshList[values[0]].VertexList.Count,
                        "Half vertex map index is outside the actual imported mesh");
                Require(values[2] >= 0 && values[2] < normal.SubmeshList.Count
                        && values[3] >= 0 && values[3] < normal.SubmeshList[values[2]].VertexList.Count,
                        "Normal vertex map index is outside the actual imported mesh");
                long key = Key(values[0], values[1]);
                Require(!result.ContainsKey(key), "Duplicate half vertex map entry");
                result.Add(key, new int[] { values[2], values[3] });
            }
            int count = 0;
            for (int s = 0; s < half.SubmeshList.Count; s++) for (int v = 0; v < half.SubmeshList[s].VertexList.Count; v++)
            {
                Require(result.ContainsKey(Key(s, v)), "Half vertex is not covered by the proved map");
                count++;
            }
            Require(count > 0 && result.Count == count, "Half vertex map coverage differs from the actual imported mesh");
            return result;
        }

        private static void Restore(Snapshot snapshot)
        {
            // WorkspaceMesh retains the same list reference from ImportedEditor.
            // Restore contents in place as well as the source property reference.
            snapshot.BoneList.Clear();
            snapshot.BoneList.AddRange(snapshot.Bones);
            snapshot.Mesh.BoneList = snapshot.BoneList;
            foreach (VertexSnapshot vertex in snapshot.Vertices)
            {
                vertex.Vertex.Weights = vertex.Weights;
                vertex.Vertex.BoneIndices = vertex.Indices;
            }
        }

        [Plugin]
        public static void PrepareCandidateImportedHalfSkinV001(IImported imported, int meshIndex,
            IImported normalImported, int normalMeshIndex, string halfVertexMapTsv, string reportTsv)
        {
            lock (Gate)
            {
                ImportedMesh half = Mesh(imported, meshIndex), normal = Mesh(normalImported, normalMeshIndex);
                Require(!Pending.ContainsKey(half), "Half source already has a pending temporary skin; restore first");
                Require(!Object.ReferenceEquals(half, normal) && !Object.ReferenceEquals(half.BoneList, normal.BoneList),
                        "Temporary half skin must not share the normal source mesh or palette list");
                foreach (Snapshot pending in Pending.Values)
                    Require(!Object.ReferenceEquals(pending.Mesh, normal), "Normal authority cannot be another temporarily modified half");
                HashSet<ImportedVertex> normalVertices = ValidateNormal(normal);
                Dictionary<long, int[]> map = ReadMap(halfVertexMapTsv, half, normal);
                Snapshot snapshot = new Snapshot { Mesh = half, BoneList = half.BoneList, Bones = half.BoneList.ToArray(),
                    Vertices = new List<VertexSnapshot>(), Report = Path.GetFullPath(reportTsv) };
                HashSet<ImportedVertex> halfVertices = new HashSet<ImportedVertex>();
                for (int s = 0; s < half.SubmeshList.Count; s++) for (int v = 0; v < half.SubmeshList[s].VertexList.Count; v++)
                {
                    ImportedVertex target = half.SubmeshList[s].VertexList[v];
                    Require(target != null && !normalVertices.Contains(target) && halfVertices.Add(target),
                            "Temporary half vertices must be distinct and not alias the normal authority");
                    int[] sourceIndex = map[Key(s, v)];
                    ImportedVertex source = normal.SubmeshList[sourceIndex[0]].VertexList[sourceIndex[1]];
                    byte[] indices = (byte[])source.BoneIndices.Clone();
                    for (int i = 0; i < 4; i++) if (source.Weights[i] == 0f) indices[i] = 0;
                    snapshot.Vertices.Add(new VertexSnapshot { Vertex = target, Weights = target.Weights, Indices = target.BoneIndices,
                        ReplacementWeights = (float[])source.Weights.Clone(), ReplacementIndices = indices });
                }
                List<ImportedBone> replacement = new List<ImportedBone>();
                foreach (ImportedBone bone in normal.BoneList) replacement.Add(new ImportedBone { Name = bone.Name, Matrix = bone.Matrix });
                Require(!File.Exists(snapshot.Report), "Half import report must use a new path");
                Directory.CreateDirectory(Path.GetDirectoryName(snapshot.Report));
                // All mapping, weights, aliasing and output checks precede the first mutation.
                Pending.Add(half, snapshot);
                try
                {
                    half.BoneList.Clear();
                    half.BoneList.AddRange(replacement);
                    foreach (VertexSnapshot vertex in snapshot.Vertices)
                    {
                        vertex.Vertex.Weights = vertex.ReplacementWeights;
                        vertex.Vertex.BoneIndices = vertex.ReplacementIndices;
                    }
                    using (StreamWriter writer = new StreamWriter(new FileStream(snapshot.Report, FileMode.CreateNew, FileAccess.Write), new UTF8Encoding(false)))
                    {
                        writer.WriteLine("CANDIDATE_IMPORTED_HALF_SKIN_V001");
                        writer.WriteLine("#phase\tPREPARED");
                        writer.WriteLine("#vertexCount\t" + snapshot.Vertices.Count);
                        writer.WriteLine("#originalHalfPaletteCount\t" + snapshot.Bones.Length);
                        writer.WriteLine("#normalPaletteCount\t" + replacement.Count);
                        writer.WriteLine("#vertexMapTsv\t" + Path.GetFullPath(halfVertexMapTsv));
                        writer.WriteLine("#geometryUvFramesChanged\tfalse");
                        writer.WriteLine("#normalSourceMutated\tfalse");
                        writer.WriteLine("#sourceFileMutated\tfalse");
                    }
                }
                catch
                {
                    Restore(snapshot);
                    Pending.Remove(half);
                    throw;
                }
            }
        }

        [Plugin]
        public static void RestoreCandidateImportedHalfSkinV001(IImported imported, int meshIndex)
        {
            lock (Gate)
            {
                ImportedMesh half = Mesh(imported, meshIndex);
                Snapshot snapshot;
                Require(Pending.TryGetValue(half, out snapshot), "Half source has no pending temporary skin to restore");
                Restore(snapshot);
                Pending.Remove(half);
                using (StreamWriter writer = new StreamWriter(snapshot.Report, true, new UTF8Encoding(false)))
                {
                    writer.WriteLine("#phase\tRESTORED");
                    writer.WriteLine("#originalPaletteAndVertexArrayReferencesRestored\ttrue");
                    writer.WriteLine("#status\tPASS_CANDIDATE_IMPORTED_HALF_SKIN_RESTORED_V001");
                }
            }
        }
    }
}
