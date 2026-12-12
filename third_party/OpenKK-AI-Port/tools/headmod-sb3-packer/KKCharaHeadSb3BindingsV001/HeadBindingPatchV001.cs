using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using SB3Utility;
using SlimDX;
using UnityPlugin;

namespace KKCharaHeadSb3BindingsV001
{
    public sealed class BindingPattern { public string close; public string open; }
    public sealed class BindingTarget
    {
        public string gameObject;
        public string templateTarget;
        public string mode;
        public BindingPattern[] patterns;
    }
    public sealed class BindingController
    {
        public string name;
        public int patternCount;
        public BindingTarget[] targets;
    }
    public sealed class BindingRecipe
    {
        public string schema;
        public string sourceBundle;
        public string mainRoot;
        public string[] foregroundEyes;
        public BindingController[] controllers;
        public bool monotonicMouthSliders = true;
        public Dictionary<string, string> mouthCloseChannels;
    }

    public static class HeadBindingPatch
    {
        static void Require(bool condition, string message)
        {
            if (!condition) throw new InvalidDataException(message);
        }

        static void Write(string path, object value)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(path)));
            var serializer = new JavaScriptSerializer { MaxJsonLength = int.MaxValue, RecursionLimit = 200 };
            File.WriteAllText(path, serializer.Serialize(value), new System.Text.UTF8Encoding(false));
        }

        static UType Member(UType type, string name)
        {
            var matches = type.Members.Where(m => m.Name == name).ToArray();
            Require(matches.Length == 1, "Expected one member " + name);
            return matches[0];
        }

        static Uarray ArrayField(UType type, string name)
        {
            UType field = Member(type, name);
            var direct = field as Uarray;
            return direct ?? (Uarray)Member(field, "Array");
        }

        static MonoBehaviour Behavior(UnityParser parser, string script, string mainRoot)
        {
            var matches = parser.Cabinet.Components.OfType<MonoBehaviour>().Where(b => HeadBindings.ScriptName(b) == script
                && HeadBindings.GameObjectOf(b) != null && HeadBindings.GameObjectOf(b).m_Name == mainRoot).ToArray();
            Require(matches.Length == 1, "Expected one " + script + " on " + mainRoot);
            return matches[0];
        }

        static GameObject ObjectByName(UnityParser parser, string name)
        {
            var matches = parser.Cabinet.Components.OfType<GameObject>().Where(g => g.m_Name == name).ToArray();
            Require(matches.Length == 1, "Expected one GameObject " + name);
            return matches[0];
        }

        static GameObject TargetObject(UType target)
        {
            UPPtr pointer = (UPPtr)Member(target, "ObjTarget");
            return pointer.Value == null || pointer.Value.asset == null ? null : HeadBindings.GameObjectOf(pointer.Value.asset);
        }

        static UType ExistingTarget(Uarray array, string name)
        {
            var matches = array.Value.Where(t => TargetObject(t) != null && TargetObject(t).m_Name == name).ToArray();
            // Older head packages retain disabled aliases for removed renderer slots.
            // Select the sole active target; reject ambiguous active duplicates.
            if (matches.Length > 1)
            {
                var active = matches.Where(t => ArrayField(t, "PtnSet").Value.Any(p =>
                    ((Uint32)Member(p, "Close")).Value != -1 || ((Uint32)Member(p, "Open")).Value != -1)).ToArray();
                Require(active.Length == 1, "Expected one active target among disabled aliases " + name);
                return active[0];
            }
            Require(matches.Length == 1, "Expected one existing target " + name);
            return matches[0];
        }

        static SkinnedMeshRenderer Renderer(GameObject gameObject)
        {
            var matches = gameObject.m_Component.Where(row => row.Key == UnityClassID.SkinnedMeshRenderer)
                .Select(row => HeadBindings.Load(row.Value.asset) as SkinnedMeshRenderer).ToArray();
            Require(matches.Length == 1 && matches[0] != null, "Expected one renderer on " + gameObject.m_Name);
            return matches[0];
        }

        static UnityPlugin.Mesh Mesh(GameObject gameObject)
        {
            SkinnedMeshRenderer renderer = Renderer(gameObject);
            Require(renderer.m_Mesh != null && renderer.m_Mesh.asset != null, "Target has no Mesh: " + gameObject.m_Name);
            return (UnityPlugin.Mesh)HeadBindings.Load(renderer.m_Mesh.asset);
        }

        // UType.CopyTo can perform pointer remapping/cloning. A serialized value
        // copy preserves the existing local references without those side effects.
        static UType CloneValue(UType source)
        {
            UType result = (UType)source.GetType().GetConstructor(new[] { source.GetType() }).Invoke(new object[] { source });
            long previous = UType.assetStart;
            try
            {
                UType.assetStart = 0;
                using (var stream = new MemoryStream())
                {
                    source.WriteTo(stream);
                    stream.Position = 0;
                    result.LoadFrom(stream);
                }
            }
            finally { UType.assetStart = previous; }
            return result;
        }

        static int ChannelIndex(UnityPlugin.Mesh mesh, string name)
        {
            if (name == null) return -1;
            Require(!string.IsNullOrWhiteSpace(name), "Empty channel name is invalid; use null for disabled");
            var matches = mesh.m_Shapes.channels.Select((c, index) => new { c.name, index }).Where(c => c.name == name).ToArray();
            Require(matches.Length == 1, "Expected exact unique channel " + name + " in " + mesh.m_Name);
            return matches[0].index;
        }

        static void RepairMouthEndpoints(UnityPlugin.Mesh mesh, Uarray patterns, BindingRecipe recipe)
        {
            var channels = mesh.m_Shapes.channels;
            var indices = channels.Select((channel, index) => new { channel.name, index })
                .GroupBy(row => row.name, StringComparer.Ordinal).Where(group => group.Count() == 1)
                .ToDictionary(group => group.Key, group => group.First().index, StringComparer.Ordinal);
            for (int slot = 0; slot < patterns.Value.Length; slot++)
            {
                UType pattern = patterns.Value[slot];
                var close = (Uint32)Member(pattern, "Close");
                int open = ((Uint32)Member(pattern, "Open")).Value;
                string measuredClose;
                if (recipe.mouthCloseChannels != null
                    && recipe.mouthCloseChannels.TryGetValue(slot.ToString(System.Globalization.CultureInfo.InvariantCulture), out measuredClose))
                {
                    int chosen = ChannelIndex(mesh, measuredClose);
                    Require(open >= 0 && chosen >= 0 && chosen != open, "Invalid measured mouth closure at slot " + slot);
                    close.Value = chosen;
                    continue;
                }
                if (open < 0 || open >= channels.Count || close.Value < 0 || close.Value >= channels.Count)
                    continue;
                bool nativeInversion = (slot == 1 || slot == 3 || slot == 4 || slot == 40)
                    && channels[close.Value].name.Split('_').Contains("op");
                if (close.Value != open && !nativeInversion)
                    continue;
                string openName = channels[open].name;
                string paired = string.Join("_", openName.Split('_').Select(token => token == "op" ? "cl" : token));
                int index;
                if (nativeInversion || !indices.TryGetValue(paired, out index) || index == open)
                {
                    Require(indices.TryGetValue("kuti_face.f00_def_cl_0", out index)
                        || indices.TryGetValue("kuti_face.f00_def_cl", out index),
                        "No closed mouth channel for slot " + slot);
                }
                Require(index != open, "No distinct closed mouth channel for slot " + slot);
                close.Value = index;
            }
        }

        static BindingRecipe ReadRecipe(string path)
        {
            var result = new JavaScriptSerializer { MaxJsonLength = int.MaxValue }.Deserialize<BindingRecipe>(File.ReadAllText(path));
            Require(result != null && result.schema == "kkchara.head-bindings-patch.v1", "Unsupported binding recipe");
            Require(!string.IsNullOrWhiteSpace(result.mainRoot), "mainRoot required");
            Require(result.foregroundEyes != null && result.foregroundEyes.Length > 0, "foregroundEyes must have at least one entry");
            Require(result.controllers != null && result.controllers.Length == 3, "Three controllers required");
            string[] names = { "EyebrowCtrl", "EyesCtrl", "MouthCtrl" };
            for (int i = 0; i < names.Length; i++)
            {
                var matches = result.controllers.Where(c => c.name == names[i]).ToArray();
                Require(matches.Length == 1, "Missing or duplicate controller " + names[i]);
                Require(matches[0].patternCount > 0 && matches[0].targets != null && matches[0].targets.Length > 0,
                    "Invalid pattern/target count for " + names[i]);
            }
            return result;
        }

        static long[] Apply(UnityParser parser, BindingRecipe recipe)
        {
            HeadBindings.Hydrate(parser);
            MonoBehaviour foreground = Behavior(parser, "ChaForegroundComponent", recipe.mainRoot);
            MonoBehaviour blend = Behavior(parser, "FaceBlendShape", recipe.mainRoot);
            Uarray oldQueues = ArrayField(foreground.Parser.type, "lstSrqcEyes");
            Require(oldQueues.Value.Length > 0 && oldQueues.Value[0] is UPPtr, "Foreground queue template missing");
            var newQueues = new List<UType>();
            foreach (string name in recipe.foregroundEyes)
            {
                GameObject gameObject = ObjectByName(parser, name);
                var components = parser.Cabinet.Components.OfType<MonoBehaviour>().Where(b => HeadBindings.ScriptName(b) == "SetRenderQueue_Custom"
                    && HeadBindings.GameObjectOf(b) != null && HeadBindings.GameObjectOf(b).pathID == gameObject.pathID).ToArray();
                Require(components.Length == 1, "Expected one live SetRenderQueue_Custom on " + name);
                UPPtr pointer = (UPPtr)CloneValue(oldQueues.Value[0]);
                pointer.Value = new PPtr<UnityPlugin.Object>(components[0], foreground.file);
                newQueues.Add(pointer);
            }
            var replacements = new Dictionary<Uarray, UType[]>();
            foreach (BindingController controller in recipe.controllers)
            {
                Uarray original = ArrayField(Member(blend.Parser.type, controller.name), "FBSTarget");
                var output = new List<UType>();
                var retained = new HashSet<string>(StringComparer.Ordinal);
                foreach (BindingTarget spec in controller.targets)
                {
                    Require(spec.mode == "preserve" || spec.mode == "mapped" || spec.mode == "disabled", "Unknown target mode " + spec.mode);
                    if (spec.templateTarget != null)
                    {
                        Require(!string.IsNullOrWhiteSpace(spec.templateTarget), "templateTarget must be a nonempty existing target name");
                        Require(spec.mode == "mapped", "New target requires mapped mode");
                        Require(!original.Value.Any(t => TargetObject(t) != null && TargetObject(t).m_Name == spec.gameObject),
                            "New target already exists: " + spec.gameObject);
                    }
                    UType source = ExistingTarget(original, spec.templateTarget ?? spec.gameObject);
                    UType target = CloneValue(source);
                    GameObject gameObject = ObjectByName(parser, spec.gameObject);
                    UnityPlugin.Mesh mesh = Mesh(gameObject);
                    ((UPPtr)Member(target, "ObjTarget")).Value = new PPtr<UnityPlugin.Object>(gameObject, blend.file);
                    if (spec.mode != "disabled") Require(retained.Add(spec.gameObject), "Existing target duplicated: " + spec.gameObject);
                    if (spec.mode == "preserve") Require(spec.patterns == null, "Preserved target must not supply patterns");
                    else
                    {
                        Uarray patterns = ArrayField(target, "PtnSet");
                        Require(patterns.Value.Length > 0, "Pattern template missing");
                        if (spec.mode == "mapped") Require(spec.patterns != null && spec.patterns.Length == controller.patternCount,
                            "Pattern mapping length differs from declared count");
                        else Require(spec.patterns == null, "Disabled placeholders cannot supply channel mappings");
                        var values = new UType[controller.patternCount];
                        for (int i = 0; i < values.Length; i++)
                        {
                            UType value = CloneValue(patterns.Value[0]);
                            ((Uint32)Member(value, "Close")).Value = spec.mode == "disabled" ? -1 : ChannelIndex(mesh, spec.patterns[i].close);
                            ((Uint32)Member(value, "Open")).Value = spec.mode == "disabled" ? -1 : ChannelIndex(mesh, spec.patterns[i].open);
                            values[i] = value;
                        }
                        patterns.Value = values;
                    }
                    Uarray finalPatterns = ArrayField(target, "PtnSet");
                    Require(finalPatterns.Value.Length == controller.patternCount,
                        "Target pattern count differs from controller declaration: " + spec.gameObject);
                    if (recipe.monotonicMouthSliders && controller.name == "MouthCtrl"
                        && controller.patternCount == 43 && spec.gameObject == "cf_O_face" && spec.mode != "disabled")
                        RepairMouthEndpoints(mesh, finalPatterns, recipe);
                    foreach (UType pattern in finalPatterns.Value)
                    {
                        int close = ((Uint32)Member(pattern, "Close")).Value;
                        int open = ((Uint32)Member(pattern, "Open")).Value;
                        Require(close >= -1 && close < mesh.m_Shapes.channels.Count
                            && open >= -1 && open < mesh.m_Shapes.channels.Count,
                            "Target pattern has an invalid Mesh channel index: " + spec.gameObject);
                    }
                    output.Add(target);
                }
                string[] currentTargets = original.Value.Select(TargetObject).Where(g => g != null).Select(g => g.m_Name).ToArray();
                var expectedTargets = new HashSet<string>(currentTargets.Concat(controller.targets
                    .Where(t => t.templateTarget != null).Select(t => t.gameObject)));
                Require(expectedTargets.SetEquals(retained), "Every existing controller target must be retained exactly once");
                replacements.Add(original, output.ToArray());
            }
            // Only commit after all references and all channel names resolve.
            oldQueues.Value = newQueues.ToArray();
            foreach (var replacement in replacements) replacement.Key.Value = replacement.Value;
            return new[] { foreground.pathID, blend.pathID };
        }

        static byte[] ComponentBytes(Component raw)
        {
            var pending = raw as NotLoaded;
            if (pending != null && pending.replacement != null) raw = pending.replacement;
            else if (pending != null)
            {
                UnityParser parser = pending.file.Parser;
                Stream source = parser.SourceStream ?? parser.Uncompressed;
                bool owns = source == null;
                if (owns) source = File.OpenRead(parser.FilePath);
                long previous = source.Position;
                try
                {
                    source.Position = pending.offset;
                    byte[] result = new BinaryReader(source).ReadBytes((int)pending.size);
                    Require(result.Length == pending.size, "Short component read");
                    return result;
                }
                finally { if (owns) source.Dispose(); else source.Position = previous; }
            }
            using (var stream = new MemoryStream()) { raw.WriteTo(stream); return stream.ToArray(); }
        }

        static Dictionary<long, byte[]> Snapshot(UnityParser parser)
        {
            return parser.Cabinet.Components.ToArray().ToDictionary(c => c.pathID, ComponentBytes);
        }

        static object Tables(UnityParser parser, BindingRecipe recipe)
        {
            MonoBehaviour blend = Behavior(parser, "FaceBlendShape", recipe.mainRoot);
            return recipe.controllers.Select(controller => new { name = controller.name,
                targets = ArrayField(Member(blend.Parser.type, controller.name), "FBSTarget").Value.Select((target, ti) => {
                    GameObject gameObject = TargetObject(target);
                    UnityPlugin.Mesh mesh = Mesh(gameObject);
                    return new { targetIndex = ti, gameObject = gameObject.m_Name, pathID = gameObject.pathID, meshPathID = mesh.pathID,
                        patterns = ArrayField(target, "PtnSet").Value.Select((p, index) => {
                            int close = ((Uint32)Member(p, "Close")).Value, open = ((Uint32)Member(p, "Open")).Value;
                            return new { index = index, close = close, open = open,
                                closeName = close >= 0 && close < mesh.m_Shapes.channels.Count ? mesh.m_Shapes.channels[close].name : null,
                                openName = open >= 0 && open < mesh.m_Shapes.channels.Count ? mesh.m_Shapes.channels[open].name : null };
                        }).ToArray() };
                }).ToArray() }).ToArray();
        }

        [Plugin]
        public static void PatchHeadBindingsV001(UnityParser parser, string recipePath, string reportPath)
        {
            try
            {
                BindingRecipe recipe = ReadRecipe(recipePath);
                Require(StringComparer.OrdinalIgnoreCase.Equals(Path.GetFullPath(parser.FilePath), Path.GetFullPath(recipe.sourceBundle)), "Recipe source mismatch");
                HeadBindings.Hydrate(parser);
                var before = Snapshot(parser);
                long[] allowed = Apply(parser, recipe);
                var after = Snapshot(parser);
                Require(before.Keys.OrderBy(x => x).SequenceEqual(after.Keys.OrderBy(x => x)), "Component inventory changed");
                long[] changed = before.Where(pair => !pair.Value.SequenceEqual(after[pair.Key])).Select(pair => pair.Key).ToArray();
                Require(changed.All(id => allowed.Contains(id)), "A component outside the two authorized MonoBehaviours changed");
                Write(reportPath, new { status = "PATCHED_HEAD_BINDINGS_V001", source = parser.FilePath,
                    authorizedMonoBehaviours = allowed, changedComponents = changed, unchangedComponents = before.Count - changed.Length,
                    foregroundEyes = recipe.foregroundEyes, controllers = Tables(parser, recipe) });
                Report.ReportLog("PATCHED_HEAD_BINDINGS_V001 " + reportPath);
            }
            catch (Exception error)
            {
                Write(reportPath, new { status = "FAILED_HEAD_BINDINGS_PATCH_V001", exception = error.ToString() });
                Report.ReportLog(error.ToString());
                throw;
            }
        }

        [Plugin]
        public static void AuditHeadBindingsV001(UnityParser parser, UnityParser baseline, string recipePath, string reportPath)
        {
            try
            {
                BindingRecipe recipe = ReadRecipe(recipePath);
                Require(StringComparer.OrdinalIgnoreCase.Equals(Path.GetFullPath(baseline.FilePath), Path.GetFullPath(recipe.sourceBundle)), "Audit baseline mismatch");
                HeadBindings.Hydrate(baseline); HeadBindings.Hydrate(parser);
                var original = Snapshot(baseline);
                long[] allowed = Apply(baseline, recipe);
                var expected = Snapshot(baseline);
                var actual = Snapshot(parser);
                Require(expected.Keys.OrderBy(x => x).SequenceEqual(actual.Keys.OrderBy(x => x)), "Component inventory changed after reopen");
                long[] mismatch = expected.Where(pair => !pair.Value.SequenceEqual(actual[pair.Key])).Select(pair => pair.Key).ToArray();
                long[] changed = original.Where(pair => !pair.Value.SequenceEqual(actual[pair.Key])).Select(pair => pair.Key).ToArray();
                var normals = KKCharaHeadSb3V001.HeadMorphNormalAudit.Inspect(parser);
                bool pass = mismatch.Length == 0 && changed.All(id => allowed.Contains(id)) && normals.anomalousFrames == 0;
                Write(reportPath, new { status = pass ? "PASS_HEAD_BINDINGS_V001" : "FAIL_HEAD_BINDINGS_V001",
                    source = parser.FilePath, baseline = baseline.FilePath, authorizedMonoBehaviours = allowed,
                    changedComponents = changed, mismatchedExpectedComponents = mismatch,
                    unchangedComponents = original.Count - changed.Length, blendShapeDeltaNormals = normals,
                    controllers = Tables(parser, recipe) });
                Require(normals.anomalousFrames == 0, "Invalid blendshape deltaNormal in " + normals.anomalousFrames
                    + " reopened frame(s); see blendShapeDeltaNormals.failures in " + reportPath);
                Require(pass, "Fresh reopen did not match the exact recipe-only change");
                Report.ReportLog("PASS_HEAD_BINDINGS_V001 " + reportPath);
            }
            catch (Exception error)
            {
                Report.ReportLog(error.ToString());
                if (!File.Exists(reportPath)) Write(reportPath, new { status = "FAIL_HEAD_BINDINGS_V001", exception = error.ToString() });
                throw;
            }
        }

        static Dictionary<uint, BlendShapeVertex> Shape(UnityPlugin.Mesh mesh, string name)
        {
            MeshBlendShapeChannel channel = mesh.m_Shapes.channels.Single(c => c.name == name);
            Require(channel.frameCount == 1, "Expected one-frame comparison shape " + name);
            MeshBlendShape shape = mesh.m_Shapes.shapes[channel.frameIndex];
            return mesh.m_Shapes.vertices.Skip((int)shape.firstVertex).Take((int)shape.vertexCount).ToDictionary(v => v.index);
        }

        static Vector3 Difference(Dictionary<uint, BlendShapeVertex> shape, uint index, int field)
        {
            BlendShapeVertex vertex;
            if (!shape.TryGetValue(index, out vertex)) return Vector3.Zero;
            return field == 0 ? vertex.vertex : field == 1 ? vertex.normal : vertex.tangent;
        }

        [Plugin]
        public static void InspectMizukiEyeDeltasV001(UnityParser parser, string reportPath)
        {
            HeadBindings.Hydrate(parser);
            MonoBehaviour behavior = Behavior(parser, "FaceBlendShape", "p_cf_head_00");
            UType target = ExistingTarget(ArrayField(Member(behavior.Parser.type, "EyesCtrl"), "FBSTarget"), "cf_O_face");
            UnityPlugin.Mesh mesh = Mesh(TargetObject(target));
            string referenceName = "eye_face.f21_special";
            var reference = Shape(mesh, referenceName);
            string[] names = { referenceName, "eye_face.f33", "eye_face.f34", "eye_face.f35", "eye_face.f36", "eye_face.f37", "eye_face.f38" };
            var comparisons = names.Select(name => {
                var current = Shape(mesh, name);
                var indices = reference.Keys.Concat(current.Keys).Distinct().ToArray();
                float[] maxima = new float[3]; int moved = 0, unequalPositions = 0;
                foreach (uint index in indices)
                {
                    if (Difference(current, index, 0).LengthSquared() > 0) moved++;
                    if (Difference(reference, index, 0) != Difference(current, index, 0)) unequalPositions++;
                    for (int f = 0; f < 3; f++) maxima[f] = Math.Max(maxima[f], (Difference(reference, index, f) - Difference(current, index, f)).Length());
                }
                return new { name = name, records = current.Count, movedVertices = moved,
                    maximumDeltaLength = current.Count == 0 ? 0 : current.Values.Max(v => v.vertex.Length()),
                    unequalPositionVertices = unequalPositions, positionsExactlyEqualToReference = unequalPositions == 0,
                    maximumPositionDifference = maxima[0], maximumNormalDifference = maxima[1], maximumTangentDifference = maxima[2] };
            }).ToArray();
            var patterns = ArrayField(target, "PtnSet").Value.Select((pattern, index) => {
                int close = ((Uint32)Member(pattern, "Close")).Value, open = ((Uint32)Member(pattern, "Open")).Value;
                return new { index = index, close = close, open = open,
                    closeName = close >= 0 && close < mesh.m_Shapes.channels.Count ? mesh.m_Shapes.channels[close].name : null,
                    openName = open >= 0 && open < mesh.m_Shapes.channels.Count ? mesh.m_Shapes.channels[open].name : null };
            }).ToArray();
            Write(reportPath, new { status = "INSPECTED_MIZUKI_EYE_DELTAS_V001", source = parser.FilePath,
                meshPathID = mesh.pathID, meshVertices = mesh.m_VertexData.m_VertexCount,
                reference = referenceName, comparison = "Full indexed position/normal/tangent delta vectors; absent sparse records treated as zero",
                shapes = comparisons, eyesPatterns = patterns });
            Report.ReportLog("INSPECTED_MIZUKI_EYE_DELTAS_V001 " + reportPath);
        }
    }
}
