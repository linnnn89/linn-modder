using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using UnityEngine;

namespace KKChara.BepInEx
{
    internal static class NativeBodySnapshot
    {
        public static NativeBodySnapshotDocument Export(
            ChaControl character,
            string rendererName,
            string directory,
            string manifestName,
            string poseMode)
        {
            var renderer = MeshCapture.FindRenderer(character, rendererName);
            var mesh = renderer.sharedMesh;
            var rendererBones = renderer.bones;
            var bindPoses = mesh.bindposes;
            if (rendererBones.Length != bindPoses.Length)
                throw new InvalidOperationException(
                    "Renderer bone and bindpose counts differ for native snapshot: " + rendererName);
            var skeletonRoot = FindSkeletonRoot(character.transform, renderer.rootBone);
            var bones = CaptureBones(character, skeletonRoot, rendererBones, bindPoses);
            var prefix = "body-native";
            var files = new List<NativeBodyDataFileDocument>();

            WriteVector3File(directory, prefix + "-raw-positions.f32", "rawPositions", mesh.vertices, files);
            WriteVector3File(directory, prefix + "-raw-normals.f32", "rawNormals", mesh.normals, files);
            WriteVector4File(directory, prefix + "-raw-tangents.f32", "rawTangents", mesh.tangents, files);
            WriteVector2File(directory, prefix + "-uv0.f32", "uv0", mesh.uv, files);
            WriteVector2File(directory, prefix + "-uv1.f32", "uv1", mesh.uv2, files);
            WriteVector2File(directory, prefix + "-uv2.f32", "uv2", mesh.uv3, files);
            WriteVector2File(directory, prefix + "-uv3.f32", "uv3", mesh.uv4, files);
            WriteColorFile(directory, prefix + "-colors.rgba8", "colors", mesh.colors32, files);

            WriteMatrixFile(directory, prefix + "-bindposes.f32", "bindPoses", bindPoses, files);
            WriteWeights(directory, prefix, mesh.boneWeights, mesh.vertexCount, files);

            var baked = new Mesh();
            try
            {
                renderer.BakeMesh(baked);
                if (baked.vertexCount != mesh.vertexCount)
                    throw new InvalidOperationException("Baked body topology differs from the bind mesh.");
                var toCharacter = character.transform.worldToLocalMatrix * renderer.transform.localToWorldMatrix;
                WriteTransformedVector3File(
                    directory,
                    prefix + "-runtime-positions.f32",
                    "runtimePositions",
                    baked.vertices,
                    toCharacter,
                    true,
                    files);
                WriteTransformedVector3File(
                    directory,
                    prefix + "-runtime-normals.f32",
                    "runtimeNormals",
                    baked.normals,
                    toCharacter,
                    false,
                    files);
            }
            finally
            {
                UnityEngine.Object.Destroy(baked);
            }

            var subMeshes = new NativeBodySubMeshDocument[mesh.subMeshCount];
            for (var index = 0; index < mesh.subMeshCount; index++)
            {
                var role = "triangles:" + index.ToString(CultureInfo.InvariantCulture);
                var triangles = mesh.GetTriangles(index);
                WriteIntFile(
                    directory,
                    prefix + "-submesh-" + index.ToString("D2", CultureInfo.InvariantCulture) + "-triangles.i32",
                    role,
                    triangles,
                    3,
                    files);
                subMeshes[index] = new NativeBodySubMeshDocument
                {
                    index = index,
                    materialIndex = index,
                    triangleCount = triangles.Length / 3,
                    triangleRole = role,
                };
            }

            var blendShapes = CaptureBlendShapes(mesh, directory, prefix, files);
            var rendererToCharacter = character.transform.worldToLocalMatrix * renderer.transform.localToWorldMatrix;
            var document = new NativeBodySnapshotDocument
            {
                character = character.name,
                capturedAtUtc = DateTime.UtcNow.ToString("O"),
                poseMode = poseMode,
                coordinateSpace = "Unity/ChaControl-root-local; o_body_a raw bind vertices are already in body bind/root space",
                rendererName = renderer.name,
                rendererPath = TransformPath(renderer.transform),
                rootBoneName = renderer.rootBone == null ? string.Empty : renderer.rootBone.name,
                rootBonePath = renderer.rootBone == null ? string.Empty : TransformPath(renderer.rootBone),
                skeletonRootName = skeletonRoot.name,
                skeletonRootPath = TransformPath(skeletonRoot),
                hierarchyRootPath = TransformPath(character.transform),
                hierarchyRootParentPath = TransformPath(character.transform.parent),
                hierarchyPolicy = "native-structural-bones-and-all-ancestors-to-character.v2",
                vertexCount = mesh.vertexCount,
                subMeshCount = mesh.subMeshCount,
                skinBoneCount = rendererBones.Length,
                bindPoseCount = bindPoses.Length,
                hierarchyBoneCount = bones.Length,
                blendShapeCount = mesh.blendShapeCount,
                rendererToCharacterMatrix = MatrixValues(rendererToCharacter),
                rendererLocalToWorldMatrix = MatrixValues(renderer.transform.localToWorldMatrix),
                characterWorldToLocalMatrix = MatrixValues(character.transform.worldToLocalMatrix),
                boundsCenter = VectorValues(mesh.bounds.center),
                boundsExtents = VectorValues(mesh.bounds.extents),
                materials = MaterialNames(renderer.sharedMaterials),
                dataFiles = files.ToArray(),
                subMeshes = subMeshes,
                bones = bones,
                blendShapes = blendShapes,
            };
            var manifestPath = Path.Combine(directory, manifestName);
            NativeBodySnapshotManifest.Write(manifestPath, document);
            return document;
        }

        private static NativeBodyBoneDocument[] CaptureBones(
            ChaControl character,
            Transform skeletonRoot,
            Transform[] rendererBones,
            Matrix4x4[] bindPoses)
        {
            var included = new HashSet<Transform>();
            var pending = new Stack<Transform>();
            pending.Push(skeletonRoot);
            while (pending.Count > 0)
            {
                var candidate = pending.Pop();
                // Accessories can carry a second, identically named body skeleton.
                // Only discover the native tree identified through the SMR ancestry.
                if (candidate != skeletonRoot && candidate.name == "cf_j_root")
                    continue;
                if (candidate == skeletonRoot || IsStructuralBone(candidate.name))
                    IncludeAncestors(included, candidate, character.transform);
                for (var index = 0; index < candidate.childCount; index++)
                    pending.Push(candidate.GetChild(index));
            }
            var palette = new HashSet<Transform>();
            for (var index = 0; index < rendererBones.Length; index++)
            {
                var bone = rendererBones[index];
                if (bone == null || !palette.Add(bone))
                    throw new InvalidOperationException("Null or duplicate native skin bone at index " + index);
                if (FindSkeletonRoot(character.transform, bone) != skeletonRoot)
                    throw new InvalidOperationException("Native skin bone belongs to a different skeleton: " + TransformPath(bone));
                IncludeAncestors(included, bone, character.transform);
            }

            var ordered = new List<Transform>(included);
            ordered.Sort(new TransformPathComparer());
            var paths = new HashSet<string>(StringComparer.Ordinal);
            var records = new NativeBodyBoneDocument[ordered.Count];
            for (var index = 0; index < ordered.Count; index++)
            {
                var transform = ordered[index];
                var path = TransformPath(transform);
                if (!paths.Add(path))
                    throw new InvalidOperationException("Ambiguous native bone path: " + path);
                if (transform != character.transform && !included.Contains(transform.parent))
                    throw new InvalidOperationException("Missing native bone parent: " + path);
                var skinIndex = IndexOf(rendererBones, transform);
                var bindPose = skinIndex >= 0 ? MatrixValues(bindPoses[skinIndex]) : new float[0];
                var bindRoot = skinIndex >= 0
                    ? MatrixValues(bindPoses[skinIndex].inverse)
                    : new float[0];
                records[index] = new NativeBodyBoneDocument
                {
                    name = transform.name,
                    path = path,
                    parentPath = transform == character.transform ? string.Empty : TransformPath(transform.parent),
                    skinIndex = skinIndex,
                    transformAuthority = skinIndex >= 0 ? "mesh.bindposes[index]" : "runtime hierarchy only",
                    localPosition = VectorValues(transform.localPosition),
                    localRotation = QuaternionValues(transform.localRotation),
                    localScale = VectorValues(transform.localScale),
                    localMatrix = MatrixValues(Matrix4x4.TRS(
                        transform.localPosition,
                        transform.localRotation,
                        transform.localScale)),
                    currentRootMatrix = MatrixValues(
                        character.transform.worldToLocalMatrix * transform.localToWorldMatrix),
                    worldMatrix = MatrixValues(transform.localToWorldMatrix),
                    bindPose = bindPose,
                    bindRootMatrix = bindRoot,
                };
            }
            return records;
        }

        private static Transform FindSkeletonRoot(Transform characterRoot, Transform bone)
        {
            Transform skeletonRoot = null;
            for (var current = bone; current != null; current = current.parent)
            {
                if (current == characterRoot)
                {
                    if (skeletonRoot != null) return skeletonRoot;
                    break;
                }
                if (skeletonRoot == null && current.name == "cf_j_root")
                    skeletonRoot = current;
            }
            throw new InvalidOperationException(
                "Native bone has no cf_j_root ancestor owned by this character: " + TransformPath(bone));
        }

        private static void IncludeAncestors(HashSet<Transform> included, Transform bone, Transform characterRoot)
        {
            for (var current = bone; current != null; current = current.parent)
            {
                included.Add(current);
                if (current == characterRoot) return;
            }
            throw new InvalidOperationException("Native bone is outside the character hierarchy: " + TransformPath(bone));
        }

        private static NativeBodyBlendShapeDocument[] CaptureBlendShapes(
            Mesh mesh,
            string directory,
            string prefix,
            List<NativeBodyDataFileDocument> files)
        {
            var shapes = new NativeBodyBlendShapeDocument[mesh.blendShapeCount];
            for (var shapeIndex = 0; shapeIndex < mesh.blendShapeCount; shapeIndex++)
            {
                var frameCount = mesh.GetBlendShapeFrameCount(shapeIndex);
                var frames = new NativeBodyBlendShapeFrameDocument[frameCount];
                for (var frameIndex = 0; frameIndex < frameCount; frameIndex++)
                {
                    var deltaVertices = new Vector3[mesh.vertexCount];
                    var deltaNormals = new Vector3[mesh.vertexCount];
                    var deltaTangents = new Vector3[mesh.vertexCount];
                    mesh.GetBlendShapeFrameVertices(
                        shapeIndex,
                        frameIndex,
                        deltaVertices,
                        deltaNormals,
                        deltaTangents);
                    var stem = prefix + "-blend-" + shapeIndex.ToString("D3", CultureInfo.InvariantCulture)
                        + "-frame-" + frameIndex.ToString("D2", CultureInfo.InvariantCulture);
                    var positionRole = "blendShape:" + shapeIndex + ":" + frameIndex + ":positions";
                    var normalRole = "blendShape:" + shapeIndex + ":" + frameIndex + ":normals";
                    var tangentRole = "blendShape:" + shapeIndex + ":" + frameIndex + ":tangents";
                    WriteVector3File(directory, stem + "-positions.f32", positionRole, deltaVertices, files);
                    WriteVector3File(directory, stem + "-normals.f32", normalRole, deltaNormals, files);
                    WriteVector3File(directory, stem + "-tangents.f32", tangentRole, deltaTangents, files);
                    frames[frameIndex] = new NativeBodyBlendShapeFrameDocument
                    {
                        index = frameIndex,
                        weight = mesh.GetBlendShapeFrameWeight(shapeIndex, frameIndex),
                        deltaPositionRole = positionRole,
                        deltaNormalRole = normalRole,
                        deltaTangentRole = tangentRole,
                    };
                }
                shapes[shapeIndex] = new NativeBodyBlendShapeDocument
                {
                    index = shapeIndex,
                    name = mesh.GetBlendShapeName(shapeIndex),
                    frames = frames,
                };
            }
            return shapes;
        }

        private static void WriteWeights(
            string directory,
            string prefix,
            BoneWeight[] weights,
            int vertexCount,
            List<NativeBodyDataFileDocument> files)
        {
            if (weights.Length != vertexCount)
                throw new InvalidOperationException("Body bone-weight count differs from its vertex count.");
            var weightPath = Path.Combine(directory, prefix + "-weights.f32");
            using (var writer = new BinaryWriter(File.Create(weightPath)))
            {
                for (var index = 0; index < weights.Length; index++)
                {
                    writer.Write(weights[index].weight0);
                    writer.Write(weights[index].weight1);
                    writer.Write(weights[index].weight2);
                    writer.Write(weights[index].weight3);
                }
            }
            files.Add(DescribeFile(weightPath, "weights", "float32-le", 4, weights.Length));

            var indexPath = Path.Combine(directory, prefix + "-bone-indices.i32");
            using (var writer = new BinaryWriter(File.Create(indexPath)))
            {
                for (var index = 0; index < weights.Length; index++)
                {
                    writer.Write(weights[index].boneIndex0);
                    writer.Write(weights[index].boneIndex1);
                    writer.Write(weights[index].boneIndex2);
                    writer.Write(weights[index].boneIndex3);
                }
            }
            files.Add(DescribeFile(indexPath, "boneIndices", "int32-le", 4, weights.Length));
        }

        private static void WriteVector2File(
            string directory,
            string filename,
            string role,
            Vector2[] values,
            List<NativeBodyDataFileDocument> files)
        {
            if (values == null || values.Length == 0)
                return;
            var path = Path.Combine(directory, filename);
            using (var writer = new BinaryWriter(File.Create(path)))
                for (var index = 0; index < values.Length; index++)
                {
                    writer.Write(values[index].x);
                    writer.Write(values[index].y);
                }
            files.Add(DescribeFile(path, role, "float32-le", 2, values.Length));
        }

        private static void WriteVector3File(
            string directory,
            string filename,
            string role,
            Vector3[] values,
            List<NativeBodyDataFileDocument> files)
        {
            if (values == null || values.Length == 0)
                return;
            var path = Path.Combine(directory, filename);
            using (var writer = new BinaryWriter(File.Create(path)))
                for (var index = 0; index < values.Length; index++)
                {
                    writer.Write(values[index].x);
                    writer.Write(values[index].y);
                    writer.Write(values[index].z);
                }
            files.Add(DescribeFile(path, role, "float32-le", 3, values.Length));
        }

        private static void WriteTransformedVector3File(
            string directory,
            string filename,
            string role,
            Vector3[] values,
            Matrix4x4 matrix,
            bool point,
            List<NativeBodyDataFileDocument> files)
        {
            if (values == null || values.Length == 0)
                return;
            var path = Path.Combine(directory, filename);
            using (var writer = new BinaryWriter(File.Create(path)))
                for (var index = 0; index < values.Length; index++)
                {
                    var value = point ? matrix.MultiplyPoint3x4(values[index]) : matrix.MultiplyVector(values[index]);
                    if (!point && value.sqrMagnitude > 0f)
                        value.Normalize();
                    writer.Write(value.x);
                    writer.Write(value.y);
                    writer.Write(value.z);
                }
            files.Add(DescribeFile(path, role, "float32-le", 3, values.Length));
        }

        private static void WriteVector4File(
            string directory,
            string filename,
            string role,
            Vector4[] values,
            List<NativeBodyDataFileDocument> files)
        {
            if (values == null || values.Length == 0)
                return;
            var path = Path.Combine(directory, filename);
            using (var writer = new BinaryWriter(File.Create(path)))
                for (var index = 0; index < values.Length; index++)
                {
                    writer.Write(values[index].x);
                    writer.Write(values[index].y);
                    writer.Write(values[index].z);
                    writer.Write(values[index].w);
                }
            files.Add(DescribeFile(path, role, "float32-le", 4, values.Length));
        }

        private static void WriteColorFile(
            string directory,
            string filename,
            string role,
            Color32[] values,
            List<NativeBodyDataFileDocument> files)
        {
            if (values == null || values.Length == 0)
                return;
            var path = Path.Combine(directory, filename);
            using (var writer = new BinaryWriter(File.Create(path)))
                for (var index = 0; index < values.Length; index++)
                {
                    writer.Write(values[index].r);
                    writer.Write(values[index].g);
                    writer.Write(values[index].b);
                    writer.Write(values[index].a);
                }
            files.Add(DescribeFile(path, role, "uint8", 4, values.Length));
        }

        private static void WriteMatrixFile(
            string directory,
            string filename,
            string role,
            Matrix4x4[] values,
            List<NativeBodyDataFileDocument> files)
        {
            var path = Path.Combine(directory, filename);
            using (var writer = new BinaryWriter(File.Create(path)))
                for (var index = 0; index < values.Length; index++)
                    for (var row = 0; row < 4; row++)
                        for (var column = 0; column < 4; column++)
                            writer.Write(values[index][row, column]);
            files.Add(DescribeFile(path, role, "float32-le", 16, values.Length));
        }

        private static void WriteIntFile(
            string directory,
            string filename,
            string role,
            int[] values,
            int components,
            List<NativeBodyDataFileDocument> files)
        {
            var path = Path.Combine(directory, filename);
            using (var writer = new BinaryWriter(File.Create(path)))
                for (var index = 0; index < values.Length; index++)
                    writer.Write(values[index]);
            files.Add(DescribeFile(path, role, "int32-le", components, values.Length / components));
        }

        private static NativeBodyDataFileDocument DescribeFile(
            string path,
            string role,
            string elementType,
            int components,
            int count)
        {
            var info = new FileInfo(path);
            return new NativeBodyDataFileDocument
            {
                role = role,
                file = info.Name,
                elementType = elementType,
                components = components,
                count = count,
                bytes = info.Length,
                sha256 = Sha256(path),
            };
        }

        private static string Sha256(string path)
        {
            using (var stream = File.OpenRead(path))
            using (var sha = SHA256.Create())
            {
                var hash = sha.ComputeHash(stream);
                var result = new StringBuilder(hash.Length * 2);
                for (var index = 0; index < hash.Length; index++)
                    result.Append(hash[index].ToString("X2", CultureInfo.InvariantCulture));
                return result.ToString();
            }
        }

        private static int IndexOf(Transform[] values, Transform target)
        {
            for (var index = 0; index < values.Length; index++)
                if (values[index] == target)
                    return index;
            return -1;
        }

        private static bool IsStructuralBone(string name)
        {
            return name.StartsWith("cf_j_", StringComparison.Ordinal)
                || name.StartsWith("cf_d_", StringComparison.Ordinal)
                || name.StartsWith("cf_s_", StringComparison.Ordinal)
                || name.StartsWith("cf_n_", StringComparison.Ordinal);
        }

        private static float[] VectorValues(Vector3 value)
        {
            return new[] { value.x, value.y, value.z };
        }

        private static float[] QuaternionValues(Quaternion value)
        {
            return new[] { value.x, value.y, value.z, value.w };
        }

        private static float[] MatrixValues(Matrix4x4 matrix)
        {
            var result = new float[16];
            for (var row = 0; row < 4; row++)
                for (var column = 0; column < 4; column++)
                    result[row * 4 + column] = matrix[row, column];
            return result;
        }

        private static string[] MaterialNames(Material[] materials)
        {
            var result = new string[materials.Length];
            for (var index = 0; index < materials.Length; index++)
                result[index] = materials[index] == null ? string.Empty : materials[index].name;
            return result;
        }

        private static string TransformPath(Transform transform)
        {
            var parts = new Stack<string>();
            for (var current = transform; current != null; current = current.parent)
                parts.Push(current.name);
            return string.Join("/", parts.ToArray());
        }

        private sealed class TransformPathComparer : IComparer<Transform>
        {
            public int Compare(Transform left, Transform right)
            {
                return string.CompareOrdinal(TransformPath(left), TransformPath(right));
            }
        }
    }
}
