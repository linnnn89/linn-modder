using System;
using System.Collections.Generic;
using System.IO;
using SB3Utility;
using UnityPlugin;

namespace KKCharaP4StateHostAndRigMapV001
{
    public static class StateHostAndRigMap
    {
        private static string Canonical(string value)
        {
            if (String.IsNullOrWhiteSpace(value)) throw new InvalidDataException("Transform path is empty");
            return value.Trim().Trim('/');
        }

        private static string ParentPath(string value)
        {
            int split = value.LastIndexOf('/');
            if (split <= 0) throw new InvalidDataException("Transform path has no parent: " + value);
            return value.Substring(0, split);
        }

        private static string Leaf(string value)
        {
            int split = value.LastIndexOf('/');
            return split < 0 ? value : value.Substring(split + 1);
        }

        private static Transform Resolve(AnimatorEditor editor, string path, bool required)
        {
            int id = editor.GetFrameIdByPath(Canonical(path));
            if (id < 0)
            {
                if (required) throw new InvalidDataException("Transform path not found: " + path);
                return null;
            }
            return editor.Frames[id];
        }

        private static Transform CloneTransformNode(
            Animator parser,
            Transform source,
            Transform parent,
            string nameOverride)
        {
            GameObject sourceObject = source.m_GameObject.instance;
            if (sourceObject == null) throw new InvalidDataException("Source Transform GameObject is unresolved");
            string cloneName = nameOverride ?? sourceObject.m_Name;
            Transform clone = Operations.CreateTransform(
                parser,
                cloneName,
                parent,
                source.m_LocalPosition,
                source.m_LocalRotation,
                source.m_LocalScale);
            GameObject cloneObject = clone.m_GameObject.instance;
            cloneObject.m_Layer = sourceObject.m_Layer;
            cloneObject.m_Tag = sourceObject.m_Tag;
            cloneObject.m_isActive = sourceObject.m_isActive;
            Operations.CopyUnknowns(source, clone);
            clone.InitChildren(0);
            return clone;
        }

        private static Transform CloneTransformOnly(
            Animator parser,
            Transform source,
            Transform parent,
            string nameOverride)
        {
            Transform clone = CloneTransformNode(parser, source, parent, nameOverride);
            clone.InitChildren(source.Count);
            for (int index = 0; index < source.Count; index++)
            {
                clone.AddChild(CloneTransformOnly(parser, source[index], clone, null));
            }
            return clone;
        }

        private static void RequireTransformOnlyTree(Transform root)
        {
            GameObject owner = root.m_GameObject.instance;
            if (owner == null) throw new InvalidDataException("Cloned state GameObject is unresolved");
            if (owner.m_Component.Count != 1 || !(owner.m_Component[0].Value.instance is Transform))
                throw new InvalidDataException("Cloned state contains a non-Transform component: " + owner.m_Name);
            for (int index = 0; index < root.Count; index++) RequireTransformOnlyTree(root[index]);
        }

        private static bool SameTransformAttributes(Transform source, Transform target)
        {
            GameObject a = source.m_GameObject.instance;
            GameObject b = target.m_GameObject.instance;
            return source.m_LocalPosition == target.m_LocalPosition &&
                   source.m_LocalRotation == target.m_LocalRotation &&
                   source.m_LocalScale == target.m_LocalScale &&
                   a != null && b != null &&
                   a.m_Layer == b.m_Layer && a.m_Tag == b.m_Tag && a.m_isActive == b.m_isActive;
        }

        private static void RequireSameTransformTree(Transform source, Transform target)
        {
            if (!SameTransformAttributes(source, target))
                throw new InvalidDataException("Cloned host subtree local attributes changed");
            if (source.Count != target.Count)
                throw new InvalidDataException("Cloned host subtree child count changed");
            for (int index = 0; index < source.Count; index++)
            {
                GameObject sourceObject = source[index].m_GameObject.instance;
                GameObject targetObject = target[index].m_GameObject.instance;
                if (sourceObject == null || targetObject == null || sourceObject.m_Name != targetObject.m_Name)
                    throw new InvalidDataException("Cloned host subtree child identity changed at index " + index);
                RequireSameTransformTree(source[index], target[index]);
            }
        }

        private static void RequireFinalRendererHost(Transform host)
        {
            GameObject owner = host.m_GameObject.instance;
            if (owner == null) throw new InvalidDataException("Final renderer host GameObject is unresolved");
            int transformCount = 0;
            int skinnedCount = 0;
            int otherCount = 0;
            foreach (KeyValuePair<UnityClassID, PPtr<Component>> pair in owner.m_Component)
            {
                if (pair.Value.asset == null)
                    throw new InvalidDataException("Final renderer host has an unresolved component PPtr");
                if (pair.Key == UnityClassID.Transform) transformCount++;
                else if (pair.Key == UnityClassID.SkinnedMeshRenderer) skinnedCount++;
                else otherCount++;
            }
            if (transformCount != 1 || skinnedCount != 1 || otherCount != 0)
                throw new InvalidDataException("Final renderer host must contain exactly Transform + one SkinnedMeshRenderer");
            SkinnedMeshRenderer renderer = owner.FindLinkedComponent(UnityClassID.SkinnedMeshRenderer);
            if (renderer == null || renderer.m_Mesh.instance == null)
                throw new InvalidDataException("Final renderer host mesh is unresolved");
        }

        [Plugin]
        public static void AuditTutorialStateRendererHostsV001(
            AnimatorEditor editor,
            string normalStatePath,
            string normalHostPath,
            string halfStatePath,
            string halfHostPath)
        {
            if (editor == null) throw new ArgumentNullException("editor");
            normalStatePath = Canonical(normalStatePath);
            normalHostPath = Canonical(normalHostPath);
            halfStatePath = Canonical(halfStatePath);
            halfHostPath = Canonical(halfHostPath);
            Transform normalState = Resolve(editor, normalStatePath, true);
            Transform normalHost = Resolve(editor, normalHostPath, true);
            Transform halfState = Resolve(editor, halfStatePath, true);
            Transform halfHost = Resolve(editor, halfHostPath, true);
            if (normalHost.Parent != normalState || halfHost.Parent != halfState)
                throw new InvalidDataException("State host is not a direct child of its declared state container");
            if (normalState.Parent != halfState.Parent)
                throw new InvalidDataException("Normal and half state containers are not siblings");
            RequireFinalRendererHost(normalHost);
            RequireFinalRendererHost(halfHost);
        }

        [Plugin]
        public static void EnsureTutorialHalfStateHostByNormalCloneV001(
            AnimatorEditor editor,
            string normalStatePath,
            string normalHostPath,
            string halfStatePath,
            string halfHostPath)
        {
            if (editor == null || editor.Parser == null) throw new ArgumentNullException("editor");
            normalStatePath = Canonical(normalStatePath);
            normalHostPath = Canonical(normalHostPath);
            halfStatePath = Canonical(halfStatePath);
            halfHostPath = Canonical(halfHostPath);
            if (ParentPath(normalHostPath) != normalStatePath || ParentPath(halfHostPath) != halfStatePath)
                throw new InvalidDataException("State host must be a direct child of its declared state container");
            if (ParentPath(normalStatePath) != ParentPath(halfStatePath))
                throw new InvalidDataException("Normal and half state containers must be siblings");

            Transform normalState = Resolve(editor, normalStatePath, true);
            Transform normalHost = Resolve(editor, normalHostPath, true);
            Transform halfState = Resolve(editor, halfStatePath, false);
            Transform halfHost = Resolve(editor, halfHostPath, false);
            if (halfHost != null)
            {
                if (halfState == null || halfHost.Parent != halfState)
                    throw new InvalidDataException("Existing half host is outside the declared state container");
                return;
            }

            if (halfState == null)
            {
                Transform stateParent = Resolve(editor, ParentPath(halfStatePath), true);
                Transform stateClone = CloneTransformNode(editor.Parser, normalState, stateParent, Leaf(halfStatePath));
                editor.AddFrame(stateClone, editor.Frames.IndexOf(stateParent));
                halfState = Resolve(editor, halfStatePath, true);
                Transform hostClone = CloneTransformOnly(editor.Parser, normalHost, halfState, Leaf(halfHostPath));
                editor.AddFrame(hostClone, editor.Frames.IndexOf(halfState));
                halfHost = Resolve(editor, halfHostPath, true);
                if (halfState.Count != 1 || halfState[0] != halfHost)
                    throw new InvalidDataException("New half state contains nodes outside the declared renderer host closure");
                RequireTransformOnlyTree(halfState);
                if (!SameTransformAttributes(normalState, halfState))
                    throw new InvalidDataException("Cloned half state did not preserve normal state local attributes");
                RequireSameTransformTree(normalHost, halfHost);
            }
            else
            {
                Transform clone = CloneTransformOnly(editor.Parser, normalHost, halfState, Leaf(halfHostPath));
                editor.AddFrame(clone, editor.Frames.IndexOf(halfState));
                halfHost = Resolve(editor, halfHostPath, true);
                RequireTransformOnlyTree(halfHost);
                RequireSameTransformTree(normalHost, halfHost);
            }
            editor.Changed = true;
        }

        private static SkinnedMeshRenderer Renderer(AnimatorEditor editor, string name)
        {
            int id = editor.GetMeshRendererId(name);
            if (id < 0) throw new InvalidDataException("Renderer not found: " + name);
            SkinnedMeshRenderer renderer = editor.Meshes[id] as SkinnedMeshRenderer;
            if (renderer == null) throw new InvalidDataException("Renderer is not skinned: " + name);
            if (renderer.m_Mesh.instance == null) throw new InvalidDataException("Renderer mesh is unresolved: " + name);
            return renderer;
        }

        private static int[] Map(string csv)
        {
            if (String.IsNullOrWhiteSpace(csv)) throw new InvalidDataException("Half-to-normal palette map is empty");
            string[] values = csv.Split(',');
            int[] result = new int[values.Length];
            HashSet<int> seen = new HashSet<int>();
            for (int index = 0; index < values.Length; index++)
            {
                int value;
                if (!Int32.TryParse(values[index], out value) || value < 0 || !seen.Add(value))
                    throw new InvalidDataException("Half-to-normal palette map is invalid at index " + index);
                result[index] = value;
            }
            return result;
        }

        private static byte[] SerializeMesh(UnityPlugin.Mesh mesh)
        {
            using (MemoryStream stream = new MemoryStream())
            {
                mesh.WriteTo(stream);
                return stream.ToArray();
            }
        }

        private static bool SameBytes(byte[] a, byte[] b)
        {
            if (a == null || b == null || a.Length != b.Length) return false;
            for (int index = 0; index < a.Length; index++)
            {
                if (a[index] != b[index]) return false;
            }
            return true;
        }

        [Plugin]
        public static void RebindTutorialHalfRendererToNormalRigV001(
            AnimatorEditor editor,
            string normalRendererName,
            string halfRendererName,
            string halfToNormalMapCsv)
        {
            if (editor == null) throw new ArgumentNullException("editor");
            SkinnedMeshRenderer normal = Renderer(editor, normalRendererName);
            SkinnedMeshRenderer half = Renderer(editor, halfRendererName);
            int[] map = Map(halfToNormalMapCsv);
            if (half.m_Bones.Count != map.Length || half.m_Mesh.instance.m_BindPose.Count != map.Length ||
                half.m_Mesh.instance.m_BoneNameHashes.Count != map.Length)
                throw new InvalidDataException("Half palette, bindpose, or bone-hash count does not match the accepted map");
            if (normal.m_Bones.Count != normal.m_Mesh.instance.m_BindPose.Count ||
                normal.m_Bones.Count != normal.m_Mesh.instance.m_BoneNameHashes.Count)
                throw new InvalidDataException("Normal runtime rig palette closure is inconsistent");
            if (normal.m_RootBone.instance == null)
                throw new InvalidDataException("Normal runtime root bone is unresolved");

            // Renderer bone/root PPtrs are the only authorized mutation.  The
            // accepted independent half mesh carries its own palette hashes,
            // bindposes, weights, indices, and vertex payload; serialize it
            // before and after the rebind so any accidental mesh mutation is
            // rejected at the operation boundary.
            byte[] halfMeshBefore = SerializeMesh(half.m_Mesh.instance);

            for (int halfIndex = 0; halfIndex < map.Length; halfIndex++)
            {
                int normalIndex = map[halfIndex];
                if (normalIndex >= normal.m_Bones.Count || normal.m_Bones[normalIndex].instance == null)
                    throw new InvalidDataException("Palette map exceeds or does not resolve the normal runtime rig");
                half.m_Bones[halfIndex] = new PPtr<Transform>(normal.m_Bones[normalIndex].instance);
            }
            half.m_RootBone = new PPtr<Transform>(normal.m_RootBone.instance);
            byte[] halfMeshAfter = SerializeMesh(half.m_Mesh.instance);
            if (!SameBytes(halfMeshBefore, halfMeshAfter))
                throw new InvalidDataException("Half mesh serialized bytes changed during PPtr-only rebind");
            editor.Changed = true;
        }
    }
}
