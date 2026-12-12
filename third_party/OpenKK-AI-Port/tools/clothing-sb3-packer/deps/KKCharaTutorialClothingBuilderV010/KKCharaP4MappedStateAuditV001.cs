using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using SB3Utility;
using UnityPlugin;

namespace KKCharaP4MappedStateAuditV001
{
    public static class MappedStateAudit
    {
        private static Component Load(Component value)
        {
            NotLoaded placeholder = value as NotLoaded;
            if (placeholder == null) return value;
            if (placeholder.replacement != null) return placeholder.replacement;
            Component loaded = placeholder.file.LoadComponent(placeholder.pathID);
            if (loaded == null || loaded is NotLoaded)
                throw new InvalidDataException("Unable to load component PathID=" + placeholder.pathID);
            return loaded;
        }

        private static AnimatorEditor OpenVirtualAnimatorByRootName(UnityParser parser, string rootName)
        {
            if (parser == null || parser.Cabinet == null) throw new ArgumentNullException("parser");
            Unity3dEditor unityEditor = new Unity3dEditor(parser);
            for (int componentIndex = 0; componentIndex < parser.Cabinet.Components.Count; componentIndex++)
            {
                Component raw = parser.Cabinet.Components[componentIndex];
                if (raw.classID1 != UnityClassID.GameObject) continue;
                GameObject gameObject = Load(raw) as GameObject;
                if (gameObject == null || gameObject.m_Name != rootName) continue;
                Animator animator = unityEditor.OpenVirtualAnimator(componentIndex);
                if (animator == null)
                    throw new InvalidDataException("Virtual Animator could not be opened for root " + rootName);
                return new AnimatorEditor(animator);
            }
            throw new InvalidDataException("Animator root GameObject not found: " + rootName);
        }

        private static Transform ResolveTransform(AnimatorEditor editor, string path)
        {
            string canonical = path.Trim().Trim('/');
            int id = editor.GetFrameIdByPath(canonical);
            if (id < 0) throw new InvalidDataException("Transform path not found: " + canonical);
            return editor.Frames[id];
        }

        private static SkinnedMeshRenderer ResolveSkinnedRenderer(AnimatorEditor editor, string path)
        {
            Transform frame = ResolveTransform(editor, path);
            GameObject owner = frame.m_GameObject.instance;
            if (owner == null) throw new InvalidDataException("Renderer owner unresolved: " + path);
            Component component = owner.FindLinkedComponent(UnityClassID.SkinnedMeshRenderer);
            SkinnedMeshRenderer renderer = Load(component) as SkinnedMeshRenderer;
            if (renderer == null) throw new InvalidDataException("SkinnedMeshRenderer missing: " + path);
            return renderer;
        }

        private static Transform Bone(PPtr<Transform> pointer, string label)
        {
            Transform bone = pointer.instance;
            if (bone == null) throw new InvalidDataException(label + " is unresolved");
            return bone;
        }

        private static int[] ParseMap(string csv)
        {
            if (String.IsNullOrWhiteSpace(csv)) throw new InvalidDataException("Palette map is empty");
            string[] values = csv.Split(',');
            int[] result = new int[values.Length];
            HashSet<int> seen = new HashSet<int>();
            for (int index = 0; index < values.Length; index++)
            {
                int value;
                if (!Int32.TryParse(values[index], NumberStyles.None, CultureInfo.InvariantCulture, out value) || value < 0)
                    throw new InvalidDataException("Palette map contains an invalid index at " + index);
                if (!seen.Add(value)) throw new InvalidDataException("Palette map is not injective");
                result[index] = value;
            }
            return result;
        }

        [Plugin]
        public static void AuditMappedHalfRendererPaletteV001(
            UnityParser parser,
            string rootName,
            string normalRendererPath,
            string halfRendererPath,
            string halfToNormalMapCsv,
            string reportTsv)
        {
            AnimatorEditor editor = OpenVirtualAnimatorByRootName(parser, rootName);
            SkinnedMeshRenderer normal = ResolveSkinnedRenderer(editor, normalRendererPath);
            SkinnedMeshRenderer half = ResolveSkinnedRenderer(editor, halfRendererPath);
            int[] map = ParseMap(halfToNormalMapCsv);
            if (half.m_Bones.Count != map.Length)
                throw new InvalidDataException("Half Renderer bone count does not equal the accepted palette map length");
            if (normal.m_RootBone.instance == null || half.m_RootBone.instance == null ||
                normal.m_RootBone.instance != half.m_RootBone.instance)
                throw new InvalidDataException("Normal and half Renderers do not share one resolved runtime root bone");
            if (normal.m_Mesh.instance == null || half.m_Mesh.instance == null)
                throw new InvalidDataException("Renderer mesh is unresolved");
            if (normal.m_Mesh.instance.m_BindPose.Count != normal.m_Bones.Count ||
                half.m_Mesh.instance.m_BindPose.Count != half.m_Bones.Count)
                throw new InvalidDataException("Renderer bindpose count does not equal its bone palette count");

            List<string> rows = new List<string>();
            rows.Add("halfIndex\tnormalIndex\thalfBonePath\tnormalBonePath\tsameTransform");
            for (int halfIndex = 0; halfIndex < map.Length; halfIndex++)
            {
                int normalIndex = map[halfIndex];
                if (normalIndex >= normal.m_Bones.Count)
                    throw new InvalidDataException("Palette map index exceeds normal Renderer bone count");
                Transform halfBone = Bone(half.m_Bones[halfIndex], "half bone " + halfIndex);
                Transform normalBone = Bone(normal.m_Bones[normalIndex], "normal bone " + normalIndex);
                string halfPath = editor.GetTransformPath(halfBone).Trim('/');
                string normalPath = editor.GetTransformPath(normalBone).Trim('/');
                if (halfBone != normalBone || halfPath != normalPath)
                    throw new InvalidDataException("Half palette is not bound to the accepted normal rig at half index " + halfIndex);
                rows.Add(halfIndex + "\t" + normalIndex + "\t" + halfPath + "\t" + normalPath + "\ttrue");
            }

            int skeletonRootCount = 0;
            foreach (Transform frame in editor.Frames)
                if (frame.m_GameObject.instance != null && frame.m_GameObject.instance.m_Name == "cf_j_root")
                    skeletonRootCount++;
            if (skeletonRootCount != 1)
                throw new InvalidDataException("Expected exactly one cf_j_root runtime skeleton, found " + skeletonRootCount);
            rows.Add("#runtimeRigAuthority\trendNormal01");
            rows.Add("#skeletonRootCount\t1");
            rows.Add("#weightsGenerated\tfalse");
            rows.Add("#weightsNormalized\tfalse");
            rows.Add("#bindposesRecomputed\tfalse");
            rows.Add("#status\tPASS_P4_MAPPED_HALF_RENDERER_RUNTIME_RIG_AUDIT");
            File.WriteAllLines(reportTsv, rows.ToArray(), new UTF8Encoding(false));
        }
    }
}
