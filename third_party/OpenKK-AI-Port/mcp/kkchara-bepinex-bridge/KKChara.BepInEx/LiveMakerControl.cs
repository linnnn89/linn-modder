using System;
using System.Collections;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using BepInEx;
using KKAPI.Maker;
using UnityEngine;

namespace KKChara.BepInEx
{
    [Serializable]
    public sealed class LiveMakerRequest
    {
        public string schema, requestId, createdAtUtc, action, character;
        public int expectedCharacterInstanceId, expectedCameraInstanceId;
        public float[] target, rotation, direction, background;
        public float fieldOfView = 35;
        public int width = 1600, height = 900, coordinate = -1;
        public string path, expectedSha256, framing = "current", portrait = "preserve";
        public bool useBackground, pureWhiteBackground;
        public string expectedCharacterFullname, poseId, expectedPoseCatalogSha256;
        public float normalizedTime = -1f;
        public string rendererPath, weightSessionId, patchPath, patchSha256;
        public int expectedRendererInstanceId, expectedMeshInstanceId, expectedWeightRevision = -1;
        public float weightLeaseSeconds = 600;
        public string jobPath, jobSha256;
        public bool nativeBust;
        public int clothesKind = -1, clothesState = -1, shoesType = -1;
        public string dynamicSessionId, physicsPose;
        public bool requireG4;
        public int expectedDynamicRevision = -1;
        public float dynamicLeaseSeconds = 600, dynamicSampleHz = 10, dynamicDurationSeconds = 10;
    }

    [Serializable]
    public sealed class LiveMakerResponse
    {
        public string schema = "kkchara.live-maker-response.v1";
        public string serviceVersion = "0.21.0";
        public string implementationRevision = "r001";
        public string colorSpace;
        public string requestId, action, status, message, respondedAtUtc;
        public string character, characterFullname, cameraName, outputPath, sha256;
        public string[] capabilities;
        public int characterInstanceId, cameraInstanceId, coordinate, frame, width, height;
        public float[] target, rotation, direction, cameraPosition, cameraRotation, background;
        public float fieldOfView;
        public bool cameraRestored, runInBackground, nativeSaveInvoked, nativeLoadInvoked, freshPortrait;
        public MakerPoseInfo[] poses;
        public MakerPoseInfo pose;
        public string poseCatalogSha256;
        public float normalizedTime;
        public MakerReloadInfo zipmodReload;
        public MakerWeightState weights;
        public MakerWeightRenderer[] weightRenderers;
        public MakerBodyState bodyState;
        public int[] clothesStates;
        public int shoesType;
        public MakerDynamicState dynamics;
    }

    // One KKLive component and a local file queue; no UI input or code-evaluation endpoint.
    public sealed partial class LiveMakerControl : MonoBehaviour
    {
        private string _root;
        private bool _busy, _previousBackground;
        private float _nextScan;
        public static readonly string[] Capabilities = {
            "status", "camera-get", "camera-set", "capture", "save-card", "load-card", "coordinate",
            "pose-list", "pose-get", "pose-set", "zipmod-reload",
            "weight-inventory", "weight-begin", "weight-status", "weight-apply", "weight-undo",
            "weight-export", "weight-restore", "weight-capture", "head-inventory", "head-export", "head-fit",
            "body-state", "body-apply", "body-capture", "body-final-state", "clothes-state",
            "dynamic-inventory", "dynamic-status", "dynamic-begin", "dynamic-apply", "dynamic-restore",
            "dynamic-export", "dynamic-monitor-start", "dynamic-monitor-stop", "dynamic-commit-card"
        };

        private void Awake()
        {
            _root = Path.Combine(Path.Combine(Path.Combine(Paths.GameRootPath, "UserData"), "KKChara"), "live");
            _root = Path.Combine(_root, "maker");
            foreach (var part in new[] { "requests", "responses", "processed", "rejected", "captures" })
                Directory.CreateDirectory(Path.Combine(_root, part));
            _previousBackground = Application.runInBackground;
            Application.runInBackground = true;
            UnityEngine.Object.DontDestroyOnLoad(gameObject);
            Debug.Log("KKLive Maker 0.19.0 (Legacy V1): background camera, pose, clothes-state, card I/O and dynamics ready.");
        }

        private void OnDestroy() { RestoreDynamics(); RestoreWeights(); Application.runInBackground = _previousBackground; }
        private void OnDisable() { RestoreDynamics(); RestoreWeights(); }

        private void Update()
        {
            Application.runInBackground = true;
            CheckWeightLifetime();
            CheckDynamicLifetime();
            if (_busy || Time.realtimeSinceStartup < _nextScan) return;
            _nextScan = Time.realtimeSinceStartup + .1f;
            var files = Directory.GetFiles(Path.Combine(_root, "requests"), "*.json");
            Array.Sort(files, StringComparer.Ordinal);
            if (files.Length > 0) StartCoroutine(Process(files[0]));
        }

        private static bool ValidId(string id)
        {
            try { return new Guid(id).ToString("D") == id; } catch { return false; }
        }

        private IEnumerator Process(string file)
        {
            _busy = true;
            string id = Path.GetFileNameWithoutExtension(file);
            string responsePath = Path.Combine(Path.Combine(_root, "responses"), id + ".json");
            string processed = Path.Combine(Path.Combine(_root, "processed"), id + ".json");
            LiveMakerRequest request = null;
            ChaControl cha = null;
            var result = new LiveMakerResponse { requestId = id, status = "error" };
            try
            {
                if (!ValidId(id) || File.Exists(responsePath) || File.Exists(processed))
                {
                    File.Move(file, Path.Combine(Path.Combine(_root, "rejected"), Guid.NewGuid() + ".json"));
                    throw new InvalidOperationException("Invalid or already processed request ID.");
                }
                File.Move(file, processed);
                if (new FileInfo(processed).Length > 65536) throw new InvalidOperationException("Request exceeds 64 KiB.");
                request = new LiveMakerRequest();
                JsonUtility.FromJsonOverwrite(File.ReadAllText(processed), request);
                result.action = request.action;
                Validate(request, id);
                cha = Character(request);
                if (_dynamicSession != null && (request.action == "load-card" || request.action == "coordinate"
                    || request.action == "zipmod-reload" || request.action == "head-fit" || request.action == "body-apply"
                    || request.action == "save-card" || request.action == "clothes-state"))
                    throw new InvalidOperationException("Export and restore, or commit, the dynamics preview before saving/reloading/changing character geometry.");
                if (_weightPreview != null && (request.action == "load-card" || request.action == "coordinate"
                    || request.action == "zipmod-reload" || request.action == "head-fit" || request.action == "body-apply"))
                    throw new InvalidOperationException("Export and restore the weight preview before card/coordinate/zipmod reload.");
                if (request.expectedCameraInstanceId != 0 && MainCamera().GetInstanceID() != request.expectedCameraInstanceId)
                    throw new InvalidOperationException("Camera instance changed; refresh status.");
                if (request.action == "coordinate")
                {
                    if (request.coordinate < 0 || request.coordinate >= cha.chaFile.coordinate.Length)
                        throw new InvalidOperationException("Coordinate outside card range.");
                    cha.ChangeCoordinateTypeAndReload((ChaFileDefine.CoordinateType)request.coordinate);
                }
            }
            catch (Exception error) { result.message = error.ToString(); request = null; }

            if (request != null)
            {
                if (request.action == "load-card")
                    yield return StartCoroutine(LoadCardCommand(request, result, cha));
                if (request.action == "clothes-state")
                {
                    try
                    {
                        if (request.coordinate != (int)cha.fileStatus.coordinateType)
                            throw new InvalidOperationException("Clothing coordinate changed.");
                        if (request.shoesType >= 0) cha.fileStatus.shoesType = (byte)request.shoesType;
                        if (request.clothesKind >= 0) cha.SetClothesState(request.clothesKind, (byte)request.clothesState, false);
                    }
                    catch (Exception error) { result.message = error.ToString(); }
                    for (int i = 0; i < 8; i++) yield return null;
                    yield return new WaitForEndOfFrame();
                    result.clothesStates = Array.ConvertAll(cha.fileStatus.clothesState, x => (int)x);
                    result.shoesType = cha.fileStatus.shoesType;
                }
                if (request.action.StartsWith("body-", StringComparison.Ordinal))
                    yield return StartCoroutine(BodyCommand(request, result, cha));
                if (request.action == "head-fit")
                    yield return StartCoroutine(HeadFit(request, result, cha));
                if (request.action == "zipmod-reload")
                    yield return StartCoroutine(ReloadZipmods(result));
                if (request.action == "pose-set")
                {
                    try { SetPose(request); }
                    catch (Exception error) { result.message = error.ToString(); }
                    for (int i = 0; i < 3; i++) yield return null;
                }
                // Reload callbacks and ME restoration need real player frames, including when unfocused.
                if (request.action == "load-card" || request.action == "coordinate")
                {
                    float until = Time.realtimeSinceStartup + 20;
                    for (int i = 0; i < 12; i++) yield return null;
                    while (cha != null && !cha.loadEnd && Time.realtimeSinceStartup < until) yield return null;
                    yield return new WaitForSecondsRealtime(.5f);
                }
                if (request.action == "capture" || request.action == "save-card" || request.action.StartsWith("dynamic-", StringComparison.Ordinal))
                    yield return new WaitForEndOfFrame();
                try
                {
                    if (!string.IsNullOrEmpty(result.message)) throw new InvalidOperationException(result.message);
                    if (cha == null || !cha.loadEnd) throw new InvalidOperationException("Maker character is not ready.");
                    var cam = MainCamera();
                    if (request.expectedCameraInstanceId != 0 && cam.GetInstanceID() != request.expectedCameraInstanceId)
                        throw new InvalidOperationException("Camera instance changed; refresh status.");
                    if (request.action.StartsWith("body-", StringComparison.Ordinal)) { /* Actual final frame captured by the coroutine. */ }
                    else if (request.action.StartsWith("dynamic-", StringComparison.Ordinal)) DynamicCommand(request, result, cha);
                    else if (request.action == "head-fit") { /* Coroutine writes the fit result and restores the original card. */ }
                    else if (request.action.StartsWith("head-", StringComparison.Ordinal)) HeadExport(request, result, cha);
                    else if (request.action.StartsWith("weight-", StringComparison.Ordinal)) WeightCommand(request, result, cha);
                    else if (request.action == "camera-set") SetCamera(request, cha, cam);
                    else if (request.action == "capture")
                    {
                        string path = string.IsNullOrEmpty(request.path)
                            ? Path.Combine(Path.Combine(_root, "captures"), id + ".png") : request.path;
                        CheckNewPath(path);
                        var bytes = Render(request, cha, cam, request.width, request.height);
                        WriteNew(path, bytes); result.outputPath = Path.GetFullPath(path);
                        result.sha256 = Hash(bytes); result.width = request.width; result.height = request.height;
                        result.cameraRestored = true;
                    }
                    else if (request.action == "save-card") Save(request, result, cha, cam);
                    else if (request.action.StartsWith("pose-", StringComparison.Ordinal))
                    {
                        FillPose(result, cha, request.action == "pose-list");
                        if (request.action == "pose-set" && (result.pose == null || result.pose.id != request.poseId))
                            throw new InvalidOperationException("Native pose readback differs from request.");
                    }
                    FillStatus(result, cha, cam);
                    result.status = "ok";
                }
                catch (Exception error) { result.message = error.ToString(); }
            }
            result.respondedAtUtc = DateTime.UtcNow.ToString("O");
            try
            {
                if (ValidId(id) && !File.Exists(responsePath))
                    WriteNew(responsePath, System.Text.Encoding.UTF8.GetBytes(SerializeDto(result)));
            }
            finally { _busy = false; }
        }

        private static void Validate(LiveMakerRequest q, string id)
        {
            if (q == null || q.schema != "kkchara.live-maker-command.v1" || q.requestId != id)
                throw new InvalidOperationException("Request schema/identity mismatch.");
            if (Array.IndexOf(Capabilities, q.action) < 0) throw new InvalidOperationException("Unknown action.");
            DateTime stamp;
            if (!DateTime.TryParse(q.createdAtUtc, CultureInfo.InvariantCulture, DateTimeStyles.RoundtripKind, out stamp)
                || stamp.Kind == DateTimeKind.Unspecified) throw new InvalidOperationException("Explicit UTC timestamp required.");
            var age = (DateTime.UtcNow - stamp.ToUniversalTime()).TotalSeconds;
            if (age < -5 || age > 60) throw new InvalidOperationException("Request expired or from future.");
            if (q.width < 64 || q.height < 64 || q.width > 4096 || q.height > 4096 || (long)q.width*q.height > 16777216)
                throw new InvalidOperationException("Capture dimensions outside 64..4096 / 16MP.");
            if (q.framing != "current" && q.framing != "head" && q.framing != "body")
                throw new InvalidOperationException("Unknown framing mode.");
            if (q.portrait != "preserve" && q.portrait != "head") throw new InvalidOperationException("Unknown portrait mode.");
            if (q.useBackground) Vector(q.background, 4, 0, 1);
            if (q.action == "camera-set" && q.framing == "current")
            {
                Vector(q.target, 3, -100, 100); Vector(q.rotation, 3, -360, 360); Vector(q.direction, 3, -100, 100);
                if (q.direction[2] >= -.01f) throw new InvalidOperationException("Camera direction Z must be negative.");
                Finite(q.fieldOfView, 5, 100);
            }
            if (q.action == "pose-set")
            {
                if (string.IsNullOrEmpty(q.poseId) || string.IsNullOrEmpty(q.expectedPoseCatalogSha256))
                    throw new InvalidOperationException("Exact pose ID and catalog checksum required.");
                Finite(q.normalizedTime, -1, 1);
            }
            if (q.action == "clothes-state" && (q.coordinate < 0 || q.coordinate > 6
                || q.shoesType < -1 || q.shoesType > 1 || q.clothesKind < -1 || q.clothesKind > 8
                || (q.clothesKind >= 0 && (q.clothesState < 0 || q.clothesState > 3))
                || (q.clothesKind < 0 && q.shoesType < 0)))
                throw new InvalidOperationException("Invalid native clothing state request.");
            if (!ReadOnlyAction(q.action) && q.expectedCharacterInstanceId == 0)
                throw new InvalidOperationException("Expected character instance is required.");
        }

        private static ChaControl Character(LiveMakerRequest q)
        {
            if (!MakerAPI.InsideMaker) throw new InvalidOperationException("This endpoint requires Maker.");
            var cha = MakerAPI.GetCharacterControl();
            if (cha == null || cha.name != q.character || (q.expectedCharacterInstanceId != 0 && cha.GetInstanceID() != q.expectedCharacterInstanceId))
                throw new InvalidOperationException("Active Maker character identity changed.");
            if (!string.IsNullOrEmpty(q.expectedCharacterFullname) && cha.chaFile.parameter.fullname != q.expectedCharacterFullname)
                throw new InvalidOperationException("Maker card changed inside the same character instance.");
            return cha;
        }

        private static Camera MainCamera()
        {
            var custom = UnityEngine.Object.FindObjectOfType<ChaCustom.CustomControl>();
            if (custom == null || custom.customCap == null || custom.customCap.camMain == null)
                throw new InvalidOperationException("Maker main camera is unavailable.");
            return custom.customCap.camMain;
        }

        private static BaseCameraControl_Ver2 Control(Camera cam)
        {
            var ctrl = cam.GetComponent<BaseCameraControl_Ver2>();
            if (ctrl == null) throw new InvalidOperationException("Maker camera controller is unavailable.");
            return ctrl;
        }

        private static void FillStatus(LiveMakerResponse r, ChaControl cha, Camera cam)
        {
            r.capabilities = Capabilities; r.character = cha.name; r.characterFullname = cha.chaFile.parameter.fullname;
            r.characterInstanceId = cha.GetInstanceID(); r.cameraInstanceId = cam.GetInstanceID(); r.cameraName = cam.name;
            r.coordinate = (int)cha.fileStatus.coordinateType; r.frame = Time.frameCount; r.runInBackground = Application.runInBackground;
            r.colorSpace = QualitySettings.activeColorSpace.ToString();
            var d = Control(cam).GetCameraData(); r.target = Values(d.Pos); r.rotation = Values(d.Rot); r.direction = Values(d.Dir);
            r.fieldOfView = cam.fieldOfView; r.cameraPosition = Values(cam.transform.position); r.cameraRotation = Values(cam.transform.eulerAngles);
            var c = cam.backgroundColor; r.background = new[] { c.r, c.g, c.b, c.a };
        }

        private static void SetCamera(LiveMakerRequest q, ChaControl cha, Camera cam)
        {
            var ctrl = Control(cam); var data = ctrl.GetCameraData();
            if (q.framing == "current")
            { data.Pos = V3(q.target); data.Rot = V3(q.rotation); data.Dir = V3(q.direction); data.Fov = q.fieldOfView; }
            else
            {
                SkinnedMeshRenderer selected = null;
                string name = q.framing == "head" ? "cf_O_face" : "o_body_a";
                foreach (var smr in cha.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                    if (smr.name == name) { if (selected != null) throw new InvalidOperationException("Ambiguous framing renderer."); selected = smr; }
                if (selected == null) throw new InvalidOperationException("Framing renderer not present: " + name);
                var bounds = selected.bounds;
                if (q.action == "save-card" && q.framing == "head")
                {
                    // Native renderer culling bounds can encompass the whole rig (or
                    // more). Frame actual skinned face geometry, never that safety box.
                    var points = HNeutral(selected.sharedMesh, selected, Matrix4x4.identity, cha.transform);
                    if (points.Length == 0) throw new InvalidOperationException("Empty portrait face mesh.");
                    bounds = new Bounds(cha.transform.TransformPoint(points[0]), Vector3.zero);
                    foreach (var point in points) bounds.Encapsulate(cha.transform.TransformPoint(point));
                }
                var center = bounds.center;
                float height = bounds.size.y;
                if (q.framing == "head") { center += Vector3.up * height * .15f; height *= 2.15f; }
                else height *= 1.15f;
                float aspect = (float)q.width / q.height;
                float span = Mathf.Max(height, bounds.size.x * 1.1f / aspect);
                data.Pos = ctrl.transBase != null ? ctrl.transBase.InverseTransformPoint(center) : center;
                data.Dir = new Vector3(0, 0, -span / (2 * Mathf.Tan(data.Fov * Mathf.Deg2Rad / 2)) - bounds.extents.z);
            }
            ctrl.SetCameraData(data);
        }

        private static bool UsesAutomaticAspect(Camera cam)
        {
            // Unity 5.6 has no getter for this mode. A fixed value can equal the current
            // viewport ratio, so comparing that value alone cannot distinguish the modes.
            // Probe two viewports synchronously, without rendering or yielding a frame.
            var target = cam.targetTexture; var rect = cam.rect;
            try
            {
                cam.targetTexture = null;
                cam.rect = new Rect(0, 0, 1, 1);
                float full = cam.aspect;
                cam.rect = new Rect(0, 0, .5f, 1);
                return !Mathf.Approximately(full, cam.aspect);
            }
            finally { cam.targetTexture = target; cam.rect = rect; }
        }

        private static byte[] Render(LiveMakerRequest q, ChaControl cha, Camera cam, int width, int height)
        {
            var ctrl = Control(cam); var data = ctrl.GetCameraData(); bool ctrlEnabled = ctrl.enabled;
            var previousTarget = cam.targetTexture; var active = RenderTexture.active; var rect = cam.rect;
            var color = cam.backgroundColor; var flags = cam.clearFlags; float aspect = cam.aspect; bool hdr = cam.allowHDR;
            bool automaticAspect = UsesAutomaticAspect(cam);
            RenderTexture rt = null; Texture2D tex = null;
            try
            {
                ctrl.enabled = false;
                if (q.framing != "current") SetCamera(q, cha, cam);
                // Match CustomCapture's color-space selection and LDR card render path.
                rt = new RenderTexture(width, height, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.Default);
                cam.allowHDR = false;
                rt.Create(); cam.targetTexture = rt; cam.rect = new Rect(0, 0, 1, 1); cam.aspect = (float)width / height;
                cam.clearFlags = CameraClearFlags.SolidColor;
                if (q.useBackground) cam.backgroundColor = new Color(q.background[0], q.background[1], q.background[2], q.background[3]);
                cam.Render(); RenderTexture.active = rt;
                tex = new Texture2D(width, height, TextureFormat.RGBA32, false, true);
                tex.ReadPixels(new Rect(0, 0, width, height), 0, 0); tex.Apply(); return tex.EncodeToPNG();
            }
            finally
            {
                cam.targetTexture = previousTarget; cam.rect = rect;
                // Assigning the old number would pin an automatic camera to the old UI
                // viewport. Preserve the mode so Space and window resizing remain correct.
                if (automaticAspect) cam.ResetAspect(); else cam.aspect = aspect;
                cam.backgroundColor = color; cam.clearFlags = flags; cam.allowHDR = hdr;
                RenderTexture.active = active; ctrl.SetCameraData(data); ctrl.enabled = ctrlEnabled;
                if (rt != null) { rt.Release(); UnityEngine.Object.Destroy(rt); }
                if (tex != null) UnityEngine.Object.Destroy(tex);
            }
        }

        private static byte[] WhitePortrait(LiveMakerRequest q, ChaControl cha, Camera cam)
        {
            // Keep the normally shaded photograph. A second, same-frame alpha pass
            // identifies background without color-keying pale skin, clothes or hair.
            Texture2D photo = null, mask = null;
            var disabled = new System.Collections.Generic.List<Behaviour>();
            var background = q.background; bool useBackground = q.useBackground;
            try
            {
                q.useBackground = true; q.background = new float[] { 1, 1, 1, 1 };
                photo = new Texture2D(240, 320, TextureFormat.RGBA32, false, true);
                photo.LoadImage(Render(q, cha, cam, 240, 320));
                try
                {
                    foreach (var effect in cam.GetComponents<MonoBehaviour>())
                    {
                        var type = effect.GetType();
                        if (effect.enabled && (type.GetMethod("OnRenderImage", System.Reflection.BindingFlags.Instance |
                            System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.NonPublic) != null ||
                            type.Name == "PostProcessLayer"))
                        { disabled.Add(effect); effect.enabled = false; }
                    }
                    q.background = new float[] { 0, 0, 0, 0 };
                    mask = new Texture2D(240, 320, TextureFormat.RGBA32, false, true);
                    mask.LoadImage(Render(q, cha, cam, 240, 320));
                }
                finally { foreach (var effect in disabled) if (effect != null) effect.enabled = true; }
                var colors = photo.GetPixels32(); var coverage = mask.GetPixels32();
                for (int i = 0; i < colors.Length; i++)
                {
                    float a = coverage[i].a / 255f;
                    colors[i] = new Color32((byte)Mathf.RoundToInt(Mathf.Lerp(255, colors[i].r, a)),
                        (byte)Mathf.RoundToInt(Mathf.Lerp(255, colors[i].g, a)),
                        (byte)Mathf.RoundToInt(Mathf.Lerp(255, colors[i].b, a)), 255);
                }
                photo.SetPixels32(colors); photo.Apply(); return photo.EncodeToPNG();
            }
            finally
            {
                q.background = background; q.useBackground = useBackground;
                if (photo != null) UnityEngine.Object.Destroy(photo);
                if (mask != null) UnityEngine.Object.Destroy(mask);
            }
        }

        private void Save(LiveMakerRequest q, LiveMakerResponse result, ChaControl cha, Camera cam)
        {
            ApplyTonguePolicy(cha,TonguePolicy(cha));
            CheckNewPath(q.path);
            string output = Path.GetFullPath(q.path);
            var oldPng = cha.chaFile.pngData; var oldFace = cha.chaFile.facePngData;
            try
            {
                if (q.portrait == "head")
                {
                    q.framing = "head"; q.width = 240; q.height = 320;
                    var png = q.pureWhiteBackground ? WhitePortrait(q, cha, cam) : Render(q, cha, cam, 240, 320);
                    cha.chaFile.pngData = png; cha.chaFile.facePngData = png; result.freshPortrait = true;
                }
                if (cha.chaFile.pngData == null || cha.chaFile.pngData.Length < 8)
                    throw new InvalidOperationException("No card portrait; use portrait=head.");
                byte[] bytes;
                using (var ms = new MemoryStream())
                {
                    // Native SaveFile + ExtendedSave + KKAPI callbacks serialize the live plugin state.
                    if (!cha.chaFile.SaveCharaFile(ms, true)) throw new InvalidOperationException("Native save failed.");
                    bytes = ms.ToArray();
                }
                WriteNew(output, bytes);
                result.outputPath = output; result.sha256 = Hash(bytes);
                result.nativeSaveInvoked = true; result.cameraRestored = true;
            }
            finally { cha.chaFile.pngData = oldPng; cha.chaFile.facePngData = oldFace; }
        }

        private static void Load(LiveMakerRequest q, ChaControl cha)
        {
            if (string.IsNullOrEmpty(q.path) || !Path.IsPathRooted(q.path) || !File.Exists(q.path))
                throw new InvalidOperationException("Existing absolute card path required.");
            if (string.IsNullOrEmpty(q.expectedSha256) || !string.Equals(Hash(File.ReadAllBytes(q.path)), q.expectedSha256, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Card checksum differs.");
            // Same lifecycle as Maker's full load, without button events or selection state.
            var probe = new ChaFileControl();
            if (!probe.LoadCharaFile(q.path, cha.sex) || probe.parameter.sex != cha.sex)
                throw new InvalidOperationException("Native card preflight failed or sex differs.");
            // Validate the extension API before mutating the active character. Native
            // LoadFileLimited copies native blocks but omits this card-owned record.
            var extended = BodyRuntimeType("ExtensibleSaveFormat.ExtendedSave");
            var getHeel = extended.GetMethod("GetExtendedDataById", new[] { typeof(ChaFile), typeof(string) });
            var pluginData = BodyRuntimeType("ExtensibleSaveFormat.PluginData");
            var setHeel = extended.GetMethod("SetExtendedDataById", new[] { typeof(ChaFile), typeof(string), pluginData });
            if (getHeel == null || setHeel == null) throw new InvalidOperationException("Unsupported ExtendedSave card API.");
            var heelData = getHeel.Invoke(null, new object[] { probe, "local.kkchara.heel-card" });
            // This game's LoadFileLimited always returns false, even after a successful load.
            // Maker itself ignores that result; validate through LoadFile before touching the live card.
            cha.chaFile.LoadFileLimited(q.path, cha.sex, true, true, true, true, true);
            // Null deliberately clears the previous card's heel configuration.
            // Restore before Reload so ABMX baseline sampling is protected.
            setHeel.Invoke(null, new object[] { cha.chaFile, "local.kkchara.heel-card", heelData });
            cha.chaFile.pngData = probe.pngData; cha.chaFile.facePngData = probe.facePngData;
            cha.ChangeCoordinateType(); cha.Reload(false, false, false, false);
            var custom = UnityEngine.Object.FindObjectOfType<ChaCustom.CustomBase>();
            if (custom != null) custom.updateCustomUI = true;
        }

        private static void CheckNewPath(string path)
        {
            if (string.IsNullOrEmpty(path) || !Path.IsPathRooted(path) || !path.EndsWith(".png", StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("An absolute .png output path is required.");
            if (File.Exists(path)) throw new IOException("Refusing to overwrite existing output.");
            if (!Directory.Exists(Path.GetDirectoryName(path))) throw new IOException("Output parent must already exist.");
        }
        private static void WriteNew(string path, byte[] bytes)
        {
            using (var file = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read))
                file.Write(bytes, 0, bytes.Length);
        }
        private static string Hash(byte[] bytes)
        { using (var hash = SHA256.Create()) return BitConverter.ToString(hash.ComputeHash(bytes)).Replace("-", ""); }
        private static float[] Values(Vector3 v) { return new[] { v.x, v.y, v.z }; }
        private static Vector3 V3(float[] v) { return new Vector3(v[0], v[1], v[2]); }
        private static void Finite(float value, float min, float max)
        { if (float.IsNaN(value) || float.IsInfinity(value) || value < min || value > max) throw new InvalidOperationException("Invalid numeric range."); }
        private static void Vector(float[] values, int count, float min, float max)
        { if (values == null || values.Length != count) throw new InvalidOperationException("Invalid vector length."); foreach (float v in values) Finite(v, min, max); }
    }
}
