using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using UnityEditor;
using UnityEngine;

public static class KKCharaZipmodThumbnailBuilderV001
{
    public static void Build()
    {
        try
        {
            string source = RequiredArgument("-kkThumbnailSource");
            string assetName = SanitizeAssetName(RequiredArgument("-kkThumbnailAssetName"));
            string bundleName = SanitizeBundleName(RequiredArgument("-kkThumbnailBundleName"));
            string outputDirectory = Path.GetFullPath(RequiredArgument("-kkThumbnailOutputDirectory"));
            string reportPath = Path.GetFullPath(RequiredArgument("-kkThumbnailReport"));
            string runId = SanitizeAssetName(RequiredArgument("-kkThumbnailRunId"));
            int maxSize = ParseInt(OptionalArgument("-kkThumbnailMaxSize", "512"), 32, 8192);

            source = Path.GetFullPath(source);
            if (!File.Exists(source))
                throw new FileNotFoundException("Thumbnail source image is missing", source);
            if (Directory.Exists(outputDirectory) && Directory.GetFileSystemEntries(outputDirectory).Length != 0)
                throw new InvalidOperationException("Thumbnail output directory is not empty: " + outputDirectory);
            Directory.CreateDirectory(outputDirectory);

            string extension = Path.GetExtension(source).ToLowerInvariant();
            if (extension != ".png" && extension != ".jpg" && extension != ".jpeg" && extension != ".tga")
                throw new InvalidOperationException("Unsupported thumbnail extension: " + extension);

            string assetDirectory = "Assets/GeneratedZipmodThumbnails/" + runId;
            string absoluteAssetDirectory = Path.Combine(Directory.GetCurrentDirectory(), assetDirectory.Replace('/', Path.DirectorySeparatorChar));
            if (Directory.Exists(absoluteAssetDirectory))
                throw new InvalidOperationException("Unity thumbnail run id already exists: " + runId);
            Directory.CreateDirectory(absoluteAssetDirectory);

            string assetPath = assetDirectory + "/" + assetName + extension;
            string absoluteAssetPath = Path.Combine(Directory.GetCurrentDirectory(), assetPath.Replace('/', Path.DirectorySeparatorChar));
            File.Copy(source, absoluteAssetPath, false);
            AssetDatabase.ImportAsset(assetPath, ImportAssetOptions.ForceSynchronousImport | ImportAssetOptions.ForceUpdate);

            TextureImporter importer = AssetImporter.GetAtPath(assetPath) as TextureImporter;
            if (importer == null)
                throw new InvalidOperationException("Unity did not import the thumbnail as Texture2D: " + assetPath);
            importer.textureType = TextureImporterType.Default;
            importer.mipmapEnabled = false;
            importer.alphaIsTransparency = true;
            importer.wrapMode = TextureWrapMode.Clamp;
            importer.filterMode = FilterMode.Bilinear;
            importer.maxTextureSize = maxSize;
            importer.textureCompression = TextureImporterCompression.Uncompressed;
            importer.SaveAndReimport();

            Texture2D imported = AssetDatabase.LoadAssetAtPath<Texture2D>(assetPath);
            if (imported == null || imported.name != assetName)
                throw new InvalidOperationException("Imported Texture2D identity mismatch");

            AssetBundleBuild build = new AssetBundleBuild();
            build.assetBundleName = bundleName;
            build.assetNames = new[] { assetPath };
            AssetBundleManifest manifest = BuildPipeline.BuildAssetBundles(
                outputDirectory,
                new[] { build },
                BuildAssetBundleOptions.ForceRebuildAssetBundle |
                BuildAssetBundleOptions.DeterministicAssetBundle |
                BuildAssetBundleOptions.ChunkBasedCompression,
                BuildTarget.StandaloneWindows64);
            if (manifest == null)
                throw new InvalidOperationException("BuildPipeline.BuildAssetBundles returned null");

            string outputBundle = Path.Combine(outputDirectory, bundleName);
            if (!File.Exists(outputBundle))
                throw new FileNotFoundException("Thumbnail bundle was not produced", outputBundle);

            AssetBundle fresh = AssetBundle.LoadFromFile(outputBundle);
            if (fresh == null)
                throw new InvalidOperationException("Fresh reopen of thumbnail bundle failed");
            try
            {
                Texture2D texture = fresh.LoadAsset<Texture2D>(assetName);
                if (texture == null)
                {
                    string[] names = fresh.GetAllAssetNames();
                    if (names.Length != 1)
                        throw new InvalidOperationException("Thumbnail bundle asset count is not one");
                    texture = fresh.LoadAsset<Texture2D>(names[0]);
                }
                if (texture == null || texture.name != assetName)
                    throw new InvalidOperationException("Fresh reopened thumbnail Texture2D identity mismatch");
            }
            finally
            {
                fresh.Unload(true);
            }

            Directory.CreateDirectory(Path.GetDirectoryName(reportPath));
            string report = "{\n" +
                "  \"schema\": \"kkchara.zipmod-thumbnail-unity-build.v1\",\n" +
                "  \"status\": \"PASS\",\n" +
                "  \"unityVersion\": \"" + Escape(Application.unityVersion) + "\",\n" +
                "  \"sourceImage\": \"" + Escape(source) + "\",\n" +
                "  \"sourceSha256\": \"" + Sha256(source) + "\",\n" +
                "  \"assetName\": \"" + Escape(assetName) + "\",\n" +
                "  \"assetPath\": \"" + Escape(assetPath) + "\",\n" +
                "  \"bundleName\": \"" + Escape(bundleName) + "\",\n" +
                "  \"bundlePath\": \"" + Escape(outputBundle) + "\",\n" +
                "  \"bundleSha256\": \"" + Sha256(outputBundle) + "\",\n" +
                "  \"maxTextureSize\": " + maxSize + ",\n" +
                "  \"mipmapEnabled\": false,\n" +
                "  \"wrapMode\": \"Clamp\",\n" +
                "  \"filterMode\": \"Bilinear\"\n" +
                "}\n";
            File.WriteAllText(reportPath, report, new UTF8Encoding(false));
            Debug.Log("KKCHARA_ZIPMOD_THUMBNAIL_PASS::" + assetName + "::" + outputBundle);
            EditorApplication.Exit(0);
        }
        catch (Exception exception)
        {
            Debug.LogException(exception);
            EditorApplication.Exit(1);
        }
    }

    private static string RequiredArgument(string name)
    {
        string value = OptionalArgument(name, null);
        if (String.IsNullOrEmpty(value))
            throw new ArgumentException("Missing command-line argument " + name);
        return value;
    }

    private static string OptionalArgument(string name, string fallback)
    {
        string[] args = Environment.GetCommandLineArgs();
        for (int i = 0; i + 1 < args.Length; i++)
            if (String.Equals(args[i], name, StringComparison.Ordinal))
                return args[i + 1];
        return fallback;
    }

    private static int ParseInt(string text, int minimum, int maximum)
    {
        int value;
        if (!Int32.TryParse(text, out value) || value < minimum || value > maximum)
            throw new ArgumentException("Invalid integer: " + text);
        return value;
    }

    private static string SanitizeAssetName(string value)
    {
        if (value == null || value.Trim().Length == 0)
            throw new ArgumentException("Asset name is empty");
        foreach (char character in value)
            if (!(Char.IsLetterOrDigit(character) || character == '_' || character == '-'))
                throw new ArgumentException("Unsafe asset/run name: " + value);
        return value;
    }

    private static string SanitizeBundleName(string value)
    {
        string fileName = Path.GetFileName(value);
        if (!String.Equals(fileName, value, StringComparison.Ordinal) || value.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
            throw new ArgumentException("Unsafe bundle name: " + value);
        return value;
    }

    private static string Sha256(string path)
    {
        using (SHA256 hash = SHA256.Create())
        using (FileStream stream = File.OpenRead(path))
        {
            byte[] digest = hash.ComputeHash(stream);
            StringBuilder builder = new StringBuilder(digest.Length * 2);
            foreach (byte value in digest)
                builder.Append(value.ToString("X2"));
            return builder.ToString();
        }
    }

    private static string Escape(string value)
    {
        return value.Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\r", "\\r").Replace("\n", "\\n");
    }
}
