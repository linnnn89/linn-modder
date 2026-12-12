using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using SB3Utility;
using UnityPlugin;

namespace KKCharaHeadSb3BindingsV001
{
    public static class HeadBindings
    {
        static readonly HashSet<string> TargetClasses = new HashSet<string>(new[] {
            "FaceBlendShape", "ChaForegroundComponent", "SetRenderQueue_Custom"
        }, StringComparer.Ordinal);

        public static Component Load(Component component)
        {
            var pending = component as NotLoaded;
            if (pending == null) return component;
            if (pending.replacement != null) return pending.replacement;
            if (pending.classID2 == UnityClassID.MonoBehaviour)
            {
                var behavior = new MonoBehaviour(pending.file, pending.pathID, pending.classID1, pending.classID2);
                UnityParser parser = pending.file.Parser;
                Stream stream = parser.SourceStream ?? parser.Uncompressed;
                bool owns = stream == null;
                if (owns) stream = File.OpenRead(parser.FilePath);
                long previous = stream.Position;
                try { stream.Position = pending.offset; behavior.LoadFrom(stream); }
                finally { if (owns) stream.Dispose(); else stream.Position = previous; }
                pending.file.ReplaceSubfile(pending.file.Components.IndexOf(pending), behavior, pending);
                return behavior;
            }
            return pending.file.LoadComponent(pending.pathID);
        }

        public static void Hydrate(UnityParser parser)
        {
            foreach (Component raw in parser.Cabinet.Components.ToArray())
                if (raw.classID2 == UnityClassID.MonoBehaviour) Load(raw);
            foreach (Component raw in parser.Cabinet.Components.ToArray())
                if (raw.classID1 == UnityClassID.GameObject || raw.classID1 == UnityClassID.Transform
                    || raw.classID1 == UnityClassID.SkinnedMeshRenderer || raw.classID1 == UnityClassID.Mesh) Load(raw);
        }

        public static string ScriptName(MonoBehaviour behavior)
        {
            MonoScript script = AssetCabinet.LoadMonoScript(behavior);
            return script == null ? null : script.m_ClassName;
        }

        public static GameObject GameObjectOf(Component raw)
        {
            Component component = Load(raw);
            var direct = component as GameObject;
            if (direct != null) return direct;
            var linked = component as LinkedByGameObject;
            return linked == null || linked.m_GameObject == null || linked.m_GameObject.asset == null
                ? null : Load(linked.m_GameObject.asset) as GameObject;
        }

        public static string GameObjectPath(GameObject gameObject)
        {
            if (gameObject == null) return null;
            Transform transform = gameObject.FindLinkedComponent(UnityClassID.Transform);
            if (transform == null) return gameObject.m_Name;
            var parts = new List<string>();
            var seen = new HashSet<long>();
            while (transform != null && seen.Add(transform.pathID))
            {
                GameObject current = GameObjectOf(transform);
                parts.Add(current == null ? "<unresolved>" : current.m_Name);
                transform = (object)transform.Parent as Transform;
            }
            parts.Reverse();
            return string.Join("/", parts);
        }

        public static object DescribeComponent(Component raw)
        {
            if (raw == null) return null;
            Component component = Load(raw);
            if (component == null) return null;
            GameObject gameObject = GameObjectOf(component);
            var behavior = component as MonoBehaviour;
            var mesh = component as UnityPlugin.Mesh;
            var renderer = component as SkinnedMeshRenderer;
            return new { pathID = component.pathID, pathIDText = component.pathID.ToString(),
                classID = component.classID().ToString(), runtimeType = component.GetType().Name,
                scriptClass = behavior == null ? null : ScriptName(behavior),
                gameObjectName = gameObject == null ? null : gameObject.m_Name,
                gameObjectPathID = gameObject == null ? (long?)null : gameObject.pathID,
                gameObjectPath = GameObjectPath(gameObject), meshName = mesh == null ? null : mesh.m_Name,
                rendererMeshPathID = renderer == null || renderer.m_Mesh == null ? (long?)null : renderer.m_Mesh.m_PathID,
                associatedRenderers = gameObject == null ? new object[0] : gameObject.m_Component
                    .Where(row => row.Key == UnityClassID.SkinnedMeshRenderer).Select(row => {
                        var linkedRenderer = Load(row.Value.asset) as SkinnedMeshRenderer;
                        return (object)new { pathID = row.Value.m_PathID,
                            meshPathID = linkedRenderer == null || linkedRenderer.m_Mesh == null ? (long?)null : linkedRenderer.m_Mesh.m_PathID };
                    }).ToArray() };
        }

        public static object DescribePointer(UPPtr pointer)
        {
            if (pointer.Value == null) return new { fileID = 0, pathID = 0L, target = (object)null, valueMissing = true };
            Component target = pointer.Value.asset;
            if (target == null && pointer.Value.m_FileID == 0 && pointer.Value.m_PathID != 0)
                pointer.file.findComponent.TryGetValue(pointer.Value.m_PathID, out target);
            return new { fileID = pointer.Value.m_FileID, pathID = pointer.Value.m_PathID,
                pathIDText = pointer.Value.m_PathID.ToString(), target = DescribeComponent(target),
                valueMissing = false };
        }

        static string TypeName(UType type)
        {
            var cls = type as UClass;
            if (cls != null) return cls.ClassName;
            var pointer = type as UPPtr;
            if (pointer != null) return pointer.TypeString;
            if (type is Uarray) return "Array";
            return type.GetType().Name;
        }

        static void Walk(UType type, string path, List<object> rows)
        {
            var array = type as Uarray;
            var pointer = type as UPPtr;
            var cls = type as UClass;
            object value = null;
            if (pointer != null) value = DescribePointer(pointer);
            else if (array != null) value = array.Value == null ? (int?)null : array.Value.Length;
            else if (cls != null && cls.ClassName == "string") value = cls.GetString();
            else
            {
                FieldInfo field = type.GetType().GetField("Value", BindingFlags.Public | BindingFlags.Instance);
                if (field != null) value = field.GetValue(type);
            }
            rows.Add(new { path = path, name = type.Name, type = TypeName(type),
                runtimeType = type.GetType().Name, needsAlignment = type.NeedsAlignment, value = value });
            if (array != null)
            {
                // Members describe size and element templates. Value contains the
                // actual serialized elements, whose order must not be guessed.
                if (array.Value != null) for (int i = 0; i < array.Value.Length; i++)
                    Walk(array.Value[i], path + "[" + i + "]", rows);
            }
            else foreach (UType member in type.Members) Walk(member, path + "." + member.Name, rows);
        }

        public static List<object> ExportTypeTree(UType type)
        {
            var rows = new List<object>();
            Walk(type, string.IsNullOrEmpty(type.Name) ? "$" : type.Name, rows);
            return rows;
        }

        [Plugin]
        public static void InspectHeadBindingsV001(UnityParser parser, string reportPath)
        {
            Hydrate(parser);
            var behaviors = parser.Cabinet.Components.OfType<MonoBehaviour>().ToArray();
            var selected = behaviors.Where(b => TargetClasses.Contains(ScriptName(b))).ToArray();
            var renderers = parser.Cabinet.Components.OfType<SkinnedMeshRenderer>().ToArray();
            var meshes = parser.Cabinet.Components.OfType<UnityPlugin.Mesh>().ToArray();
            var objects = parser.Cabinet.Components.OfType<GameObject>().ToArray();
            var report = new {
                schema = "kkchara.head-bindings-inspection.v1", status = "INSPECTED_HEAD_BINDINGS_V001", source = parser.FilePath,
                summary = new { monoBehaviours = behaviors.Length, selectedMonoBehaviours = selected.Length,
                    selectedClasses = selected.GroupBy(ScriptName).ToDictionary(g => g.Key, g => g.Count()),
                    gameObjects = objects.Length, renderers = renderers.Length, meshes = meshes.Length },
                monoBehaviourInventory = behaviors.Select(b => DescribeComponent(b)).ToArray(),
                monoBehaviours = selected.Select(b => new { className = ScriptName(b), pathID = b.pathID,
                    gameObjectName = GameObjectOf(b) == null ? null : GameObjectOf(b).m_Name,
                    gameObjectPathID = GameObjectOf(b) == null ? (long?)null : GameObjectOf(b).pathID,
                    gameObjectPath = GameObjectPath(GameObjectOf(b)), typeTree = ExportTypeTree(b.Parser.type) }).ToArray(),
                gameObjects = objects.Select(g => new { name = g.m_Name, pathID = g.pathID, path = GameObjectPath(g),
                    components = g.m_Component.Select(row => new { classID = row.Key.ToString(), fileID = row.Value.m_FileID,
                        pathID = row.Value.m_PathID, target = DescribeComponent(row.Value.asset) }).ToArray(),
                    setRenderQueueCustom = behaviors.Where(b => ScriptName(b) == "SetRenderQueue_Custom"
                        && GameObjectOf(b) != null && GameObjectOf(b).pathID == g.pathID)
                        .Select(b => new { pathID = b.pathID, gameObjectPath = GameObjectPath(g) }).ToArray() }).ToArray(),
                renderers = renderers.Select(r => new { pathID = r.pathID, gameObjectName = GameObjectOf(r).m_Name,
                    gameObjectPath = GameObjectPath(GameObjectOf(r)), meshFileID = r.m_Mesh.m_FileID, meshPathID = r.m_Mesh.m_PathID,
                    materialPointers = r.m_Materials.Select(p => new { fileID = p.m_FileID, pathID = p.m_PathID }).ToArray(),
                    blendShapeWeights = r.m_BlendShapeWeights.ToArray() }).ToArray(),
                meshes = meshes.Select(m => new { name = m.m_Name, pathID = m.pathID, vertices = m.m_VertexData.m_VertexCount,
                    submeshes = m.m_SubMeshes.Count,
                    channels = m.m_Shapes.channels.Select((c, index) => new { index = index, name = c.name,
                        nameHash = c.nameHash, frameIndex = c.frameIndex, frameCount = c.frameCount }).ToArray(),
                    fullWeights = m.m_Shapes.fullWeights.ToArray(),
                    usedByRendererPathIDs = renderers.Where(r => r.m_Mesh.m_FileID == 0 && r.m_Mesh.m_PathID == m.pathID).Select(r => r.pathID).ToArray() }).ToArray()
            };
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(reportPath)));
            var serializer = new JavaScriptSerializer { MaxJsonLength = int.MaxValue, RecursionLimit = 200 };
            File.WriteAllText(reportPath, serializer.Serialize(report), new System.Text.UTF8Encoding(false));
            Report.ReportLog("INSPECTED_HEAD_BINDINGS_V001 " + reportPath);
        }
    }
}
