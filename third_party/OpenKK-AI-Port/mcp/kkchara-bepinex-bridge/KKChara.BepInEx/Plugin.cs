using System;
using System.Collections;
using System.IO;
using BepInEx;
using BepInEx.Configuration;
using KKAPI.Maker;
using UnityEngine;

namespace KKChara.BepInEx
{
    [BepInPlugin(Guid, Name, Version)]
    [BepInProcess("Koikatu")]
    [BepInProcess("Koikatsu Party")]
    [BepInProcess("CharaStudio")]
    public sealed class Plugin : BaseUnityPlugin
    {
        public const string Guid = "local.kkchara.fitter";
        public const string Name = "KKChara Fitter Bridge";
        public const string Version = "0.21.0";

        private ConfigEntry<KeyboardShortcut> _applyShortcut;
        private ConfigEntry<KeyboardShortcut> _captureShortcut;
        private ConfigEntry<KeyboardShortcut> _rigRestoreShortcut;
        private ConfigEntry<string> _fitPath;
        private ConfigEntry<string> _applyRequestPath;
        private ConfigEntry<string> _captureRequestPath;
        private ConfigEntry<string> _canonicalCaptureRequestPath;
        private ConfigEntry<string> _captureRoot;
        private ConfigEntry<string> _headHairCaptureRequestPath;
        private ConfigEntry<string> _headHairCaptureRoot;
        private ConfigEntry<string> _sampleRequestPath;
        private ConfigEntry<string> _abmxSampleRequestPath;
        private ConfigEntry<string> _abmxSamplingPlanPath;
        private ConfigEntry<string> _enterMakerRequestPath;
        private ConfigEntry<string> _responseRoot;
        private ConfigEntry<float> _sampleDelta;
        private ConfigEntry<int> _sampleSettleFrames;
        private ConfigEntry<bool> _liveEnabled;
        private ConfigEntry<string> _liveDirectory;
        private ConfigEntry<float> _liveInterval;
        private bool _sampling;
        private float _nextLiveTick;
        private LiveBridge _liveBridge;
        private LiveRigDiagnosticsBridge _rigDiagnostics;

        private void Awake()
        {
            // Koikatu's Unity 5.6 Mono profile lacks Path.Combine(string, string, string).
            var workingRoot = Path.Combine(Path.Combine(Paths.GameRootPath, "UserData"), "KKChara");
            _applyShortcut = Config.Bind(
                "Controls",
                "ApplyFit",
                new KeyboardShortcut(KeyCode.F8, new[] { KeyCode.LeftShift }));
            _captureShortcut = Config.Bind(
                "Controls",
                "CaptureMesh",
                new KeyboardShortcut(KeyCode.F8, new KeyCode[0]));
            _rigRestoreShortcut = Config.Bind(
                "Controls", "RestoreRigPreview",
                new KeyboardShortcut(KeyCode.F10, new[] { KeyCode.LeftShift }),
                "Restore the active renderer-local KKLive bone/bindpose preview. Does not change native bones.");
            _fitPath = Config.Bind("Files", "FitResult", Path.Combine(workingRoot, "fit-result.json"));
            _applyRequestPath = Config.Bind("Files", "ApplyRequest", Path.Combine(workingRoot, "apply-fit.request"));
            _captureRequestPath = Config.Bind("Files", "CaptureRequest", Path.Combine(workingRoot, "capture.request"));
            _canonicalCaptureRequestPath = Config.Bind(
                "Files",
                "CanonicalPoseCaptureRequest",
                Path.Combine(workingRoot, "capture-tpose.request"));
            _captureRoot = Config.Bind("Files", "CaptureDirectory", Path.Combine(workingRoot, "captures"));
            _headHairCaptureRequestPath = Config.Bind(
                "Files",
                "HeadHairCaptureRequest",
                Path.Combine(workingRoot, "capture-head-hair.request"));
            _headHairCaptureRoot = Config.Bind(
                "Files",
                "HeadHairCaptureDirectory",
                Path.Combine(workingRoot, "head-hair-captures"));
            _sampleRequestPath = Config.Bind(
                "Files",
                "SampleRequest",
                Path.Combine(workingRoot, "sample-response.request"));
            _abmxSampleRequestPath = Config.Bind(
                "Files",
                "AbmxSampleRequest",
                Path.Combine(workingRoot, "sample-abmx-response.request"));
            _abmxSamplingPlanPath = Config.Bind(
                "Files",
                "AbmxSamplingPlan",
                Path.Combine(workingRoot, "abmx-sampling-plan.json"));
            _enterMakerRequestPath = Config.Bind(
                "Files",
                "EnterFemaleMakerRequest",
                Path.Combine(workingRoot, "enter-female-maker.request"));
            _responseRoot = Config.Bind("Files", "ResponseDirectory", Path.Combine(workingRoot, "responses"));
            _sampleDelta = Config.Bind("Sampling", "SliderDelta", 0.25f);
            _sampleSettleFrames = Config.Bind("Sampling", "SettleFrames", 2);
            _liveEnabled = Config.Bind("Live", "Enabled", true);
            _liveDirectory = Config.Bind("Live", "Directory", Path.Combine(workingRoot, "live"));
            _liveInterval = Config.Bind("Live", "PublishIntervalSeconds", 0.2f);
            _liveBridge = new LiveBridge(_liveDirectory.Value, Logger.LogInfo);
            _rigDiagnostics = new LiveRigDiagnosticsBridge(_liveDirectory.Value, Logger.LogInfo);
            bool makerControlPresent = false;
            foreach (var component in UnityEngine.Object.FindObjectsOfType<MonoBehaviour>())
                if (component != null && component.GetType().FullName == typeof(LiveMakerControl).FullName)
                    makerControlPresent = true;
            if (!makerControlPresent) gameObject.AddComponent<LiveMakerControl>();
            ConfigureExternalPluginCompatibility();
            Logger.LogInfo(
                Name
                + " loaded. Shift+F8 or apply-fit.request applies fit-result.json; F8 captures runtime meshes; "
                + "capture-tpose.request captures meshes with animation joints temporarily restored to bind pose; "
                + "capture-head-hair.request exports the active Maker head and hair with runtime provenance; "
                + "sample-response.request samples all slider responses; sample-abmx-response.request samples "
                + "the configured ABMX response plan; workflow capabilities are grouped as Head, Clothing P0-P5, "
                + "and Rendering/MMD; Blender live bridge is "
                + (_liveEnabled.Value ? "enabled." : "disabled."));
        }

        private void LateUpdate()
        {
            try
            {
                if (_rigDiagnostics == null) return;
                if (_rigRestoreShortcut.Value.IsDown())
                    Logger.LogInfo(_rigDiagnostics.RestorePreview());
                _rigDiagnostics.Tick(_liveEnabled.Value);
            }
            catch (Exception error) { Logger.LogWarning("KKLive rig diagnostics: " + error.Message); }
        }

        private void OnDisable()
        {
            if (_rigDiagnostics != null) _rigDiagnostics.Dispose();
        }

        private void OnDestroy()
        {
            if (_rigDiagnostics != null) _rigDiagnostics.Dispose();
        }

        private void Update()
        {
            if (_sampling)
                return;

            if (_applyShortcut.Value.IsDown())
                ApplyFit();
            if (_captureShortcut.Value.IsDown())
                Capture();
            ProcessApplyRequest();
            ProcessCaptureRequest();
            ProcessCanonicalCaptureRequest();
            ProcessHeadHairCaptureRequest();
            ProcessSampleRequest();
            ProcessAbmxSampleRequest();
            ProcessEnterMakerRequest();
            ProcessLiveBridge();
        }

        private void ProcessLiveBridge()
        {
            if (!_liveEnabled.Value || _liveBridge == null || Time.realtimeSinceStartup < _nextLiveTick)
                return;

            _nextLiveTick = Time.realtimeSinceStartup + Math.Max(0.05f, _liveInterval.Value);
            try
            {
                _liveBridge.Tick(GetActiveCharacter());
            }
            catch (Exception exception)
            {
                Logger.LogWarning("Live bridge tick failed: " + exception.Message);
            }
        }

        private void ProcessCaptureRequest()
        {
            var path = _captureRequestPath.Value;
            if (!File.Exists(path))
                return;

            try
            {
                File.Delete(path);
                Logger.LogInfo("Processing runtime capture request " + path);
                Capture(false);
            }
            catch (Exception exception)
            {
                Logger.LogError(exception);
            }
        }

        private void ProcessCanonicalCaptureRequest()
        {
            var path = _canonicalCaptureRequestPath.Value;
            if (!File.Exists(path))
                return;

            try
            {
                File.Delete(path);
                Logger.LogInfo("Processing canonical-pose runtime capture request " + path);
                Capture(true);
            }
            catch (Exception exception)
            {
                Logger.LogError(exception);
            }
        }

        private void ProcessHeadHairCaptureRequest()
        {
            var path = _headHairCaptureRequestPath.Value;
            if (!File.Exists(path))
                return;

            try
            {
                var character = GetActiveCharacter();
                if (character == null)
                {
                    // Keep the one-shot request pending while the game is still creating Maker.
                    // Deleting here caused startup requests to be lost before a ChaControl existed.
                    return;
                }
                File.Delete(path);
                var timestamp = DateTime.UtcNow.ToString("yyyyMMddTHHmmssfffZ");
                var directory = Path.Combine(_headHairCaptureRoot.Value, timestamp);
                Directory.CreateDirectory(directory);
                Logger.LogInfo("Exporting active Maker head and hair to " + directory);
                var result = HeadHairCapture.Export(character, directory, Guid, Version);
                Logger.LogInfo(
                    "Exported " + result.Document.headRendererCount + " head renderers and "
                    + result.Document.hairRendererCount + " hair renderers in ChaControl-root-local space to "
                    + directory);
            }
            catch (Exception exception)
            {
                Logger.LogError(exception);
            }
        }

        private void ProcessSampleRequest()
        {
            var path = _sampleRequestPath.Value;
            if (!File.Exists(path))
                return;

            try
            {
                File.Delete(path);
                var character = GetActiveCharacter();
                if (character == null)
                    throw new InvalidOperationException("No active ChaControl was found.");

                var delta = Math.Abs(_sampleDelta.Value);
                if (delta < 0.0001f)
                    throw new InvalidOperationException("Sampling SliderDelta must be at least 0.0001.");

                var settleFrames = Math.Max(1, _sampleSettleFrames.Value);
                var timestamp = DateTime.UtcNow.ToString("yyyyMMddTHHmmssfffZ");
                var directory = Path.Combine(_responseRoot.Value, timestamp);
                Directory.CreateDirectory(directory);
                _sampling = true;
                Logger.LogInfo("Starting slider response sampling in " + directory);
                StartCoroutine(RunSamplingSafely(character, directory, delta, settleFrames));
            }
            catch (Exception exception)
            {
                _sampling = false;
                Logger.LogError(exception);
            }
        }

        private void ProcessAbmxSampleRequest()
        {
            var path = _abmxSampleRequestPath.Value;
            if (!File.Exists(path))
                return;

            try
            {
                File.Delete(path);
                var character = GetActiveCharacter();
                if (character == null)
                    throw new InvalidOperationException("No active ChaControl was found.");
                var timestamp = DateTime.UtcNow.ToString("yyyyMMddTHHmmssfffZ");
                var directory = Path.Combine(_responseRoot.Value, timestamp);
                Directory.CreateDirectory(directory);
                _sampling = true;
                Logger.LogInfo("Starting ABMX response sampling in " + directory);
                StartCoroutine(RunAbmxSamplingSafely(
                    character,
                    directory,
                    _abmxSamplingPlanPath.Value));
            }
            catch (Exception exception)
            {
                _sampling = false;
                Logger.LogError(exception);
            }
        }

        private void ProcessEnterMakerRequest()
        {
            var path = _enterMakerRequestPath.Value;
            if (!File.Exists(path))
                return;
            try
            {
                File.Delete(path);
                var title = FindObjectOfType<TitleScene>();
                if (title == null)
                    throw new InvalidOperationException("The title scene is not active.");
                Logger.LogInfo("Entering the female Maker through the title scene.");
                title.OnCustomFemale();
            }
            catch (Exception exception)
            {
                Logger.LogError(exception);
            }
        }

        private IEnumerator RunAbmxSamplingSafely(
            ChaControl character,
            string directory,
            string planPath)
        {
            var sampler = AbmxResponseSampler.Run(character, directory, planPath, Logger.LogInfo);
            try
            {
                while (true)
                {
                    object current;
                    try
                    {
                        if (!sampler.MoveNext())
                            break;
                        current = sampler.Current;
                    }
                    catch (Exception exception)
                    {
                        Logger.LogError(exception);
                        break;
                    }
                    yield return current;
                }
            }
            finally
            {
                var disposable = sampler as IDisposable;
                if (disposable != null)
                    disposable.Dispose();
                _sampling = false;
            }
        }

        private IEnumerator RunSamplingSafely(ChaControl character, string directory, float delta, int settleFrames)
        {
            var sampler = ResponseSampler.Run(character, directory, delta, settleFrames, Logger.LogInfo);
            try
            {
                while (true)
                {
                    object current;
                    try
                    {
                        if (!sampler.MoveNext())
                            break;
                        current = sampler.Current;
                    }
                    catch (Exception exception)
                    {
                        Logger.LogError(exception);
                        break;
                    }
                    yield return current;
                }
            }
            finally
            {
                var disposable = sampler as IDisposable;
                if (disposable != null)
                    disposable.Dispose();
                _sampling = false;
            }
        }

        private void ProcessApplyRequest()
        {
            var path = _applyRequestPath.Value;
            if (!File.Exists(path))
                return;

            try
            {
                File.Delete(path);
                Logger.LogInfo("Processing fit apply request " + path);
                ApplyFit();
            }
            catch (Exception exception)
            {
                Logger.LogError(exception);
            }
        }

        private ChaControl GetActiveCharacter()
        {
            try
            {
                var makerCharacter = MakerAPI.GetCharacterControl();
                if (makerCharacter != null)
                    return makerCharacter;
            }
            catch
            {
                // MakerAPI throws outside the maker. Fall back to the active scene character.
            }

            var characters = FindObjectsOfType<ChaControl>();
            foreach (var character in characters)
            {
                if (character != null && character.gameObject.activeInHierarchy)
                    return character;
            }
            return null;
        }

        private void ApplyFit()
        {
            try
            {
                var character = GetActiveCharacter();
                if (character == null)
                    throw new InvalidOperationException("No active ChaControl was found.");
                if (!File.Exists(_fitPath.Value))
                    throw new InvalidOperationException("Fit result was not found: " + _fitPath.Value);

                var fit = JsonUtility.FromJson<FitDocument>(File.ReadAllText(_fitPath.Value));
                if (fit == null || fit.schema != "kkchara.fit.v1")
                    throw new InvalidOperationException("Fit result schema must be kkchara.fit.v1.");
                if (fit.face == null || fit.face.Length != 52 || fit.body == null || fit.body.Length != 44)
                    throw new InvalidOperationException("Fit result must contain 52 face and 44 body values.");

                ExternalPluginCompatibility.ConfigurePushupExpectedBody(fit.body);

                for (var index = 0; index < fit.face.Length; index++)
                    character.SetShapeFaceValue(index, fit.face[index]);
                for (var index = 0; index < fit.body.Length; index++)
                    character.SetShapeBodyValue(index, fit.body[index]);

                if (ExternalPluginCompatibility.SyncPushupBaseData(character, fit.body))
                    Logger.LogInfo("Synchronized the optional Pushup base-body cache with the applied fit.");

                character.UpdateShapeFaceValueFromCustomInfo();
                character.UpdateShapeBodyValueFromCustomInfo();
                character.UpdateShapeFace();
                character.UpdateShapeBodyCalcForce();
                Logger.LogInfo("Applied fit to " + character.name + ". Save the card in Maker after visual verification.");
            }
            catch (Exception exception)
            {
                Logger.LogError(exception);
            }
        }

        private void ConfigureExternalPluginCompatibility()
        {
            try
            {
                if (File.Exists(_fitPath.Value))
                {
                    var fit = JsonUtility.FromJson<FitDocument>(File.ReadAllText(_fitPath.Value));
                    if (fit != null && fit.schema == "kkchara.fit.v1" && fit.body != null && fit.body.Length == 44)
                        ExternalPluginCompatibility.ConfigurePushupExpectedBody(fit.body);
                }

                if (ExternalPluginCompatibility.TryInstallPushupPrecisionGuard(Logger))
                    Logger.LogInfo("Installed the optional PlusPack Pushup precision guard.");
            }
            catch (Exception exception)
            {
                Logger.LogWarning("Could not initialize optional Pushup compatibility: " + exception);
            }
        }

        private void Capture()
        {
            Capture(false);
        }

        private void Capture(bool canonicalPose)
        {
            CanonicalPoseScope poseScope = null;
            try
            {
                var character = GetActiveCharacter();
                if (character == null)
                    throw new InvalidOperationException("No active ChaControl was found.");

                if (canonicalPose)
                {
                    poseScope = CanonicalPoseScope.Apply(character, "o_body_a");
                    Logger.LogInfo(
                        "Saved " + poseScope.JointCount + " animation-joint rotations, restored "
                        + poseScope.BindPoseJointCount + " from " + poseScope.RendererName
                        + " bind poses and applied " + poseScope.ArmCorrectionCount
                        + " T-pose arm corrections.");
                }

                var timestamp = DateTime.UtcNow.ToString("yyyyMMddTHHmmssfffZ");
                var directory = Path.Combine(_captureRoot.Value, timestamp);
                Directory.CreateDirectory(directory);

                var renderers = MeshCapture.Export(character, directory);
                const string rendererManifest = "renderers.json";
                RendererManifest.Write(Path.Combine(directory, rendererManifest), renderers);
                var bones = BoneCapture.Export(character);
                const string boneManifest = "bones.json";
                BoneManifest.Write(Path.Combine(directory, boneManifest), bones);
                const string faceSkinningManifest = "face-skinning.json";
                var faceSkinning = MeshCapture.ExportSkinning(character, "cf_O_face");
                SkinningManifest.Write(Path.Combine(directory, faceSkinningManifest), faceSkinning);
                const string bodyNativeSnapshotManifest = "body-native-snapshot.json";
                NativeBodySnapshot.Export(
                    character,
                    "o_body_a",
                    directory,
                    bodyNativeSnapshotManifest,
                    canonicalPose ? "t-pose" : "runtime");
                const string runtimeStructureManifest = "runtime-structure.json";
                var runtimeStructure = RuntimeStructureCapture.Export(
                    character,
                    Path.Combine(directory, runtimeStructureManifest),
                    Guid,
                    Version);
                string bodySkinningManifest = null;
                if (canonicalPose)
                {
                    bodySkinningManifest = "body-skinning.json";
                    var bodySkinning = MeshCapture.ExportSkinning(character, "o_body_a");
                    SkinningManifest.Write(Path.Combine(directory, bodySkinningManifest), bodySkinning);
                }
                var document = new CaptureDocument
                {
                    bridgeVersion = Version,
                    character = character.name,
                    capturedAtUtc = DateTime.UtcNow.ToString("O"),
                    face = (float[])character.chaFile.custom.face.shapeValueFace.Clone(),
                    body = (float[])character.chaFile.custom.body.shapeValueBody.Clone(),
                    rendererManifest = rendererManifest,
                    boneManifest = boneManifest,
                    faceSkinningManifest = faceSkinningManifest,
                    bodySkinningManifest = bodySkinningManifest,
                    bodyNativeSnapshotManifest = bodyNativeSnapshotManifest,
                    runtimeStructureManifest = runtimeStructureManifest,
                    runtimeStructureSchema = runtimeStructure.schema,
                    runtimeStructureStrictReplayable = runtimeStructure.strictReplayable,
                    poseMode = canonicalPose ? "t-pose" : "runtime",
                    canonicalPoseJointCount = poseScope == null ? 0 : poseScope.JointCount,
                    bindPoseJointCount = poseScope == null ? 0 : poseScope.BindPoseJointCount,
                    poseCorrectionCount = poseScope == null ? 0 : poseScope.ArmCorrectionCount,
                };
                File.WriteAllText(
                    Path.Combine(directory, "capture.json"),
                    JsonUtility.ToJson(document, true),
                    new System.Text.UTF8Encoding(false));
                Logger.LogInfo(
                    "Captured " + renderers.Length + " renderers, " + bones.Length
                    + " bones, face skinning data, the complete native body snapshot, and runtime structure "
                    + "(" + runtimeStructure.chaClothes.Length + " ChaClothes, "
                    + runtimeStructure.boneImplants.Length + " BoneImplant, "
                    + runtimeStructure.dynamicBones.Length + " DynamicBone; strictReplayable="
                    + runtimeStructure.strictReplayable + ")"
                    + (canonicalPose ? ", and body skinning data in canonical pose" : string.Empty)
                    + " to " + directory);
            }
            catch (Exception exception)
            {
                Logger.LogError(exception);
            }
            finally
            {
                if (poseScope != null)
                {
                    poseScope.Dispose();
                    Logger.LogInfo("Restored the character's original animation-joint rotations after capture.");
                }
            }
        }
    }
}
