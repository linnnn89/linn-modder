using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Text;
using SB3Utility;
using UnityPlugin;

namespace KKCharaTutorialP42LifecycleV002
{
    public static class TutorialP42Lifecycle
    {
        private sealed class Binding
        {
            public string AssetId;
            public string AssetKind;
            public string OwnerPath;
            public string ComponentClass;
            public string FieldName;
            public string Mode;
            public List<string> RendererPaths;
        }

        private sealed class AssetContract
        {
            public string AssetId;
            public string AssetKind;
            public string OwnerPath;
            public readonly List<Binding> Bindings = new List<Binding>();
        }

        private sealed class SkinAudit
        {
            public string RendererPath;
            public long RendererPathId;
            public string RendererClass;
            public long MeshPathId;
            public string RootBonePath;
            public int BoneCount;
            public int BindPoseCount;
            public int BoneHashCount;
            public int VertexCount;
            public int ZeroWeightVertexCount;
            public int InvalidBoneIndexCount;
        }

        private static readonly Dictionary<string, string[]> RendererVectorFields =
            new Dictionary<string, string[]>(StringComparer.Ordinal)
            {
                {
                    "ChaClothesComponent",
                    new[] { "rendNormal01", "rendNormal02", "rendAlpha01", "rendAlpha02" }
                },
                {
                    "ChaAccessoryComponent",
                    new[] { "rendNormal", "rendAlpha", "rendHair" }
                },
                {
                    "ChaCustomHairComponent",
                    new[] { "rendHair", "rendAccessory" }
                }
            };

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

        private static string BehaviourClass(MonoBehaviour behaviour)
        {
            MonoScript script = AssetCabinet.LoadMonoScript(behaviour);
            if (script == null)
                throw new InvalidDataException("MonoScript unresolved for MonoBehaviour PathID=" + behaviour.pathID);
            return script.m_ClassName;
        }

        private static Transform ResolveTransform(AnimatorEditor editor, string path)
        {
            string canonical = path.Trim().Trim('/');
            if (editor != null && editor.Frames != null && editor.Frames.Count > 0 &&
                editor.Frames[0].m_GameObject.instance != null &&
                editor.Frames[0].m_GameObject.instance.m_Name == canonical)
                return editor.Frames[0];
            int id = editor.GetFrameIdByPath(canonical);
            if (id < 0) throw new InvalidDataException("Transform path not found: " + canonical);
            return editor.Frames[id];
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

        private static string PathOf(AnimatorEditor editor, Transform transform)
        {
            if (transform == null) throw new InvalidDataException("Cannot resolve path for null Transform");
            return editor.GetTransformPath(transform).Trim('/');
        }

        private static Transform OwnerTransform(Component component)
        {
            GameObject owner = null;
            UnityPlugin.SkinnedMeshRenderer skinned = component as UnityPlugin.SkinnedMeshRenderer;
            UnityPlugin.MeshRenderer renderer = component as UnityPlugin.MeshRenderer;
            MonoBehaviour behaviour = component as MonoBehaviour;
            if (skinned != null) owner = skinned.m_GameObject.instance;
            else if (renderer != null) owner = renderer.m_GameObject.instance;
            if (behaviour != null) owner = behaviour.m_GameObject.instance;
            if (owner == null) throw new InvalidDataException("Component has no resolved GameObject owner");
            Transform transform = owner.FindLinkedComponent(UnityClassID.Transform);
            if (transform == null) throw new InvalidDataException("Component owner has no Transform");
            return transform;
        }

        private static MonoBehaviour ResolveBehaviour(
            AnimatorEditor editor,
            string ownerPath,
            string className)
        {
            Transform ownerTransform = ResolveTransform(editor, ownerPath);
            GameObject owner = ownerTransform.m_GameObject.instance;
            if (owner == null) throw new InvalidDataException("Owner GameObject unresolved: " + ownerPath);
            MonoBehaviour found = null;
            foreach (KeyValuePair<UnityClassID, PPtr<Component>> pair in owner.m_Component)
            {
                if (pair.Key != UnityClassID.MonoBehaviour || pair.Value.asset == null) continue;
                MonoBehaviour behaviour = Load(pair.Value.asset) as MonoBehaviour;
                if (behaviour == null || BehaviourClass(behaviour) != className) continue;
                if (found != null)
                    throw new InvalidDataException("Multiple " + className + " components at " + ownerPath);
                found = behaviour;
            }
            if (found == null)
                throw new InvalidDataException("Missing template component " + className + " at " + ownerPath);
            return found;
        }

        private static Component ResolveRenderer(AnimatorEditor editor, string path)
        {
            Transform transform = ResolveTransform(editor, path);
            GameObject owner = transform.m_GameObject.instance;
            if (owner == null) throw new InvalidDataException("Renderer GameObject unresolved: " + path);
            Component skinned = owner.FindLinkedComponent(UnityClassID.SkinnedMeshRenderer);
            Component mesh = owner.FindLinkedComponent(UnityClassID.MeshRenderer);
            if (skinned != null && mesh != null && skinned != mesh)
                throw new InvalidDataException("Ambiguous Renderer components at " + path);
            Component result = skinned ?? mesh;
            if (result == null) throw new InvalidDataException("No Renderer component at " + path);
            if (result.file != editor.Parser.file)
                throw new InvalidDataException("Renderer is not local to the current file: " + path);
            return result;
        }

        private static UType DirectMember(UType type, string name)
        {
            if (type == null) return null;
            foreach (UType member in type.Members)
                if (member.Name == name) return member;
            return null;
        }

        private static Uarray VectorArray(UType type, string fieldName)
        {
            UClass vector = DirectMember(type, fieldName) as UClass;
            if (vector == null || vector.Members.Count == 0 || !(vector.Members[0] is Uarray))
                throw new InvalidDataException("Missing Renderer vector field " + fieldName);
            return (Uarray)vector.Members[0];
        }

        private static UType NewArrayElement(Uarray array)
        {
            if (array.Members.Count < 2) throw new InvalidDataException("Array has no element prototype");
            UType prototype = array.Members[1];
            ConstructorInfo constructor = prototype.GetType().GetConstructor(new[] { prototype.GetType() });
            if (constructor == null)
                throw new MissingMethodException(prototype.GetType().FullName, ".ctor(copy)");
            return (UType)constructor.Invoke(new object[] { prototype });
        }

        private static void SetRendererVector(
            MonoBehaviour behaviour,
            string fieldName,
            IList<Component> renderers)
        {
            Uarray array = VectorArray(behaviour.Parser.type, fieldName);
            array.Value = new UType[renderers.Count];
            for (int index = 0; index < renderers.Count; index++)
            {
                UPPtr pointer = NewArrayElement(array) as UPPtr;
                if (pointer == null)
                    throw new InvalidDataException(fieldName + " element is not a Renderer PPtr");
                pointer.Value = new PPtr<UnityPlugin.Object>(renderers[index], behaviour.file);
                array.Value[index] = pointer;
            }
        }

        private static List<Component> ReadRendererVector(
            MonoBehaviour behaviour,
            string fieldName)
        {
            List<Component> result = new List<Component>();
            foreach (UType raw in VectorArray(behaviour.Parser.type, fieldName).Value)
            {
                UPPtr pointer = raw as UPPtr;
                if (pointer == null || pointer.Value == null || pointer.Value.asset == null)
                    throw new InvalidDataException("Unresolved Renderer PPtr in " + fieldName);
                Component renderer = Load(pointer.Value.asset);
                if (!(renderer is UnityPlugin.MeshRenderer) && !(renderer is UnityPlugin.SkinnedMeshRenderer))
                    throw new InvalidDataException("Non-Renderer PPtr in " + fieldName);
                result.Add(renderer);
            }
            return result;
        }

        private static bool AllowedField(string componentClass, string fieldName)
        {
            string[] fields;
            if (!RendererVectorFields.TryGetValue(componentClass, out fields)) return false;
            foreach (string value in fields)
                if (value == fieldName) return true;
            return false;
        }

        private static List<string> SplitPaths(string raw)
        {
            List<string> result = new List<string>();
            HashSet<string> unique = new HashSet<string>(StringComparer.Ordinal);
            if (String.IsNullOrWhiteSpace(raw)) return result;
            foreach (string value in raw.Split(';'))
            {
                string path = value.Trim().Trim('/');
                if (path.Length == 0) continue;
                if (path.IndexOf("PathID", StringComparison.OrdinalIgnoreCase) >= 0)
                    throw new InvalidDataException("Plan must contain paths, not copied PathIDs: " + path);
                if (!unique.Add(path)) throw new InvalidDataException("Duplicate renderer path: " + path);
                result.Add(path);
            }
            return result;
        }

        private static List<Binding> ReadPlan(string planTsv)
        {
            List<Binding> result = new List<Binding>();
            HashSet<string> keys = new HashSet<string>(StringComparer.Ordinal);
            foreach (string raw in File.ReadAllLines(planTsv))
            {
                string line = raw;
                string routing = raw.TrimStart();
                if (routing.Trim().Length == 0 || routing.StartsWith("#", StringComparison.Ordinal) ||
                    routing.StartsWith("assetId\t", StringComparison.Ordinal)) continue;
                string[] columns = line.Split('\t');
                if (columns.Length != 7)
                    throw new InvalidDataException("P4.2 plan requires 7 TSV columns: " + line);
                Binding item = new Binding();
                item.AssetId = columns[0].Trim();
                item.AssetKind = columns[1].Trim().ToUpperInvariant();
                item.OwnerPath = columns[2].Trim().Trim('/');
                item.ComponentClass = columns[3].Trim();
                item.FieldName = columns[4].Trim();
                item.Mode = columns[5].Trim().ToUpperInvariant();
                item.RendererPaths = SplitPaths(columns[6]);
                if (item.AssetId.Length == 0 || item.OwnerPath.Length == 0)
                    throw new InvalidDataException("Empty assetId or ownerPath in plan");
                if (!AllowedField(item.ComponentClass, item.FieldName))
                    throw new InvalidDataException("Unsupported component field " + item.ComponentClass + "." + item.FieldName);
                if (item.Mode != "SET" && item.Mode != "CLEAR")
                    throw new InvalidDataException("Mode must be SET or CLEAR for " + item.AssetId);
                if (item.Mode == "SET" && item.RendererPaths.Count == 0)
                    throw new InvalidDataException("SET requires at least one Renderer path for " + item.AssetId);
                if (item.Mode == "CLEAR" && item.RendererPaths.Count != 0)
                    throw new InvalidDataException("CLEAR must have an empty Renderer path column for " + item.AssetId);
                string key = item.AssetId + "\n" + item.ComponentClass + "\n" + item.FieldName;
                if (!keys.Add(key))
                    throw new InvalidDataException("Duplicate component field binding: " + key.Replace('\n', '/'));
                result.Add(item);
            }
            if (result.Count == 0) throw new InvalidDataException("No P4.2 lifecycle bindings supplied");
            ValidatePlanContracts(result);
            return result;
        }

        private static Dictionary<string, AssetContract> GroupContracts(List<Binding> bindings)
        {
            Dictionary<string, AssetContract> result = new Dictionary<string, AssetContract>(StringComparer.Ordinal);
            foreach (Binding item in bindings)
            {
                AssetContract contract;
                if (!result.TryGetValue(item.AssetId, out contract))
                {
                    contract = new AssetContract
                    {
                        AssetId = item.AssetId,
                        AssetKind = item.AssetKind,
                        OwnerPath = item.OwnerPath
                    };
                    result.Add(item.AssetId, contract);
                }
                if (contract.AssetKind != item.AssetKind || contract.OwnerPath != item.OwnerPath)
                    throw new InvalidDataException("One assetId must use one kind and owner: " + item.AssetId);
                contract.Bindings.Add(item);
            }
            return result;
        }

        private static HashSet<string> FieldsFor(AssetContract contract, string className)
        {
            HashSet<string> fields = new HashSet<string>(StringComparer.Ordinal);
            foreach (Binding item in contract.Bindings)
                if (item.ComponentClass == className) fields.Add(item.FieldName);
            return fields;
        }

        private static void RequireCompleteFields(AssetContract contract, string className)
        {
            HashSet<string> actual = FieldsFor(contract, className);
            string[] expected = RendererVectorFields[className];
            if (actual.Count != expected.Length)
                throw new InvalidDataException("Incomplete " + className + " Renderer-vector plan for " + contract.AssetId);
            foreach (string field in expected)
                if (!actual.Contains(field))
                    throw new InvalidDataException("Missing explicit " + className + "." + field + " for " + contract.AssetId);
        }

        private static Binding FindBinding(AssetContract contract, string className, string fieldName)
        {
            foreach (Binding item in contract.Bindings)
                if (item.ComponentClass == className && item.FieldName == fieldName) return item;
            return null;
        }

        private static void ValidatePlanContracts(List<Binding> bindings)
        {
            foreach (AssetContract contract in GroupContracts(bindings).Values)
            {
                HashSet<string> classes = new HashSet<string>(StringComparer.Ordinal);
                foreach (Binding item in contract.Bindings) classes.Add(item.ComponentClass);
                if (contract.AssetKind == "CLOTHES")
                {
                    if (classes.Count != 1 || !classes.Contains("ChaClothesComponent"))
                        throw new InvalidDataException("CLOTHES requires only ChaClothesComponent: " + contract.AssetId);
                    RequireCompleteFields(contract, "ChaClothesComponent");
                    Binding normal = FindBinding(contract, "ChaClothesComponent", "rendNormal01");
                    if (normal == null || normal.Mode != "SET")
                        throw new InvalidDataException("CLOTHES requires rendNormal01 SET: " + contract.AssetId);
                }
                else if (contract.AssetKind == "ACCESSORY")
                {
                    if (classes.Count != 1 || !classes.Contains("ChaAccessoryComponent"))
                        throw new InvalidDataException("ACCESSORY requires only ChaAccessoryComponent: " + contract.AssetId);
                    RequireCompleteFields(contract, "ChaAccessoryComponent");
                    Binding normal = FindBinding(contract, "ChaAccessoryComponent", "rendNormal");
                    if (normal == null || normal.Mode != "SET")
                        throw new InvalidDataException("ACCESSORY requires rendNormal SET: " + contract.AssetId);
                }
                else if (contract.AssetKind == "HAIR_ACCESSORY")
                {
                    if (!classes.Contains("ChaAccessoryComponent") || classes.Count > 2 ||
                        (classes.Count == 2 && !classes.Contains("ChaCustomHairComponent")))
                        throw new InvalidDataException("HAIR_ACCESSORY requires ChaAccessory and optional ChaCustomHair: " + contract.AssetId);
                    RequireCompleteFields(contract, "ChaAccessoryComponent");
                    Binding normal = FindBinding(contract, "ChaAccessoryComponent", "rendNormal");
                    if (normal == null || normal.Mode != "SET")
                        throw new InvalidDataException("HAIR_ACCESSORY requires ChaAccessory.rendNormal SET: " + contract.AssetId);
                    if (classes.Contains("ChaCustomHairComponent"))
                    {
                        RequireCompleteFields(contract, "ChaCustomHairComponent");
                        HashSet<string> lifecyclePaths = new HashSet<string>(StringComparer.Ordinal);
                        foreach (Binding item in contract.Bindings)
                            if (item.ComponentClass == "ChaAccessoryComponent")
                                foreach (string path in item.RendererPaths) lifecyclePaths.Add(path);
                        foreach (Binding item in contract.Bindings)
                            if (item.ComponentClass == "ChaCustomHairComponent")
                                foreach (string path in item.RendererPaths)
                                    if (!lifecyclePaths.Contains(path))
                                        throw new InvalidDataException("Hair appearance Renderer is not owned by ChaAccessory lifecycle: " + path);
                    }
                }
                else if (contract.AssetKind == "NATIVE_HAIR")
                {
                    if (classes.Count != 1 || !classes.Contains("ChaCustomHairComponent"))
                        throw new InvalidDataException("NATIVE_HAIR requires only ChaCustomHairComponent: " + contract.AssetId);
                    RequireCompleteFields(contract, "ChaCustomHairComponent");
                    Binding hair = FindBinding(contract, "ChaCustomHairComponent", "rendHair");
                    if (hair == null || hair.Mode != "SET")
                        throw new InvalidDataException("NATIVE_HAIR requires rendHair SET: " + contract.AssetId);
                }
                else
                {
                    throw new InvalidDataException("Unknown assetKind " + contract.AssetKind + " for " + contract.AssetId);
                }
            }
        }

        private static void RequireScriptClosure(MonoBehaviour behaviour, string expectedClass)
        {
            MonoScript script = AssetCabinet.LoadMonoScript(behaviour);
            if (script == null || behaviour.m_MonoScript.m_FileID != 0 ||
                script.m_ClassName != expectedClass || script.m_AssemblyName != "Assembly-CSharp.dll")
                throw new InvalidDataException("MonoScript closure mismatch for " + expectedClass);
            if (behaviour.file != script.file)
                throw new InvalidDataException("MonoScript is not local for " + expectedClass);
            if (behaviour.pathID == 0 || script.pathID == 0)
                throw new InvalidDataException("Zero PathID for " + expectedClass + " component/script");
        }

        private static void RequireRendererOwnedBy(
            AnimatorEditor editor,
            string ownerPath,
            Component renderer)
        {
            Transform expectedOwner = ResolveTransform(editor, ownerPath);
            Transform current = OwnerTransform(renderer);
            while (current != null)
            {
                if (current == expectedOwner) return;
                current = current.Parent;
            }
            throw new InvalidDataException("Renderer is outside component owner " + ownerPath + ": " +
                PathOf(editor, OwnerTransform(renderer)));
        }

        private static SkinAudit AuditRenderer(AnimatorEditor editor, Component renderer)
        {
            SkinAudit audit = new SkinAudit();
            audit.RendererPath = PathOf(editor, OwnerTransform(renderer));
            audit.RendererPathId = renderer.pathID;
            audit.RendererClass = renderer.GetType().Name;
            if (renderer.pathID == 0) throw new InvalidDataException("Renderer has zero PathID: " + audit.RendererPath);
            UnityPlugin.SkinnedMeshRenderer skinned = renderer as UnityPlugin.SkinnedMeshRenderer;
            if (skinned == null) return audit;
            UnityPlugin.Mesh mesh = skinned.m_Mesh == null ? null : Load(skinned.m_Mesh.asset) as UnityPlugin.Mesh;
            if (mesh == null) throw new InvalidDataException("SkinnedMeshRenderer mesh unresolved: " + audit.RendererPath);
            if (mesh.file != renderer.file || mesh.pathID == 0)
                throw new InvalidDataException("SkinnedMeshRenderer mesh is not a local nonzero asset: " + audit.RendererPath);
            audit.MeshPathId = mesh.pathID;
            Transform rootBone = skinned.m_RootBone == null ? null : Load(skinned.m_RootBone.asset) as Transform;
            if (rootBone == null) throw new InvalidDataException("SkinnedMeshRenderer rootBone unresolved: " + audit.RendererPath);
            audit.RootBonePath = PathOf(editor, rootBone);
            audit.BoneCount = skinned.m_Bones.Count;
            audit.BindPoseCount = mesh.m_BindPose.Count;
            audit.BoneHashCount = mesh.m_BoneNameHashes.Count;
            audit.VertexCount = mesh.m_Skin.Count;
            if (audit.BoneCount == 0 || audit.BoneCount != audit.BindPoseCount)
                throw new InvalidDataException("bones/bindposes mismatch: " + audit.RendererPath +
                    " bones=" + audit.BoneCount + " bindposes=" + audit.BindPoseCount + " hashes=" + audit.BoneHashCount);
            foreach (PPtr<Transform> bonePointer in skinned.m_Bones)
            {
                Transform bone = bonePointer == null ? null : Load(bonePointer.asset) as Transform;
                if (bone == null) throw new InvalidDataException("Unresolved palette bone: " + audit.RendererPath);
            }
            for (int vertex = 0; vertex < mesh.m_Skin.Count; vertex++)
            {
                BoneInfluence influence = mesh.m_Skin[vertex];
                double sum = 0.0;
                for (int slot = 0; slot < influence.weight.Length; slot++)
                {
                    float weight = influence.weight[slot];
                    if (weight > 0.0f)
                    {
                        sum += weight;
                        if (influence.boneIndex[slot] < 0 || influence.boneIndex[slot] >= audit.BoneCount)
                            audit.InvalidBoneIndexCount++;
                    }
                }
                if (sum <= 0.000001) audit.ZeroWeightVertexCount++;
            }
            if (audit.ZeroWeightVertexCount != 0 || audit.InvalidBoneIndexCount != 0)
                throw new InvalidDataException("Invalid skin weights for " + audit.RendererPath +
                    " zeroWeight=" + audit.ZeroWeightVertexCount + " badIndex=" + audit.InvalidBoneIndexCount);
            return audit;
        }

        private static List<string> ValidateAgainstPlan(
            AnimatorEditor editor,
            List<Binding> bindings,
            string status)
        {
            List<string> rows = new List<string>();
            rows.Add("assetId\tassetKind\townerPath\tcomponentClass\tcomponentPathID\tmonoScriptPathID\tfieldName\tmode\tarrayIndex\trendererPath\trendererPathID\trendererClass\tmeshPathID\trootBonePath\tboneCount\tbindPoseCount\tboneHashCount\tvertexCount\tzeroWeightVertexCount\tinvalidBoneIndexCount");
            foreach (Binding item in bindings)
            {
                MonoBehaviour behaviour = ResolveBehaviour(editor, item.OwnerPath, item.ComponentClass);
                RequireScriptClosure(behaviour, item.ComponentClass);
                MonoScript script = AssetCabinet.LoadMonoScript(behaviour);
                List<Component> actual = ReadRendererVector(behaviour, item.FieldName);
                if (actual.Count != item.RendererPaths.Count)
                    throw new InvalidDataException("Renderer array length mismatch for " + item.AssetId + "." + item.FieldName);
                if (actual.Count == 0)
                {
                    rows.Add(item.AssetId + "\t" + item.AssetKind + "\t" + item.OwnerPath + "\t" +
                        item.ComponentClass + "\t" + behaviour.pathID + "\t" + script.pathID + "\t" +
                        item.FieldName + "\t" + item.Mode + "\t-1\t<empty>\t0\t<none>\t0\t<none>\t0\t0\t0\t0\t0\t0");
                    continue;
                }
                for (int index = 0; index < actual.Count; index++)
                {
                    string actualPath = PathOf(editor, OwnerTransform(actual[index]));
                    if (actualPath != item.RendererPaths[index])
                        throw new InvalidDataException("Ordered Renderer path mismatch for " + item.AssetId + "." + item.FieldName +
                            " expected=" + item.RendererPaths[index] + " actual=" + actualPath);
                    RequireRendererOwnedBy(editor, item.OwnerPath, actual[index]);
                    SkinAudit skin = AuditRenderer(editor, actual[index]);
                    rows.Add(item.AssetId + "\t" + item.AssetKind + "\t" + item.OwnerPath + "\t" +
                        item.ComponentClass + "\t" + behaviour.pathID + "\t" + script.pathID + "\t" +
                        item.FieldName + "\t" + item.Mode + "\t" + index + "\t" + skin.RendererPath + "\t" +
                        skin.RendererPathId + "\t" + skin.RendererClass + "\t" + skin.MeshPathId + "\t" +
                        (skin.RootBonePath ?? "<none>") + "\t" + skin.BoneCount + "\t" + skin.BindPoseCount + "\t" +
                        skin.BoneHashCount + "\t" + skin.VertexCount + "\t" + skin.ZeroWeightVertexCount + "\t" +
                        skin.InvalidBoneIndexCount);
                }
            }
            rows.Add("#pathIdPolicy\tCURRENT_FILE_EXACT_PATH_RESOLUTION_NO_DONOR_PATHID_CONSTANTS");
            rows.Add("#hairFallContract\tHAIR_ACCESSORY_REQUIRES_CHAACCESSORY_RENDNORMAL;_CHACUSTOMHAIR_IS_OPTIONAL_APPEARANCE");
            rows.Add("#skinGate\tROOTBONE_RESOLVED_BONES_BINDPOSE_MATCH_POSITIVE_WEIGHT_VALID_INDICES;_BONE_HASH_COUNT_RECORDED_DIAGNOSTIC_ONLY");
            rows.Add("#status\t" + status);
            return rows;
        }

        private static void WriteRows(string reportTsv, List<string> rows)
        {
            File.WriteAllLines(reportTsv, rows.ToArray(), new UTF8Encoding(false));
        }

        [Plugin]
        public static void BindTutorialP42LifecycleV002(
            AnimatorEditor editor,
            string planTsv,
            string reportTsv)
        {
            List<Binding> bindings = ReadPlan(planTsv);
            foreach (Binding item in bindings)
            {
                MonoBehaviour behaviour = ResolveBehaviour(editor, item.OwnerPath, item.ComponentClass);
                RequireScriptClosure(behaviour, item.ComponentClass);
                List<Component> renderers = new List<Component>();
                foreach (string path in item.RendererPaths)
                {
                    Component renderer = ResolveRenderer(editor, path);
                    RequireRendererOwnedBy(editor, item.OwnerPath, renderer);
                    renderers.Add(renderer);
                }
                SetRendererVector(behaviour, item.FieldName, renderers);
            }
            editor.Changed = true;
            WriteRows(reportTsv, ValidateAgainstPlan(editor, bindings, "PASS_P42_LIFECYCLE_BOUND_PRESAVE"));
        }

        [Plugin]
        public static void BindTutorialP42LifecycleByRootNameV002(
            UnityParser parser,
            string rootName,
            string planTsv,
            string reportTsv)
        {
            BindTutorialP42LifecycleV002(
                OpenVirtualAnimatorByRootName(parser, rootName), planTsv, reportTsv);
        }

        [Plugin]
        public static void AuditTutorialP42LifecycleV002(
            AnimatorEditor editor,
            string planTsv,
            string reportTsv)
        {
            List<Binding> bindings = ReadPlan(planTsv);
            WriteRows(reportTsv, ValidateAgainstPlan(editor, bindings, "PASS_P42_LIFECYCLE_FRESH_REOPEN"));
        }

        [Plugin]
        public static void AuditTutorialP42LifecycleByRootNameV002(
            UnityParser parser,
            string rootName,
            string planTsv,
            string reportTsv)
        {
            AuditTutorialP42LifecycleV002(
                OpenVirtualAnimatorByRootName(parser, rootName), planTsv, reportTsv);
        }

        [Plugin]
        public static void WriteTutorialP42LifecycleInventoryV002(
            AnimatorEditor editor,
            string reportTsv)
        {
            List<string> rows = new List<string>();
            rows.Add("ownerPath\tcomponentClass\tcomponentPathID\tmonoScriptPathID\tfieldName\tarrayIndex\trendererPath\trendererPathID\trendererClass\tstatus");
            int knownComponentCount = 0;
            int rendererReferenceCount = 0;
            foreach (Transform frame in editor.Frames)
            {
                GameObject owner = frame.m_GameObject.instance;
                if (owner == null) continue;
                foreach (KeyValuePair<UnityClassID, PPtr<Component>> pair in owner.m_Component)
                {
                    if (pair.Key != UnityClassID.MonoBehaviour || pair.Value.asset == null) continue;
                    MonoBehaviour behaviour = Load(pair.Value.asset) as MonoBehaviour;
                    if (behaviour == null) continue;
                    string className = BehaviourClass(behaviour);
                    string[] fields;
                    if (!RendererVectorFields.TryGetValue(className, out fields)) continue;
                    knownComponentCount++;
                    RequireScriptClosure(behaviour, className);
                    MonoScript script = AssetCabinet.LoadMonoScript(behaviour);
                    string ownerPath = PathOf(editor, frame);
                    foreach (string field in fields)
                    {
                        List<Component> renderers = ReadRendererVector(behaviour, field);
                        if (renderers.Count == 0)
                        {
                            rows.Add(ownerPath + "\t" + className + "\t" + behaviour.pathID + "\t" + script.pathID +
                                "\t" + field + "\t-1\t<empty>\t0\t<none>\tEMPTY");
                            continue;
                        }
                        for (int index = 0; index < renderers.Count; index++)
                        {
                            rendererReferenceCount++;
                            string rendererPath = PathOf(editor, OwnerTransform(renderers[index]));
                            rows.Add(ownerPath + "\t" + className + "\t" + behaviour.pathID + "\t" + script.pathID +
                                "\t" + field + "\t" + index + "\t" + rendererPath + "\t" + renderers[index].pathID +
                                "\t" + renderers[index].GetType().Name + "\tLOCAL_RESOLVED");
                        }
                    }
                }
            }
            rows.Add("#knownLifecycleComponentCount\t" + knownComponentCount);
            rows.Add("#rendererReferenceCount\t" + rendererReferenceCount);
            rows.Add("#status\tPASS_P42_LIFECYCLE_INVENTORY");
            WriteRows(reportTsv, rows);
        }

        [Plugin]
        public static void WriteTutorialP42LifecycleInventoryByRootNameV002(
            UnityParser parser,
            string rootName,
            string reportTsv)
        {
            WriteTutorialP42LifecycleInventoryV002(
                OpenVirtualAnimatorByRootName(parser, rootName), reportTsv);
        }
    }
}
