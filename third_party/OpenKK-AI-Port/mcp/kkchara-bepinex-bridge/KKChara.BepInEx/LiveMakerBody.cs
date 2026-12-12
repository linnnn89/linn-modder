using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Text;
using UnityEngine;

namespace KKChara.BepInEx
{
    [Serializable] public sealed class MakerBodyVector { public float x, y, z; }
    [Serializable] public sealed class MakerBodyModifier
    {
        public string bone; public float length;
        public MakerBodyVector scale, position, rotation;
    }
    [Serializable] public sealed class MakerBodyBaseline
    {
        public string bone, path;
        public int location;
        public bool hasBaseline;
        public float[] scaleBaseline, positionBaseline, rotationBaseline;
        public float[] finalScale, finalPosition, finalRotation;
    }
    [Serializable] public sealed class MakerBodyState
    {
        public string schema = "kkchara.maker-body-state.v1";
        public string nativeSnapshot, abmxJson;
        public float[] body, face;
        public int typeBone, coordinate, frame;
        public float bustSoftness, bustWeight;
        public bool pushupPresent, braOverride, topOverride;
        public int settledSamples;
        public bool finalFrame;
        public string rigCapture;
        public float[] heelValues;
        public string cameraEffectsJson;
        public MakerBodyBaseline[] baselines;
    }
    public sealed partial class LiveMakerControl
    {
        private static void RefreshSkin(ChaControl cha)
        {
            cha.AddUpdateCMBodyColorFlags(true,true,false,false,false,false);
            cha.ChangeSettingSkinGlossPower(); cha.CreateBodyTexture();
        }

        private static Type BodyRuntimeType(string name)
        {
            foreach (var assembly in AppDomain.CurrentDomain.GetAssemblies())
            {
                if (assembly.GetName().Name != "KKChara") continue;
                var type = assembly.GetType(name); if (type != null) return type;
            }
            // Different installed core assembly names are supported, but ambiguous types are not.
            Type found = null;
            foreach (var assembly in AppDomain.CurrentDomain.GetAssemblies())
            {
                var type = assembly.GetType(name); if (type == null) continue;
                if (found != null) throw new InvalidOperationException("Ambiguous runtime type: " + name);
                found = type;
            }
            if (found == null) throw new InvalidOperationException("Missing KKLive core type: " + name);
            return found;
        }
        private static object BodyField(object value, string name)
        {
            var field = value.GetType().GetField(name, InstanceMembers);
            if (field == null) throw new InvalidOperationException("Missing ABMX baseline field: " + name);
            return field.GetValue(value);
        }
        private static float[] BodyQuaternion(Quaternion q) { return new[] { q.x, q.y, q.z, q.w }; }
        private static MakerBodyVector BodyVector(object value)
        {
            return new MakerBodyVector { x = (float)BodyField(value, "x"), y = (float)BodyField(value, "y"), z = (float)BodyField(value, "z") };
        }
        private static Component PushupController(ChaControl cha)
        {
            var type = Type.GetType("KK_Plugins.Pushup+PushupController, KK_Pushup");
            return type == null ? null : cha.gameObject.GetComponent(type);
        }
        private static void NativeBust(ChaControl cha)
        {
            var controller = PushupController(cha); if (controller == null) return;
            foreach (var name in new[] { "CurrentBraData", "CurrentTopData" })
            {
                var data = controller.GetType().GetProperty(name).GetValue(controller, null);
                if (data == null) continue;
                data.GetType().GetProperty("EnablePushup").SetValue(data, false, null);
                data.GetType().GetProperty("UseAdvanced").SetValue(data, false, null);
            }
            foreach (var name in new[] { "BaseData", "LoadedBaseData" })
            {
                var data = controller.GetType().GetField(name).GetValue(controller); if (data == null) continue;
                data.GetType().GetProperty("Softness").SetValue(data, cha.chaFile.custom.body.bustSoftness, null);
                data.GetType().GetProperty("Weight").SetValue(data, cha.chaFile.custom.body.bustWeight, null);
            }
        }
        private static MakerBodyState ReadBody(ChaControl cha)
        {
            var state = new MakerBodyState {
                body = (float[])cha.chaFile.custom.body.shapeValueBody.Clone(),
                face = (float[])cha.chaFile.custom.face.shapeValueFace.Clone(),
                typeBone = cha.chaFile.custom.body.typeBone, coordinate = (int)cha.fileStatus.coordinateType,
                bustSoftness = cha.chaFile.custom.body.bustSoftness, bustWeight = cha.chaFile.custom.body.bustWeight,
                frame = Time.frameCount
            };
            var compat = BodyRuntimeType("KKChara.BepInEx.ExternalPluginCompatibility");
            var modifiers = compat.GetMethod("ReadAbmxModifiers", BindingFlags.Public | BindingFlags.Static)
                .Invoke(null, new object[] { cha, false });
            var serialized = new List<MakerBodyModifier>();
            foreach (var modifier in (IEnumerable)modifiers)
                serialized.Add(new MakerBodyModifier { bone = (string)BodyField(modifier, "bone"), length = (float)BodyField(modifier, "length"),
                    scale = BodyVector(BodyField(modifier, "scale")), position = BodyVector(BodyField(modifier, "position")),
                    rotation = BodyVector(BodyField(modifier, "rotation")) });
            state.abmxJson = SerializeDto(serialized.ToArray());
            var rows = new List<MakerBodyBaseline>();
            foreach (var component in cha.GetComponentsInChildren<Component>(true))
            {
                if (component == null || component.GetType().FullName != "KKABMX.Core.BoneController") continue;
                var method = component.GetType().GetMethod("GetAllModifiers", Type.EmptyTypes);
                var all = method != null ? (IEnumerable)method.Invoke(component, null)
                    : (IEnumerable)component.GetType().GetProperty("Modifiers").GetValue(component, null);
                foreach (var modifier in all)
                {
                    var type = modifier.GetType();
                    var bone = (Transform)type.GetProperty("BoneTransform").GetValue(modifier, null);
                    if (bone == null) continue;
                    rows.Add(new MakerBodyBaseline {
                        bone = (string)type.GetProperty("BoneName").GetValue(modifier, null), path = HPath(bone),
                        location = Convert.ToInt32(type.GetProperty("BoneLocation").GetValue(modifier, null)),
                        hasBaseline = (bool)BodyField(modifier, "_hasBaseline"),
                        scaleBaseline = Values((Vector3)BodyField(modifier, "_sclBaseline")),
                        positionBaseline = Values((Vector3)BodyField(modifier, "_posBaseline")),
                        rotationBaseline = BodyQuaternion((Quaternion)BodyField(modifier, "_rotBaseline")),
                        finalScale = Values(bone.localScale), finalPosition = Values(bone.localPosition),
                        finalRotation = BodyQuaternion(bone.localRotation)
                    });
                }
            }
            state.baselines = rows.ToArray();
            var pushup = PushupController(cha);
            state.pushupPresent = pushup != null;
            if (pushup != null)
            {
                foreach (var name in new[] { "CurrentBraData", "CurrentTopData" })
                {
                    var data = pushup.GetType().GetProperty(name).GetValue(pushup, null);
                    var active = data != null && ((bool)data.GetType().GetProperty("EnablePushup").GetValue(data, null)
                        || (bool)data.GetType().GetProperty("UseAdvanced").GetValue(data, null));
                    if (name == "CurrentBraData") state.braOverride = active; else state.topOverride = active;
                }
            }
            return state;
        }
        private IEnumerator BodyCommand(LiveMakerRequest q, LiveMakerResponse result, ChaControl cha)
        {
            try
            {
                if (q.coordinate < 0 || q.coordinate != (int)cha.fileStatus.coordinateType)
                    throw new InvalidOperationException("Body operations require the exact active coordinate.");
                if (q.action == "body-apply")
                {
                    if (string.IsNullOrEmpty(q.jobPath) || !Path.IsPathRooted(q.jobPath)
                        || new FileInfo(q.jobPath).Length > 1024 * 1024)
                        throw new InvalidOperationException("Absolute body command JSON of at most 1 MiB required.");
                    var bytes = File.ReadAllBytes(q.jobPath);
                    if (!string.Equals(Hash(bytes), q.jobSha256, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidOperationException("Body command checksum differs.");
                    var type = BodyRuntimeType("KKChara.BepInEx.LiveCommandDocument");
                    var command = JsonUtility.FromJson(Encoding.UTF8.GetString(bytes), type);
                    foreach (var field in type.GetFields())
                        if (field.Name.StartsWith("apply", StringComparison.Ordinal)
                            && field.Name != "applyBody" && field.Name != "applyBodySettings" && field.Name != "applyAbmx"
                            && (bool)field.GetValue(command))
                            throw new InvalidOperationException("Body endpoint cannot write " + field.Name);
                    var bridge = BodyRuntimeType("KKChara.BepInEx.LiveBridge");
                    bridge.GetMethod("ValidateCommand", BindingFlags.Static | BindingFlags.NonPublic).Invoke(null, new[] { command });
                    bridge.GetMethod("ApplyCommand", BindingFlags.Static | BindingFlags.NonPublic).Invoke(null, new object[] { cha, command });
                    if (q.nativeBust) NativeBust(cha);
                }
            }
            catch (Exception error) { result.message = error.ToString(); }
            if (result.message != null) yield break;
            for (int i = 0; i < 8; i++) yield return null;
            yield return new WaitForEndOfFrame();
            if (q.action == "body-final-state")
            {
                try { CaptureFinalState(q, result, cha); }
                catch (Exception error) { result.message = error.ToString(); }
                yield break;
            }
            // Native breast/glute dynamics settle after slider changes. Never fit their transient motion.
            SkinnedMeshRenderer skin = null;
            foreach (var renderer in cha.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                if (renderer.name == "o_body_a") skin = renderer;
            Mesh baked = null; Vector3[] previous = null; int stable = 0, samples = 0;
            float deadline = Time.realtimeSinceStartup + 5f;
            if (skin == null) { result.message = "Native body renderer missing."; yield break; }
            baked = new Mesh();
            while (stable < 3 && Time.realtimeSinceStartup < deadline)
            {
                bool failed = false;
                try
                {
                    skin.BakeMesh(baked); var vertices = baked.vertices; float maximum = 0;
                    if (previous != null && previous.Length == vertices.Length)
                        for (int i = 0; i < vertices.Length; i++) maximum = Mathf.Max(maximum, (vertices[i] - previous[i]).sqrMagnitude);
                    stable = previous != null && maximum < 1e-12f ? stable + 1 : 0;
                    previous = vertices; samples++;
                }
                catch (Exception error) { result.message = error.ToString(); failed = true; }
                if (failed) break;
                for (int i = 0; i < 4; i++) yield return null;
                yield return new WaitForEndOfFrame();
            }
            UnityEngine.Object.Destroy(baked);
            if (result.message != null) yield break;
            if (stable < 3) { result.message = "Body geometry did not settle in 5 seconds; use a static T-pose."; yield break; }
            try
            {
                if (Character(q) != cha || q.coordinate != (int)cha.fileStatus.coordinateType)
                    throw new InvalidOperationException("Maker body identity/coordinate changed while settling.");
                var state = ReadBody(cha);
                state.settledSamples = samples;
                if (!string.IsNullOrEmpty(q.path))
                {
                    if (!Path.IsPathRooted(q.path) || !q.path.EndsWith(".json", StringComparison.OrdinalIgnoreCase))
                        throw new InvalidOperationException("New absolute JSON capture path required.");
                    if (File.Exists(q.path) || !Directory.Exists(Path.GetDirectoryName(q.path)))
                        throw new InvalidOperationException("Body output must be new and its parent must exist.");
                    var folder = Path.Combine(Path.GetDirectoryName(q.path), Path.GetFileNameWithoutExtension(q.path) + "-native");
                    if (Directory.Exists(folder)) throw new InvalidOperationException("Native capture already exists.");
                    Directory.CreateDirectory(folder);
                    // Capture the actual final Maker frame. CanonicalPoseScope would erase residual joint rotations.
                    BodyRuntimeType("KKChara.BepInEx.NativeBodySnapshot").GetMethod("Export", BindingFlags.Public | BindingFlags.Static)
                        .Invoke(null, new object[] { cha, "o_body_a", folder, "snapshot.json", "Maker-final-frame" });
                    state.nativeSnapshot = Path.Combine(folder, "snapshot.json");
                    var bytes = Encoding.UTF8.GetBytes(SerializeDto(state));
                    WriteNew(q.path, bytes); result.outputPath = q.path; result.sha256 = Hash(bytes);
                }
                else if (q.action == "body-capture") throw new InvalidOperationException("Body capture requires an output path.");
                result.bodyState = state;
            }
            catch (Exception error) { result.message = error.ToString(); }
        }
    }
}
