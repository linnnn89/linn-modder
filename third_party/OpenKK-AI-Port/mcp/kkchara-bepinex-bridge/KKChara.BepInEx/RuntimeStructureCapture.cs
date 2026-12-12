using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using UnityEngine;

namespace KKChara.BepInEx
{
    [Serializable]
    public sealed class RuntimeStructureDocument
    {
        public string schema = "kkchara.runtime-structure-capture.v2";
        public string pluginGuid;
        public string pluginVersion;
        public string capturedAtUtc;
        public string character;
        public string captureMode = "READ_ONLY";
        public string canonicalPathFormat = "kkchara.transform-path.v1";
        public string coordinateSpace = "ChaControlRoot";
        public string sourceSerializedPathIdStatus = "unavailable-in-player";
        public string localPathIdPolicy = "resolve-by-exact-canonical-path-never-copy-source";
        public bool strictReplayable;
        public string[] blockers = new string[0];
        public RuntimeTransformDocument[] transforms = new RuntimeTransformDocument[0];
        public RuntimeRendererDocument[] renderers = new RuntimeRendererDocument[0];
        public RuntimeChaClothesDocument[] chaClothes = new RuntimeChaClothesDocument[0];
        public RuntimeBoneImplantDocument[] boneImplants = new RuntimeBoneImplantDocument[0];
        public RuntimeDynamicBoneDocument[] dynamicBones = new RuntimeDynamicBoneDocument[0];
        public RuntimeDynamicBoneColliderDocument[] dynamicBoneColliders = new RuntimeDynamicBoneColliderDocument[0];
    }

    [Serializable]
    public sealed class RuntimeObjectReferenceDocument
    {
        public string name;
        public string path;
        public string legacyPath;
        public string canonicalPath;
        public string referenceKind;
        public string componentType;
        public int sameTypeComponentIndex;
        public int runtimeInstanceId;
        public string serializedPathId;
        public string sourceSerializedPathIdStatus = "unavailable-in-player";
    }

    [Serializable]
    public sealed class RuntimeComponentIdentityDocument
    {
        public string componentType;
        public string ownerPath;
        public string ownerLegacyPath;
        public string ownerCanonicalPath;
        public int ownerRuntimeInstanceId;
        public int componentIndex;
        public int sameTypeComponentIndex;
        public int runtimeInstanceId;
        public string serializedPathId;
        public string sourceSerializedPathIdStatus = "unavailable-in-player";
        public bool enabled;
        public bool ownerActiveSelf;
        public bool ownerActiveInHierarchy;
        public string[] unsupportedSerializedFields = new string[0];
    }

    [Serializable]
    public sealed class RuntimeTransformDocument
    {
        public RuntimeObjectReferenceDocument identity;
        public string parentCanonicalPath;
        public int sameNameSiblingOrdinal;
        public bool activeSelf;
        public bool activeInHierarchy;
        public float[] localPosition;
        public float[] localRotation;
        public float[] localScale;
        public float[] localMatrix;
        public float[] worldMatrix;
    }

    [Serializable]
    public sealed class RuntimeMatrixDocument
    {
        public float[] values;
    }

    [Serializable]
    public sealed class RuntimeRendererDocument
    {
        public RuntimeComponentIdentityDocument identity;
        public string name;
        public RuntimeObjectReferenceDocument rootBone;
        public RuntimeObjectReferenceDocument[] orderedBones;
        public RuntimeMatrixDocument[] bindposes;
        public int vertexCount;
        public int subMeshCount;
        public int materialCount;
        public string[] materials;
        public string bindposeSha256;
        public string boneWeightSha256;
        public string orderedBonePathSha256;
    }

    [Serializable]
    public sealed class RuntimeChaClothesDocument
    {
        public RuntimeComponentIdentityDocument identity;
        public RuntimeObjectReferenceDocument[] rendNormal01;
        public RuntimeObjectReferenceDocument[] rendNormal02;
        public RuntimeObjectReferenceDocument[] rendNormal03;
        public bool useColorN01;
        public bool useColorN02;
        public bool useColorN03;
        public RuntimeObjectReferenceDocument[] rendAlpha01;
        public RuntimeObjectReferenceDocument[] rendAlpha02;
        public bool useColorA01;
        public bool useColorA02;
        public bool useColorA03;
        public RuntimeObjectReferenceDocument rendAccessory;
        public RuntimeObjectReferenceDocument rendEmblem01;
        public RuntimeObjectReferenceDocument[] exRendEmblem01;
        public RuntimeObjectReferenceDocument rendEmblem02;
        public RuntimeObjectReferenceDocument[] exRendEmblem02;
        public float[] defMainColor01;
        public float[] defMainColor02;
        public float[] defMainColor03;
        public float[] defAccessoryColor;
        public RuntimeObjectReferenceDocument[] objOpt01;
        public RuntimeObjectReferenceDocument[] objOpt02;
        public RuntimeObjectReferenceDocument[] objSleeves01;
        public RuntimeObjectReferenceDocument[] objSleeves02;
        public RuntimeObjectReferenceDocument[] objSleeves03;
        public int initialize;
        public int setcolor;
    }

    [Serializable]
    public sealed class RuntimeBoneImplantDocument
    {
        public RuntimeComponentIdentityDocument identity;
        public RuntimeObjectReferenceDocument trfSrc;
        public RuntimeObjectReferenceDocument trfDst;
        public string slotOwnerCanonicalPath;
        public string[] sourceChildChainCanonicalPaths;
        public string[] rendererUsersCanonicalPaths;
    }

    [Serializable]
    public sealed class RuntimeCurveKeyDocument
    {
        public float time;
        public float value;
        public float inTangent;
        public float outTangent;
    }

    [Serializable]
    public sealed class RuntimeCurveDocument
    {
        public int preWrapMode;
        public string preWrapModeName;
        public int postWrapMode;
        public string postWrapModeName;
        public RuntimeCurveKeyDocument[] keys;
    }

    [Serializable]
    public sealed class RuntimeDynamicBoneDocument
    {
        public RuntimeComponentIdentityDocument identity;
        public RuntimeObjectReferenceDocument root;
        public float updateRate;
        public float damping;
        public RuntimeCurveDocument dampingDistrib;
        public float elasticity;
        public RuntimeCurveDocument elasticityDistrib;
        public float stiffness;
        public RuntimeCurveDocument stiffnessDistrib;
        public float inert;
        public RuntimeCurveDocument inertDistrib;
        public float radius;
        public RuntimeCurveDocument radiusDistrib;
        public float endLength;
        public float[] endOffset;
        public float[] gravity;
        public float[] force;
        public RuntimeComponentReferenceDocument[] colliders;
        public RuntimeObjectReferenceDocument[] exclusions;
        public int freezeAxis;
        public string freezeAxisName;
        public bool distantDisable;
        public RuntimeObjectReferenceDocument referenceObject;
        public float distanceToObject;
        public RuntimeObjectReferenceDocument[] notRolls;
        public float weight;
    }

    [Serializable]
    public sealed class RuntimeComponentReferenceDocument
    {
        public string componentType;
        public string ownerPath;
        public string ownerLegacyPath;
        public string ownerCanonicalPath;
        public int sameTypeComponentIndex;
        public int runtimeInstanceId;
        public string serializedPathId;
        public string sourceSerializedPathIdStatus = "unavailable-in-player";
    }

    [Serializable]
    public sealed class RuntimeDynamicBoneColliderDocument
    {
        public RuntimeComponentIdentityDocument identity;
        public float[] center;
        public float radius;
        public float height;
        public int direction;
        public string directionName;
        public int bound;
        public string boundName;
    }

    internal static class RuntimeStructureCapture
    {
        private const string NullPathIdMarker = "__KKLIVE_SERIALIZED_PATH_ID_NULL__";
        private static readonly string[] ChaClothesFields =
        {
            "rendNormal01", "rendNormal02", "rendNormal03", "useColorN01", "useColorN02", "useColorN03",
            "rendAlpha01", "rendAlpha02", "useColorA01", "useColorA02", "useColorA03", "rendAccessory",
            "rendEmblem01", "exRendEmblem01", "rendEmblem02", "exRendEmblem02", "defMainColor01",
            "defMainColor02", "defMainColor03", "defAccessoryColor", "objOpt01", "objOpt02",
            "objSleeves01", "objSleeves02", "objSleeves03", "initialize", "setcolor"
        };

        private static readonly string[] BoneImplantFields = { "trfSrc", "trfDst" };

        private static readonly string[] DynamicBoneFields =
        {
            "m_Root", "m_UpdateRate", "m_Damping", "m_DampingDistrib", "m_Elasticity",
            "m_ElasticityDistrib", "m_Stiffness", "m_StiffnessDistrib", "m_Inert", "m_InertDistrib",
            "m_Radius", "m_RadiusDistrib", "m_EndLength", "m_EndOffset", "m_Gravity", "m_Force",
            "m_Colliders", "m_Exclusions", "m_FreezeAxis", "m_DistantDisable", "m_ReferenceObject",
            "m_DistanceToObject", "m_notRolls"
        };

        private static readonly string[] DynamicBoneColliderFields =
        {
            "m_Center", "m_Radius", "m_Height", "m_Direction", "m_Bound"
        };

        public static RuntimeStructureDocument Export(
            ChaControl character,
            string path,
            string pluginGuid,
            string pluginVersion)
        {
            if (character == null)
                throw new ArgumentNullException("character");
            var blockers = new List<string>();
            var document = new RuntimeStructureDocument
            {
                pluginGuid = pluginGuid,
                pluginVersion = pluginVersion,
                capturedAtUtc = DateTime.UtcNow.ToString("O"),
                character = character.name,
                transforms = CaptureTransforms(character),
                renderers = CaptureRenderers(character, blockers),
                chaClothes = CaptureChaClothes(character, blockers),
                boneImplants = CaptureBoneImplants(character, blockers),
                dynamicBones = CaptureDynamicBones(character, blockers),
                dynamicBoneColliders = CaptureDynamicBoneColliders(character, blockers),
            };
            ValidateOwnership(document, blockers);
            blockers.Sort(StringComparer.Ordinal);
            document.blockers = blockers.ToArray();
            document.strictReplayable = blockers.Count == 0;
            Write(path, document);
            return document;
        }

        internal static void Write(string path, RuntimeStructureDocument document)
        {
            // Use the existing managed DTO writer: Unity 5.6 JsonUtility can
            // silently drop all nested record arrays from this manifest.
            var json = LiveMakerControl.SerializeDto(document).Replace(
                "\"" + NullPathIdMarker + "\"",
                "null");
            File.WriteAllText(path, json, new UTF8Encoding(false));
        }

        private static RuntimeTransformDocument[] CaptureTransforms(ChaControl character)
        {
            var discovered = character.GetComponentsInChildren<Transform>(true);
            Array.Sort(discovered, delegate(Transform left, Transform right)
            {
                return string.CompareOrdinal(CanonicalPath(character.transform, left), CanonicalPath(character.transform, right));
            });
            var result = new RuntimeTransformDocument[discovered.Length];
            for (var index = 0; index < discovered.Length; index++)
            {
                var transform = discovered[index];
                result[index] = new RuntimeTransformDocument
                {
                    identity = Reference(character.transform, transform),
                    parentCanonicalPath = transform == character.transform || transform.parent == null
                        ? string.Empty
                        : CanonicalPath(character.transform, transform.parent),
                    sameNameSiblingOrdinal = SameNameSiblingOrdinal(transform),
                    activeSelf = transform.gameObject.activeSelf,
                    activeInHierarchy = transform.gameObject.activeInHierarchy,
                    localPosition = Vector3Values(transform.localPosition),
                    localRotation = QuaternionValues(transform.localRotation),
                    localScale = Vector3Values(transform.localScale),
                    localMatrix = MatrixValues(Matrix4x4.TRS(transform.localPosition, transform.localRotation, transform.localScale)),
                    worldMatrix = MatrixValues(transform.localToWorldMatrix),
                };
            }
            return result;
        }

        private static RuntimeRendererDocument[] CaptureRenderers(ChaControl character, List<string> blockers)
        {
            var discovered = character.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            Array.Sort(discovered, delegate(SkinnedMeshRenderer left, SkinnedMeshRenderer right)
            {
                return string.CompareOrdinal(CanonicalPath(character.transform, left.transform), CanonicalPath(character.transform, right.transform));
            });
            var result = new RuntimeRendererDocument[discovered.Length];
            for (var rendererIndex = 0; rendererIndex < discovered.Length; rendererIndex++)
            {
                var renderer = discovered[rendererIndex];
                var mesh = renderer.sharedMesh;
                var bones = renderer.bones ?? new Transform[0];
                var bindposes = mesh == null ? new Matrix4x4[0] : mesh.bindposes;
                if (mesh == null)
                    blockers.Add("renderer has no shared mesh: " + CanonicalPath(character.transform, renderer.transform));
                if (bones.Length != bindposes.Length)
                    blockers.Add("renderer bones/bindposes differ: " + CanonicalPath(character.transform, renderer.transform));
                if (mesh != null)
                    ValidateBoneWeights(mesh, bones.Length, CanonicalPath(character.transform, renderer.transform), blockers);
                var boneRefs = new RuntimeObjectReferenceDocument[bones.Length];
                for (var index = 0; index < bones.Length; index++)
                {
                    boneRefs[index] = Reference(character.transform, bones[index]);
                    if (bones[index] == null)
                        blockers.Add("renderer null ordered bone: " + CanonicalPath(character.transform, renderer.transform) + "[" + index + "]");
                }
                var poseDocs = new RuntimeMatrixDocument[bindposes.Length];
                for (var index = 0; index < bindposes.Length; index++)
                    poseDocs[index] = new RuntimeMatrixDocument { values = MatrixValues(bindposes[index]) };
                var materials = renderer.sharedMaterials ?? new Material[0];
                var materialNames = new string[materials.Length];
                for (var index = 0; index < materials.Length; index++)
                    materialNames[index] = materials[index] == null ? string.Empty : materials[index].name;
                result[rendererIndex] = new RuntimeRendererDocument
                {
                    identity = ComponentIdentity(character.transform, renderer, new string[0]),
                    name = renderer.name,
                    rootBone = Reference(character.transform, renderer.rootBone),
                    orderedBones = boneRefs,
                    bindposes = poseDocs,
                    vertexCount = mesh == null ? 0 : mesh.vertexCount,
                    subMeshCount = mesh == null ? 0 : mesh.subMeshCount,
                    materialCount = materials.Length,
                    materials = materialNames,
                    bindposeSha256 = HashMatrices(bindposes),
                    boneWeightSha256 = mesh == null ? string.Empty : HashBoneWeights(mesh.boneWeights),
                    orderedBonePathSha256 = HashStrings(CanonicalPaths(character.transform, bones)),
                };
                if (renderer.rootBone == null)
                    blockers.Add("renderer rootBone is null: " + CanonicalPath(character.transform, renderer.transform));
            }
            return result;
        }

        private static void ValidateBoneWeights(Mesh mesh, int boneCount, string rendererPath, List<string> blockers)
        {
            var weights = mesh.boneWeights;
            if (weights.Length != mesh.vertexCount)
            {
                blockers.Add("renderer bone-weight/vertex counts differ: " + rendererPath);
                return;
            }
            for (var index = 0; index < weights.Length; index++)
            {
                var values = new[] { weights[index].weight0, weights[index].weight1, weights[index].weight2, weights[index].weight3 };
                var indices = new[] { weights[index].boneIndex0, weights[index].boneIndex1, weights[index].boneIndex2, weights[index].boneIndex3 };
                var total = 0f;
                var nonzero = 0;
                var invalid = false;
                for (var influence = 0; influence < values.Length; influence++)
                {
                    var value = values[influence];
                    if (float.IsNaN(value) || float.IsInfinity(value) || value < 0f)
                    {
                        invalid = true;
                        continue;
                    }
                    if (value <= 0f)
                        continue;
                    nonzero++;
                    total += value;
                    if (indices[influence] < 0 || indices[influence] >= boneCount)
                        invalid = true;
                }
                if (invalid || nonzero < 1 || nonzero > 4 || Math.Abs(total - 1f) > 0.00001f)
                {
                    blockers.Add(
                        "renderer has invalid normalized four-influence weight at " + rendererPath
                        + " vertex " + index + " (nonzero=" + nonzero + ", total=" + total + ")");
                    return;
                }
            }
        }

        private static RuntimeChaClothesDocument[] CaptureChaClothes(ChaControl character, List<string> blockers)
        {
            var components = character.GetComponentsInChildren<ChaClothesComponent>(true);
            var result = new RuntimeChaClothesDocument[components.Length];
            for (var index = 0; index < components.Length; index++)
            {
                var component = components[index];
                var unsupported = UnsupportedPublicFields(component.GetType(), ChaClothesFields);
                AddUnsupportedBlockers(component, unsupported, character.transform, blockers);
                result[index] = new RuntimeChaClothesDocument
                {
                    identity = ComponentIdentity(character.transform, component, unsupported),
                    rendNormal01 = References(character.transform, component.rendNormal01, "rendNormal01", component, blockers),
                    rendNormal02 = References(character.transform, component.rendNormal02, "rendNormal02", component, blockers),
                    rendNormal03 = References(character.transform, component.rendNormal03, "rendNormal03", component, blockers),
                    useColorN01 = component.useColorN01,
                    useColorN02 = component.useColorN02,
                    useColorN03 = component.useColorN03,
                    rendAlpha01 = References(character.transform, component.rendAlpha01, "rendAlpha01", component, blockers),
                    rendAlpha02 = References(character.transform, component.rendAlpha02, "rendAlpha02", component, blockers),
                    useColorA01 = component.useColorA01,
                    useColorA02 = component.useColorA02,
                    useColorA03 = component.useColorA03,
                    rendAccessory = Reference(character.transform, component.rendAccessory),
                    rendEmblem01 = Reference(character.transform, component.rendEmblem01),
                    exRendEmblem01 = References(character.transform, component.exRendEmblem01, "exRendEmblem01", component, blockers),
                    rendEmblem02 = Reference(character.transform, component.rendEmblem02),
                    exRendEmblem02 = References(character.transform, component.exRendEmblem02, "exRendEmblem02", component, blockers),
                    defMainColor01 = ColorValues(component.defMainColor01),
                    defMainColor02 = ColorValues(component.defMainColor02),
                    defMainColor03 = ColorValues(component.defMainColor03),
                    defAccessoryColor = ColorValues(component.defAccessoryColor),
                    objOpt01 = References(character.transform, component.objOpt01, "objOpt01", component, blockers),
                    objOpt02 = References(character.transform, component.objOpt02, "objOpt02", component, blockers),
                    objSleeves01 = References(character.transform, component.objSleeves01, "objSleeves01", component, blockers),
                    objSleeves02 = References(character.transform, component.objSleeves02, "objSleeves02", component, blockers),
                    objSleeves03 = References(character.transform, component.objSleeves03, "objSleeves03", component, blockers),
                    initialize = component.initialize,
                    setcolor = component.setcolor,
                };
            }
            return result;
        }

        private static RuntimeBoneImplantDocument[] CaptureBoneImplants(ChaControl character, List<string> blockers)
        {
            var discovered = character.GetComponentsInChildren<MonoBehaviour>(true);
            var components = new List<MonoBehaviour>();
            for (var index = 0; index < discovered.Length; index++)
            {
                var component = discovered[index];
                if (component != null && component.GetType().FullName == "ModBoneImplantor.BoneImplantProcess")
                    components.Add(component);
            }
            components.Sort(delegate(MonoBehaviour left, MonoBehaviour right)
            {
                var pathCompare = string.CompareOrdinal(CanonicalPath(character.transform, left.transform), CanonicalPath(character.transform, right.transform));
                return pathCompare != 0 ? pathCompare : SameTypeComponentIndex(left).CompareTo(SameTypeComponentIndex(right));
            });
            var renderers = character.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            var result = new RuntimeBoneImplantDocument[components.Count];
            for (var index = 0; index < components.Count; index++)
            {
                var component = components[index];
                var unsupported = UnsupportedPublicFields(component.GetType(), BoneImplantFields);
                AddUnsupportedBlockers(component, unsupported, character.transform, blockers);
                var src = FieldValue<Transform>(component, "trfSrc");
                var dst = FieldValue<Transform>(component, "trfDst");
                if (src == null || dst == null)
                    blockers.Add("BoneImplantProcess has null trfSrc/trfDst: " + CanonicalPath(character.transform, component.transform));
                result[index] = new RuntimeBoneImplantDocument
                {
                    identity = ComponentIdentity(character.transform, component, unsupported),
                    trfSrc = Reference(character.transform, src),
                    trfDst = Reference(character.transform, dst),
                    slotOwnerCanonicalPath = CanonicalPath(character.transform, component.transform),
                    sourceChildChainCanonicalPaths = ChildChainPaths(character.transform, src),
                    rendererUsersCanonicalPaths = RendererUsers(character.transform, src, renderers),
                };
            }
            return result;
        }

        private static RuntimeDynamicBoneDocument[] CaptureDynamicBones(ChaControl character, List<string> blockers)
        {
            var components = character.GetComponentsInChildren<DynamicBone>(true);
            var result = new RuntimeDynamicBoneDocument[components.Length];
            for (var index = 0; index < components.Length; index++)
            {
                var component = components[index];
                var unsupported = UnsupportedPublicFields(component.GetType(), DynamicBoneFields);
                AddUnsupportedBlockers(component, unsupported, character.transform, blockers);
                if (component.m_Root == null)
                    blockers.Add("DynamicBone has null root: " + CanonicalPath(character.transform, component.transform));
                result[index] = new RuntimeDynamicBoneDocument
                {
                    identity = ComponentIdentity(character.transform, component, unsupported),
                    root = Reference(character.transform, component.m_Root),
                    updateRate = component.m_UpdateRate,
                    damping = component.m_Damping,
                    dampingDistrib = Curve(component.m_DampingDistrib),
                    elasticity = component.m_Elasticity,
                    elasticityDistrib = Curve(component.m_ElasticityDistrib),
                    stiffness = component.m_Stiffness,
                    stiffnessDistrib = Curve(component.m_StiffnessDistrib),
                    inert = component.m_Inert,
                    inertDistrib = Curve(component.m_InertDistrib),
                    radius = component.m_Radius,
                    radiusDistrib = Curve(component.m_RadiusDistrib),
                    endLength = component.m_EndLength,
                    endOffset = Vector3Values(component.m_EndOffset),
                    gravity = Vector3Values(component.m_Gravity),
                    force = Vector3Values(component.m_Force),
                    colliders = ComponentReferences(character.transform, component.m_Colliders, "m_Colliders", component, blockers),
                    exclusions = References(character.transform, component.m_Exclusions, "m_Exclusions", component, blockers),
                    freezeAxis = (int)component.m_FreezeAxis,
                    freezeAxisName = component.m_FreezeAxis.ToString(),
                    distantDisable = component.m_DistantDisable,
                    referenceObject = Reference(character.transform, component.m_ReferenceObject),
                    distanceToObject = component.m_DistanceToObject,
                    notRolls = References(character.transform, component.m_notRolls, "m_notRolls", component, blockers),
                    weight = component.GetWeight(),
                };
            }
            return result;
        }

        private static RuntimeDynamicBoneColliderDocument[] CaptureDynamicBoneColliders(ChaControl character, List<string> blockers)
        {
            var components = character.GetComponentsInChildren<DynamicBoneCollider>(true);
            var result = new RuntimeDynamicBoneColliderDocument[components.Length];
            for (var index = 0; index < components.Length; index++)
            {
                var component = components[index];
                var unsupported = UnsupportedPublicFields(component.GetType(), DynamicBoneColliderFields);
                AddUnsupportedBlockers(component, unsupported, character.transform, blockers);
                result[index] = new RuntimeDynamicBoneColliderDocument
                {
                    identity = ComponentIdentity(character.transform, component, unsupported),
                    center = Vector3Values(component.m_Center),
                    radius = component.m_Radius,
                    height = component.m_Height,
                    direction = (int)component.m_Direction,
                    directionName = component.m_Direction.ToString(),
                    bound = (int)component.m_Bound,
                    boundName = component.m_Bound.ToString(),
                };
            }
            return result;
        }

        private static void ValidateOwnership(RuntimeStructureDocument document, List<string> blockers)
        {
            var paths = new HashSet<string>(StringComparer.Ordinal);
            for (var index = 0; index < document.transforms.Length; index++)
            {
                var transform = document.transforms[index];
                if (transform == null || transform.identity == null || string.IsNullOrEmpty(transform.identity.canonicalPath))
                {
                    blockers.Add("transform identity is missing at index " + index);
                    continue;
                }
                if (!paths.Add(transform.identity.canonicalPath))
                    blockers.Add("duplicate canonical transform path: " + transform.identity.canonicalPath);
            }

            var rendererPaths = new HashSet<string>(StringComparer.Ordinal);
            var rendererKeys = new HashSet<string>(StringComparer.Ordinal);
            for (var index = 0; index < document.renderers.Length; index++)
            {
                var renderer = document.renderers[index];
                ValidateIdentityOwner(renderer.identity, paths, "renderer[" + index + "]", blockers);
                if (renderer.identity != null)
                {
                    rendererPaths.Add(renderer.identity.ownerCanonicalPath);
                    rendererKeys.Add(ComponentKey(
                        renderer.identity.componentType,
                        renderer.identity.ownerCanonicalPath,
                        renderer.identity.sameTypeComponentIndex));
                }
                ValidateReference(renderer.rootBone, paths, "renderer[" + index + "].rootBone", true, blockers);
                ValidateReferences(renderer.orderedBones, paths, "renderer[" + index + "].orderedBones", blockers);
            }

            for (var index = 0; index < document.chaClothes.Length; index++)
            {
                var clothes = document.chaClothes[index];
                var context = "ChaClothes[" + index + "]";
                ValidateIdentityOwner(clothes.identity, paths, context, blockers);
                ValidateRendererReferences(clothes.rendNormal01, paths, rendererKeys, context + ".rendNormal01", blockers);
                ValidateRendererReferences(clothes.rendNormal02, paths, rendererKeys, context + ".rendNormal02", blockers);
                ValidateRendererReferences(clothes.rendNormal03, paths, rendererKeys, context + ".rendNormal03", blockers);
                ValidateRendererReferences(clothes.rendAlpha01, paths, rendererKeys, context + ".rendAlpha01", blockers);
                ValidateRendererReferences(clothes.rendAlpha02, paths, rendererKeys, context + ".rendAlpha02", blockers);
                ValidateRendererReference(clothes.rendAccessory, paths, rendererKeys, context + ".rendAccessory", blockers);
                ValidateRendererReference(clothes.rendEmblem01, paths, rendererKeys, context + ".rendEmblem01", blockers);
                ValidateRendererReferences(clothes.exRendEmblem01, paths, rendererKeys, context + ".exRendEmblem01", blockers);
                ValidateRendererReference(clothes.rendEmblem02, paths, rendererKeys, context + ".rendEmblem02", blockers);
                ValidateRendererReferences(clothes.exRendEmblem02, paths, rendererKeys, context + ".exRendEmblem02", blockers);
                ValidateReferences(clothes.objOpt01, paths, context + ".objOpt01", blockers);
                ValidateReferences(clothes.objOpt02, paths, context + ".objOpt02", blockers);
                ValidateReferences(clothes.objSleeves01, paths, context + ".objSleeves01", blockers);
                ValidateReferences(clothes.objSleeves02, paths, context + ".objSleeves02", blockers);
                ValidateReferences(clothes.objSleeves03, paths, context + ".objSleeves03", blockers);
            }

            var implantOwners = new Dictionary<string, string>(StringComparer.Ordinal);
            for (var index = 0; index < document.boneImplants.Length; index++)
            {
                var implant = document.boneImplants[index];
                ValidateIdentityOwner(implant.identity, paths, "BoneImplant[" + index + "]", blockers);
                ValidateReference(implant.trfSrc, paths, "BoneImplant[" + index + "].trfSrc", true, blockers);
                ValidateReference(implant.trfDst, paths, "BoneImplant[" + index + "].trfDst", true, blockers);
                if (implant.trfSrc == null || string.IsNullOrEmpty(implant.trfSrc.canonicalPath))
                    continue;
                string previous;
                if (implantOwners.TryGetValue(implant.trfSrc.canonicalPath, out previous))
                    blockers.Add("duplicate BoneImplant source owner: " + implant.trfSrc.canonicalPath + " at " + previous + " and " + implant.identity.ownerCanonicalPath);
                else
                    implantOwners.Add(implant.trfSrc.canonicalPath, implant.identity.ownerCanonicalPath);
            }

            var colliderKeys = new HashSet<string>(StringComparer.Ordinal);
            for (var index = 0; index < document.dynamicBoneColliders.Length; index++)
            {
                var collider = document.dynamicBoneColliders[index];
                ValidateIdentityOwner(collider.identity, paths, "DynamicBoneCollider[" + index + "]", blockers);
                if (collider.identity != null)
                    colliderKeys.Add(ComponentKey(
                        collider.identity.componentType,
                        collider.identity.ownerCanonicalPath,
                        collider.identity.sameTypeComponentIndex));
            }

            var dynamicOwners = new Dictionary<string, string>(StringComparer.Ordinal);
            for (var index = 0; index < document.dynamicBones.Length; index++)
            {
                var dynamicBone = document.dynamicBones[index];
                var context = "DynamicBone[" + index + "]";
                ValidateIdentityOwner(dynamicBone.identity, paths, context, blockers);
                ValidateReference(dynamicBone.root, paths, context + ".root", true, blockers);
                ValidateReferences(dynamicBone.exclusions, paths, context + ".exclusions", blockers);
                ValidateReferences(dynamicBone.notRolls, paths, context + ".notRolls", blockers);
                ValidateReference(dynamicBone.referenceObject, paths, context + ".referenceObject", false, blockers);
                if (dynamicBone.colliders != null)
                {
                    for (var colliderIndex = 0; colliderIndex < dynamicBone.colliders.Length; colliderIndex++)
                    {
                        var collider = dynamicBone.colliders[colliderIndex];
                        if (collider == null)
                        {
                            blockers.Add(context + ".colliders contains null at " + colliderIndex);
                            continue;
                        }
                        if (!paths.Contains(collider.ownerCanonicalPath))
                            blockers.Add(context + ".colliders owner does not resolve locally: " + collider.ownerCanonicalPath);
                        var key = ComponentKey(collider.componentType, collider.ownerCanonicalPath, collider.sameTypeComponentIndex);
                        if (!colliderKeys.Contains(key))
                            blockers.Add(context + ".colliders does not resolve to a captured collider: " + key);
                    }
                }
                if (dynamicBone.root == null || string.IsNullOrEmpty(dynamicBone.root.canonicalPath))
                    continue;
                string previous;
                if (dynamicOwners.TryGetValue(dynamicBone.root.canonicalPath, out previous))
                    blockers.Add("duplicate DynamicBone root owner: " + dynamicBone.root.canonicalPath + " at " + previous + " and " + dynamicBone.identity.ownerCanonicalPath);
                else
                    dynamicOwners.Add(dynamicBone.root.canonicalPath, dynamicBone.identity.ownerCanonicalPath);
            }
        }

        private static void ValidateIdentityOwner(
            RuntimeComponentIdentityDocument identity,
            HashSet<string> paths,
            string context,
            List<string> blockers)
        {
            if (identity == null || string.IsNullOrEmpty(identity.ownerCanonicalPath))
            {
                blockers.Add(context + " component identity is missing");
                return;
            }
            if (!paths.Contains(identity.ownerCanonicalPath))
                blockers.Add(context + " owner does not resolve locally: " + identity.ownerCanonicalPath);
            if (identity.componentIndex < 0 || identity.sameTypeComponentIndex < 0)
                blockers.Add(context + " component index is invalid");
        }

        private static void ValidateReference(
            RuntimeObjectReferenceDocument reference,
            HashSet<string> paths,
            string context,
            bool required,
            List<string> blockers)
        {
            if (reference == null)
            {
                if (required)
                    blockers.Add(context + " is null");
                return;
            }
            if (!paths.Contains(reference.canonicalPath))
                blockers.Add(context + " does not resolve locally: " + reference.canonicalPath);
        }

        private static void ValidateReferences(
            RuntimeObjectReferenceDocument[] references,
            HashSet<string> paths,
            string context,
            List<string> blockers)
        {
            if (references == null)
                return;
            for (var index = 0; index < references.Length; index++)
                ValidateReference(references[index], paths, context + "[" + index + "]", true, blockers);
        }

        private static void ValidateRendererReference(
            RuntimeObjectReferenceDocument reference,
            HashSet<string> paths,
            HashSet<string> rendererKeys,
            string context,
            List<string> blockers)
        {
            ValidateReference(reference, paths, context, false, blockers);
            if (reference != null)
            {
                var key = ComponentKey(reference.componentType, reference.canonicalPath, reference.sameTypeComponentIndex);
                if (!rendererKeys.Contains(key))
                    blockers.Add(context + " does not resolve to a captured renderer: " + key);
            }
        }

        private static void ValidateRendererReferences(
            RuntimeObjectReferenceDocument[] references,
            HashSet<string> paths,
            HashSet<string> rendererKeys,
            string context,
            List<string> blockers)
        {
            if (references == null)
                return;
            for (var index = 0; index < references.Length; index++)
            {
                ValidateReference(references[index], paths, context + "[" + index + "]", true, blockers);
                if (references[index] != null)
                {
                    var key = ComponentKey(
                        references[index].componentType,
                        references[index].canonicalPath,
                        references[index].sameTypeComponentIndex);
                    if (!rendererKeys.Contains(key))
                        blockers.Add(context + "[" + index + "] does not resolve to a captured renderer: " + key);
                }
            }
        }

        private static string ComponentKey(string componentType, string ownerPath, int sameTypeIndex)
        {
            return (componentType ?? string.Empty) + "|" + (ownerPath ?? string.Empty) + "|" + sameTypeIndex;
        }

        private static RuntimeComponentIdentityDocument ComponentIdentity(Transform root, Component component, string[] unsupported)
        {
            return new RuntimeComponentIdentityDocument
            {
                componentType = component.GetType().FullName,
                ownerPath = CanonicalPath(root, component.transform),
                ownerLegacyPath = LegacyPath(root, component.transform),
                ownerCanonicalPath = CanonicalPath(root, component.transform),
                ownerRuntimeInstanceId = component.gameObject.GetInstanceID(),
                componentIndex = OwnerComponentIndex(component),
                sameTypeComponentIndex = SameTypeComponentIndex(component),
                runtimeInstanceId = component.GetInstanceID(),
                serializedPathId = NullPathIdMarker,
                enabled = Enabled(component),
                ownerActiveSelf = component.gameObject.activeSelf,
                ownerActiveInHierarchy = component.gameObject.activeInHierarchy,
                unsupportedSerializedFields = unsupported,
            };
        }

        private static RuntimeObjectReferenceDocument Reference(Transform root, UnityEngine.Object value)
        {
            if (value == null)
                return null;
            Transform transform = null;
            var component = value as Component;
            if (component != null)
                transform = component.transform;
            var gameObject = value as GameObject;
            if (gameObject != null)
                transform = gameObject.transform;
            var directTransform = value as Transform;
            if (directTransform != null)
                transform = directTransform;
            if (transform == null)
                throw new InvalidOperationException("Runtime structure reference is not a Transform, Component, or GameObject: " + value.GetType().FullName);
            return new RuntimeObjectReferenceDocument
            {
                name = transform.name,
                path = CanonicalPath(root, transform),
                legacyPath = LegacyPath(root, transform),
                canonicalPath = CanonicalPath(root, transform),
                referenceKind = component != null ? "Component" : "GameObject",
                componentType = component == null ? string.Empty : component.GetType().FullName,
                sameTypeComponentIndex = component == null ? -1 : SameTypeComponentIndex(component),
                runtimeInstanceId = value.GetInstanceID(),
                serializedPathId = NullPathIdMarker,
            };
        }

        private static RuntimeObjectReferenceDocument[] References<T>(
            Transform root,
            IList<T> values,
            string field,
            Component owner,
            List<string> blockers) where T : UnityEngine.Object
        {
            if (values == null)
                return null;
            var result = new RuntimeObjectReferenceDocument[values.Count];
            for (var index = 0; index < values.Count; index++)
            {
                result[index] = Reference(root, values[index]);
                if (values[index] == null)
                    blockers.Add(owner.GetType().FullName + "." + field + " contains null at " + CanonicalPath(root, owner.transform) + "[" + index + "]");
            }
            return result;
        }

        private static RuntimeComponentReferenceDocument[] ComponentReferences<T>(
            Transform root,
            IList<T> values,
            string field,
            Component owner,
            List<string> blockers) where T : Component
        {
            if (values == null)
                return null;
            var result = new RuntimeComponentReferenceDocument[values.Count];
            for (var index = 0; index < values.Count; index++)
            {
                var value = values[index];
                if (value == null)
                {
                    blockers.Add(owner.GetType().FullName + "." + field + " contains null at " + CanonicalPath(root, owner.transform) + "[" + index + "]");
                    continue;
                }
                result[index] = new RuntimeComponentReferenceDocument
                {
                    componentType = value.GetType().FullName,
                    ownerPath = CanonicalPath(root, value.transform),
                    ownerLegacyPath = LegacyPath(root, value.transform),
                    ownerCanonicalPath = CanonicalPath(root, value.transform),
                    sameTypeComponentIndex = SameTypeComponentIndex(value),
                    runtimeInstanceId = value.GetInstanceID(),
                    serializedPathId = NullPathIdMarker,
                };
            }
            return result;
        }

        private static string[] UnsupportedPublicFields(Type type, string[] known)
        {
            var knownSet = new HashSet<string>(known, StringComparer.Ordinal);
            var result = new List<string>();
            var fields = type.GetFields(BindingFlags.Instance | BindingFlags.Public);
            for (var index = 0; index < fields.Length; index++)
            {
                var field = fields[index];
                if (!field.IsNotSerialized && !knownSet.Contains(field.Name))
                    result.Add(field.FieldType.FullName + " " + field.Name);
            }
            result.Sort(StringComparer.Ordinal);
            return result.ToArray();
        }

        private static void AddUnsupportedBlockers(Component component, string[] unsupported, Transform root, List<string> blockers)
        {
            for (var index = 0; index < unsupported.Length; index++)
                blockers.Add("unsupported serialized field " + component.GetType().FullName + "." + unsupported[index] + " at " + CanonicalPath(root, component.transform));
        }

        private static T FieldValue<T>(object instance, string name) where T : class
        {
            var field = instance.GetType().GetField(name, BindingFlags.Instance | BindingFlags.Public);
            if (field == null)
                throw new InvalidOperationException(instance.GetType().FullName + " is missing required field " + name + ".");
            return field.GetValue(instance) as T;
        }

        private static bool Enabled(Component component)
        {
            var behaviour = component as Behaviour;
            return behaviour == null || behaviour.enabled;
        }

        private static int OwnerComponentIndex(Component component)
        {
            var components = component.gameObject.GetComponents<Component>();
            for (var index = 0; index < components.Length; index++)
                if (components[index] == component)
                    return index;
            return -1;
        }

        private static int SameTypeComponentIndex(Component component)
        {
            var components = component.gameObject.GetComponents<Component>();
            var index = 0;
            for (var candidate = 0; candidate < components.Length; candidate++)
            {
                if (components[candidate] == null || components[candidate].GetType() != component.GetType())
                    continue;
                if (components[candidate] == component)
                    return index;
                index++;
            }
            return -1;
        }

        private static int SameNameSiblingOrdinal(Transform transform)
        {
            if (transform.parent == null)
                return 0;
            var ordinal = 0;
            for (var index = 0; index < transform.GetSiblingIndex(); index++)
                if (transform.parent.GetChild(index).name == transform.name)
                    ordinal++;
            return ordinal;
        }

        private static string CanonicalPath(Transform root, Transform transform)
        {
            if (transform == null)
                return string.Empty;
            if (transform == root)
                return "$root";
            var parts = new Stack<string>();
            var current = transform;
            while (current != null && current != root)
            {
                parts.Push(EscapeSegment(current.name) + "#" + SameNameSiblingOrdinal(current));
                current = current.parent;
            }
            return current == root
                ? "$root/" + string.Join("/", parts.ToArray())
                : "@external/" + string.Join("/", parts.ToArray());
        }

        private static string LegacyPath(Transform root, Transform transform)
        {
            if (transform == null)
                return string.Empty;
            if (transform == root)
                return "$root";
            var parts = new Stack<string>();
            var current = transform;
            while (current != null && current != root)
            {
                parts.Push(current.name);
                current = current.parent;
            }
            return current == root
                ? "$root/" + string.Join("/", parts.ToArray())
                : "@external/" + string.Join("/", parts.ToArray());
        }

        private static string EscapeSegment(string value)
        {
            return (value ?? string.Empty).Replace("~", "~0").Replace("/", "~1").Replace("#", "~2");
        }

        private static string[] CanonicalPaths(Transform root, Transform[] transforms)
        {
            var result = new string[transforms.Length];
            for (var index = 0; index < transforms.Length; index++)
                result[index] = CanonicalPath(root, transforms[index]);
            return result;
        }

        private static string[] ChildChainPaths(Transform root, Transform source)
        {
            if (source == null)
                return new string[0];
            var transforms = source.GetComponentsInChildren<Transform>(true);
            var result = new string[transforms.Length];
            for (var index = 0; index < transforms.Length; index++)
                result[index] = CanonicalPath(root, transforms[index]);
            Array.Sort(result, StringComparer.Ordinal);
            return result;
        }

        private static string[] RendererUsers(Transform root, Transform source, SkinnedMeshRenderer[] renderers)
        {
            if (source == null)
                return new string[0];
            var result = new List<string>();
            for (var rendererIndex = 0; rendererIndex < renderers.Length; rendererIndex++)
            {
                var bones = renderers[rendererIndex].bones;
                var uses = false;
                for (var boneIndex = 0; boneIndex < bones.Length; boneIndex++)
                {
                    var bone = bones[boneIndex];
                    if (bone != null && (bone == source || bone.IsChildOf(source)))
                    {
                        uses = true;
                        break;
                    }
                }
                if (uses)
                    result.Add(CanonicalPath(root, renderers[rendererIndex].transform));
            }
            result.Sort(StringComparer.Ordinal);
            return result.ToArray();
        }

        private static RuntimeCurveDocument Curve(AnimationCurve curve)
        {
            if (curve == null)
                return null;
            var keys = curve.keys;
            var documents = new RuntimeCurveKeyDocument[keys.Length];
            for (var index = 0; index < keys.Length; index++)
            {
                documents[index] = new RuntimeCurveKeyDocument
                {
                    time = keys[index].time,
                    value = keys[index].value,
                    inTangent = keys[index].inTangent,
                    outTangent = keys[index].outTangent,
                };
            }
            return new RuntimeCurveDocument
            {
                preWrapMode = (int)curve.preWrapMode,
                preWrapModeName = curve.preWrapMode.ToString(),
                postWrapMode = (int)curve.postWrapMode,
                postWrapModeName = curve.postWrapMode.ToString(),
                keys = documents,
            };
        }

        private static float[] Vector3Values(Vector3 value)
        {
            return new[] { value.x, value.y, value.z };
        }

        private static float[] QuaternionValues(Quaternion value)
        {
            return new[] { value.x, value.y, value.z, value.w };
        }

        private static float[] ColorValues(Color value)
        {
            return new[] { value.r, value.g, value.b, value.a };
        }

        private static float[] MatrixValues(Matrix4x4 matrix)
        {
            var values = new float[16];
            for (var row = 0; row < 4; row++)
                for (var column = 0; column < 4; column++)
                    values[row * 4 + column] = matrix[row, column];
            return values;
        }

        private static string HashMatrices(Matrix4x4[] values)
        {
            using (var stream = new MemoryStream())
            using (var writer = new BinaryWriter(stream, Encoding.UTF8))
            {
                writer.Write(values.Length);
                for (var index = 0; index < values.Length; index++)
                    for (var row = 0; row < 4; row++)
                        for (var column = 0; column < 4; column++)
                            writer.Write(values[index][row, column]);
                writer.Flush();
                return Sha256(stream.ToArray());
            }
        }

        private static string HashBoneWeights(BoneWeight[] values)
        {
            using (var stream = new MemoryStream())
            using (var writer = new BinaryWriter(stream, Encoding.UTF8))
            {
                writer.Write(values.Length);
                for (var index = 0; index < values.Length; index++)
                {
                    writer.Write(values[index].boneIndex0); writer.Write(values[index].weight0);
                    writer.Write(values[index].boneIndex1); writer.Write(values[index].weight1);
                    writer.Write(values[index].boneIndex2); writer.Write(values[index].weight2);
                    writer.Write(values[index].boneIndex3); writer.Write(values[index].weight3);
                }
                writer.Flush();
                return Sha256(stream.ToArray());
            }
        }

        private static string HashStrings(string[] values)
        {
            using (var stream = new MemoryStream())
            using (var writer = new BinaryWriter(stream, Encoding.UTF8))
            {
                writer.Write(values.Length);
                for (var index = 0; index < values.Length; index++)
                    writer.Write(values[index] ?? string.Empty);
                writer.Flush();
                return Sha256(stream.ToArray());
            }
        }

        private static string Sha256(byte[] bytes)
        {
            using (var algorithm = SHA256.Create())
            {
                var hash = algorithm.ComputeHash(bytes);
                var builder = new StringBuilder(hash.Length * 2);
                for (var index = 0; index < hash.Length; index++)
                    builder.Append(hash[index].ToString("x2"));
                return builder.ToString().ToUpperInvariant();
            }
        }
    }
}
