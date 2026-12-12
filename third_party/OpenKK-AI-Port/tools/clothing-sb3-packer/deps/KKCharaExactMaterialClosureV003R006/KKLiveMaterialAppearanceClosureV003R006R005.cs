using SB3Utility;
using UnityPlugin;
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;

namespace KKLiveMaterialAppearanceClosureV003R006R005
{
    public static class Plugins
    {
        private const string ShaderMarkerPrefix = "__kkappearance_shader_v003_r006_";
        private static readonly Type BasePlugins = typeof(KKLiveMaterialAppearanceClosureV003R006.Plugins);

        [Plugin]
        public static string ProbeMaterialAppearanceClosureV003R006R006()
        {
            return "READY_KKLIVE_MATERIAL_APPEARANCE_CLOSURE_V003_R006_R006";
        }

        private static object InvokeBase(string name, Type[] signature, object[] arguments)
        {
            MethodInfo method = BasePlugins.GetMethod(
                name, BindingFlags.NonPublic | BindingFlags.Static, null, signature, null);
            if (method == null) throw new MissingMethodException(BasePlugins.FullName, name);
            try
            {
                return method.Invoke(null, arguments);
            }
            catch (TargetInvocationException ex)
            {
                if (ex.InnerException != null) throw ex.InnerException;
                throw;
            }
        }

        private static Component EnsureLoaded(Component component)
        {
            return (Component)InvokeBase(
                "EnsureLoaded", new Type[] { typeof(Component) }, new object[] { component });
        }

        private static Material FindMaterial(AssetCabinet cabinet, string name)
        {
            return (Material)InvokeBase(
                "FindMaterial", new Type[] { typeof(AssetCabinet), typeof(string) },
                new object[] { cabinet, name });
        }

        private static Material FindMaterialByPathID(AssetCabinet cabinet, long pathID)
        {
            return (Material)InvokeBase(
                "FindMaterialByPathID", new Type[] { typeof(AssetCabinet), typeof(long) },
                new object[] { cabinet, pathID });
        }

        private static string ShaderClosureFingerprint(Shader shader, string normalizedLegacyName)
        {
            return (string)InvokeBase(
                "ShaderClosureFingerprint",
                new Type[] { typeof(Shader), typeof(string), typeof(HashSet<Shader>) },
                new object[] { shader, normalizedLegacyName, new HashSet<Shader>() });
        }

        private static Shader FindMarkedShader(AssetCabinet cabinet, string marker, out int count)
        {
            object[] arguments = new object[] { cabinet, marker, 0 };
            Shader result = (Shader)InvokeBase(
                "FindMarkedShader",
                new Type[] { typeof(AssetCabinet), typeof(string), typeof(int).MakeByRefType() },
                arguments);
            count = (int)arguments[2];
            return result;
        }

        private static string ShaderCullSignature(
            Shader shader, out int passCount, out int fixedCullOffCount)
        {
            object[] arguments = new object[] { shader, 0, 0 };
            string result = (string)InvokeBase(
                "ShaderCullSignature",
                new Type[] { typeof(Shader), typeof(int).MakeByRefType(), typeof(int).MakeByRefType() },
                arguments);
            passCount = (int)arguments[1];
            fixedCullOffCount = (int)arguments[2];
            return result;
        }

        private static List<string> ParseOrderedCommaValues(string csv, string fieldName)
        {
            List<string> result = new List<string>();
            foreach (string raw in (csv ?? String.Empty).Split(
                new char[] { ',' }, StringSplitOptions.RemoveEmptyEntries))
            {
                string value = raw.Trim();
                if (value.Length == 0) throw new InvalidDataException("Empty " + fieldName + " value");
                result.Add(value);
            }
            if (result.Count == 0) throw new InvalidDataException("No " + fieldName + " values supplied");
            return result;
        }

        [Plugin]
        public static void RehydrateOrReuseCopiedShaderClosuresFromSourceV003R006R006(
            UnityParser parser, UnityParser sourceParser, string sourceMaterialPathIdsCsv,
            string copiedMaterialNamesCsv, string reportPath)
        {
            List<string> lines = new List<string>();
            lines.Add("KKLIVE REHYDRATE OR REUSE COPIED SHADER CLOSURES V003 R006 R006");
            lines.Add("method=FULL_SHADER_CLOSURE_FINGERPRINT_MARKER_DEDUP_WITH_SAME_INVOCATION_PENDING_REUSE");
            lines.Add("fingerprintCovers=SerializedShader|platforms|offsets|compressedLengths|decompressedLengths|compressedBlob|dependencies|nonModifiableTextures");
            lines.Add("shaderCloneNameLookup=false");
            lines.Add("animatorOpened=false");
            lines.Add("preExistingMarkerRequiresCommittedPathID=true");
            lines.Add("sameInvocationPendingMarkerReuse=true");
            string stage = "PARSE";
            try
            {
                List<string> pathValues = ParseOrderedCommaValues(
                    sourceMaterialPathIdsCsv, "source material PathID");
                List<string> names = ParseOrderedCommaValues(
                    copiedMaterialNamesCsv, "copied material name");
                if (pathValues.Count != names.Count)
                    throw new InvalidDataException("Source PathID and copied material lists differ in length");

                HashSet<long> seenPaths = new HashSet<long>();
                HashSet<string> seenNames = new HashSet<string>(StringComparer.Ordinal);
                HashSet<Shader> createdThisInvocation = new HashSet<Shader>();
                for (int index = 0; index < names.Count; index++)
                {
                    stage = "REHYDRATE_OR_REUSE_" + names[index];
                    long sourcePathID;
                    if (!Int64.TryParse(
                            pathValues[index], NumberStyles.Integer, CultureInfo.InvariantCulture,
                            out sourcePathID)
                        || sourcePathID == 0 || !seenPaths.Add(sourcePathID)
                        || !seenNames.Add(names[index]))
                        throw new InvalidDataException(
                            "Invalid or duplicate shader-rehydrate binding at index " + index);

                    Material sourceMaterial = FindMaterialByPathID(sourceParser.Cabinet, sourcePathID);
                    Material copiedMaterial = FindMaterial(parser.Cabinet, names[index]);
                    if (!String.Equals(sourceMaterial.m_Name, names[index], StringComparison.Ordinal))
                        throw new InvalidDataException(
                            "Copied material name does not match pinned source identity: " + names[index]);
                    Shader sourceShader = sourceMaterial.m_Shader == null
                        || sourceMaterial.m_Shader.asset == null
                        ? null : EnsureLoaded(sourceMaterial.m_Shader.asset) as Shader;
                    if (sourceShader == null || !String.IsNullOrEmpty(sourceShader.m_Name))
                        throw new InvalidDataException(
                            "Unity 5.5+ source shader must use an empty legacy m_Name: " + names[index]);

                    string sourceFingerprint = ShaderClosureFingerprint(sourceShader, sourceShader.m_Name);
                    string marker = ShaderMarkerPrefix + sourceFingerprint;
                    int markerCount;
                    Shader localShader = FindMarkedShader(parser.Cabinet, marker, out markerCount);
                    bool created = markerCount == 0;
                    if (markerCount > 1)
                        throw new InvalidDataException(
                            "Shader closure marker is not unique: " + marker + " count=" + markerCount);
                    if (created)
                    {
                        localShader = new Shader(parser.Cabinet);
                        string legacyName = sourceShader.m_Name;
                        try
                        {
                            sourceShader.m_Name = String.Empty;
                            sourceShader.CopyTo(localShader);
                        }
                        finally
                        {
                            sourceShader.m_Name = legacyName;
                        }
                        localShader.m_Name = marker;
                        createdThisInvocation.Add(localShader);
                    }

                    bool localCabinetMember = localShader != null
                        && localShader.file == parser.Cabinet
                        && parser.Cabinet.Components.Contains(localShader);
                    bool pendingSameInvocation = localCabinetMember
                        && localShader.pathID == 0
                        && createdThisInvocation.Contains(localShader);
                    bool committed = localCabinetMember && localShader.pathID != 0;
                    if (!committed && !pendingSameInvocation)
                        throw new InvalidDataException(
                            "Shader marker is neither a committed local shader nor a marker created earlier in this invocation: "
                            + marker);

                    string targetFingerprint = ShaderClosureFingerprint(localShader, sourceShader.m_Name);
                    if (!String.Equals(sourceFingerprint, targetFingerprint, StringComparison.Ordinal))
                        throw new InvalidDataException(
                            "Existing shader marker content differs from the source closure: " + marker);
                    int sourcePassCount;
                    int sourceFixedOffCount;
                    int targetPassCount;
                    int targetFixedOffCount;
                    string sourceCullSignature = ShaderCullSignature(
                        sourceShader, out sourcePassCount, out sourceFixedOffCount);
                    string targetCullSignature = ShaderCullSignature(
                        localShader, out targetPassCount, out targetFixedOffCount);
                    bool cullExact = sourceCullSignature == targetCullSignature
                        && sourcePassCount == targetPassCount
                        && sourceFixedOffCount == targetFixedOffCount;
                    if (!cullExact)
                        throw new InvalidDataException(
                            "Rehydrated shader Cull passes differ from source: " + names[index]);

                    copiedMaterial.m_Shader = new PPtr<Shader>(localShader);
                    bool local = copiedMaterial.m_Shader.m_FileID == 0
                        && copiedMaterial.m_Shader.asset == localShader
                        && localCabinetMember;
                    if (!local)
                        throw new InvalidDataException(
                            "Copied material did not bind the local shader closure: " + names[index]);
                    lines.Add("MATERIAL name=" + names[index]
                        + " sourceMaterialPathID=" + sourcePathID.ToString(CultureInfo.InvariantCulture)
                        + " shaderClosureFingerprint=" + sourceFingerprint
                        + " marker=" + marker
                        + " markerCreated=" + created
                        + " localShaderPathID=" + localShader.pathID.ToString(CultureInfo.InvariantCulture)
                        + " commitState=" + (committed ? "COMMITTED" : "PENDING_SAME_INVOCATION")
                        + " sourcePassCount=" + sourcePassCount.ToString(CultureInfo.InvariantCulture)
                        + " targetPassCount=" + targetPassCount.ToString(CultureInfo.InvariantCulture)
                        + " sourceFixedCullOffCount=" + sourceFixedOffCount.ToString(CultureInfo.InvariantCulture)
                        + " targetFixedCullOffCount=" + targetFixedOffCount.ToString(CultureInfo.InvariantCulture)
                        + " fullClosureExact=True cullExact=True localShader=True status=PASS");
                }
                lines.Add("materialCount=" + names.Count.ToString(CultureInfo.InvariantCulture));
                lines.Add("createdShaderClosureCount="
                    + createdThisInvocation.Count.ToString(CultureInfo.InvariantCulture));
                lines.Add("status=PASS_KKLIVE_SHADER_CLOSURE_REHYDRATE_V003_R006_R006");
                File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
            }
            catch (Exception ex)
            {
                lines.Add("failureStage=" + stage);
                lines.Add("exceptionType=" + ex.GetType().FullName);
                lines.Add("exceptionMessage=" + ex.Message);
                lines.Add("status=FAIL_KKLIVE_SHADER_CLOSURE_REHYDRATE_V003_R006_R006");
                File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
                throw;
            }
        }
    }
}
