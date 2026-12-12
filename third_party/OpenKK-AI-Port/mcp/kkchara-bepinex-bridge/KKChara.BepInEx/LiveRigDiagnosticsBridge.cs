using System;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEngine;

namespace KKChara.BepInEx
{
    // Fields are populated by Unity JsonUtility, rather than direct C# assignment.
#pragma warning disable 0649
    [Serializable]
    internal sealed class LiveRigCommand
    {
        public string schema, requestId, createdAtUtc, action, character, rendererPath;
        public int expectedRendererInstanceId, expectedMeshInstanceId, expectedBoneInstanceId, boneIndex = -1;
        public bool includeGeometry = true;
        public float[] position, rotation, scale, bindpose;
        public float ttlSeconds = 15;
    }
#pragma warning restore 0649

    [Serializable]
    internal sealed class LiveRigResponse
    {
        public string schema = "kkchara.live-rig-response.v1";
        public string requestId, action, status, message, capturePath, respondedAtUtc;
        public string pluginVersion = Plugin.Version;
        public bool previewActive;
    }

    // Shares KKLive's existing DLL and filesystem transport. No evaluation of code,
    // no network listener, and no mutation of native/shared bone transforms.
    internal sealed class LiveRigDiagnosticsBridge : IDisposable
    {
        private readonly string _root;
        private readonly Action<string> _log;
        private float _nextScan;
        private Preview _preview;
        private string _lastRestore = string.Empty;

        private sealed class Preview
        {
            public SkinnedMeshRenderer renderer;
            public Mesh originalMesh, temporaryMesh;
            public Transform originalBone;
            public GameObject proxy;
            public int boneIndex;
            public string requestId, character;
            public float expiresAt;
            public float restoreRetryAfter;
        }

        public LiveRigDiagnosticsBridge(string liveDirectory, Action<string> log)
        {
            _root = Path.Combine(liveDirectory, "rig");
            _log = log;
            foreach (var name in new[] { "requests", "responses", "processed", "rejected", "captures" })
                Directory.CreateDirectory(Path.Combine(_root, name));
        }

        public void Tick(bool enabled)
        {
            if (!enabled) { if (_preview != null) Restore("live-disabled"); return; }
            if (_preview != null && Time.realtimeSinceStartup >= _preview.restoreRetryAfter
                && (Time.realtimeSinceStartup >= _preview.expiresAt
                || _preview.renderer == null || _preview.originalMesh == null
                || (_preview.renderer.sharedMesh != (_preview.temporaryMesh != null
                    ? _preview.temporaryMesh : _preview.originalMesh))))
                Restore("timeout-or-target-changed");
            if (Time.realtimeSinceStartup < _nextScan) return;
            _nextScan = Time.realtimeSinceStartup + .2f;
            var files = Directory.GetFiles(Path.Combine(_root, "requests"), "*.json");
            Array.Sort(files, StringComparer.Ordinal);
            if (files.Length > 0) Process(files[0]);
        }

        private static bool ValidId(string value)
        {
            try { return new System.Guid(value).ToString("D") == value; }
            catch { return false; }
        }

        private void Process(string input)
        {
            string id = Path.GetFileNameWithoutExtension(input);
            if (!ValidId(id)) { Reject(input, "invalid-filename"); return; }
            string processed = Path.Combine(Path.Combine(_root, "processed"), id + ".json");
            string responsePath = Path.Combine(Path.Combine(_root, "responses"), id + ".json");
            // A request ID is single-use. Never replay an already processed preview.
            if (File.Exists(processed) || File.Exists(responsePath)) { Reject(input, "already-processed"); return; }
            var response = new LiveRigResponse { requestId = id, status = "error", capturePath = string.Empty };
            try
            {
                File.Move(input, processed);
                if (new FileInfo(processed).Length > 65536) throw new InvalidOperationException("Request exceeds 64 KiB.");
                var command = JsonUtility.FromJson<LiveRigCommand>(File.ReadAllText(processed));
                if (command == null || command.schema != "kkchara.live-rig-command.v1" || command.requestId != id)
                    throw new InvalidOperationException("Request schema/identity mismatch.");
                response.action = command.action;
                DateTime created;
                if (!DateTime.TryParse(command.createdAtUtc, CultureInfo.InvariantCulture,
                    DateTimeStyles.RoundtripKind, out created) || created.Kind == DateTimeKind.Unspecified)
                    throw new InvalidOperationException("createdAtUtc must be an explicit UTC timestamp.");
                double age = (DateTime.UtcNow - created.ToUniversalTime()).TotalSeconds;
                if (age < -5 || age > 60) throw new InvalidOperationException("Expired or future request; create a fresh request.");
                Execute(command, response);
                response.status = "ok";
            }
            catch (Exception error) { response.message = error.Message; _log("KKLive rig request failed: " + error.Message); }
            response.previewActive = _preview != null;
            response.respondedAtUtc = DateTime.UtcNow.ToString("O");
            WriteNew(responsePath, JsonUtility.ToJson(response, true));
        }

        private void Execute(LiveRigCommand command, LiveRigResponse response)
        {
            if (command.action == "status")
            {
                response.message = _preview == null ? "No active preview. " + _lastRestore
                    : "Preview " + _preview.requestId + " for " + _preview.character
                    + "; remaining seconds=" + Math.Max(0, _preview.expiresAt - Time.realtimeSinceStartup).ToString("F2", CultureInfo.InvariantCulture);
                return;
            }
            if (command.action == "restore")
            {
                if (_preview != null && !string.IsNullOrEmpty(command.character) && command.character != _preview.character)
                    throw new InvalidOperationException("Restore character differs from preview owner.");
                response.message = Restore("explicit-restore");
                if (_preview != null) throw new InvalidOperationException(response.message);
                return;
            }
            if (string.IsNullOrEmpty(command.character)) throw new InvalidOperationException("Exact character name is required.");
            if (command.action != "inventory" && command.action != "capture"
                && command.action != "preview-bone" && command.action != "preview-bindpose")
                throw new InvalidOperationException("Unsupported rig action.");
            ChaControl character = null;
            int matches = 0;
            foreach (var candidate in UnityEngine.Object.FindObjectsOfType<ChaControl>())
                if (candidate.name == command.character) { character = candidate; matches++; }
            if (matches != 1) throw new InvalidOperationException("Character must resolve exactly once.");
            string output = Path.Combine(Path.Combine(_root, "captures"), command.requestId + ".json");
            if (command.action == "inventory")
            {
                WriteNew(output, LiveRigCapture.InventoryJson(character));
                response.capturePath = output; response.message = "Renderer inventory captured."; return;
            }
            var renderer = ResolveRenderer(character, command);
            if (command.action == "capture")
            {
                WriteNew(output, LiveRigCapture.CaptureJson(character, renderer, command.requestId, command.includeGeometry));
                response.capturePath = output; response.message = "Same-frame skin and bone data captured."; return;
            }
            if (_preview != null) throw new InvalidOperationException("Restore the existing preview before starting another.");
            Check(command.ttlSeconds, 1, 60, "ttlSeconds");
            var bones = renderer.bones;
            if (command.boneIndex < 0 || command.boneIndex >= bones.Length)
                throw new InvalidOperationException("Bone index outside actual palette.");
            if (command.expectedBoneInstanceId == 0 || bones[command.boneIndex] == null
                || bones[command.boneIndex].GetInstanceID() != command.expectedBoneInstanceId)
                throw new InvalidOperationException("Stale or null target bone; capture its current instance ID before previewing.");
            var state = new Preview { renderer = renderer, originalMesh = renderer.sharedMesh,
                originalBone = bones[command.boneIndex], boneIndex = command.boneIndex,
                requestId = command.requestId, character = character.name,
                expiresAt = Time.realtimeSinceStartup + command.ttlSeconds };
            try
            {
                // Baseline capture is saved before the only renderer-local assignment.
                WriteNew(output, LiveRigCapture.CaptureJson(character, renderer, command.requestId, true));
                if (command.action == "preview-bone")
                {
                    if (state.originalBone == null) throw new InvalidOperationException("Cannot offset a null bone reference.");
                    Vector3 position = Vector(command.position, -.05f, .05f, "position");
                    Vector3 rotation = Vector(command.rotation, -30, 30, "rotation");
                    Vector3 scale = Vector(command.scale, .5f, 2, "scale");
                    state.proxy = new GameObject("__KKLivePreview_" + command.requestId);
                    state.proxy.hideFlags = HideFlags.HideAndDontSave;
                    state.proxy.transform.SetParent(state.originalBone, false);
                    state.proxy.transform.localPosition = position;
                    state.proxy.transform.localRotation = Quaternion.Euler(rotation);
                    state.proxy.transform.localScale = scale;
                    bones[command.boneIndex] = state.proxy.transform;
                    renderer.bones = bones;
                }
                else
                {
                    var binds = renderer.sharedMesh.bindposes;
                    if (binds.Length != bones.Length) throw new InvalidOperationException("Palette and bindpose counts differ.");
                    Matrix4x4 matrix = Bindpose(command.bindpose, binds[command.boneIndex]);
                    state.temporaryMesh = UnityEngine.Object.Instantiate(renderer.sharedMesh) as Mesh;
                    if (state.temporaryMesh == null) throw new InvalidOperationException("Cannot clone selected mesh.");
                    state.temporaryMesh.name = renderer.sharedMesh.name + "__KKLivePreview";
                    state.temporaryMesh.hideFlags = HideFlags.HideAndDontSave;
                    binds[command.boneIndex] = matrix;
                    state.temporaryMesh.bindposes = binds;
                    renderer.sharedMesh = state.temporaryMesh;
                }
                _preview = state;
                response.capturePath = output;
                response.message = "Renderer-local temporary preview; baseline saved; automatic restore in "
                    + command.ttlSeconds.ToString(CultureInfo.InvariantCulture) + " seconds. No native bone or original mesh changed.";
            }
            catch
            {
                _preview = state;
                Restore("preview-failed");
                throw;
            }
        }

        private static SkinnedMeshRenderer ResolveRenderer(ChaControl character, LiveRigCommand command)
        {
            if (string.IsNullOrEmpty(command.rendererPath) || command.expectedRendererInstanceId == 0 || command.expectedMeshInstanceId == 0)
                throw new InvalidOperationException("Renderer canonical path and current renderer/mesh IDs are required.");
            SkinnedMeshRenderer result = null;
            int count = 0;
            foreach (var renderer in character.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                if (LiveRigCapture.PathOf(renderer.transform) == command.rendererPath
                    && renderer.GetInstanceID() == command.expectedRendererInstanceId) { result = renderer; count++; }
            if (count != 1 || result.sharedMesh == null || result.sharedMesh.GetInstanceID() != command.expectedMeshInstanceId)
                throw new InvalidOperationException("Stale or ambiguous renderer/mesh identity; request a fresh inventory.");
            return result;
        }

        private static void Check(float value, float minimum, float maximum, string label)
        {
            if (float.IsNaN(value) || float.IsInfinity(value) || value < minimum || value > maximum)
                throw new InvalidOperationException(label + " is nonfinite or outside the allowed range.");
        }

        private static Vector3 Vector(float[] values, float minimum, float maximum, string label)
        {
            if (values == null || values.Length != 3) throw new InvalidOperationException(label + " needs three numbers.");
            foreach (float value in values) Check(value, minimum, maximum, label);
            return new Vector3(values[0], values[1], values[2]);
        }

        private static Matrix4x4 Bindpose(float[] values, Matrix4x4 baseline)
        {
            if (values == null || values.Length != 16) throw new InvalidOperationException("bindpose needs 16 row-major numbers.");
            var result = new Matrix4x4();
            for (int i = 0; i < 16; i++)
            {
                Check(values[i], -1000, 1000, "bindpose");
                if (Math.Abs(values[i] - baseline[i / 4, i % 4]) > 1)
                    throw new InvalidOperationException("A preview bindpose element may differ from baseline by at most 1.");
                result[i / 4, i % 4] = values[i];
            }
            if (Math.Abs(result[3, 0]) > 1e-6 || Math.Abs(result[3, 1]) > 1e-6
                || Math.Abs(result[3, 2]) > 1e-6 || Math.Abs(result[3, 3] - 1) > 1e-6
                || Math.Abs(result.determinant) < 1e-8)
                throw new InvalidOperationException("bindpose must be an invertible affine matrix.");
            return result;
        }

        private string Restore(string reason)
        {
            if (_preview == null) return "No active preview. " + _lastRestore;
            var state = _preview;
            bool changed = false;
            if (state.renderer != null)
            {
                if (state.temporaryMesh != null && state.renderer.sharedMesh == state.temporaryMesh)
                {
                    if (state.originalMesh != null) { state.renderer.sharedMesh = state.originalMesh; changed = true; }
                    else
                    {
                        _lastRestore = "Original mesh was unloaded; current preview mesh retained to avoid deleting live geometry. Reload this garment.";
                        state.restoreRetryAfter = Time.realtimeSinceStartup + 5;
                        _log(_lastRestore); return _lastRestore;
                    }
                }
                if (state.proxy != null)
                {
                    var bones = state.renderer.bones;
                    // A lifecycle can reorder the palette without replacing the SMR.
                    // Never destroy a proxy while any current palette lane uses it.
                    bool restoredBone = false;
                    for (int i = 0; i < bones.Length; i++)
                        if (bones[i] == state.proxy.transform)
                        {
                            if (state.originalBone == null)
                            {
                                _lastRestore = "Original bone was unloaded; preview retained until this garment reloads.";
                                state.restoreRetryAfter = Time.realtimeSinceStartup + 5;
                                return _lastRestore;
                            }
                            bones[i] = state.originalBone;
                            restoredBone = true;
                        }
                    if (restoredBone) { state.renderer.bones = bones; changed = true; }
                }
            }
            if (state.temporaryMesh != null) UnityEngine.Object.Destroy(state.temporaryMesh);
            if (state.proxy != null) UnityEngine.Object.Destroy(state.proxy);
            _preview = null;
            _lastRestore = reason + ": " + (changed ? "original renderer binding restored" : "target replaced; new target was not overwritten");
            _log("KKLive preview " + state.requestId + " " + _lastRestore);
            return _lastRestore;
        }

        private static void WriteNew(string path, string text)
        {
            string temp = path + ".tmp";
            using (var stream = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            using (var writer = new StreamWriter(stream, new UTF8Encoding(false))) writer.Write(text);
            File.Move(temp, path);
        }

        private void Reject(string input, string reason)
        {
            string name = System.Guid.NewGuid().ToString("D") + ".json";
            File.Move(input, Path.Combine(Path.Combine(_root, "rejected"), name));
            _log("Rig request retained in rejected/: " + reason);
        }

        public string RestorePreview() { return Restore("restore-shortcut"); }

        public void Dispose() { Restore("plugin-disabled"); }
    }
}
