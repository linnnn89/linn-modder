using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using UnityEngine;

namespace KKChara.BepInEx
{
    [Serializable]
    public sealed class HeadHairCaptureDocument
    {
        public string schema = "kkchara.maker-head-hair-capture.v1";
        public string captureKind = "maker-head-hair";
        public string pluginGuid;
        public string pluginVersion;
        public string character;
        public string capturedAtUtc;
        public string coordinateSpace = "ChaControlRootLocal";
        public int headId;
        public int coordinateType;
        public float[] face;
        public float[] body;
        public int rendererCount;
        public int headRendererCount;
        public int hairRendererCount;
        public string rendererManifest;
        public string boneManifest;
        public string fileHashManifest;
        public string completionMarker;
        public HeadHairAccessoryDocument[] accessories;
        public HeadHairTransformDocument[] keyTransforms;
        public HeadHairNeutralRootAuditDocument neutralRootAudit;
    }

    [Serializable]
    public sealed class HeadHairAccessoryDocument
    {
        public int slot;
        public int type;
        public int id;
        public string parentKey;
    }

    [Serializable]
    public sealed class HeadHairTransformDocument
    {
        public string name;
        public string path;
        public string parentPath;
        public float[] localPosition;
        public float[] localRotation;
        public float[] localScale;
        public float[] localToCharacterRoot;
        public float[] localToWorld;
        public float[] worldToLocal;
    }

    [Serializable]
    public sealed class HeadHairNeutralRootAuditDocument
    {
        public string schema = "kkchara.afu-neutral-root-audit.v1";
        public float neutralValue = 0.5f;
        public float parameterTolerance = 0.0001f;
        public float rootScaleTolerance = 0.005f;
        public float[] faceRootValues;
        public float headSize;
        public bool neutralParametersPass;
        public bool requiredTransformsFound;
        public float[] cfSHeadScale;
        public float[] cfJFaceBaseScale;
        public float[] combinedScale;
        public float combinedScaleMaximumErrorFromOne;
        public float combinedScaleAnisotropy;
        public bool rootScalePass;
        public bool pass;
        public bool inverseVertexCompensationAllowed = false;
        public string failureAction;
    }

    [Serializable]
    public sealed class HeadHairRendererManifestDocument
    {
        public string schema = "kkchara.maker-head-hair-renderers.v1";
        public string coordinateSpace = "ChaControlRootLocal";
        public HeadHairRendererDocument[] renderers;
    }

    [Serializable]
    public sealed class HeadHairRendererDocument
    {
        public int index;
        public string name;
        public string path;
        public string rendererType;
        public string category;
        public string role;
        public bool enabled;
        public bool activeInHierarchy;
        public string meshName;
        public int sourceVertices;
        public int bakedVertices;
        public int triangles;
        public int uv0;
        public int normals;
        public int subMeshes;
        public int blendShapeCount;
        public string[] blendShapeNames;
        public float[] blendShapeWeights;
        public string rootBonePath;
        public int boneCount;
        public int bindposeCount;
        public bool bindposesReadable;
        public bool boneWeightsReadable;
        public string[] bonePaths;
        public string bindposeSha256;
        public string boneWeightSha256;
        public float[] localToCharacterRoot;
        public float[] localToWorld;
        public float[] worldToLocal;
        public float[] rootBoneToCharacterRoot;
        public HeadHairBoneBindingDocument[] bindings;
        public float bindposeCurrentMaxAbsError;
        public float bindposeCurrentRmsError;
        public float[] boundsCenter;
        public float[] boundsSize;
        public string meshFile;
        public string meshSha256;
        public HeadHairMaterialDocument[] materials;
    }

    [Serializable]
    public sealed class HeadHairBoneBindingDocument
    {
        public int index;
        public string bonePath;
        public bool bonePresent;
        public bool bindposePresent;
        public float[] boneToCharacterRoot;
        public float[] boneLocalToWorld;
        public float[] boneWorldToLocal;
        public float[] bindpose;
        public float[] expectedBindposeAtCapture;
        public float[] skinFromMeshToCharacterRoot;
        public float bindposeCurrentMaxAbsError;
        public float bindposeCurrentRmsError;
    }

    [Serializable]
    public sealed class HeadHairMaterialDocument
    {
        public int index;
        public string name;
        public string shader;
        public int renderQueue;
        public float[] color;
        public string mainTextureName;
        public string mainTextureFile;
        public string mainTextureSha256;
        public float[] mainTextureScale;
        public float[] mainTextureOffset;
    }

    [Serializable]
    public sealed class HeadHairFileHashManifestDocument
    {
        public string schema = "kkchara.capture-file-hashes.v1";
        public HeadHairFileHashDocument[] files;
    }

    [Serializable]
    public sealed class HeadHairFileHashDocument
    {
        public string path;
        public long bytes;
        public string sha256;
    }

    internal sealed class HeadHairCaptureResult
    {
        public HeadHairCaptureDocument Document;
        public HeadHairRendererDocument[] Renderers;
    }

    internal static class HeadHairCapture
    {
        public static HeadHairCaptureResult Export(
            ChaControl character,
            string directory,
            string pluginGuid,
            string pluginVersion)
        {
            if (character == null)
                throw new ArgumentNullException("character");
            Directory.CreateDirectory(directory);

            var discovered = character.GetComponentsInChildren<Renderer>(true);
            var selected = new List<Renderer>();
            for (var index = 0; index < discovered.Length; index++)
            {
                var renderer = discovered[index];
                string category;
                string role;
                if (!TryClassify(renderer, out category, out role))
                    continue;
                if (!renderer.enabled || !renderer.gameObject.activeInHierarchy)
                    continue;
                var mesh = SharedMesh(renderer);
                if (mesh == null || mesh.vertexCount == 0 || mesh.triangles.Length == 0)
                    continue;
                selected.Add(renderer);
            }
            selected.Sort(new RendererPathComparer());

            var emittedFiles = new List<string>();
            var records = new List<HeadHairRendererDocument>(selected.Count);
            var headCount = 0;
            var hairCount = 0;
            for (var index = 0; index < selected.Count; index++)
            {
                var record = ExportRenderer(character, selected[index], directory, index, emittedFiles);
                if (record == null)
                    continue;
                records.Add(record);
                if (record.category == "head") headCount++;
                if (record.category == "hair") hairCount++;
            }
            if (headCount == 0)
                throw new InvalidOperationException("No active head renderers were found for Maker export.");
            if (hairCount == 0)
                throw new InvalidOperationException("No active hair renderers were found for Maker export.");

            const string rendererManifest = "head-hair-renderers.json";
            HeadHairCaptureJson.WriteRendererManifest(
                Path.Combine(directory, rendererManifest),
                new HeadHairRendererManifestDocument { renderers = records.ToArray() });
            emittedFiles.Add(rendererManifest);

            const string boneManifest = "bones.json";
            BoneManifest.Write(Path.Combine(directory, boneManifest), BoneCapture.Export(character));
            emittedFiles.Add(boneManifest);

            const string captureFilename = "head-hair-capture.json";
            const string fileHashManifest = "files.sha256.json";
            const string completionMarker = "complete.marker";
            var accessories = CaptureAccessories(character);
            var keyTransforms = CaptureKeyTransforms(character);
            var document = new HeadHairCaptureDocument
            {
                pluginGuid = pluginGuid,
                pluginVersion = pluginVersion,
                character = character.name,
                capturedAtUtc = DateTime.UtcNow.ToString("O"),
                headId = character.chaFile.custom.face.headId,
                coordinateType = Convert.ToInt32(character.fileStatus.coordinateType),
                face = (float[])character.chaFile.custom.face.shapeValueFace.Clone(),
                body = (float[])character.chaFile.custom.body.shapeValueBody.Clone(),
                rendererCount = records.Count,
                headRendererCount = headCount,
                hairRendererCount = hairCount,
                rendererManifest = rendererManifest,
                boneManifest = boneManifest,
                fileHashManifest = fileHashManifest,
                completionMarker = completionMarker,
                accessories = accessories,
                keyTransforms = keyTransforms,
                neutralRootAudit = CaptureNeutralRootAudit(character, keyTransforms),
            };
            HeadHairCaptureJson.WriteCapture(Path.Combine(directory, captureFilename), document);
            emittedFiles.Add(captureFilename);

            var hashRecords = new HeadHairFileHashDocument[emittedFiles.Count];
            for (var index = 0; index < emittedFiles.Count; index++)
            {
                var relative = emittedFiles[index];
                var path = Path.Combine(directory, relative);
                var info = new FileInfo(path);
                hashRecords[index] = new HeadHairFileHashDocument
                {
                    path = relative.Replace('\\', '/'),
                    bytes = info.Length,
                    sha256 = Sha256(path),
                };
            }
            HeadHairCaptureJson.WriteFileHashManifest(
                Path.Combine(directory, fileHashManifest),
                new HeadHairFileHashManifestDocument { files = hashRecords });
            File.WriteAllText(
                Path.Combine(directory, completionMarker),
                document.schema + "\n" + document.capturedAtUtc + "\n" + pluginVersion + "\n",
                new UTF8Encoding(false));

            return new HeadHairCaptureResult
            {
                Document = document,
                Renderers = records.ToArray(),
            };
        }

        private static HeadHairAccessoryDocument[] CaptureAccessories(ChaControl character)
        {
            if (character.nowCoordinate == null || character.nowCoordinate.accessory == null
                || character.nowCoordinate.accessory.parts == null)
                return new HeadHairAccessoryDocument[0];
            var parts = character.nowCoordinate.accessory.parts;
            var records = new HeadHairAccessoryDocument[parts.Length];
            for (var index = 0; index < parts.Length; index++)
            {
                var part = parts[index];
                records[index] = new HeadHairAccessoryDocument
                {
                    slot = index,
                    type = part.type,
                    id = part.id,
                    parentKey = part.parentKey ?? string.Empty,
                };
            }
            return records;
        }

        private static HeadHairTransformDocument[] CaptureKeyTransforms(ChaControl character)
        {
            // Keep duplicate names.  Koikatu has a regular tongue chain and a
            // second p_tang2 chain used by tongue/licking poses.  Paths and
            // matrices, not the short bone name, are therefore the identity.
            // These records let an offline solver convert a measured runtime
            // correction into the selected bone's parent-local ABMX offset.
            var names = new[]
            {
                "cf_J_FaceBase",
                "cf_J_FaceRoot",
                "cf_J_MouthCavity",
                "cf_s_head",
                "cf_j_head",
                "p_tang2",
                "n_tang",
                "o_tang",
                "cf_j_tang_01",
                "cf_j_tang_02",
                "cf_j_tang_03",
                "cf_j_tang_04",
                "cf_j_tang_05",
            };
            var transforms = character.GetComponentsInChildren<Transform>(true);
            var selected = new List<Transform>();
            for (var index = 0; index < transforms.Length; index++)
            {
                var transform = transforms[index];
                for (var nameIndex = 0; nameIndex < names.Length; nameIndex++)
                {
                    if (!string.Equals(transform.name, names[nameIndex], StringComparison.OrdinalIgnoreCase))
                        continue;
                    selected.Add(transform);
                    break;
                }
            }
            selected.Sort(new TransformPathComparer());
            var records = new HeadHairTransformDocument[selected.Count];
            for (var index = 0; index < selected.Count; index++)
            {
                var transform = selected[index];
                var position = transform.localPosition;
                var rotation = transform.localRotation;
                var scale = transform.localScale;
                records[index] = new HeadHairTransformDocument
                {
                    name = transform.name,
                    path = TransformPath(transform),
                    parentPath = transform.parent == null ? string.Empty : TransformPath(transform.parent),
                    localPosition = new[] { position.x, position.y, position.z },
                    localRotation = new[] { rotation.x, rotation.y, rotation.z, rotation.w },
                    localScale = new[] { scale.x, scale.y, scale.z },
                    localToCharacterRoot = MatrixValues(
                        character.transform.worldToLocalMatrix * transform.localToWorldMatrix),
                    localToWorld = MatrixValues(transform.localToWorldMatrix),
                    worldToLocal = MatrixValues(transform.worldToLocalMatrix),
                };
            }
            return records;
        }

        private static HeadHairNeutralRootAuditDocument CaptureNeutralRootAudit(
            ChaControl character,
            HeadHairTransformDocument[] transforms)
        {
            const float neutral = 0.5f;
            const float parameterTolerance = 0.0001f;
            const float rootScaleTolerance = 0.005f;
            var face = character.chaFile.custom.face.shapeValueFace;
            var body = character.chaFile.custom.body.shapeValueBody;
            var faceRootValues = new float[4];
            var neutralParametersPass = face != null && face.Length >= 4 && body != null && body.Length >= 2;
            for (var index = 0; index < faceRootValues.Length; index++)
            {
                faceRootValues[index] = face != null && face.Length > index ? face[index] : float.NaN;
                if (float.IsNaN(faceRootValues[index])
                    || Math.Abs(faceRootValues[index] - neutral) > parameterTolerance)
                    neutralParametersPass = false;
            }
            var headSize = body != null && body.Length > 1 ? body[1] : float.NaN;
            if (float.IsNaN(headSize) || Math.Abs(headSize - neutral) > parameterTolerance)
                neutralParametersPass = false;

            HeadHairTransformDocument sHead = null;
            HeadHairTransformDocument faceBase = null;
            var records = transforms ?? new HeadHairTransformDocument[0];
            for (var index = 0; index < records.Length; index++)
            {
                var record = records[index];
                if (string.Equals(record.name, "cf_s_head", StringComparison.OrdinalIgnoreCase))
                    sHead = record;
                if (string.Equals(record.name, "cf_J_FaceBase", StringComparison.OrdinalIgnoreCase))
                    faceBase = record;
            }
            var requiredTransformsFound = sHead != null && faceBase != null
                && sHead.localScale != null && sHead.localScale.Length == 3
                && faceBase.localScale != null && faceBase.localScale.Length == 3;
            var sHeadScale = requiredTransformsFound
                ? (float[])sHead.localScale.Clone()
                : new float[0];
            var faceBaseScale = requiredTransformsFound
                ? (float[])faceBase.localScale.Clone()
                : new float[0];
            var combined = requiredTransformsFound ? new float[3] : new float[0];
            var maximumError = float.PositiveInfinity;
            var anisotropy = float.PositiveInfinity;
            var rootScalePass = false;
            if (requiredTransformsFound)
            {
                var minimum = float.PositiveInfinity;
                var maximum = float.NegativeInfinity;
                maximumError = 0.0f;
                for (var axis = 0; axis < 3; axis++)
                {
                    combined[axis] = sHeadScale[axis] * faceBaseScale[axis];
                    minimum = Math.Min(minimum, combined[axis]);
                    maximum = Math.Max(maximum, combined[axis]);
                    maximumError = Math.Max(maximumError, Math.Abs(combined[axis] - 1.0f));
                }
                anisotropy = maximum - minimum;
                rootScalePass = maximumError <= rootScaleTolerance && anisotropy <= rootScaleTolerance;
            }
            var passed = neutralParametersPass && rootScalePass;
            return new HeadHairNeutralRootAuditDocument
            {
                neutralValue = neutral,
                parameterTolerance = parameterTolerance,
                rootScaleTolerance = rootScaleTolerance,
                faceRootValues = faceRootValues,
                headSize = headSize,
                neutralParametersPass = neutralParametersPass,
                requiredTransformsFound = requiredTransformsFound,
                cfSHeadScale = sHeadScale,
                cfJFaceBaseScale = faceBaseScale,
                combinedScale = combined,
                combinedScaleMaximumErrorFromOne = maximumError,
                combinedScaleAnisotropy = anisotropy,
                rootScalePass = rootScalePass,
                pass = passed,
                failureAction = passed
                    ? "Preserve source vertices and continue with frozen runtime-size validation."
                    : "Fix Maker parameters or transform hierarchy and recapture; do not inverse-scale vertices.",
            };
        }

        private static HeadHairRendererDocument ExportRenderer(
            ChaControl character,
            Renderer renderer,
            string directory,
            int rendererIndex,
            List<string> emittedFiles)
        {
            string category;
            string role;
            if (!TryClassify(renderer, out category, out role))
                throw new InvalidOperationException("Renderer classification changed during export: " + renderer.name);

            var skinned = renderer as SkinnedMeshRenderer;
            var meshFilter = renderer as MeshRenderer == null
                ? null
                : renderer.GetComponent<MeshFilter>();
            var mesh = skinned != null
                ? skinned.sharedMesh
                : (meshFilter == null ? null : meshFilter.sharedMesh);
            if (mesh == null)
                throw new InvalidOperationException("Renderer has no readable mesh: " + renderer.name);
            var baked = new Mesh();
            try
            {
                if (skinned != null)
                    skinned.BakeMesh(baked);
                else
                    CopyStaticMesh(mesh, baked);
                if (baked.vertexCount == 0 || baked.triangles.Length == 0)
                    return null;
                var filename = rendererIndex.ToString("D3", CultureInfo.InvariantCulture)
                    + "_" + category + "_" + Sanitize(role) + "_" + Sanitize(renderer.name) + ".obj";
                var path = Path.Combine(directory, filename);
                float[] boundsCenter;
                float[] boundsSize;
                ExportObj(
                    character.transform,
                    renderer.transform,
                    baked,
                    renderer.sharedMaterials,
                    TransformPath(renderer.transform),
                    path,
                    out boundsCenter,
                    out boundsSize);
                emittedFiles.Add(filename);

                var blendShapeNames = new string[mesh.blendShapeCount];
                var blendShapeWeights = new float[mesh.blendShapeCount];
                for (var index = 0; index < mesh.blendShapeCount; index++)
                {
                    blendShapeNames[index] = mesh.GetBlendShapeName(index);
                    blendShapeWeights[index] = skinned == null ? 0f : skinned.GetBlendShapeWeight(index);
                }

                var rendererBones = skinned == null ? new Transform[0] : (skinned.bones ?? new Transform[0]);
                var bonePaths = new string[rendererBones.Length];
                for (var index = 0; index < rendererBones.Length; index++)
                    bonePaths[index] = rendererBones[index] == null ? string.Empty : TransformPath(rendererBones[index]);
                var bindposesReadable = true;
                Matrix4x4[] bindposes;
                try
                {
                    bindposes = skinned == null ? new Matrix4x4[0] : (mesh.bindposes ?? new Matrix4x4[0]);
                }
                catch
                {
                    bindposesReadable = false;
                    bindposes = new Matrix4x4[0];
                }
                var boneWeightsReadable = true;
                BoneWeight[] boneWeights;
                try
                {
                    boneWeights = skinned == null ? new BoneWeight[0] : (mesh.boneWeights ?? new BoneWeight[0]);
                }
                catch
                {
                    boneWeightsReadable = false;
                    boneWeights = new BoneWeight[0];
                }
                var toRoot = character.transform.worldToLocalMatrix * renderer.transform.localToWorldMatrix;
                var bindposeCurrentMaxAbsError = -1f;
                var bindposeCurrentRmsError = -1f;
                var bindings = skinned == null
                    ? new HeadHairBoneBindingDocument[0]
                    : CaptureBindings(
                        character,
                        skinned,
                        rendererBones,
                        bindposes,
                        out bindposeCurrentMaxAbsError,
                        out bindposeCurrentRmsError);
                return new HeadHairRendererDocument
                {
                    index = rendererIndex,
                    name = renderer.name,
                    path = TransformPath(renderer.transform),
                    rendererType = skinned == null ? "MeshRenderer" : "SkinnedMeshRenderer",
                    category = category,
                    role = role,
                    enabled = renderer.enabled,
                    activeInHierarchy = renderer.gameObject.activeInHierarchy,
                    meshName = mesh.name,
                    sourceVertices = mesh.vertexCount,
                    bakedVertices = baked.vertexCount,
                    triangles = baked.triangles.Length / 3,
                    uv0 = baked.uv == null ? 0 : baked.uv.Length,
                    normals = baked.normals == null ? 0 : baked.normals.Length,
                    subMeshes = baked.subMeshCount,
                    blendShapeCount = mesh.blendShapeCount,
                    blendShapeNames = blendShapeNames,
                    blendShapeWeights = blendShapeWeights,
                    rootBonePath = skinned == null || skinned.rootBone == null
                        ? string.Empty
                        : TransformPath(skinned.rootBone),
                    boneCount = rendererBones.Length,
                    bindposeCount = bindposes.Length,
                    bindposesReadable = bindposesReadable,
                    boneWeightsReadable = boneWeightsReadable,
                    bonePaths = bonePaths,
                    bindposeSha256 = HashBindposes(bindposes),
                    boneWeightSha256 = HashBoneWeights(boneWeights),
                    localToCharacterRoot = MatrixValues(toRoot),
                    localToWorld = MatrixValues(renderer.transform.localToWorldMatrix),
                    worldToLocal = MatrixValues(renderer.transform.worldToLocalMatrix),
                    rootBoneToCharacterRoot = skinned == null || skinned.rootBone == null
                        ? new float[0]
                        : MatrixValues(character.transform.worldToLocalMatrix * skinned.rootBone.localToWorldMatrix),
                    bindings = bindings,
                    bindposeCurrentMaxAbsError = bindposeCurrentMaxAbsError,
                    bindposeCurrentRmsError = bindposeCurrentRmsError,
                    boundsCenter = boundsCenter,
                    boundsSize = boundsSize,
                    meshFile = filename,
                    meshSha256 = Sha256(path),
                    materials = CaptureMaterials(renderer, directory, rendererIndex, emittedFiles),
                };
            }
            finally
            {
                UnityEngine.Object.Destroy(baked);
            }
        }

        private static Mesh SharedMesh(Renderer renderer)
        {
            var skinned = renderer as SkinnedMeshRenderer;
            if (skinned != null)
                return skinned.sharedMesh;
            var rigid = renderer as MeshRenderer;
            if (rigid == null)
                return null;
            var filter = rigid.GetComponent<MeshFilter>();
            return filter == null ? null : filter.sharedMesh;
        }

        private static void CopyStaticMesh(Mesh source, Mesh target)
        {
            target.Clear();
            target.vertices = source.vertices;
            target.normals = source.normals;
            target.tangents = source.tangents;
            target.uv = source.uv;
            target.uv2 = source.uv2;
            target.subMeshCount = source.subMeshCount;
            for (var subMesh = 0; subMesh < source.subMeshCount; subMesh++)
                target.SetTriangles(source.GetTriangles(subMesh), subMesh);
            target.bounds = source.bounds;
        }

        private static HeadHairBoneBindingDocument[] CaptureBindings(
            ChaControl character,
            SkinnedMeshRenderer renderer,
            Transform[] bones,
            Matrix4x4[] bindposes,
            out float aggregateMaxAbsError,
            out float aggregateRmsError)
        {
            var count = Math.Max(bones.Length, bindposes.Length);
            var records = new HeadHairBoneBindingDocument[count];
            var maxAbs = 0f;
            double sumSquares = 0.0;
            var valueCount = 0;
            for (var index = 0; index < count; index++)
            {
                var bone = index < bones.Length ? bones[index] : null;
                var hasBindpose = index < bindposes.Length;
                var bindpose = hasBindpose ? bindposes[index] : Matrix4x4.identity;
                var expected = bone == null
                    ? Matrix4x4.identity
                    : bone.worldToLocalMatrix * renderer.transform.localToWorldMatrix;
                var skin = bone == null || !hasBindpose
                    ? Matrix4x4.identity
                    : character.transform.worldToLocalMatrix * bone.localToWorldMatrix * bindpose;
                var recordMax = -1f;
                var recordRms = -1f;
                if (bone != null && hasBindpose)
                {
                    var localMax = 0f;
                    double localSumSquares = 0.0;
                    for (var row = 0; row < 4; row++)
                    {
                        for (var column = 0; column < 4; column++)
                        {
                            var difference = bindpose[row, column] - expected[row, column];
                            var absolute = Math.Abs(difference);
                            localMax = Math.Max(localMax, absolute);
                            localSumSquares += difference * difference;
                            maxAbs = Math.Max(maxAbs, absolute);
                            sumSquares += difference * difference;
                            valueCount++;
                        }
                    }
                    recordMax = localMax;
                    recordRms = (float)Math.Sqrt(localSumSquares / 16.0);
                }
                records[index] = new HeadHairBoneBindingDocument
                {
                    index = index,
                    bonePath = bone == null ? string.Empty : TransformPath(bone),
                    bonePresent = bone != null,
                    bindposePresent = hasBindpose,
                    boneToCharacterRoot = bone == null
                        ? new float[0]
                        : MatrixValues(character.transform.worldToLocalMatrix * bone.localToWorldMatrix),
                    boneLocalToWorld = bone == null ? new float[0] : MatrixValues(bone.localToWorldMatrix),
                    boneWorldToLocal = bone == null ? new float[0] : MatrixValues(bone.worldToLocalMatrix),
                    bindpose = hasBindpose ? MatrixValues(bindpose) : new float[0],
                    expectedBindposeAtCapture = bone == null ? new float[0] : MatrixValues(expected),
                    skinFromMeshToCharacterRoot = bone == null || !hasBindpose
                        ? new float[0]
                        : MatrixValues(skin),
                    bindposeCurrentMaxAbsError = recordMax,
                    bindposeCurrentRmsError = recordRms,
                };
            }
            aggregateMaxAbsError = valueCount == 0 ? -1f : maxAbs;
            aggregateRmsError = valueCount == 0 ? -1f : (float)Math.Sqrt(sumSquares / valueCount);
            return records;
        }

        private static HeadHairMaterialDocument[] CaptureMaterials(
            Renderer renderer,
            string directory,
            int rendererIndex,
            List<string> emittedFiles)
        {
            var materials = renderer.sharedMaterials ?? new Material[0];
            var records = new HeadHairMaterialDocument[materials.Length];
            for (var index = 0; index < materials.Length; index++)
            {
                var material = materials[index];
                var record = new HeadHairMaterialDocument
                {
                    index = index,
                    name = material == null ? string.Empty : material.name,
                    shader = material == null || material.shader == null ? string.Empty : material.shader.name,
                    renderQueue = material == null ? -1 : material.renderQueue,
                    color = new[] { 1f, 1f, 1f, 1f },
                    mainTextureName = string.Empty,
                    mainTextureFile = string.Empty,
                    mainTextureSha256 = string.Empty,
                    mainTextureScale = new[] { 1f, 1f },
                    mainTextureOffset = new[] { 0f, 0f },
                };
                if (material != null)
                {
                    if (material.HasProperty("_Color"))
                    {
                        var color = material.color;
                        record.color = new[] { color.r, color.g, color.b, color.a };
                    }
                    var scale = material.mainTextureScale;
                    var offset = material.mainTextureOffset;
                    record.mainTextureScale = new[] { scale.x, scale.y };
                    record.mainTextureOffset = new[] { offset.x, offset.y };
                    var texture = material.mainTexture;
                    if (texture != null)
                    {
                        record.mainTextureName = texture.name;
                        var filename = rendererIndex.ToString("D3", CultureInfo.InvariantCulture)
                            + "_" + Sanitize(renderer.name)
                            + "_material_" + index.ToString("D2", CultureInfo.InvariantCulture)
                            + "_MainTex.png";
                        var path = Path.Combine(directory, filename);
                        ExportTexture(texture, path);
                        emittedFiles.Add(filename);
                        record.mainTextureFile = filename;
                        record.mainTextureSha256 = Sha256(path);
                    }
                }
                records[index] = record;
            }
            return records;
        }

        private static bool TryClassify(
            Renderer renderer,
            out string category,
            out string role)
        {
            category = string.Empty;
            role = string.Empty;
            if (renderer == null)
                return false;
            var name = (renderer.name ?? string.Empty).ToLowerInvariant();
            var path = TransformPath(renderer.transform).Replace('\\', '/').ToLowerInvariant();
            var hair = path.IndexOf("/ct_hair", StringComparison.Ordinal) >= 0
                || path.IndexOf("/afumountcalibration/", StringComparison.Ordinal) >= 0
                || name.IndexOf("hair", StringComparison.Ordinal) >= 0
                || name.IndexOf("kami", StringComparison.Ordinal) >= 0
                || (path.IndexOf("/ca_slot", StringComparison.Ordinal) >= 0
                    && path.IndexOf("hair", StringComparison.Ordinal) >= 0);
            if (hair)
            {
                category = "hair";
                role = ClassifyRole(name, true);
                return true;
            }
            // Native tongue renderers do not consistently live below ct_head:
            // the ordinary o_tang is below BodyTop and licking poses can use
            // p_tang2/n_tang.  Include the active renderer in the same-frame
            // head/hair capture so its exact bone paths, bindposes, weights and
            // baked geometry can be compared with the loaded Headmod.  This is
            // diagnostic evidence only; no offset is inferred from a screenshot.
            var tongue = ContainsAny(name, new[] { "tongue", "tang" })
                || path.IndexOf("/p_tang2/", StringComparison.Ordinal) >= 0
                || path.EndsWith("/p_tang2", StringComparison.Ordinal);
            if (tongue)
            {
                category = "head";
                role = "tongue";
                return true;
            }
            var head = path.IndexOf("/ct_head/", StringComparison.Ordinal) >= 0
                || path.IndexOf("/n_cf_haed/", StringComparison.Ordinal) >= 0
                || path.IndexOf("/n_cf_head/", StringComparison.Ordinal) >= 0
                || name.StartsWith("afu_v011", StringComparison.Ordinal)
                || name.StartsWith("afu_v016", StringComparison.Ordinal);
            if (!head)
                return false;
            category = "head";
            role = ClassifyRole(name, false);
            return true;
        }

        private static string ClassifyRole(string name, bool hair)
        {
            if (hair) return "hair";
            if (ContainsAny(name, new[] { "highlight" })) return "highlight";
            if (ContainsAny(name, new[] { "sclera", "sirome" })) return "sclera";
            if (ContainsAny(name, new[] { "iris", "hitomi" })) return "iris";
            if (ContainsAny(name, new[] { "eyeline", "eline" })) return "eyeline";
            if (ContainsAny(name, new[] { "brow", "mayuge" })) return "brow";
            if (ContainsAny(name, new[] { "tooth", "canine" })) return "teeth";
            if (ContainsAny(name, new[] { "tongue", "tang" })) return "tongue";
            if (ContainsAny(name, new[] { "mouth", "kuti" })) return "mouth";
            if (ContainsAny(name, new[] { "overlay", "expression", "gag_eye", "namida" })) return "overlay";
            if (ContainsAny(name, new[] { "face" })) return "face";
            return "head-layer";
        }

        private static bool ContainsAny(string value, string[] tokens)
        {
            for (var index = 0; index < tokens.Length; index++)
                if (value.IndexOf(tokens[index], StringComparison.Ordinal) >= 0)
                    return true;
            return false;
        }

        private static void ExportObj(
            Transform root,
            Transform rendererTransform,
            Mesh mesh,
            Material[] materials,
            string rendererPath,
            string path,
            out float[] boundsCenter,
            out float[] boundsSize)
        {
            var toRoot = root.worldToLocalMatrix * rendererTransform.localToWorldMatrix;
            var normalMatrix = toRoot.inverse.transpose;
            var culture = CultureInfo.InvariantCulture;
            var vertices = mesh.vertices;
            var transformedVertices = new Vector3[vertices.Length];
            var lower = new Vector3(float.PositiveInfinity, float.PositiveInfinity, float.PositiveInfinity);
            var upper = new Vector3(float.NegativeInfinity, float.NegativeInfinity, float.NegativeInfinity);
            for (var index = 0; index < vertices.Length; index++)
            {
                var point = toRoot.MultiplyPoint3x4(vertices[index]);
                transformedVertices[index] = point;
                lower = Vector3.Min(lower, point);
                upper = Vector3.Max(upper, point);
            }
            var center = (lower + upper) * 0.5f;
            var size = upper - lower;
            boundsCenter = new[] { center.x, center.y, center.z };
            boundsSize = new[] { size.x, size.y, size.z };

            var uv = mesh.uv;
            var normals = mesh.normals;
            var hasUv = uv != null && uv.Length == mesh.vertexCount;
            var hasNormals = normals != null && normals.Length == mesh.vertexCount;
            using (var writer = new StreamWriter(path, false, new UTF8Encoding(false)))
            {
                writer.WriteLine("# KKChara Maker head/hair runtime capture");
                writer.WriteLine("# coordinate-space: ChaControlRootLocal");
                writer.WriteLine("# renderer-path: " + rendererPath);
                for (var index = 0; index < transformedVertices.Length; index++)
                {
                    var vertex = transformedVertices[index];
                    writer.WriteLine(
                        "v " + vertex.x.ToString("R", culture) + " "
                        + vertex.y.ToString("R", culture) + " "
                        + vertex.z.ToString("R", culture));
                }
                if (hasUv)
                {
                    for (var index = 0; index < uv.Length; index++)
                        writer.WriteLine(
                            "vt " + uv[index].x.ToString("R", culture) + " "
                            + uv[index].y.ToString("R", culture));
                }
                if (hasNormals)
                {
                    for (var index = 0; index < normals.Length; index++)
                    {
                        var normal = normalMatrix.MultiplyVector(normals[index]).normalized;
                        writer.WriteLine(
                            "vn " + normal.x.ToString("R", culture) + " "
                            + normal.y.ToString("R", culture) + " "
                            + normal.z.ToString("R", culture));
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
                        WriteFaceIndex(writer, triangles[index], hasUv, hasNormals, culture);
                        writer.Write(" ");
                        WriteFaceIndex(writer, triangles[index + 1], hasUv, hasNormals, culture);
                        writer.Write(" ");
                        WriteFaceIndex(writer, triangles[index + 2], hasUv, hasNormals, culture);
                        writer.WriteLine();
                    }
                }
            }
        }

        private static void WriteFaceIndex(
            TextWriter writer,
            int index,
            bool hasUv,
            bool hasNormals,
            CultureInfo culture)
        {
            var value = (index + 1).ToString(culture);
            if (hasUv && hasNormals) writer.Write(value + "/" + value + "/" + value);
            else if (hasUv) writer.Write(value + "/" + value);
            else if (hasNormals) writer.Write(value + "//" + value);
            else writer.Write(value);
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
                if (readable != null) UnityEngine.Object.Destroy(readable);
                RenderTexture.ReleaseTemporary(temporary);
            }
        }

        private static string HashBindposes(Matrix4x4[] bindposes)
        {
            using (var memory = new MemoryStream())
            using (var writer = new BinaryWriter(memory))
            {
                writer.Write(bindposes.Length);
                for (var index = 0; index < bindposes.Length; index++)
                    for (var row = 0; row < 4; row++)
                        for (var column = 0; column < 4; column++)
                            writer.Write(bindposes[index][row, column]);
                writer.Flush();
                return Sha256(memory.ToArray());
            }
        }

        private static string HashBoneWeights(BoneWeight[] weights)
        {
            using (var memory = new MemoryStream())
            using (var writer = new BinaryWriter(memory))
            {
                writer.Write(weights.Length);
                for (var index = 0; index < weights.Length; index++)
                {
                    var weight = weights[index];
                    writer.Write(weight.boneIndex0);
                    writer.Write(weight.boneIndex1);
                    writer.Write(weight.boneIndex2);
                    writer.Write(weight.boneIndex3);
                    writer.Write(weight.weight0);
                    writer.Write(weight.weight1);
                    writer.Write(weight.weight2);
                    writer.Write(weight.weight3);
                }
                writer.Flush();
                return Sha256(memory.ToArray());
            }
        }

        private static float[] MatrixValues(Matrix4x4 matrix)
        {
            var values = new float[16];
            for (var row = 0; row < 4; row++)
                for (var column = 0; column < 4; column++)
                    values[row * 4 + column] = matrix[row, column];
            return values;
        }

        private static string Sha256(string path)
        {
            using (var stream = File.OpenRead(path))
            using (var sha = new SHA256Managed())
                return Hex(sha.ComputeHash(stream));
        }

        private static string Sha256(byte[] bytes)
        {
            using (var sha = new SHA256Managed())
                return Hex(sha.ComputeHash(bytes));
        }

        private static string Hex(byte[] bytes)
        {
            var builder = new StringBuilder(bytes.Length * 2);
            for (var index = 0; index < bytes.Length; index++)
                builder.Append(bytes[index].ToString("X2", CultureInfo.InvariantCulture));
            return builder.ToString();
        }

        private static string TransformPath(Transform transform)
        {
            var parts = new Stack<string>();
            for (var current = transform; current != null; current = current.parent)
                parts.Push(current.name);
            return string.Join("/", parts.ToArray());
        }

        private static string Sanitize(string value)
        {
            var result = new StringBuilder((value ?? string.Empty).Length);
            foreach (var character in value ?? string.Empty)
                result.Append(char.IsLetterOrDigit(character) || character == '-' || character == '_'
                    ? character
                    : '_');
            return result.Length == 0 ? "mesh" : result.ToString();
        }

        private sealed class RendererPathComparer : IComparer<Renderer>
        {
            public int Compare(Renderer left, Renderer right)
            {
                return string.CompareOrdinal(TransformPath(left.transform), TransformPath(right.transform));
            }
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
