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
using ModBoneImplantor;
using UnityEditor;
using UnityEngine;

public static class KKCharaUnityP5ComponentsBuilderV002
{
    private const string JobArgument = "-kkcharaP5ComponentsJob";
    private const string PostMaterialJobArgument = "-kkcharaP5PostMaterialComponentsJob";
    private const string JobSchema = "kkchara.unity.p5-components-job.v2";
    private const string PostMaterialJobSchemaV2 = "kkchara.unity.p5-post-material-components-job.v2";
    private const string PostMaterialJobSchemaV3 = "kkchara.unity.p5-post-material-components-job.v3";
    private const string PostExactJobSchemaV4 = "kkchara.unity.p5-post-exact-components-job.v4";
    private const string DynamicSchema = "kkchara.p5-dynamic-plan.v2";
    private const double DerivedBoundsAbsoluteTolerance = 0.001d;
    private const string DerivedBoundsPolicy = "FIXED_ABSOLUTE_PER_COMPONENT_LE_1E-3";
    private const string PassMarker = "PASS_KKCHARA_UNITY_P5_COMPONENTS_V002=";
    private const string PostMaterialPassMarker = "PASS_KKCHARA_UNITY_P5_POST_MATERIAL_COMPONENTS_V002=";
    private const string PostMaterialPassMarkerV3 = "PASS_KKCHARA_UNITY_P5_POST_MATERIAL_COMPONENTS_V003=";
    private const string PostExactPassMarkerV4 = "PASS_KKCHARA_UNITY_P5_POST_EXACT_COMPONENTS_V004=";

    [Serializable]
    private sealed class Job
    {
        public string schema;
        public string stage;
        public string rootPolicy;
        public string inputPrefabAsset;
        public string inputPrefabSha256;
        public string implantSchemaAssemblyAsset;
        public string implantSchemaAssemblySha256;
        public string targetImplantRuntimeDll;
        public string targetImplantRuntimeDllSha256;
        public string expectedImplantRuntimeAssemblyVersion;
        public string dynamicBoneSchemaAsset;
        public string dynamicBoneSchemaSha256;
        public string dynamicBoneColliderSchemaAsset;
        public string dynamicBoneColliderSchemaSha256;
        public string implantMappingTsv;
        public string implantMappingSha256;
        public string dynamicPlanJson;
        public string dynamicPlanSha256;
        public string expectedRootName;
        public int expectedRendererCount;
        public int expectedAnimatorCount;
        public int expectedChaClothesCount;
        public int expectedChaAccessoryCount;
        public int expectedChaCustomHairCount;
        public int expectedImplantCount;
        public int expectedDynamicBoneCount;
        public string generatedAssetFolder;
        public string outputPrefabAsset;
        public string outputRoot;
        public string bundleRelativePath;
        public string reportPath;
        public bool packageAllowed;
        public bool deployAllowed;
    }

    private sealed class ImplantMapping
    {
        public string OwnerPath;
        public string SourcePath;
        public string DestinationPath;
    }

    [Serializable]
    private sealed class PostMaterialJob
    {
        public string schema;
        public string componentJobPath;
        public string componentJobSha256;
        public string bundlePath;
        public string bundleSha256;
        public string materialMappingTsv;
        public string materialMappingSha256;
        public string reportPath;
    }

    [Serializable]
    private sealed class PostExactJob
    {
        public string schema;
        public string componentJobPath;
        public string componentJobSha256;
        public string bundlePath;
        public string bundleSha256;
        public string reportPath;
    }

    [Serializable]
    private sealed class BuildFingerprintReport
    {
        public string status;
        public string p4PayloadFingerprintFreshBundle;
        public string runtimeComponentFingerprint;
        public string canonicalRendererBoundsFingerprint;
        public int canonicalRendererBoundsCount;
        public string derivedBoundsPolicy;
        public double derivedBoundsAbsoluteTolerance;
        public double rendererBoundsMaxAbsDeltaOverall;
        public string rendererBoundsWorstField;
        public bool rendererBoundsAllGatesPassed;
    }

    private sealed class MaterialMapping
    {
        public string RendererName;
        public string RendererPath;
        public string RendererKind;
        public int Slot;
        public string MaterialName;
        public string SemanticMaterialId;
        public string MainTextureName;
    }

    [Serializable]
    private sealed class DynamicPlan
    {
        public string schema;
        public DynamicRow[] dynamicBones;
    }

    [Serializable]
    private sealed class DynamicRow
    {
        public string ownerPath;
        public string rootPath;
        public string implantRootPath;
        public float updateRate;
        public float damping;
        public CurvePlan dampingDistrib;
        public float elasticity;
        public CurvePlan elasticityDistrib;
        public float stiffness;
        public CurvePlan stiffnessDistrib;
        public float inert;
        public CurvePlan inertDistrib;
        public float radius;
        public CurvePlan radiusDistrib;
        public float endLength;
        public float[] endOffset;
        public float[] gravity;
        public float[] force;
        public string[] colliderPaths;
        public string[] exclusionPaths;
        public string freezeAxis;
        public bool distantDisable;
        public string referenceObjectPath;
        public float distanceToObject;
        public string[] notRollPaths;
    }

    [Serializable]
    private sealed class CurvePlan
    {
        public string preWrapMode;
        public string postWrapMode;
        public CurveKey[] keys;
    }

    [Serializable]
    private sealed class CurveKey
    {
        public float time;
        public float value;
        public float inTangent;
        public float outTangent;
    }

    [Serializable]
    private sealed class Report
    {
        public string schema = "kkchara.unity.p5-components-build-report.v2";
        public string status = "PASS_P5_COMPONENTS_NATIVE_CLR_FRESH_REOPEN_REQUIRES_EXACT_MATERIAL_CLOSURE";
        public string job;
        public string rootPolicy;
        public string inputPrefabAsset;
        public string inputPrefabSha256;
        public string outputPrefabAsset;
        public string outputBundle;
        public string outputBundleSha256;
        public string p4PayloadFingerprintBefore;
        public string p4PayloadFingerprintFreshPrefab;
        public string p4PayloadFingerprintFreshBundle;
        public string runtimeComponentFingerprint;
        public string canonicalRendererBoundsFingerprint;
        public int canonicalRendererBoundsCount;
        public string derivedBoundsPolicy = DerivedBoundsPolicy;
        public double derivedBoundsAbsoluteTolerance = DerivedBoundsAbsoluteTolerance;
        public double rendererBoundsMaxAbsDeltaWorkingBeforeValidation;
        public double rendererBoundsMaxAbsDeltaWorkingAfterP5;
        public double rendererBoundsMaxAbsDeltaWorkingSerializationReady;
        public double rendererBoundsMaxAbsDeltaFreshPrefab;
        public double rendererBoundsMaxAbsDeltaFreshPrefabAfterValidation;
        public double rendererBoundsMaxAbsDeltaFreshPrefabSerializationReady;
        public double rendererBoundsMaxAbsDeltaFreshBundle;
        public double rendererBoundsMaxAbsDeltaOverall;
        public string rendererBoundsWorstField;
        public bool rendererBoundsAllGatesPassed;
        public int rendererCount;
        public int animatorCount;
        public int chaClothesCount;
        public int chaAccessoryCount;
        public int chaCustomHairCount;
        public int implantCount;
        public int dynamicBoneCount;
        public bool nativeClrAddComponentUsed = true;
        public bool schemaOnlySb3ConstructionUsed = false;
        public bool freshPrefabReopenPassed = true;
        public bool freshBundleReopenPassed = true;
        public bool p4StructuralPayloadPreserved = true;
        public bool materialClosureRequired = true;
        public string materialClosureStatus = "REQUIRES_KKCHARA_EXACT_MATERIAL_CLOSURE_V001";
        public bool modelScaleMutationPerformed = false;
        public bool packaged = false;
        public bool deployed = false;
        public bool characterCardModified = false;
        public bool headmodModified = false;
    }

    [Serializable]
    private sealed class PostMaterialReport
    {
        public string schema = "kkchara.unity.p5-post-material-components-audit-report.v2";
        public string status = "PASS_P5_GENERIC_COMPONENTS_AND_EXACT_MATERIAL_CLOSURE_FRESH_REOPEN_V002";
        public string componentJob;
        public string rootPolicy;
        public string bundle;
        public string bundleSha256;
        public string p4PayloadFingerprint;
        public string runtimeComponentFingerprint;
        public string canonicalRendererBoundsFingerprint;
        public int canonicalRendererBoundsCount;
        public string derivedBoundsPolicy = DerivedBoundsPolicy;
        public double derivedBoundsAbsoluteTolerance = DerivedBoundsAbsoluteTolerance;
        public double rendererBoundsMaxAbsDeltaAcceptedP4;
        public double rendererBoundsMaxAbsDeltaFreshBundle;
        public double rendererBoundsMaxAbsDeltaOverall;
        public string rendererBoundsWorstField;
        public bool rendererBoundsAllGatesPassed;
        public int rendererCount;
        public int animatorCount;
        public int chaClothesCount;
        public int chaAccessoryCount;
        public int chaCustomHairCount;
        public int implantCount;
        public int dynamicBoneCount;
        public int materialSlotCount;
        public bool nativeClrComponentsFreshReopenPassed = true;
        public bool materialMainTextureFreshReopenPassed = true;
        public bool p4StructuralPayloadPreserved = true;
        public bool modelScaleMutationPerformed = false;
        public bool packaged = false;
        public bool deployed = false;
    }

    [Serializable]
    private sealed class PostExactReport
    {
        public string schema = "kkchara.unity.p5-post-exact-components-audit-report.v4";
        public string status = "PASS_P5_COMPONENTS_AND_P4_PAYLOAD_AFTER_EXACT_FRESH_REOPEN_V004";
        public string componentJob;
        public string rootPolicy;
        public string bundle;
        public string bundleSha256;
        public string p4PayloadFingerprintRawP5;
        public string p4PayloadFingerprintPostExact;
        public string runtimeComponentFingerprintRawP5;
        public string runtimeComponentFingerprintPostExact;
        public string dynamicBoneColliderFingerprintAcceptedP4;
        public string dynamicBoneColliderFingerprintPostExact;
        public string canonicalRendererBoundsFingerprintRawP5;
        public string canonicalRendererBoundsFingerprintAcceptedP4;
        public int canonicalRendererBoundsCount;
        public bool canonicalRendererBoundsAuthorityPreserved;
        public string derivedBoundsPolicy = DerivedBoundsPolicy;
        public double derivedBoundsAbsoluteTolerance = DerivedBoundsAbsoluteTolerance;
        public double rendererBoundsMaxAbsDeltaAcceptedP4;
        public double rendererBoundsMaxAbsDeltaPostExactBundle;
        public double rendererBoundsMaxAbsDeltaOverall;
        public string rendererBoundsWorstField;
        public bool rendererBoundsAllGatesPassed;
        public int rendererCount;
        public int animatorCount;
        public int chaClothesCount;
        public int chaAccessoryCount;
        public int chaCustomHairCount;
        public int implantCount;
        public int dynamicBoneCount;
        public bool rawP5RuntimeFingerprintPreserved = true;
        public bool p4StructuralPayloadPreserved = true;
        public bool dynamicBoneColliderPayloadPreserved = true;
        public bool exactMaterialAuditedSeparatelyByResidentSb3 = true;
        public bool modelScaleMutationPerformed = false;
        public bool packaged = false;
        public bool deployed = false;
    }

    public static void Build()
    {
        string jobPath = FindArgument(JobArgument);
        BuildJob(jobPath);
    }

    public static void BuildJob(string jobPath)
    {
        Job job = LoadAndValidateJob(jobPath);
        List<ImplantMapping> implants = LoadImplants(job);
        DynamicPlan dynamics = LoadDynamics(job, implants);
        RefuseToOverwrite(job);

        GameObject accepted = AssetDatabase.LoadAssetAtPath<GameObject>(job.inputPrefabAsset);
        if (accepted == null) throw new InvalidOperationException("Accepted P4 prefab cannot be loaded.");
        // Unity 5.6 can lazily recompute SkinnedMeshRenderer.localBounds when later code
        // reads Mesh channels. Capture the serialized P4 authority before any such read,
        // use it in the structural fingerprint, and audit every observed value against the
        // same fixed absolute tolerance already established by Bridge V008.
        Dictionary<string, Bounds> acceptedSkinnedRendererBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(accepted);

        string p4Fingerprint;
        string p4Identity;
        string runtimeFingerprint;
        double workingBeforeValidationBoundsDelta;
        string workingBeforeValidationBoundsWorstField;
        double workingAfterP5BoundsDelta;
        string workingAfterP5BoundsWorstField;
        double workingSerializationReadyBoundsDelta;
        string workingSerializationReadyBoundsWorstField;
        GameObject working = UnityEngine.Object.Instantiate(accepted);
        working.name = job.expectedRootName;
        PrefabUtility.DisconnectPrefabInstance(working);
        try
        {
            ApplyAcceptedSkinnedRendererBounds(acceptedSkinnedRendererBounds, working);
            Dictionary<string, Bounds> workingBeforeValidationBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(working);
            workingBeforeValidationBoundsDelta = AssertBoundsWithinTolerance(
                acceptedSkinnedRendererBounds, workingBeforeValidationBounds,
                "P5 working instance before validation", out workingBeforeValidationBoundsWorstField);
            ValidateP4Input(working, job);
            p4Identity = P4PayloadIdentity(working, acceptedSkinnedRendererBounds, accepted);
            p4Fingerprint = Sha256Text(p4Identity);
            AddImplants(working, job, implants);
            AddDynamicBones(working, job, dynamics);
            ValidateP5(working, job, implants, dynamics);
            Dictionary<string, Bounds> workingAfterP5Bounds = CaptureSkinnedRendererBoundsBeforeMeshRead(working);
            workingAfterP5BoundsDelta = AssertBoundsWithinTolerance(
                acceptedSkinnedRendererBounds, workingAfterP5Bounds,
                "P5 working instance after native component construction", out workingAfterP5BoundsWorstField);
            if (P4PayloadFingerprint(working, acceptedSkinnedRendererBounds, accepted) != p4Fingerprint)
                throw new InvalidOperationException("Adding P5 components changed the accepted P4 payload.");
            runtimeFingerprint = RuntimeFingerprint(working);
            EnsureAssetFolder(job.generatedAssetFolder);
            // P4 validation is allowed to read Mesh channels. Restore the accepted serialized
            // bounds after those reads and close the exact object passed to CreatePrefab.
            ApplyAcceptedSkinnedRendererBounds(acceptedSkinnedRendererBounds, working);
            Dictionary<string, Bounds> workingSerializationReadyBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(working);
            workingSerializationReadyBoundsDelta = AssertBoundsWithinTolerance(
                acceptedSkinnedRendererBounds, workingSerializationReadyBounds,
                "P5 working instance before prefab serialization", out workingSerializationReadyBoundsWorstField);
            GameObject prefab = PrefabUtility.CreatePrefab(job.outputPrefabAsset, working);
            if (prefab == null) throw new InvalidOperationException("Unity failed to create the P5 prefab.");
            AssetDatabase.SaveAssets();
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
        }
        finally
        {
            UnityEngine.Object.DestroyImmediate(working);
        }

        AssetDatabase.ImportAsset(job.outputPrefabAsset, ImportAssetOptions.ForceSynchronousImport | ImportAssetOptions.ForceUpdate);
        GameObject reopened = AssetDatabase.LoadAssetAtPath<GameObject>(job.outputPrefabAsset);
        if (reopened == null) throw new InvalidOperationException("Fresh prefab reopen failed.");
        Dictionary<string, Bounds> freshPrefabBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(reopened);
        string freshPrefabBoundsWorstField;
        double freshPrefabBoundsDelta = AssertBoundsWithinTolerance(
            acceptedSkinnedRendererBounds, freshPrefabBounds,
            "Fresh P5 prefab before validation", out freshPrefabBoundsWorstField);
        ValidateP5(reopened, job, implants, dynamics);
        Dictionary<string, Bounds> freshPrefabAfterValidationBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(reopened);
        string freshPrefabAfterValidationBoundsWorstField;
        double freshPrefabAfterValidationBoundsDelta = AssertBoundsWithinTolerance(
            acceptedSkinnedRendererBounds, freshPrefabAfterValidationBounds,
            "Fresh P5 prefab after validation", out freshPrefabAfterValidationBoundsWorstField);
        string freshP4Identity = P4PayloadIdentity(reopened, acceptedSkinnedRendererBounds, accepted);
        string freshPrefab = Sha256Text(freshP4Identity);
        string freshRuntime = RuntimeFingerprint(reopened);
        if (freshPrefab != p4Fingerprint || freshRuntime != runtimeFingerprint)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(job.reportPath));
            File.WriteAllText(
                job.reportPath + ".fresh-prefab-mismatch.txt",
                "p4Before=" + p4Fingerprint + "\n" +
                "p4Fresh=" + freshPrefab + "\n" +
                "runtimeBefore=" + runtimeFingerprint + "\n" +
                "runtimeFresh=" + freshRuntime + "\n" +
                "---P4 BEFORE---\n" + p4Identity +
                "---P4 FRESH---\n" + freshP4Identity,
                new UTF8Encoding(false));
            throw new InvalidOperationException(
                "Fresh prefab reopen changed P4 or P5 semantics: " +
                "p4Before=" + p4Fingerprint + " p4Fresh=" + freshPrefab +
                " runtimeBefore=" + runtimeFingerprint + " runtimeFresh=" + freshRuntime);
        }

        // Validation can trigger a bounded lazy localBounds recomputation. Persist
        // the canonical Bridge value again, reopen it, and build only that serialization-ready
        // prefab. No Mesh channel is read after this closure and before BuildAssetBundles.
        ApplyAcceptedSkinnedRendererBounds(acceptedSkinnedRendererBounds, reopened);
        EditorUtility.SetDirty(reopened);
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
        AssetDatabase.ImportAsset(job.outputPrefabAsset, ImportAssetOptions.ForceSynchronousImport | ImportAssetOptions.ForceUpdate);
        reopened = AssetDatabase.LoadAssetAtPath<GameObject>(job.outputPrefabAsset);
        if (reopened == null) throw new InvalidOperationException("P5 prefab cannot be reopened for serialization-ready bounds closure.");
        Dictionary<string, Bounds> freshPrefabSerializationReadyBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(reopened);
        string freshPrefabSerializationReadyBoundsWorstField;
        double freshPrefabSerializationReadyBoundsDelta = AssertBoundsWithinTolerance(
            acceptedSkinnedRendererBounds, freshPrefabSerializationReadyBounds,
            "Fresh P5 prefab serialization-ready load", out freshPrefabSerializationReadyBoundsWorstField);
        if (RuntimeFingerprint(reopened) != runtimeFingerprint)
            throw new InvalidOperationException("Serialization-ready P5 prefab changed the native runtime component payload.");

        Directory.CreateDirectory(job.outputRoot);
        AssetBundleBuild build = new AssetBundleBuild();
        build.assetBundleName = NormalizeBundleName(job.bundleRelativePath);
        build.assetNames = new[] { job.outputPrefabAsset };
        AssetBundleManifest manifest = BuildPipeline.BuildAssetBundles(
            job.outputRoot,
            new[] { build },
            BuildAssetBundleOptions.ForceRebuildAssetBundle |
            BuildAssetBundleOptions.UncompressedAssetBundle |
            BuildAssetBundleOptions.DeterministicAssetBundle,
            BuildTarget.StandaloneWindows64);
        string bundlePath = Path.GetFullPath(Path.Combine(job.outputRoot, job.bundleRelativePath));
        if (manifest == null || !File.Exists(bundlePath))
            throw new InvalidOperationException("Unity did not produce the P5 AssetBundle.");
        double freshBundleBoundsDelta;
        string freshBundleBoundsWorstField;
        string freshBundle = ValidateBuiltBundle(bundlePath, job, implants, dynamics, p4Fingerprint, runtimeFingerprint,
            acceptedSkinnedRendererBounds, out freshBundleBoundsDelta, out freshBundleBoundsWorstField, accepted);

        Report report = new Report();
        report.job = jobPath;
        report.rootPolicy = job.rootPolicy;
        report.inputPrefabAsset = job.inputPrefabAsset;
        report.inputPrefabSha256 = job.inputPrefabSha256.ToUpperInvariant();
        report.outputPrefabAsset = job.outputPrefabAsset;
        report.outputBundle = bundlePath;
        report.outputBundleSha256 = Sha256(bundlePath);
        report.p4PayloadFingerprintBefore = p4Fingerprint;
        report.p4PayloadFingerprintFreshPrefab = freshPrefab;
        report.p4PayloadFingerprintFreshBundle = freshBundle;
        report.runtimeComponentFingerprint = runtimeFingerprint;
        report.canonicalRendererBoundsFingerprint = CanonicalBoundsFingerprint(acceptedSkinnedRendererBounds);
        report.canonicalRendererBoundsCount = acceptedSkinnedRendererBounds.Count;
        report.rendererBoundsMaxAbsDeltaWorkingBeforeValidation = workingBeforeValidationBoundsDelta;
        report.rendererBoundsMaxAbsDeltaWorkingAfterP5 = workingAfterP5BoundsDelta;
        report.rendererBoundsMaxAbsDeltaWorkingSerializationReady = workingSerializationReadyBoundsDelta;
        report.rendererBoundsMaxAbsDeltaFreshPrefab = freshPrefabBoundsDelta;
        report.rendererBoundsMaxAbsDeltaFreshPrefabAfterValidation = freshPrefabAfterValidationBoundsDelta;
        report.rendererBoundsMaxAbsDeltaFreshPrefabSerializationReady = freshPrefabSerializationReadyBoundsDelta;
        report.rendererBoundsMaxAbsDeltaFreshBundle = freshBundleBoundsDelta;
        report.rendererBoundsMaxAbsDeltaOverall = MaxOf(
            workingBeforeValidationBoundsDelta, workingAfterP5BoundsDelta, workingSerializationReadyBoundsDelta,
            freshPrefabBoundsDelta, freshPrefabAfterValidationBoundsDelta, freshPrefabSerializationReadyBoundsDelta,
            freshBundleBoundsDelta);
        report.rendererBoundsWorstField = WorstFieldOf(
            new[] { workingBeforeValidationBoundsDelta, workingAfterP5BoundsDelta, workingSerializationReadyBoundsDelta,
                freshPrefabBoundsDelta, freshPrefabAfterValidationBoundsDelta, freshPrefabSerializationReadyBoundsDelta,
                freshBundleBoundsDelta },
            new[] { workingBeforeValidationBoundsWorstField, workingAfterP5BoundsWorstField, workingSerializationReadyBoundsWorstField,
                freshPrefabBoundsWorstField, freshPrefabAfterValidationBoundsWorstField, freshPrefabSerializationReadyBoundsWorstField,
                freshBundleBoundsWorstField });
        report.rendererBoundsAllGatesPassed = true;
        report.rendererCount = reopened.GetComponentsInChildren<Renderer>(true).Length;
        report.animatorCount = reopened.GetComponentsInChildren<Animator>(true).Length;
        report.chaClothesCount = CountTypeByName(reopened, "ChaClothesComponent");
        report.chaAccessoryCount = CountTypeByName(reopened, "ChaAccessoryComponent");
        report.chaCustomHairCount = CountTypeByName(reopened, "ChaCustomHairComponent");
        report.implantCount = reopened.GetComponentsInChildren<BoneImplantProcess>(true).Length;
        report.dynamicBoneCount = reopened.GetComponentsInChildren<DynamicBone>(true).Length;
        Directory.CreateDirectory(Path.GetDirectoryName(job.reportPath));
        File.WriteAllText(job.reportPath, JsonUtility.ToJson(report, true) + Environment.NewLine, new UTF8Encoding(false));
        Debug.Log(PassMarker + bundlePath);
    }

    public static void AuditPostMaterial()
    {
        string postJobPath = FindArgument(PostMaterialJobArgument);
        PostMaterialJob post = LoadAndValidatePostMaterialJob(postJobPath);
        Job job = LoadAndValidateJob(post.componentJobPath);
        List<ImplantMapping> implants = LoadImplants(job);
        DynamicPlan dynamics = LoadDynamics(job, implants);
        List<MaterialMapping> materials = LoadMaterialMappings(post.materialMappingTsv, post.schema);

        GameObject accepted = AssetDatabase.LoadAssetAtPath<GameObject>(job.inputPrefabAsset);
        if (accepted == null) throw new InvalidOperationException("Accepted P4 prefab cannot be loaded for post-material audit.");
        Dictionary<string, Bounds> canonicalBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(accepted);
        string acceptedFingerprint;
        double acceptedBoundsDelta;
        string acceptedBoundsWorstField;
        GameObject acceptedValidation = UnityEngine.Object.Instantiate(accepted);
        acceptedValidation.name = job.expectedRootName;
        PrefabUtility.DisconnectPrefabInstance(acceptedValidation);
        try
        {
            ApplyAcceptedSkinnedRendererBounds(canonicalBounds, acceptedValidation);
            ValidateP4Input(acceptedValidation, job);
            Dictionary<string, Bounds> acceptedObservedBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(acceptedValidation);
            acceptedBoundsDelta = AssertBoundsWithinTolerance(
                canonicalBounds, acceptedObservedBounds,
                "Accepted P4 validation clone during post-material audit", out acceptedBoundsWorstField);
            acceptedFingerprint = P4PayloadFingerprint(acceptedValidation, canonicalBounds, accepted);
        }
        finally { UnityEngine.Object.DestroyImmediate(acceptedValidation); }

        AssetBundle bundle = AssetBundle.LoadFromFile(post.bundlePath);
        if (bundle == null) throw new InvalidOperationException("Post-material AssetBundle cannot be freshly reopened.");
        PostMaterialReport report = new PostMaterialReport();
        bool isV3 = post.schema == PostMaterialJobSchemaV3;
        if (isV3)
        {
            report.schema = "kkchara.unity.p5-post-material-components-audit-report.v3";
            report.status = "PASS_P5_GENERIC_COMPONENTS_AND_EXACT_MATERIAL_CLOSURE_FRESH_REOPEN_V003";
        }
        try
        {
            GameObject root = bundle.LoadAllAssets<GameObject>().SingleOrDefault(item => item != null && item.name == job.expectedRootName);
            if (root == null) throw new InvalidOperationException("Expected P5 root is missing from post-material AssetBundle.");
            Dictionary<string, Bounds> beforeValidationBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(root);
            string beforeValidationWorstField;
            double beforeValidationDelta = AssertBoundsWithinTolerance(
                canonicalBounds, beforeValidationBounds,
                "Post-material P5 bundle before validation", out beforeValidationWorstField);
            ValidateP5(root, job, implants, dynamics);
            Dictionary<string, Bounds> afterValidationBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(root);
            string afterValidationWorstField;
            double afterValidationDelta = AssertBoundsWithinTolerance(
                canonicalBounds, afterValidationBounds,
                "Post-material P5 bundle after validation", out afterValidationWorstField);
            string freshFingerprint = P4PayloadFingerprint(root, canonicalBounds, accepted);
            if (freshFingerprint != acceptedFingerprint)
                throw new InvalidOperationException("P4 geometry, rig, transforms, bounds, scale, or Cha component payload changed during P5/material processing.");
            ValidateMaterialMappings(root, materials);

            report.componentJob = post.componentJobPath;
            report.rootPolicy = job.rootPolicy;
            report.bundle = post.bundlePath;
            report.bundleSha256 = Sha256(post.bundlePath);
            report.p4PayloadFingerprint = freshFingerprint;
            report.runtimeComponentFingerprint = RuntimeFingerprint(root);
            report.canonicalRendererBoundsFingerprint = CanonicalBoundsFingerprint(canonicalBounds);
            report.canonicalRendererBoundsCount = canonicalBounds.Count;
            report.rendererBoundsMaxAbsDeltaAcceptedP4 = acceptedBoundsDelta;
            report.rendererBoundsMaxAbsDeltaFreshBundle = MaxOf(beforeValidationDelta, afterValidationDelta);
            report.rendererBoundsMaxAbsDeltaOverall = MaxOf(
                acceptedBoundsDelta, beforeValidationDelta, afterValidationDelta);
            report.rendererBoundsWorstField = WorstFieldOf(
                new[] { acceptedBoundsDelta, beforeValidationDelta, afterValidationDelta },
                new[] { acceptedBoundsWorstField, beforeValidationWorstField, afterValidationWorstField });
            report.rendererBoundsAllGatesPassed = true;
            report.rendererCount = root.GetComponentsInChildren<Renderer>(true).Length;
            report.animatorCount = root.GetComponentsInChildren<Animator>(true).Length;
            report.chaClothesCount = CountTypeByName(root, "ChaClothesComponent");
            report.chaAccessoryCount = CountTypeByName(root, "ChaAccessoryComponent");
            report.chaCustomHairCount = CountTypeByName(root, "ChaCustomHairComponent");
            report.implantCount = root.GetComponentsInChildren<BoneImplantProcess>(true).Length;
            report.dynamicBoneCount = root.GetComponentsInChildren<DynamicBone>(true).Length;
            report.materialSlotCount = materials.Count;
        }
        finally
        {
            bundle.Unload(true);
        }
        if (File.Exists(post.reportPath)) throw new InvalidOperationException("Refusing to overwrite a post-material audit report.");
        Directory.CreateDirectory(Path.GetDirectoryName(post.reportPath));
        File.WriteAllText(post.reportPath, JsonUtility.ToJson(report, true) + Environment.NewLine, new UTF8Encoding(false));
        Debug.Log((isV3 ? PostMaterialPassMarkerV3 : PostMaterialPassMarker) + post.bundlePath);
    }

    public static void AuditPostExactJob(string postJobPath)
    {
        if (String.IsNullOrEmpty(postJobPath) || !File.Exists(postJobPath))
            throw new InvalidOperationException("Post-Exact component audit job is missing.");
        PostExactJob post = JsonUtility.FromJson<PostExactJob>(File.ReadAllText(postJobPath, Encoding.UTF8));
        if (post == null || post.schema != PostExactJobSchemaV4)
            throw new InvalidOperationException("Unsupported post-Exact component audit job.");
        ValidateFileHash(post.componentJobPath, post.componentJobSha256, "post-Exact component job");
        ValidateFileHash(post.bundlePath, post.bundleSha256, "post-Exact bundle");
        if (String.IsNullOrEmpty(post.reportPath) || File.Exists(post.reportPath))
            throw new InvalidOperationException("Post-Exact report path is missing or already exists.");

        Job job = LoadAndValidateJob(post.componentJobPath);
        List<ImplantMapping> implants = LoadImplants(job);
        DynamicPlan dynamics = LoadDynamics(job, implants);
        if (!File.Exists(job.reportPath)) throw new InvalidOperationException("Raw P5 build report is missing.");
        BuildFingerprintReport raw = JsonUtility.FromJson<BuildFingerprintReport>(File.ReadAllText(job.reportPath, Encoding.UTF8));
        if (raw == null || raw.status != "PASS_P5_COMPONENTS_NATIVE_CLR_FRESH_REOPEN_REQUIRES_EXACT_MATERIAL_CLOSURE" ||
            String.IsNullOrEmpty(raw.p4PayloadFingerprintFreshBundle) || String.IsNullOrEmpty(raw.runtimeComponentFingerprint) ||
            String.IsNullOrEmpty(raw.canonicalRendererBoundsFingerprint) || raw.canonicalRendererBoundsCount < 0 ||
            raw.derivedBoundsPolicy != DerivedBoundsPolicy || raw.derivedBoundsAbsoluteTolerance != DerivedBoundsAbsoluteTolerance ||
            Double.IsNaN(raw.rendererBoundsMaxAbsDeltaOverall) || Double.IsInfinity(raw.rendererBoundsMaxAbsDeltaOverall) ||
            raw.rendererBoundsMaxAbsDeltaOverall < 0.0d || raw.rendererBoundsMaxAbsDeltaOverall > DerivedBoundsAbsoluteTolerance ||
            String.IsNullOrEmpty(raw.rendererBoundsWorstField) || !raw.rendererBoundsAllGatesPassed)
            throw new InvalidOperationException("Raw P5 build report lacks its fingerprint closure.");

        GameObject accepted = AssetDatabase.LoadAssetAtPath<GameObject>(job.inputPrefabAsset);
        if (accepted == null) throw new InvalidOperationException("Accepted P4 prefab cannot be loaded for post-Exact audit.");
        Dictionary<string, Bounds> canonicalBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(accepted);
        string canonicalBoundsFingerprint = CanonicalBoundsFingerprint(canonicalBounds);
        if (canonicalBoundsFingerprint != raw.canonicalRendererBoundsFingerprint ||
            canonicalBounds.Count != raw.canonicalRendererBoundsCount)
            throw new InvalidOperationException("Accepted P4 canonical renderer-bounds authority changed before post-Exact audit.");
        string acceptedCollider;
        double acceptedBoundsDelta;
        string acceptedBoundsWorstField;
        GameObject acceptedValidation = UnityEngine.Object.Instantiate(accepted);
        acceptedValidation.name = job.expectedRootName;
        PrefabUtility.DisconnectPrefabInstance(acceptedValidation);
        try
        {
            ApplyAcceptedSkinnedRendererBounds(canonicalBounds, acceptedValidation);
            ValidateP4Input(acceptedValidation, job);
            Dictionary<string, Bounds> acceptedObservedBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(acceptedValidation);
            acceptedBoundsDelta = AssertBoundsWithinTolerance(canonicalBounds, acceptedObservedBounds,
                "Accepted P4 validation clone during post-Exact audit", out acceptedBoundsWorstField);
            acceptedCollider = DynamicBoneColliderFingerprint(acceptedValidation);
        }
        finally { UnityEngine.Object.DestroyImmediate(acceptedValidation); }

        AssetBundle bundle = AssetBundle.LoadFromFile(post.bundlePath);
        if (bundle == null) throw new InvalidOperationException("Post-Exact AssetBundle cannot be freshly reopened.");
        PostExactReport report = new PostExactReport();
        try
        {
            GameObject root = bundle.LoadAllAssets<GameObject>().SingleOrDefault(item => item != null && item.name == job.expectedRootName);
            if (root == null) throw new InvalidOperationException("Expected P5 root is missing from post-Exact AssetBundle.");
            Dictionary<string, Bounds> beforeValidationBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(root);
            string beforeValidationWorstField;
            double beforeValidationDelta = AssertBoundsWithinTolerance(
                canonicalBounds, beforeValidationBounds,
                "Post-Exact P5 bundle before validation", out beforeValidationWorstField);
            ValidateP5(root, job, implants, dynamics);
            Dictionary<string, Bounds> afterValidationBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(root);
            string afterValidationWorstField;
            double afterValidationDelta = AssertBoundsWithinTolerance(
                canonicalBounds, afterValidationBounds,
                "Post-Exact P5 bundle after validation", out afterValidationWorstField);
            string p4 = P4PayloadFingerprint(root, canonicalBounds, accepted);
            string runtime = RuntimeFingerprint(root);
            string collider = DynamicBoneColliderFingerprint(root);
            if (p4 != raw.p4PayloadFingerprintFreshBundle)
                throw new InvalidOperationException("Post-Exact save changed the accepted P4 structural payload.");
            if (runtime != raw.runtimeComponentFingerprint)
                throw new InvalidOperationException("Post-Exact save changed the native P5 runtime component payload.");
            if (collider != acceptedCollider)
                throw new InvalidOperationException("Post-Exact save changed a legitimate DynamicBoneCollider payload.");
            report.componentJob = post.componentJobPath;
            report.rootPolicy = job.rootPolicy;
            report.bundle = post.bundlePath;
            report.bundleSha256 = Sha256(post.bundlePath);
            report.p4PayloadFingerprintRawP5 = raw.p4PayloadFingerprintFreshBundle;
            report.p4PayloadFingerprintPostExact = p4;
            report.runtimeComponentFingerprintRawP5 = raw.runtimeComponentFingerprint;
            report.runtimeComponentFingerprintPostExact = runtime;
            report.dynamicBoneColliderFingerprintAcceptedP4 = acceptedCollider;
            report.dynamicBoneColliderFingerprintPostExact = collider;
            report.canonicalRendererBoundsFingerprintRawP5 = raw.canonicalRendererBoundsFingerprint;
            report.canonicalRendererBoundsFingerprintAcceptedP4 = canonicalBoundsFingerprint;
            report.canonicalRendererBoundsCount = canonicalBounds.Count;
            report.canonicalRendererBoundsAuthorityPreserved = true;
            report.rendererBoundsMaxAbsDeltaAcceptedP4 = acceptedBoundsDelta;
            report.rendererBoundsMaxAbsDeltaPostExactBundle = MaxOf(beforeValidationDelta, afterValidationDelta);
            report.rendererBoundsMaxAbsDeltaOverall = MaxOf(
                acceptedBoundsDelta, beforeValidationDelta, afterValidationDelta);
            report.rendererBoundsWorstField = WorstFieldOf(
                new[] { acceptedBoundsDelta, beforeValidationDelta, afterValidationDelta },
                new[] { acceptedBoundsWorstField, beforeValidationWorstField, afterValidationWorstField });
            report.rendererBoundsAllGatesPassed = true;
            report.rendererCount = root.GetComponentsInChildren<Renderer>(true).Length;
            report.animatorCount = root.GetComponentsInChildren<Animator>(true).Length;
            report.chaClothesCount = CountTypeByName(root, "ChaClothesComponent");
            report.chaAccessoryCount = CountTypeByName(root, "ChaAccessoryComponent");
            report.chaCustomHairCount = CountTypeByName(root, "ChaCustomHairComponent");
            report.implantCount = root.GetComponentsInChildren<BoneImplantProcess>(true).Length;
            report.dynamicBoneCount = root.GetComponentsInChildren<DynamicBone>(true).Length;
        }
        finally { bundle.Unload(true); }
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(post.reportPath)));
        File.WriteAllText(post.reportPath, JsonUtility.ToJson(report, true) + Environment.NewLine, new UTF8Encoding(false));
        Debug.Log(PostExactPassMarkerV4 + post.bundlePath);
    }

    private static PostMaterialJob LoadAndValidatePostMaterialJob(string path)
    {
        if (String.IsNullOrEmpty(path) || !File.Exists(path)) throw new InvalidOperationException("Post-material audit job is missing.");
        PostMaterialJob post = JsonUtility.FromJson<PostMaterialJob>(File.ReadAllText(path, Encoding.UTF8));
        if (post == null || (post.schema != PostMaterialJobSchemaV2 && post.schema != PostMaterialJobSchemaV3))
            throw new InvalidOperationException("Unsupported post-material audit job.");
        ValidateFileHash(post.componentJobPath, post.componentJobSha256, "component job");
        ValidateFileHash(post.bundlePath, post.bundleSha256, "post-material bundle");
        ValidateFileHash(post.materialMappingTsv, post.materialMappingSha256, "material mapping");
        if (String.IsNullOrEmpty(post.reportPath)) throw new InvalidOperationException("Post-material report path is missing.");
        return post;
    }

    private static List<MaterialMapping> LoadMaterialMappings(string path, string schema)
    {
        List<MaterialMapping> rows = new List<MaterialMapping>();
        HashSet<string> identities = new HashSet<string>(StringComparer.Ordinal);
        foreach (string raw in File.ReadAllLines(path, Encoding.UTF8))
        {
            string line = raw.Trim();
            if (line.Length == 0 || line.StartsWith("#", StringComparison.Ordinal)) continue;
            string[] parts = line.Split('\t');
            int slot;
            if (schema == PostMaterialJobSchemaV3)
            {
                if (parts.Length != 6 || parts.Any(String.IsNullOrEmpty) ||
                    (parts[1] != "SkinnedMeshRenderer" && parts[1] != "MeshRenderer") ||
                    !Int32.TryParse(parts[2], NumberStyles.Integer, CultureInfo.InvariantCulture, out slot) ||
                    slot < 0 || !identities.Add(parts[0] + "\t" + parts[1] + "\t" + slot))
                    throw new InvalidOperationException("Invalid or duplicate V3 material mapping: " + line);
                rows.Add(new MaterialMapping {
                    RendererPath = NormalizeLocalPath(parts[0]), RendererKind = parts[1], Slot = slot,
                    MaterialName = parts[3], SemanticMaterialId = parts[4], MainTextureName = parts[5]
                });
            }
            else
            {
                if (parts.Length != 4 || parts.Any(String.IsNullOrEmpty) || !Int32.TryParse(parts[1], NumberStyles.Integer, CultureInfo.InvariantCulture, out slot) || slot < 0 || !identities.Add(parts[0] + "\t" + slot))
                    throw new InvalidOperationException("Invalid or duplicate material mapping: " + line);
                rows.Add(new MaterialMapping { RendererName = parts[0], Slot = slot, MaterialName = parts[2], MainTextureName = parts[3] });
            }
        }
        if (rows.Count == 0) throw new InvalidOperationException("Material mapping is empty.");
        return rows;
    }

    private static void ValidateMaterialMappings(GameObject root, List<MaterialMapping> rows)
    {
        Dictionary<string, Renderer> renderers = root.GetComponentsInChildren<Renderer>(true)
            .GroupBy(item => item.gameObject.name, StringComparer.Ordinal)
            .ToDictionary(group => group.Key, group => group.Count() == 1 ? group.Single() : null, StringComparer.Ordinal);
        foreach (MaterialMapping row in rows)
        {
            Renderer renderer = null;
            if (!String.IsNullOrEmpty(row.RendererPath))
            {
                Transform owner = Resolve(root.transform, row.RendererPath);
                renderer = row.RendererKind == "SkinnedMeshRenderer"
                    ? (Renderer)owner.GetComponent<SkinnedMeshRenderer>()
                    : (Renderer)owner.GetComponent<MeshRenderer>();
                if (renderer == null || renderer.GetType().Name != row.RendererKind)
                    throw new InvalidOperationException("Material Renderer kind/path does not resolve: " + row.RendererKind + " " + row.RendererPath);
            }
            else if (!renderers.TryGetValue(row.RendererName, out renderer) || renderer == null)
            {
                throw new InvalidOperationException("Material renderer name is missing or ambiguous: " + row.RendererName);
            }
            if (renderer.sharedMaterials == null || row.Slot >= renderer.sharedMaterials.Length)
                throw new InvalidOperationException("Material slot is outside Renderer closure: " + (row.RendererPath ?? row.RendererName));
            Material material = renderer.sharedMaterials[row.Slot];
            Texture texture = material == null ? null : material.mainTexture;
            if (material == null || material.name != row.MaterialName || texture == null || texture.name != row.MainTextureName)
                throw new InvalidOperationException("Material/MainTex closure changed: " + (row.RendererPath ?? row.RendererName) + "[" + row.Slot + "]");
        }
    }

    private static string NormalizeLocalPath(string path)
    {
        string value = (path ?? String.Empty).Replace('\\', '/').Trim('/');
        if (value.Length == 0 || value == "." || value.Split('/').Any(part => part.Length == 0 || part == "." || part == ".."))
            throw new InvalidOperationException("Unsafe local Renderer path: " + path);
        return value;
    }

    private static Job LoadAndValidateJob(string path)
    {
        if (String.IsNullOrEmpty(path) || !File.Exists(path)) throw new InvalidOperationException("P5 job is missing.");
        Job job = JsonUtility.FromJson<Job>(File.ReadAllText(path, Encoding.UTF8));
        if (job == null || job.schema != JobSchema || job.stage != "P5_COMPONENTS_RAW" || job.packageAllowed || job.deployAllowed)
            throw new InvalidOperationException("Unsupported or unsafe P5 components job.");
        if (job.rootPolicy != "DYNAMIC_SUBSET_OF_IMPLANTS" && job.rootPolicy != "SELF_CONTAINED_NO_IMPLANTS")
            throw new InvalidOperationException("Unsupported P5 root policy.");
        if (job.expectedRendererCount <= 0 || job.expectedAnimatorCount < 0 || job.expectedChaClothesCount < 0 ||
            job.expectedChaAccessoryCount < 0 || job.expectedChaCustomHairCount < 0 || job.expectedImplantCount < 0 ||
            job.expectedDynamicBoneCount < 0)
            throw new InvalidOperationException("P5 inventory contract is invalid.");
        foreach (string value in new[] { job.inputPrefabAsset, job.implantSchemaAssemblyAsset, job.dynamicBoneSchemaAsset,
            job.dynamicBoneColliderSchemaAsset, job.generatedAssetFolder, job.outputPrefabAsset })
            if (String.IsNullOrEmpty(value) || !value.StartsWith("Assets/", StringComparison.Ordinal) || value.Contains(".."))
                throw new InvalidOperationException("Unsafe Unity asset path: " + value);
        if (!job.outputPrefabAsset.StartsWith(job.generatedAssetFolder + "/", StringComparison.Ordinal))
            throw new InvalidOperationException("Output prefab must be inside the new generated asset folder.");
        ValidateAssetHash(job.inputPrefabAsset, job.inputPrefabSha256, "input prefab");
        ValidateAssetHash(job.implantSchemaAssemblyAsset, job.implantSchemaAssemblySha256, "implant schema");
        ValidateAssetHash(job.dynamicBoneSchemaAsset, job.dynamicBoneSchemaSha256, "DynamicBone schema");
        ValidateAssetHash(job.dynamicBoneColliderSchemaAsset, job.dynamicBoneColliderSchemaSha256, "DynamicBoneCollider schema");
        ValidateFileHash(job.targetImplantRuntimeDll, job.targetImplantRuntimeDllSha256, "target implant runtime");
        ValidateFileHash(job.implantMappingTsv, job.implantMappingSha256, "implant mapping");
        ValidateFileHash(job.dynamicPlanJson, job.dynamicPlanSha256, "dynamic plan");
        string runtimeVersion = AssemblyName.GetAssemblyName(job.targetImplantRuntimeDll).Version.ToString();
        if (runtimeVersion != job.expectedImplantRuntimeAssemblyVersion)
            throw new InvalidOperationException("Target implant runtime version changed: " + runtimeVersion);
        if (typeof(BoneImplantProcess).FullName != "ModBoneImplantor.BoneImplantProcess" ||
            typeof(BoneImplantProcess).GetField("trfSrc") == null || typeof(BoneImplantProcess).GetField("trfDst") == null)
            throw new InvalidOperationException("BoneImplantProcess ABI is invalid.");
        if (typeof(DynamicBone).GetField("m_Root") == null || typeof(DynamicBone).GetField("m_notRolls") == null)
            throw new InvalidOperationException("DynamicBone ABI is invalid.");
        return job;
    }

    private static List<ImplantMapping> LoadImplants(Job job)
    {
        List<ImplantMapping> result = new List<ImplantMapping>();
        HashSet<string> sources = new HashSet<string>(StringComparer.Ordinal);
        foreach (string raw in File.ReadAllLines(job.implantMappingTsv, Encoding.UTF8))
        {
            string line = raw.Trim();
            if (line.Length == 0 || line.StartsWith("#", StringComparison.Ordinal)) continue;
            string[] parts = line.Split('\t');
            if (parts.Length != 3 || parts.Any(String.IsNullOrEmpty) || parts[1] == parts[2] || !sources.Add(parts[1]))
                throw new InvalidOperationException("Invalid or duplicate Implant row: " + line);
            result.Add(new ImplantMapping { OwnerPath = parts[0], SourcePath = parts[1], DestinationPath = parts[2] });
        }
        if (result.Count != job.expectedImplantCount) throw new InvalidOperationException("Implant count mismatch.");
        if (job.rootPolicy == "SELF_CONTAINED_NO_IMPLANTS" && result.Count != 0)
            throw new InvalidOperationException("Self-contained accessory policy forbids Implant components.");
        return result.OrderBy(item => item.OwnerPath, StringComparer.Ordinal).ThenBy(item => item.SourcePath, StringComparer.Ordinal).ToList();
    }

    private static DynamicPlan LoadDynamics(Job job, List<ImplantMapping> implants)
    {
        DynamicPlan plan = JsonUtility.FromJson<DynamicPlan>(File.ReadAllText(job.dynamicPlanJson, Encoding.UTF8));
        if (plan == null || plan.schema != DynamicSchema) throw new InvalidOperationException("Unsupported DynamicBone plan.");
        if (plan.dynamicBones == null) plan.dynamicBones = new DynamicRow[0];
        if (plan.dynamicBones.Length != job.expectedDynamicBoneCount) throw new InvalidOperationException("DynamicBone count mismatch.");
        HashSet<string> roots = new HashSet<string>(StringComparer.Ordinal);
        HashSet<string> implantSources = new HashSet<string>(implants.Select(item => item.SourcePath), StringComparer.Ordinal);
        foreach (DynamicRow row in plan.dynamicBones)
        {
            ValidateDynamicRow(row);
            if (!roots.Add(row.rootPath)) throw new InvalidOperationException("Duplicate DynamicBone root: " + row.rootPath);
            if (job.rootPolicy == "DYNAMIC_SUBSET_OF_IMPLANTS")
            {
                string implantRoot = String.IsNullOrEmpty(row.implantRootPath) ? row.rootPath : row.implantRootPath;
                if (!implantSources.Contains(implantRoot) || !implants.Any(item => item.SourcePath == implantRoot && item.OwnerPath == row.ownerPath))
                    throw new InvalidOperationException("Dynamic root/owner has no matching Implant: " + row.rootPath);
                if (!String.IsNullOrEmpty(row.implantRootPath))
                {
                    string name = row.rootPath.Split('/').Last();
                    if (row.rootPath != implantRoot + "/" + name || !implantRoot.EndsWith("/__kk_aux_affine__" + name, StringComparison.Ordinal))
                        throw new InvalidOperationException("Dynamic affine root is not the physical child of its fixed helper: " + row.rootPath);
                }
            }
            else if (!String.IsNullOrEmpty(row.implantRootPath))
                throw new InvalidOperationException("Self-contained dynamics cannot declare an implant root.");
        }
        return plan;
    }

    private static void ValidateDynamicRow(DynamicRow row)
    {
        if (row == null || String.IsNullOrEmpty(row.ownerPath) || String.IsNullOrEmpty(row.rootPath) ||
            !Finite(row.updateRate) || !Finite(row.damping) || !Finite(row.elasticity) || !Finite(row.stiffness) ||
            !Finite(row.inert) || !Finite(row.radius) || !Finite(row.endLength) || !Finite(row.distanceToObject) ||
            row.damping < 0f || row.damping > 1f || row.elasticity < 0f || row.elasticity > 1f ||
            row.stiffness < 0f || row.stiffness > 1f || row.inert < 0f || row.inert > 1f ||
            !ValidVector(row.endOffset) || !ValidVector(row.gravity) || !ValidVector(row.force) ||
            !ValidCurve(row.dampingDistrib) || !ValidCurve(row.elasticityDistrib) || !ValidCurve(row.stiffnessDistrib) ||
            !ValidCurve(row.inertDistrib) || !ValidCurve(row.radiusDistrib) ||
            !new[] { "None", "X", "Y", "Z" }.Contains(row.freezeAxis))
            throw new InvalidOperationException("Invalid DynamicBone row: " + (row == null ? "<null>" : row.rootPath));
        foreach (string[] paths in new[] { row.colliderPaths, row.exclusionPaths, row.notRollPaths })
            if (paths == null || paths.Any(String.IsNullOrEmpty) || paths.Distinct(StringComparer.Ordinal).Count() != paths.Length)
                throw new InvalidOperationException("Invalid DynamicBone path list: " + row.rootPath);
    }

    private static void ValidateP4Input(GameObject root, Job job)
    {
        if (root.name != job.expectedRootName) throw new InvalidOperationException("P4 root name changed.");
        ValidateInventory(root, job, false);
        if (root.GetComponentsInChildren<BoneImplantProcess>(true).Length != 0 || root.GetComponentsInChildren<DynamicBone>(true).Length != 0)
            throw new InvalidOperationException("P4 input already contains P5 runtime components.");
        foreach (SkinnedMeshRenderer renderer in root.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            if (renderer.sharedMesh == null || renderer.rootBone == null || renderer.bones == null || renderer.bones.Any(item => item == null) ||
                renderer.sharedMesh.bindposes.Length != renderer.bones.Length || renderer.sharedMaterials == null ||
                renderer.sharedMaterials.Length != renderer.sharedMesh.subMeshCount || renderer.sharedMaterials.Any(item => item == null))
                throw new InvalidOperationException("P4 SkinnedMeshRenderer closure failed: " + HierarchyPath(root.transform, renderer.transform));
    }

    private static void ValidateInventory(GameObject root, Job job, bool includeP5)
    {
        if (root.GetComponentsInChildren<Renderer>(true).Length != job.expectedRendererCount ||
            root.GetComponentsInChildren<Animator>(true).Length != job.expectedAnimatorCount ||
            CountTypeByName(root, "ChaClothesComponent") != job.expectedChaClothesCount ||
            CountTypeByName(root, "ChaAccessoryComponent") != job.expectedChaAccessoryCount ||
            CountTypeByName(root, "ChaCustomHairComponent") != job.expectedChaCustomHairCount)
            throw new InvalidOperationException("Renderer/Animator/Cha component inventory changed.");
        if (includeP5 && (root.GetComponentsInChildren<BoneImplantProcess>(true).Length != job.expectedImplantCount ||
            root.GetComponentsInChildren<DynamicBone>(true).Length != job.expectedDynamicBoneCount))
            throw new InvalidOperationException("P5 component inventory changed.");
    }

    private static void AddImplants(GameObject root, Job job, List<ImplantMapping> mappings)
    {
        foreach (ImplantMapping mapping in mappings)
        {
            Transform owner = Resolve(root.transform, mapping.OwnerPath);
            Transform source = Resolve(root.transform, mapping.SourcePath);
            Transform destination = Resolve(root.transform, mapping.DestinationPath);
            if (source.parent != destination) throw new InvalidOperationException("Implant destination is not the recorded P4 parent: " + mapping.SourcePath);
            if (!IsReferencedByRenderer(root, source)) throw new InvalidOperationException("Implant source is not used by a renderer: " + mapping.SourcePath);
            BoneImplantProcess component = owner.gameObject.AddComponent<BoneImplantProcess>();
            component.trfSrc = source;
            component.trfDst = destination;
            ValidateImplantMonoScript(component, job);
        }
    }

    private static void AddDynamicBones(GameObject root, Job job, DynamicPlan plan)
    {
        foreach (DynamicRow row in plan.dynamicBones)
        {
            Transform owner = Resolve(root.transform, row.ownerPath);
            DynamicBone component = owner.gameObject.AddComponent<DynamicBone>();
            component.m_Root = Resolve(root.transform, row.rootPath);
            ValidateAffineDynamicRoot(root, component.m_Root, row);
            component.m_UpdateRate = row.updateRate;
            component.m_Damping = row.damping;
            component.m_DampingDistrib = MakeCurve(row.dampingDistrib);
            component.m_Elasticity = row.elasticity;
            component.m_ElasticityDistrib = MakeCurve(row.elasticityDistrib);
            component.m_Stiffness = row.stiffness;
            component.m_StiffnessDistrib = MakeCurve(row.stiffnessDistrib);
            component.m_Inert = row.inert;
            component.m_InertDistrib = MakeCurve(row.inertDistrib);
            component.m_Radius = row.radius;
            component.m_RadiusDistrib = MakeCurve(row.radiusDistrib);
            component.m_EndLength = row.endLength;
            component.m_EndOffset = Vector(row.endOffset);
            component.m_Gravity = Vector(row.gravity);
            component.m_Force = Vector(row.force);
            component.m_Colliders = row.colliderPaths.Select(path => ResolveCollider(root.transform, path)).ToList();
            component.m_Exclusions = row.exclusionPaths.Select(path => Resolve(root.transform, path)).ToList();
            component.m_FreezeAxis = (DynamicBone.FreezeAxis)Enum.Parse(typeof(DynamicBone.FreezeAxis), row.freezeAxis, false);
            component.m_DistantDisable = row.distantDisable;
            component.m_ReferenceObject = String.IsNullOrEmpty(row.referenceObjectPath) ? null : Resolve(root.transform, row.referenceObjectPath);
            component.m_DistanceToObject = row.distanceToObject;
            component.m_notRolls = row.notRollPaths.Select(path => Resolve(root.transform, path)).ToList();
            ValidateDynamicMonoScript(component, job);
        }
    }

    private static void ValidateP5(GameObject root, Job job, List<ImplantMapping> implants, DynamicPlan dynamics)
    {
        ValidateInventory(root, job, true);
        Dictionary<string, ImplantMapping> expectedImplants = implants.ToDictionary(item => item.OwnerPath + "\t" + item.SourcePath, StringComparer.Ordinal);
        HashSet<string> actualImplants = new HashSet<string>(StringComparer.Ordinal);
        foreach (BoneImplantProcess component in root.GetComponentsInChildren<BoneImplantProcess>(true))
        {
            if (component == null || component.trfSrc == null || component.trfDst == null || !IsLocal(root.transform, component.transform) ||
                !IsLocal(root.transform, component.trfSrc) || !IsLocal(root.transform, component.trfDst))
                throw new InvalidOperationException("Implant contains a null or foreign reference.");
            string owner = HierarchyPath(root.transform, component.transform);
            string source = HierarchyPath(root.transform, component.trfSrc);
            string destination = HierarchyPath(root.transform, component.trfDst);
            ImplantMapping expected;
            string key = owner + "\t" + source;
            if (!expectedImplants.TryGetValue(key, out expected) || expected.DestinationPath != destination || !actualImplants.Add(key))
                throw new InvalidOperationException("Implant mapping changed: " + key + " -> " + destination);
            ValidateImplantMonoScript(component, job);
        }
        if (actualImplants.Count != expectedImplants.Count) throw new InvalidOperationException("Implant coverage is incomplete.");

        Dictionary<string, DynamicRow> expectedDynamics = dynamics.dynamicBones.ToDictionary(item => item.ownerPath + "\t" + item.rootPath, StringComparer.Ordinal);
        HashSet<string> actualDynamics = new HashSet<string>(StringComparer.Ordinal);
        foreach (DynamicBone component in root.GetComponentsInChildren<DynamicBone>(true))
        {
            if (component == null || component.m_Root == null || !IsLocal(root.transform, component.transform) || !IsLocal(root.transform, component.m_Root))
                throw new InvalidOperationException("DynamicBone contains a null or foreign owner/root.");
            string key = HierarchyPath(root.transform, component.transform) + "\t" + HierarchyPath(root.transform, component.m_Root);
            DynamicRow expected;
            if (!expectedDynamics.TryGetValue(key, out expected) || !actualDynamics.Add(key))
                throw new InvalidOperationException("Unexpected or duplicate DynamicBone: " + key);
            ValidateDynamicValues(root, component, expected);
            ValidateDynamicMonoScript(component, job);
        }
        if (actualDynamics.Count != expectedDynamics.Count) throw new InvalidOperationException("DynamicBone coverage is incomplete.");
    }

    private static void ValidateAffineDynamicRoot(GameObject root, Transform physical, DynamicRow row)
    {
        if (String.IsNullOrEmpty(row.implantRootPath)) return;
        Transform helper = Resolve(root.transform, row.implantRootPath);
        if (physical.parent != helper || !IsReferencedByRenderer(root, physical))
            throw new InvalidOperationException("Affine dynamic root parent or renderer coverage changed: " + row.rootPath);
    }

    private static void ValidateDynamicValues(GameObject root, DynamicBone value, DynamicRow expected)
    {
        ValidateAffineDynamicRoot(root, value.m_Root, expected);
        if (!Near(value.m_UpdateRate, expected.updateRate) || !Near(value.m_Damping, expected.damping) ||
            CurveIdentity(value.m_DampingDistrib) != CurveIdentity(MakeCurve(expected.dampingDistrib)) ||
            !Near(value.m_Elasticity, expected.elasticity) || CurveIdentity(value.m_ElasticityDistrib) != CurveIdentity(MakeCurve(expected.elasticityDistrib)) ||
            !Near(value.m_Stiffness, expected.stiffness) || CurveIdentity(value.m_StiffnessDistrib) != CurveIdentity(MakeCurve(expected.stiffnessDistrib)) ||
            !Near(value.m_Inert, expected.inert) || CurveIdentity(value.m_InertDistrib) != CurveIdentity(MakeCurve(expected.inertDistrib)) ||
            !Near(value.m_Radius, expected.radius) || CurveIdentity(value.m_RadiusDistrib) != CurveIdentity(MakeCurve(expected.radiusDistrib)) ||
            !Near(value.m_EndLength, expected.endLength) || Vector(value.m_EndOffset) != Vector(Vector(expected.endOffset)) ||
            Vector(value.m_Gravity) != Vector(Vector(expected.gravity)) || Vector(value.m_Force) != Vector(Vector(expected.force)) ||
            value.m_FreezeAxis.ToString() != expected.freezeAxis || value.m_DistantDisable != expected.distantDisable ||
            !Near(value.m_DistanceToObject, expected.distanceToObject) ||
            PathList(root, value.m_Colliders == null ? null : value.m_Colliders.Cast<Component>()) != String.Join(",", expected.colliderPaths) ||
            PathList(root, value.m_Exclusions) != String.Join(",", expected.exclusionPaths) ||
            PathList(root, value.m_notRolls) != String.Join(",", expected.notRollPaths) ||
            (value.m_ReferenceObject == null ? String.Empty : HierarchyPath(root.transform, value.m_ReferenceObject)) != (expected.referenceObjectPath ?? String.Empty))
            throw new InvalidOperationException("DynamicBone serialized field mismatch: " + expected.rootPath);
    }

    private static string ValidateBuiltBundle(string path, Job job, List<ImplantMapping> implants, DynamicPlan dynamics,
        string p4, string runtime, Dictionary<string, Bounds> canonicalSkinnedRendererBounds,
        out double boundsMaxAbsDelta, out string boundsWorstField, GameObject canonicalRoot)
    {
        AssetBundle bundle = AssetBundle.LoadFromFile(path);
        if (bundle == null) throw new InvalidOperationException("P5 bundle cannot be freshly reopened.");
        try
        {
            GameObject root = bundle.LoadAllAssets<GameObject>().SingleOrDefault(item => item != null && item.name == job.expectedRootName);
            if (root == null) throw new InvalidOperationException("Expected P5 root is missing from bundle.");
            Dictionary<string, Bounds> beforeValidationBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(root);
            string beforeValidationWorstField;
            double beforeValidationDelta = AssertBoundsWithinTolerance(
                canonicalSkinnedRendererBounds, beforeValidationBounds,
                "Fresh P5 bundle before validation", out beforeValidationWorstField);
            ValidateP5(root, job, implants, dynamics);
            Dictionary<string, Bounds> afterValidationBounds = CaptureSkinnedRendererBoundsBeforeMeshRead(root);
            string afterValidationWorstField;
            double afterValidationDelta = AssertBoundsWithinTolerance(
                canonicalSkinnedRendererBounds, afterValidationBounds,
                "Fresh P5 bundle after validation", out afterValidationWorstField);
            boundsMaxAbsDelta = MaxOf(beforeValidationDelta, afterValidationDelta);
            boundsWorstField = WorstFieldOf(
                new[] { beforeValidationDelta, afterValidationDelta },
                new[] { beforeValidationWorstField, afterValidationWorstField });
            string fresh = P4PayloadFingerprint(root, canonicalSkinnedRendererBounds, canonicalRoot);
            if (fresh != p4 || RuntimeFingerprint(root) != runtime)
                throw new InvalidOperationException("Fresh bundle changed P4 or P5 semantics.");
            return fresh;
        }
        finally { bundle.Unload(true); }
    }

    private static string CanonicalRotationValue(GameObject root, Transform actual, GameObject canonicalRoot)
    {
        string path = HierarchyPath(root.transform, actual);
        Transform expected = canonicalRoot.GetComponentsInChildren<Transform>(true)
            .Single(item => HierarchyPath(canonicalRoot.transform, item) == path);
        Quaternion a = actual.localRotation, e = expected.localRotation;
        double delta = KKCharaQuaternionRoundtripR044.Validate(
            new float[] { e.x, e.y, e.z, e.w }, new float[] { a.x, a.y, a.z, a.w });
        if (QuaternionValue(a) != QuaternionValue(e))
            Debug.Log("PASS_P5_QUATERNION_SERIALIZATION_ROUNDTRIP_R045 path=" + path + " maxComponentDelta=" + delta.ToString("R", CultureInfo.InvariantCulture));
        return QuaternionValue(e);
    }

    private static string P4PayloadFingerprint(GameObject root, Dictionary<string, Bounds> canonicalSkinnedRendererBounds, GameObject canonicalRoot)
    {
        return Sha256Text(P4PayloadIdentity(root, canonicalSkinnedRendererBounds, canonicalRoot));
    }

    private static string P4PayloadIdentity(GameObject root, Dictionary<string, Bounds> canonicalSkinnedRendererBounds, GameObject canonicalRoot)
    {
        StringBuilder text = new StringBuilder();
        // Preserve actual geometry and skin data through the existing P5 and
        // post-Exact reopen gates; the shared mesh fingerprint excludes materials.
        text.Append("MESH_CORE|").Append(KKCharaSb3P4UnityPrefabBridgeV008.MeshCorePayloadFingerprint(root)).AppendLine();
        foreach (Transform transform in root.GetComponentsInChildren<Transform>(true).OrderBy(item => HierarchyPath(root.transform, item), StringComparer.Ordinal))
            text.Append("T|").Append(HierarchyPath(root.transform, transform)).Append('|').Append(Vector(transform.localPosition)).Append('|')
                .Append(CanonicalRotationValue(root, transform, canonicalRoot)).Append('|').Append(Vector(transform.localScale)).AppendLine();
        foreach (Component component in root.GetComponentsInChildren<Component>(true)
            .Where(item => !(item is Transform) && !(item is BoneImplantProcess) && !(item is DynamicBone))
            .OrderBy(item => HierarchyPath(root.transform, item.transform), StringComparer.Ordinal)
            .ThenBy(item => item.GetType().FullName, StringComparer.Ordinal))
            text.Append("C|").Append(HierarchyPath(root.transform, component.transform)).Append('|').Append(component.GetType().FullName).AppendLine();
        foreach (Renderer renderer in root.GetComponentsInChildren<Renderer>(true).OrderBy(item => HierarchyPath(root.transform, item.transform), StringComparer.Ordinal))
        {
            text.Append("R|").Append(HierarchyPath(root.transform, renderer.transform)).Append('|').Append(renderer.GetType().FullName).Append('|')
                .Append(String.Join(",", renderer.sharedMaterials.Select(MaterialIdentity).ToArray()));
            SkinnedMeshRenderer skinned = renderer as SkinnedMeshRenderer;
            if (skinned != null)
            {
                string rendererPath = HierarchyPath(root.transform, skinned.transform);
                Bounds canonicalBounds;
                if (!canonicalSkinnedRendererBounds.TryGetValue(rendererPath, out canonicalBounds))
                    throw new InvalidOperationException("Canonical P4 localBounds snapshot is missing SkinnedMeshRenderer path: " + rendererPath);
                text.Append('|').Append(skinned.sharedMesh.name).Append('|').Append(skinned.sharedMesh.vertexCount).Append('|')
                    .Append(skinned.sharedMesh.subMeshCount).Append('|').Append(skinned.sharedMesh.bindposes.Length).Append('|')
                    .Append(HierarchyPath(root.transform, skinned.rootBone)).Append('|')
                    .Append(String.Join(",", skinned.bones.Select(item => HierarchyPath(root.transform, item)).ToArray())).Append('|')
                    .Append(BoundsVector(canonicalBounds.center)).Append('|').Append(BoundsVector(canonicalBounds.extents));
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

    private static Dictionary<string, Bounds> CaptureSkinnedRendererBoundsBeforeMeshRead(GameObject root)
    {
        Dictionary<string, Bounds> result = new Dictionary<string, Bounds>(StringComparer.Ordinal);
        foreach (SkinnedMeshRenderer renderer in root.GetComponentsInChildren<SkinnedMeshRenderer>(true))
        {
            string path = HierarchyPath(root.transform, renderer.transform);
            if (result.ContainsKey(path))
                throw new InvalidOperationException("Duplicate SkinnedMeshRenderer path while capturing accepted P4 localBounds: " + path);
            result.Add(path, KKCharaSb3P4UnityPrefabBridgeV008.ReadSerializedSkinnedBounds(renderer));
        }
        return result;
    }

    private static string CanonicalBoundsFingerprint(Dictionary<string, Bounds> boundsByPath)
    {
        StringBuilder text = new StringBuilder();
        foreach (KeyValuePair<string, Bounds> pair in boundsByPath.OrderBy(item => item.Key, StringComparer.Ordinal))
        {
            ValidateFiniteBounds(pair.Value, "Canonical P4 localBounds " + pair.Key);
            text.Append(pair.Key).Append('|')
                .Append(Float(pair.Value.center.x)).Append(',').Append(Float(pair.Value.center.y)).Append(',').Append(Float(pair.Value.center.z)).Append('|')
                .Append(Float(pair.Value.extents.x)).Append(',').Append(Float(pair.Value.extents.y)).Append(',').Append(Float(pair.Value.extents.z)).AppendLine();
        }
        return Sha256Text(text.ToString());
    }

    private static void ApplyAcceptedSkinnedRendererBounds(Dictionary<string, Bounds> acceptedBounds, GameObject targetRoot)
    {
        foreach (KeyValuePair<string, Bounds> pair in acceptedBounds)
        {
            SkinnedMeshRenderer target = Resolve(targetRoot.transform, pair.Key).GetComponent<SkinnedMeshRenderer>();
            if (target == null)
                throw new InvalidOperationException("SkinnedMeshRenderer path is missing while restoring accepted P4 localBounds: " + pair.Key);
            KKCharaSb3P4UnityPrefabBridgeV008.WriteSerializedSkinnedBounds(target, pair.Value);
            EditorUtility.SetDirty(target);
        }
    }

    private static double AssertBoundsWithinTolerance(Dictionary<string, Bounds> acceptedBounds,
        Dictionary<string, Bounds> actualBounds, string stage, out string worstField)
    {
        if (acceptedBounds.Count != actualBounds.Count)
            throw new InvalidOperationException(stage + " changed bounds path count: expected=" +
                acceptedBounds.Count.ToString(CultureInfo.InvariantCulture) + " actual=" +
                actualBounds.Count.ToString(CultureInfo.InvariantCulture));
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
                throw new InvalidOperationException(stage + " is missing bounds path: " + pair.Key);
            ValidateFiniteBounds(pair.Value, stage + " expected " + pair.Key);
            ValidateFiniteBounds(actual, stage + " actual " + pair.Key);
            AccumulateBoundsDelta(pair.Value.center.x, actual.center.x, stage, pair.Key + ".center.x", ref maxDelta, ref worstField);
            AccumulateBoundsDelta(pair.Value.center.y, actual.center.y, stage, pair.Key + ".center.y", ref maxDelta, ref worstField);
            AccumulateBoundsDelta(pair.Value.center.z, actual.center.z, stage, pair.Key + ".center.z", ref maxDelta, ref worstField);
            AccumulateBoundsDelta(pair.Value.extents.x, actual.extents.x, stage, pair.Key + ".extents.x", ref maxDelta, ref worstField);
            AccumulateBoundsDelta(pair.Value.extents.y, actual.extents.y, stage, pair.Key + ".extents.y", ref maxDelta, ref worstField);
            AccumulateBoundsDelta(pair.Value.extents.z, actual.extents.z, stage, pair.Key + ".extents.z", ref maxDelta, ref worstField);
        }
        foreach (string key in actualBounds.Keys)
            if (!acceptedBounds.ContainsKey(key))
                throw new InvalidOperationException(stage + " contains an extra bounds path: " + key);
        return Math.Max(0.0d, maxDelta);
    }

    private static void ValidateFiniteBounds(Bounds value, string label)
    {
        float[] components = { value.center.x, value.center.y, value.center.z,
            value.extents.x, value.extents.y, value.extents.z };
        if (components.Any(item => Single.IsNaN(item) || Single.IsInfinity(item)))
            throw new InvalidOperationException(label + " contains NaN or Infinity.");
        if (value.extents.x < 0.0f || value.extents.y < 0.0f || value.extents.z < 0.0f)
            throw new InvalidOperationException(label + " contains a negative Bounds extent.");
    }

    private static void AccumulateBoundsDelta(float expected, float actual, string stage, string field,
        ref double maxDelta, ref string worstField)
    {
        double delta = Math.Abs((double)expected - (double)actual);
        if (Double.IsNaN(delta) || Double.IsInfinity(delta))
            throw new InvalidOperationException(stage + " produced a non-finite bounds delta at " + field + ".");
        if (delta > DerivedBoundsAbsoluteTolerance)
            throw new InvalidOperationException(stage + " exceeded the fixed absolute 0.001 bounds tolerance at " + field +
                ": delta=" + delta.ToString("R", CultureInfo.InvariantCulture));
        if (delta > maxDelta)
        {
            maxDelta = delta;
            worstField = stage + ":" + field;
        }
    }

    private static double MaxOf(params double[] values)
    {
        if (values == null || values.Length == 0)
            throw new InvalidOperationException("Cannot compute an empty P5 bounds-delta maximum.");
        return values.Max();
    }

    private static string WorstFieldOf(double[] deltas, string[] fields)
    {
        if (deltas == null || fields == null || deltas.Length == 0 || deltas.Length != fields.Length)
            throw new InvalidOperationException("P5 bounds worst-field inputs are invalid.");
        int index = 0;
        for (int current = 1; current < deltas.Length; current++)
            if (deltas[current] > deltas[index]) index = current;
        return fields[index];
    }

    private static string RuntimeFingerprint(GameObject root)
    {
        StringBuilder text = new StringBuilder();
        foreach (BoneImplantProcess value in root.GetComponentsInChildren<BoneImplantProcess>(true)
            .OrderBy(item => HierarchyPath(root.transform, item.transform), StringComparer.Ordinal)
            .ThenBy(item => HierarchyPath(root.transform, item.trfSrc), StringComparer.Ordinal))
            text.Append("I|").Append(HierarchyPath(root.transform, value.transform)).Append('|')
                .Append(HierarchyPath(root.transform, value.trfSrc)).Append('|').Append(HierarchyPath(root.transform, value.trfDst)).AppendLine();
        foreach (DynamicBone value in root.GetComponentsInChildren<DynamicBone>(true)
            .OrderBy(item => HierarchyPath(root.transform, item.transform), StringComparer.Ordinal)
            .ThenBy(item => HierarchyPath(root.transform, item.m_Root), StringComparer.Ordinal))
            text.Append("D|").Append(HierarchyPath(root.transform, value.transform)).Append('|').Append(HierarchyPath(root.transform, value.m_Root)).Append('|')
                .Append(Float(value.m_UpdateRate)).Append('|').Append(Float(value.m_Damping)).Append('|').Append(CurveIdentity(value.m_DampingDistrib)).Append('|')
                .Append(Float(value.m_Elasticity)).Append('|').Append(CurveIdentity(value.m_ElasticityDistrib)).Append('|')
                .Append(Float(value.m_Stiffness)).Append('|').Append(CurveIdentity(value.m_StiffnessDistrib)).Append('|')
                .Append(Float(value.m_Inert)).Append('|').Append(CurveIdentity(value.m_InertDistrib)).Append('|')
                .Append(Float(value.m_Radius)).Append('|').Append(CurveIdentity(value.m_RadiusDistrib)).Append('|')
                .Append(Float(value.m_EndLength)).Append('|').Append(Vector(value.m_EndOffset)).Append('|').Append(Vector(value.m_Gravity)).Append('|')
                .Append(Vector(value.m_Force)).Append('|').Append(PathList(root, value.m_Colliders == null ? null : value.m_Colliders.Cast<Component>())).Append('|')
                .Append(PathList(root, value.m_Exclusions)).Append('|').Append(value.m_FreezeAxis).Append('|').Append(value.m_DistantDisable).Append('|')
                .Append(value.m_ReferenceObject == null ? String.Empty : HierarchyPath(root.transform, value.m_ReferenceObject)).Append('|')
                .Append(Float(value.m_DistanceToObject)).Append('|').Append(PathList(root, value.m_notRolls)).AppendLine();
        return Sha256Text(text.ToString());
    }

    private static string DynamicBoneColliderFingerprint(GameObject root)
    {
        StringBuilder text = new StringBuilder();
        foreach (Component component in root.GetComponentsInChildren<Component>(true)
            .Where(item => item != null && item.GetType().Name == "DynamicBoneCollider")
            .OrderBy(item => HierarchyPath(root.transform, item.transform), StringComparer.Ordinal)
            .ThenBy(item => item.GetType().FullName, StringComparer.Ordinal))
            text.Append("DBC|").Append(HierarchyPath(root.transform, component.transform)).Append('|')
                .Append(component.GetType().FullName).Append('|').Append(PublicFieldIdentity(root, component)).AppendLine();
        return Sha256Text(text.ToString());
    }

    private static string PublicFieldIdentity(GameObject root, Component component)
    {
        List<string> rows = new List<string>();
        foreach (FieldInfo field in component.GetType().GetFields(BindingFlags.Instance | BindingFlags.Public).OrderBy(item => item.Name, StringComparer.Ordinal))
            rows.Add(field.Name + "=" + ValueIdentity(root, field.GetValue(component)));
        return String.Join(";", rows.ToArray());
    }

    private static string ValueIdentity(GameObject root, object value)
    {
        if (value == null) return "<null>";
        Transform transform = value as Transform;
        if (transform != null) return "T:" + HierarchyPath(root.transform, transform);
        Component component = value as Component;
        if (component != null) return "C:" + component.GetType().FullName + ":" + HierarchyPath(root.transform, component.transform);
        Material material = value as Material;
        if (material != null) return "M:" + material.name;
        Texture texture = value as Texture;
        if (texture != null) return "X:" + texture.name;
        UnityEngine.Object unityObject = value as UnityEngine.Object;
        if (unityObject != null) return "O:" + unityObject.GetType().FullName + ":" + unityObject.name;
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

    private static void ValidateImplantMonoScript(BoneImplantProcess component, Job job)
    {
        MonoScript script = MonoScript.FromMonoBehaviour(component);
        Type type = script == null ? null : script.GetClass();
        string path = script == null ? String.Empty : AssetDatabase.GetAssetPath(script);
        if (script == null || type == null || type.FullName != "ModBoneImplantor.BoneImplantProcess" ||
            type.Assembly.GetName().Name != "ModBoneImplantor" || (!String.IsNullOrEmpty(path) && path != job.implantSchemaAssemblyAsset))
            throw new InvalidOperationException("BoneImplantProcess MonoScript identity is invalid.");
    }

    private static void ValidateDynamicMonoScript(DynamicBone component, Job job)
    {
        MonoScript script = MonoScript.FromMonoBehaviour(component);
        Type type = script == null ? null : script.GetClass();
        string path = script == null ? String.Empty : AssetDatabase.GetAssetPath(script);
        if (script == null || type == null || type.Name != "DynamicBone" || (!String.IsNullOrEmpty(path) && path != job.dynamicBoneSchemaAsset))
            throw new InvalidOperationException("DynamicBone MonoScript identity is invalid.");
    }

    private static DynamicBoneCollider ResolveCollider(Transform root, string path)
    {
        Transform transform = Resolve(root, path);
        DynamicBoneCollider[] values = transform.GetComponents<DynamicBoneCollider>();
        if (values.Length != 1) throw new InvalidOperationException("DynamicBoneCollider path is not unique: " + path);
        return values[0];
    }

    private static Transform Resolve(Transform root, string path)
    {
        if (path == ".") return root;
        Transform value = root.Find(path);
        if (value == null) throw new InvalidOperationException("Local Transform path does not resolve: " + path);
        return value;
    }

    private static bool IsReferencedByRenderer(GameObject root, Transform source)
    {
        foreach (SkinnedMeshRenderer renderer in root.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            foreach (Transform bone in renderer.bones)
                if (bone == source || IsDescendantOf(bone, source)) return true;
        return false;
    }

    private static bool IsDescendantOf(Transform value, Transform ancestor)
    {
        Transform current = value;
        while (current != null) { if (current == ancestor) return true; current = current.parent; }
        return false;
    }

    private static bool IsLocal(Transform root, Transform value)
    {
        if (value == null) return false;
        Transform current = value;
        while (current != null) { if (current == root) return true; current = current.parent; }
        return false;
    }

    private static int CountTypeByName(GameObject root, string typeName)
    {
        return root.GetComponentsInChildren<MonoBehaviour>(true).Count(item => item != null && item.GetType().Name == typeName);
    }

    private static AnimationCurve MakeCurve(CurvePlan plan)
    {
        Keyframe[] keys = plan.keys.Select(item => new Keyframe(item.time, item.value, item.inTangent, item.outTangent)).ToArray();
        AnimationCurve curve = new AnimationCurve(keys);
        curve.preWrapMode = (WrapMode)Enum.Parse(typeof(WrapMode), plan.preWrapMode, false);
        curve.postWrapMode = (WrapMode)Enum.Parse(typeof(WrapMode), plan.postWrapMode, false);
        return curve;
    }

    private static bool ValidCurve(CurvePlan plan)
    {
        if (plan == null || plan.keys == null) return false;
        float previous = Single.NegativeInfinity;
        foreach (CurveKey key in plan.keys)
        {
            if (key == null || !Finite(key.time) || !Finite(key.value) || !Finite(key.inTangent) || !Finite(key.outTangent) || key.time <= previous) return false;
            previous = key.time;
        }
        try { Enum.Parse(typeof(WrapMode), plan.preWrapMode, false); Enum.Parse(typeof(WrapMode), plan.postWrapMode, false); }
        catch { return false; }
        return true;
    }

    private static string CurveIdentity(AnimationCurve curve)
    {
        if (curve == null) return "<null>";
        return curve.preWrapMode + "/" + curve.postWrapMode + "/" + String.Join(",", curve.keys.Select(key =>
            Float(key.time) + ":" + Float(key.value) + ":" + Float(key.inTangent) + ":" + Float(key.outTangent)).ToArray());
    }

    private static Vector3 Vector(float[] value) { return new Vector3(value[0], value[1], value[2]); }
    private static bool ValidVector(float[] value) { return value != null && value.Length == 3 && value.All(Finite); }
    private static bool Finite(float value) { return !Single.IsNaN(value) && !Single.IsInfinity(value); }
    private static bool Near(float a, float b) { return Math.Abs(a - b) <= 0.00001f; }
    private static string Float(float value) { return value.ToString("R", CultureInfo.InvariantCulture); }
    private static string Vector(Vector3 value) { return value.x.ToString("F5", CultureInfo.InvariantCulture) + "," + value.y.ToString("F5", CultureInfo.InvariantCulture) + "," + value.z.ToString("F5", CultureInfo.InvariantCulture); }
    private static string BoundsVector(Vector3 value) { return value.x.ToString("F6", CultureInfo.InvariantCulture) + "," + value.y.ToString("F6", CultureInfo.InvariantCulture) + "," + value.z.ToString("F6", CultureInfo.InvariantCulture); }
    private static string QuaternionValue(Quaternion value) { Quaternion q = value.w < 0 ? new Quaternion(-value.x, -value.y, -value.z, -value.w) : value; return q.x.ToString("F5", CultureInfo.InvariantCulture) + "," + q.y.ToString("F5", CultureInfo.InvariantCulture) + "," + q.z.ToString("F5", CultureInfo.InvariantCulture) + "," + q.w.ToString("F5", CultureInfo.InvariantCulture); }

    private static string PathList<T>(GameObject root, IEnumerable<T> values) where T : Component
    {
        if (values == null) return String.Empty;
        return String.Join(",", values.Select(item => item == null ? "<null>" : HierarchyPath(root.transform, item.transform)).ToArray());
    }

    private static string MaterialIdentity(Material value) { return value == null ? "<null>" : value.name; }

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

    private static void ValidateAssetHash(string asset, string expected, string label)
    {
        string path = AssetAbsolutePath(asset);
        if (!File.Exists(path) || Sha256(path) != expected.ToUpperInvariant()) throw new InvalidOperationException(label + " hash changed.");
    }

    private static void ValidateFileHash(string path, string expected, string label)
    {
        if (String.IsNullOrEmpty(path) || !File.Exists(path) || Sha256(path) != expected.ToUpperInvariant())
            throw new InvalidOperationException(label + " hash changed or is missing.");
    }

    private static string FindArgument(string name)
    {
        string[] args = Environment.GetCommandLineArgs();
        for (int index = 0; index + 1 < args.Length; index++) if (args[index] == name) return Path.GetFullPath(args[index + 1]);
        throw new InvalidOperationException("Missing Unity command-line argument: " + name);
    }

    private static string ProjectRoot() { return Path.GetFullPath(Path.Combine(Application.dataPath, "..")); }
    private static string AssetAbsolutePath(string asset) { return Path.GetFullPath(Path.Combine(ProjectRoot(), asset.Replace('/', Path.DirectorySeparatorChar))); }

    private static string NormalizeBundleName(string value)
    {
        string normalized = value.Replace('\\', '/').TrimStart('/');
        if (normalized.Contains("..") || normalized.Length == 0) throw new InvalidOperationException("Unsafe bundleRelativePath.");
        return normalized;
    }

    private static void RefuseToOverwrite(Job job)
    {
        string bundle = Path.GetFullPath(Path.Combine(job.outputRoot, job.bundleRelativePath));
        if (AssetDatabase.IsValidFolder(job.generatedAssetFolder) || File.Exists(AssetAbsolutePath(job.outputPrefabAsset)) ||
            Directory.Exists(job.outputRoot) || File.Exists(bundle) || File.Exists(job.reportPath))
            throw new InvalidOperationException("Refusing to overwrite an existing P5 output; create a new version.");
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

    private static string Sha256(string path)
    {
        using (SHA256 algorithm = SHA256.Create())
        using (FileStream stream = File.OpenRead(path)) return BitConverter.ToString(algorithm.ComputeHash(stream)).Replace("-", String.Empty);
    }

    private static string Sha256Text(string value)
    {
        using (SHA256 algorithm = SHA256.Create()) return BitConverter.ToString(algorithm.ComputeHash(Encoding.UTF8.GetBytes(value))).Replace("-", String.Empty);
    }
}
