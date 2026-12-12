#pragma warning disable 0649 // JsonUtility-populated DTO fields are intentionally assigned by reflection.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using UnityEditor;
using UnityEngine;
using Object = UnityEngine.Object;

public static class KKCharaSb3P4UnityPrefabBridgeV008
{
    private const string JobArgument = "-kkcharaSb3P4PrefabBridgeJob";
    private const string MaterialRegressionAssetArgument = "-kkcharaBridgeMaterialRegressionAssets";
    private const string MaterialRegressionReportArgument = "-kkcharaBridgeMaterialRegressionReport";
    private const string JobSchema = "kkchara.sb3-p4-unity-prefab-bridge-job.v2";
    private const double DerivedBoundsAbsoluteTolerance = 0.001d;
    private const string DerivedBoundsPolicy = "FIXED_ABSOLUTE_PER_COMPONENT_LE_1E-3";
    private const double MeshBoundsAbsoluteTolerance = 0.000001d;
    private const string MeshBoundsPolicy = "FIXED_ABSOLUTE_PER_COMPONENT_LE_1E-6";
    private const string PassMarker = "PASS_KKCHARA_SB3_P4_UNITY_PREFAB_BRIDGE_V008=";
    private const string MaterialRegressionCreatePassMarker = "PASS_KKCHARA_BRIDGE_V008_MATERIAL_NAME_CREATE=";
    private const string MaterialRegressionAuditPassMarker = "PASS_KKCHARA_BRIDGE_V008_MATERIAL_NAME_FRESH_REOPEN=";
    private const string P5BoundaryNormalizationPolicy = "STRIP_ROOT_OWNED_REFERENCE_CLOSED_IMPLANT_AND_DYNAMIC_PLACEHOLDERS_PRESERVE_DYNAMIC_BONE_COLLIDERS";

    [Serializable]
    private sealed class Job
    {
        public string schema;
        public string stage;
        public string inputBundle;
        public string inputBundleSha256;
        public string expectedRootName;
        public int expectedRendererCount;
        public int expectedAnimatorCount;
        public int expectedChaClothesCount;
        public int expectedChaAccessoryCount;
        public int expectedChaCustomHairCount;
        public int expectedRendNormal01Count;
        public int expectedRendNormal02Count;
        public string generatedAssetFolder;
        public string outputPrefabAsset;
        public string outputRoot;
        public string probeBundleFileName;
        public string reportPath;
        public bool packageAllowed;
        public bool deployAllowed;
    }

    [Serializable]
    private sealed class Report
    {
        public string schema;
        public string status;
        public string inputBundle;
        public string inputBundleSha256;
        public string expectedRootName;
        public string outputPrefabAsset;
        public string outputPrefabSha256;
        public string probeBundle;
        public string probeBundleSha256;
        public string p4PayloadFingerprintSource;
        public string p4PayloadFingerprintFreshPrefab;
        public string p4PayloadFingerprintFreshProbeBundle;
        public string meshPayloadFingerprintSource;
        public string meshPayloadFingerprintFreshPrefab;
        public string meshPayloadFingerprintFreshProbeBundle;
        public string transformPayloadFingerprintSource;
        public string transformPayloadFingerprintFreshPrefab;
        public string transformPayloadFingerprintFreshProbeBundle;
        public string derivedBoundsPolicy;
        public double derivedBoundsAbsoluteTolerance;
        public string meshBoundsPolicy;
        public double meshBoundsAbsoluteTolerance;
        public double rendererBoundsMaxAbsDeltaWorkingBeforeMeshRead;
        public double rendererBoundsMaxAbsDeltaWorkingSerializationReady;
        public double rendererBoundsMaxAbsDeltaFreshPrefabFirstLoad;
        public double rendererBoundsMaxAbsDeltaFreshPrefabReboundLoad;
        public double rendererBoundsMaxAbsDeltaFreshPrefabSerializationReady;
        public double rendererBoundsMaxAbsDeltaFreshProbeBundle;
        public double rendererBoundsMaxAbsDeltaOverall;
        public string rendererBoundsWorstField;
        public double meshBoundsMaxAbsDeltaWorking;
        public double meshBoundsMaxAbsDeltaFreshPrefab;
        public double meshBoundsMaxAbsDeltaFreshProbeBundle;
        public double meshBoundsMaxAbsDeltaOverall;
        public string meshBoundsWorstField;
        public int rendererCount;
        public int animatorCount;
        public int chaClothesCount;
        public int chaAccessoryCount;
        public int chaCustomHairCount;
        public int rendNormal01Count;
        public int rendNormal02Count;
        public int meshAssetCount;
        public int materialAssetCount;
        public int textureAssetCount;
        public int avatarAssetCount;
        public int controllerAssetCount;
        public int generatedAssetFileCount;
        public string generatedAssetTreeFingerprint;
        public string[] shaderFallbacks;
        public bool hierarchyAndP4PayloadPreserved;
        public bool meshPayloadPreserved;
        public bool freshPrefabReopenPassed;
        public bool freshProbeBundleReopenPassed;
        public bool materialAppearanceClosureRequired;
        public bool chaLifecyclePointersPreserved;
        public bool rendererBoundsAllGatesPassed;
        public bool meshBoundsAllGatesPassed;
        public string p5BoundaryNormalizationPolicy;
        public int sourceBoneImplantProcessPlaceholderCount;
        public int sourceDynamicBonePlaceholderCount;
        public int sourceP5PlaceholderCount;
        public int strippedBoneImplantProcessPlaceholderCount;
        public int strippedDynamicBonePlaceholderCount;
        public int strippedP5PlaceholderCount;
        public int workingP5PlaceholderResidualCount;
        public int freshPrefabP5PlaceholderResidualCount;
        public int freshProbeBundleP5PlaceholderResidualCount;
        public int sourceDynamicBoneColliderCount;
        public int freshPrefabDynamicBoneColliderCount;
        public int freshProbeBundleDynamicBoneColliderCount;
        public string dynamicBoneColliderPayloadFingerprintSource;
        public string dynamicBoneColliderPayloadFingerprintFreshPrefab;
        public string dynamicBoneColliderPayloadFingerprintFreshProbeBundle;
        public bool dynamicBoneColliderPayloadPreserved;
        public bool p5BoundaryNormalizationPassed;
        public bool modelScaleMutationPerformed;
        public bool packageAllowed;
        public bool deployAllowed;
    }

    private sealed class CloneStats
    {
        public int Meshes;
        public int Materials;
        public int Textures;
        public int Avatars;
        public int Controllers;
        public readonly HashSet<string> ShaderFallbacks = new HashSet<string>(StringComparer.Ordinal);
    }

    private sealed class ChaSnapshot
    {
        public MonoBehaviour Component;
        public Dictionary<FieldInfo, object> Values;
        public string Identity;
        public string OwnerPath;
        public string TypeName;
        public bool Enabled;
    }

    private sealed class P5PlaceholderInventory
    {
        public int BoneImplantProcess;
        public int DynamicBone;
        public int Total { get { return BoneImplantProcess + DynamicBone; } }
    }

    [Serializable]
    private sealed class MaterialNameRegressionReport
    {
        public string schema;
        public string status;
        public string generatedAssetFolder;
        public string prefabAsset;
        public string[] materialNames;
        public string[] materialAssetPaths;
        public string[] textureNames;
        public string shaderName;
        public int materialSlotCount;
        public bool materialAssetPathsDistinct;
        public bool rendererReferencesPreserved;
        public int invalidMaterialNameCount;
        public bool invalidMaterialNamesRejected;
        public bool packageAllowed;
        public bool deployAllowed;
    }

    public static void Build()
    {
        string jobPath = FindArgument(JobArgument);
        BuildJob(jobPath);
    }

    public static void BuildJob(string jobPath)
    {
        Job job = LoadAndValidateJob(jobPath);
        RefuseToOverwrite(job);

        AssetBundle sourceBundle = AssetBundle.LoadFromFile(job.inputBundle);
        if (sourceBundle == null) throw new InvalidOperationException("SB3 P4 AssetBundle cannot be loaded by Unity 5.6.2f1.");

        GameObject working = null;
        try
        {
            GameObject source = sourceBundle.LoadAllAssets<GameObject>()
                .SingleOrDefault(item => item != null && item.name == job.expectedRootName);
            if (source == null) throw new InvalidOperationException("Expected P4 root is missing or ambiguous in the SB3 bundle.");
            Dictionary<string, Bounds> acceptedSkinnedRendererBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(source);
            Dictionary<string, Bounds> acceptedMeshBounds = CaptureRendererMeshBoundsBeforeExactMeshRead(source);
            // Capture the accepted serialized Renderer bounds before P4PayloadText or
            // MeshPayloadFingerprint touches any Mesh property/channel. Unity 5.6 can lazily
            // recompute AssetBundle renderer bounds while mesh data is read, moving a component
            // across an F6 rounding boundary. Both the accepted text and every later restore must
            // consume this immutable path-keyed snapshot, never a later source.localBounds read.
            ValidateInventory(source, job);
            ValidateMaterialAssetNames(source);
            P5PlaceholderInventory sourceP5Placeholders = CaptureAndValidateP5PlaceholderInventory(source);
            int sourceDynamicBoneColliderCount = CountTypeByName(source, "DynamicBoneCollider");
            string sourceDynamicBoneColliderFingerprint = ComponentPublicPayloadFingerprint(source, "DynamicBoneCollider");

            double sourceP4BoundsDelta;
            string sourceP4BoundsWorstField;
            string sourceP4Text = P4PayloadText(source, acceptedSkinnedRendererBounds, acceptedSkinnedRendererBounds,
                "Source P4 bounds", out sourceP4BoundsDelta, out sourceP4BoundsWorstField);
            string sourceP4 = Sha256Text(sourceP4Text);
            string sourceMesh = MeshCorePayloadFingerprint(source);
            string sourceTransform = TransformPayloadFingerprint(source);
            List<ChaSnapshot> chaSnapshots = CaptureChaComponents(source);

            EnsureAssetFolder(job.generatedAssetFolder);
            working = Object.Instantiate(source);
            working.name = source.name;
            PrefabUtility.DisconnectPrefabInstance(working);
            P5PlaceholderInventory strippedP5Placeholders = StripP5PlaceholderComponents(working);
            AssertSameP5PlaceholderInventory(sourceP5Placeholders, strippedP5Placeholders);
            int workingP5PlaceholderResidualCount = AssertP5PlaceholderComponentsAbsent(working, "Bridge working copy after P5 placeholder stripping");
            ApplyAcceptedSkinnedRendererBounds(acceptedSkinnedRendererBounds, working);
            Dictionary<string, Bounds> workingBeforeMeshReadBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(working);
            string workingBeforeMeshReadWorstField;
            double workingBeforeMeshReadBoundsDelta = AssertBoundsWithinTolerance(acceptedSkinnedRendererBounds, workingBeforeMeshReadBounds,
                "Working instance before mesh read", out workingBeforeMeshReadWorstField);
            CloneStats stats = MaterializeReferencedAssets(working, job.generatedAssetFolder);
            // AssetBundle-created MonoBehaviours carry a runtime script association. Recreate
            // them after every AssetDatabase materialization step so prefab serialization uses
            // the local Unity 5.6.2f1 MonoScript and retains rendNormal01/rendNormal02 PPtrs.
            RehydrateChaComponents(working);
            ApplyChaSnapshots(source, working, chaSnapshots);
            ValidateInventory(working, job);
            Dictionary<string, Bounds> workingMeshBounds = CaptureRendererMeshBoundsBeforeExactMeshRead(working);
            string workingMeshBoundsWorstField;
            double workingMeshBoundsDelta = AssertMeshBoundsWithinTolerance(acceptedMeshBounds, workingMeshBounds,
                "Working Mesh.bounds", out workingMeshBoundsWorstField);
            double workingP4BoundsDelta;
            string workingP4BoundsWorstField;
            string workingP4Text = P4PayloadText(working, workingBeforeMeshReadBounds, acceptedSkinnedRendererBounds,
                "Working P4 bounds", out workingP4BoundsDelta, out workingP4BoundsWorstField, source);
            if (Sha256Text(workingP4Text) != sourceP4)
                throw new InvalidOperationException("In-memory bridge changed the accepted P4 payload: " + FirstDifference(sourceP4Text, workingP4Text));
            if (MeshCorePayloadFingerprint(working) != sourceMesh)
                throw new InvalidOperationException("In-memory bridge changed the accepted mesh payload.");
            if (TransformPayloadFingerprint(working, source) != sourceTransform)
                throw new InvalidOperationException("In-memory bridge changed an exact local transform, active state, layer, or tag.");
            if (ComponentPublicPayloadFingerprint(working, "DynamicBoneCollider") != sourceDynamicBoneColliderFingerprint)
                throw new InvalidOperationException("In-memory bridge changed the preserved DynamicBoneCollider payload.");

            // Every validation above is allowed to read Mesh data. Restore the accepted bounds
            // after those reads and prove the object about to be serialized carries the exact raw
            // source snapshot. Nothing may read Mesh data between this closure and CreatePrefab.
            ApplyAcceptedSkinnedRendererBounds(acceptedSkinnedRendererBounds, working);
            Dictionary<string, Bounds> workingSerializationReadyBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(working);
            string workingSerializationReadyWorstField;
            double workingSerializationReadyBoundsDelta = AssertBoundsWithinTolerance(acceptedSkinnedRendererBounds, workingSerializationReadyBounds,
                "Working instance before prefab serialization", out workingSerializationReadyWorstField);

            GameObject prefab = PrefabUtility.CreatePrefab(job.outputPrefabAsset, working, ReplacePrefabOptions.ReplaceNameBased);
            if (prefab == null) throw new InvalidOperationException("Unity did not create the bridge prefab.");
            AssetDatabase.SaveAssets();
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);

            GameObject freshPrefab = AssetDatabase.LoadAssetAtPath<GameObject>(job.outputPrefabAsset);
            if (freshPrefab == null) throw new InvalidOperationException("Bridge prefab cannot be freshly reopened.");
            AssertP5PlaceholderComponentsAbsent(freshPrefab, "Fresh bridge prefab first load");
            Dictionary<string, Bounds> prefabFirstLoadBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(freshPrefab);
            string prefabFirstLoadWorstField;
            double prefabFirstLoadBoundsDelta = AssertBoundsWithinTolerance(acceptedSkinnedRendererBounds, prefabFirstLoadBounds,
                "Fresh prefab first load before mesh read", out prefabFirstLoadWorstField);
            ApplyChaSnapshots(source, freshPrefab, chaSnapshots);
            EditorUtility.SetDirty(freshPrefab);
            AssetDatabase.SaveAssets();
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
            freshPrefab = AssetDatabase.LoadAssetAtPath<GameObject>(job.outputPrefabAsset);
            if (freshPrefab == null) throw new InvalidOperationException("Bridge prefab cannot be reopened after Cha lifecycle rebinding.");
            int freshPrefabP5PlaceholderResidualCount = AssertP5PlaceholderComponentsAbsent(freshPrefab, "Fresh bridge prefab after Cha lifecycle rebinding");
            Dictionary<string, Bounds> prefabReboundLoadBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(freshPrefab);
            string prefabReboundLoadWorstField;
            double prefabReboundLoadBoundsDelta = AssertBoundsWithinTolerance(acceptedSkinnedRendererBounds, prefabReboundLoadBounds,
                "Fresh prefab rebound load before mesh read", out prefabReboundLoadWorstField);
            ValidateInventory(freshPrefab, job);
            Dictionary<string, Bounds> prefabMeshBounds = CaptureRendererMeshBoundsBeforeExactMeshRead(freshPrefab);
            string prefabMeshBoundsWorstField;
            double prefabMeshBoundsDelta = AssertMeshBoundsWithinTolerance(acceptedMeshBounds, prefabMeshBounds,
                "Fresh prefab Mesh.bounds", out prefabMeshBoundsWorstField);
            double prefabP4BoundsDelta;
            string prefabP4BoundsWorstField;
            string prefabP4Text = P4PayloadText(freshPrefab, prefabReboundLoadBounds, acceptedSkinnedRendererBounds,
                "Fresh prefab P4 bounds", out prefabP4BoundsDelta, out prefabP4BoundsWorstField, source);
            string prefabP4 = Sha256Text(prefabP4Text);
            string prefabMesh = MeshCorePayloadFingerprint(freshPrefab);
            string prefabTransform = TransformPayloadFingerprint(freshPrefab, source);
            if (prefabP4 != sourceP4) throw new InvalidOperationException("Fresh prefab changed the accepted P4 payload: " + FirstDifference(sourceP4Text, prefabP4Text));
            if (prefabMesh != sourceMesh) throw new InvalidOperationException("Fresh prefab changed mesh vertex, normal, tangent, UV, weight, bindpose, or submesh payload.");
            if (prefabTransform != sourceTransform) throw new InvalidOperationException("Fresh prefab changed an exact local transform, active state, layer, or tag.");
            string prefabDynamicBoneColliderFingerprint = ComponentPublicPayloadFingerprint(freshPrefab, "DynamicBoneCollider");
            if (prefabDynamicBoneColliderFingerprint != sourceDynamicBoneColliderFingerprint)
                throw new InvalidOperationException("Fresh prefab changed the preserved DynamicBoneCollider payload.");

            // Validation can lazily recalculate bounds again. Restore, persist, refresh, and then
            // capture the actual prefab asset before any further inventory or mesh access. The
            // probe build consumes this serialization-ready asset directly.
            ApplyAcceptedSkinnedRendererBounds(acceptedSkinnedRendererBounds, freshPrefab);
            EditorUtility.SetDirty(freshPrefab);
            AssetDatabase.SaveAssets();
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
            freshPrefab = AssetDatabase.LoadAssetAtPath<GameObject>(job.outputPrefabAsset);
            if (freshPrefab == null) throw new InvalidOperationException("Bridge prefab cannot be reopened for serialization-ready bounds closure.");
            AssertP5PlaceholderComponentsAbsent(freshPrefab, "Fresh bridge prefab serialization-ready load");
            Dictionary<string, Bounds> prefabSerializationReadyBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(freshPrefab);
            string prefabSerializationReadyWorstField;
            double prefabSerializationReadyBoundsDelta = AssertBoundsWithinTolerance(acceptedSkinnedRendererBounds, prefabSerializationReadyBounds,
                "Fresh prefab serialization-ready load before mesh read", out prefabSerializationReadyWorstField);

            Directory.CreateDirectory(job.outputRoot);
            AssetBundleBuild build = new AssetBundleBuild();
            build.assetBundleName = job.probeBundleFileName;
            build.assetNames = new[] { job.outputPrefabAsset };
            AssetBundleManifest manifest = BuildPipeline.BuildAssetBundles(
                job.outputRoot,
                new[] { build },
                BuildAssetBundleOptions.UncompressedAssetBundle | BuildAssetBundleOptions.DeterministicAssetBundle,
                BuildTarget.StandaloneWindows64);
            if (manifest == null) throw new InvalidOperationException("Unity failed to build the bridge probe bundle.");
            string probePath = Path.Combine(job.outputRoot, job.probeBundleFileName);
            if (!File.Exists(probePath)) throw new InvalidOperationException("Bridge probe bundle is missing.");

            string probeP4;
            string probeMesh;
            string probeTransform;
            Dictionary<string, Bounds> probeFirstLoadBounds;
            double probeFirstLoadBoundsDelta;
            double probeMeshBoundsDelta;
            int probeP5PlaceholderResidualCount;
            string probeDynamicBoneColliderFingerprint;
            int probeDynamicBoneColliderCount;
            string probeFirstLoadWorstField;
            string probeMeshBoundsWorstField;
            AssetBundle probe = AssetBundle.LoadFromFile(probePath);
            if (probe == null) throw new InvalidOperationException("Bridge probe bundle cannot be freshly reopened.");
            try
            {
                GameObject freshProbe = probe.LoadAllAssets<GameObject>()
                    .SingleOrDefault(item => item != null && item.name == job.expectedRootName);
                if (freshProbe == null) throw new InvalidOperationException("Expected root is missing from the fresh bridge probe bundle.");
                probeP5PlaceholderResidualCount = AssertP5PlaceholderComponentsAbsent(freshProbe, "Fresh bridge probe bundle");
                probeDynamicBoneColliderCount = CountTypeByName(freshProbe, "DynamicBoneCollider");
                probeDynamicBoneColliderFingerprint = ComponentPublicPayloadFingerprint(freshProbe, "DynamicBoneCollider");
                probeFirstLoadBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(freshProbe);
                probeFirstLoadBoundsDelta = AssertBoundsWithinTolerance(acceptedSkinnedRendererBounds, probeFirstLoadBounds,
                    "Fresh probe bundle first load before mesh read", out probeFirstLoadWorstField);
                ValidateInventory(freshProbe, job);
                Dictionary<string, Bounds> probeMeshBounds = CaptureRendererMeshBoundsBeforeExactMeshRead(freshProbe);
                probeMeshBoundsDelta = AssertMeshBoundsWithinTolerance(acceptedMeshBounds, probeMeshBounds,
                    "Fresh probe bundle Mesh.bounds", out probeMeshBoundsWorstField);
                double probeP4BoundsDelta;
                string probeP4BoundsWorstField;
                probeP4 = Sha256Text(P4PayloadText(freshProbe, probeFirstLoadBounds, acceptedSkinnedRendererBounds,
                    "Fresh probe P4 bounds", out probeP4BoundsDelta, out probeP4BoundsWorstField, source));
                probeMesh = MeshCorePayloadFingerprint(freshProbe);
                probeTransform = TransformPayloadFingerprint(freshProbe, source);
            }
            finally { probe.Unload(true); }
            if (probeP4 != sourceP4) throw new InvalidOperationException("Fresh probe bundle changed the accepted P4 hierarchy or runtime component payload.");
            if (probeMesh != sourceMesh) throw new InvalidOperationException("Fresh probe bundle changed the accepted mesh payload.");
            if (probeTransform != sourceTransform) throw new InvalidOperationException("Fresh probe bundle changed an exact local transform, active state, layer, or tag.");
            if (probeDynamicBoneColliderFingerprint != sourceDynamicBoneColliderFingerprint)
                throw new InvalidOperationException("Fresh probe bundle changed the preserved DynamicBoneCollider payload.");

            Report report = new Report();
            report.schema = "kkchara.sb3-p4-unity-prefab-bridge-report.v2";
            report.status = "PASS_SB3_P4_TO_UNITY_PREFAB_STRUCTURAL_BRIDGE_REQUIRES_EXACT_MATERIAL_CLOSURE";
            report.inputBundle = job.inputBundle;
            report.inputBundleSha256 = Sha256(job.inputBundle);
            report.expectedRootName = job.expectedRootName;
            report.outputPrefabAsset = job.outputPrefabAsset;
            report.outputPrefabSha256 = Sha256(AssetAbsolutePath(job.outputPrefabAsset));
            report.probeBundle = probePath;
            report.probeBundleSha256 = Sha256(probePath);
            report.p4PayloadFingerprintSource = sourceP4;
            report.p4PayloadFingerprintFreshPrefab = prefabP4;
            report.p4PayloadFingerprintFreshProbeBundle = probeP4;
            report.meshPayloadFingerprintSource = sourceMesh;
            report.meshPayloadFingerprintFreshPrefab = prefabMesh;
            report.meshPayloadFingerprintFreshProbeBundle = probeMesh;
            report.transformPayloadFingerprintSource = sourceTransform;
            report.transformPayloadFingerprintFreshPrefab = prefabTransform;
            report.transformPayloadFingerprintFreshProbeBundle = probeTransform;
            report.derivedBoundsPolicy = DerivedBoundsPolicy;
            report.derivedBoundsAbsoluteTolerance = DerivedBoundsAbsoluteTolerance;
            report.meshBoundsPolicy = MeshBoundsPolicy;
            report.meshBoundsAbsoluteTolerance = MeshBoundsAbsoluteTolerance;
            report.rendererBoundsMaxAbsDeltaWorkingBeforeMeshRead = workingBeforeMeshReadBoundsDelta;
            report.rendererBoundsMaxAbsDeltaWorkingSerializationReady = workingSerializationReadyBoundsDelta;
            report.rendererBoundsMaxAbsDeltaFreshPrefabFirstLoad = prefabFirstLoadBoundsDelta;
            report.rendererBoundsMaxAbsDeltaFreshPrefabReboundLoad = prefabReboundLoadBoundsDelta;
            report.rendererBoundsMaxAbsDeltaFreshPrefabSerializationReady = prefabSerializationReadyBoundsDelta;
            report.rendererBoundsMaxAbsDeltaFreshProbeBundle = probeFirstLoadBoundsDelta;
            report.rendererBoundsMaxAbsDeltaOverall = MaxOf(workingBeforeMeshReadBoundsDelta, workingSerializationReadyBoundsDelta,
                prefabFirstLoadBoundsDelta, prefabReboundLoadBoundsDelta, prefabSerializationReadyBoundsDelta, probeFirstLoadBoundsDelta);
            report.rendererBoundsWorstField = WorstFieldOf(
                new[] { workingBeforeMeshReadBoundsDelta, workingSerializationReadyBoundsDelta, prefabFirstLoadBoundsDelta,
                    prefabReboundLoadBoundsDelta, prefabSerializationReadyBoundsDelta, probeFirstLoadBoundsDelta },
                new[] { workingBeforeMeshReadWorstField, workingSerializationReadyWorstField, prefabFirstLoadWorstField,
                    prefabReboundLoadWorstField, prefabSerializationReadyWorstField, probeFirstLoadWorstField });
            report.meshBoundsMaxAbsDeltaWorking = workingMeshBoundsDelta;
            report.meshBoundsMaxAbsDeltaFreshPrefab = prefabMeshBoundsDelta;
            report.meshBoundsMaxAbsDeltaFreshProbeBundle = probeMeshBoundsDelta;
            report.meshBoundsMaxAbsDeltaOverall = MaxOf(workingMeshBoundsDelta, prefabMeshBoundsDelta, probeMeshBoundsDelta);
            report.meshBoundsWorstField = WorstFieldOf(
                new[] { workingMeshBoundsDelta, prefabMeshBoundsDelta, probeMeshBoundsDelta },
                new[] { workingMeshBoundsWorstField, prefabMeshBoundsWorstField, probeMeshBoundsWorstField });
            report.rendererCount = freshPrefab.GetComponentsInChildren<Renderer>(true).Length;
            report.animatorCount = freshPrefab.GetComponentsInChildren<Animator>(true).Length;
            report.chaClothesCount = CountTypeByName(freshPrefab, "ChaClothesComponent");
            report.chaAccessoryCount = CountTypeByName(freshPrefab, "ChaAccessoryComponent");
            report.chaCustomHairCount = CountTypeByName(freshPrefab, "ChaCustomHairComponent");
            report.rendNormal01Count = CountRendererArrayField(freshPrefab, "ChaClothesComponent", "rendNormal01");
            report.rendNormal02Count = CountRendererArrayField(freshPrefab, "ChaClothesComponent", "rendNormal02");
            report.meshAssetCount = stats.Meshes;
            report.materialAssetCount = stats.Materials;
            report.textureAssetCount = stats.Textures;
            report.avatarAssetCount = stats.Avatars;
            report.controllerAssetCount = stats.Controllers;
            int generatedFileCount;
            report.generatedAssetTreeFingerprint = AssetTreeFingerprint(AssetAbsolutePath(job.generatedAssetFolder), out generatedFileCount);
            report.generatedAssetFileCount = generatedFileCount;
            report.shaderFallbacks = stats.ShaderFallbacks.OrderBy(item => item, StringComparer.Ordinal).ToArray();
            report.hierarchyAndP4PayloadPreserved = true;
            report.meshPayloadPreserved = true;
            report.freshPrefabReopenPassed = true;
            report.freshProbeBundleReopenPassed = true;
            report.materialAppearanceClosureRequired = true;
            report.chaLifecyclePointersPreserved = true;
            report.rendererBoundsAllGatesPassed = true;
            report.meshBoundsAllGatesPassed = true;
            report.p5BoundaryNormalizationPolicy = P5BoundaryNormalizationPolicy;
            report.sourceBoneImplantProcessPlaceholderCount = sourceP5Placeholders.BoneImplantProcess;
            report.sourceDynamicBonePlaceholderCount = sourceP5Placeholders.DynamicBone;
            report.sourceP5PlaceholderCount = sourceP5Placeholders.Total;
            report.strippedBoneImplantProcessPlaceholderCount = strippedP5Placeholders.BoneImplantProcess;
            report.strippedDynamicBonePlaceholderCount = strippedP5Placeholders.DynamicBone;
            report.strippedP5PlaceholderCount = strippedP5Placeholders.Total;
            report.workingP5PlaceholderResidualCount = workingP5PlaceholderResidualCount;
            report.freshPrefabP5PlaceholderResidualCount = freshPrefabP5PlaceholderResidualCount;
            report.freshProbeBundleP5PlaceholderResidualCount = probeP5PlaceholderResidualCount;
            report.sourceDynamicBoneColliderCount = sourceDynamicBoneColliderCount;
            report.freshPrefabDynamicBoneColliderCount = CountTypeByName(freshPrefab, "DynamicBoneCollider");
            report.freshProbeBundleDynamicBoneColliderCount = probeDynamicBoneColliderCount;
            report.dynamicBoneColliderPayloadFingerprintSource = sourceDynamicBoneColliderFingerprint;
            report.dynamicBoneColliderPayloadFingerprintFreshPrefab = prefabDynamicBoneColliderFingerprint;
            report.dynamicBoneColliderPayloadFingerprintFreshProbeBundle = probeDynamicBoneColliderFingerprint;
            report.dynamicBoneColliderPayloadPreserved = report.sourceDynamicBoneColliderCount == report.freshPrefabDynamicBoneColliderCount &&
                report.sourceDynamicBoneColliderCount == report.freshProbeBundleDynamicBoneColliderCount &&
                sourceDynamicBoneColliderFingerprint == prefabDynamicBoneColliderFingerprint &&
                sourceDynamicBoneColliderFingerprint == probeDynamicBoneColliderFingerprint;
            report.p5BoundaryNormalizationPassed = sourceP5Placeholders.Total == strippedP5Placeholders.Total &&
                workingP5PlaceholderResidualCount == 0 && freshPrefabP5PlaceholderResidualCount == 0 &&
                probeP5PlaceholderResidualCount == 0 && report.dynamicBoneColliderPayloadPreserved;
            report.modelScaleMutationPerformed = sourceTransform != prefabTransform || sourceTransform != probeTransform;
            report.packageAllowed = false;
            report.deployAllowed = false;

            Directory.CreateDirectory(Path.GetDirectoryName(job.reportPath));
            File.WriteAllText(job.reportPath, JsonUtility.ToJson(report, true) + Environment.NewLine, new UTF8Encoding(false));
            Debug.Log(PassMarker + job.outputPrefabAsset);
        }
        finally
        {
            if (working != null) Object.DestroyImmediate(working);
            sourceBundle.Unload(true);
        }
    }

    public static void CreateMaterialNameRegression()
    {
        string folder = FindRawArgument(MaterialRegressionAssetArgument).Replace('\\', '/');
        string reportPath = FindArgument(MaterialRegressionReportArgument);
        if (!folder.StartsWith("Assets/", StringComparison.Ordinal) || folder.Contains("..") || folder.EndsWith("/", StringComparison.Ordinal))
            throw new InvalidOperationException("Material regression asset folder is unsafe.");
        if (AssetDatabase.IsValidFolder(folder) || File.Exists(reportPath))
            throw new InvalidOperationException("Material regression output already exists.");

        EnsureAssetFolder(folder);
        GameObject root = new GameObject("BridgeV008MaterialNameRegression");
        List<Material> sourceMaterials = new List<Material>();
        List<Texture2D> sourceTextures = new List<Texture2D>();
        try
        {
            MeshFilter filter = root.AddComponent<MeshFilter>();
            MeshRenderer renderer = root.AddComponent<MeshRenderer>();
            Mesh mesh = new Mesh();
            mesh.name = "regression mesh";
            mesh.vertices = new[] { Vector3.zero, Vector3.right, Vector3.up };
            mesh.triangles = new[] { 0, 1, 2 };
            filter.sharedMesh = mesh;

            string[] names = { "metal coat", "metal_coat", "metal-coat", "duplicate name", "duplicate name" };
            Shader shader = Shader.Find("Standard");
            if (shader == null) throw new InvalidOperationException("Standard shader is unavailable for material-name regression.");
            for (int index = 0; index < names.Length; index++)
            {
                Texture2D texture = new Texture2D(1, 1, TextureFormat.RGBA32, false);
                texture.name = "texture_name_" + index.ToString(CultureInfo.InvariantCulture);
                texture.SetPixel(0, 0, new Color((index + 1) / 8.0f, 0.5f, 1.0f, 1.0f));
                texture.Apply(false, false);
                sourceTextures.Add(texture);

                Material material = new Material(shader);
                material.name = names[index];
                material.mainTexture = texture;
                sourceMaterials.Add(material);
            }
            renderer.sharedMaterials = sourceMaterials.ToArray();

            CloneStats stats = MaterializeReferencedAssets(root, folder);
            if (stats.Materials != names.Length || stats.Textures != names.Length)
                throw new InvalidOperationException("Material-name regression did not materialize every distinct source reference.");
            AssertMaterialNameRegression(root, folder, names, sourceTextures.Select(item => item.name).ToArray(), "Standard");

            string prefabAsset = folder + "/material-name-regression.prefab";
            GameObject prefab = PrefabUtility.CreatePrefab(prefabAsset, root, ReplacePrefabOptions.ReplaceNameBased);
            if (prefab == null) throw new InvalidOperationException("Material-name regression prefab was not created.");
            AssetDatabase.SaveAssets();
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
            GameObject fresh = AssetDatabase.LoadAssetAtPath<GameObject>(prefabAsset);
            if (fresh == null) throw new InvalidOperationException("Material-name regression prefab cannot be reopened in the create process.");
            string[] assetPaths = AssertMaterialNameRegression(fresh, folder, names, sourceTextures.Select(item => item.name).ToArray(), "Standard");

            MaterialNameRegressionReport report = new MaterialNameRegressionReport();
            report.schema = "kkchara.sb3-p4-unity-prefab-bridge-material-name-regression.v1";
            report.status = "CREATED_AWAITING_INDEPENDENT_UNITY_FRESH_REOPEN";
            report.generatedAssetFolder = folder;
            report.prefabAsset = prefabAsset;
            report.materialNames = names;
            report.materialAssetPaths = assetPaths;
            report.textureNames = sourceTextures.Select(item => item.name).ToArray();
            report.shaderName = "Standard";
            report.materialSlotCount = names.Length;
            report.materialAssetPathsDistinct = assetPaths.Distinct(StringComparer.Ordinal).Count() == names.Length;
            report.rendererReferencesPreserved = true;
            string[] invalidNames = { "bad/name", "bad\\name", "trailing.", "trailing ", "CON" };
            foreach (string invalidName in invalidNames)
            {
                bool rejected = false;
                try { ExactMaterialFileStem(invalidName); }
                catch (InvalidOperationException exception)
                {
                    rejected = exception.Message.Contains("P3/P4 material authority");
                }
                if (!rejected) throw new InvalidOperationException("Invalid material source name did not fail closed: " + invalidName);
            }
            report.invalidMaterialNameCount = invalidNames.Length;
            report.invalidMaterialNamesRejected = true;
            report.packageAllowed = false;
            report.deployAllowed = false;
            if (!report.materialAssetPathsDistinct) throw new InvalidOperationException("Sanitized material-name collisions reused an asset path.");
            Directory.CreateDirectory(Path.GetDirectoryName(reportPath));
            File.WriteAllText(reportPath, JsonUtility.ToJson(report, true) + Environment.NewLine, new UTF8Encoding(false));
            Debug.Log(MaterialRegressionCreatePassMarker + reportPath);
        }
        finally
        {
            Object.DestroyImmediate(root);
            foreach (Material material in sourceMaterials) if (material != null && String.IsNullOrEmpty(AssetDatabase.GetAssetPath(material))) Object.DestroyImmediate(material);
            foreach (Texture2D texture in sourceTextures) if (texture != null && String.IsNullOrEmpty(AssetDatabase.GetAssetPath(texture))) Object.DestroyImmediate(texture);
        }
    }

    public static void AuditMaterialNameRegression()
    {
        string reportPath = FindArgument(MaterialRegressionReportArgument);
        if (!File.Exists(reportPath)) throw new InvalidOperationException("Material-name regression report is missing.");
        MaterialNameRegressionReport report = JsonUtility.FromJson<MaterialNameRegressionReport>(File.ReadAllText(reportPath, Encoding.UTF8));
        if (report == null || report.schema != "kkchara.sb3-p4-unity-prefab-bridge-material-name-regression.v1")
            throw new InvalidOperationException("Material-name regression report schema changed.");
        if (report.packageAllowed || report.deployAllowed || report.materialNames == null || report.textureNames == null || report.materialAssetPaths == null ||
            report.invalidMaterialNameCount != 5 || !report.invalidMaterialNamesRejected)
            throw new InvalidOperationException("Material-name regression report is incomplete.");
        if (report.materialNames.Length != report.materialSlotCount || report.textureNames.Length != report.materialSlotCount || report.materialAssetPaths.Length != report.materialSlotCount)
            throw new InvalidOperationException("Material-name regression report counts changed.");
        if (report.materialAssetPaths.Distinct(StringComparer.Ordinal).Count() != report.materialSlotCount)
            throw new InvalidOperationException("Material-name regression asset paths are not distinct.");
        GameObject prefab = AssetDatabase.LoadAssetAtPath<GameObject>(report.prefabAsset);
        if (prefab == null) throw new InvalidOperationException("Material-name regression prefab cannot be freshly reopened.");
        string[] actualPaths = AssertMaterialNameRegression(prefab, report.generatedAssetFolder, report.materialNames, report.textureNames, report.shaderName);
        if (!actualPaths.SequenceEqual(report.materialAssetPaths, StringComparer.Ordinal))
            throw new InvalidOperationException("Fresh Unity process changed material asset paths or Renderer slot references.");
        report.status = "PASS_INDEPENDENT_UNITY_FRESH_REOPEN_MATERIAL_NAME_IDENTITY";
        report.rendererReferencesPreserved = true;
        File.WriteAllText(reportPath, JsonUtility.ToJson(report, true) + Environment.NewLine, new UTF8Encoding(false));
        Debug.Log(MaterialRegressionAuditPassMarker + reportPath);
    }

    private static string[] AssertMaterialNameRegression(GameObject root, string folder, string[] names, string[] textureNames, string shaderName)
    {
        MeshRenderer renderer = root.GetComponentInChildren<MeshRenderer>(true);
        if (renderer == null) throw new InvalidOperationException("Material-name regression Renderer is missing.");
        Material[] materials = renderer.sharedMaterials;
        if (materials.Length != names.Length) throw new InvalidOperationException("Material-name regression Renderer slot count changed.");
        string[] paths = new string[names.Length];
        for (int index = 0; index < names.Length; index++)
        {
            Material material = materials[index];
            if (material == null || material.name != names[index])
                throw new InvalidOperationException("Material-name identity changed at Renderer slot " + index.ToString(CultureInfo.InvariantCulture) + ".");
            if (material.shader == null || material.shader.name != shaderName)
                throw new InvalidOperationException("Material shader reference changed at Renderer slot " + index.ToString(CultureInfo.InvariantCulture) + ".");
            if (material.mainTexture == null || material.mainTexture.name != textureNames[index])
                throw new InvalidOperationException("Material texture reference changed at Renderer slot " + index.ToString(CultureInfo.InvariantCulture) + ".");
            paths[index] = AssetDatabase.GetAssetPath(material);
            if (String.IsNullOrEmpty(paths[index]) || !paths[index].StartsWith(folder + "/Materials/", StringComparison.Ordinal))
                throw new InvalidOperationException("Material asset path escaped the generated material folder.");
        }
        return paths;
    }

    private static CloneStats MaterializeReferencedAssets(GameObject root, string folder)
    {
        CloneStats stats = new CloneStats();
        string meshFolder = folder + "/Meshes";
        string materialFolder = folder + "/Materials";
        string textureFolder = folder + "/Textures";
        string avatarFolder = folder + "/Avatars";
        string controllerFolder = folder + "/Controllers";
        foreach (string value in new[] { meshFolder, materialFolder, textureFolder, avatarFolder, controllerFolder }) EnsureAssetFolder(value);

        Dictionary<Mesh, Mesh> meshes = new Dictionary<Mesh, Mesh>();
        Dictionary<Texture, Texture> textures = new Dictionary<Texture, Texture>();
        Dictionary<Material, Material> materials = new Dictionary<Material, Material>();
        Dictionary<Avatar, Avatar> avatars = new Dictionary<Avatar, Avatar>();
        Dictionary<RuntimeAnimatorController, RuntimeAnimatorController> controllers = new Dictionary<RuntimeAnimatorController, RuntimeAnimatorController>();
        Dictionary<SkinnedMeshRenderer, Bounds> acceptedLocalBounds = root.GetComponentsInChildren<SkinnedMeshRenderer>(true)
            .ToDictionary(item => item, item => ReadSerializedSkinnedBounds(item));

        int meshIndex = 0;
        Func<Mesh, string, Mesh> cloneMesh = delegate(Mesh source, string ownerPath)
        {
            if (source == null) throw new InvalidOperationException("Renderer has no mesh: " + ownerPath);
            Mesh target;
            if (meshes.TryGetValue(source, out target)) return target;
            string assetFolder = meshFolder + "/" + meshIndex.ToString("D3", CultureInfo.InvariantCulture);
            EnsureAssetFolder(assetFolder);
            // AssetDatabase.CreateFolder can synchronously run Unity's unused-object collector.
            // Create the transient clone only after the final destination folder exists, or the
            // native Mesh can be destroyed while it is held only by this managed local variable.
            target = Object.Instantiate(source);
            target.name = source.name;
            AssetDatabase.CreateAsset(target, assetFolder + "/" + SafeName(source.name) + ".asset");
            target.name = source.name;
            EditorUtility.SetDirty(target);
            meshes.Add(source, target);
            meshIndex++;
            stats.Meshes++;
            return target;
        };
        foreach (SkinnedMeshRenderer renderer in root.GetComponentsInChildren<SkinnedMeshRenderer>(true))
        {
            // Unity recalculates localBounds when sharedMesh is replaced. Preserve the accepted
            // serialized Renderer bounds exactly; this is structure retention, not a scale fix.
            Bounds acceptedBounds = ReadSerializedSkinnedBounds(renderer);
            renderer.sharedMesh = cloneMesh(renderer.sharedMesh, HierarchyPath(root.transform, renderer.transform));
            WriteSerializedSkinnedBounds(renderer, acceptedBounds);
        }
        foreach (MeshRenderer renderer in root.GetComponentsInChildren<MeshRenderer>(true))
        {
            MeshFilter filter = renderer.GetComponent<MeshFilter>();
            if (filter == null) throw new InvalidOperationException("MeshRenderer has no MeshFilter: " + HierarchyPath(root.transform, renderer.transform));
            filter.sharedMesh = cloneMesh(filter.sharedMesh, HierarchyPath(root.transform, renderer.transform));
        }

        int textureIndex = 0;
        Func<Texture, Texture> cloneTexture = delegate(Texture source)
        {
            if (source == null) return null;
            Texture existing;
            if (textures.TryGetValue(source, out existing)) return existing;
            string assetFolder = textureFolder + "/" + textureIndex.ToString("D3", CultureInfo.InvariantCulture);
            EnsureAssetFolder(assetFolder);
            Texture2D target = new Texture2D(1, 1, TextureFormat.RGBA32, false);
            target.SetPixel(0, 0, Color.white);
            target.Apply(false, false);
            target.name = source.name;
            AssetDatabase.CreateAsset(target, assetFolder + "/" + SafeName(source.name) + ".asset");
            target.name = source.name;
            EditorUtility.SetDirty(target);
            textures.Add(source, target);
            textureIndex++;
            stats.Textures++;
            return target;
        };

        int materialIndex = 0;
        foreach (Renderer renderer in root.GetComponentsInChildren<Renderer>(true))
        {
            Material[] slots = renderer.sharedMaterials;
            for (int index = 0; index < slots.Length; index++)
            {
                Material source = slots[index];
                if (source == null) continue;
                Material target;
                if (!materials.TryGetValue(source, out target))
                {
                    string shaderName = source.shader == null ? String.Empty : source.shader.name;
                    Shader shader = Shader.Find("Standard");
                    stats.ShaderFallbacks.Add(String.IsNullOrEmpty(shaderName) ? "<null>" : shaderName);
                    if (shader == null) throw new InvalidOperationException("Neither source shader nor Standard fallback is available.");
                    Texture main = cloneTexture(source.mainTexture);
                    string assetFolder = materialFolder + "/" + materialIndex.ToString("D3", CultureInfo.InvariantCulture);
                    EnsureAssetFolder(assetFolder);
                    target = new Material(shader);
                    target.name = source.name;
                    if (main != null && target.HasProperty("_MainTex")) target.mainTexture = main;
                    // Each source reference owns a deterministic D3 directory, so exact
                    // file stems remain collision-free even when two distinct Materials
                    // share the same source name.  Do not SafeName the file stem: Unity
                    // 5.6 forces a main Material name to the .mat stem on fresh import.
                    string materialAssetPath = assetFolder + "/" + ExactMaterialFileStem(source.name) + ".mat";
                    AssetDatabase.CreateAsset(target, materialAssetPath);
                    target.name = source.name;
                    EditorUtility.SetDirty(target);
                    AssetDatabase.SaveAssets();
                    AssetDatabase.ImportAsset(materialAssetPath, ImportAssetOptions.ForceSynchronousImport);
                    target = AssetDatabase.LoadAssetAtPath<Material>(materialAssetPath);
                    if (target == null || target.name != source.name)
                        throw new InvalidOperationException("Material asset name did not preserve the accepted source identity: " + source.name);
                    if (target.shader != shader || (main != null && target.mainTexture != main))
                        throw new InvalidOperationException("Material asset creation changed Shader or texture references: " + source.name);
                    materials.Add(source, target);
                    materialIndex++;
                    stats.Materials++;
                }
                slots[index] = target;
            }
            renderer.sharedMaterials = slots;
        }

        int avatarIndex = 0;
        int controllerIndex = 0;
        foreach (Animator animator in root.GetComponentsInChildren<Animator>(true))
        {
            if (animator.avatar != null)
            {
                Avatar target;
                if (!avatars.TryGetValue(animator.avatar, out target))
                {
                    string assetFolder = avatarFolder + "/" + avatarIndex.ToString("D3", CultureInfo.InvariantCulture);
                    EnsureAssetFolder(assetFolder);
                    target = Object.Instantiate(animator.avatar);
                    target.name = animator.avatar.name;
                    AssetDatabase.CreateAsset(target, assetFolder + "/" + SafeName(target.name) + ".asset");
                    target.name = animator.avatar.name;
                    EditorUtility.SetDirty(target);
                    avatars.Add(animator.avatar, target);
                    avatarIndex++;
                    stats.Avatars++;
                }
                animator.avatar = target;
            }
            if (animator.runtimeAnimatorController != null)
            {
                RuntimeAnimatorController target;
                if (!controllers.TryGetValue(animator.runtimeAnimatorController, out target))
                {
                    string assetFolder = controllerFolder + "/" + controllerIndex.ToString("D3", CultureInfo.InvariantCulture);
                    EnsureAssetFolder(assetFolder);
                    target = Object.Instantiate(animator.runtimeAnimatorController);
                    target.name = animator.runtimeAnimatorController.name;
                    AssetDatabase.CreateAsset(target, assetFolder + "/" + SafeName(target.name) + ".controller");
                    target.name = animator.runtimeAnimatorController.name;
                    EditorUtility.SetDirty(target);
                    controllers.Add(animator.runtimeAnimatorController, target);
                    controllerIndex++;
                    stats.Controllers++;
                }
                animator.runtimeAnimatorController = target;
            }
        }
        AssetDatabase.SaveAssets();
        // AssetDatabase may reimport a newly created Mesh and trigger another automatic bounds
        // refresh after sharedMesh assignment. Restore the accepted serialized values once more
        // after that refresh, before payload comparison and prefab serialization.
        foreach (KeyValuePair<SkinnedMeshRenderer, Bounds> pair in acceptedLocalBounds)
        {
            WriteSerializedSkinnedBounds(pair.Key, pair.Value);
            EditorUtility.SetDirty(pair.Key);
        }
        return stats;
    }

    private static string ExactMaterialFileStem(string sourceName)
    {
        if (String.IsNullOrEmpty(sourceName) || sourceName == "." || sourceName == ".." ||
            sourceName.EndsWith(".", StringComparison.Ordinal) || sourceName.EndsWith(" ", StringComparison.Ordinal) ||
            sourceName.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
            throw new InvalidOperationException("Material source name cannot be represented as an exact Unity 5.6 asset stem; rename it in the P3/P4 material authority: " + sourceName);
        string upper = sourceName.ToUpperInvariant();
        string[] reserved = { "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9", "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9" };
        if (reserved.Contains(upper))
            throw new InvalidOperationException("Material source name is a reserved Windows asset stem; rename it in the P3/P4 material authority: " + sourceName);
        return sourceName;
    }

    private static void ValidateMaterialAssetNames(GameObject root)
    {
        HashSet<Material> seen = new HashSet<Material>();
        foreach (Renderer renderer in root.GetComponentsInChildren<Renderer>(true))
        {
            foreach (Material material in renderer.sharedMaterials)
            {
                if (material == null || !seen.Add(material)) continue;
                ExactMaterialFileStem(material.name);
            }
        }
    }

    private static bool IsP5PlaceholderComponent(Component component)
    {
        if (component == null) return false;
        string name = component.GetType().Name;
        return name == "BoneImplantProcess" || name == "DynamicBone";
    }

    private static P5PlaceholderInventory CaptureAndValidateP5PlaceholderInventory(GameObject root)
    {
        P5PlaceholderInventory inventory = new P5PlaceholderInventory();
        foreach (Component component in root.GetComponentsInChildren<Component>(true).Where(IsP5PlaceholderComponent))
        {
            if (component.transform != root.transform)
                throw new InvalidOperationException("Bridge may strip P5 placeholders only when they are owned by the expected root: " + component.GetType().Name);
            Behaviour behaviour = component as Behaviour;
            if (behaviour == null || !behaviour.enabled)
                throw new InvalidOperationException("P5 placeholder must retain the enabled default signature: " + component.GetType().Name);
            if (component.GetType().Name == "BoneImplantProcess")
            {
                ValidateDefaultBoneImplantPlaceholder(component);
                inventory.BoneImplantProcess++;
            }
            else
            {
                ValidateDefaultDynamicBonePlaceholder(component);
                inventory.DynamicBone++;
            }
        }
        return inventory;
    }

    private static void ValidateDefaultBoneImplantPlaceholder(Component component)
    {
        string[] names = component.GetType().GetFields(BindingFlags.Instance | BindingFlags.Public)
            .Select(item => item.Name).OrderBy(item => item, StringComparer.Ordinal).ToArray();
        string[] expectedNames = { "trfDst", "trfSrc" };
        if (!names.SequenceEqual(expectedNames, StringComparer.Ordinal))
            throw new InvalidOperationException("BoneImplantProcess public ABI differs from the strict donor placeholder signature: actual=[" +
                String.Join(",", names) + "] expected=[" + String.Join(",", expectedNames) + "].");
        object source = PublicField(component, "trfSrc").GetValue(component);
        object destination = PublicField(component, "trfDst").GetValue(component);
        if (!IsUnityNull(source) || !IsUnityNull(destination))
            throw new InvalidOperationException("BoneImplantProcess is not a null/default donor placeholder: trfSrc=" +
                (source == null ? "<null>" : source.ToString()) + " trfDst=" + (destination == null ? "<null>" : destination.ToString()) + ".");
    }

    private static void ValidateDefaultDynamicBonePlaceholder(Component component)
    {
        string[] expectedNames = {
            "m_Colliders", "m_Damping", "m_DampingDistrib", "m_DistanceToObject", "m_DistantDisable", "m_Elasticity",
            "m_ElasticityDistrib", "m_EndLength", "m_EndOffset", "m_Exclusions", "m_Force", "m_FreezeAxis", "m_Gravity",
            "m_Inert", "m_InertDistrib", "m_Radius", "m_RadiusDistrib", "m_ReferenceObject", "m_Root", "m_Stiffness",
            "m_StiffnessDistrib", "m_UpdateRate", "m_notRolls"
        };
        string[] actualNames = component.GetType().GetFields(BindingFlags.Instance | BindingFlags.Public)
            .Select(item => item.Name).OrderBy(item => item, StringComparer.Ordinal).ToArray();
        if (!actualNames.SequenceEqual(expectedNames, StringComparer.Ordinal))
            throw new InvalidOperationException("DynamicBone public ABI differs from the supported empty/default placeholder signature.");
        object rootValue = PublicField(component, "m_Root").GetValue(component);
        object referenceValue = PublicField(component, "m_ReferenceObject").GetValue(component);
        object colliderValue = PublicField(component, "m_Colliders").GetValue(component);
        object exclusionValue = PublicField(component, "m_Exclusions").GetValue(component);
        object notRollValue = PublicField(component, "m_notRolls").GetValue(component);
        if (!IsUnityNull(rootValue) || !IsUnityNull(referenceValue) || !EmptyEnumerable(colliderValue) ||
            !EmptyEnumerable(exclusionValue) || !EmptyEnumerable(notRollValue))
            throw new InvalidOperationException("DynamicBone placeholder contains a runtime object/list reference: rootNull=" +
                (IsUnityNull(rootValue) ? "1" : "0") + " referenceNull=" + (IsUnityNull(referenceValue) ? "1" : "0") +
                " collidersEmpty=" + (EmptyEnumerable(colliderValue) ? "1" : "0") + " exclusionsEmpty=" +
                (EmptyEnumerable(exclusionValue) ? "1" : "0") + " notRollsEmpty=" + (EmptyEnumerable(notRollValue) ? "1" : "0") + ".");
    }

    private static FieldInfo PublicField(Component component, string name)
    {
        FieldInfo field = component.GetType().GetField(name, BindingFlags.Instance | BindingFlags.Public);
        if (field == null) throw new InvalidOperationException(component.GetType().Name + "." + name + " is missing.");
        return field;
    }

    private static bool IsUnityNull(object value)
    {
        if (value == null) return true;
        Object unityObject = value as Object;
        return !ReferenceEquals(unityObject, null) && unityObject == null;
    }

    private static bool EmptyEnumerable(object value)
    {
        if (value == null) return true;
        IEnumerable enumerable = value as IEnumerable;
        if (enumerable == null) return false;
        IEnumerator iterator = enumerable.GetEnumerator();
        while (iterator.MoveNext())
            if (!IsUnityNull(iterator.Current)) return false;
        return true;
    }

    private static P5PlaceholderInventory StripP5PlaceholderComponents(GameObject root)
    {
        P5PlaceholderInventory before = CaptureAndValidateP5PlaceholderInventory(root);
        Component[] components = root.GetComponentsInChildren<Component>(true).Where(IsP5PlaceholderComponent).ToArray();
        foreach (Component component in components) Object.DestroyImmediate(component);
        AssertP5PlaceholderComponentsAbsent(root, "Bridge working copy strip result");
        return before;
    }

    private static void AssertSameP5PlaceholderInventory(P5PlaceholderInventory source, P5PlaceholderInventory stripped)
    {
        if (source.BoneImplantProcess != stripped.BoneImplantProcess || source.DynamicBone != stripped.DynamicBone)
            throw new InvalidOperationException("P5 placeholder stripping did not exactly cover the validated source inventory.");
    }

    private static int AssertP5PlaceholderComponentsAbsent(GameObject root, string stage)
    {
        int residual = root.GetComponentsInChildren<Component>(true).Count(IsP5PlaceholderComponent);
        if (residual != 0) throw new InvalidOperationException(stage + " retained BoneImplantProcess/DynamicBone placeholders.");
        return residual;
    }

    private static string ComponentPublicPayloadFingerprint(GameObject root, string typeName)
    {
        StringBuilder text = new StringBuilder();
        foreach (MonoBehaviour component in root.GetComponentsInChildren<MonoBehaviour>(true)
            .Where(item => item != null && item.GetType().Name == typeName)
            .OrderBy(item => HierarchyPath(root.transform, item.transform), StringComparer.Ordinal))
            text.Append(HierarchyPath(root.transform, component.transform)).Append('|').Append(component.enabled ? "1" : "0").Append('|')
                .Append(PublicFieldIdentity(root, component)).AppendLine();
        return Sha256Text(text.ToString());
    }

    private static void RehydrateChaComponents(GameObject root)
    {
        MonoBehaviour[] sources = root.GetComponentsInChildren<MonoBehaviour>(true)
            .Where(item => item != null && item.GetType().Name.StartsWith("Cha", StringComparison.Ordinal)).ToArray();
        foreach (MonoBehaviour source in sources)
        {
            Type type = source.GetType();
            bool enabled = source.enabled;
            string expected = PublicFieldIdentity(root, source);
            Dictionary<FieldInfo, object> values = new Dictionary<FieldInfo, object>();
            foreach (FieldInfo field in type.GetFields(BindingFlags.Instance | BindingFlags.Public))
                if (!field.IsInitOnly) values.Add(field, field.GetValue(source));
            GameObject owner = source.gameObject;
            Object.DestroyImmediate(source);
            MonoBehaviour target = owner.AddComponent(type) as MonoBehaviour;
            if (target == null) throw new InvalidOperationException("Failed to rehydrate local MonoScript instance for " + type.FullName + ".");
            target.enabled = enabled;
            foreach (KeyValuePair<FieldInfo, object> value in values) value.Key.SetValue(target, value.Value);
            EditorUtility.SetDirty(target);
            string actual = PublicFieldIdentity(root, target);
            if (actual != expected) throw new InvalidOperationException("Cha component rehydration changed fields for " + type.FullName + ": expected=[" + expected + "] actual=[" + actual + "]");
        }
    }

    private static List<ChaSnapshot> CaptureChaComponents(GameObject root)
    {
        List<ChaSnapshot> result = new List<ChaSnapshot>();
        foreach (MonoBehaviour component in root.GetComponentsInChildren<MonoBehaviour>(true)
            .Where(item => item != null && item.GetType().Name.StartsWith("Cha", StringComparison.Ordinal)))
        {
            Dictionary<FieldInfo, object> values = new Dictionary<FieldInfo, object>();
            foreach (FieldInfo field in component.GetType().GetFields(BindingFlags.Instance | BindingFlags.Public))
                if (!field.IsInitOnly) values.Add(field, SnapshotValue(field.GetValue(component)));
            result.Add(new ChaSnapshot {
                Component = component,
                Values = values,
                Identity = PublicFieldIdentity(root, component),
                OwnerPath = HierarchyPath(root.transform, component.transform),
                TypeName = component.GetType().FullName,
                Enabled = component.enabled,
            });
        }
        return result;
    }

    private static object SnapshotValue(object value)
    {
        if (value == null) return null;
        Array array = value as Array;
        if (array != null)
        {
            Type elementType = value.GetType().GetElementType();
            Array copy = Array.CreateInstance(elementType, array.Length);
            for (int index = 0; index < array.Length; index++) copy.SetValue(array.GetValue(index), index);
            return copy;
        }
        return value;
    }

    private static void RestoreChaComponents(GameObject root, List<ChaSnapshot> snapshots)
    {
        foreach (ChaSnapshot snapshot in snapshots)
        {
            if (snapshot.Component == null) throw new InvalidOperationException("A Cha component was destroyed during asset materialization.");
            foreach (KeyValuePair<FieldInfo, object> value in snapshot.Values) value.Key.SetValue(snapshot.Component, value.Value);
            EditorUtility.SetDirty(snapshot.Component);
            string actual = PublicFieldIdentity(root, snapshot.Component);
            if (actual != snapshot.Identity) throw new InvalidOperationException("Cha field restoration changed payload: expected=[" + snapshot.Identity + "] actual=[" + actual + "]");
        }
    }

    private static void ApplyChaSnapshots(GameObject sourceRoot, GameObject targetRoot, List<ChaSnapshot> snapshots)
    {
        foreach (ChaSnapshot snapshot in snapshots)
        {
            Transform owner = ResolvePath(targetRoot.transform, snapshot.OwnerPath);
            MonoBehaviour target = owner.GetComponents<MonoBehaviour>()
                .SingleOrDefault(value => value != null && value.GetType().FullName == snapshot.TypeName);
            if (target == null) throw new InvalidOperationException("Cha component is missing at " + snapshot.OwnerPath + ": " + snapshot.TypeName);
            target.enabled = false;
            foreach (KeyValuePair<FieldInfo, object> pair in snapshot.Values)
            {
                FieldInfo field = target.GetType().GetField(pair.Key.Name, BindingFlags.Instance | BindingFlags.Public);
                if (field == null || field.IsInitOnly)
                    throw new InvalidOperationException("Cha field is missing after rehydration: " + snapshot.TypeName + "." + pair.Key.Name);
                field.SetValue(target, RemapValue(sourceRoot.transform, targetRoot.transform, pair.Value));
            }
            target.enabled = snapshot.Enabled;
            // Some game components normalize defaults from OnEnable. Reapply the accepted P4
            // fields after enabling so the serialized prefab receives the authoritative values.
            foreach (KeyValuePair<FieldInfo, object> pair in snapshot.Values)
            {
                FieldInfo field = target.GetType().GetField(pair.Key.Name, BindingFlags.Instance | BindingFlags.Public);
                field.SetValue(target, RemapValue(sourceRoot.transform, targetRoot.transform, pair.Value));
            }
            EditorUtility.SetDirty(target);
        }
    }

    // Unity 5.6's public localBounds getter can return different dynamically
    // evaluated boxes for an AssetBundle asset and its otherwise identical
    // instance when updateWhenOffscreen is enabled. The bridge preserves the
    // serialized root-local AABB; geometry, bindposes, transforms and weights
    // are still checked independently and without changing the runtime flag.
    public static Bounds ReadSerializedSkinnedBounds(SkinnedMeshRenderer renderer)
    {
        SerializedObject serialized = new SerializedObject(renderer);
        serialized.Update();
        SerializedProperty property = serialized.FindProperty("m_AABB");
        if (property == null) throw new InvalidOperationException("Serialized SkinnedMeshRenderer m_AABB is missing.");
        Bounds value = property.boundsValue;
        ValidateFiniteBounds(value, "Serialized root-local m_AABB " + renderer.name);
        return value;
    }

    public static void WriteSerializedSkinnedBounds(SkinnedMeshRenderer renderer, Bounds value)
    {
        ValidateFiniteBounds(value, "Serialized root-local m_AABB " + renderer.name);
        SerializedObject serialized = new SerializedObject(renderer);
        serialized.Update();
        SerializedProperty property = serialized.FindProperty("m_AABB");
        if (property == null) throw new InvalidOperationException("Serialized SkinnedMeshRenderer m_AABB is missing.");
        property.boundsValue = value;
        serialized.ApplyModifiedPropertiesWithoutUndo();
    }

    private static Dictionary<string, Bounds> CaptureSkinnedRendererBoundsBeforeMeshRead(GameObject sourceRoot)
    {
        Dictionary<string, Bounds> result = new Dictionary<string, Bounds>(StringComparer.Ordinal);
        foreach (SkinnedMeshRenderer source in sourceRoot.GetComponentsInChildren<SkinnedMeshRenderer>(true))
        {
            string path = HierarchyPath(sourceRoot.transform, source.transform);
            if (result.ContainsKey(path))
                throw new InvalidOperationException("Duplicate SkinnedMeshRenderer path while capturing accepted localBounds: " + path);
            result.Add(path, ReadSerializedSkinnedBounds(source));
        }
        return result;
    }

    private static Dictionary<string, Bounds> CaptureRendererMeshBoundsBeforeExactMeshRead(GameObject root)
    {
        Dictionary<string, Bounds> result = new Dictionary<string, Bounds>(StringComparer.Ordinal);
        Dictionary<Mesh, int> aliases = new Dictionary<Mesh, int>();
        foreach (Renderer renderer in root.GetComponentsInChildren<Renderer>(true)
            .OrderBy(item => HierarchyPath(root.transform, item.transform), StringComparer.Ordinal))
        {
            Mesh mesh = RendererMesh(renderer);
            if (mesh == null)
                throw new InvalidOperationException("Renderer mesh cannot be resolved while capturing Mesh.bounds: " + HierarchyPath(root.transform, renderer.transform));
            int alias;
            if (aliases.TryGetValue(mesh, out alias)) continue;
            alias = aliases.Count;
            aliases.Add(mesh, alias);
            string key = alias.ToString(CultureInfo.InvariantCulture) + "|" + mesh.name;
            result.Add(key, mesh.bounds);
        }
        return result;
    }

    private static double AssertBoundsWithinTolerance(Dictionary<string, Bounds> acceptedBounds,
        Dictionary<string, Bounds> actualBounds, string stage, out string worstField)
    {
        return AssertBoundsWithinToleranceCore(acceptedBounds, actualBounds, stage,
            DerivedBoundsAbsoluteTolerance, "0.001", out worstField);
    }

    private static double AssertMeshBoundsWithinTolerance(Dictionary<string, Bounds> acceptedBounds,
        Dictionary<string, Bounds> actualBounds, string stage, out string worstField)
    {
        return AssertBoundsWithinToleranceCore(acceptedBounds, actualBounds, stage,
            MeshBoundsAbsoluteTolerance, "0.000001", out worstField);
    }

    private static double AssertBoundsWithinToleranceCore(Dictionary<string, Bounds> acceptedBounds,
        Dictionary<string, Bounds> actualBounds, string stage, double absoluteTolerance,
        string toleranceText, out string worstField)
    {
        if (acceptedBounds.Count != actualBounds.Count)
            throw new InvalidOperationException(stage + " changed bounds path/alias count: expected=" +
                acceptedBounds.Count.ToString(CultureInfo.InvariantCulture) + " actual=" + actualBounds.Count.ToString(CultureInfo.InvariantCulture));
        if (acceptedBounds.Count == 0)
        {
            worstField = stage + ":<none>";
            return 0.0d;
        }
        double maxDelta = -1.0d;
        worstField = String.Empty;
        foreach (KeyValuePair<string, Bounds> pair in acceptedBounds.OrderBy(item => item.Key, StringComparer.Ordinal))
        {
            Bounds actual;
            if (!actualBounds.TryGetValue(pair.Key, out actual))
                throw new InvalidOperationException(stage + " is missing bounds path/alias: " + pair.Key);
            ValidateFiniteBounds(pair.Value, stage + " expected " + pair.Key);
            ValidateFiniteBounds(actual, stage + " actual " + pair.Key);
            AccumulateBoundsDelta(pair.Value.center.x, actual.center.x, stage, pair.Key + ".center.x", absoluteTolerance, toleranceText, ref maxDelta, ref worstField);
            AccumulateBoundsDelta(pair.Value.center.y, actual.center.y, stage, pair.Key + ".center.y", absoluteTolerance, toleranceText, ref maxDelta, ref worstField);
            AccumulateBoundsDelta(pair.Value.center.z, actual.center.z, stage, pair.Key + ".center.z", absoluteTolerance, toleranceText, ref maxDelta, ref worstField);
            AccumulateBoundsDelta(pair.Value.extents.x, actual.extents.x, stage, pair.Key + ".extents.x", absoluteTolerance, toleranceText, ref maxDelta, ref worstField);
            AccumulateBoundsDelta(pair.Value.extents.y, actual.extents.y, stage, pair.Key + ".extents.y", absoluteTolerance, toleranceText, ref maxDelta, ref worstField);
            AccumulateBoundsDelta(pair.Value.extents.z, actual.extents.z, stage, pair.Key + ".extents.z", absoluteTolerance, toleranceText, ref maxDelta, ref worstField);
        }
        foreach (string key in actualBounds.Keys)
            if (!acceptedBounds.ContainsKey(key))
                throw new InvalidOperationException(stage + " contains an extra bounds path/alias: " + key);
        return Math.Max(0.0d, maxDelta);
    }

    private static void ValidateFiniteBounds(Bounds value, string label)
    {
        float[] components = { value.center.x, value.center.y, value.center.z, value.extents.x, value.extents.y, value.extents.z };
        if (components.Any(item => Single.IsNaN(item) || Single.IsInfinity(item)))
            throw new InvalidOperationException(label + " contains NaN or Infinity.");
        if (value.extents.x < 0.0f || value.extents.y < 0.0f || value.extents.z < 0.0f)
            throw new InvalidOperationException(label + " contains a negative Bounds extent.");
    }

    private static void AccumulateBoundsDelta(float expected, float actual, string stage, string field,
        double absoluteTolerance, string toleranceText, ref double maxDelta, ref string worstField)
    {
        double delta = Math.Abs((double)expected - (double)actual);
        if (Double.IsNaN(delta) || Double.IsInfinity(delta))
            throw new InvalidOperationException(stage + " produced a non-finite bounds delta at " + field + ".");
        if (delta > absoluteTolerance)
            throw new InvalidOperationException(stage + " exceeded the fixed absolute " + toleranceText + " bounds tolerance at " + field +
                ": delta=" + delta.ToString("R", CultureInfo.InvariantCulture));
        if (delta > maxDelta)
        {
            maxDelta = delta;
            worstField = stage + ":" + field;
        }
    }

    private static double MaxOf(params double[] values)
    {
        if (values == null || values.Length == 0) throw new InvalidOperationException("Cannot compute an empty bounds-delta maximum.");
        return values.Max();
    }

    private static string WorstFieldOf(double[] deltas, string[] fields)
    {
        if (deltas == null || fields == null || deltas.Length == 0 || deltas.Length != fields.Length)
            throw new InvalidOperationException("Bounds worst-field inputs are invalid.");
        int index = 0;
        for (int current = 1; current < deltas.Length; current++) if (deltas[current] > deltas[index]) index = current;
        return fields[index];
    }

    private static void ApplyAcceptedSkinnedRendererBounds(Dictionary<string, Bounds> acceptedBounds, GameObject targetRoot)
    {
        foreach (KeyValuePair<string, Bounds> pair in acceptedBounds)
        {
            string path = pair.Key;
            SkinnedMeshRenderer target = ResolvePath(targetRoot.transform, path).GetComponent<SkinnedMeshRenderer>();
            if (target == null) throw new InvalidOperationException("SkinnedMeshRenderer path is missing while restoring accepted localBounds: " + path);
            WriteSerializedSkinnedBounds(target, pair.Value);
            EditorUtility.SetDirty(target);
        }
    }

    private static object RemapValue(Transform sourceRoot, Transform targetRoot, object value)
    {
        if (value == null) return null;
        GameObject gameObject = value as GameObject;
        if (gameObject != null) return ResolvePath(targetRoot, HierarchyPath(sourceRoot, gameObject.transform)).gameObject;
        Transform transform = value as Transform;
        if (transform != null) return ResolvePath(targetRoot, HierarchyPath(sourceRoot, transform));
        Component component = value as Component;
        if (component != null)
        {
            Transform targetOwner = ResolvePath(targetRoot, HierarchyPath(sourceRoot, component.transform));
            Component mapped = targetOwner.GetComponents<Component>()
                .SingleOrDefault(item => item != null && item.GetType() == component.GetType());
            if (mapped == null) throw new InvalidOperationException("Cannot remap Cha component reference: " + component.GetType().FullName);
            return mapped;
        }
        Array array = value as Array;
        if (array != null)
        {
            Type elementType = value.GetType().GetElementType();
            Array mapped = Array.CreateInstance(elementType, array.Length);
            for (int index = 0; index < array.Length; index++)
                mapped.SetValue(RemapValue(sourceRoot, targetRoot, array.GetValue(index)), index);
            return mapped;
        }
        return value;
    }

    private static Transform ResolvePath(Transform root, string path)
    {
        if (path == ".") return root;
        Transform current = root;
        foreach (string part in path.Split('/'))
        {
            current = current.Find(part);
            if (current == null) throw new InvalidOperationException("Hierarchy path cannot be resolved: " + path);
        }
        return current;
    }

    private static void ValidateInventory(GameObject root, Job job)
    {
        if (root == null || root.name != job.expectedRootName) throw new InvalidOperationException("Root name changed.");
        int renderers = root.GetComponentsInChildren<Renderer>(true).Length;
        int animators = root.GetComponentsInChildren<Animator>(true).Length;
        int clothes = CountTypeByName(root, "ChaClothesComponent");
        int accessories = CountTypeByName(root, "ChaAccessoryComponent");
        int hairs = CountTypeByName(root, "ChaCustomHairComponent");
        if (renderers != job.expectedRendererCount || animators != job.expectedAnimatorCount || clothes != job.expectedChaClothesCount ||
            accessories != job.expectedChaAccessoryCount || hairs != job.expectedChaCustomHairCount)
            throw new InvalidOperationException(String.Format(CultureInfo.InvariantCulture,
                "P4 inventory does not match the bridge job: renderers={0}/{1}, animators={2}/{3}, clothes={4}/{5}, accessories={6}/{7}, hairs={8}/{9}.",
                renderers, job.expectedRendererCount, animators, job.expectedAnimatorCount, clothes, job.expectedChaClothesCount,
                accessories, job.expectedChaAccessoryCount, hairs, job.expectedChaCustomHairCount));
        foreach (SkinnedMeshRenderer renderer in root.GetComponentsInChildren<SkinnedMeshRenderer>(true))
        {
            if (renderer.sharedMesh == null || renderer.rootBone == null || renderer.bones == null || renderer.bones.Any(item => item == null))
                throw new InvalidOperationException("Renderer contains a missing mesh/rootBone/bone reference: " + HierarchyPath(root.transform, renderer.transform));
            if (!renderer.sharedMesh.isReadable) throw new InvalidOperationException("Bridge requires readable accepted P4 meshes for exact payload audit: " + renderer.sharedMesh.name);
            ValidateRendererMaterialSlots(root, renderer, renderer.sharedMesh);
        }
        foreach (MeshRenderer renderer in root.GetComponentsInChildren<MeshRenderer>(true))
        {
            MeshFilter filter = renderer.GetComponent<MeshFilter>();
            if (filter == null || filter.sharedMesh == null)
                throw new InvalidOperationException("MeshRenderer contains a missing MeshFilter/mesh: " + HierarchyPath(root.transform, renderer.transform));
            if (!filter.sharedMesh.isReadable)
                throw new InvalidOperationException("Bridge requires readable accepted P4 meshes for exact payload audit: " + filter.sharedMesh.name);
            ValidateRendererMaterialSlots(root, renderer, filter.sharedMesh);
        }
        foreach (MonoBehaviour item in root.GetComponentsInChildren<MonoBehaviour>(true))
            if (item == null) throw new InvalidOperationException("P4 root contains an unresolved MonoBehaviour script.");
        int normal01 = CountRendererArrayField(root, "ChaClothesComponent", "rendNormal01");
        int normal02 = CountRendererArrayField(root, "ChaClothesComponent", "rendNormal02");
        if (normal01 != job.expectedRendNormal01Count || normal02 != job.expectedRendNormal02Count)
            throw new InvalidOperationException(String.Format(CultureInfo.InvariantCulture,
                "ChaClothes lifecycle Renderer counts changed: rendNormal01={0}/{1}, rendNormal02={2}/{3}.",
                normal01, job.expectedRendNormal01Count, normal02, job.expectedRendNormal02Count));
    }

    private static void ValidateRendererMaterialSlots(GameObject root, Renderer renderer, Mesh mesh)
    {
        Material[] materials = renderer.sharedMaterials;
        if (materials == null || materials.Length != mesh.subMeshCount || materials.Any(item => item == null))
            throw new InvalidOperationException("Renderer material slots must exactly match non-null mesh submeshes: " + HierarchyPath(root.transform, renderer.transform));
    }

    private static int CountRendererArrayField(GameObject root, string typeName, string fieldName)
    {
        int count = 0;
        foreach (MonoBehaviour item in root.GetComponentsInChildren<MonoBehaviour>(true)
            .Where(value => value != null && value.GetType().Name == typeName))
        {
            FieldInfo field = item.GetType().GetField(fieldName, BindingFlags.Instance | BindingFlags.Public);
            if (field == null) throw new InvalidOperationException(typeName + "." + fieldName + " is missing.");
            IEnumerable values = field.GetValue(item) as IEnumerable;
            if (values == null) throw new InvalidOperationException(typeName + "." + fieldName + " is null.");
            foreach (object value in values)
            {
                Renderer renderer = value as Renderer;
                if (renderer == null) throw new InvalidOperationException(typeName + "." + fieldName + " contains an unresolved Renderer.");
                if (!renderer.transform.IsChildOf(root.transform))
                    throw new InvalidOperationException(typeName + "." + fieldName + " points outside the bridge root.");
                count++;
            }
        }
        return count;
    }

    private static int CountTypeByName(GameObject root, string name)
    {
        return root.GetComponentsInChildren<MonoBehaviour>(true).Count(item => item != null && item.GetType().Name == name);
    }

    private static string CanonicalRotationValue(GameObject root, Transform actual, GameObject canonicalRoot)
    {
        if (canonicalRoot == null) return QuaternionValue(actual.localRotation);
        string path = HierarchyPath(root.transform, actual);
        Transform expected = ResolvePath(canonicalRoot.transform, path);
        Quaternion a = actual.localRotation, e = expected.localRotation;
        double delta = KKCharaQuaternionRoundtripR044.Validate(
            new float[] { e.x, e.y, e.z, e.w }, new float[] { a.x, a.y, a.z, a.w });
        if (QuaternionValue(a) != QuaternionValue(e))
            Debug.Log("PASS_QUATERNION_SERIALIZATION_ROUNDTRIP_R044 path=" + path + " maxComponentDelta=" + delta.ToString("R", CultureInfo.InvariantCulture));
        return QuaternionValue(e);
    }

    private static string TransformPayloadFingerprint(GameObject root, GameObject canonicalRoot = null)
    {
        StringBuilder text = new StringBuilder();
        foreach (Transform transform in root.GetComponentsInChildren<Transform>(true).OrderBy(item => HierarchyPath(root.transform, item), StringComparer.Ordinal))
            text.Append(HierarchyPath(root.transform, transform)).Append('|').Append(transform.gameObject.activeSelf ? "1" : "0").Append('|')
                .Append(transform.gameObject.layer).Append('|').Append(transform.gameObject.tag).Append('|')
                .Append(Vector(transform.localPosition)).Append('|').Append(CanonicalRotationValue(root, transform, canonicalRoot)).Append('|')
                .Append(Vector(transform.localScale)).AppendLine();
        return Sha256Text(text.ToString());
    }

    private static string P4PayloadText(GameObject root, Dictionary<string, Bounds> observedSkinnedRendererBounds,
        Dictionary<string, Bounds> canonicalSkinnedRendererBounds, string boundsStage,
        out double boundsMaxAbsDelta, out string boundsWorstField, GameObject canonicalRoot = null)
    {
        boundsMaxAbsDelta = AssertBoundsWithinTolerance(canonicalSkinnedRendererBounds, observedSkinnedRendererBounds,
            boundsStage, out boundsWorstField);
        StringBuilder text = new StringBuilder();
        Dictionary<Material, int> materialAliases = new Dictionary<Material, int>();
        foreach (Transform transform in root.GetComponentsInChildren<Transform>(true).OrderBy(item => HierarchyPath(root.transform, item), StringComparer.Ordinal))
            text.Append("T|").Append(HierarchyPath(root.transform, transform)).Append('|').Append(transform.gameObject.activeSelf ? "1" : "0").Append('|')
                .Append(transform.gameObject.layer).Append('|').Append(transform.gameObject.tag).Append('|').Append(Vector(transform.localPosition)).Append('|')
                .Append(CanonicalRotationValue(root, transform, canonicalRoot)).Append('|').Append(Vector(transform.localScale)).AppendLine();
        foreach (Component component in root.GetComponentsInChildren<Component>(true)
            .Where(item => !(item is Transform) && !IsP5PlaceholderComponent(item))
            .OrderBy(item => HierarchyPath(root.transform, item.transform), StringComparer.Ordinal)
            .ThenBy(item => item.GetType().FullName, StringComparer.Ordinal))
        {
            Behaviour behaviour = component as Behaviour;
            text.Append("C|").Append(HierarchyPath(root.transform, component.transform)).Append('|').Append(component.GetType().FullName).Append('|')
                .Append(behaviour == null ? "NA" : (behaviour.enabled ? "1" : "0")).AppendLine();
        }
        foreach (Renderer renderer in root.GetComponentsInChildren<Renderer>(true).OrderBy(item => HierarchyPath(root.transform, item.transform), StringComparer.Ordinal))
        {
            text.Append("R|").Append(HierarchyPath(root.transform, renderer.transform)).Append('|').Append(renderer.GetType().FullName).Append('|')
                .Append(renderer.enabled ? "1" : "0").Append('|').Append(renderer.receiveShadows ? "1" : "0").Append('|')
                .Append((int)renderer.shadowCastingMode).Append('|').Append(renderer.sortingLayerID).Append('|').Append(renderer.sortingOrder).Append('|')
                .Append(String.Join(",", renderer.sharedMaterials.Select(item => MaterialIdentityWithAlias(item, materialAliases)).ToArray()));
            SkinnedMeshRenderer skinned = renderer as SkinnedMeshRenderer;
            if (skinned != null)
            {
                string rendererPath = HierarchyPath(root.transform, skinned.transform);
                Bounds rendererBounds;
                if (!canonicalSkinnedRendererBounds.TryGetValue(rendererPath, out rendererBounds))
                    throw new InvalidOperationException("Canonical localBounds snapshot is missing SkinnedMeshRenderer path: " + rendererPath);
                text.Append('|').Append(skinned.sharedMesh.name).Append('|').Append(skinned.sharedMesh.vertexCount).Append('|')
                    .Append(skinned.sharedMesh.subMeshCount).Append('|').Append(skinned.sharedMesh.bindposes.Length).Append('|')
                    .Append(HierarchyPath(root.transform, skinned.rootBone)).Append('|')
                    .Append(String.Join(",", skinned.bones.Select(item => HierarchyPath(root.transform, item)).ToArray())).Append('|')
                    .Append(BoundsVector(rendererBounds.center)).Append('|').Append(BoundsVector(rendererBounds.extents)).Append('|')
                    .Append(skinned.updateWhenOffscreen ? "1" : "0");
            }
            MeshRenderer meshRenderer = renderer as MeshRenderer;
            if (meshRenderer != null)
            {
                MeshFilter filter = meshRenderer.GetComponent<MeshFilter>();
                Mesh mesh = filter == null ? null : filter.sharedMesh;
                text.Append('|').Append(mesh == null ? "<null>" : mesh.name).Append('|')
                    .Append(mesh == null ? -1 : mesh.vertexCount).Append('|').Append(mesh == null ? -1 : mesh.subMeshCount);
            }
            text.AppendLine();
        }
        foreach (MonoBehaviour component in root.GetComponentsInChildren<MonoBehaviour>(true)
            .Where(item => item != null && item.GetType().Name.StartsWith("Cha", StringComparison.Ordinal))
            .OrderBy(item => HierarchyPath(root.transform, item.transform), StringComparer.Ordinal)
            .ThenBy(item => item.GetType().FullName, StringComparer.Ordinal))
            text.Append("CHA|").Append(HierarchyPath(root.transform, component.transform)).Append('|')
                .Append(component.GetType().FullName).Append('|').Append(PublicFieldIdentity(root, component)).AppendLine();
        return text.ToString();
    }

    private static string FirstDifference(string expected, string actual)
    {
        string[] left = expected.Replace("\r", String.Empty).Split('\n');
        string[] right = actual.Replace("\r", String.Empty).Split('\n');
        int count = Math.Max(left.Length, right.Length);
        for (int index = 0; index < count; index++)
        {
            string a = index < left.Length ? left[index] : "<missing>";
            string b = index < right.Length ? right[index] : "<missing>";
            if (a != b) return "line " + (index + 1).ToString(CultureInfo.InvariantCulture) + " expected=[" + a + "] actual=[" + b + "]";
        }
        return "hash mismatch without a textual line difference";
    }

    internal static string MeshCorePayloadFingerprint(GameObject root)
    {
        StringBuilder text = new StringBuilder();
        Dictionary<Mesh, int> aliases = new Dictionary<Mesh, int>();
        foreach (Renderer renderer in root.GetComponentsInChildren<Renderer>(true).OrderBy(item => HierarchyPath(root.transform, item.transform), StringComparer.Ordinal))
        {
            Mesh mesh = RendererMesh(renderer);
            if (mesh == null) throw new InvalidOperationException("Renderer mesh cannot be resolved for payload fingerprint: " + HierarchyPath(root.transform, renderer.transform));
            int alias;
            if (!aliases.TryGetValue(mesh, out alias))
            {
                alias = aliases.Count;
                aliases.Add(mesh, alias);
            }
            text.Append("M|").Append(HierarchyPath(root.transform, renderer.transform)).Append('|').Append(renderer.GetType().FullName).Append('|')
                .Append(alias).Append('|').Append(mesh.name).Append('|').Append(mesh.vertexCount).Append('|').Append(mesh.subMeshCount).AppendLine();
            text.Append("VERTICES|").Append(mesh.vertices.Length).AppendLine();
            AppendVectors(text, mesh.vertices);
            text.Append("NORMALS|").Append(mesh.normals.Length).AppendLine();
            AppendVectors(text, mesh.normals);
            text.Append("TANGENTS|").Append(mesh.tangents.Length).AppendLine();
            AppendVector4s(text, mesh.tangents);
            text.Append("UV0|").Append(mesh.uv.Length).AppendLine();
            AppendVector2s(text, mesh.uv);
            text.Append("UV1|").Append(mesh.uv2.Length).AppendLine();
            AppendVector2s(text, mesh.uv2);
            text.Append("UV2|").Append(mesh.uv3.Length).AppendLine();
            AppendVector2s(text, mesh.uv3);
            text.Append("UV3|").Append(mesh.uv4.Length).AppendLine();
            AppendVector2s(text, mesh.uv4);
            Color[] colors = mesh.colors;
            text.Append("COLORS|").Append(colors.Length).AppendLine();
            foreach (Color value in colors)
                text.Append(Float(value.r)).Append(',').Append(Float(value.g)).Append(',').Append(Float(value.b)).Append(',').Append(Float(value.a)).AppendLine();
            text.Append("BONEWEIGHTS|").Append(mesh.boneWeights.Length).AppendLine();
            foreach (BoneWeight value in mesh.boneWeights)
                text.Append(value.boneIndex0).Append(',').Append(value.boneIndex1).Append(',').Append(value.boneIndex2).Append(',').Append(value.boneIndex3).Append(',')
                    .Append(Float(value.weight0)).Append(',').Append(Float(value.weight1)).Append(',').Append(Float(value.weight2)).Append(',').Append(Float(value.weight3)).AppendLine();
            text.Append("BINDPOSES|").Append(mesh.bindposes.Length).AppendLine();
            foreach (Matrix4x4 value in mesh.bindposes)
                for (int row = 0; row < 4; row++) for (int column = 0; column < 4; column++) text.Append(Float(value[row, column])).Append(column == 3 && row == 3 ? '\n' : ',');
            for (int submesh = 0; submesh < mesh.subMeshCount; submesh++)
                text.Append("S|").Append(submesh).Append('|').Append((int)mesh.GetTopology(submesh)).Append('|')
                    .Append(String.Join(",", mesh.GetIndices(submesh).Select(item => item.ToString(CultureInfo.InvariantCulture)).ToArray())).AppendLine();
            text.Append("BLENDSHAPES|").Append(mesh.blendShapeCount).AppendLine();
            for (int shape = 0; shape < mesh.blendShapeCount; shape++)
            {
                text.Append("BS|").Append(shape).Append('|').Append(mesh.GetBlendShapeName(shape)).Append('|')
                    .Append(mesh.GetBlendShapeFrameCount(shape)).AppendLine();
                for (int frame = 0; frame < mesh.GetBlendShapeFrameCount(shape); frame++)
                {
                    Vector3[] deltaVertices = new Vector3[mesh.vertexCount];
                    Vector3[] deltaNormals = new Vector3[mesh.vertexCount];
                    Vector3[] deltaTangents = new Vector3[mesh.vertexCount];
                    mesh.GetBlendShapeFrameVertices(shape, frame, deltaVertices, deltaNormals, deltaTangents);
                    text.Append("BSF|").Append(Float(mesh.GetBlendShapeFrameWeight(shape, frame))).AppendLine();
                    AppendVectors(text, deltaVertices);
                    AppendVectors(text, deltaNormals);
                    AppendVectors(text, deltaTangents);
                }
            }
        }
        return Sha256Text(text.ToString());
    }

    private static Mesh RendererMesh(Renderer renderer)
    {
        SkinnedMeshRenderer skinned = renderer as SkinnedMeshRenderer;
        if (skinned != null) return skinned.sharedMesh;
        MeshRenderer meshRenderer = renderer as MeshRenderer;
        if (meshRenderer == null) return null;
        MeshFilter filter = meshRenderer.GetComponent<MeshFilter>();
        return filter == null ? null : filter.sharedMesh;
    }

    private static void AppendVectors(StringBuilder text, Vector3[] values) { foreach (Vector3 value in values) text.Append(Float(value.x)).Append(',').Append(Float(value.y)).Append(',').Append(Float(value.z)).AppendLine(); }
    private static void AppendVector2s(StringBuilder text, Vector2[] values) { foreach (Vector2 value in values) text.Append(Float(value.x)).Append(',').Append(Float(value.y)).AppendLine(); }
    private static void AppendVector4s(StringBuilder text, Vector4[] values) { foreach (Vector4 value in values) text.Append(Float(value.x)).Append(',').Append(Float(value.y)).Append(',').Append(Float(value.z)).Append(',').Append(Float(value.w)).AppendLine(); }

    private static string PublicFieldIdentity(GameObject root, MonoBehaviour component)
    {
        List<string> rows = new List<string>();
        foreach (FieldInfo field in component.GetType().GetFields(BindingFlags.Instance | BindingFlags.Public).OrderBy(item => item.Name, StringComparer.Ordinal))
            rows.Add(field.Name + "=" + ValueIdentity(root, field.GetValue(component)));
        return String.Join(";", rows.ToArray());
    }

    private static string ValueIdentity(GameObject root, object value)
    {
        if (value == null) return "<null>";
        GameObject gameObject = value as GameObject;
        if (gameObject != null) return "G:" + HierarchyPath(root.transform, gameObject.transform);
        Transform transform = value as Transform;
        if (transform != null) return "T:" + HierarchyPath(root.transform, transform);
        Component component = value as Component;
        if (component != null) return "C:" + component.GetType().FullName + ":" + HierarchyPath(root.transform, component.transform);
        Material material = value as Material;
        if (material != null) return "M:" + material.name;
        Texture texture = value as Texture;
        if (texture != null) return "X:" + texture.name;
        Object unityObject = value as Object;
        if (unityObject != null) return "O:" + unityObject.GetType().FullName + ":" + unityObject.name;
        if (value is Color)
        {
            Color color = (Color)value;
            return "Color:" + Float(color.r) + "," + Float(color.g) + "," + Float(color.b) + "," + Float(color.a);
        }
        if (value is Vector2)
        {
            Vector2 vector = (Vector2)value;
            return "Vector2:" + Float(vector.x) + "," + Float(vector.y);
        }
        if (value is Vector3) return "Vector3:" + Vector((Vector3)value);
        if (value is Vector4)
        {
            Vector4 vector = (Vector4)value;
            return "Vector4:" + Float(vector.x) + "," + Float(vector.y) + "," + Float(vector.z) + "," + Float(vector.w);
        }
        if (value is Quaternion) return "Quaternion:" + QuaternionValue((Quaternion)value);
        if (value is string || value.GetType().IsPrimitive || value.GetType().IsEnum || value is decimal)
            return Convert.ToString(value, CultureInfo.InvariantCulture);
        IEnumerable enumerable = value as IEnumerable;
        if (enumerable != null)
        {
            List<string> items = new List<string>();
            foreach (object item in enumerable) items.Add(ValueIdentity(root, item));
            return "[" + String.Join(",", items.ToArray()) + "]";
        }
        return value.ToString();
    }

    private static Job LoadAndValidateJob(string path)
    {
        if (!File.Exists(path)) throw new InvalidOperationException("Bridge job is missing.");
        Job job = JsonUtility.FromJson<Job>(File.ReadAllText(path, Encoding.UTF8));
        if (job == null || job.schema != JobSchema || job.stage != "P4.2_TO_P5_PREFAB_BRIDGE" || job.packageAllowed || job.deployAllowed)
            throw new InvalidOperationException("Unsupported or unsafe bridge job.");
        if (!File.Exists(job.inputBundle) || Sha256(job.inputBundle) != job.inputBundleSha256.ToUpperInvariant())
            throw new InvalidOperationException("Input SB3 P4 bundle hash changed or is missing.");
        if (String.IsNullOrEmpty(job.expectedRootName) || job.expectedRendererCount <= 0 || job.expectedAnimatorCount < 0 ||
            job.expectedChaClothesCount < 0 || job.expectedChaAccessoryCount < 0 || job.expectedChaCustomHairCount < 0 ||
            job.expectedRendNormal01Count < 0 || job.expectedRendNormal02Count < 0)
            throw new InvalidOperationException("Bridge inventory contract is invalid.");
        if (job.expectedChaClothesCount > 0 && job.expectedRendNormal01Count <= 0)
            throw new InvalidOperationException("Clothing bridge requires at least one rendNormal01 Renderer.");
        if (job.expectedChaClothesCount == 0 && (job.expectedRendNormal01Count != 0 || job.expectedRendNormal02Count != 0))
            throw new InvalidOperationException("Non-clothing bridge cannot declare ChaClothes Renderer arrays.");
        if (String.IsNullOrEmpty(job.generatedAssetFolder) || !job.generatedAssetFolder.StartsWith("Assets/", StringComparison.Ordinal) || job.generatedAssetFolder.Contains("..") ||
            String.IsNullOrEmpty(job.outputPrefabAsset) || !job.outputPrefabAsset.StartsWith(job.generatedAssetFolder + "/", StringComparison.Ordinal) || job.outputPrefabAsset.Contains(".."))
            throw new InvalidOperationException("Unsafe generated asset or prefab path.");
        if (String.IsNullOrEmpty(job.outputRoot) || String.IsNullOrEmpty(job.probeBundleFileName) || job.probeBundleFileName.Contains("/") || job.probeBundleFileName.Contains("\\") || job.probeBundleFileName.Contains("..") ||
            String.IsNullOrEmpty(job.reportPath))
            throw new InvalidOperationException("Unsafe bridge output path.");
        return job;
    }

    private static void RefuseToOverwrite(Job job)
    {
        if (AssetDatabase.IsValidFolder(job.generatedAssetFolder) || File.Exists(AssetAbsolutePath(job.outputPrefabAsset)) ||
            Directory.Exists(job.outputRoot) || File.Exists(job.reportPath))
            throw new InvalidOperationException("Refusing to overwrite an existing bridge output; create a new version.");
    }

    private static void EnsureAssetFolder(string folder)
    {
        if (AssetDatabase.IsValidFolder(folder)) return;
        int split = folder.LastIndexOf('/');
        if (split <= 0) throw new InvalidOperationException("Invalid generated asset folder.");
        string parent = folder.Substring(0, split);
        if (!AssetDatabase.IsValidFolder(parent)) EnsureAssetFolder(parent);
        AssetDatabase.CreateFolder(parent, folder.Substring(split + 1));
    }

    private static string SafeName(string value)
    {
        StringBuilder result = new StringBuilder();
        foreach (char character in value) result.Append(Char.IsLetterOrDigit(character) || character == '_' || character == '-' ? character : '_');
        return result.Length == 0 ? "asset" : result.ToString();
    }

    private static string FindArgument(string name)
    {
        return Path.GetFullPath(FindRawArgument(name));
    }

    private static string FindRawArgument(string name)
    {
        string[] args = Environment.GetCommandLineArgs();
        for (int index = 0; index + 1 < args.Length; index++) if (args[index] == name) return args[index + 1];
        throw new InvalidOperationException("Missing Unity command-line argument: " + name);
    }

    private static string ProjectRoot() { return Path.GetFullPath(Path.Combine(Application.dataPath, "..")); }
    private static string AssetAbsolutePath(string asset) { return Path.GetFullPath(Path.Combine(ProjectRoot(), asset.Replace('/', Path.DirectorySeparatorChar))); }
    private static string Float(float value) { return value.ToString("R", CultureInfo.InvariantCulture); }
    private static string Vector(Vector3 value) { return Float(value.x) + "," + Float(value.y) + "," + Float(value.z); }
    // Unity 5.6 recalculates renderer/mesh bounds from the same vertices with sub-ULP drift
    // when an AssetBundle mesh is cloned. Bounds are derived culling data, so compare them
    // at 0.001 while transforms, vertices, weights and bindposes remain round-trip exact.
    private static string BoundsVector(Vector3 value) { return value.x.ToString("F6", CultureInfo.InvariantCulture) + "," + value.y.ToString("F6", CultureInfo.InvariantCulture) + "," + value.z.ToString("F6", CultureInfo.InvariantCulture); }
    private static string QuaternionValue(Quaternion value)
    {
        Quaternion q = value.w < 0 ? new Quaternion(-value.x, -value.y, -value.z, -value.w) : value;
        // Prefab serialization normalizes quaternions and can move a component by about 1e-7
        // without changing the represented rotation. Position and scale remain round-trip exact.
        return q.x.ToString("F6", CultureInfo.InvariantCulture) + "," + q.y.ToString("F6", CultureInfo.InvariantCulture) + "," +
            q.z.ToString("F6", CultureInfo.InvariantCulture) + "," + q.w.ToString("F6", CultureInfo.InvariantCulture);
    }

    private static string MaterialIdentityWithAlias(Material value, Dictionary<Material, int> aliases)
    {
        if (value == null) return "<null>";
        int alias;
        if (!aliases.TryGetValue(value, out alias))
        {
            alias = aliases.Count;
            aliases.Add(value, alias);
        }
        return alias.ToString(CultureInfo.InvariantCulture) + ":" + value.name;
    }

    private static string HierarchyPath(Transform root, Transform value)
    {
        if (value == root) return ".";
        if (value == null) return "<null>";
        List<string> parts = new List<string>();
        Transform current = value;
        while (current != null && current != root) { parts.Add(current.name); current = current.parent; }
        if (current != root) return "<foreign>/" + value.name;
        parts.Reverse();
        return String.Join("/", parts.ToArray());
    }

    private static string Sha256(string path)
    {
        using (SHA256 algorithm = SHA256.Create())
        using (FileStream stream = File.OpenRead(path)) return BitConverter.ToString(algorithm.ComputeHash(stream)).Replace("-", String.Empty);
    }

    private static string Sha256Text(string value)
    {
        using (SHA256 algorithm = SHA256.Create()) return BitConverter.ToString(algorithm.ComputeHash(Encoding.UTF8.GetBytes(value))).Replace("-", String.Empty);
    }

    private static string AssetTreeFingerprint(string root, out int fileCount)
    {
        string normalizedRoot = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
        string[] files = Directory.GetFiles(normalizedRoot, "*", SearchOption.AllDirectories)
            .OrderBy(item => item.Substring(normalizedRoot.Length + 1).Replace('\\', '/'), StringComparer.Ordinal).ToArray();
        StringBuilder text = new StringBuilder();
        foreach (string file in files)
        {
            string relative = file.Substring(normalizedRoot.Length + 1).Replace('\\', '/');
            text.Append(relative).Append('|').Append(Sha256(file)).Append('|')
                .Append(new FileInfo(file).Length.ToString(CultureInfo.InvariantCulture)).Append('\n');
        }
        fileCount = files.Length;
        return Sha256Text(text.ToString());
    }
}
