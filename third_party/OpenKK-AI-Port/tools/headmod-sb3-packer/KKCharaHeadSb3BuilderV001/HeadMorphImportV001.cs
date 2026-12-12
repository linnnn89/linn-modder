using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SB3Utility;
using SlimDX;
using UnityPlugin;

namespace KKCharaHeadSb3V001
{
    // SB3's built-in importer chooses the first submesh with a matching vertex
    // count. H14 has two 230-vertex teeth submeshes, so that loses one payload.
    // FBX keyframes are emitted in contiguous imported-submesh blocks. Preserve
    // that provenance and apply SB3's X reflection to position displacements.
    public static class HeadMorphImport
    {
        public sealed class Result
        {
            public string SourceMesh;
            public string[] SourceGroups;
            public string[] ChannelNames;
            public int ChannelCount;
            public int FrameCount;
            public int DeltaVertexRecords;
            public uint[] SubmeshVertexOffsets;
            public uint[] SubmeshVertexCounts;
            public Dictionary<string, int> KeysPerSubmesh;
            public string Provenance = "contiguous imported submesh block ordinal";
        }

        private static void Require(bool condition, string message)
        {
            if (!condition) throw new InvalidDataException("Head morph import: " + message);
        }

        private static bool Finite(float value)
        {
            return !float.IsNaN(value) && !float.IsInfinity(value);
        }

        private static Vector3 Mirror(Vector3 value, string label)
        {
            Require(Finite(value.X) && Finite(value.Y) && Finite(value.Z),
                "non-finite " + label);
            return new Vector3(-value.X, value.Y, value.Z);
        }

        private static string ClipName(string name)
        {
            Require(!string.IsNullOrEmpty(name), "missing morph group name");
            int end = name.IndexOf(' ');
            Require(end != 0, "missing clip prefix in " + name);
            return end < 0 ? name : name.Substring(0, end);
        }

        public static void PrepareBasisNormals(WorkspaceMesh mesh)
        {
            foreach (var part in mesh.SubmeshList)
            {
                var vertices = part.VertexList;
                HeadMorphSurface fallback = null;
                for (int i = 0; i < vertices.Count; i++)
                {
                    Vector3 normal = vertices[i].Normal;
                    Require(Finite(normal.X) && Finite(normal.Y) && Finite(normal.Z),
                        "non-finite Basis normal on " + mesh.Name + " vertex " + i);
                    if (normal.LengthSquared() < 1e-12f)
                    {
                        // Older FBXs may omit normals. Fill only the missing
                        // split vertex, never recalculate an authored neighbor.
                        if (fallback == null)
                            fallback = new HeadMorphSurface(vertices.Select(v => v.Position).ToArray(),
                                vertices.Select(v => v.Normal).ToArray(),
                                part.FaceList.SelectMany(face => face.VertexIndices).ToArray());
                        normal = fallback.BasisGeometryAt(i);
                        Require(normal.LengthSquared() > 1e-12f,
                            "no Basis normal or nondegenerate triangle on " + mesh.Name + " vertex " + i);
                    }
                    vertices[i].Normal = Vector3.Normalize(normal);
                }
            }
        }

        private static string ChannelName(string clip, ImportedMorphKeyframe key)
        {
            Require(key != null && !string.IsNullOrEmpty(key.Name), "missing keyframe name");
            int suffix = key.Name.LastIndexOf('_');
            int frame;
            Require(suffix > 0 && int.TryParse(key.Name.Substring(suffix + 1), out frame)
                && frame == 0, "only the supplied head's single _0 frames are supported: " + key.Name);
            return clip + "." + key.Name.Substring(0, suffix);
        }

        // Fresh head mesh only: supplying all groups in one call preserves the
        // requested group order and avoids retaining donor blendshape records.
        // Face: { eye_face, kuti_face }; eyebrow mesh: { mayuge }.
        public static Result Build(AnimatorEditor editor, int meshId,
            WorkspaceMesh sourceMesh, WorkspaceMorph[] morphs, bool includeNormals)
        {
            Require(editor != null && meshId >= 0 && meshId < editor.Meshes.Count,
                "invalid target renderer");
            SkinnedMeshRenderer renderer = editor.Meshes[meshId] as SkinnedMeshRenderer;
            Require(renderer != null, "target is not a SkinnedMeshRenderer");
            UnityPlugin.Mesh mesh = Operations.GetMesh(renderer);
            Require(mesh != null, "target renderer has no mesh");
            Require(sourceMesh != null && sourceMesh.SubmeshList != null
                && sourceMesh.SubmeshList.Count > 0, "source has no submeshes");
            Require(morphs != null && morphs.Length > 0, "no morph groups supplied");
            int submeshCount = sourceMesh.SubmeshList.Count;
            Require(mesh.m_SubMeshes.Count == submeshCount,
                "target submesh count differs from imported provenance");

            var surface = includeNormals ? HeadMorphSurface.FromRenderer(renderer) : null;
            uint[] offsets = new uint[submeshCount];
            uint[] counts = new uint[submeshCount];
            uint totalVertices = 0;
            for (int s = 0; s < submeshCount; s++)
            {
                ImportedSubmesh source = sourceMesh.SubmeshList[s];
                Require(sourceMesh.isSubmeshEnabled(source), "disabled imported submesh " + s);
                Require(source.VertexList.Count > 0, "empty imported submesh " + s);
                counts[s] = (uint)source.VertexList.Count;
                offsets[s] = mesh.m_SubMeshes[s].firstVertex;
                Require(mesh.m_SubMeshes[s].vertexCount == counts[s]
                    && offsets[s] == totalVertices,
                    "target submesh vertex layout differs at ordinal " + s);
                totalVertices += counts[s];
            }
            Require(totalVertices == mesh.m_VertexData.m_VertexCount,
                "target vertex total differs from imported submesh layout");

            // Build detached data. Validation errors leave the target unchanged.
            BlendShapeData data = new BlendShapeData();
            List<string> groupNames = new List<string>();
            HashSet<string> channelNames = new HashSet<string>(StringComparer.Ordinal);
            Dictionary<string, int> keyCounts = new Dictionary<string, int>(StringComparer.Ordinal);
            foreach (WorkspaceMorph morph in morphs)
            {
                Require(morph != null && morph.KeyframeList != null, "missing morph payload");
                string clip = ClipName(morph.Name);
                Require(!keyCounts.ContainsKey(clip), "duplicate group " + clip);
                Require(morph.KeyframeList.Count > 0
                    && morph.KeyframeList.Count % submeshCount == 0,
                    clip + " does not contain one complete keyframe block per imported submesh");
                int keysPerBlock = morph.KeyframeList.Count / submeshCount;
                keyCounts.Add(clip, keysPerBlock);
                groupNames.Add(morph.Name);

                // Within-block key order can differ (observed in kuti_face).
                // Match by key name after assigning each block its submesh.
                List<Dictionary<string, ImportedMorphKeyframe>> blocks =
                    new List<Dictionary<string, ImportedMorphKeyframe>>();
                List<string> orderedKeys = new List<string>();
                for (int s = 0; s < submeshCount; s++)
                {
                    Dictionary<string, ImportedMorphKeyframe> block =
                        new Dictionary<string, ImportedMorphKeyframe>(StringComparer.Ordinal);
                    for (int k = 0; k < keysPerBlock; k++)
                    {
                        ImportedMorphKeyframe key = morph.KeyframeList[s * keysPerBlock + k];
                        string name = ChannelName(clip, key);
                        Require(morph.isMorphKeyframeEnabled(key), "disabled key " + name);
                        Require(string.IsNullOrEmpty(morph.getMorphKeyframeNewName(key)),
                            "workspace key renaming is unsupported: " + name);
                        Require(key.VertexList != null && key.VertexList.Count == counts[s],
                            name + " vertex count differs for submesh ordinal " + s);
                        Require(Finite(key.Weight) && key.Weight > 0,
                            name + " has invalid full weight");
                        Require(!block.ContainsKey(name), "duplicate key in submesh block: " + name);
                        block.Add(name, key);
                        if (s == 0) orderedKeys.Add(name);
                    }
                    Require(s == 0 || orderedKeys.All(block.ContainsKey),
                        clip + " key-name set differs in submesh block " + s);
                    blocks.Add(block);
                }

                foreach (string name in orderedKeys)
                {
                    Require(channelNames.Add(name), "duplicate output channel " + name);
                    float fullWeight = blocks[0][name].Weight;
                    MeshBlendShapeChannel channel = new MeshBlendShapeChannel();
                    channel.name = name;
                    channel.nameHash = Animator.StringToHash(name);
                    channel.frameIndex = data.shapes.Count;
                    channel.frameCount = 1;
                    MeshBlendShape shape = new MeshBlendShape();
                    shape.firstVertex = (uint)data.vertices.Count;
                    shape.vertexCount = totalVertices;
                    shape.hasNormals = includeNormals;
                    shape.hasTangents = includeNormals;
                    for (int s = 0; s < submeshCount; s++)
                    {
                        ImportedMorphKeyframe key = blocks[s][name];
                        Require(key.Weight == fullWeight,
                            name + " full weight differs between submeshes");
                        for (int v = 0; v < key.VertexList.Count; v++)
                        {
                            ImportedVertex imported = key.VertexList[v];
                            BlendShapeVertex delta = new BlendShapeVertex();
                            delta.index = offsets[s] + (uint)v;
                            delta.vertex = Mirror(imported.Position, name + " position delta");
                            if (includeNormals)
                            {
                                delta.tangent = Mirror(new Vector3(imported.Tangent.X,
                                    imported.Tangent.Y, imported.Tangent.Z), name + " tangent delta");
                            }
                            // Keep zero position/normal deltas: minSquaredDistance=0
                            // in stock SB3 includes every vertex, including static keys.
                            data.vertices.Add(delta);
                        }
                    }
                    if (surface != null) surface.WriteFrame(data.vertices, (int)shape.firstVertex);
                    data.channels.Add(channel);
                    data.shapes.Add(shape);
                    data.fullWeights.Add(fullWeight);
                }
            }

            mesh.m_Shapes = data;
            renderer.m_BlendShapeWeights = Enumerable.Repeat(0f, data.channels.Count).ToList();
            editor.Changed = true;
            Result result = new Result();
            result.SourceMesh = sourceMesh.Name;
            result.SourceGroups = groupNames.ToArray();
            result.ChannelNames = data.channels.Select(c => c.name).ToArray();
            result.ChannelCount = data.channels.Count;
            result.FrameCount = data.shapes.Count;
            result.DeltaVertexRecords = data.vertices.Count;
            result.SubmeshVertexOffsets = offsets;
            result.SubmeshVertexCounts = counts;
            result.KeysPerSubmesh = keyCounts;
            Report.ReportLog("HEAD_MORPH_IMPORT_OK mesh=" + sourceMesh.Name
                + " channels=" + result.ChannelCount + " frames=" + result.FrameCount
                + " submeshes=" + submeshCount);
            return result;
        }
    }
}
