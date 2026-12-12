using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEngine;

namespace KKChara.BepInEx
{
    internal static class MeshCapture
    {
        public static float[] SampleVertices(ChaControl character, string rendererName, out string rendererPath)
        {
            var renderer = FindRenderer(character, rendererName);
            rendererPath = TransformPath(renderer.transform);
            var baked = new Mesh();
            try
            {
                renderer.BakeMesh(baked);
                var vertices = baked.vertices;
                var result = new float[vertices.Length * 3];
                var toRoot = character.transform.worldToLocalMatrix * renderer.transform.localToWorldMatrix;
                for (var index = 0; index < vertices.Length; index++)
                {
                    var transformed = toRoot.MultiplyPoint3x4(vertices[index]);
                    var offset = index * 3;
                    result[offset] = transformed.x;
                    result[offset + 1] = transformed.y;
                    result[offset + 2] = transformed.z;
                }
                return result;
            }
            finally
            {
                UnityEngine.Object.Destroy(baked);
            }
        }

        internal static SkinnedMeshRenderer FindRenderer(ChaControl character, string rendererName)
        {
            var discovered = character.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            SkinnedMeshRenderer best = null;
            for (var index = 0; index < discovered.Length; index++)
            {
                var candidate = discovered[index];
                if (candidate == null || candidate.sharedMesh == null || candidate.name != rendererName)
                    continue;

                var path = TransformPath(candidate.transform);
                if (path.IndexOf("Highlight_", StringComparison.OrdinalIgnoreCase) >= 0)
                    continue;
                if (best == null || candidate.sharedMesh.vertexCount > best.sharedMesh.vertexCount)
                    best = candidate;
            }

            if (best == null)
                throw new InvalidOperationException("Required renderer was not found: " + rendererName);
            return best;
        }

        public static SkinningDocument ExportSkinning(ChaControl character, string rendererName)
        {
            var renderer = FindRenderer(character, rendererName);
            var mesh = renderer.sharedMesh;
            var vertices = mesh.vertices;
            var localVertices = new float[vertices.Length * 3];
            for (var index = 0; index < vertices.Length; index++)
            {
                var offset = index * 3;
                localVertices[offset] = vertices[index].x;
                localVertices[offset + 1] = vertices[index].y;
                localVertices[offset + 2] = vertices[index].z;
            }

            var bindposes = mesh.bindposes;
            var rendererBones = renderer.bones;
            if (bindposes.Length != rendererBones.Length)
                throw new InvalidOperationException("Renderer bone and bindpose counts differ: " + rendererName);
            var bones = new SkinningBoneDocument[rendererBones.Length];
            for (var index = 0; index < rendererBones.Length; index++)
            {
                var bone = rendererBones[index];
                if (bone == null)
                    throw new InvalidOperationException(
                        "Renderer " + rendererName + " contains a null bone at index " + index + ".");
                var rootMatrix = character.transform.worldToLocalMatrix * bone.localToWorldMatrix * bindposes[index];
                bones[index] = new SkinningBoneDocument
                {
                    name = bone.name,
                    path = TransformPath(bone),
                    rootMatrix = MatrixValues(rootMatrix),
                };
            }

            var boneWeights = mesh.boneWeights;
            if (boneWeights.Length != vertices.Length)
                throw new InvalidOperationException(
                    "Renderer " + rendererName + " bone-weight count does not match its vertices.");
            var weights = new SkinningWeightDocument[boneWeights.Length];
            for (var index = 0; index < boneWeights.Length; index++)
            {
                var weight = boneWeights[index];
                weights[index] = new SkinningWeightDocument
                {
                    weights = new[] { weight.weight0, weight.weight1, weight.weight2, weight.weight3 },
                    boneIndices = new[] { weight.boneIndex0, weight.boneIndex1, weight.boneIndex2, weight.boneIndex3 },
                };
            }

            float[] runtimeVertices;
            float[] localJacobians;
            CaptureLocalJacobians(character, renderer, vertices, out runtimeVertices, out localJacobians);

            return new SkinningDocument
            {
                rendererName = renderer.name,
                rendererPath = TransformPath(renderer.transform),
                localVertices = localVertices,
                runtimeVertices = runtimeVertices,
                localJacobians = localJacobians,
                bones = bones,
                weights = weights,
            };
        }

        private static void CaptureLocalJacobians(
            ChaControl character,
            SkinnedMeshRenderer renderer,
            Vector3[] localVertices,
            out float[] runtimeVertices,
            out float[] localJacobians)
        {
            const float epsilon = 0.001f;
            var originalMesh = renderer.sharedMesh;
            var workingMesh = UnityEngine.Object.Instantiate(originalMesh);
            var baked = new Mesh();
            try
            {
                runtimeVertices = BakeRootVertices(character, renderer, baked);
                localJacobians = new float[localVertices.Length * 9];
                renderer.sharedMesh = workingMesh;
                for (var axis = 0; axis < 3; axis++)
                {
                    var shifted = (Vector3[])localVertices.Clone();
                    for (var vertexIndex = 0; vertexIndex < shifted.Length; vertexIndex++)
                    {
                        if (axis == 0) shifted[vertexIndex].x += epsilon;
                        else if (axis == 1) shifted[vertexIndex].y += epsilon;
                        else shifted[vertexIndex].z += epsilon;
                    }
                    workingMesh.vertices = shifted;
                    workingMesh.bounds = originalMesh.bounds;
                    var sampled = BakeRootVertices(character, renderer, baked);
                    for (var vertexIndex = 0; vertexIndex < localVertices.Length; vertexIndex++)
                    {
                        var pointOffset = vertexIndex * 3;
                        var matrixOffset = vertexIndex * 9;
                        for (var component = 0; component < 3; component++)
                        {
                            localJacobians[matrixOffset + component * 3 + axis] =
                                (sampled[pointOffset + component] - runtimeVertices[pointOffset + component]) / epsilon;
                        }
                    }
                }
            }
            finally
            {
                renderer.sharedMesh = originalMesh;
                UnityEngine.Object.Destroy(workingMesh);
                UnityEngine.Object.Destroy(baked);
            }
        }

        private static float[] BakeRootVertices(ChaControl character, SkinnedMeshRenderer renderer, Mesh baked)
        {
            baked.Clear();
            renderer.BakeMesh(baked);
            var vertices = baked.vertices;
            var result = new float[vertices.Length * 3];
            var toRoot = character.transform.worldToLocalMatrix * renderer.transform.localToWorldMatrix;
            for (var index = 0; index < vertices.Length; index++)
            {
                var transformed = toRoot.MultiplyPoint3x4(vertices[index]);
                var offset = index * 3;
                result[offset] = transformed.x;
                result[offset + 1] = transformed.y;
                result[offset + 2] = transformed.z;
            }
            return result;
        }

        private static float[] MatrixValues(Matrix4x4 matrix)
        {
            var values = new float[16];
            for (var row = 0; row < 4; row++)
                for (var column = 0; column < 4; column++)
                    values[row * 4 + column] = matrix[row, column];
            return values;
        }

        public static RendererDocument[] Export(ChaControl character, string directory)
        {
            var discovered = character.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            var renderers = new List<SkinnedMeshRenderer>(discovered.Length);
            for (var index = 0; index < discovered.Length; index++)
            {
                var renderer = discovered[index];
                if (renderer.sharedMesh != null && renderer.sharedMesh.vertexCount > 0)
                    renderers.Add(renderer);
            }
            renderers.Sort(new RendererPathComparer());
            var records = new List<RendererDocument>(renderers.Count);

            for (var index = 0; index < renderers.Count; index++)
            {
                var renderer = renderers[index];
                var baked = new Mesh();
                try
                {
                    renderer.BakeMesh(baked);
                    var filename = index.ToString("D3", CultureInfo.InvariantCulture)
                        + "_"
                        + Sanitize(renderer.name)
                        + ".obj";
                    var path = Path.Combine(directory, filename);
                    ExportObj(character.transform, renderer.transform, baked, renderer.sharedMaterials, path);
                    var materialCapture = CaptureMaterials(renderer, directory, index);
                    records.Add(new RendererDocument
                    {
                        name = renderer.name,
                        path = TransformPath(renderer.transform),
                        category = Classify(renderer.name),
                        vertices = baked.vertexCount,
                        triangles = baked.triangles.Length / 3,
                        uvs = baked.uv == null ? 0 : baked.uv.Length,
                        subMeshes = baked.subMeshCount,
                        meshFile = filename,
                        materials = MaterialNames(renderer.sharedMaterials),
                        shaders = materialCapture.shaders,
                        mainTextureNames = materialCapture.mainTextureNames,
                        mainTextureFiles = materialCapture.mainTextureFiles,
                        mainTextureScale = materialCapture.mainTextureScale,
                        mainTextureOffset = materialCapture.mainTextureOffset,
                    });
                }
                finally
                {
                    UnityEngine.Object.Destroy(baked);
                }
            }

            return records.ToArray();
        }

        private sealed class RendererPathComparer : IComparer<SkinnedMeshRenderer>
        {
            public int Compare(SkinnedMeshRenderer left, SkinnedMeshRenderer right)
            {
                return string.CompareOrdinal(TransformPath(left.transform), TransformPath(right.transform));
            }
        }

        private static string[] MaterialNames(Material[] materials)
        {
            var names = new string[materials.Length];
            for (var index = 0; index < materials.Length; index++)
                names[index] = materials[index] == null ? string.Empty : materials[index].name;
            return names;
        }

        private static void ExportObj(
            Transform root,
            Transform rendererTransform,
            Mesh mesh,
            Material[] materials,
            string path)
        {
            var toRoot = root.worldToLocalMatrix * rendererTransform.localToWorldMatrix;
            var culture = CultureInfo.InvariantCulture;
            using (var writer = new StreamWriter(path, false, new UTF8Encoding(false)))
            {
                writer.WriteLine("# KKChara runtime mesh capture");
                foreach (var vertex in mesh.vertices)
                {
                    var transformed = toRoot.MultiplyPoint3x4(vertex);
                    writer.Write("v ");
                    writer.Write(transformed.x.ToString("R", culture));
                    writer.Write(" ");
                    writer.Write(transformed.y.ToString("R", culture));
                    writer.Write(" ");
                    writer.WriteLine(transformed.z.ToString("R", culture));
                }

                var uv = mesh.uv;
                var hasUv = uv != null && uv.Length == mesh.vertexCount;
                if (hasUv)
                {
                    foreach (var coordinate in uv)
                    {
                        writer.Write("vt ");
                        writer.Write(coordinate.x.ToString("R", culture));
                        writer.Write(" ");
                        writer.WriteLine(coordinate.y.ToString("R", culture));
                    }
                }

                for (var subMesh = 0; subMesh < mesh.subMeshCount; subMesh++)
                {
                    var materialName = subMesh < materials.Length && materials[subMesh] != null
                        ? materials[subMesh].name
                        : "material_" + subMesh.ToString(culture);
                    writer.WriteLine("usemtl " + Sanitize(materialName));
                    var triangles = mesh.GetTriangles(subMesh);
                    for (var index = 0; index < triangles.Length; index += 3)
                    {
                        writer.Write("f ");
                        WriteFaceIndex(writer, triangles[index], hasUv, culture);
                        writer.Write(" ");
                        WriteFaceIndex(writer, triangles[index + 1], hasUv, culture);
                        writer.Write(" ");
                        WriteFaceIndex(writer, triangles[index + 2], hasUv, culture);
                        writer.WriteLine();
                    }
                }
            }
        }

        private static void WriteFaceIndex(TextWriter writer, int index, bool hasUv, CultureInfo culture)
        {
            var value = (index + 1).ToString(culture);
            if (hasUv)
                writer.Write(value + "/" + value);
            else
                writer.Write(value);
        }

        private sealed class MaterialCapture
        {
            public string[] shaders;
            public string[] mainTextureNames;
            public string[] mainTextureFiles;
            public float[] mainTextureScale;
            public float[] mainTextureOffset;
        }

        private static MaterialCapture CaptureMaterials(
            SkinnedMeshRenderer renderer,
            string directory,
            int rendererIndex)
        {
            var materials = renderer.sharedMaterials;
            var capture = new MaterialCapture
            {
                shaders = new string[materials.Length],
                mainTextureNames = new string[materials.Length],
                mainTextureFiles = new string[materials.Length],
                mainTextureScale = new float[materials.Length * 2],
                mainTextureOffset = new float[materials.Length * 2],
            };
            for (var index = 0; index < materials.Length; index++)
            {
                var material = materials[index];
                if (material == null)
                    continue;
                capture.shaders[index] = material.shader == null ? string.Empty : material.shader.name;
                var texture = material.mainTexture;
                capture.mainTextureNames[index] = texture == null ? string.Empty : texture.name;
                var scale = material.mainTextureScale;
                var offset = material.mainTextureOffset;
                capture.mainTextureScale[index * 2] = scale.x;
                capture.mainTextureScale[index * 2 + 1] = scale.y;
                capture.mainTextureOffset[index * 2] = offset.x;
                capture.mainTextureOffset[index * 2 + 1] = offset.y;
                if (texture == null || !ShouldExportMaterialTexture(renderer.name))
                    continue;
                var filename = rendererIndex.ToString("D3", CultureInfo.InvariantCulture)
                    + "_"
                    + Sanitize(renderer.name)
                    + "_material_"
                    + index.ToString("D2", CultureInfo.InvariantCulture)
                    + "_MainTex.png";
                ExportTexture(texture, Path.Combine(directory, filename));
                capture.mainTextureFiles[index] = filename;
            }
            return capture;
        }

        private static bool ShouldExportMaterialTexture(string rendererName)
        {
            return rendererName == "cf_O_face"
                || rendererName == "cf_O_mayuge"
                || rendererName == "cf_O_noseline"
                || rendererName == "cf_O_eyeline"
                || rendererName == "cf_O_eyeline_low"
                || rendererName == "cf_Ohitomi_L"
                || rendererName == "cf_Ohitomi_R"
                || rendererName == "cf_Ohitomi_L02"
                || rendererName == "cf_Ohitomi_R02";
        }

        private static void ExportTexture(Texture source, string path)
        {
            var width = Math.Max(1, source.width);
            var height = Math.Max(1, source.height);
            var temporary = RenderTexture.GetTemporary(width, height, 0, RenderTextureFormat.ARGB32);
            var previous = RenderTexture.active;
            Texture2D readable = null;
            try
            {
                Graphics.Blit(source, temporary);
                RenderTexture.active = temporary;
                readable = new Texture2D(width, height, TextureFormat.RGBA32, false);
                readable.ReadPixels(new Rect(0, 0, width, height), 0, 0);
                readable.Apply(false, false);
                File.WriteAllBytes(path, readable.EncodeToPNG());
            }
            finally
            {
                RenderTexture.active = previous;
                if (readable != null)
                    UnityEngine.Object.Destroy(readable);
                RenderTexture.ReleaseTemporary(temporary);
            }
        }

        private static string TransformPath(Transform transform)
        {
            var parts = new Stack<string>();
            for (var current = transform; current != null; current = current.parent)
                parts.Push(current.name);
            return string.Join("/", parts.ToArray());
        }

        private static string Classify(string value)
        {
            var name = value.ToLowerInvariant();
            if (ContainsAny(name, new[] { "hair", "kami" })) return "hair";
            if (ContainsAny(name, new[] { "cloth", "top", "bot", "bra", "shorts", "shoe", "sock" })) return "clothing";
            if (ContainsAny(name, new[] { "accessory", "acs", "acc_" })) return "accessory";
            if (ContainsAny(name, new[] { "face", "head", "eye", "mouth", "tooth" })) return "face";
            if (ContainsAny(name, new[] { "body", "hand", "leg", "arm" })) return "body";
            return "unknown";
        }

        private static bool ContainsAny(string value, string[] tokens)
        {
            for (var index = 0; index < tokens.Length; index++)
            {
                if (value.IndexOf(tokens[index], StringComparison.Ordinal) >= 0)
                    return true;
            }
            return false;
        }

        private static string Sanitize(string value)
        {
            var result = new StringBuilder(value.Length);
            foreach (var character in value)
            {
                result.Append(char.IsLetterOrDigit(character) || character == '-' || character == '_'
                    ? character
                    : '_');
            }
            return result.Length == 0 ? "mesh" : result.ToString();
        }
    }
}
