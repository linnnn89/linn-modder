using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using SB3Utility;
using SlimDX;
using UnityPlugin;
using KKCharaTutorialP4P5SourceV001;

namespace KKLiveAccessoryRuntimeV001
{
    public static class AccessoryRuntime
    {
        private static readonly Type SourceType = typeof(TutorialSourcePipeline);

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

        private static MonoBehaviour HydrateAccessoryMonoBehaviour(NotLoaded placeholder)
        {
            if (placeholder == null || placeholder.classID2 != UnityClassID.MonoBehaviour)
                throw new ArgumentException("Expected a MonoBehaviour placeholder", "placeholder");
            int index = placeholder.file.Components.IndexOf(placeholder);
            if (index < 0)
                throw new InvalidDataException("MonoBehaviour placeholder is not present in its source cabinet");
            MonoBehaviour behaviour = new MonoBehaviour(
                placeholder.file, placeholder.pathID, placeholder.classID1, placeholder.classID2);
            Stream stream = placeholder.file.Parser.Uncompressed ?? placeholder.file.Parser.SourceStream;
            bool ownsStream = false;
            if (stream == null)
            {
                stream = File.OpenRead(placeholder.file.Parser.FilePath);
                ownsStream = true;
            }
            try
            {
                stream.Position = placeholder.offset;
                FieldInfo reportLogField = typeof(Report).GetField(
                    "Log", BindingFlags.Static | BindingFlags.NonPublic);
                if (reportLogField == null)
                    throw new MissingFieldException(typeof(Report).FullName, "Log");
                object reportLog = reportLogField.GetValue(null);
                try
                {
                    reportLogField.SetValue(null, null);
                    behaviour.LoadFrom(stream);
                }
                finally
                {
                    reportLogField.SetValue(null, reportLog);
                }
            }
            finally
            {
                if (ownsStream) stream.Dispose();
            }
            placeholder.file.ReplaceSubfile(index, behaviour, placeholder);
            MonoScript script = AssetCabinet.LoadMonoScript(behaviour);
            if (behaviour.Parser == null || behaviour.Parser.type == null || script == null)
                throw new InvalidDataException(
                    "Controlled MonoBehaviour hydration did not resolve its type tree and MonoScript PathID=" +
                    behaviour.pathID);
            Report.ReportLog(
                "ACCESSORY_MONOBEHAVIOUR_CONTROLLED_HYDRATE_PASS PathID=" + behaviour.pathID +
                " class=" + script.m_ClassName);
            return behaviour;
        }

        [Plugin]
        public static void PrehydrateAccessoryMonoBehavioursV004(Unity3dEditor sourceEditor)
        {
            if (sourceEditor == null) throw new ArgumentNullException("sourceEditor");
            AssetCabinet cabinet = sourceEditor.Parser.Cabinet;
            int hydrated = 0;
            foreach (Component component in new List<Component>(cabinet.Components))
            {
                NotLoaded placeholder = component as NotLoaded;
                if (placeholder == null || placeholder.classID2 != UnityClassID.MonoBehaviour) continue;
                HydrateAccessoryMonoBehaviour(placeholder);
                hydrated++;
            }
            Report.ReportLog("ACCESSORY_MONOBEHAVIOUR_PREHYDRATE_V004_PASS count=" + hydrated);
        }

        [Plugin]
        public static void MergeAccessoryRendererTypeDefinitionsV010(
            Unity3dEditor targetEditor,
            Unity3dEditor schemaEditor)
        {
            if (targetEditor == null) throw new ArgumentNullException("targetEditor");
            if (schemaEditor == null) throw new ArgumentNullException("schemaEditor");
            AssetCabinet target = targetEditor.Parser.Cabinet;
            AssetCabinet source = schemaEditor.Parser.Cabinet;
            UnityClassID[] required = new UnityClassID[]
            {
                UnityClassID.Transform,
                UnityClassID.Mesh,
                UnityClassID.SkinnedMeshRenderer,
                UnityClassID.Material,
                UnityClassID.Texture2D,
            };
            foreach (UnityClassID classId in required)
            {
                target.MergeTypeDefinition(source, classId);
            }
            targetEditor.Changed = true;
            Report.ReportLog("ACCESSORY_RENDERER_TYPE_DEFINITIONS_V010_PASS count=" + required.Length);
        }

        [Plugin]
        public static void RenameAccessoryRootV004(
            Unity3dEditor targetEditor,
            string expectedSourceRootName,
            string targetRootName)
        {
            if (targetEditor == null) throw new ArgumentNullException("targetEditor");
            if (String.IsNullOrEmpty(targetRootName)) throw new ArgumentException("targetRootName");
            AssetCabinet cabinet = targetEditor.Parser.Cabinet;
            cabinet.BeginLoadingSkippedComponents();
            try
            {
                GameObject root = null;
                int matches = 0;
                foreach (Component component in new List<Component>(cabinet.Components))
                {
                    if (component.classID1 != UnityClassID.GameObject) continue;
                    GameObject candidate = Load(component) as GameObject;
                    if (candidate == null || candidate.m_Name != expectedSourceRootName) continue;
                    root = candidate;
                    matches++;
                }
                if (matches != 1 || root == null)
                    throw new InvalidDataException(
                        "Expected exactly one cloned accessory root named " + expectedSourceRootName + ", found " + matches);
                Component leading = cabinet.Bundle == null
                    ? null
                    : cabinet.Bundle.FindComponent(expectedSourceRootName, UnityClassID.GameObject);
                bool wasLeading = leading != null && leading.pathID == root.pathID;
                root.m_Name = targetRootName;
                if (cabinet.Bundle != null && wasLeading)
                {
                    cabinet.Bundle.RenameLeadingComponent(root);
                    if (cabinet.Bundle.FindComponent(expectedSourceRootName, UnityClassID.GameObject) != null
                        || cabinet.Bundle.FindComponent(targetRootName, UnityClassID.GameObject) == null)
                        throw new InvalidDataException("Failed to rename cloned accessory AssetBundle key");
                }
                targetEditor.Changed = true;
            }
            finally
            {
                cabinet.EndLoadingSkippedComponents();
            }
            Report.ReportLog("ACCESSORY_ROOT_RENAME_V004_PASS root=" + targetRootName);
        }

        [Plugin]
        public static void NormalizeAccessoryCategoryRootV011(
            Unity3dEditor targetEditor,
            string targetRootName)
        {
            if (targetEditor == null) throw new ArgumentNullException("targetEditor");
            AssetCabinet cabinet = targetEditor.Parser.Cabinet;
            cabinet.BeginLoadingSkippedComponents();
            try
            {
                GameObject root = null;
                GameObject nMoveOwner = null;
                foreach (Component component in new List<Component>(cabinet.Components))
                {
                    if (component.classID1 != UnityClassID.GameObject) continue;
                    GameObject candidate = Load(component) as GameObject;
                    if (candidate == null) continue;
                    if (candidate.m_Name == targetRootName)
                    {
                        if (root != null) throw new InvalidDataException("Accessory category root is not unique: " + targetRootName);
                        root = candidate;
                    }
                    if (candidate.m_Name == "N_move")
                    {
                        if (nMoveOwner != null) throw new InvalidDataException("Accessory N_move is not unique");
                        nMoveOwner = candidate;
                    }
                }
                if (root == null || nMoveOwner == null)
                    throw new InvalidDataException("Accessory category root/N_move closure is incomplete");
                Transform rootTransform = Load(root.FindLinkedComponent(UnityClassID.Transform)) as Transform;
                Transform nMove = Load(nMoveOwner.FindLinkedComponent(UnityClassID.Transform)) as Transform;
                if (rootTransform == null || nMove == null || (nMove.Parent as Transform) != rootTransform)
                    throw new InvalidDataException("N_move is not directly below the accessory category root");
                rootTransform.m_LocalPosition = Vector3.Zero;
                rootTransform.m_LocalRotation = Quaternion.Identity;
                rootTransform.m_LocalScale = new Vector3(1.0f, 1.0f, 1.0f);
                nMove.m_LocalPosition = Vector3.Zero;
                nMove.m_LocalRotation = Quaternion.Identity;
                nMove.m_LocalScale = new Vector3(1.0f, 1.0f, 1.0f);
                targetEditor.Changed = true;
                Report.ReportLog("ACCESSORY_CATEGORY_ROOT_NORMALIZE_V011_PASS root=" + targetRootName);
            }
            finally
            {
                cabinet.EndLoadingSkippedComponents();
            }
        }

        private static Matrix MatrixFromValues(
            double m11, double m12, double m13, double m14,
            double m21, double m22, double m23, double m24,
            double m31, double m32, double m33, double m34,
            double m41, double m42, double m43, double m44)
        {
            Matrix value = new Matrix();
            value.M11 = (float)m11; value.M12 = (float)m12; value.M13 = (float)m13; value.M14 = (float)m14;
            value.M21 = (float)m21; value.M22 = (float)m22; value.M23 = (float)m23; value.M24 = (float)m24;
            value.M31 = (float)m31; value.M32 = (float)m32; value.M33 = (float)m33; value.M34 = (float)m34;
            value.M41 = (float)m41; value.M42 = (float)m42; value.M43 = (float)m43; value.M44 = (float)m44;
            return value;
        }

        private static Matrix LocalMatrix(Transform value)
        {
            return Matrix.Scaling(value.m_LocalScale)
                * Matrix.RotationQuaternion(value.m_LocalRotation)
                * Matrix.Translation(value.m_LocalPosition);
        }

        private static float MatrixMaximumDifference(Matrix left, Matrix right)
        {
            float[] a = new float[] {
                left.M11, left.M12, left.M13, left.M14, left.M21, left.M22, left.M23, left.M24,
                left.M31, left.M32, left.M33, left.M34, left.M41, left.M42, left.M43, left.M44 };
            float[] b = new float[] {
                right.M11, right.M12, right.M13, right.M14, right.M21, right.M22, right.M23, right.M24,
                right.M31, right.M32, right.M33, right.M34, right.M41, right.M42, right.M43, right.M44 };
            float maximum = 0.0f;
            for (int index = 0; index < a.Length; index++)
                maximum = Math.Max(maximum, Math.Abs(a[index] - b[index]));
            return maximum;
        }

        [Plugin]
        public static void RebaseAccessoryPayloadToRuntimeParentV012(
            AnimatorEditor editor,
            string nMovePath,
            string payloadRootName,
            string makerParentAnchor,
            string sourceAnchorName,
            double m11, double m12, double m13, double m14,
            double m21, double m22, double m23, double m24,
            double m31, double m32, double m33, double m34,
            double m41, double m42, double m43, double m44,
            string reportTsv)
        {
            if (editor == null) throw new ArgumentNullException("editor");
            if (nMovePath != "N_move") throw new InvalidDataException("Runtime-parent rebase requires exact N_move");
            if (String.IsNullOrEmpty(payloadRootName) || payloadRootName.Contains("/"))
                throw new InvalidDataException("Runtime-parent payload root name is invalid");
            if (String.IsNullOrEmpty(makerParentAnchor) || makerParentAnchor != sourceAnchorName)
                throw new InvalidDataException("Maker Parent and source anchor authority must match exactly");
            RequireExactNMove(editor, nMovePath);
            if (editor.GetFrameIdByPath(nMovePath + "/" + payloadRootName) >= 0)
                throw new InvalidDataException("Runtime-parent payload root already exists");

            int nMoveId = editor.GetFrameIdByPath(nMovePath);
            Transform nMove = editor.Frames[nMoveId];
            List<int> directChildren = new List<int>();
            for (int index = 0; index < editor.Frames.Count; index++)
                if ((editor.Frames[index].Parent as Transform) == nMove) directChildren.Add(index);
            if (directChildren.Count == 0)
                throw new InvalidDataException("Accessory has no payload below N_move to rebase");

            Matrix expected = MatrixFromValues(
                m11, m12, m13, m14, m21, m22, m23, m24,
                m31, m32, m33, m34, m41, m42, m43, m44);
            if (Math.Abs(expected.Determinant()) < 0.000001f)
                throw new InvalidDataException("Runtime-parent inverse matrix is singular");
            int payloadId = editor.CreateFrame(payloadRootName, nMoveId);
            editor.InitLists();
            payloadId = editor.GetFrameIdByPath(nMovePath + "/" + payloadRootName);
            if (payloadId < 0) throw new InvalidDataException("Runtime-parent payload root was not created");
            editor.SetFrameMatrix(payloadId,
                m11, m12, m13, m14, m21, m22, m23, m24,
                m31, m32, m33, m34, m41, m42, m43, m44);
            foreach (int childId in directChildren) editor.MoveFrame(childId, payloadId, 0);
            editor.InitLists();

            payloadId = editor.GetFrameIdByPath(nMovePath + "/" + payloadRootName);
            Transform payload = payloadId < 0 ? null : editor.Frames[payloadId];
            if (payload == null || (payload.Parent as Transform) != editor.Frames[editor.GetFrameIdByPath(nMovePath)])
                throw new InvalidDataException("Runtime-parent payload root hierarchy did not close");
            float matrixError = MatrixMaximumDifference(LocalMatrix(payload), expected);
            if (matrixError > 0.00001f)
                throw new InvalidDataException("Runtime-parent inverse matrix changed while serializing: " + matrixError);
            foreach (int oldId in directChildren)
            {
                Transform moved = editor.Frames[oldId];
                if ((moved.Parent as Transform) != payload)
                    throw new InvalidDataException("Accessory payload child was not moved below the runtime-parent root");
            }
            editor.Changed = true;
            File.WriteAllLines(reportTsv, new[] {
                "metric\tvalue",
                "makerParentAnchor\t" + makerParentAnchor,
                "sourceAnchorName\t" + sourceAnchorName,
                "payloadRootPath\t" + nMovePath + "/" + payloadRootName,
                "movedDirectChildCount\t" + directChildren.Count.ToString(CultureInfo.InvariantCulture),
                "matrixMaximumDifference\t" + matrixError.ToString("R", CultureInfo.InvariantCulture),
                "#status\tPASS_ACCESSORY_RUNTIME_PARENT_REBASE_V012"
            }, new UTF8Encoding(false));
            Report.ReportLog("ACCESSORY_RUNTIME_PARENT_REBASE_V012_PASS anchor=" + makerParentAnchor);
        }

        [Plugin]
        public static void AuditAccessoryRuntimeParentRebaseV012(
            AnimatorEditor editor,
            string nMovePath,
            string payloadRootName,
            string makerParentAnchor,
            string sourceAnchorName,
            string rendererPaths,
            double m11, double m12, double m13, double m14,
            double m21, double m22, double m23, double m24,
            double m31, double m32, double m33, double m34,
            double m41, double m42, double m43, double m44,
            string reportTsv)
        {
            if (makerParentAnchor != sourceAnchorName)
                throw new InvalidDataException("Maker Parent and source anchor authority diverged");
            RequireExactNMove(editor, nMovePath);
            string payloadPath = nMovePath + "/" + payloadRootName;
            int payloadId = editor.GetFrameIdByPath(payloadPath);
            if (payloadId < 0) throw new InvalidDataException("Runtime-parent payload root is missing after fresh reopen");
            Matrix expected = MatrixFromValues(
                m11, m12, m13, m14, m21, m22, m23, m24,
                m31, m32, m33, m34, m41, m42, m43, m44);
            float matrixError = MatrixMaximumDifference(LocalMatrix(editor.Frames[payloadId]), expected);
            if (matrixError > 0.00001f)
                throw new InvalidDataException("Runtime-parent payload matrix changed after fresh reopen: " + matrixError);
            int rendererCount = 0;
            foreach (string path in SplitPaths(rendererPaths))
            {
                if (!path.StartsWith(payloadPath + "/", StringComparison.Ordinal))
                    throw new InvalidDataException("Renderer is outside the rebased runtime-parent payload: " + path);
                RendererAtPath(editor, path);
                rendererCount++;
            }
            if (rendererCount == 0) throw new InvalidDataException("Runtime-parent audit requires renderers");
            File.WriteAllLines(reportTsv, new[] {
                "metric\tvalue",
                "makerParentAnchor\t" + makerParentAnchor,
                "sourceAnchorName\t" + sourceAnchorName,
                "payloadRootPath\t" + payloadPath,
                "rendererCount\t" + rendererCount.ToString(CultureInfo.InvariantCulture),
                "matrixMaximumDifference\t" + matrixError.ToString("R", CultureInfo.InvariantCulture),
                "#status\tPASS_ACCESSORY_RUNTIME_PARENT_REBASE_FRESH_V012"
            }, new UTF8Encoding(false));
            Report.ReportLog("ACCESSORY_RUNTIME_PARENT_REBASE_FRESH_V012_PASS anchor=" + makerParentAnchor);
        }

        [Plugin]
        public static void CloneAccessoryTemplateMaterialShellV008(
            UnityParser targetParser,
            UnityParser sourceParser,
            long sourceMaterialPathID,
            string expectedMaterialName,
            string reportTsv)
        {
            if (targetParser == null || sourceParser == null) throw new ArgumentNullException("parser");
            if (sourceMaterialPathID == 0 || String.IsNullOrEmpty(expectedMaterialName))
                throw new ArgumentException("A source material PathID and expected name are required");
            AssetCabinet target = targetParser.Cabinet;
            AssetCabinet source = sourceParser.Cabinet;
            Material sourceMaterial = null;
            List<PPtr<Texture2D>> savedTextures = new List<PPtr<Texture2D>>();
            List<string> report = new List<string>();
            report.Add("metric\tvalue");
            source.BeginLoadingSkippedComponents();
            try
            {
                Component raw = null;
                foreach (Component candidate in source.Components)
                    if (candidate.pathID == sourceMaterialPathID) { raw = candidate; break; }
                sourceMaterial = Load(raw) as Material;
                if (sourceMaterial == null || sourceMaterial.m_Name != expectedMaterialName)
                    throw new InvalidDataException("Pinned accessory template material is missing or renamed");
                Shader sourceShader = sourceMaterial.m_Shader.asset == null
                    ? null
                    : Load(sourceMaterial.m_Shader.asset) as Shader;
                if (sourceShader == null)
                    throw new InvalidDataException("Pinned accessory template material has no resolved shader");
                foreach (KeyValuePair<FastPropertyName, UnityTexEnv> pair in sourceMaterial.m_SavedProperties.m_TexEnvs)
                {
                    savedTextures.Add(pair.Value.m_Texture);
                    pair.Value.m_Texture = new PPtr<Texture2D>((Component)null);
                }

                target.BeginLoadingSkippedComponents();
                try
                {
                    if (target.Bundle == null)
                        throw new InvalidDataException("Target accessory template has no AssetBundle");
                    if (target.Bundle.FindComponent(expectedMaterialName, UnityClassID.Material) != null)
                        throw new InvalidDataException("Target already contains the accessory template material");
                    Material cloned = sourceMaterial.Clone(target);
                    if (cloned == null || cloned.file != target || cloned.m_Name != expectedMaterialName)
                        throw new InvalidDataException("Accessory template material shell clone failed");
                    int guard = 0;
                    while (AssetCabinet.IncompleteClones.Count > 0)
                    {
                        if (++guard > 100000)
                            throw new InvalidDataException("Accessory material incomplete-clone loop did not converge");
                        HashSet<Tuple<Component, Component>> pending =
                            new HashSet<Tuple<Component, Component>>(AssetCabinet.IncompleteClones);
                        AssetCabinet.IncompleteClones.Clear();
                        foreach (Tuple<Component, Component> pair in pending)
                        {
                            Type type = pair.Item1.GetType();
                            MethodInfo copy = type.GetMethod("CopyTo", new Type[] { type });
                            if (copy == null)
                                throw new MissingMethodException(type.FullName, "CopyTo(" + type.Name + ")");
                            copy.Invoke(pair.Item1, new object[] { pair.Item2 });
                        }
                    }
                    Shader clonedShader = cloned.m_Shader.asset == null
                        ? null
                        : Load(cloned.m_Shader.asset) as Shader;
                    if (clonedShader == null || clonedShader.file != target || cloned.m_Shader.m_FileID != 0)
                        throw new InvalidDataException("Accessory template material shell shader is not local");
                    foreach (KeyValuePair<FastPropertyName, UnityTexEnv> pair in cloned.m_SavedProperties.m_TexEnvs)
                        if (pair.Value.m_Texture.instance != null)
                            throw new InvalidDataException("Accessory material shell retained a donor texture: " + pair.Key.name);
                    report.Add("materialName\t" + cloned.m_Name);
                    report.Add("textureSlotCount\t" + cloned.m_SavedProperties.m_TexEnvs.Count);
                    report.Add("donorTextureCount\t0");
                    report.Add("shaderLocal\ttrue");
                }
                finally
                {
                    target.EndLoadingSkippedComponents();
                }
            }
            finally
            {
                if (sourceMaterial != null && savedTextures.Count == sourceMaterial.m_SavedProperties.m_TexEnvs.Count)
                    for (int index = 0; index < savedTextures.Count; index++)
                        sourceMaterial.m_SavedProperties.m_TexEnvs[index].Value.m_Texture = savedTextures[index];
                source.EndLoadingSkippedComponents();
            }
            report.Add("#status\tPASS_ACCESSORY_TEMPLATE_MATERIAL_SHELL_V008");
            File.WriteAllLines(reportTsv, report.ToArray(), new UTF8Encoding(false));
            Report.ReportLog("ACCESSORY_TEMPLATE_MATERIAL_SHELL_V008_PASS material=" + expectedMaterialName);
        }

        private static MethodInfo SourceMethod(string name)
        {
            MethodInfo method = SourceType.GetMethod(
                name,
                BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public);
            if (method == null) throw new MissingMethodException(SourceType.FullName, name);
            return method;
        }

        private static object Call(string name, params object[] arguments)
        {
            try
            {
                return SourceMethod(name).Invoke(null, arguments);
            }
            catch (TargetInvocationException exception)
            {
                if (exception.InnerException != null) throw exception.InnerException;
                throw;
            }
        }

        private static string TextField(object instance, string name)
        {
            FieldInfo field = instance.GetType().GetField(
                name,
                BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
            if (field == null) throw new MissingFieldException(instance.GetType().FullName, name);
            return (string)field.GetValue(instance);
        }

        private static GameObject RootObject(AnimatorEditor editor)
        {
            if (editor == null || editor.Frames == null || editor.Frames.Count == 0)
                throw new InvalidDataException("Animator has no root frame");
            GameObject root = editor.Frames[0].m_GameObject.instance;
            if (root == null) throw new InvalidDataException("Animator root GameObject is unresolved");
            return root;
        }

        private static string BehaviourClass(MonoBehaviour behaviour)
        {
            MonoScript script = AssetCabinet.LoadMonoScript(behaviour);
            if (script == null) throw new InvalidDataException("MonoScript unresolved PathID=" + behaviour.pathID);
            return script.m_ClassName;
        }

        private static List<MonoBehaviour> RootBehaviours(AnimatorEditor editor)
        {
            List<MonoBehaviour> result = new List<MonoBehaviour>();
            foreach (KeyValuePair<UnityClassID, PPtr<Component>> pair in RootObject(editor).m_Component)
            {
                if (pair.Key != UnityClassID.MonoBehaviour || pair.Value.asset == null) continue;
                MonoBehaviour behaviour = Load(pair.Value.asset) as MonoBehaviour;
                if (behaviour != null) result.Add(behaviour);
            }
            return result;
        }

        private static MonoBehaviour UniqueRootBehaviour(AnimatorEditor editor, string className, bool required)
        {
            MonoBehaviour found = null;
            foreach (MonoBehaviour behaviour in RootBehaviours(editor))
            {
                if (BehaviourClass(behaviour) != className) continue;
                if (found != null) throw new InvalidDataException("Multiple root " + className + " components");
                found = behaviour;
            }
            if (found == null && required) throw new InvalidDataException("Missing root " + className);
            return found;
        }

        private static UType DirectMember(UType type, string fieldName)
        {
            if (type == null) return null;
            foreach (UType member in type.Members)
                if (member.Name == fieldName) return member;
            return null;
        }

        private static Uarray VectorArray(UType type, string fieldName)
        {
            UClass vector = DirectMember(type, fieldName) as UClass;
            if (vector == null || vector.Members.Count == 0 || !(vector.Members[0] is Uarray))
                throw new InvalidDataException("Field is not a vector: " + fieldName);
            return (Uarray)vector.Members[0];
        }

        private static UType NewArrayElement(Uarray array)
        {
            if (array.Members.Count < 2) throw new InvalidDataException("Array has no element prototype");
            UType prototype = array.Members[1];
            ConstructorInfo constructor = prototype.GetType().GetConstructor(new[] { prototype.GetType() });
            if (constructor == null) throw new MissingMethodException(prototype.GetType().FullName, ".ctor(copy)");
            return (UType)constructor.Invoke(new object[] { prototype });
        }

        private static void SetPointerVector(MonoBehaviour behaviour, string fieldName, IList<Component> targets)
        {
            Uarray array = VectorArray(behaviour.Parser.type, fieldName);
            array.Value = new UType[targets.Count];
            for (int index = 0; index < targets.Count; index++)
            {
                UPPtr pointer = NewArrayElement(array) as UPPtr;
                if (pointer == null) throw new InvalidDataException(fieldName + " element is not a PPtr");
                pointer.Value = new PPtr<UnityPlugin.Object>(targets[index], behaviour.file);
                array.Value[index] = pointer;
            }
        }

        private static UPPtr Pointer(UType type, string fieldName)
        {
            if (type == null) return null;
            UPPtr direct = type as UPPtr;
            if (direct != null && direct.Name == fieldName) return direct;
            foreach (UType member in type.Members)
            {
                UPPtr found = Pointer(member, fieldName);
                if (found != null) return found;
            }
            return null;
        }

        private static List<string> SplitPaths(string raw)
        {
            List<string> result = new List<string>();
            if (String.IsNullOrWhiteSpace(raw)) return result;
            foreach (string value in raw.Split(';'))
            {
                string path = value.Trim().Trim('/');
                if (path.Length > 0) result.Add(path);
            }
            return result;
        }

        private static Transform Resolve(AnimatorEditor editor, string path)
        {
            int id = editor.GetFrameIdByPath(path.Trim('/'));
            if (id < 0) throw new InvalidDataException("Transform path not found: " + path);
            return editor.Frames[id];
        }

        private static string PathOf(AnimatorEditor editor, Transform transform)
        {
            return editor.GetTransformPath(transform).Trim('/');
        }

        private static Renderer RendererAtPath(AnimatorEditor editor, string path)
        {
            Transform transform = Resolve(editor, path);
            GameObject owner = transform.m_GameObject.instance;
            Renderer found = null;
            foreach (Renderer renderer in editor.Meshes)
            {
                if (renderer == null || renderer.m_GameObject.instance != owner) continue;
                if (found != null) throw new InvalidDataException("Multiple renderers at transform: " + path);
                found = renderer;
            }
            if (found == null) throw new InvalidDataException("No renderer at transform: " + path);
            return found;
        }

        private static List<Component> RenderersAtPaths(AnimatorEditor editor, string raw)
        {
            List<Component> result = new List<Component>();
            HashSet<long> pathIds = new HashSet<long>();
            foreach (string path in SplitPaths(raw))
            {
                Renderer renderer = RendererAtPath(editor, path);
                if (!pathIds.Add(renderer.pathID)) throw new InvalidDataException("Duplicate renderer path: " + path);
                result.Add(renderer);
            }
            return result;
        }

        private static List<long> PointerPathIds(MonoBehaviour behaviour, string fieldName)
        {
            Uarray array = VectorArray(behaviour.Parser.type, fieldName);
            List<long> result = new List<long>();
            foreach (UType raw in array.Value)
            {
                UPPtr pointer = raw as UPPtr;
                if (pointer == null || pointer.Value == null || pointer.Value.asset == null)
                    throw new InvalidDataException("Unresolved pointer in " + fieldName);
                Component component = Load(pointer.Value.asset);
                result.Add(component.pathID);
            }
            return result;
        }

        private static void RequirePointerVector(
            MonoBehaviour behaviour,
            string fieldName,
            IList<Component> expected)
        {
            List<long> actual = PointerPathIds(behaviour, fieldName);
            if (actual.Count != expected.Count)
                throw new InvalidDataException(fieldName + " count mismatch expected=" + expected.Count + " actual=" + actual.Count);
            for (int index = 0; index < expected.Count; index++)
                if (actual[index] != expected[index].pathID)
                    throw new InvalidDataException(fieldName + " pointer mismatch at index " + index);
        }

        private static void RequireExactNMove(AnimatorEditor editor, string nMovePath)
        {
            if (nMovePath != "N_move") throw new InvalidDataException("Accessory contract requires exact N_move path");
            Transform nMove = Resolve(editor, "N_move");
            if (nMove.m_GameObject.instance == null || nMove.m_GameObject.instance.m_Name != "N_move")
                throw new InvalidDataException("N_move GameObject identity mismatch");
        }

        [Plugin]
        public static AnimatorEditor OpenAccessoryAnimatorByRootNameV001(UnityParser parser, string rootName)
        {
            if (parser == null || parser.Cabinet == null) throw new ArgumentNullException("parser");
            Unity3dEditor unityEditor = new Unity3dEditor(parser);
            AnimatorEditor found = null;
            for (int componentIndex = 0; componentIndex < parser.Cabinet.Components.Count; componentIndex++)
            {
                Component component = parser.Cabinet.Components[componentIndex];
                if (component.classID1 != UnityClassID.GameObject) continue;
                GameObject gameObject = Load(component) as GameObject;
                if (gameObject == null || gameObject.m_Name != rootName) continue;
                if (found != null) throw new InvalidDataException("Accessory root is not unique: " + rootName);
                Animator animator = unityEditor.OpenVirtualAnimator(componentIndex);
                if (animator == null) throw new InvalidDataException("Could not open accessory virtual Animator: " + rootName);
                found = new AnimatorEditor(animator);
            }
            if (found == null) throw new InvalidDataException("Accessory root not found: " + rootName);
            return found;
        }

        [Plugin]
        public static void CloneAccessoryRootClosureV001(
            Unity3dEditor sourceEditor,
            int sourceComponentIndex,
            Unity3dEditor targetEditor,
            string expectedSourceRootName,
            string targetRootName)
        {
            if (sourceEditor == null || targetEditor == null) throw new ArgumentNullException("editor");
            Component selected = sourceEditor.Parser.Cabinet.Components[sourceComponentIndex];
            sourceEditor.Parser.Cabinet.BeginLoadingSkippedComponents();
            targetEditor.BeginTransfer();
            try
            {
                GameObject sourceRoot = Load(selected) as GameObject;
                if (sourceRoot == null || sourceRoot.m_Name != expectedSourceRootName)
                    throw new InvalidDataException("Selected component is not expected source root " + expectedSourceRootName);
                targetEditor.Parser.Cabinet.MergeTypeDefinition(sourceRoot.file, UnityClassID.GameObject);
                GameObject clone = sourceRoot.Clone(targetEditor.Parser.Cabinet) as GameObject;
                if (clone == null) throw new InvalidDataException("GameObject.Clone returned null");
                clone.m_Name = targetRootName;
                Unity3dEditor.CompleteClones();
                if (targetEditor.Parser.Cabinet.Bundle == null)
                    throw new InvalidDataException("Target empty template has no AssetBundle");
                targetEditor.Parser.Cabinet.Bundle.AddComponent(targetRootName, clone);
                if (!targetEditor.CreateVirtualAnimator(clone))
                    throw new InvalidDataException("Could not create virtual Animator for cloned accessory root");
                targetEditor.Changed = true;
            }
            finally
            {
                targetEditor.EndTransfer();
                sourceEditor.Parser.Cabinet.EndLoadingSkippedComponents();
            }
        }

        [Plugin]
        public static void StripAccessoryP5ComponentsV001(AnimatorEditor editor)
        {
            List<MonoBehaviour> obsolete = new List<MonoBehaviour>();
            foreach (MonoBehaviour behaviour in RootBehaviours(editor))
            {
                string className = BehaviourClass(behaviour);
                if (className == "DynamicBone" || className == "BoneImplantProcess") obsolete.Add(behaviour);
            }
            foreach (MonoBehaviour behaviour in obsolete) editor.RemoveLinkedByGameObject(behaviour);
            foreach (MonoBehaviour behaviour in RootBehaviours(editor))
            {
                string className = BehaviourClass(behaviour);
                if (className == "DynamicBone" || className == "BoneImplantProcess")
                    throw new InvalidDataException("P5 component survived accessory P4 strip: " + className);
            }
            editor.Changed = true;
        }

        [Plugin]
        public static void NormalizeAccessoryNMoveV002(AnimatorEditor editor)
        {
            if (editor == null || editor.Frames == null || editor.Frames.Count == 0)
                throw new InvalidDataException("Animator has no root frame");
            Transform root = editor.Frames[0];
            Transform nMove = null;
            foreach (Transform frame in editor.Frames)
            {
                GameObject owner = frame.m_GameObject.instance;
                if (owner == null || owner.m_Name != "N_move") continue;
                if (nMove != null) throw new InvalidDataException("Accessory template has multiple N_move transforms");
                nMove = frame;
            }
            if (nMove == null) throw new InvalidDataException("Accessory template has no N_move transform");
            Transform parent = nMove.Parent as Transform;
            if (parent == root)
            {
                RequireExactNMove(editor, "N_move");
                return;
            }
            Transform anchor = nMove;
            while ((anchor.Parent as Transform) != root)
            {
                anchor = anchor.Parent as Transform;
                if (anchor == null) throw new InvalidDataException("N_move ancestry does not reach accessory root");
            }
            nMove.m_GameObject.instance.m_Name = "__donor_payload_root";
            anchor.m_GameObject.instance.m_Name = "N_move";
            editor.InitLists();
            RequireExactNMove(editor, "N_move");
            if (editor.GetFrameIdByPath("N_move/__donor_payload_root") < 0)
                throw new InvalidDataException("Normalized donor payload root did not close");
            editor.Changed = true;
        }

        [Plugin]
        public static void RemoveAccessoryFrameByPathV001(AnimatorEditor editor, string framePath)
        {
            string clean = framePath.Trim('/');
            if (clean == "N_move" || !clean.StartsWith("N_move/", StringComparison.Ordinal))
                throw new InvalidDataException("Accessory frame removal must be a child of N_move: " + clean);
            int frameId = editor.GetFrameIdByPath(clean);
            if (frameId < 0) throw new InvalidDataException("Accessory donor frame not found: " + clean);
            editor.RemoveFrame(frameId);
            editor.InitLists();
            editor.Changed = true;
        }

        [Plugin]
        public static void AddAccessoryImportedFrameV001(
            AnimatorEditor editor,
            ImportedEditor workspace,
            int importedFrameIndex,
            string destinationParentPath)
        {
            if (workspace == null || workspace.Frames == null || importedFrameIndex < 0 || importedFrameIndex >= workspace.Frames.Count)
                throw new InvalidDataException("Imported accessory frame index is out of range: " + importedFrameIndex);
            string parentPath = destinationParentPath.Trim('/');
            if (!(parentPath == "N_move" || parentPath.StartsWith("N_move/", StringComparison.Ordinal)))
                throw new InvalidDataException("Imported accessory frame destination must stay under N_move");
            int parentId = editor.GetFrameIdByPath(parentPath);
            if (parentId < 0) throw new InvalidDataException("Imported accessory destination parent is missing: " + parentPath);
            editor.MergeFrame(workspace.Frames[importedFrameIndex], parentId);
            editor.InitLists();
            editor.Changed = true;
        }

        [Plugin]
        public static void ReplaceAccessoryRendererV001(
            AnimatorEditor editor,
            ImportedEditor workspace,
            int importedMeshIndex,
            string targetFramePath,
            string targetRendererName,
            bool merge,
            bool targetFullMesh,
            string expectedKind)
        {
            if (workspace == null || workspace.Meshes == null || importedMeshIndex < 0 || importedMeshIndex >= workspace.Meshes.Count)
                throw new InvalidDataException("Imported accessory mesh index is out of range: " + importedMeshIndex);
            string framePath = targetFramePath.Trim('/');
            if (!framePath.StartsWith("N_move/", StringComparison.Ordinal))
                throw new InvalidDataException("Accessory renderer host must be below N_move");
            int frameId = editor.GetFrameIdByPath(framePath);
            if (frameId < 0) throw new InvalidDataException("Accessory renderer host is missing: " + framePath);
            GameObject owner = editor.Frames[frameId].m_GameObject.instance;
            int oldRendererId = -1;
            for (int index = 0; index < editor.Meshes.Count; index++)
            {
                Renderer renderer = editor.Meshes[index];
                if (renderer != null && renderer.m_GameObject.instance == owner)
                {
                    if (oldRendererId >= 0) throw new InvalidDataException("Multiple donor renderers at " + framePath);
                    oldRendererId = index;
                }
            }
            if (oldRendererId < 0) throw new InvalidDataException("No donor renderer at " + framePath);
            editor.RemoveMeshRenderer(oldRendererId);
            owner.m_Name = targetRendererName;
            editor.InitLists();
            int renamedFrameId = editor.GetFrameId(targetRendererName);
            if (renamedFrameId < 0) throw new InvalidDataException("Renamed accessory renderer frame is missing: " + targetRendererName);
            int rendererId = editor.ReplaceMeshRenderer(
                workspace.Meshes[importedMeshIndex],
                renamedFrameId,
                merge,
                "Replace",
                "Replace",
                targetFullMesh);
            if (rendererId < 0) throw new InvalidDataException("ReplaceMeshRenderer failed: " + targetRendererName);
            Renderer prepared = editor.Meshes[rendererId];
            bool isSkinned = prepared is SkinnedMeshRenderer;
            if (expectedKind == "SkinnedMeshRenderer" && !isSkinned)
                throw new InvalidDataException("Expected SkinnedMeshRenderer: " + targetRendererName);
            if (expectedKind == "MeshRenderer" && isSkinned)
                throw new InvalidDataException("Expected unskinned MeshRenderer: " + targetRendererName);
            if (expectedKind != "MeshRenderer" && expectedKind != "SkinnedMeshRenderer")
                throw new InvalidDataException("Unknown expected renderer kind: " + expectedKind);
            editor.Changed = true;
        }

        [Plugin]
        public static void ReplaceAccessoryRendererV002(
            AnimatorEditor editor,
            ImportedEditor workspace,
            int importedMeshIndex,
            string targetFramePath,
            string targetRendererName,
            bool merge,
            bool targetFullMesh,
            string expectedKind)
        {
            if (workspace == null || workspace.Meshes == null || importedMeshIndex < 0 || importedMeshIndex >= workspace.Meshes.Count)
                throw new InvalidDataException("Imported accessory mesh index is out of range: " + importedMeshIndex);
            string framePath = targetFramePath.Trim('/');
            if (!framePath.StartsWith("N_move/", StringComparison.Ordinal))
                throw new InvalidDataException("Accessory renderer host must be below N_move");
            int frameId = editor.GetFrameIdByPath(framePath);
            if (frameId < 0)
            {
                int separator = framePath.LastIndexOf('/');
                string parentPath = framePath.Substring(0, separator);
                string hostName = framePath.Substring(separator + 1);
                int parentId = editor.GetFrameIdByPath(parentPath);
                if (parentId < 0) throw new InvalidDataException("Accessory renderer parent is missing: " + parentPath);
                ImportedFrame host = new ImportedFrame();
                host.Name = hostName;
                host.Matrix = Matrix.Identity;
                host.InitChildren(0);
                editor.MergeFrame(host, parentId);
                editor.InitLists();
                frameId = editor.GetFrameIdByPath(framePath);
                if (frameId < 0) throw new InvalidDataException("Created accessory renderer host is missing: " + framePath);
            }
            GameObject owner = editor.Frames[frameId].m_GameObject.instance;
            int oldRendererId = -1;
            for (int index = 0; index < editor.Meshes.Count; index++)
            {
                Renderer renderer = editor.Meshes[index];
                if (renderer == null || renderer.m_GameObject.instance != owner) continue;
                if (oldRendererId >= 0) throw new InvalidDataException("Multiple donor renderers at " + framePath);
                oldRendererId = index;
            }
            if (oldRendererId >= 0)
            {
                editor.RemoveMeshRenderer(oldRendererId);
                editor.InitLists();
                frameId = editor.GetFrameIdByPath(framePath);
            }
            owner = editor.Frames[frameId].m_GameObject.instance;
            owner.m_Name = targetRendererName;
            editor.InitLists();
            int renamedFrameId = editor.GetFrameIdByPath(
                framePath.Substring(0, framePath.LastIndexOf('/') + 1) + targetRendererName);
            if (renamedFrameId < 0) throw new InvalidDataException("Renamed accessory renderer frame is missing: " + targetRendererName);
            int rendererId = editor.ReplaceMeshRenderer(
                workspace.Meshes[importedMeshIndex], renamedFrameId, merge, "Replace", "Replace", targetFullMesh);
            if (rendererId < 0) throw new InvalidDataException("ReplaceMeshRenderer failed: " + targetRendererName);
            Renderer prepared = editor.Meshes[rendererId];
            bool isSkinned = prepared is SkinnedMeshRenderer;
            if (expectedKind == "SkinnedMeshRenderer" && !isSkinned)
                throw new InvalidDataException("Expected SkinnedMeshRenderer: " + targetRendererName);
            if (expectedKind == "MeshRenderer" && isSkinned)
                throw new InvalidDataException("Expected unskinned MeshRenderer: " + targetRendererName);
            if (expectedKind != "MeshRenderer" && expectedKind != "SkinnedMeshRenderer")
                throw new InvalidDataException("Unknown expected renderer kind: " + expectedKind);
            editor.Changed = true;
        }

        [Plugin]
        public static void BindAccessoryLifecycleV001(
            AnimatorEditor editor,
            string route,
            string nMovePath,
            string normalRendererPaths,
            string alphaRendererPaths,
            string hairRendererPaths,
            bool requireChaCustomHair,
            string reportTsv)
        {
            RequireExactNMove(editor, nMovePath);
            MonoBehaviour accessory = UniqueRootBehaviour(editor, "ChaAccessoryComponent", true);
            List<Component> normal = RenderersAtPaths(editor, normalRendererPaths);
            List<Component> alpha = RenderersAtPaths(editor, alphaRendererPaths);
            List<Component> hair = RenderersAtPaths(editor, hairRendererPaths);
            SetPointerVector(accessory, "rendNormal", normal);
            SetPointerVector(accessory, "rendAlpha", alpha);
            SetPointerVector(accessory, "rendHair", new List<Component>());
            MonoBehaviour customHair = UniqueRootBehaviour(editor, "ChaCustomHairComponent", requireChaCustomHair);
            if (customHair != null) SetPointerVector(customHair, "rendHair", hair);
            if (requireChaCustomHair && route != "ACCESSORY_HAIR")
                throw new InvalidDataException("ChaCustomHairComponent is only valid for ACCESSORY_HAIR route");
            editor.Changed = true;
            List<string> report = new List<string>();
            report.Add("metric\tvalue");
            report.Add("route\t" + route);
            report.Add("rootName\t" + RootObject(editor).m_Name);
            report.Add("nMovePath\tN_move");
            report.Add("rendNormalCount\t" + normal.Count);
            report.Add("rendAlphaCount\t" + alpha.Count);
            report.Add("chaCustomHairRequired\t" + requireChaCustomHair);
            report.Add("rendHairCount\t" + hair.Count);
            report.Add("#status\tPASS_ACCESSORY_LIFECYCLE_PRESAVE");
            File.WriteAllLines(reportTsv, report.ToArray(), new UTF8Encoding(false));
        }

        [Plugin]
        public static void AuditAccessoryP4V001(
            AnimatorEditor editor,
            string route,
            string nMovePath,
            string normalRendererPaths,
            string alphaRendererPaths,
            string hairRendererPaths,
            bool requireChaCustomHair,
            string reportTsv)
        {
            RequireExactNMove(editor, nMovePath);
            MonoBehaviour accessory = UniqueRootBehaviour(editor, "ChaAccessoryComponent", true);
            List<Component> normal = RenderersAtPaths(editor, normalRendererPaths);
            List<Component> alpha = RenderersAtPaths(editor, alphaRendererPaths);
            List<Component> hair = RenderersAtPaths(editor, hairRendererPaths);
            RequirePointerVector(accessory, "rendNormal", normal);
            RequirePointerVector(accessory, "rendAlpha", alpha);
            RequirePointerVector(accessory, "rendHair", new List<Component>());
            MonoBehaviour customHair = UniqueRootBehaviour(editor, "ChaCustomHairComponent", requireChaCustomHair);
            if (customHair != null) RequirePointerVector(customHair, "rendHair", hair);
            int implantCount = 0;
            int dynamicCount = 0;
            foreach (MonoBehaviour behaviour in RootBehaviours(editor))
            {
                string className = BehaviourClass(behaviour);
                if (className == "BoneImplantProcess") implantCount++;
                if (className == "DynamicBone") dynamicCount++;
            }
            if (implantCount != 0 || dynamicCount != 0)
                throw new InvalidDataException("P4 accessory contains P5 components");
            if (route != "ACCESSORY_CLOTHES" && editor.GetFrameIdByPath("cf_j_root") >= 0)
                throw new InvalidDataException("Ordinary accessory route contains cf_j_root");
            List<string> report = new List<string>();
            report.Add("metric\tvalue");
            report.Add("route\t" + route);
            report.Add("rootName\t" + RootObject(editor).m_Name);
            report.Add("nMovePath\tN_move");
            report.Add("rendNormalCount\t" + normal.Count);
            report.Add("rendAlphaCount\t" + alpha.Count);
            report.Add("rendHairCount\t" + hair.Count);
            report.Add("implantCount\t0");
            report.Add("dynamicBoneCount\t0");
            report.Add("#status\tPASS_ACCESSORY_P4_FRESH");
            File.WriteAllLines(reportTsv, report.ToArray(), new UTF8Encoding(false));
        }

        [Plugin]
        public static void BindAccessoryLifecycleV002(
            AnimatorEditor editor,
            string route,
            string nMovePath,
            string normalRendererPaths,
            string alphaRendererPaths,
            string hairRendererPaths,
            bool requireChaCustomHair,
            string reportTsv)
        {
            RequireExactNMove(editor, nMovePath);
            MonoBehaviour accessory = UniqueRootBehaviour(editor, "ChaAccessoryComponent", true);
            List<Component> normal = RenderersAtPaths(editor, normalRendererPaths);
            List<Component> alpha = RenderersAtPaths(editor, alphaRendererPaths);
            List<Component> hair = RenderersAtPaths(editor, hairRendererPaths);
            SetPointerVector(accessory, "rendNormal", normal);
            SetPointerVector(accessory, "rendAlpha", alpha);
            SetPointerVector(accessory, "rendHair", route == "ACCESSORY_HAIR" && !requireChaCustomHair ? hair : new List<Component>());
            MonoBehaviour customHair = UniqueRootBehaviour(editor, "ChaCustomHairComponent", requireChaCustomHair);
            if (customHair != null) SetPointerVector(customHair, "rendHair", hair);
            if (requireChaCustomHair && route != "ACCESSORY_HAIR")
                throw new InvalidDataException("ChaCustomHairComponent is only valid for ACCESSORY_HAIR route");
            editor.Changed = true;
            List<string> report = new List<string>();
            report.Add("metric\tvalue");
            report.Add("route\t" + route);
            report.Add("rootName\t" + RootObject(editor).m_Name);
            report.Add("nMovePath\tN_move");
            report.Add("rendNormalCount\t" + normal.Count);
            report.Add("rendAlphaCount\t" + alpha.Count);
            report.Add("chaCustomHairRequired\t" + requireChaCustomHair);
            report.Add("rendHairCount\t" + hair.Count);
            report.Add("#status\tPASS_ACCESSORY_LIFECYCLE_PRESAVE_V002");
            File.WriteAllLines(reportTsv, report.ToArray(), new UTF8Encoding(false));
        }

        [Plugin]
        public static void AuditAccessoryP4V002(
            AnimatorEditor editor,
            string route,
            string nMovePath,
            string normalRendererPaths,
            string alphaRendererPaths,
            string hairRendererPaths,
            bool requireChaCustomHair,
            string reportTsv)
        {
            RequireExactNMove(editor, nMovePath);
            MonoBehaviour accessory = UniqueRootBehaviour(editor, "ChaAccessoryComponent", true);
            List<Component> normal = RenderersAtPaths(editor, normalRendererPaths);
            List<Component> alpha = RenderersAtPaths(editor, alphaRendererPaths);
            List<Component> hair = RenderersAtPaths(editor, hairRendererPaths);
            RequirePointerVector(accessory, "rendNormal", normal);
            RequirePointerVector(accessory, "rendAlpha", alpha);
            RequirePointerVector(accessory, "rendHair", route == "ACCESSORY_HAIR" && !requireChaCustomHair ? hair : new List<Component>());
            MonoBehaviour customHair = UniqueRootBehaviour(editor, "ChaCustomHairComponent", requireChaCustomHair);
            if (customHair != null) RequirePointerVector(customHair, "rendHair", hair);
            int implantCount = 0;
            int dynamicCount = 0;
            foreach (MonoBehaviour behaviour in RootBehaviours(editor))
            {
                string className = BehaviourClass(behaviour);
                if (className == "BoneImplantProcess") implantCount++;
                if (className == "DynamicBone") dynamicCount++;
            }
            if (implantCount != 0 || dynamicCount != 0)
                throw new InvalidDataException("P4 accessory contains P5 components");
            if (route != "ACCESSORY_CLOTHES" && editor.GetFrameIdByPath("cf_j_root") >= 0)
                throw new InvalidDataException("Ordinary accessory route contains cf_j_root");
            List<string> report = new List<string>();
            report.Add("metric\tvalue");
            report.Add("route\t" + route);
            report.Add("rootName\t" + RootObject(editor).m_Name);
            report.Add("nMovePath\tN_move");
            report.Add("rendNormalCount\t" + normal.Count);
            report.Add("rendAlphaCount\t" + alpha.Count);
            report.Add("rendHairCount\t" + hair.Count);
            report.Add("implantCount\t0");
            report.Add("dynamicBoneCount\t0");
            report.Add("#status\tPASS_ACCESSORY_P4_FRESH_V002");
            File.WriteAllLines(reportTsv, report.ToArray(), new UTF8Encoding(false));
        }

        private static void RequireNoP5(AnimatorEditor editor)
        {
            foreach (MonoBehaviour behaviour in RootBehaviours(editor))
            {
                string className = BehaviourClass(behaviour);
                if (className == "BoneImplantProcess" || className == "DynamicBone")
                    throw new InvalidDataException("Unexpected P5 component: " + className);
            }
        }

        [Plugin]
        public static void AuditAccessoryP5NoneV001(AnimatorEditor editor, string reportTsv)
        {
            RequireNoP5(editor);
            File.WriteAllLines(
                reportTsv,
                new[] { "metric\tvalue", "rootName\t" + RootObject(editor).m_Name, "implantCount\t0", "dynamicBoneCount\t0", "#status\tPASS_ACCESSORY_P5_NOT_APPLICABLE" },
                new UTF8Encoding(false));
        }

        private static void BuildDynamicCore(
            AnimatorEditor editor,
            Unity3dEditor schemaEditor,
            int schemaTypeIndex,
            string dynamicPlanTsv,
            HashSet<string> allowedScopes,
            string reportTsv,
            string status)
        {
            object dynamics = Call("ReadDynamicMappings", dynamicPlanTsv);
            HashSet<string> roots = new HashSet<string>(StringComparer.Ordinal);
            foreach (object dynamicItem in (IEnumerable)dynamics)
            {
                string root = TextField(dynamicItem, "RootPath");
                string scope = TextField(dynamicItem, "ImplantSourcePath");
                if (!allowedScopes.Contains(scope))
                    throw new InvalidDataException("DynamicBone uses an unapproved owner/scope: " + scope);
                if (!roots.Add(root)) throw new InvalidDataException("Duplicate DynamicBone root: " + root);
                Resolve(editor, root);
            }
            if (schemaTypeIndex < 0 || schemaTypeIndex >= schemaEditor.Parser.Cabinet.Types.Count)
                throw new InvalidDataException("Dynamic schema TypeDefinition index is out of range: " + schemaTypeIndex);
            TypeDefinition schemaDefinition = schemaEditor.Parser.Cabinet.Types[schemaTypeIndex];
            if (schemaDefinition.typeId != (int)UnityClassID.MonoBehaviour)
                throw new InvalidDataException("Dynamic schema is not a MonoBehaviour type");
            MonoScript schemaScript = (MonoScript)Call("FindSchemaScript", schemaEditor, "DynamicBone");
            if (schemaScript == null || schemaScript.m_Namespace != "" || schemaScript.m_AssemblyName != "Assembly-CSharp.dll")
                throw new InvalidDataException("DynamicBone schema identity mismatch");
            AssetCabinet targetCabinet = editor.Parser.file;
            MonoScript targetScript = (MonoScript)Call("CreateLocalMonoScriptFromSchema", targetCabinet, schemaScript);
            object[] prepareArguments = new object[] { schemaDefinition, targetCabinet, 4, 0 };
            TypeDefinition targetDefinition = (TypeDefinition)SourceMethod("PrepareTargetDefinition").Invoke(null, prepareArguments);
            int targetClassID1 = (int)prepareArguments[3];
            Call("BindTypeDefinitionToScript", targetCabinet, targetDefinition, targetScript);
            GameObject ownerObject = RootObject(editor);
            List<MonoBehaviour> created = new List<MonoBehaviour>();
            foreach (object dynamicItem in (IEnumerable)dynamics)
            {
                MonoBehaviour behaviour = (MonoBehaviour)Call(
                    "CreateFromSchema", targetDefinition, targetClassID1, targetScript, ownerObject);
                Call("ConfigureDynamicBone", editor, behaviour, dynamicItem);
                created.Add(behaviour);
            }
            editor.Changed = true;
            List<string> report = new List<string>();
            report.Add("dynamicRootPath\tscopePath\tpreSaveComponentPathID\tparameterAuthority");
            int index = 0;
            foreach (object dynamicItem in (IEnumerable)dynamics)
            {
                report.Add(
                    TextField(dynamicItem, "RootPath") + "\t" +
                    TextField(dynamicItem, "ImplantSourcePath") + "\t" +
                    created[index].pathID.ToString(CultureInfo.InvariantCulture) + "\t" +
                    TextField(dynamicItem, "ParameterAuthority"));
                index++;
            }
            report.Add("#status\t" + status);
            File.WriteAllLines(reportTsv, report.ToArray(), new UTF8Encoding(false));
        }

        [Plugin]
        public static void BuildAccessoryDynamicBonesFromSchemaV001(
            AnimatorEditor editor,
            Unity3dEditor schemaEditor,
            int schemaTypeIndex,
            string dynamicPlanTsv,
            string reportTsv)
        {
            RequireNoP5(editor);
            RequireExactNMove(editor, "N_move");
            BuildDynamicCore(
                editor,
                schemaEditor,
                schemaTypeIndex,
                dynamicPlanTsv,
                new HashSet<string>(new[] { "N_move" }, StringComparer.Ordinal),
                reportTsv,
                "PASS_ACCESSORY_SELF_CONTAINED_DYNAMIC_PRESAVE");
        }

        [Plugin]
        public static void BuildAccessoryClothesDynamicBonesFromSchemaV001(
            AnimatorEditor editor,
            Unity3dEditor schemaEditor,
            int schemaTypeIndex,
            string implantMappingTsv,
            string dynamicPlanTsv,
            string reportTsv)
        {
            object implants = Call("ReadMappings", implantMappingTsv);
            Call("VerifiedImplants", editor, implants, true);
            HashSet<string> sources = new HashSet<string>(StringComparer.Ordinal);
            foreach (object implant in (IEnumerable)implants)
                sources.Add(TextField(implant, "SourcePath"));
            BuildDynamicCore(
                editor,
                schemaEditor,
                schemaTypeIndex,
                dynamicPlanTsv,
                sources,
                reportTsv,
                "PASS_ACCESSORY_CLOTHES_DYNAMIC_PRESAVE");
        }

        [Plugin]
        public static void AuditAccessoryDynamicBonesV001(
            AnimatorEditor editor,
            string dynamicPlanTsv,
            string reportTsv)
        {
            object dynamics = Call("ReadDynamicMappings", dynamicPlanTsv);
            Dictionary<string, MonoBehaviour> byRoot = new Dictionary<string, MonoBehaviour>(StringComparer.Ordinal);
            int implants = 0;
            foreach (MonoBehaviour behaviour in RootBehaviours(editor))
            {
                string className = BehaviourClass(behaviour);
                if (className == "BoneImplantProcess") implants++;
                if (className != "DynamicBone") continue;
                UPPtr pointer = Pointer(behaviour.Parser.type, "m_Root");
                if (pointer == null || pointer.Value == null || pointer.Value.asset == null)
                    throw new InvalidDataException("DynamicBone m_Root is unresolved");
                Transform root = Load(pointer.Value.asset) as Transform;
                if (root == null) throw new InvalidDataException("DynamicBone m_Root is not a Transform");
                string path = PathOf(editor, root);
                if (byRoot.ContainsKey(path)) throw new InvalidDataException("Duplicate serialized DynamicBone root: " + path);
                byRoot.Add(path, behaviour);
            }
            if (implants != 0) throw new InvalidDataException("Self-contained accessory route contains BoneImplantProcess");
            int expectedCount = 0;
            foreach (object dynamicItem in (IEnumerable)dynamics)
            {
                string root = TextField(dynamicItem, "RootPath");
                string scope = TextField(dynamicItem, "ImplantSourcePath");
                if (scope != "N_move") throw new InvalidDataException("Self-contained scope is not N_move: " + scope);
                if (!byRoot.ContainsKey(root)) throw new InvalidDataException("DynamicBone root missing after reopen: " + root);
                expectedCount++;
            }
            if (byRoot.Count != expectedCount)
                throw new InvalidDataException("DynamicBone count mismatch expected=" + expectedCount + " actual=" + byRoot.Count);
            List<string> report = new List<string>();
            report.Add("metric\tvalue");
            report.Add("rootName\t" + RootObject(editor).m_Name);
            report.Add("implantCount\t0");
            report.Add("dynamicBoneCount\t" + byRoot.Count);
            report.Add("scope\tN_move");
            report.Add("#status\tPASS_ACCESSORY_SELF_CONTAINED_DYNAMIC_FRESH");
            File.WriteAllLines(reportTsv, report.ToArray(), new UTF8Encoding(false));
        }

        [Plugin]
        public static void AuditAccessoryClothesP5V001(
            AnimatorEditor editor,
            string implantMappingTsv,
            string dynamicPlanTsv,
            string reportTsv)
        {
            if (String.IsNullOrWhiteSpace(dynamicPlanTsv))
                Call("AuditTutorialBoneImplantsV001", editor, implantMappingTsv, reportTsv);
            else
                Call("AuditTutorialP5RuntimeV009", editor, implantMappingTsv, dynamicPlanTsv, reportTsv);
        }
    }
}
