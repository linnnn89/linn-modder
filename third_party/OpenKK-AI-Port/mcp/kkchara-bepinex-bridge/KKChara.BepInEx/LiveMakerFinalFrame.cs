using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Text;
using UnityEngine;

namespace KKChara.BepInEx
{
    [Serializable] public sealed class MakerCameraEffect
    {
        public string type;
        public bool enabled;
    }
    public sealed partial class LiveMakerControl
    {
        private IEnumerator LoadCardCommand(LiveMakerRequest q, LiveMakerResponse result, ChaControl cha)
        {
            MakerPoseInfo original = null;
            string catalogHash = null;
            float originalTime = 0;
            bool restore = false;
            try
            {
                // A standing animation can populate foot rotations while ABMX
                // samples its neutral baseline. Use Maker's native T-pose only
                // during a full load; restore the user's pose after callbacks.
                var snapshot = new LiveMakerResponse(); FillPose(snapshot, cha, true);
                original = snapshot.pose; originalTime = snapshot.normalizedTime;
                catalogHash = snapshot.poseCatalogSha256;
                MakerPoseInfo neutral = null;
                foreach (var pose in snapshot.poses)
                    if (pose.asset == "tpose" && pose.state == "tpose")
                    {
                        if (neutral != null && neutral.bundle != pose.bundle)
                            throw new InvalidOperationException("Ambiguous native T-pose resource.");
                        if (neutral == null) neutral = pose;
                    }
                if (original == null || neutral == null)
                    throw new InvalidOperationException("Native pose preservation requires current pose and T-pose.");
                SetPose(new LiveMakerRequest { poseId = neutral.id, expectedPoseCatalogSha256 = catalogHash, normalizedTime = 0 });
                restore = true;
            }
            catch (Exception error) { result.message = error.ToString(); }
            if (result.message == null)
            {
                for (int i = 0; i < 8; i++) yield return null;
                try { Load(q, cha); result.nativeLoadInvoked = true; }
                catch (Exception error) { result.message = error.ToString(); }
                for (int i = 0; i < 12; i++) yield return null;
                float deadline = Time.realtimeSinceStartup + 20;
                while (cha != null && !cha.loadEnd && Time.realtimeSinceStartup < deadline) yield return null;
                yield return new WaitForEndOfFrame();
                // The ABMX coroutine may finish after the native loadEnd flag.
                int stable = 0;
                while (cha != null && stable < 3 && Time.realtimeSinceStartup < deadline)
                {
                    bool ready = cha.loadEnd;
                    foreach (var component in cha.GetComponents<Component>())
                        if (component != null && component.GetType().FullName == "KKABMX.Core.BoneController")
                            ready &= object.Equals(BodyField(component, "_baselineKnown"), true);
                    stable = ready ? stable + 1 : 0;
                    yield return new WaitForEndOfFrame();
                }
                if (stable < 3) result.message = "Native load/ABMX baseline did not finish in 20 seconds.";
            }
            if (restore)
            {
                try { SetPose(new LiveMakerRequest { poseId = original.id, expectedPoseCatalogSha256 = catalogHash, normalizedTime = originalTime }); }
                catch (Exception error) { result.message = "Pose restoration failed: " + error; }
            }
        }

        // Read-only diagnostics for animated runtime poses. This endpoint makes no
        // settled-geometry claim and is never used by the body fitting endpoints.
        private static void CaptureFinalState(LiveMakerRequest q, LiveMakerResponse result, ChaControl cha)
        {
            if (Character(q) != cha || q.coordinate != (int)cha.fileStatus.coordinateType)
                throw new InvalidOperationException("Final-frame character/coordinate changed.");
            if (string.IsNullOrEmpty(q.path) || !Path.IsPathRooted(q.path)
                || !q.path.EndsWith(".json", StringComparison.OrdinalIgnoreCase)
                || File.Exists(q.path) || !Directory.Exists(Path.GetDirectoryName(q.path)))
                throw new InvalidOperationException("New absolute final-frame JSON path required.");
            var state = ReadBody(cha);
            state.finalFrame = true;
            var effects = new List<MakerCameraEffect>();
            foreach (var effect in MainCamera().GetComponents<Behaviour>())
                if (effect != null) effects.Add(new MakerCameraEffect { type = effect.GetType().FullName, enabled = effect.enabled });
            state.cameraEffectsJson = SerializeDto(effects.ToArray());
            foreach (var component in cha.GetComponents<Component>())
            {
                if (component == null || component.GetType().FullName != "Stiletto.HeelInfo") continue;
                var names = new[] { "LegAngle", "AnkleAngle", "ToesAngle", "Height", "ShoeScaleX", "ShoeScaleY", "ShoeScaleZ",
                    "ShoeAngle", "ShoeTranslateY", "ShoeTranslateZ", "ShoeShearY", "ShoeShearZ" };
                state.heelValues = new float[names.Length];
                for (int i = 0; i < names.Length; i++)
                {
                    var value = (float)component.GetType().GetProperty(names[i]).GetValue(component, null);
                    state.heelValues[i] = i < 3 ? Mathf.DeltaAngle(0, value) : value;
                }
            }
            if (!string.IsNullOrEmpty(q.rendererPath))
            {
                if (q.expectedRendererInstanceId == 0 || q.expectedMeshInstanceId == 0)
                    throw new InvalidOperationException("Renderer and mesh identity guards required.");
                var capture = BodyRuntimeType("KKChara.BepInEx.LiveRigCapture");
                var pathOf = capture.GetMethod("PathOf", BindingFlags.Public | BindingFlags.Static);
                SkinnedMeshRenderer selected = null;
                foreach (var renderer in cha.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                    if ((string)pathOf.Invoke(null, new object[] { renderer.transform }) == q.rendererPath)
                    {
                        if (selected != null) throw new InvalidOperationException("Ambiguous renderer path.");
                        selected = renderer;
                    }
                if (selected == null || selected.GetInstanceID() != q.expectedRendererInstanceId
                    || selected.sharedMesh == null || selected.sharedMesh.GetInstanceID() != q.expectedMeshInstanceId)
                    throw new InvalidOperationException("Final-frame renderer/mesh identity differs.");
                if (selected.sharedMesh.vertexCount > 250000)
                    throw new InvalidOperationException("Final-frame capture exceeds 250000 vertices.");
                state.rigCapture = Path.Combine(Path.GetDirectoryName(q.path), Path.GetFileNameWithoutExtension(q.path) + "-rig.json");
                if (File.Exists(state.rigCapture)) throw new IOException("Rig output already exists.");
                var json = (string)capture.GetMethod("CaptureJson", BindingFlags.Public | BindingFlags.Static)
                    .Invoke(null, new object[] { cha, selected, q.requestId, true });
                WriteNew(state.rigCapture, Encoding.UTF8.GetBytes(json));
            }
            if (Time.frameCount != state.frame) throw new InvalidOperationException("Final-frame capture crossed a frame boundary.");
            var bytes = Encoding.UTF8.GetBytes(SerializeDto(state));
            WriteNew(q.path, bytes);
            result.bodyState = state; result.outputPath = q.path; result.sha256 = Hash(bytes);
        }
    }
}
