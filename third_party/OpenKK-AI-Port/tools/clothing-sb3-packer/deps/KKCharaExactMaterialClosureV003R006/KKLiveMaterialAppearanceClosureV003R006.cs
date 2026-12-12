using SB3Utility;
using UnityPlugin;
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;

namespace KKLiveMaterialAppearanceClosureV003R006
{
    public static class Plugins
    {
        private const string ObsoletePrefix = "__kkappearance_obsolete_v003_";
        private const string P4CopyObsoletePrefix = "__kklive_p4_obsolete_v002_";
        private const string ShaderMarkerPrefix = "__kkappearance_shader_v003_r006_";
        private const string FingerprintAlgorithm = "KKLIVE_MATERIAL_CANONICAL_V003_SHA256";

        [Plugin]
        public static string ProbeMaterialAppearanceClosureV003()
        {
            return "READY_KKLIVE_MATERIAL_APPEARANCE_CLOSURE_V003";
        }

        [Plugin]
        public static string ProbeMaterialAppearanceClosureV003R006()
        {
            return "READY_KKLIVE_MATERIAL_APPEARANCE_CLOSURE_V003_R006";
        }

        [Plugin]
        public static string ProbeMaterialAppearanceClosureV003R006R002()
        {
            return "READY_KKLIVE_MATERIAL_APPEARANCE_CLOSURE_V003_R006_R002";
        }

        [Plugin]
        public static string ProbeMaterialAppearanceClosureV003R006R003()
        {
            return "READY_KKLIVE_MATERIAL_APPEARANCE_CLOSURE_V003_R006_R003";
        }

        [Plugin]
        public static string ProbeMaterialAppearanceClosureV003R006R004()
        {
            return "READY_KKLIVE_MATERIAL_APPEARANCE_CLOSURE_V003_R006_R004";
        }

        [Plugin]
        public static void FinalizeExactMaterialCopyEvidenceV003(
            UnityParser parser, string copiedMaterialNamesCsv,
            string primitiveReportPath, string reportPath)
        {
            string[] primitive = File.ReadAllLines(primitiveReportPath, Encoding.UTF8);
            int primitivePass = 0;
            foreach (string line in primitive)
            {
                if (line.Trim() == "status=PASS_KKLIVE_P4_EXACT_MATERIAL_PASTE_V002") primitivePass++;
                if (line.Trim().StartsWith("status=FAIL_", StringComparison.Ordinal))
                    throw new InvalidDataException("Exact material copy primitive reported failure");
            }
            if (primitivePass != 1)
                throw new InvalidDataException("Exact material copy primitive lacks one exact PASS status");
            List<string> lines = new List<string>();
            lines.Add("KKLIVE FINALIZE EXACT MATERIAL COPY EVIDENCE V003");
            lines.Add("primitive=CopyExactMaterialPathIdsLikeTutorialPasteV002");
            lines.Add("primitiveStatusVerified=true");
            int failures = 0;
            foreach (string name in ParseCommaNames(copiedMaterialNamesCsv))
            {
                Material material = FindMaterial(parser.Cabinet, name);
                bool local = HasLocalClosure(material, parser.Cabinet);
                if (!local) failures++;
                lines.Add("MATERIAL name=" + name + " pathID=" + material.pathID
                    + " localClosure=" + local + " status=" + (local ? "PASS" : "FAIL"));
            }
            lines.Add("failures=" + failures.ToString(CultureInfo.InvariantCulture));
            lines.Add("status=" + (failures == 0
                ? "PASS_KKLIVE_EXACT_MATERIAL_COPY_V003"
                : "FAIL_KKLIVE_EXACT_MATERIAL_COPY_V003"));
            File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
            File.Delete(primitiveReportPath);
            if (failures != 0)
                throw new InvalidDataException("Exact material copy V003 evidence failed: " + failures);
        }

        private static Dictionary<string, string> ParseBindings(string csv, bool allowEmpty)
        {
            Dictionary<string, string> result = new Dictionary<string, string>(StringComparer.Ordinal);
            foreach (string raw in (csv ?? String.Empty).Split(new char[] { ';' }, StringSplitOptions.RemoveEmptyEntries))
            {
                int separator = raw.IndexOf('=');
                if (separator <= 0 || separator == raw.Length - 1)
                    throw new InvalidDataException("Invalid binding: " + raw);
                string key = raw.Substring(0, separator).Trim();
                string value = raw.Substring(separator + 1).Trim();
                if (key.Length == 0 || value.Length == 0 || result.ContainsKey(key))
                    throw new InvalidDataException("Empty or duplicate binding: " + raw);
                result.Add(key, value);
            }
            if (!allowEmpty && result.Count == 0) throw new InvalidDataException("No bindings supplied");
            return result;
        }

        private static Dictionary<string, string[]> ParseRendererMaterials(string csv)
        {
            Dictionary<string, string[]> result = new Dictionary<string, string[]>(StringComparer.Ordinal);
            foreach (KeyValuePair<string, string> item in ParseBindings(csv, false))
            {
                string[] values = item.Value.Split(new char[] { '|' }, StringSplitOptions.RemoveEmptyEntries);
                if (values.Length == 0) throw new InvalidDataException("No materials for renderer: " + item.Key);
                for (int index = 0; index < values.Length; index++)
                {
                    values[index] = values[index].Trim();
                    if (values[index].Length == 0) throw new InvalidDataException("Empty material for renderer: " + item.Key);
                }
                result.Add(item.Key, values);
            }
            return result;
        }

        // targetMaterial=property@targetTexture|property@targetTexture;...
        private static Dictionary<string, Dictionary<string, string>> ParseOverrides(string csv)
        {
            Dictionary<string, Dictionary<string, string>> result = new Dictionary<string, Dictionary<string, string>>(StringComparer.Ordinal);
            foreach (KeyValuePair<string, string> material in ParseBindings(csv, true))
            {
                Dictionary<string, string> slots = new Dictionary<string, string>(StringComparer.Ordinal);
                foreach (string raw in material.Value.Split(new char[] { '|' }, StringSplitOptions.RemoveEmptyEntries))
                {
                    int separator = raw.IndexOf('@');
                    if (separator <= 0 || separator == raw.Length - 1)
                        throw new InvalidDataException("Invalid texture override: " + raw);
                    string property = raw.Substring(0, separator).Trim();
                    string texture = raw.Substring(separator + 1).Trim();
                    if (property.Length == 0 || texture.Length == 0 || slots.ContainsKey(property))
                        throw new InvalidDataException("Empty or duplicate texture override: " + raw);
                    slots.Add(property, texture);
                }
                if (slots.Count == 0) throw new InvalidDataException("No texture overrides for material: " + material.Key);
                result.Add(material.Key, slots);
            }
            return result;
        }

        private static Component EnsureLoaded(Component component)
        {
            NotLoaded notLoaded = component as NotLoaded;
            if (notLoaded == null) return component;
            if (notLoaded.replacement != null) return notLoaded.replacement;
            Component loaded = notLoaded.file.LoadComponent(notLoaded.file.Parser.SourceStream, notLoaded);
            if (loaded == null) throw new InvalidOperationException("Could not load component PathID=" + notLoaded.pathID);
            return loaded;
        }

        private static Component EnsureLoaded(AssetCabinet cabinet, Component component)
        {
            NotLoaded notLoaded = component as NotLoaded;
            if (notLoaded == null) return component;
            if (notLoaded.replacement != null) return notLoaded.replacement;
            Component loaded = cabinet.LoadComponent(notLoaded.pathID);
            if (loaded == null) throw new InvalidOperationException("Could not load cabinet component PathID=" + notLoaded.pathID);
            return loaded;
        }

        private static Material FindMaterial(AssetCabinet cabinet, string name)
        {
            Component leading = cabinet.Bundle == null ? null : cabinet.Bundle.FindComponent(name, UnityClassID.Material);
            Material leadingMaterial = leading == null ? null : EnsureLoaded(cabinet, leading) as Material;
            if (leadingMaterial != null && leadingMaterial.m_Name == name) return leadingMaterial;
            Material match = null;
            int count = 0;
            foreach (Component raw in new List<Component>(cabinet.Components))
            {
                if (raw.classID1 != UnityClassID.Material) continue;
                Material material = EnsureLoaded(cabinet, raw) as Material;
                if (material != null && material.m_Name == name) { match = material; count++; }
            }
            if (count != 1) throw new InvalidDataException("Material is not unique: " + name + " count=" + count);
            return match;
        }

        private static Material FindMaterialByPathID(AssetCabinet cabinet, long pathID)
        {
            foreach (Component raw in new List<Component>(cabinet.Components))
                if (raw.pathID == pathID && raw.classID1 == UnityClassID.Material) return EnsureLoaded(cabinet, raw) as Material;
            throw new InvalidDataException("Source Material PathID is missing: " + pathID);
        }

        private static Texture2D FindTexture(AssetCabinet cabinet, string name)
        {
            Component leading = cabinet.Bundle == null ? null : cabinet.Bundle.FindComponent(name, UnityClassID.Texture2D);
            Texture2D leadingTexture = leading == null ? null : EnsureLoaded(cabinet, leading) as Texture2D;
            if (leadingTexture != null && leadingTexture.m_Name == name) return leadingTexture;
            Texture2D match = null;
            int count = 0;
            foreach (Component raw in new List<Component>(cabinet.Components))
            {
                if (raw.classID1 != UnityClassID.Texture2D) continue;
                Texture2D texture = EnsureLoaded(cabinet, raw) as Texture2D;
                if (texture != null && texture.m_Name == name) { match = texture; count++; }
            }
            if (count != 1) throw new InvalidDataException("Texture2D is not unique: " + name + " count=" + count);
            return match;
        }

        private static SkinnedMeshRenderer FindRenderer(AssetCabinet cabinet, string name)
        {
            List<SkinnedMeshRenderer> candidates = new List<SkinnedMeshRenderer>();
            foreach (Component raw in new List<Component>(cabinet.Components))
            {
                if (raw.classID1 != UnityClassID.SkinnedMeshRenderer) continue;
                SkinnedMeshRenderer renderer = EnsureLoaded(cabinet, raw) as SkinnedMeshRenderer;
                if (renderer != null) candidates.Add(renderer);
            }
            SkinnedMeshRenderer match = null;
            int count = 0;
            foreach (SkinnedMeshRenderer renderer in candidates)
            {
                GameObject gameObject = renderer.m_GameObject == null ? null : EnsureLoaded(renderer.m_GameObject.asset) as GameObject;
                if (gameObject != null && gameObject.m_Name == name) { match = renderer; count++; }
            }
            if (count != 1) throw new InvalidDataException("SkinnedMeshRenderer is not unique: " + name + " count=" + count);
            return match;
        }

        private static string TransformPath(Transform transform)
        {
            List<string> parts = new List<string>();
            Transform current = transform;
            while (current != null)
            {
                GameObject owner = current.m_GameObject == null ? null : EnsureLoaded(current.m_GameObject.asset) as GameObject;
                if (owner == null) throw new InvalidDataException("Transform has no local GameObject");
                parts.Add(owner.m_Name);
                current = current.Parent as Transform;
            }
            parts.Reverse();
            return String.Join("/", parts.ToArray());
        }

        private static Renderer FindRendererAtPath(AssetCabinet cabinet, string path, string kind)
        {
            UnityClassID expectedClass;
            if (kind == "SkinnedMeshRenderer") expectedClass = UnityClassID.SkinnedMeshRenderer;
            else if (kind == "MeshRenderer") expectedClass = UnityClassID.MeshRenderer;
            else throw new InvalidDataException("Unsupported renderer kind: " + kind);
            Renderer match = null;
            int count = 0;
            foreach (Component raw in new List<Component>(cabinet.Components))
            {
                if (raw.classID1 != expectedClass) continue;
                Renderer renderer = EnsureLoaded(cabinet, raw) as Renderer;
                GameObject owner = renderer == null || renderer.m_GameObject == null
                    ? null : EnsureLoaded(renderer.m_GameObject.asset) as GameObject;
                Transform transform = owner == null ? null : EnsureLoaded(owner.FindLinkedComponent(UnityClassID.Transform)) as Transform;
                if (transform != null && TransformPath(transform) == path) { match = renderer; count++; }
            }
            if (count != 1 || match == null)
                throw new InvalidDataException(kind + " is not unique at canonical path: " + path + " count=" + count);
            return match;
        }

        private static UnityPlugin.Mesh MeshOf(Renderer renderer)
        {
            SkinnedMeshRenderer skinned = renderer as SkinnedMeshRenderer;
            if (skinned != null)
                return skinned.m_Mesh == null ? null : EnsureLoaded(skinned.m_Mesh.asset) as UnityPlugin.Mesh;
            GameObject owner = renderer.m_GameObject == null ? null : EnsureLoaded(renderer.m_GameObject.asset) as GameObject;
            MeshFilter filter = owner == null ? null : EnsureLoaded(owner.FindLinkedComponent(UnityClassID.MeshFilter)) as MeshFilter;
            return filter == null || filter.m_Mesh == null ? null : EnsureLoaded(filter.m_Mesh.asset) as UnityPlugin.Mesh;
        }

        private static void RenameMaterial(AssetCabinet cabinet, Material material, string newName)
        {
            string oldName = material.m_Name;
            Component leading = cabinet.Bundle == null ? null : cabinet.Bundle.FindComponent(oldName, UnityClassID.Material);
            bool wasLeading = leading != null && leading.pathID == material.pathID;
            material.m_Name = newName;
            if (cabinet.Bundle != null && wasLeading)
            {
                cabinet.Bundle.RenameLeadingComponent(material);
                if (cabinet.Bundle.FindComponent(oldName, UnityClassID.Material) != null
                    || cabinet.Bundle.FindComponent(newName, UnityClassID.Material) != material)
                    throw new InvalidDataException("Failed to rename AssetBundle material key: " + oldName + " -> " + newName);
            }
        }

        private static int FindTexEnv(Material material, string property)
        {
            for (int index = 0; index < material.m_SavedProperties.m_TexEnvs.Count; index++)
                if (String.Equals(material.m_SavedProperties.m_TexEnvs[index].Key.name, property, StringComparison.Ordinal)) return index;
            return -1;
        }

        private static string TextureName(PPtr<Texture2D> pointer)
        {
            if (pointer == null || pointer.asset == null) return "<null>";
            Texture2D texture = EnsureLoaded(pointer.asset) as Texture2D;
            return texture == null ? "<null>" : texture.m_Name;
        }

        private static string ShaderIdentity(Material material)
        {
            if (material.m_Shader == null || material.m_Shader.asset == null) return "<null>";
            Component shader = EnsureLoaded(material.m_Shader.asset);
            FieldInfo name = shader.GetType().GetField("m_Name", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
            return shader.GetType().FullName + ":" + (name == null ? "<unnamed>" : Convert.ToString(name.GetValue(shader), CultureInfo.InvariantCulture));
        }

        private static string MaterialFingerprint(Material material, Dictionary<string, string> expectedTextureNames)
        {
            return MaterialFingerprint(material, expectedTextureNames, true);
        }

        private static string MaterialFingerprint(Material material, Dictionary<string, string> expectedTextureNames, bool includeTextureNames)
        {
            List<string> fields = new List<string>();
            fields.Add("SHADER=" + ShaderIdentity(material));
            HashSet<string> scalars = new HashSet<string>(StringComparer.Ordinal)
            {
                "m_ShaderKeywords", "m_LightmapFlags", "m_EnableInstancingVariants", "m_DoubleSidedGI", "m_CustomRenderQueue"
            };
            foreach (FieldInfo field in typeof(Material).GetFields(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic))
            {
                if (!scalars.Contains(field.Name)) continue;
                Type type = field.FieldType;
                if (type.IsPrimitive || type.IsEnum || type == typeof(string))
                    fields.Add("FIELD:" + field.Name + "=" + Convert.ToString(field.GetValue(material), CultureInfo.InvariantCulture));
            }
            foreach (KeyValuePair<FastPropertyName, UnityTexEnv> pair in material.m_SavedProperties.m_TexEnvs)
            {
                string textureName;
                if (!includeTextureNames) textureName = "<excluded>";
                else if (expectedTextureNames != null && expectedTextureNames.TryGetValue(pair.Key.name, out textureName)) { }
                else textureName = TextureName(pair.Value.m_Texture);
                fields.Add("TEX:" + pair.Key.name + "=" + textureName + ";scale=" + pair.Value.m_Scale.ToString() + ";offset=" + pair.Value.m_Offset.ToString());
            }
            foreach (KeyValuePair<FastPropertyName, float> pair in material.m_SavedProperties.m_Floats)
                fields.Add("FLOAT:" + pair.Key.name + "=" + pair.Value.ToString("R", CultureInfo.InvariantCulture));
            foreach (var pair in material.m_SavedProperties.m_Colors)
                fields.Add("COLOR:" + pair.Key.name + "=" + pair.Value.ToString());
            fields.Sort(StringComparer.Ordinal);
            return String.Join("\n", fields.ToArray());
        }

        private static string Sha256(string value)
        {
            using (SHA256 hash = SHA256.Create())
            {
                byte[] bytes = hash.ComputeHash(new UTF8Encoding(false).GetBytes(value));
                StringBuilder result = new StringBuilder(bytes.Length * 2);
                foreach (byte item in bytes) result.Append(item.ToString("X2", CultureInfo.InvariantCulture));
                return result.ToString();
            }
        }

        private static float MaterialFloat(Material material, string property)
        {
            foreach (KeyValuePair<FastPropertyName, float> pair in material.m_SavedProperties.m_Floats)
                if (pair.Key.name == property) return pair.Value;
            throw new InvalidDataException("Material lacks declared Cull property: " + material.m_Name + " " + property);
        }

        private static bool VerifyTwoSidedCull(
            Material material, string property, float expected, out string evidence)
        {
            if (Math.Abs(expected) > 0.000001f)
            {
                evidence = "expectedCullIsNotOff value=" + expected.ToString("R", CultureInfo.InvariantCulture);
                return false;
            }
            Shader shader = material.m_Shader == null || material.m_Shader.asset == null
                ? null : EnsureLoaded(material.m_Shader.asset) as Shader;
            if (shader == null || shader.m_ParsedForm == null || shader.m_ParsedForm.m_SubShaders == null)
            {
                evidence = "parsedShaderUnavailable";
                return false;
            }
            bool propertyPass = true;
            float propertyValue = 0.0f;
            if (!String.IsNullOrEmpty(property))
            {
                try
                {
                    propertyValue = MaterialFloat(material, property);
                    propertyPass = Math.Abs(propertyValue - expected) <= 0.000001f;
                }
                catch (InvalidDataException)
                {
                    propertyPass = false;
                }
            }
            int passCount = 0;
            int passEvidenceCount = 0;
            for (int subIndex = 0; subIndex < shader.m_ParsedForm.m_SubShaders.Count; subIndex++)
            {
                SerializedSubShader sub = shader.m_ParsedForm.m_SubShaders[subIndex];
                if (sub == null || sub.m_Passes == null) continue;
                for (int passIndex = 0; passIndex < sub.m_Passes.Count; passIndex++)
                {
                    SerializedPass pass = sub.m_Passes[passIndex];
                    passCount++;
                    if (pass == null || pass.m_State == null || pass.m_State.culling == null) continue;
                    SerializedShaderFloatValue cull = pass.m_State.culling;
                    string referencedProperty = cull.name == null ? String.Empty : cull.name.name;
                    bool passEvidence = String.IsNullOrEmpty(property)
                        ? String.IsNullOrEmpty(referencedProperty) && Math.Abs(cull.val) <= 0.000001f
                        : referencedProperty == property;
                    if (passEvidence) passEvidenceCount++;
                }
            }
            bool passAll = passCount > 0 && passCount == passEvidenceCount && propertyPass;
            evidence = "mode=" + (String.IsNullOrEmpty(property) ? "FIXED_PASS_CULL_OFF" : "MATERIAL_PROPERTY_CULL_OFF")
                + " property=" + property
                + " propertyValue=" + propertyValue.ToString("R", CultureInfo.InvariantCulture)
                + " passCount=" + passCount.ToString(CultureInfo.InvariantCulture)
                + " passEvidenceCount=" + passEvidenceCount.ToString(CultureInfo.InvariantCulture);
            return passAll;
        }

        private static string ShaderCullSignature(Shader shader, out int passCount, out int fixedCullOffCount)
        {
            if (shader == null || shader.m_ParsedForm == null || shader.m_ParsedForm.m_SubShaders == null)
                throw new InvalidDataException("Shader has no parsed subshader closure");
            List<string> rows = new List<string>();
            passCount = 0;
            fixedCullOffCount = 0;
            for (int subIndex = 0; subIndex < shader.m_ParsedForm.m_SubShaders.Count; subIndex++)
            {
                SerializedSubShader sub = shader.m_ParsedForm.m_SubShaders[subIndex];
                if (sub == null || sub.m_Passes == null) continue;
                for (int passIndex = 0; passIndex < sub.m_Passes.Count; passIndex++)
                {
                    SerializedPass pass = sub.m_Passes[passIndex];
                    if (pass == null || pass.m_State == null || pass.m_State.culling == null)
                        throw new InvalidDataException("Shader pass lacks serialized Cull state: sub=" + subIndex + " pass=" + passIndex);
                    SerializedShaderFloatValue cull = pass.m_State.culling;
                    string property = cull.name == null ? String.Empty : cull.name.name;
                    if (String.IsNullOrEmpty(property) && Math.Abs(cull.val) <= 0.000001f) fixedCullOffCount++;
                    rows.Add(subIndex.ToString(CultureInfo.InvariantCulture) + ":"
                        + passIndex.ToString(CultureInfo.InvariantCulture) + ":"
                        + property + ":" + cull.val.ToString("R", CultureInfo.InvariantCulture));
                    passCount++;
                }
            }
            if (passCount == 0) throw new InvalidDataException("Shader has no serialized passes");
            return Sha256(String.Join("\n", rows.ToArray()));
        }

        private static List<string> ParseOrderedCommaValues(string csv, string fieldName)
        {
            List<string> result = new List<string>();
            foreach (string raw in (csv ?? String.Empty).Split(new char[] { ',' }, StringSplitOptions.RemoveEmptyEntries))
            {
                string value = raw.Trim();
                if (value.Length == 0) throw new InvalidDataException("Empty " + fieldName + " value");
                result.Add(value);
            }
            if (result.Count == 0) throw new InvalidDataException("No " + fieldName + " values supplied");
            return result;
        }

        [Plugin]
        public static void RehydrateCopiedShaderClosuresFromSourceV003R006R003(
            UnityParser parser, UnityParser sourceParser, string sourceMaterialPathIdsCsv,
            string copiedMaterialNamesCsv, string reportPath)
        {
            List<string> lines = new List<string>();
            lines.Add("KKLIVE REHYDRATE COPIED SHADER CLOSURES FROM SOURCE V003 R006 R003");
            lines.Add("method=NEW_LOCAL_SHADER_THEN_SOURCE_SHADER_COPYTO_AND_REBIND");
            lines.Add("shaderCloneNameLookup=false");
            lines.Add("animatorOpened=false");
            string stage = "PARSE";
            try
            {
                List<string> pathValues = ParseOrderedCommaValues(sourceMaterialPathIdsCsv, "source material PathID");
                List<string> names = ParseOrderedCommaValues(copiedMaterialNamesCsv, "copied material name");
                if (pathValues.Count != names.Count)
                    throw new InvalidDataException("Source PathID and copied material lists differ in length");
                HashSet<long> seenPaths = new HashSet<long>();
                HashSet<string> seenNames = new HashSet<string>(StringComparer.Ordinal);
                for (int index = 0; index < names.Count; index++)
                {
                    stage = "REHYDRATE_" + names[index];
                    long sourcePathID;
                    if (!Int64.TryParse(pathValues[index], NumberStyles.Integer, CultureInfo.InvariantCulture, out sourcePathID)
                        || sourcePathID == 0 || !seenPaths.Add(sourcePathID) || !seenNames.Add(names[index]))
                        throw new InvalidDataException("Invalid or duplicate shader-rehydrate binding at index " + index);
                    Material sourceMaterial = FindMaterialByPathID(sourceParser.Cabinet, sourcePathID);
                    Material copiedMaterial = FindMaterial(parser.Cabinet, names[index]);
                    if (!String.Equals(sourceMaterial.m_Name, names[index], StringComparison.Ordinal))
                        throw new InvalidDataException("Copied material name does not match pinned source identity: "
                            + names[index] + " source=" + sourceMaterial.m_Name);
                    Shader sourceShader = sourceMaterial.m_Shader == null || sourceMaterial.m_Shader.asset == null
                        ? null : EnsureLoaded(sourceMaterial.m_Shader.asset) as Shader;
                    Shader previousShader = copiedMaterial.m_Shader == null || copiedMaterial.m_Shader.asset == null
                        ? null : EnsureLoaded(copiedMaterial.m_Shader.asset) as Shader;
                    if (sourceShader == null || previousShader == null)
                        throw new InvalidDataException("Source or copied material shader is unresolved: " + names[index]);

                    int sourcePassCount;
                    int sourceFixedOffCount;
                    string sourceCullSignature = ShaderCullSignature(sourceShader, out sourcePassCount, out sourceFixedOffCount);
                    Shader localShader = new Shader(parser.Cabinet);
                    long localShaderPathIDBeforeSave = localShader.pathID;
                    if (localShader.file != parser.Cabinet || !parser.Cabinet.Components.Contains(localShader))
                        throw new InvalidDataException("Fresh local shader allocation failed: " + names[index]);

                    // Shader.Clone resolves by name and can silently return a template shader.  CopyTo a
                    // newly allocated component instead, suppressing only legacy AssetBundle registration
                    // while preserving the serialized legacy name afterwards.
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
                    localShader.m_Name = legacyName;
                    copiedMaterial.m_Shader = new PPtr<Shader>(localShader);

                    int targetPassCount;
                    int targetFixedOffCount;
                    string targetCullSignature = ShaderCullSignature(localShader, out targetPassCount, out targetFixedOffCount);
                    bool exact = sourceCullSignature == targetCullSignature
                        && sourcePassCount == targetPassCount
                        && sourceFixedOffCount == targetFixedOffCount;
                    bool local = copiedMaterial.m_Shader.m_FileID == 0
                        && copiedMaterial.m_Shader.asset == localShader
                        && localShader.file == parser.Cabinet
                        && parser.Cabinet.Components.Contains(localShader)
                        && !System.Object.ReferenceEquals(previousShader, localShader);
                    if (!exact || !local)
                        throw new InvalidDataException("Copied shader closure did not exactly reproduce source Cull passes: " + names[index]);
                    lines.Add("MATERIAL name=" + names[index]
                        + " sourceMaterialPathID=" + sourcePathID.ToString(CultureInfo.InvariantCulture)
                        + " sourceShaderPathID=" + sourceShader.pathID.ToString(CultureInfo.InvariantCulture)
                        + " previousTargetShaderPathID=" + previousShader.pathID.ToString(CultureInfo.InvariantCulture)
                        + " localShaderPathIDBeforeSave=" + localShaderPathIDBeforeSave.ToString(CultureInfo.InvariantCulture)
                        + " sourcePassCount=" + sourcePassCount.ToString(CultureInfo.InvariantCulture)
                        + " targetPassCount=" + targetPassCount.ToString(CultureInfo.InvariantCulture)
                        + " sourceFixedCullOffCount=" + sourceFixedOffCount.ToString(CultureInfo.InvariantCulture)
                        + " targetFixedCullOffCount=" + targetFixedOffCount.ToString(CultureInfo.InvariantCulture)
                        + " cullSignature=" + sourceCullSignature
                        + " cullExact=" + exact + " localDistinctShader=" + local + " status=PASS");
                }
                lines.Add("materialCount=" + names.Count.ToString(CultureInfo.InvariantCulture));
                lines.Add("status=PASS_KKLIVE_SHADER_CLOSURE_REHYDRATE_V003_R006_R003");
                File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
            }
            catch (Exception ex)
            {
                lines.Add("failureStage=" + stage);
                lines.Add("exceptionType=" + ex.GetType().FullName);
                lines.Add("exceptionMessage=" + ex.Message);
                lines.Add("status=FAIL_KKLIVE_SHADER_CLOSURE_REHYDRATE_V003_R006_R003");
                File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
                throw;
            }
        }

        private static void WriteCanonicalString(BinaryWriter writer, string value)
        {
            byte[] bytes = new UTF8Encoding(false).GetBytes(value ?? String.Empty);
            writer.Write(bytes.Length);
            writer.Write(bytes);
        }

        private static string Sha256Bytes(byte[] value)
        {
            using (SHA256 hash = SHA256.Create())
            {
                byte[] bytes = hash.ComputeHash(value);
                StringBuilder result = new StringBuilder(bytes.Length * 2);
                foreach (byte item in bytes) result.Append(item.ToString("X2", CultureInfo.InvariantCulture));
                return result.ToString();
            }
        }

        private static string TextureClosureFingerprint(Texture2D texture)
        {
            if (texture == null) throw new InvalidDataException("Shader non-modifiable texture is unresolved");
            using (MemoryStream stream = new MemoryStream())
            {
                texture.WriteTo(stream);
                return Sha256Bytes(stream.ToArray());
            }
        }

        private static void WriteUIntList(BinaryWriter writer, List<uint> values)
        {
            writer.Write(values == null ? -1 : values.Count);
            if (values == null) return;
            foreach (uint value in values) writer.Write(value);
        }

        private static string ShaderClosureFingerprint(
            Shader shader, string normalizedLegacyName, HashSet<Shader> visiting)
        {
            if (shader == null || shader.file == null || shader.file.VersionNumber < AssetCabinet.VERSION_5_5_0
                || shader.m_ParsedForm == null)
                throw new InvalidDataException("Shader closure fingerprint requires a parsed Unity 5.5+ shader");
            if (!visiting.Add(shader)) throw new InvalidDataException("Shader dependency cycle is not supported");
            try
            {
                using (MemoryStream stream = new MemoryStream())
                using (BinaryWriter writer = new BinaryWriter(stream, new UTF8Encoding(false)))
                {
                    WriteCanonicalString(writer, normalizedLegacyName);
                    using (MemoryStream parsed = new MemoryStream())
                    {
                        shader.m_ParsedForm.WriteTo(parsed, shader.file.VersionNumber);
                        byte[] parsedBytes = parsed.ToArray();
                        writer.Write(parsedBytes.Length);
                        writer.Write(parsedBytes);
                    }
                    WriteUIntList(writer, shader.platforms);
                    WriteUIntList(writer, shader.offsets);
                    WriteUIntList(writer, shader.compressedLengths);
                    WriteUIntList(writer, shader.decompressedLengths);
                    byte[] blob = shader.compressedBlob ?? new byte[0];
                    writer.Write(blob.Length);
                    writer.Write(blob);
                    writer.Write(shader.m_ShaderIsBaked);

                    List<PPtr<Shader>> dependencies = shader.m_Dependencies ?? new List<PPtr<Shader>>();
                    writer.Write(dependencies.Count);
                    foreach (PPtr<Shader> dependency in dependencies)
                    {
                        Shader resolved = dependency == null || dependency.asset == null
                            ? null : EnsureLoaded(dependency.asset) as Shader;
                        if (resolved != null)
                        {
                            writer.Write((byte)1);
                            WriteCanonicalString(writer, ShaderClosureFingerprint(resolved, resolved.m_Name, visiting));
                        }
                        else
                        {
                            writer.Write((byte)0);
                            writer.Write(dependency == null ? 0 : dependency.m_FileID);
                            writer.Write(dependency == null ? 0L : dependency.m_PathID);
                            string reference = String.Empty;
                            if (dependency != null && dependency.m_FileID > 0
                                && dependency.m_FileID <= shader.file.References.Count)
                                reference = shader.file.References[dependency.m_FileID - 1].assetPath;
                            WriteCanonicalString(writer, reference);
                        }
                    }

                    List<KeyValuePair<string, PPtr<Texture2D>>> nonModifiable = shader.m_NonModifiableTextures
                        ?? new List<KeyValuePair<string, PPtr<Texture2D>>>();
                    writer.Write(nonModifiable.Count);
                    foreach (KeyValuePair<string, PPtr<Texture2D>> row in nonModifiable)
                    {
                        WriteCanonicalString(writer, row.Key);
                        Texture2D texture = row.Value == null || row.Value.asset == null
                            ? null : EnsureLoaded(row.Value.asset) as Texture2D;
                        if (texture != null)
                        {
                            writer.Write((byte)1);
                            WriteCanonicalString(writer, TextureClosureFingerprint(texture));
                        }
                        else
                        {
                            writer.Write((byte)0);
                            writer.Write(row.Value == null ? 0 : row.Value.m_FileID);
                            writer.Write(row.Value == null ? 0L : row.Value.m_PathID);
                        }
                    }
                    writer.Flush();
                    return Sha256Bytes(stream.ToArray());
                }
            }
            finally
            {
                visiting.Remove(shader);
            }
        }

        private static Shader FindMarkedShader(AssetCabinet cabinet, string marker, out int count)
        {
            Shader match = null;
            count = 0;
            foreach (Component raw in new List<Component>(cabinet.Components))
            {
                if (raw.classID1 != UnityClassID.Shader) continue;
                Shader shader = EnsureLoaded(cabinet, raw) as Shader;
                if (shader != null && String.Equals(shader.m_Name, marker, StringComparison.Ordinal))
                {
                    match = shader;
                    count++;
                }
            }
            return match;
        }

        [Plugin]
        public static void RehydrateOrReuseCopiedShaderClosuresFromSourceV003R006R004(
            UnityParser parser, UnityParser sourceParser, string sourceMaterialPathIdsCsv,
            string copiedMaterialNamesCsv, string reportPath)
        {
            List<string> lines = new List<string>();
            lines.Add("KKLIVE REHYDRATE OR REUSE COPIED SHADER CLOSURES V003 R006 R004");
            lines.Add("method=FULL_SHADER_CLOSURE_FINGERPRINT_MARKER_DEDUP");
            lines.Add("fingerprintCovers=SerializedShader|platforms|offsets|compressedLengths|decompressedLengths|compressedBlob|dependencies|nonModifiableTextures");
            lines.Add("shaderCloneNameLookup=false");
            lines.Add("animatorOpened=false");
            string stage = "PARSE";
            try
            {
                List<string> pathValues = ParseOrderedCommaValues(sourceMaterialPathIdsCsv, "source material PathID");
                List<string> names = ParseOrderedCommaValues(copiedMaterialNamesCsv, "copied material name");
                if (pathValues.Count != names.Count)
                    throw new InvalidDataException("Source PathID and copied material lists differ in length");
                HashSet<long> seenPaths = new HashSet<long>();
                HashSet<string> seenNames = new HashSet<string>(StringComparer.Ordinal);
                for (int index = 0; index < names.Count; index++)
                {
                    stage = "REHYDRATE_OR_REUSE_" + names[index];
                    long sourcePathID;
                    if (!Int64.TryParse(pathValues[index], NumberStyles.Integer, CultureInfo.InvariantCulture, out sourcePathID)
                        || sourcePathID == 0 || !seenPaths.Add(sourcePathID) || !seenNames.Add(names[index]))
                        throw new InvalidDataException("Invalid or duplicate shader-rehydrate binding at index " + index);
                    Material sourceMaterial = FindMaterialByPathID(sourceParser.Cabinet, sourcePathID);
                    Material copiedMaterial = FindMaterial(parser.Cabinet, names[index]);
                    if (!String.Equals(sourceMaterial.m_Name, names[index], StringComparison.Ordinal))
                        throw new InvalidDataException("Copied material name does not match pinned source identity: " + names[index]);
                    Shader sourceShader = sourceMaterial.m_Shader == null || sourceMaterial.m_Shader.asset == null
                        ? null : EnsureLoaded(sourceMaterial.m_Shader.asset) as Shader;
                    if (sourceShader == null || sourceShader.m_Name.Length != 0)
                        throw new InvalidDataException("Unity 5.5+ source shader must use an empty legacy m_Name: " + names[index]);
                    string sourceFingerprint = ShaderClosureFingerprint(
                        sourceShader, sourceShader.m_Name, new HashSet<Shader>());
                    string marker = ShaderMarkerPrefix + sourceFingerprint;
                    int markerCount;
                    Shader localShader = FindMarkedShader(parser.Cabinet, marker, out markerCount);
                    bool created = markerCount == 0;
                    if (markerCount > 1)
                        throw new InvalidDataException("Shader closure marker is not unique: " + marker + " count=" + markerCount);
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
                    }
                    else if (localShader.pathID == 0 || localShader.file != parser.Cabinet)
                        throw new InvalidDataException("Fresh-reopen shader marker did not resolve to a committed local shader: " + marker);

                    string targetFingerprint = ShaderClosureFingerprint(
                        localShader, sourceShader.m_Name, new HashSet<Shader>());
                    if (!String.Equals(sourceFingerprint, targetFingerprint, StringComparison.Ordinal))
                        throw new InvalidDataException("Existing shader marker content differs from the source closure: " + marker);
                    int sourcePassCount;
                    int sourceFixedOffCount;
                    int targetPassCount;
                    int targetFixedOffCount;
                    string sourceCullSignature = ShaderCullSignature(sourceShader, out sourcePassCount, out sourceFixedOffCount);
                    string targetCullSignature = ShaderCullSignature(localShader, out targetPassCount, out targetFixedOffCount);
                    bool cullExact = sourceCullSignature == targetCullSignature
                        && sourcePassCount == targetPassCount
                        && sourceFixedOffCount == targetFixedOffCount;
                    if (!cullExact) throw new InvalidDataException("Rehydrated shader Cull passes differ from source: " + names[index]);
                    copiedMaterial.m_Shader = new PPtr<Shader>(localShader);
                    bool local = copiedMaterial.m_Shader.m_FileID == 0
                        && copiedMaterial.m_Shader.asset == localShader
                        && localShader.file == parser.Cabinet
                        && parser.Cabinet.Components.Contains(localShader);
                    if (!local) throw new InvalidDataException("Copied material did not bind the local shader closure: " + names[index]);
                    lines.Add("MATERIAL name=" + names[index]
                        + " sourceMaterialPathID=" + sourcePathID.ToString(CultureInfo.InvariantCulture)
                        + " shaderClosureFingerprint=" + sourceFingerprint
                        + " marker=" + marker
                        + " markerCreated=" + created
                        + " localShaderPathID=" + localShader.pathID.ToString(CultureInfo.InvariantCulture)
                        + " sourcePassCount=" + sourcePassCount.ToString(CultureInfo.InvariantCulture)
                        + " targetPassCount=" + targetPassCount.ToString(CultureInfo.InvariantCulture)
                        + " sourceFixedCullOffCount=" + sourceFixedOffCount.ToString(CultureInfo.InvariantCulture)
                        + " targetFixedCullOffCount=" + targetFixedOffCount.ToString(CultureInfo.InvariantCulture)
                        + " fullClosureExact=True cullExact=True localShader=True status=PASS");
                }
                lines.Add("materialCount=" + names.Count.ToString(CultureInfo.InvariantCulture));
                lines.Add("status=PASS_KKLIVE_SHADER_CLOSURE_REHYDRATE_V003_R006_R004");
                File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
            }
            catch (Exception ex)
            {
                lines.Add("failureStage=" + stage);
                lines.Add("exceptionType=" + ex.GetType().FullName);
                lines.Add("exceptionMessage=" + ex.Message);
                lines.Add("status=FAIL_KKLIVE_SHADER_CLOSURE_REHYDRATE_V003_R006_R004");
                File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
                throw;
            }
        }

        [Plugin]
        public static void FinalizeRehydratedShaderMarkersV003R006R004(
            UnityParser parser, string targetMaterialNamesCsv, string reportPath)
        {
            List<string> lines = new List<string>();
            lines.Add("KKLIVE FINALIZE REHYDRATED SHADER MARKERS V003 R006 R004");
            lines.Add("method=RESTORE_EMPTY_UNITY55_LEGACY_SHADER_NAME_AFTER_DEDUP");
            string stage = "PARSE";
            try
            {
                List<string> names = ParseOrderedCommaValues(targetMaterialNamesCsv, "target material name");
                HashSet<string> uniqueNames = new HashSet<string>(StringComparer.Ordinal);
                HashSet<Shader> referenced = new HashSet<Shader>();
                foreach (string name in names)
                {
                    stage = "MATERIAL_" + name;
                    if (!uniqueNames.Add(name)) throw new InvalidDataException("Duplicate target material name: " + name);
                    Material material = FindMaterial(parser.Cabinet, name);
                    Shader shader = material.m_Shader == null || material.m_Shader.asset == null
                        ? null : EnsureLoaded(material.m_Shader.asset) as Shader;
                    if (shader == null || shader.file != parser.Cabinet || shader.pathID == 0
                        || !shader.m_Name.StartsWith(ShaderMarkerPrefix, StringComparison.Ordinal)
                        || shader.m_Name.Length != ShaderMarkerPrefix.Length + 64)
                        throw new InvalidDataException("Target material lacks a committed rehydrated shader marker: " + name);
                    referenced.Add(shader);
                }
                HashSet<Shader> allMarked = new HashSet<Shader>();
                HashSet<string> markers = new HashSet<string>(StringComparer.Ordinal);
                foreach (Component raw in new List<Component>(parser.Cabinet.Components))
                {
                    if (raw.classID1 != UnityClassID.Shader) continue;
                    Shader shader = EnsureLoaded(parser.Cabinet, raw) as Shader;
                    if (shader == null || !shader.m_Name.StartsWith(ShaderMarkerPrefix, StringComparison.Ordinal)) continue;
                    if (!markers.Add(shader.m_Name)) throw new InvalidDataException("Duplicate rehydrated shader marker: " + shader.m_Name);
                    allMarked.Add(shader);
                }
                if (allMarked.Count == 0 || !allMarked.SetEquals(referenced))
                    throw new InvalidDataException("Rehydrated shader markers are orphaned or incomplete: marked="
                        + allMarked.Count + " referenced=" + referenced.Count);
                foreach (Shader shader in allMarked)
                {
                    string marker = shader.m_Name;
                    shader.m_Name = String.Empty;
                    lines.Add("SHADER marker=" + marker + " pathID=" + shader.pathID.ToString(CultureInfo.InvariantCulture)
                        + " restoredLegacyName=<empty> status=PASS");
                }
                lines.Add("targetMaterialCount=" + names.Count.ToString(CultureInfo.InvariantCulture));
                lines.Add("uniqueShaderClosureCount=" + allMarked.Count.ToString(CultureInfo.InvariantCulture));
                lines.Add("status=PASS_KKLIVE_SHADER_MARKER_FINALIZE_V003_R006_R004");
                File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
            }
            catch (Exception ex)
            {
                lines.Add("failureStage=" + stage);
                lines.Add("exceptionType=" + ex.GetType().FullName);
                lines.Add("exceptionMessage=" + ex.Message);
                lines.Add("status=FAIL_KKLIVE_SHADER_MARKER_FINALIZE_V003_R006_R004");
                File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
                throw;
            }
        }

        private static bool HasLocalClosure(Material material, AssetCabinet cabinet)
        {
            if (material.file != cabinet || material.pathID == 0 || material.m_Shader == null
                || material.m_Shader.m_FileID != 0 || material.m_Shader.asset == null
                || EnsureLoaded(material.m_Shader.asset).file != cabinet) return false;
            foreach (KeyValuePair<FastPropertyName, UnityTexEnv> pair in material.m_SavedProperties.m_TexEnvs)
            {
                if (pair.Value.m_Texture == null || pair.Value.m_Texture.asset == null) continue;
                Texture2D texture = EnsureLoaded(pair.Value.m_Texture.asset) as Texture2D;
                if (pair.Value.m_Texture.m_FileID != 0 || texture == null || texture.file != cabinet || texture.pathID == 0) return false;
            }
            return true;
        }

        [Plugin]
        public static void StageCopiedAppearanceMaterialsWithoutAnimatorV002(
            UnityParser parser, string sourceToStagingCsv, string reportPath)
        {
            List<string> lines = new List<string>();
            lines.Add("KKLIVE STAGE COPIED APPEARANCE MATERIALS WITHOUT ANIMATOR V002");
            lines.Add("animatorOpened=false");
            string stage = "PARSE";
            try
            {
                foreach (KeyValuePair<string, string> row in ParseBindings(sourceToStagingCsv, false))
                {
                    stage = "STAGE_" + row.Key;
                    Material material = FindMaterial(parser.Cabinet, row.Key);
                    RenameMaterial(parser.Cabinet, material, row.Value);
                    lines.Add("MATERIAL source=" + row.Key + " staging=" + row.Value + " pathID=" + material.pathID + " status=PASS");
                }
                lines.Add("status=PASS_KKLIVE_STAGE_APPEARANCE_MATERIALS_V002");
                File.WriteAllLines(reportPath, lines.ToArray());
            }
            catch (Exception ex)
            {
                lines.Add("failureStage=" + stage);
                lines.Add("exceptionType=" + ex.GetType().FullName);
                lines.Add("exceptionMessage=" + ex.Message);
                lines.Add("status=FAIL_KKLIVE_STAGE_APPEARANCE_MATERIALS_V002");
                File.WriteAllLines(reportPath, lines.ToArray());
                throw;
            }
        }

        private static Material FindP4CopyObsoleteMaterial(AssetCabinet cabinet, string originalName)
        {
            string suffix = "_" + originalName;
            Material match = null;
            int count = 0;
            foreach (Component raw in new List<Component>(cabinet.Components))
            {
                if (raw.classID1 != UnityClassID.Material) continue;
                Material material = EnsureLoaded(cabinet, raw) as Material;
                if (material != null
                    && material.m_Name.StartsWith(P4CopyObsoletePrefix, StringComparison.Ordinal)
                    && material.m_Name.EndsWith(suffix, StringComparison.Ordinal))
                {
                    match = material;
                    count++;
                }
            }
            if (count != 1 || match == null)
                throw new InvalidDataException("P4 copy obsolete identity target is not unique: " + originalName + " count=" + count);
            return match;
        }

        [Plugin]
        public static void PrepareCopiedAppearanceStagingV003R006(
            UnityParser parser, string sourceToStagingCsv, string identitySourceToTargetCsv,
            string reportPath)
        {
            List<string> lines = new List<string>();
            lines.Add("KKLIVE PREPARE COPIED APPEARANCE STAGING V003 R006");
            lines.Add("method=STAGE_COPIED_SOURCE_THEN_RESTORE_SAME_NAME_TARGET_IDENTITY");
            lines.Add("animatorOpened=false");
            string stage = "PARSE";
            try
            {
                Dictionary<string, string> staging = ParseBindings(sourceToStagingCsv, false);
                Dictionary<string, string> identities = ParseBindings(identitySourceToTargetCsv, true);
                foreach (KeyValuePair<string, string> row in identities)
                {
                    if (!staging.ContainsKey(row.Key) || row.Key != row.Value)
                        throw new InvalidDataException("Identity restore must be an exact declared source=target pair: " + row.Key);
                }
                foreach (KeyValuePair<string, string> row in staging)
                {
                    stage = "STAGE_" + row.Key;
                    Material copied = FindMaterial(parser.Cabinet, row.Key);
                    long copiedPathID = copied.pathID;
                    RenameMaterial(parser.Cabinet, copied, row.Value);
                    lines.Add("STAGE source=" + row.Key + " staging=" + row.Value + " copiedPathID=" + copiedPathID + " status=PASS");

                    string targetName;
                    if (identities.TryGetValue(row.Key, out targetName))
                    {
                        stage = "RESTORE_IDENTITY_TARGET_" + targetName;
                        Material target = FindP4CopyObsoleteMaterial(parser.Cabinet, targetName);
                        long targetPathID = target.pathID;
                        RenameMaterial(parser.Cabinet, target, targetName);
                        if (FindMaterial(parser.Cabinet, targetName).pathID != targetPathID
                            || FindMaterial(parser.Cabinet, row.Value).pathID != copiedPathID)
                            throw new InvalidDataException("Identity staging did not preserve copied/target identities: " + targetName);
                        lines.Add("RESTORE target=" + targetName + " targetPathID=" + targetPathID + " status=PASS");
                    }
                }
                lines.Add("status=PASS_KKLIVE_PREPARE_APPEARANCE_STAGING_V003_R006");
                File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
            }
            catch (Exception ex)
            {
                lines.Add("failureStage=" + stage);
                lines.Add("exceptionType=" + ex.GetType().FullName);
                lines.Add("exceptionMessage=" + ex.Message);
                lines.Add("status=FAIL_KKLIVE_PREPARE_APPEARANCE_STAGING_V003_R006");
                File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
                throw;
            }
        }

        [Plugin]
        public static void ApplyAppearanceMaterialGroupWithoutAnimatorV003(
            UnityParser parser, string sourceToTargetCsv, string textureOverridesCsv, string reportPath)
        {
            List<string> lines = new List<string>();
            lines.Add("KKLIVE APPLY APPEARANCE MATERIAL GROUP WITHOUT ANIMATOR V003");
            lines.Add("method=FULL_MATERIAL_COPY_TO_EXISTING_TARGET_PRESERVE_TARGET_NAME_PATHID");
            lines.Add("animatorOpened=false");
            string stage = "PARSE";
            try
            {
                Dictionary<string, Dictionary<string, string>> overrides = ParseOverrides(textureOverridesCsv);
                MethodInfo copyMethod = typeof(Material).GetMethod("CopyTo", new Type[] { typeof(Material), typeof(bool) });
                if (copyMethod == null) throw new MissingMethodException(typeof(Material).FullName, "CopyTo(Material, Boolean)");
                foreach (KeyValuePair<string, string> row in ParseBindings(sourceToTargetCsv, false))
                {
                    stage = "COPY_" + row.Key + "_TO_" + row.Value;
                    if (row.Key == row.Value)
                        throw new InvalidDataException("Source material name must differ from target material name: " + row.Key);
                    Material source = FindMaterial(parser.Cabinet, row.Key);
                    Material target = FindMaterial(parser.Cabinet, row.Value);
                    long targetPathID = target.pathID;
                    AssetCabinet targetFile = target.file;
                    copyMethod.Invoke(source, new object[] { target, false });
                    target.m_Name = row.Value;
                    if (target.pathID != targetPathID || target.file != targetFile)
                        throw new InvalidDataException("Material CopyTo mutated target identity: " + row.Value);
                    Dictionary<string, string> materialOverrides;
                    if (overrides.TryGetValue(row.Value, out materialOverrides))
                    {
                        foreach (KeyValuePair<string, string> replacement in materialOverrides)
                        {
                            stage = "OVERRIDE_" + row.Value + "_" + replacement.Key;
                            int index = FindTexEnv(target, replacement.Key);
                            if (index < 0) throw new InvalidDataException("Material lacks override property: " + row.Value + " " + replacement.Key);
                            Texture2D texture = FindTexture(parser.Cabinet, replacement.Value);
                            target.m_SavedProperties.m_TexEnvs[index].Value.m_Texture = new PPtr<Texture2D>(texture);
                            lines.Add("OVERRIDE material=" + row.Value + " property=" + replacement.Key + " texture=" + replacement.Value);
                        }
                    }
                    bool local = HasLocalClosure(target, parser.Cabinet);
                    if (!local) throw new InvalidDataException("Applied target lacks local shader/texture closure: " + row.Value);
                    RenameMaterial(parser.Cabinet, source, ObsoletePrefix + source.pathID + "_" + row.Key);
                    lines.Add("MATERIAL source=" + row.Key + " target=" + row.Value + " targetPathID=" + target.pathID
                        + " texEnvCount=" + target.m_SavedProperties.m_TexEnvs.Count
                        + " floatCount=" + target.m_SavedProperties.m_Floats.Count
                        + " colorCount=" + target.m_SavedProperties.m_Colors.Count
                        + " localClosure=" + local + " status=PASS");
                }
                lines.Add("status=PASS_KKLIVE_APPLY_APPEARANCE_GROUP_V003");
                File.WriteAllLines(reportPath, lines.ToArray());
            }
            catch (Exception ex)
            {
                lines.Add("failureStage=" + stage);
                lines.Add("exceptionType=" + ex.GetType().FullName);
                lines.Add("exceptionMessage=" + ex.Message);
                lines.Add("exceptionStack=" + ex.StackTrace);
                lines.Add("status=FAIL_KKLIVE_APPLY_APPEARANCE_GROUP_V003");
                File.WriteAllLines(reportPath, lines.ToArray());
                throw;
            }
        }

        [Plugin]
        public static void BindExistingAppearanceMaterialsWithoutAnimatorV002(
            UnityParser parser, string rendererMaterialsCsv, string reportPath)
        {
            List<string> lines = new List<string>();
            lines.Add("KKLIVE BIND EXISTING APPEARANCE MATERIALS WITHOUT ANIMATOR V002");
            lines.Add("animatorOpened=false");
            lines.Add("rendererBundleRegisterForUpdate=false");
            string stage = "PARSE";
            try
            {
                foreach (KeyValuePair<string, string[]> assignment in ParseRendererMaterials(rendererMaterialsCsv))
                {
                    stage = "BIND_" + assignment.Key;
                    SkinnedMeshRenderer renderer = FindRenderer(parser.Cabinet, assignment.Key);
                    UnityPlugin.Mesh mesh = renderer.m_Mesh == null ? null : EnsureLoaded(renderer.m_Mesh.asset) as UnityPlugin.Mesh;
                    if (mesh == null || mesh.m_SubMeshes.Count != assignment.Value.Length)
                        throw new InvalidDataException("Renderer submesh/material mismatch: " + assignment.Key);
                    renderer.m_Materials.Clear();
                    foreach (string name in assignment.Value)
                    {
                        Material material = FindMaterial(parser.Cabinet, name);
                        if (!HasLocalClosure(material, parser.Cabinet))
                            throw new InvalidDataException("Renderer target lacks local appearance closure: " + name);
                        renderer.m_Materials.Add(new PPtr<Material>(material));
                    }
                    lines.Add("RENDERER name=" + assignment.Key + " materials=" + String.Join("|", assignment.Value) + " status=PASS");
                }
                lines.Add("status=PASS_KKLIVE_BIND_EXISTING_APPEARANCE_MATERIALS_V002");
                File.WriteAllLines(reportPath, lines.ToArray());
            }
            catch (Exception ex)
            {
                lines.Add("failureStage=" + stage);
                lines.Add("exceptionType=" + ex.GetType().FullName);
                lines.Add("exceptionMessage=" + ex.Message);
                lines.Add("exceptionStack=" + ex.StackTrace);
                lines.Add("status=FAIL_KKLIVE_BIND_EXISTING_APPEARANCE_MATERIALS_V002");
                File.WriteAllLines(reportPath, lines.ToArray());
                throw;
            }
        }

        [Plugin]
        public static void BindAppearanceMaterialsWithoutAnimatorV002(
            UnityParser parser, string stagingToTargetCsv, string textureOverridesCsv,
            string rendererMaterialsCsv, string reportPath)
        {
            List<string> lines = new List<string>();
            lines.Add("KKLIVE BIND APPEARANCE MATERIALS WITHOUT ANIMATOR V002");
            lines.Add("animatorOpened=false");
            lines.Add("rendererBundleRegisterForUpdate=false");
            string stage = "PARSE";
            try
            {
                Dictionary<string, string> mappings = ParseBindings(stagingToTargetCsv, false);
                Dictionary<string, Dictionary<string, string>> overrides = ParseOverrides(textureOverridesCsv);
                Dictionary<string, Material> selected = new Dictionary<string, Material>(StringComparer.Ordinal);
                foreach (KeyValuePair<string, string> row in mappings)
                {
                    stage = "RENAME_" + row.Value;
                    Material staged = FindMaterial(parser.Cabinet, row.Key);
                    Material oldTarget = FindMaterial(parser.Cabinet, row.Value);
                    RenameMaterial(parser.Cabinet, oldTarget, ObsoletePrefix + oldTarget.pathID + "_" + row.Value);
                    RenameMaterial(parser.Cabinet, staged, row.Value);
                    Dictionary<string, string> materialOverrides;
                    if (overrides.TryGetValue(row.Value, out materialOverrides))
                    {
                        foreach (KeyValuePair<string, string> replacement in materialOverrides)
                        {
                            stage = "OVERRIDE_" + row.Value + "_" + replacement.Key;
                            int index = FindTexEnv(staged, replacement.Key);
                            if (index < 0) throw new InvalidDataException("Material lacks override property: " + row.Value + " " + replacement.Key);
                            Texture2D texture = FindTexture(parser.Cabinet, replacement.Value);
                            staged.m_SavedProperties.m_TexEnvs[index].Value.m_Texture = new PPtr<Texture2D>(texture);
                            lines.Add("OVERRIDE material=" + row.Value + " property=" + replacement.Key + " texture=" + replacement.Value);
                        }
                    }
                    selected.Add(row.Value, staged);
                    lines.Add("MATERIAL staging=" + row.Key + " target=" + row.Value + " pathID=" + staged.pathID + " localClosure=" + HasLocalClosure(staged, parser.Cabinet) + " status=PASS");
                }
                foreach (KeyValuePair<string, string[]> assignment in ParseRendererMaterials(rendererMaterialsCsv))
                {
                    stage = "BIND_" + assignment.Key;
                    SkinnedMeshRenderer renderer = FindRenderer(parser.Cabinet, assignment.Key);
                    UnityPlugin.Mesh mesh = renderer.m_Mesh == null ? null : EnsureLoaded(renderer.m_Mesh.asset) as UnityPlugin.Mesh;
                    if (mesh == null || mesh.m_SubMeshes.Count != assignment.Value.Length)
                        throw new InvalidDataException("Renderer submesh/material mismatch: " + assignment.Key);
                    renderer.m_Materials.Clear();
                    foreach (string name in assignment.Value)
                    {
                        Material material;
                        if (!selected.TryGetValue(name, out material)) throw new InvalidDataException("Renderer references undeclared target material: " + name);
                        renderer.m_Materials.Add(new PPtr<Material>(material));
                    }
                    lines.Add("RENDERER name=" + assignment.Key + " materials=" + String.Join("|", assignment.Value) + " status=PASS");
                }
                lines.Add("status=PASS_KKLIVE_BIND_APPEARANCE_MATERIALS_V002");
                File.WriteAllLines(reportPath, lines.ToArray());
            }
            catch (Exception ex)
            {
                lines.Add("failureStage=" + stage);
                lines.Add("exceptionType=" + ex.GetType().FullName);
                lines.Add("exceptionMessage=" + ex.Message);
                lines.Add("status=FAIL_KKLIVE_BIND_APPEARANCE_MATERIALS_V002");
                File.WriteAllLines(reportPath, lines.ToArray());
                throw;
            }
        }

        [Plugin]
        public static void AuditAppearanceMaterialsAgainstSourceWithoutAnimatorV002(
            UnityParser parser, UnityParser sourceParser, string sourcePathIdToTargetCsv,
            string textureOverridesCsv, string reportPath)
        {
            List<string> lines = new List<string>();
            lines.Add("KKLIVE APPEARANCE MATERIAL SOURCE AUDIT WITHOUT ANIMATOR V002");
            lines.Add("animatorOpened=false");
            lines.Add("compareShaderKeywordsTexEnvSTFloatsColorsQueueFlags=true");
            int failures = 0;
            string stage = "PARSE";
            try
            {
                Dictionary<string, Dictionary<string, string>> overrides = ParseOverrides(textureOverridesCsv);
                foreach (KeyValuePair<string, string> row in ParseBindings(sourcePathIdToTargetCsv, false))
                {
                    stage = "AUDIT_" + row.Value;
                    long pathID;
                    if (!Int64.TryParse(row.Key, out pathID) || pathID == 0) throw new InvalidDataException("Invalid source material PathID: " + row.Key);
                    Material source = FindMaterialByPathID(sourceParser.Cabinet, pathID);
                    Material target = FindMaterial(parser.Cabinet, row.Value);
                    Dictionary<string, string> materialOverrides = null;
                    overrides.TryGetValue(row.Value, out materialOverrides);
                    string expected = MaterialFingerprint(source, materialOverrides);
                    string actual = MaterialFingerprint(target, null);
                    bool exact = expected == actual;
                    bool local = HasLocalClosure(target, parser.Cabinet);
                    bool pass = exact && local;
                    if (!pass) failures++;
                    lines.Add("MATERIAL sourceName=" + source.m_Name + " sourcePathID=" + pathID + " targetName=" + row.Value
                        + " targetPathID=" + target.pathID + " shader=" + ShaderIdentity(target)
                        + " texEnvCount=" + target.m_SavedProperties.m_TexEnvs.Count
                        + " floatCount=" + target.m_SavedProperties.m_Floats.Count
                        + " colorCount=" + target.m_SavedProperties.m_Colors.Count
                        + " propertiesExact=" + exact + " localClosure=" + local + " status=" + (pass ? "PASS" : "FAIL"));
                }
                lines.Add("failures=" + failures);
                lines.Add("status=" + (failures == 0 ? "PASS_KKLIVE_APPEARANCE_SOURCE_AUDIT_V002" : "FAIL_KKLIVE_APPEARANCE_SOURCE_AUDIT_V002"));
                File.WriteAllLines(reportPath, lines.ToArray());
                if (failures != 0) throw new InvalidDataException("Appearance material source audit failed: " + failures);
            }
            catch (Exception ex)
            {
                lines.Add("failureStage=" + stage);
                lines.Add("exceptionType=" + ex.GetType().FullName);
                lines.Add("exceptionMessage=" + ex.Message);
                lines.Add("status=FAIL_KKLIVE_APPEARANCE_SOURCE_AUDIT_V002");
                File.WriteAllLines(reportPath, lines.ToArray());
                throw;
            }
        }

        [Plugin]
        public static void AuditAppearanceRendererBindingsWithoutAnimatorV002(
            UnityParser parser, string rendererMaterialsCsv, string reportPath)
        {
            List<string> lines = new List<string>();
            lines.Add("KKLIVE APPEARANCE RENDERER AUDIT WITHOUT ANIMATOR V002");
            lines.Add("animatorOpened=false");
            int failures = 0;
            foreach (KeyValuePair<string, string[]> assignment in ParseRendererMaterials(rendererMaterialsCsv))
            {
                SkinnedMeshRenderer renderer = FindRenderer(parser.Cabinet, assignment.Key);
                UnityPlugin.Mesh mesh = renderer.m_Mesh == null ? null : EnsureLoaded(renderer.m_Mesh.asset) as UnityPlugin.Mesh;
                bool pass = mesh != null && mesh.m_SubMeshes.Count == assignment.Value.Length && renderer.m_Materials.Count == assignment.Value.Length;
                List<string> actual = new List<string>();
                for (int index = 0; index < renderer.m_Materials.Count; index++)
                {
                    Material material = EnsureLoaded(renderer.m_Materials[index].asset) as Material;
                    actual.Add(material == null ? "<null>" : material.m_Name);
                    if (index >= assignment.Value.Length || renderer.m_Materials[index].m_FileID != 0 || material == null
                        || material.file != parser.Cabinet || material.m_Name != assignment.Value[index]) pass = false;
                }
                if (!pass) failures++;
                lines.Add("RENDERER name=" + assignment.Key + " expected=" + String.Join("|", assignment.Value)
                    + " actual=" + String.Join("|", actual.ToArray()) + " status=" + (pass ? "PASS" : "FAIL"));
            }
            lines.Add("failures=" + failures);
            lines.Add("freshReopenCount=1");
            lines.Add("status=" + (failures == 0 ? "PASS_KKLIVE_APPEARANCE_RENDERER_AUDIT_V002" : "FAIL_KKLIVE_APPEARANCE_RENDERER_AUDIT_V002"));
            File.WriteAllLines(reportPath, lines.ToArray());
            if (failures != 0) throw new InvalidDataException("Appearance renderer audit failed: " + failures);
        }

        private sealed class RendererPlan
        {
            public string Path;
            public string Kind;
            public List<string> Materials = new List<string>();
            public List<string> Semantics = new List<string>();
        }

        private static List<RendererPlan> ReadRendererPlan(string path)
        {
            string[] lines = File.ReadAllLines(path, Encoding.UTF8);
            if (lines.Length < 2 || lines[0] != "rendererPath\trendererKind\tsubmesh\tmaterialName\tsemanticMaterialId")
                throw new InvalidDataException("Renderer semantic plan header is invalid");
            Dictionary<string, RendererPlan> byKey = new Dictionary<string, RendererPlan>(StringComparer.Ordinal);
            List<RendererPlan> result = new List<RendererPlan>();
            for (int lineIndex = 1; lineIndex < lines.Length; lineIndex++)
            {
                if (String.IsNullOrWhiteSpace(lines[lineIndex])) continue;
                string[] columns = lines[lineIndex].Split(new char[] { '\t' }, StringSplitOptions.None);
                int submesh;
                if (columns.Length != 5 || !Int32.TryParse(columns[2], NumberStyles.None, CultureInfo.InvariantCulture, out submesh))
                    throw new InvalidDataException("Renderer semantic plan row is invalid: " + lines[lineIndex]);
                string key = columns[1] + "\t" + columns[0];
                RendererPlan row;
                if (!byKey.TryGetValue(key, out row))
                {
                    row = new RendererPlan { Path = columns[0], Kind = columns[1] };
                    byKey.Add(key, row);
                    result.Add(row);
                }
                if (submesh != row.Materials.Count || columns[3].Length == 0 || columns[4].Length == 0)
                    throw new InvalidDataException("Renderer semantic plan must be ordered and complete: " + lines[lineIndex]);
                row.Materials.Add(columns[3]);
                row.Semantics.Add(columns[4]);
            }
            if (result.Count == 0) throw new InvalidDataException("Renderer semantic plan is empty");
            return result;
        }

        private static HashSet<string> ParseCommaNames(string csv)
        {
            HashSet<string> result = new HashSet<string>(StringComparer.Ordinal);
            foreach (string raw in (csv ?? String.Empty).Split(new char[] { ',' }, StringSplitOptions.RemoveEmptyEntries))
            {
                string name = raw.Trim();
                if (name.Length == 0 || !result.Add(name))
                    throw new InvalidDataException("Empty or duplicate material cleanup name: " + raw);
            }
            return result;
        }

        private static bool MaterialIsReferenced(AssetCabinet cabinet, Material material)
        {
            foreach (Component raw in new List<Component>(cabinet.Components))
            {
                if (raw.classID1 != UnityClassID.SkinnedMeshRenderer && raw.classID1 != UnityClassID.MeshRenderer) continue;
                Renderer renderer = EnsureLoaded(cabinet, raw) as Renderer;
                if (renderer == null) continue;
                foreach (PPtr<Material> pointer in renderer.m_Materials)
                {
                    Material candidate = pointer == null || pointer.asset == null
                        ? null : EnsureLoaded(pointer.asset) as Material;
                    if (candidate == material) return true;
                }
            }
            return false;
        }

        [Plugin]
        public static void CleanupObsoleteAppearanceMaterialsV003(
            Unity3dEditor editor, string removableMaterialNamesCsv, string reportPath)
        {
            HashSet<string> removableNames = ParseCommaNames(removableMaterialNamesCsv);
            List<Material> obsolete = new List<Material>();
            foreach (Component raw in new List<Component>(editor.Parser.Cabinet.Components))
            {
                if (raw.classID1 != UnityClassID.Material) continue;
                Material material = EnsureLoaded(editor.Parser.Cabinet, raw) as Material;
                if (material != null && (material.m_Name.StartsWith(ObsoletePrefix, StringComparison.Ordinal)
                    || material.m_Name.StartsWith(P4CopyObsoletePrefix, StringComparison.Ordinal)
                    || removableNames.Contains(material.m_Name)))
                    obsolete.Add(material);
            }
            List<string> lines = new List<string>();
            lines.Add("KKLIVE CLEANUP OBSOLETE APPEARANCE MATERIALS V003");
            foreach (Material material in obsolete)
            {
                if (MaterialIsReferenced(editor.Parser.Cabinet, material))
                    throw new InvalidDataException("Cleanup candidate is still renderer-referenced: " + material.m_Name);
                lines.Add("REMOVE name=" + material.m_Name + " pathID=" + material.pathID);
                editor.RemoveAsset(material);
            }
            int residual = 0;
            foreach (Component raw in new List<Component>(editor.Parser.Cabinet.Components))
            {
                if (raw.classID1 != UnityClassID.Material) continue;
                Material material = EnsureLoaded(editor.Parser.Cabinet, raw) as Material;
                if (material != null && (material.m_Name.StartsWith(ObsoletePrefix, StringComparison.Ordinal)
                    || material.m_Name.StartsWith(P4CopyObsoletePrefix, StringComparison.Ordinal)
                    || removableNames.Contains(material.m_Name))) residual++;
            }
            lines.Add("removed=" + obsolete.Count.ToString(CultureInfo.InvariantCulture));
            lines.Add("residualObsolete=" + residual.ToString(CultureInfo.InvariantCulture));
            lines.Add("status=" + (residual == 0 ? "PASS_KKLIVE_APPEARANCE_CLEANUP_V003" : "FAIL_KKLIVE_APPEARANCE_CLEANUP_V003"));
            File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
            if (residual != 0) throw new InvalidDataException("Obsolete appearance materials remain: " + residual);
        }

        [Plugin]
        public static void AuditAppearanceMaterialCleanupV003(
            UnityParser parser, string removableMaterialNamesCsv, string reportPath)
        {
            HashSet<string> removableNames = ParseCommaNames(removableMaterialNamesCsv);
            List<string> residualNames = new List<string>();
            foreach (Component raw in new List<Component>(parser.Cabinet.Components))
            {
                if (raw.classID1 != UnityClassID.Material) continue;
                Material material = EnsureLoaded(parser.Cabinet, raw) as Material;
                if (material != null && (material.m_Name.StartsWith(ObsoletePrefix, StringComparison.Ordinal)
                    || material.m_Name.StartsWith(P4CopyObsoletePrefix, StringComparison.Ordinal)
                    || removableNames.Contains(material.m_Name))) residualNames.Add(material.m_Name);
            }
            List<string> lines = new List<string>();
            lines.Add("KKLIVE AUDIT APPEARANCE MATERIAL CLEANUP V003");
            lines.Add("residual=" + residualNames.Count.ToString(CultureInfo.InvariantCulture));
            lines.Add("residualNames=" + String.Join("|", residualNames.ToArray()));
            lines.Add("status=" + (residualNames.Count == 0
                ? "PASS_KKLIVE_APPEARANCE_CLEANUP_AUDIT_V003"
                : "FAIL_KKLIVE_APPEARANCE_CLEANUP_AUDIT_V003"));
            File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
            if (residualNames.Count != 0)
                throw new InvalidDataException("Appearance cleanup fresh audit failed: " + residualNames.Count);
        }

        [Plugin]
        public static void BindAppearanceRendererSemanticPlanV003(
            UnityParser parser, string rendererPlanTsv, string reportPath)
        {
            List<string> lines = new List<string>();
            lines.Add("KKLIVE BIND APPEARANCE RENDERER SEMANTIC PLAN V003");
            lines.Add("animatorOpened=false");
            lines.Add("rendererBundleRegisterForUpdate=false");
            int failures = 0;
            foreach (RendererPlan plan in ReadRendererPlan(rendererPlanTsv))
            {
                Renderer renderer = FindRendererAtPath(parser.Cabinet, plan.Path, plan.Kind);
                UnityPlugin.Mesh mesh = MeshOf(renderer);
                bool pass = mesh != null && mesh.m_SubMeshes.Count == plan.Materials.Count;
                if (pass)
                {
                    renderer.m_Materials.Clear();
                    foreach (string name in plan.Materials)
                    {
                        Material material = FindMaterial(parser.Cabinet, name);
                        if (!HasLocalClosure(material, parser.Cabinet)) pass = false;
                        renderer.m_Materials.Add(new PPtr<Material>(material));
                    }
                }
                if (!pass) failures++;
                lines.Add("RENDERER path=" + plan.Path + " kind=" + plan.Kind
                    + " materials=" + String.Join("|", plan.Materials.ToArray())
                    + " semantics=" + String.Join("|", plan.Semantics.ToArray())
                    + " status=" + (pass ? "PASS" : "FAIL"));
            }
            lines.Add("failures=" + failures.ToString(CultureInfo.InvariantCulture));
            lines.Add("status=" + (failures == 0 ? "PASS_KKLIVE_APPEARANCE_BIND_V003" : "FAIL_KKLIVE_APPEARANCE_BIND_V003"));
            File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
            if (failures != 0) throw new InvalidDataException("Appearance semantic renderer binding failed: " + failures);
        }

        [Plugin]
        public static void AuditAppearanceRendererSemanticPlanV003(
            UnityParser parser, string rendererPlanTsv, string reportPath)
        {
            List<string> lines = new List<string>();
            lines.Add("KKLIVE AUDIT APPEARANCE RENDERER SEMANTIC PLAN V003");
            lines.Add("animatorOpened=false");
            int failures = 0;
            foreach (RendererPlan plan in ReadRendererPlan(rendererPlanTsv))
            {
                Renderer renderer = FindRendererAtPath(parser.Cabinet, plan.Path, plan.Kind);
                UnityPlugin.Mesh mesh = MeshOf(renderer);
                bool pass = mesh != null && mesh.m_SubMeshes.Count == plan.Materials.Count
                    && renderer.m_Materials.Count == plan.Materials.Count;
                List<string> actual = new List<string>();
                for (int index = 0; index < renderer.m_Materials.Count; index++)
                {
                    Material material = renderer.m_Materials[index] == null
                        ? null : EnsureLoaded(renderer.m_Materials[index].asset) as Material;
                    string name = material == null ? "<null>" : material.m_Name;
                    actual.Add(name);
                    if (index >= plan.Materials.Count || renderer.m_Materials[index].m_FileID != 0
                        || material == null || material.file != parser.Cabinet || name != plan.Materials[index]
                        || !HasLocalClosure(material, parser.Cabinet)) pass = false;
                }
                if (!pass) failures++;
                lines.Add("RENDERER path=" + plan.Path + " kind=" + plan.Kind
                    + " expected=" + String.Join("|", plan.Materials.ToArray())
                    + " actual=" + String.Join("|", actual.ToArray())
                    + " semantics=" + String.Join("|", plan.Semantics.ToArray())
                    + " status=" + (pass ? "PASS" : "FAIL"));
            }
            lines.Add("failures=" + failures.ToString(CultureInfo.InvariantCulture));
            lines.Add("freshReopenCount=1");
            lines.Add("status=" + (failures == 0 ? "PASS_KKLIVE_APPEARANCE_RENDERER_AUDIT_V003" : "FAIL_KKLIVE_APPEARANCE_RENDERER_AUDIT_V003"));
            File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
            if (failures != 0) throw new InvalidDataException("Appearance semantic renderer audit failed: " + failures);
        }

        [Plugin]
        public static void AuditAppearanceMaterialSemanticPlanV003(
            UnityParser parser, UnityParser sourceParser, string materialPlanTsv,
            string textureOverridesCsv, string reportPath)
        {
            string[] rows = File.ReadAllLines(materialPlanTsv, Encoding.UTF8);
            if (rows.Length < 2 || rows[0] != "sourceMaterialName\tsourceMaterialPathId\ttargetMaterialName\tsemanticMaterialId\tfingerprintAlgorithm\tnonTextureAppearanceFingerprint\tfullAppearanceFingerprint\tsurfaceIntent\tcullAuthority\tcullProperty\tcullExpectedValue")
                throw new InvalidDataException("Material semantic plan header is invalid");
            Dictionary<string, Dictionary<string, string>> overrides = ParseOverrides(textureOverridesCsv);
            List<string> lines = new List<string>();
            lines.Add("KKLIVE AUDIT APPEARANCE MATERIAL SEMANTIC PLAN V003");
            lines.Add("compareShaderKeywordsTexEnvSTFloatsColorsQueueFlags=true");
            int failures = 0;
            for (int lineIndex = 1; lineIndex < rows.Length; lineIndex++)
            {
                if (String.IsNullOrWhiteSpace(rows[lineIndex])) continue;
                string[] columns = rows[lineIndex].Split(new char[] { '\t' }, StringSplitOptions.None);
                long sourcePathId;
                float cullExpected = 0.0f;
                if (columns.Length != 11 || !Int64.TryParse(columns[1], NumberStyles.Integer, CultureInfo.InvariantCulture, out sourcePathId))
                    throw new InvalidDataException("Material semantic plan row is invalid: " + rows[lineIndex]);
                Material source = FindMaterialByPathID(sourceParser.Cabinet, sourcePathId);
                if (source.m_Name != columns[0])
                    throw new InvalidDataException("Source material name/PathID authority mismatch: " + columns[0] + " PathID=" + sourcePathId);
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
                    cullPass = columns[8] == "OFF_OR_EXPLICIT_DOUBLE_SIDED"
                        && Single.TryParse(columns[10], NumberStyles.Float, CultureInfo.InvariantCulture, out cullExpected)
                        && VerifyTwoSidedCull(source, columns[9], cullExpected, out sourceCullEvidence)
                        && VerifyTwoSidedCull(target, columns[9], cullExpected, out targetCullEvidence);
                }
                bool local = HasLocalClosure(target, parser.Cabinet);
                bool pass = fingerprintPass && cullPass && local;
                if (!pass) failures++;
                lines.Add("MATERIAL target=" + columns[2] + " semantic=" + columns[3]
                    + " fingerprintAlgorithm=" + columns[4]
                    + " surfaceIntent=" + columns[7] + " cullAuthority=" + columns[8]
                    + " sourceNonTexture=" + sourceNonTexture + " targetNonTexture=" + targetNonTexture
                    + " sourceFull=" + sourceFull + " expectedTargetFull=" + expectedTargetFull
                    + " targetFull=" + targetFull + " fingerprintPass=" + fingerprintPass
                    + " cullPass=" + cullPass
                    + " sourceCullEvidence={" + sourceCullEvidence + "}"
                    + " targetCullEvidence={" + targetCullEvidence + "}"
                    + " localClosure=" + local
                    + " status=" + (pass ? "PASS" : "FAIL"));
            }
            lines.Add("failures=" + failures.ToString(CultureInfo.InvariantCulture));
            lines.Add("status=" + (failures == 0 ? "PASS_KKLIVE_APPEARANCE_SOURCE_AUDIT_V003" : "FAIL_KKLIVE_APPEARANCE_SOURCE_AUDIT_V003"));
            File.WriteAllLines(reportPath, lines.ToArray(), new UTF8Encoding(false));
            if (failures != 0) throw new InvalidDataException("Appearance semantic material source audit failed: " + failures);
        }
    }
}
