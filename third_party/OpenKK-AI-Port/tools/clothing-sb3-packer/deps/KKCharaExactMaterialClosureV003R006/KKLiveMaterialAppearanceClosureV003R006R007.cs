using SB3Utility;
using UnityPlugin;
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;

namespace KKLiveMaterialAppearanceClosureV003R006R007
{
    public static class Plugins
    {
        private const string FingerprintAlgorithm = "KKLIVE_MATERIAL_CANONICAL_V003_SHA256";
        private static readonly Type BasePlugins = typeof(KKLiveMaterialAppearanceClosureV003R006.Plugins);

        private sealed class CullEvidence
        {
            public bool Pass;
            public string Mode;
            public bool ExpectedCullIsOff;
            public bool PropertyDeclared;
            public bool PropertyFound;
            public float PropertyValue;
            public int PassCount;
            public int PropertyDrivenPassCount;
            public int FixedCullOffPassCount;
            public int FixedNonOffPassCount;
            public int MismatchedPropertyPassCount;
            public int MissingStatePassCount;

            public string Describe(string property)
            {
                bool mixed = PropertyDrivenPassCount > 0 && FixedCullOffPassCount > 0;
                return "mode=" + Mode
                    + " property=" + property
                    + " expectedCullIsOff=" + ExpectedCullIsOff
                    + " propertyDeclared=" + PropertyDeclared
                    + " propertyFound=" + PropertyFound
                    + " propertyValue=" + PropertyValue.ToString("R", CultureInfo.InvariantCulture)
                    + " passCount=" + PassCount.ToString(CultureInfo.InvariantCulture)
                    + " propertyDrivenPassCount=" + PropertyDrivenPassCount.ToString(CultureInfo.InvariantCulture)
                    + " fixedCullOffPassCount=" + FixedCullOffPassCount.ToString(CultureInfo.InvariantCulture)
                    + " fixedNonOffPassCount=" + FixedNonOffPassCount.ToString(CultureInfo.InvariantCulture)
                    + " mismatchedPropertyPassCount=" + MismatchedPropertyPassCount.ToString(CultureInfo.InvariantCulture)
                    + " missingStatePassCount=" + MissingStatePassCount.ToString(CultureInfo.InvariantCulture)
                    + " mixedPassModes=" + mixed;
            }
        }

        [Plugin]
        public static string ProbeMaterialAppearanceClosureV003R006R007()
        {
            return "READY_KKLIVE_MATERIAL_APPEARANCE_CLOSURE_V003_R006_R007";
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

        private static Dictionary<string, Dictionary<string, string>> ParseOverrides(string csv)
        {
            return (Dictionary<string, Dictionary<string, string>>)InvokeBase(
                "ParseOverrides", new Type[] { typeof(string) }, new object[] { csv });
        }

        private static string MaterialFingerprint(
            Material material, Dictionary<string, string> expectedTextureNames, bool includeTextureNames)
        {
            return (string)InvokeBase(
                "MaterialFingerprint",
                new Type[] { typeof(Material), typeof(Dictionary<string, string>), typeof(bool) },
                new object[] { material, expectedTextureNames, includeTextureNames });
        }

        private static string Sha256(string value)
        {
            return (string)InvokeBase(
                "Sha256", new Type[] { typeof(string) }, new object[] { value });
        }

        private static bool HasLocalClosure(Material material, AssetCabinet cabinet)
        {
            return (bool)InvokeBase(
                "HasLocalClosure", new Type[] { typeof(Material), typeof(AssetCabinet) },
                new object[] { material, cabinet });
        }

        private static bool TryMaterialFloat(Material material, string property, out float value)
        {
            value = 0.0f;
            if (String.IsNullOrEmpty(property)) return false;
            foreach (KeyValuePair<FastPropertyName, float> pair in material.m_SavedProperties.m_Floats)
            {
                if (!String.Equals(pair.Key.name, property, StringComparison.Ordinal)) continue;
                value = pair.Value;
                return true;
            }
            return false;
        }

        private static CullEvidence VerifyTwoSidedCullStrict(
            Material material, string property, float expected)
        {
            CullEvidence result = new CullEvidence();
            result.Mode = "REJECTED";
            result.ExpectedCullIsOff = Math.Abs(expected) <= 0.000001f;
            result.PropertyDeclared = !String.IsNullOrEmpty(property);
            result.PropertyFound = TryMaterialFloat(material, property, out result.PropertyValue);

            Shader shader = material.m_Shader == null || material.m_Shader.asset == null
                ? null : EnsureLoaded(material.m_Shader.asset) as Shader;
            if (shader == null || shader.m_ParsedForm == null
                || shader.m_ParsedForm.m_SubShaders == null)
            {
                result.Mode = "PARSED_SHADER_UNAVAILABLE";
                return result;
            }

            for (int subIndex = 0; subIndex < shader.m_ParsedForm.m_SubShaders.Count; subIndex++)
            {
                SerializedSubShader sub = shader.m_ParsedForm.m_SubShaders[subIndex];
                if (sub == null || sub.m_Passes == null) continue;
                for (int passIndex = 0; passIndex < sub.m_Passes.Count; passIndex++)
                {
                    SerializedPass pass = sub.m_Passes[passIndex];
                    result.PassCount++;
                    if (pass == null || pass.m_State == null || pass.m_State.culling == null)
                    {
                        result.MissingStatePassCount++;
                        continue;
                    }
                    SerializedShaderFloatValue cull = pass.m_State.culling;
                    string referencedProperty = cull.name == null ? String.Empty : cull.name.name;
                    if (String.IsNullOrEmpty(referencedProperty))
                    {
                        if (Math.Abs(cull.val) <= 0.000001f) result.FixedCullOffPassCount++;
                        else result.FixedNonOffPassCount++;
                    }
                    else if (result.PropertyDeclared
                        && String.Equals(referencedProperty, property, StringComparison.Ordinal))
                    {
                        result.PropertyDrivenPassCount++;
                    }
                    else
                    {
                        result.MismatchedPropertyPassCount++;
                    }
                }
            }

            bool noUnknownOrNonOff = result.FixedNonOffPassCount == 0
                && result.MismatchedPropertyPassCount == 0
                && result.MissingStatePassCount == 0;
            bool allPropertyDriven = result.PassCount > 0
                && result.PropertyDrivenPassCount == result.PassCount
                && result.FixedCullOffPassCount == 0
                && result.PropertyDeclared
                && result.PropertyFound
                && Math.Abs(result.PropertyValue - expected) <= 0.000001f;
            bool allFixedCullOff = result.PassCount > 0
                && result.FixedCullOffPassCount == result.PassCount
                && result.PropertyDrivenPassCount == 0;

            if (result.ExpectedCullIsOff && noUnknownOrNonOff && allPropertyDriven)
            {
                result.Pass = true;
                result.Mode = "ALL_PASSES_PROPERTY_DRIVEN_CULL_OFF";
            }
            else if (result.ExpectedCullIsOff && noUnknownOrNonOff && allFixedCullOff)
            {
                result.Pass = true;
                result.Mode = "ALL_PASSES_FIXED_CULL_OFF";
            }
            else if (result.PropertyDrivenPassCount > 0 && result.FixedCullOffPassCount > 0)
            {
                result.Mode = "REJECTED_MIXED_PROPERTY_AND_FIXED_PASS_MODES";
            }
            else if (result.FixedNonOffPassCount > 0)
            {
                result.Mode = "REJECTED_FIXED_NON_OFF_PASS";
            }
            else if (result.MismatchedPropertyPassCount > 0 || result.MissingStatePassCount > 0)
            {
                result.Mode = "REJECTED_UNKNOWN_PASS_AUTHORITY";
            }
            else if (!result.ExpectedCullIsOff)
            {
                result.Mode = "REJECTED_EXPECTED_CULL_IS_NOT_OFF";
            }
            else if (result.PropertyDrivenPassCount > 0
                && (!result.PropertyFound || Math.Abs(result.PropertyValue - expected) > 0.000001f))
            {
                result.Mode = "REJECTED_PROPERTY_VALUE_IS_NOT_OFF";
            }
            else if (result.PassCount == 0)
            {
                result.Mode = "REJECTED_NO_SERIALIZED_PASSES";
            }
            return result;
        }

        [Plugin]
        public static void AuditAppearanceMaterialSemanticPlanV003R006R007(
            UnityParser parser, UnityParser sourceParser, string materialPlanTsv,
            string textureOverridesCsv, string reportPath)
        {
            string[] rows = File.ReadAllLines(materialPlanTsv, Encoding.UTF8);
            if (rows.Length < 2 || rows[0] != "sourceMaterialName\tsourceMaterialPathId\ttargetMaterialName\tsemanticMaterialId\tfingerprintAlgorithm\tnonTextureAppearanceFingerprint\tfullAppearanceFingerprint\tsurfaceIntent\tcullAuthority\tcullProperty\tcullExpectedValue")
                throw new InvalidDataException("Material semantic plan header is invalid");
            Dictionary<string, Dictionary<string, string>> overrides = ParseOverrides(textureOverridesCsv);
            List<string> lines = new List<string>();
            lines.Add("KKLIVE AUDIT APPEARANCE MATERIAL SEMANTIC PLAN V003 R006 R007");
            lines.Add("compareShaderKeywordsTexEnvSTFloatsColorsQueueFlags=true");
            lines.Add("twoSidedCullEvidence=ALL_PROPERTY_DRIVEN_OFF_OR_ALL_FIXED_PASS_OFF");
            lines.Add("mixedPropertyAndFixedPassModesAccepted=false");
            lines.Add("unknownOrNonOffPassAccepted=false");
            int failures = 0;
            for (int lineIndex = 1; lineIndex < rows.Length; lineIndex++)
            {
                if (String.IsNullOrWhiteSpace(rows[lineIndex])) continue;
                string[] columns = rows[lineIndex].Split(new char[] { '\t' }, StringSplitOptions.None);
                long sourcePathId;
                float cullExpected;
                if (columns.Length != 11 || !Int64.TryParse(
                        columns[1], NumberStyles.Integer, CultureInfo.InvariantCulture, out sourcePathId))
                    throw new InvalidDataException("Material semantic plan row is invalid: " + rows[lineIndex]);
                Material source = FindMaterialByPathID(sourceParser.Cabinet, sourcePathId);
                if (source.m_Name != columns[0])
                    throw new InvalidDataException(
                        "Source material name/PathID authority mismatch: " + columns[0]
                        + " PathID=" + sourcePathId);
                if (columns[4] != FingerprintAlgorithm)
                    throw new InvalidDataException("Unsupported material fingerprint algorithm: " + columns[4]);
                Material target = FindMaterial(parser.Cabinet, columns[2]);
                Dictionary<string, string> materialOverrides = null;
                overrides.TryGetValue(columns[2], out materialOverrides);
                string sourceNonTexture = Sha256(MaterialFingerprint(source, null, false));
                string targetNonTexture = Sha256(MaterialFingerprint(target, null, false));
                string sourceFull = Sha256(MaterialFingerprint(source, null, true));
                string expectedTargetFull = Sha256(MaterialFingerprint(source, materialOverrides, true));
                string targetFull = Sha256(MaterialFingerprint(target, null, true));
                bool fingerprintPass = sourceNonTexture == columns[5].ToUpperInvariant()
                    && targetNonTexture == sourceNonTexture
                    && sourceFull == columns[6].ToUpperInvariant()
                    && targetFull == expectedTargetFull;

                bool cullPass = true;
                string sourceCullEvidence = "not-required";
                string targetCullEvidence = "not-required";
                if (columns[7].EndsWith("TWO_SIDED", StringComparison.Ordinal))
                {
                    bool authorityPass = columns[8] == "OFF_OR_EXPLICIT_DOUBLE_SIDED";
                    bool expectedParsed = Single.TryParse(
                        columns[10], NumberStyles.Float, CultureInfo.InvariantCulture,
                        out cullExpected);
                    if (!expectedParsed) cullExpected = Single.NaN;
                    CullEvidence sourceEvidence = VerifyTwoSidedCullStrict(
                        source, columns[9], cullExpected);
                    CullEvidence targetEvidence = VerifyTwoSidedCullStrict(
                        target, columns[9], cullExpected);
                    sourceCullEvidence = sourceEvidence.Describe(columns[9]);
                    targetCullEvidence = targetEvidence.Describe(columns[9]);
                    cullPass = authorityPass && expectedParsed
                        && sourceEvidence.Pass && targetEvidence.Pass;
                }
                bool local = HasLocalClosure(target, parser.Cabinet);
                bool passResult = fingerprintPass && cullPass && local;
                if (!passResult) failures++;
                lines.Add("MATERIAL target=" + columns[2] + " semantic=" + columns[3]
                    + " fingerprintAlgorithm=" + columns[4]
                    + " surfaceIntent=" + columns[7] + " cullAuthority=" + columns[8]
                    + " sourceNonTexture=" + sourceNonTexture
                    + " targetNonTexture=" + targetNonTexture
                    + " sourceFull=" + sourceFull
                    + " expectedTargetFull=" + expectedTargetFull
                    + " targetFull=" + targetFull
                    + " fingerprintPass=" + fingerprintPass
                    + " cullPass=" + cullPass
                    + " sourceCullEvidence={" + sourceCullEvidence + "}"
                    + " targetCullEvidence={" + targetCullEvidence + "}"
                    + " localClosure=" + local
                    + " status=" + (passResult ? "PASS" : "FAIL"));
            }
            lines.Add("failures=" + failures.ToString(CultureInfo.InvariantCulture));
            lines.Add("status=" + (failures == 0
                ? "PASS_KKLIVE_APPEARANCE_SOURCE_AUDIT_V003_R006_R007"
                : "FAIL_KKLIVE_APPEARANCE_SOURCE_AUDIT_V003_R006_R007"));
            File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
            if (failures != 0)
                throw new InvalidDataException(
                    "Appearance semantic material source audit R006 R007 failed: " + failures);
        }
    }
}
