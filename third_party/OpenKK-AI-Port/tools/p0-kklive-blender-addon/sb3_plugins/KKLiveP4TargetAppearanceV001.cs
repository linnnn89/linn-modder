using SB3Utility;
using UnityPlugin;
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;

namespace KKCharaLiveP4
{
    public static class TargetAppearanceV001Plugins
    {
        private static Dictionary<string, string[]> ParseAssignments(string assignmentCsv)
        {
            Dictionary<string, string[]> result = new Dictionary<string, string[]>(StringComparer.Ordinal);
            foreach (string raw in assignmentCsv.Split(new char[] { ';' }, StringSplitOptions.RemoveEmptyEntries))
            {
                int separator = raw.IndexOf('=');
                if (separator <= 0 || separator == raw.Length - 1)
                {
                    throw new InvalidDataException("Invalid renderer material assignment: " + raw);
                }
                string rendererName = raw.Substring(0, separator).Trim();
                string[] materialNames = raw.Substring(separator + 1).Split(new char[] { '|' }, StringSplitOptions.RemoveEmptyEntries);
                if (result.ContainsKey(rendererName) || materialNames.Length == 0)
                {
                    throw new InvalidDataException("Duplicate or empty renderer material assignment: " + rendererName);
                }
                for (int i = 0; i < materialNames.Length; i++)
                {
                    materialNames[i] = materialNames[i].Trim();
                    if (materialNames[i].Length == 0)
                    {
                        throw new InvalidDataException("Empty material name for renderer: " + rendererName);
                    }
                }
                result.Add(rendererName, materialNames);
            }
            if (result.Count == 0)
            {
                throw new InvalidDataException("No renderer material assignments supplied");
            }
            return result;
        }

        private static AnimatorEditor OpenVirtualAnimatorByRootName(UnityParser parser, string rootName)
        {
            Unity3dEditor unityEditor = new Unity3dEditor(parser);
            for (int componentIndex = 0; componentIndex < parser.Cabinet.Components.Count; componentIndex++)
            {
                Component component = parser.Cabinet.Components[componentIndex];
                if (component.classID1 != UnityClassID.GameObject)
                {
                    continue;
                }
                GameObject gameObject = parser.Cabinet.LoadComponent(component.pathID) as GameObject;
                if (gameObject != null && gameObject.m_Name == rootName)
                {
                    Animator animator = unityEditor.OpenVirtualAnimator(componentIndex);
                    if (animator == null)
                    {
                        throw new InvalidOperationException("Virtual Animator could not be opened: " + rootName);
                    }
                    return new AnimatorEditor(animator);
                }
            }
            throw new InvalidOperationException("Virtual Animator root not found: " + rootName);
        }

        private static SkinnedMeshRenderer FindRenderer(AnimatorEditor editor, string rendererName)
        {
            SkinnedMeshRenderer match = null;
            int count = 0;
            foreach (Renderer renderer in editor.Meshes)
            {
                SkinnedMeshRenderer skinned = renderer as SkinnedMeshRenderer;
                if (skinned != null
                    && skinned.m_GameObject.instance != null
                    && skinned.m_GameObject.instance.m_Name == rendererName)
                {
                    match = skinned;
                    count++;
                }
            }
            if (count != 1)
            {
                throw new InvalidOperationException(
                    "SkinnedMeshRenderer is not unique: " + rendererName + " count=" + count
                );
            }
            return match;
        }

        private static Material FindMaterial(AnimatorEditor editor, string materialName)
        {
            Material match = null;
            int count = 0;
            foreach (Material material in editor.Materials)
            {
                if (material != null && material.m_Name == materialName)
                {
                    match = material;
                    count++;
                }
            }
            if (count != 1)
            {
                throw new InvalidOperationException(
                    "Material is not unique: " + materialName + " count=" + count
                );
            }
            return match;
        }

        private static string TextureName(Texture2D texture)
        {
            return texture == null ? "<null>" : texture.m_Name;
        }

        private static string MaterialFingerprint(Material material)
        {
            List<string> fields = new List<string>();
            foreach (var pair in material.m_SavedProperties.m_TexEnvs)
            {
                Texture2D texture = pair.Value.m_Texture.instance;
                fields.Add(
                    "TEX:" + pair.Key.name
                    + "=" + TextureName(texture)
                    + ";scale=" + pair.Value.m_Scale.ToString()
                    + ";offset=" + pair.Value.m_Offset.ToString()
                );
            }
            foreach (var pair in material.m_SavedProperties.m_Floats)
            {
                fields.Add(
                    "FLOAT:" + pair.Key.name
                    + "=" + pair.Value.ToString("R", CultureInfo.InvariantCulture)
                );
            }
            foreach (var pair in material.m_SavedProperties.m_Colors)
            {
                fields.Add("COLOR:" + pair.Key.name + "=" + pair.Value.ToString());
            }
            fields.Sort(StringComparer.Ordinal);
            return String.Join("\n", fields.ToArray());
        }

        private static void MergeReferencedTextures(AnimatorEditor editor, Material sourceMaterial)
        {
            foreach (var pair in sourceMaterial.m_SavedProperties.m_TexEnvs)
            {
                Texture2D sourceTexture = pair.Value.m_Texture.instance;
                if (sourceTexture == null)
                {
                    continue;
                }
                if (editor.GetTextureId(sourceTexture.m_Name) < 0)
                {
                    editor.MergeTexture(sourceTexture);
                }
            }
            editor.InitLists();
        }

        private static bool HasLocalTextureClosure(Material material, AssetCabinet targetFile)
        {
            foreach (var pair in material.m_SavedProperties.m_TexEnvs)
            {
                Texture2D texture = pair.Value.m_Texture.instance;
                if (texture != null && texture.file != targetFile)
                {
                    return false;
                }
            }
            return true;
        }

        private static string DescribeMaterial(Material material)
        {
            string mainTex = "<missing-slot>";
            string normalMap = "<missing-slot>";
            string shadowColor = "<missing>";
            string color = "<missing>";
            string shadowExtend = "<missing>";
            foreach (var pair in material.m_SavedProperties.m_TexEnvs)
            {
                if (String.Equals(pair.Key.name, "_MainTex", StringComparison.OrdinalIgnoreCase))
                {
                    mainTex = TextureName(pair.Value.m_Texture.instance);
                }
                if (String.Equals(pair.Key.name, "_NormalMap", StringComparison.OrdinalIgnoreCase))
                {
                    normalMap = TextureName(pair.Value.m_Texture.instance);
                }
            }
            foreach (var pair in material.m_SavedProperties.m_Colors)
            {
                if (String.Equals(pair.Key.name, "_Color", StringComparison.OrdinalIgnoreCase))
                {
                    color = pair.Value.ToString();
                }
                if (String.Equals(pair.Key.name, "_ShadowColor", StringComparison.OrdinalIgnoreCase))
                {
                    shadowColor = pair.Value.ToString();
                }
            }
            foreach (var pair in material.m_SavedProperties.m_Floats)
            {
                if (String.Equals(pair.Key.name, "_ShadowExtend", StringComparison.OrdinalIgnoreCase))
                {
                    shadowExtend = pair.Value.ToString("R", CultureInfo.InvariantCulture);
                }
            }
            return "material=" + material.m_Name
                + " mainTex=" + mainTex
                + " normalMap=" + normalMap
                + " color=" + color
                + " shadowColor=" + shadowColor
                + " shadowExtend=" + shadowExtend;
        }

        [Plugin]
        public static void ApplyTargetAppearanceMaterials(
            AnimatorEditor editor,
            AnimatorEditor appearanceEditor,
            string assignmentsCsv,
            string reportPath)
        {
            Dictionary<string, string[]> assignments = ParseAssignments(assignmentsCsv);
            HashSet<string> materialNames = new HashSet<string>(StringComparer.Ordinal);
            foreach (string[] names in assignments.Values)
            {
                foreach (string name in names)
                {
                    materialNames.Add(name);
                }
            }

            List<string> lines = new List<string>();
            lines.Add("KKLIVE P4 TARGET APPEARANCE APPLICATION V001");
            lines.Add("policy=CATEGORY_STRUCTURE_TARGET_APPEARANCE_SPLIT");
            lines.Add("templateAppearanceReuseAllowed=false");

            foreach (string materialName in materialNames)
            {
                Material sourceMaterial = FindMaterial(appearanceEditor, materialName);
                MergeReferencedTextures(editor, sourceMaterial);
                int targetMaterialId = editor.GetMaterialId(materialName);
                if (targetMaterialId < 0)
                {
                    editor.MergeMaterial(sourceMaterial);
                    editor.InitLists();
                    targetMaterialId = editor.GetMaterialId(materialName);
                }
                if (targetMaterialId < 0)
                {
                    throw new InvalidOperationException("Target appearance material did not merge: " + materialName);
                }
                Material targetMaterial = editor.Materials[targetMaterialId];
                if (MaterialFingerprint(targetMaterial) != MaterialFingerprint(sourceMaterial))
                {
                    throw new InvalidDataException(
                        "Material name collision does not match target appearance authority: " + materialName
                    );
                }
                lines.Add("AUTHORITY " + DescribeMaterial(sourceMaterial));
                lines.Add("TARGET " + DescribeMaterial(targetMaterial));
            }

            foreach (KeyValuePair<string, string[]> assignment in assignments)
            {
                SkinnedMeshRenderer renderer = FindRenderer(editor, assignment.Key);
                renderer.m_Materials.Clear();
                foreach (string materialName in assignment.Value)
                {
                    Material material = FindMaterial(editor, materialName);
                    renderer.m_Materials.Add(new PPtr<Material>(material));
                }
                lines.Add(
                    "ASSIGNED renderer=" + assignment.Key
                    + " materials=" + String.Join("|", assignment.Value)
                );
                if (editor.Parser.file.Bundle != null)
                {
                    editor.Parser.file.Bundle.RegisterForUpdate(renderer);
                }
            }
            editor.InitLists();
            editor.Changed = true;
            lines.Add("status=PASS_P4_TARGET_APPEARANCE_APPLIED");
            File.WriteAllLines(reportPath, lines.ToArray());
        }

        [Plugin]
        public static void WriteFreshTargetAppearanceAudit(
            UnityParser parser,
            string rootName,
            UnityParser appearanceParser,
            string appearanceRootName,
            string assignmentsCsv,
            string reportPath)
        {
            AnimatorEditor editor = OpenVirtualAnimatorByRootName(parser, rootName);
            AnimatorEditor appearanceEditor = OpenVirtualAnimatorByRootName(
                appearanceParser,
                appearanceRootName
            );
            Dictionary<string, string[]> assignments = ParseAssignments(assignmentsCsv);
            List<string> lines = new List<string>();
            lines.Add("KKLIVE P4 FRESH TARGET APPEARANCE AUDIT V001");
            lines.Add("root=" + rootName);
            lines.Add("appearanceRoot=" + appearanceRootName);
            int failures = 0;

            foreach (KeyValuePair<string, string[]> assignment in assignments)
            {
                SkinnedMeshRenderer renderer = FindRenderer(editor, assignment.Key);
                bool rendererPass = renderer.m_Materials.Count == assignment.Value.Length;
                for (int i = 0; i < assignment.Value.Length; i++)
                {
                    Material sourceMaterial = FindMaterial(appearanceEditor, assignment.Value[i]);
                    Material targetMaterial = i < renderer.m_Materials.Count
                        ? renderer.m_Materials[i].instance
                        : null;
                    bool pass = targetMaterial != null
                        && targetMaterial.m_Name == sourceMaterial.m_Name
                        && targetMaterial.file == editor.Parser.file
                        && HasLocalTextureClosure(targetMaterial, editor.Parser.file)
                        && MaterialFingerprint(targetMaterial) == MaterialFingerprint(sourceMaterial);
                    if (!pass)
                    {
                        rendererPass = false;
                    }
                    lines.Add(
                        "MATERIAL renderer=" + assignment.Key
                        + " slot=" + i
                        + " expected=" + sourceMaterial.m_Name
                        + " actual=" + (targetMaterial == null ? "<null>" : targetMaterial.m_Name)
                        + " localClosure=" + (targetMaterial != null
                            && targetMaterial.file == editor.Parser.file
                            && HasLocalTextureClosure(targetMaterial, editor.Parser.file))
                        + " propertiesExact=" + (targetMaterial != null
                            && MaterialFingerprint(targetMaterial) == MaterialFingerprint(sourceMaterial))
                        + " status=" + (pass ? "PASS" : "FAIL")
                    );
                    if (targetMaterial != null)
                    {
                        lines.Add("ACTUAL " + DescribeMaterial(targetMaterial));
                    }
                }
                if (!rendererPass)
                {
                    failures++;
                }
            }
            lines.Add("failures=" + failures);
            lines.Add("status=" + (failures == 0
                ? "PASS_P4_TARGET_APPEARANCE_AUDIT"
                : "FAIL_P4_TARGET_APPEARANCE_AUDIT"));
            File.WriteAllLines(reportPath, lines.ToArray());
            if (failures != 0)
            {
                throw new InvalidDataException("Fresh target appearance audit failed: " + failures);
            }
        }
    }
}
