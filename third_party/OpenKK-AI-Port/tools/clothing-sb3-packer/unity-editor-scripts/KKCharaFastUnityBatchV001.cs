#pragma warning disable 0649 // JsonUtility-populated DTO fields are intentionally assigned by reflection.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using Stopwatch = System.Diagnostics.Stopwatch;
using System.Text;
using System.Threading;
using UnityEditor;
using UnityEngine;

public static class KKCharaFastUnityBatchV001
{
    private const string ManifestSchema = "kkchara.fast-pipeline.unity-batch.v1";
    private const string ReportStatus = "PASS_FAST_PIPELINE_UNITY_BATCH_V001";
    private const string ReadyMarker = "READY_FAST_PIPELINE_UNITY_RAW_P5_V001";
    private const string FinalizeMarker = "FINALIZE_FAST_PIPELINE_UNITY_POST_EXACT_V001";
    private const string FullExactMode = "FULL_EXACT_V003_R006_R007";
    private const string SkipExactMode = "SKIP_USE_RAW_P5_V001";

    [Serializable]
    private sealed class Slot
    {
        public string id;
        public string bridgeJob;
        public string p5JobTemplate;
        public string p5JobRuntime;
        public string p5InputPrefabAsset;
        public string p5InputHashToken;
        public string postExactJob;
        public string[] cleanupAssetFolders;
    }

    [Serializable]
    private sealed class Manifest
    {
        public string schema;
        public Slot[] slots;
        public string reportPath;
        public string readyPath;
        public string finalizeRequestPath;
        public int waitTimeoutSeconds;
        public string exactMaterialMode;
        public string thumbnailSource;
        public string thumbnailAssetName;
        public string thumbnailAssetPath;
        public string thumbnailBundleName;
        public string thumbnailOutputDirectory;
    }

    [Serializable]
    private sealed class SlotReport
    {
        public string id;
        public string bridgeJob;
        public string p5Job;
        public string p5InputPrefabSha256;
        public bool placeholderOnlyCleanup;
        public bool dynamicBoneColliderPreserved;
        public bool p5Built;
        public string postExactJob;
        public bool postExactComponentsAudited;
        public bool postExactSkipped;
        public double bridgeSeconds;
        public double p5Seconds;
        public double postExactSeconds;
    }

    [Serializable]
    private sealed class Report
    {
        public string schema = "kkchara.fast-pipeline.unity-batch-report.v1";
        public string status = ReportStatus;
        public int unityProcessCount = 1;
        public int slotCount;
        public string bridgeBoundary = "V008_STRIP_ONLY_REFERENCE_CLOSED_ROOT_PLACEHOLDERS_PRESERVE_DYNAMIC_BONE_COLLIDER";
        public string postExactBoundary = "V004_FRESH_REOPEN_P5_RUNTIME_P4_PAYLOAD_AND_DYNAMIC_BONE_COLLIDER_PRESERVED";
        public bool residentUntilPostExactAudit = true;
        public string materialStageMode;
        public bool thumbnailBuilt;
        public string thumbnailAssetName;
        public string thumbnailBundle;
        public string thumbnailSourceSha256;
        public string thumbnailBundleSha256;
        public double thumbnailSeconds;
        public bool geometryScaleWeightBindposeSourceFreezeMutationPerformed = false;
        public double durationSeconds;
        public SlotReport[] slots;
    }

    public static void BuildAll()
    {
        string manifestPath = FindArgument("-fastManifest");
        if (String.IsNullOrEmpty(manifestPath) || !File.Exists(manifestPath))
            throw new InvalidOperationException("Fast-pipeline Unity manifest is missing.");
        Manifest manifest = JsonUtility.FromJson<Manifest>(File.ReadAllText(manifestPath, Encoding.UTF8));
        if (manifest == null || manifest.schema != ManifestSchema || manifest.slots == null || manifest.slots.Length == 0)
            throw new InvalidOperationException("Unsupported fast-pipeline Unity manifest.");
        bool skipExact = manifest.exactMaterialMode == SkipExactMode;
        if (!skipExact && manifest.exactMaterialMode != FullExactMode)
            throw new InvalidOperationException("Unsupported ExactMaterial execution mode.");
        if (String.IsNullOrEmpty(manifest.reportPath) || File.Exists(manifest.reportPath))
            throw new InvalidOperationException("Unity batch report path is missing or already exists.");
        if (String.IsNullOrEmpty(manifest.readyPath) || File.Exists(manifest.readyPath) ||
            String.IsNullOrEmpty(manifest.finalizeRequestPath) || File.Exists(manifest.finalizeRequestPath) ||
            manifest.waitTimeoutSeconds < 1 || manifest.waitTimeoutSeconds > 3600)
            throw new InvalidOperationException("Unity resident handshake paths or timeout are invalid.");
        int parentPid = FindArgumentInt("-fastParentPid");
        if (parentPid <= 0) throw new InvalidOperationException("Resident Unity parent PID is missing.");
        List<SlotReport> reports = new List<SlotReport>();
        Stopwatch totalTimer = Stopwatch.StartNew();
        double thumbnailSeconds = 0.0;
        try
        {
            foreach (Slot slot in manifest.slots)
            {
                ValidateSlot(slot, skipExact);
                Stopwatch bridgeTimer = Stopwatch.StartNew();
                KKCharaSb3P4UnityPrefabBridgeV008.BuildJob(Path.GetFullPath(slot.bridgeJob));
                bridgeTimer.Stop();
                AssetDatabase.SaveAssets();
                AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
                string prefabPath = AssetAbsolutePath(slot.p5InputPrefabAsset);
                if (!File.Exists(prefabPath)) throw new InvalidOperationException("Bridge output prefab is missing: " + prefabPath);
                string prefabHash = Sha256(prefabPath);
                PatchP5Job(slot, prefabHash);
                Stopwatch p5Timer = Stopwatch.StartNew();
                KKCharaUnityP5ComponentsBuilderV002.BuildJob(Path.GetFullPath(slot.p5JobRuntime));
                p5Timer.Stop();
                reports.Add(new SlotReport
                {
                    id = slot.id,
                    bridgeJob = Path.GetFullPath(slot.bridgeJob),
                    p5Job = Path.GetFullPath(slot.p5JobRuntime),
                    p5InputPrefabSha256 = prefabHash,
                    placeholderOnlyCleanup = true,
                    dynamicBoneColliderPreserved = true,
                    p5Built = true,
                    postExactJob = skipExact ? "" : Path.GetFullPath(slot.postExactJob),
                    bridgeSeconds = bridgeTimer.Elapsed.TotalSeconds,
                    p5Seconds = p5Timer.Elapsed.TotalSeconds,
                });
            }

            PublishMarker(manifest.readyPath, ReadyMarker);
            Debug.Log(ReadyMarker);
            WaitForFinalize(manifest.finalizeRequestPath, manifest.waitTimeoutSeconds, parentPid);
            if (!skipExact)
            {
                for (int index = 0; index < manifest.slots.Length; index++)
                {
                    Slot slot = manifest.slots[index];
                    Stopwatch postExactTimer = Stopwatch.StartNew();
                    KKCharaUnityP5ComponentsBuilderV002.AuditPostExactJob(Path.GetFullPath(slot.postExactJob));
                    postExactTimer.Stop();
                    reports[index].postExactComponentsAudited = true;
                    reports[index].postExactSeconds = postExactTimer.Elapsed.TotalSeconds;
                }
            }
            else
                foreach (SlotReport row in reports) row.postExactSkipped = true;

            Stopwatch thumbnailTimer = Stopwatch.StartNew();
            BuildThumbnail(manifest);
            thumbnailTimer.Stop();
            thumbnailSeconds = thumbnailTimer.Elapsed.TotalSeconds;
        }
        finally
        {
            foreach (Slot slot in manifest.slots)
            {
                foreach (string folder in slot.cleanupAssetFolders ?? new string[0])
                {
                    if (!String.IsNullOrEmpty(folder) && folder.StartsWith("Assets/", StringComparison.Ordinal) &&
                        !folder.Contains("..") && AssetDatabase.IsValidFolder(folder))
                        AssetDatabase.DeleteAsset(folder);
                }
            }
            if (!String.IsNullOrEmpty(manifest.thumbnailAssetPath))
            {
                string thumbnailFolder = Path.GetDirectoryName(manifest.thumbnailAssetPath).Replace('\\', '/');
                if (thumbnailFolder.StartsWith("Assets/", StringComparison.Ordinal) && !thumbnailFolder.Contains("..") &&
                    AssetDatabase.IsValidFolder(thumbnailFolder))
                    AssetDatabase.DeleteAsset(thumbnailFolder);
            }
            AssetDatabase.SaveAssets();
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
        }
        totalTimer.Stop();
        Report report = new Report
        {
            slotCount = reports.Count,
            slots = reports.ToArray(),
            durationSeconds = totalTimer.Elapsed.TotalSeconds,
            materialStageMode = manifest.exactMaterialMode,
            residentUntilPostExactAudit = !skipExact,
            postExactBoundary = skipExact
                ? "SKIP_USE_RAW_P5_FRESH_REOPENED_BY_P5_BUILDER_V001"
                : "V004_FRESH_REOPEN_P5_RUNTIME_P4_PAYLOAD_AND_DYNAMIC_BONE_COLLIDER_PRESERVED",
            thumbnailSeconds = thumbnailSeconds,
        };
        PopulateThumbnailReport(report, manifest);
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(manifest.reportPath)));
        File.WriteAllText(manifest.reportPath, JsonUtility.ToJson(report, true) + Environment.NewLine, new UTF8Encoding(false));
        Debug.Log(ReportStatus);
    }

    private static void ValidateSlot(Slot slot, bool skipExact)
    {
        if (slot == null || String.IsNullOrEmpty(slot.id) || !File.Exists(slot.bridgeJob) ||
            !File.Exists(slot.p5JobTemplate) || File.Exists(slot.p5JobRuntime) ||
            String.IsNullOrEmpty(slot.p5InputPrefabAsset) || !slot.p5InputPrefabAsset.StartsWith("Assets/", StringComparison.Ordinal) ||
            slot.p5InputPrefabAsset.Contains("..") || String.IsNullOrEmpty(slot.p5InputHashToken) ||
            (!skipExact && (String.IsNullOrEmpty(slot.postExactJob) || File.Exists(slot.postExactJob))) ||
            (skipExact && !String.IsNullOrEmpty(slot.postExactJob)))
            throw new InvalidOperationException("Unsafe or incomplete Unity slot manifest.");
    }

    private static void BuildThumbnail(Manifest manifest)
    {
        if (String.IsNullOrEmpty(manifest.thumbnailSource)) return;
        if (!File.Exists(manifest.thumbnailSource) || String.IsNullOrEmpty(manifest.thumbnailAssetName) ||
            String.IsNullOrEmpty(manifest.thumbnailAssetPath) || !manifest.thumbnailAssetPath.StartsWith("Assets/", StringComparison.Ordinal) ||
            manifest.thumbnailAssetPath.Contains("..") || String.IsNullOrEmpty(manifest.thumbnailBundleName) ||
            String.IsNullOrEmpty(manifest.thumbnailOutputDirectory))
            throw new InvalidOperationException("Unsafe or incomplete Maker thumbnail manifest.");
        string extension = Path.GetExtension(manifest.thumbnailSource).ToLowerInvariant();
        if (extension != ".png" && extension != ".jpg" && extension != ".jpeg" && extension != ".tga")
            throw new InvalidOperationException("Unsupported Maker thumbnail extension: " + extension);
        string absoluteAsset = AssetAbsolutePath(manifest.thumbnailAssetPath);
        if (File.Exists(absoluteAsset)) throw new IOException("Refusing to overwrite Maker thumbnail asset: " + absoluteAsset);
        Directory.CreateDirectory(Path.GetDirectoryName(absoluteAsset));
        File.Copy(manifest.thumbnailSource, absoluteAsset, false);
        AssetDatabase.ImportAsset(manifest.thumbnailAssetPath, ImportAssetOptions.ForceSynchronousImport | ImportAssetOptions.ForceUpdate);
        TextureImporter importer = AssetImporter.GetAtPath(manifest.thumbnailAssetPath) as TextureImporter;
        if (importer == null) throw new InvalidOperationException("Maker thumbnail did not import as Texture2D.");
        importer.textureType = TextureImporterType.Default;
        importer.mipmapEnabled = false;
        importer.alphaIsTransparency = true;
        importer.wrapMode = TextureWrapMode.Clamp;
        importer.filterMode = FilterMode.Bilinear;
        importer.maxTextureSize = 512;
        importer.textureCompression = TextureImporterCompression.Uncompressed;
        importer.SaveAndReimport();
        Texture2D imported = AssetDatabase.LoadAssetAtPath<Texture2D>(manifest.thumbnailAssetPath);
        if (imported == null || imported.name != manifest.thumbnailAssetName)
            throw new InvalidOperationException("Maker thumbnail Texture2D identity mismatch.");
        string outputDirectory = Path.GetFullPath(manifest.thumbnailOutputDirectory);
        if (Directory.Exists(outputDirectory) && Directory.GetFileSystemEntries(outputDirectory).Length != 0)
            throw new InvalidOperationException("Maker thumbnail output directory is not empty: " + outputDirectory);
        Directory.CreateDirectory(outputDirectory);
        AssetBundleBuild build = new AssetBundleBuild();
        build.assetBundleName = manifest.thumbnailBundleName;
        build.assetNames = new[] { manifest.thumbnailAssetPath };
        AssetBundleManifest result = BuildPipeline.BuildAssetBundles(
            outputDirectory, new[] { build },
            BuildAssetBundleOptions.ForceRebuildAssetBundle |
            BuildAssetBundleOptions.DeterministicAssetBundle |
            BuildAssetBundleOptions.ChunkBasedCompression,
            BuildTarget.StandaloneWindows64);
        if (result == null) throw new InvalidOperationException("Maker thumbnail AssetBundle build returned null.");
        string bundle = Path.Combine(outputDirectory, manifest.thumbnailBundleName);
        if (!File.Exists(bundle)) throw new FileNotFoundException("Maker thumbnail bundle is missing.", bundle);
        AssetBundle fresh = AssetBundle.LoadFromFile(bundle);
        if (fresh == null) throw new InvalidOperationException("Maker thumbnail bundle fresh reopen failed.");
        try
        {
            Texture2D texture = fresh.LoadAsset<Texture2D>(manifest.thumbnailAssetName);
            if (texture == null || texture.name != manifest.thumbnailAssetName)
                throw new InvalidOperationException("Fresh reopened Maker thumbnail identity mismatch.");
        }
        finally { fresh.Unload(true); }
    }

    private static void PopulateThumbnailReport(Report report, Manifest manifest)
    {
        if (String.IsNullOrEmpty(manifest.thumbnailSource)) return;
        string bundle = Path.GetFullPath(Path.Combine(manifest.thumbnailOutputDirectory, manifest.thumbnailBundleName));
        report.thumbnailBuilt = true;
        report.thumbnailAssetName = manifest.thumbnailAssetName;
        report.thumbnailBundle = bundle;
        report.thumbnailSourceSha256 = Sha256(manifest.thumbnailSource);
        report.thumbnailBundleSha256 = Sha256(bundle);
    }

    private static void PatchP5Job(Slot slot, string prefabHash)
    {
        string text = File.ReadAllText(slot.p5JobTemplate, Encoding.UTF8);
        int first = text.IndexOf(slot.p5InputHashToken, StringComparison.Ordinal);
        if (first < 0 || text.IndexOf(slot.p5InputHashToken, first + slot.p5InputHashToken.Length, StringComparison.Ordinal) >= 0)
            throw new InvalidOperationException("P5 input hash token must occur exactly once.");
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(slot.p5JobRuntime)));
        File.WriteAllText(slot.p5JobRuntime, text.Replace(slot.p5InputHashToken, prefabHash), new UTF8Encoding(false));
    }

    private static string FindArgument(string name)
    {
        string[] args = Environment.GetCommandLineArgs();
        for (int index = 0; index + 1 < args.Length; index++)
            if (args[index] == name) return args[index + 1];
        return null;
    }

    private static int FindArgumentInt(string name)
    {
        int value;
        return Int32.TryParse(FindArgument(name), out value) ? value : -1;
    }

    private static bool ParentAlive(int parentPid)
    {
        try
        {
            using (System.Diagnostics.Process parent = System.Diagnostics.Process.GetProcessById(parentPid))
                return !parent.HasExited;
        }
        catch { return false; }
    }

    private static void WaitForFinalize(string path, int timeoutSeconds, int parentPid)
    {
        Stopwatch timer = Stopwatch.StartNew();
        while (!File.Exists(path))
        {
            if (!ParentAlive(parentPid))
                throw new InvalidOperationException("Resident SB3 parent exited before the post-Exact audit request.");
            if (timer.Elapsed.TotalSeconds > timeoutSeconds)
                throw new TimeoutException("Resident Unity timed out waiting for the post-Exact audit request.");
            Thread.Sleep(200);
        }
        if (File.ReadAllText(path, Encoding.UTF8).Trim() != FinalizeMarker)
            throw new InvalidOperationException("Resident Unity finalize request marker is invalid.");
    }

    private static void PublishMarker(string path, string marker)
    {
        string full = Path.GetFullPath(path);
        Directory.CreateDirectory(Path.GetDirectoryName(full));
        string temporary = full + ".tmp." + System.Diagnostics.Process.GetCurrentProcess().Id;
        if (File.Exists(full) || File.Exists(temporary))
            throw new IOException("Refusing to overwrite a Unity resident marker.");
        File.WriteAllText(temporary, marker + Environment.NewLine, new UTF8Encoding(false));
        File.Move(temporary, full);
    }

    private static string ProjectRoot() { return Path.GetFullPath(Path.Combine(Application.dataPath, "..")); }
    private static string AssetAbsolutePath(string asset)
    {
        return Path.GetFullPath(Path.Combine(ProjectRoot(), asset.Replace('/', Path.DirectorySeparatorChar)));
    }

    private static string Sha256(string path)
    {
        using (FileStream stream = File.OpenRead(path))
        using (SHA256 digest = SHA256.Create())
            return String.Concat(digest.ComputeHash(stream).Select(value => value.ToString("X2")).ToArray());
    }
}
