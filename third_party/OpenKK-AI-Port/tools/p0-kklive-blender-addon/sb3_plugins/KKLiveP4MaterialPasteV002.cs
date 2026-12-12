using SB3Utility;
using UnityPlugin;
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;

namespace KKLiveP4MaterialPasteV002
{
    public static class Plugins
    {
        private const string ObsoletePrefix = "__kklive_p4_obsolete_v002_";

        private static Dictionary<string, string> ParseBindings(string csv)
        {
            Dictionary<string, string> result = new Dictionary<string, string>(StringComparer.Ordinal);
            foreach (string raw in (csv ?? string.Empty).Split(new char[] { ';' }, StringSplitOptions.RemoveEmptyEntries))
            {
                int separator = raw.IndexOf('=');
                if (separator <= 0 || separator == raw.Length - 1)
                {
                    throw new InvalidDataException("Invalid binding: " + raw);
                }
                string key = raw.Substring(0, separator).Trim();
                string value = raw.Substring(separator + 1).Trim();
                if (key.Length == 0 || value.Length == 0 || result.ContainsKey(key))
                {
                    throw new InvalidDataException("Empty or duplicate binding: " + raw);
                }
                result.Add(key, value);
            }
            if (result.Count == 0)
            {
                throw new InvalidDataException("No bindings supplied");
            }
            return result;
        }

        private static Dictionary<string, string[]> ParseRendererMaterials(string csv)
        {
            Dictionary<string, string[]> result = new Dictionary<string, string[]>(StringComparer.Ordinal);
            foreach (KeyValuePair<string, string> item in ParseBindings(csv))
            {
                string[] materials = item.Value.Split(new char[] { '|' }, StringSplitOptions.RemoveEmptyEntries);
                if (materials.Length == 0)
                {
                    throw new InvalidDataException("No materials for renderer: " + item.Key);
                }
                for (int index = 0; index < materials.Length; index++)
                {
                    materials[index] = materials[index].Trim();
                    if (materials[index].Length == 0)
                    {
                        throw new InvalidDataException("Empty material for renderer: " + item.Key);
                    }
                }
                result.Add(item.Key, materials);
            }
            return result;
        }

        private static Component EnsureLoaded(Component component)
        {
            NotLoaded notLoaded = component as NotLoaded;
            if (notLoaded == null)
            {
                return component;
            }
            if (notLoaded.replacement != null)
            {
                return notLoaded.replacement;
            }
            Component loaded = notLoaded.file.LoadComponent(notLoaded.file.Parser.SourceStream, notLoaded);
            if (loaded == null)
            {
                throw new InvalidOperationException("Could not load component PathID=" + notLoaded.pathID);
            }
            return loaded;
        }

        private static int FindTextureSlot(Material material, string slotName)
        {
            for (int index = 0; index < material.m_SavedProperties.m_TexEnvs.Count; index++)
            {
                if (String.Equals(material.m_SavedProperties.m_TexEnvs[index].Key.name, slotName, StringComparison.OrdinalIgnoreCase))
                {
                    return index;
                }
            }
            return -1;
        }

        private static int FindMainTextureSlot(Material material)
        {
            int index = FindTextureSlot(material, "_MainTex");
            if (index < 0)
            {
                index = FindTextureSlot(material, "MainTex");
            }
            if (index < 0)
            {
                throw new InvalidOperationException("Material has no MainTex slot: " + material.m_Name);
            }
            return index;
        }

        private static SkinnedMeshRenderer FindRenderer(AnimatorEditor editor, string name)
        {
            SkinnedMeshRenderer match = null;
            int count = 0;
            foreach (Renderer raw in editor.Meshes)
            {
                SkinnedMeshRenderer renderer = raw as SkinnedMeshRenderer;
                if (renderer != null && renderer.m_GameObject.instance != null && renderer.m_GameObject.instance.m_Name == name)
                {
                    match = renderer;
                    count++;
                }
            }
            if (count != 1)
            {
                throw new InvalidOperationException("SkinnedMeshRenderer is not unique: " + name + " count=" + count);
            }
            return match;
        }

        private static List<Material> FindMaterials(AnimatorEditor editor, string name)
        {
            List<Material> matches = new List<Material>();
            foreach (Component raw in new List<Component>(editor.Parser.file.Components))
            {
                if (raw.classID1 != UnityClassID.Material)
                {
                    continue;
                }
                Material material = raw as Material;
                if (material == null)
                {
                    NotLoaded notLoaded = raw as NotLoaded;
                    if (notLoaded == null)
                    {
                        continue;
                    }
                    material = notLoaded.replacement as Material;
                    if (material == null)
                    {
                        if (notLoaded.Name != name)
                        {
                            continue;
                        }
                        material = EnsureLoaded(notLoaded) as Material;
                    }
                }
                if (material != null && material.m_Name == name)
                {
                    matches.Add(material);
                }
            }
            return matches;
        }

        [Plugin]
        public static void CopyExactMaterialPathIdsLikeTutorialPasteV002(
            UnityParser targetParser,
            UnityParser sourceParser,
            string materialPathIdsCsv,
            string reportPath)
        {
            HashSet<long> requested = new HashSet<long>();
            foreach (string raw in (materialPathIdsCsv ?? string.Empty).Split(new char[] { ',' }, StringSplitOptions.RemoveEmptyEntries))
            {
                long pathID;
                if (!Int64.TryParse(raw.Trim(), out pathID) || pathID == 0 || !requested.Add(pathID))
                {
                    throw new InvalidDataException("Invalid or duplicate material PathID: " + raw);
                }
            }
            if (requested.Count == 0)
            {
                throw new InvalidDataException("No material PathIDs requested for tutorial paste");
            }

            AssetCabinet target = targetParser.Cabinet;
            AssetCabinet source = sourceParser.Cabinet;
            List<string> lines = new List<string>();
            lines.Add("KKLIVE P4 EXACT MATERIAL PATHID TUTORIAL PASTE V002");
            lines.Add("method=MATERIAL_CLONE_PLUS_INCOMPLETE_CLONE_RESOLUTION_THEN_SAVE");
            int beforeCount = target.Components.Count;
            string stage = "BEGIN_SOURCE_LOADING_SKIPPED_COMPONENTS";
            bool sourceBegun = false;
            bool targetBegun = false;
            Dictionary<long, Material> sourceMaterials = new Dictionary<long, Material>();
            try
            {
                source.BeginLoadingSkippedComponents();
                sourceBegun = true;
                AssetCabinet.FillLoadedCabinets(sourceParser);
                foreach (long pathID in requested)
                {
                    stage = "LOAD_SOURCE_MATERIAL_" + pathID;
                    Component raw = null;
                    foreach (Component candidate in source.Components)
                    {
                        if (candidate.pathID == pathID)
                        {
                            raw = candidate;
                            break;
                        }
                    }
                    if (raw == null || raw.classID1 != UnityClassID.Material)
                    {
                        throw new InvalidDataException("Source Material PathID is missing or wrong class: " + pathID);
                    }
                    Material material = EnsureLoaded(raw) as Material;
                    if (material == null)
                    {
                        throw new InvalidDataException("Source Material did not load: " + pathID);
                    }
                    sourceMaterials.Add(pathID, material);
                    if (material.m_Shader.asset != null)
                    {
                        EnsureLoaded(material.m_Shader.asset);
                    }
                    foreach (KeyValuePair<FastPropertyName, UnityTexEnv> texEnv in material.m_SavedProperties.m_TexEnvs)
                    {
                        if (texEnv.Value.m_Texture.asset != null)
                        {
                            EnsureLoaded(texEnv.Value.m_Texture.asset);
                        }
                    }
                }
                AssetCabinet.LoadedCabinets.Clear();
                source.EndLoadingSkippedComponents();
                sourceBegun = false;

                stage = "BEGIN_TARGET_LOADING_SKIPPED_COMPONENTS";
                target.BeginLoadingSkippedComponents();
                targetBegun = true;
                AssetCabinet.FillLoadedCabinets(targetParser);

                HashSet<string> sourceNames = new HashSet<string>(StringComparer.Ordinal);
                foreach (Material sourceMaterial in sourceMaterials.Values)
                {
                    sourceNames.Add(sourceMaterial.m_Name);
                }
                HashSet<Material> renamedMaterials = new HashSet<Material>();
                foreach (Component raw in new List<Component>(target.Components))
                {
                    if (raw.classID1 != UnityClassID.Material)
                    {
                        continue;
                    }
                    Material existing = EnsureLoaded(raw) as Material;
                    if (existing == null || !sourceNames.Contains(existing.m_Name))
                    {
                        continue;
                    }
                    string originalName = existing.m_Name;
                    Component leadingRaw = target.Bundle == null ? null : target.Bundle.FindComponent(originalName, UnityClassID.Material);
                    bool wasLeading = leadingRaw != null && leadingRaw.pathID == existing.pathID;
                    existing.m_Name = ObsoletePrefix + existing.pathID + "_" + originalName;
                    if (target.Bundle != null && wasLeading)
                    {
                        target.Bundle.RenameLeadingComponent(existing);
                        if (target.Bundle.FindComponent(originalName, UnityClassID.Material) != null
                            || target.Bundle.FindComponent(existing.m_Name, UnityClassID.Material) == null)
                        {
                            throw new InvalidDataException("Failed to rename target AssetBundle material key: " + originalName);
                        }
                    }
                    renamedMaterials.Add(existing);
                    lines.Add("RENAME_COLLISION oldName=" + originalName + " obsoleteName=" + existing.m_Name + " pathID=" + existing.pathID);
                }

                foreach (Material material in sourceMaterials.Values)
                {
                    stage = "CLONE_SOURCE_MATERIAL_" + material.pathID;
                    Material cloned = material.Clone(target);
                    if (cloned == null || cloned.file != target || cloned.m_Name != material.m_Name || renamedMaterials.Contains(cloned))
                    {
                        throw new InvalidDataException("Material clone did not create a distinct local target material: " + material.m_Name);
                    }
                    if (target.Bundle != null && target.Bundle.FindComponent(material.m_Name, UnityClassID.Material) != cloned)
                    {
                        throw new InvalidDataException("Cloned Material is not the target AssetBundle leading component: " + material.m_Name);
                    }
                    lines.Add("CLONE sourceMaterial=" + material.m_Name + " sourcePathID=" + material.pathID + " temporaryTargetPathID=" + cloned.pathID);
                }

                do
                {
                    HashSet<Tuple<Component, Component>> loopSet = new HashSet<Tuple<Component, Component>>(AssetCabinet.IncompleteClones);
                    AssetCabinet.IncompleteClones.Clear();
                    foreach (Tuple<Component, Component> pair in loopSet)
                    {
                        Component sourceComponent = pair.Item1;
                        Component targetComponent = pair.Item2;
                        stage = "COMPLETE_CLONE_" + sourceComponent.classID1 + "_" + sourceComponent.pathID;
                        Type componentType = sourceComponent.GetType();
                        MethodInfo copyMethod = componentType.GetMethod("CopyTo", new Type[] { componentType });
                        if (copyMethod == null)
                        {
                            throw new MissingMethodException(componentType.FullName, "CopyTo(" + componentType.Name + ")");
                        }
                        copyMethod.Invoke(sourceComponent, new object[] { targetComponent });
                    }
                }
                while (AssetCabinet.IncompleteClones.Count > 0);
            }
            catch (Exception ex)
            {
                lines.Add("failureStage=" + stage);
                lines.Add("exceptionType=" + ex.GetType().FullName);
                lines.Add("exceptionMessage=" + ex.Message);
                lines.Add("status=FAIL_KKLIVE_P4_EXACT_MATERIAL_PASTE_V002");
                File.WriteAllLines(reportPath, lines.ToArray());
                throw;
            }
            finally
            {
                AssetCabinet.LoadedCabinets.Clear();
                if (targetBegun)
                {
                    target.EndLoadingSkippedComponents();
                }
                if (sourceBegun)
                {
                    source.EndLoadingSkippedComponents();
                }
            }

            int afterCount = target.Components.Count;
            if (afterCount <= beforeCount)
            {
                throw new InvalidDataException("Tutorial material paste added no target components");
            }
            lines.Add("targetComponentCountBefore=" + beforeCount);
            lines.Add("targetComponentCountAfter=" + afterCount);
            lines.Add("addedTargetComponentCount=" + (afterCount - beforeCount));
            lines.Add("status=PASS_KKLIVE_P4_EXACT_MATERIAL_PASTE_V002");
            File.WriteAllLines(reportPath, lines.ToArray());
        }

        [Plugin]
        public static void PreloadCopiedMaterialsBeforeAnimatorV002(
            UnityParser parser,
            string materialNamesCsv,
            string reportPath)
        {
            HashSet<string> requested = new HashSet<string>(StringComparer.Ordinal);
            foreach (string rawName in (materialNamesCsv ?? string.Empty).Split(new char[] { ',' }, StringSplitOptions.RemoveEmptyEntries))
            {
                string name = rawName.Trim();
                if (name.Length == 0 || !requested.Add(name))
                {
                    throw new InvalidDataException("Invalid or duplicate preload material name: " + rawName);
                }
            }
            if (requested.Count == 0)
            {
                throw new InvalidDataException("No copied materials requested for preload");
            }

            AssetCabinet cabinet = parser.Cabinet;
            List<string> lines = new List<string>();
            lines.Add("KKLIVE P4 PRELOAD COPIED MATERIALS BEFORE ANIMATOR V002");
            lines.Add("method=PRELOAD_ASSETBUNDLE_LEADING_MATERIALS_BEFORE_ANIMATOR");
            cabinet.BeginLoadingSkippedComponents();
            try
            {
                AssetCabinet.FillLoadedCabinets(parser);
                foreach (string requestedName in requested)
                {
                    Component raw = cabinet.Bundle == null ? null : cabinet.Bundle.FindComponent(requestedName, UnityClassID.Material);
                    if (raw == null)
                    {
                        throw new InvalidDataException("Copied material has no AssetBundle leading entry: " + requestedName);
                    }
                    Material material = EnsureLoaded(raw) as Material;
                    if (material == null || material.m_Name != requestedName || material.pathID == 0)
                    {
                        throw new InvalidDataException("Copied AssetBundle material did not reopen with a stable PathID: " + requestedName);
                    }
                    lines.Add("PRELOAD material=" + material.m_Name + " pathID=" + material.pathID);
                }
            }
            finally
            {
                AssetCabinet.LoadedCabinets.Clear();
                cabinet.EndLoadingSkippedComponents();
            }
            lines.Add("status=PASS_KKLIVE_P4_PRELOAD_COPIED_MATERIALS_V002");
            File.WriteAllLines(reportPath, lines.ToArray());
        }

        [Plugin]
        public static void BindCopiedMaterialsToRenderersV002(
            AnimatorEditor editor,
            Unity3dEditor unityEditor,
            string materialTextureCsv,
            string rendererMaterialsCsv,
            string reportPath)
        {
            Dictionary<string, string> materialTextures = ParseBindings(materialTextureCsv);
            Dictionary<string, string[]> rendererMaterials = ParseRendererMaterials(rendererMaterialsCsv);
            Dictionary<string, Material> selected = new Dictionary<string, Material>(StringComparer.Ordinal);
            List<string> lines = new List<string>();
            lines.Add("KKLIVE P4 BIND COPIED MATERIALS TO RENDERERS V002");
            lines.Add("method=DIRECT_LOADED_SMR_WRITE_WITHOUT_BUNDLE_RENDERER_UPDATE");
            int failures = 0;

            foreach (KeyValuePair<string, string> binding in materialTextures)
            {
                Material winner = null;
                foreach (Material candidate in FindMaterials(editor, binding.Key))
                {
                    int mainIndex = FindTextureSlot(candidate, "_MainTex");
                    if (mainIndex < 0)
                    {
                        mainIndex = FindTextureSlot(candidate, "MainTex");
                    }
                    Texture2D texture = mainIndex < 0 ? null : candidate.m_SavedProperties.m_TexEnvs[mainIndex].Value.m_Texture.instance;
                    bool closed = candidate.file == editor.Parser.file
                        && candidate.pathID != 0
                        && texture != null
                        && texture.file == editor.Parser.file
                        && texture.pathID != 0
                        && texture.m_Name.IndexOf(binding.Value, StringComparison.OrdinalIgnoreCase) >= 0;
                    if (closed)
                    {
                        if (winner != null)
                        {
                            throw new InvalidDataException("Multiple copied material closures found: " + binding.Key);
                        }
                        winner = candidate;
                    }
                }
                if (winner == null)
                {
                    throw new InvalidDataException("No copied material with local MainTex closure found: " + binding.Key);
                }
                selected.Add(binding.Key, winner);
                lines.Add("SELECT material=" + winner.m_Name + " pathID=" + winner.pathID + " textureToken=" + binding.Value);
            }

            foreach (KeyValuePair<string, string[]> assignment in rendererMaterials)
            {
                SkinnedMeshRenderer renderer = FindRenderer(editor, assignment.Key);
                if (renderer.m_Mesh.instance == null || renderer.m_Mesh.instance.m_SubMeshes.Count != assignment.Value.Length)
                {
                    throw new InvalidDataException(
                        "Renderer submesh/material contract mismatch: " + assignment.Key
                        + " submeshes=" + (renderer.m_Mesh.instance == null ? -1 : renderer.m_Mesh.instance.m_SubMeshes.Count)
                        + " materials=" + assignment.Value.Length
                    );
                }
                renderer.m_Materials.Clear();
                foreach (string materialName in assignment.Value)
                {
                    Material material;
                    if (!selected.TryGetValue(materialName, out material))
                    {
                        throw new InvalidDataException("Renderer references material without copied closure: " + materialName);
                    }
                    renderer.m_Materials.Add(new PPtr<Material>(material));
                }
                bool pass = renderer.m_Materials.Count == assignment.Value.Length;
                if (!pass)
                {
                    failures++;
                }
                lines.Add("RENDERER name=" + assignment.Key + " materials=" + string.Join("|", assignment.Value) + " status=" + (pass ? "PASS" : "FAIL"));
            }

            lines.Add("rendererBundleRegisterForUpdate=false");
            lines.Add("animatorChangedBeforeReset=" + editor.Changed);
            editor.Changed = false;
            lines.Add("animatorChangedAfterReset=" + editor.Changed);
            lines.Add("failures=" + failures);
            lines.Add("status=" + (failures == 0 ? "PASS_KKLIVE_P4_BIND_COPIED_MATERIALS_V002" : "FAIL_KKLIVE_P4_BIND_COPIED_MATERIALS_V002"));
            File.WriteAllLines(reportPath, lines.ToArray());
            if (failures != 0)
            {
                throw new InvalidDataException("Copied material Renderer binding failed: " + failures);
            }
        }

        [Plugin]
        public static void RemoveObsoleteCopiedMaterialCollisionsV002(
            Unity3dEditor editor,
            string reportPath)
        {
            AssetCabinet cabinet = editor.Parser.Cabinet;
            List<Material> obsolete = new List<Material>();
            List<string> lines = new List<string>();
            lines.Add("KKLIVE P4 REMOVE OBSOLETE COPIED MATERIAL COLLISIONS V002");
            lines.Add("method=NO_ANIMATOR_MATERIAL_CLASS_ONLY_REMOVAL");
            cabinet.BeginLoadingSkippedComponents();
            try
            {
                AssetCabinet.FillLoadedCabinets(editor.Parser);
                foreach (Component raw in new List<Component>(cabinet.Components))
                {
                    if (raw.classID1 != UnityClassID.Material)
                    {
                        continue;
                    }
                    Material material = EnsureLoaded(raw) as Material;
                    if (material != null && material.m_Name.StartsWith(ObsoletePrefix, StringComparison.Ordinal))
                    {
                        obsolete.Add(material);
                    }
                }
            }
            finally
            {
                AssetCabinet.LoadedCabinets.Clear();
                cabinet.EndLoadingSkippedComponents();
            }
            foreach (Material material in obsolete)
            {
                lines.Add("REMOVE material=" + material.m_Name + " pathID=" + material.pathID);
                editor.RemoveAsset(material);
            }
            lines.Add("removedObsoleteMaterialCount=" + obsolete.Count);
            lines.Add("status=PASS_KKLIVE_P4_REMOVE_OBSOLETE_MATERIALS_V002");
            File.WriteAllLines(reportPath, lines.ToArray());
        }

        [Plugin]
        public static void WriteFreshCopiedMaterialClosureAuditV002(
            AnimatorEditor editor,
            string materialTextureCsv,
            string rendererMaterialsCsv,
            string reportPath)
        {
            Dictionary<string, string> materialTextures = ParseBindings(materialTextureCsv);
            Dictionary<string, string[]> rendererMaterials = ParseRendererMaterials(rendererMaterialsCsv);
            List<string> lines = new List<string>();
            lines.Add("KKLIVE P4 FRESH COPIED MATERIAL CLOSURE AUDIT V002");
            lines.Add("root=" + editor.Frames[0].m_GameObject.instance.m_Name);
            int failures = 0;

            foreach (KeyValuePair<string, string> binding in materialTextures)
            {
                List<Material> matches = FindMaterials(editor, binding.Key);
                Material material = matches.Count == 1 ? matches[0] : null;
                int mainIndex = material == null ? -1 : FindMainTextureSlot(material);
                PPtr<Texture2D> pointer = mainIndex < 0 ? null : material.m_SavedProperties.m_TexEnvs[mainIndex].Value.m_Texture;
                Texture2D texture = pointer == null ? null : pointer.instance;
                bool pass = material != null
                    && material.pathID != 0
                    && material.file == editor.Parser.file
                    && pointer != null
                    && pointer.m_FileID == 0
                    && texture != null
                    && texture.pathID != 0
                    && texture.file == editor.Parser.file
                    && texture.m_Name.IndexOf(binding.Value, StringComparison.OrdinalIgnoreCase) >= 0;
                if (!pass)
                {
                    failures++;
                }
                lines.Add(
                    "MATERIAL name=" + binding.Key
                    + " uniqueCount=" + matches.Count
                    + " materialPathID=" + (material == null ? 0 : material.pathID)
                    + " mainTexFileID=" + (pointer == null ? -1 : pointer.m_FileID)
                    + " mainTexPathID=" + (texture == null ? 0 : texture.pathID)
                    + " expectedTextureToken=" + binding.Value
                    + " actualTexture=" + (texture == null ? "<null>" : texture.m_Name)
                    + " status=" + (pass ? "PASS" : "FAIL")
                );
            }

            foreach (KeyValuePair<string, string[]> assignment in rendererMaterials)
            {
                SkinnedMeshRenderer renderer = FindRenderer(editor, assignment.Key);
                bool pass = renderer.m_Mesh.instance != null
                    && renderer.m_Mesh.instance.m_SubMeshes.Count == assignment.Value.Length
                    && renderer.m_Materials.Count == assignment.Value.Length;
                List<string> actual = new List<string>();
                for (int index = 0; index < renderer.m_Materials.Count; index++)
                {
                    Material material = renderer.m_Materials[index].instance;
                    actual.Add(material == null ? "<null>" : material.m_Name);
                    if (index >= assignment.Value.Length
                        || material == null
                        || renderer.m_Materials[index].m_FileID != 0
                        || material.file != editor.Parser.file
                        || material.m_Name != assignment.Value[index])
                    {
                        pass = false;
                    }
                }
                if (!pass)
                {
                    failures++;
                }
                lines.Add(
                    "RENDERER name=" + assignment.Key
                    + " expected=" + string.Join("|", assignment.Value)
                    + " actual=" + string.Join("|", actual.ToArray())
                    + " submeshes=" + (renderer.m_Mesh.instance == null ? -1 : renderer.m_Mesh.instance.m_SubMeshes.Count)
                    + " status=" + (pass ? "PASS" : "FAIL")
                );
            }

            int obsoleteMaterialCount = 0;
            foreach (Component raw in new List<Component>(editor.Parser.file.Components))
            {
                if (raw.classID1 != UnityClassID.Material)
                {
                    continue;
                }
                Material material = EnsureLoaded(raw) as Material;
                if (material != null && material.m_Name.StartsWith(ObsoletePrefix, StringComparison.Ordinal))
                {
                    obsoleteMaterialCount++;
                }
            }
            if (obsoleteMaterialCount != 0)
            {
                failures++;
            }
            lines.Add("obsoleteMaterialCount=" + obsoleteMaterialCount);
            lines.Add("failures=" + failures);
            lines.Add("freshReopenCount=1");
            lines.Add("status=" + (failures == 0 ? "PASS_KKLIVE_P4_FRESH_MATERIAL_CLOSURE_V002" : "FAIL_KKLIVE_P4_FRESH_MATERIAL_CLOSURE_V002"));
            File.WriteAllLines(reportPath, lines.ToArray());
            if (failures != 0)
            {
                throw new InvalidDataException("Fresh copied material closure audit failed: " + failures);
            }
        }
    }
}
