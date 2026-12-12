using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using System.Threading;
using UnityEngine;

namespace KKChara.BepInEx
{
    internal sealed class LiveBridge
    {
        public const string StateSchema = "kkchara.live-state.v1";
        public const string CommandSchema = "kkchara.live-command.v1";

        private readonly string _directory;
        private readonly string _statePath;
        private readonly string _commandPath;
        private readonly Action<string> _logInfo;
        private long _sequence;
        private string _lastCommandId = string.Empty;
        private string _lastError = string.Empty;
        private string _lastPublishedDiagnostic = string.Empty;

        public LiveBridge(string directory, Action<string> logInfo)
        {
            _directory = directory;
            _statePath = Path.Combine(directory, "state.json");
            _commandPath = Path.Combine(directory, "command.json");
            _logInfo = logInfo;
            Directory.CreateDirectory(directory);
        }

        public void Tick(ChaControl character)
        {
            if (character == null)
                return;

            ProcessCommand(character);
            Publish(character);
        }

        private void ProcessCommand(ChaControl character)
        {
            if (!File.Exists(_commandPath))
                return;

            try
            {
                var json = File.ReadAllText(_commandPath);
                var command = JsonUtility.FromJson<LiveCommandDocument>(json);
                ValidateCommand(command);
                ApplyCommand(character, command);
                _lastCommandId = command.commandId ?? string.Empty;
                _lastError = string.Empty;
                _logInfo("Applied Blender live command " + _lastCommandId + " to " + character.name + ".");
            }
            catch (Exception exception)
            {
                _lastError = exception.Message;
            }
            finally
            {
                try
                {
                    File.Delete(_commandPath);
                }
                catch
                {
                    // The next tick can retry cleanup. State publication still reports the error.
                }
            }
        }

        private static void ValidateCommand(LiveCommandDocument command)
        {
            if (command == null || command.schema != CommandSchema)
                throw new InvalidOperationException("Live command schema must be " + CommandSchema + ".");
            if (string.IsNullOrEmpty(command.commandId))
                throw new InvalidOperationException("Live command must include commandId.");
            if (!command.applyFace && !command.applyBody && !command.applyBodySettings
                && !command.applyAbmx && !command.applyAccessory)
                throw new InvalidOperationException("Live command does not select any values to apply.");

            var minimum = command.allowExtended ? -1f : 0f;
            var maximum = command.allowExtended ? 2f : 1f;
            if (command.applyFace)
                ValidateValues(command.face, 52, "face", minimum, maximum);
            if (command.applyBody)
                ValidateValues(command.body, 44, "body", minimum, maximum);
            if (command.applyBodySettings)
            {
                if (command.typeBone < 0 || command.typeBone > 1)
                    throw new InvalidOperationException("typeBone must be 0 or 1.");
                ValidateFiniteRange(command.bustSoftness, "bustSoftness", 0f, 1f);
                ValidateFiniteRange(command.bustWeight, "bustWeight", 0f, 1f);
            }
            if (command.applyAbmx)
            {
                command.abmx = InflateAbmxModifiers(command);
                if (command.abmx.Length > 256)
                    throw new InvalidOperationException("ABMX command must contain at most 256 modifiers.");
                ExternalPluginCompatibility.ValidateAbmxModifiers(command.abmx, command.allowExtended);
            }
            if (command.applyAccessory)
                ValidateAccessoryCommand(command);
        }

        private static void ValidateAccessoryCommand(LiveCommandDocument command)
        {
            if (command.accessorySlot < 0 || command.accessorySlot > 19)
                throw new InvalidOperationException("accessorySlot must stay inside 0..19.");
            if (command.expectedAccessoryType < 0 || command.expectedAccessoryId < 0)
                throw new InvalidOperationException("Accessory commands require expected type and ID guards.");
            if (string.IsNullOrEmpty(command.expectedAccessoryParentKey))
                throw new InvalidOperationException("Accessory commands require an expected parent key guard.");
            if (command.accessoryCorrectionMask < 1 || command.accessoryCorrectionMask > 3)
                throw new InvalidOperationException("accessoryCorrectionMask must select correction 0, 1, or both.");
            ValidateValues(command.accessoryPosition, 3, "accessoryPosition", -100f, 100f);
            ValidateValues(
                command.accessoryRotationQuaternion,
                4,
                "accessoryRotationQuaternion",
                -1f,
                1f);
            ValidateValues(command.accessoryScale, 3, "accessoryScale", 0.01f, 100f);
            var quaternionMagnitude = 0f;
            for (var index = 0; index < command.accessoryRotationQuaternion.Length; index++)
                quaternionMagnitude += command.accessoryRotationQuaternion[index]
                    * command.accessoryRotationQuaternion[index];
            if (quaternionMagnitude < 0.25f)
                throw new InvalidOperationException("accessoryRotationQuaternion has insufficient magnitude.");
        }

        private static LiveAbmxModifierDocument[] InflateAbmxModifiers(LiveCommandDocument command)
        {
            if (command.abmx != null && command.abmx.Length > 0)
                return command.abmx;
            if (command.abmxCount == 0)
                return new LiveAbmxModifierDocument[0];
            if (command.abmxCount < 0 || command.abmxCount > 256
                || command.abmxBones == null || command.abmxBones.Length != command.abmxCount
                || command.abmxLengths == null || command.abmxLengths.Length != command.abmxCount
                || command.abmxScales == null || command.abmxScales.Length != command.abmxCount * 3
                || command.abmxPositions == null || command.abmxPositions.Length != command.abmxCount * 3
                || command.abmxRotations == null || command.abmxRotations.Length != command.abmxCount * 3)
                throw new InvalidOperationException("Flattened ABMX command arrays have inconsistent lengths.");

            var documents = new LiveAbmxModifierDocument[command.abmxCount];
            for (var index = 0; index < documents.Length; index++)
            {
                var offset = index * 3;
                documents[index] = new LiveAbmxModifierDocument
                {
                    bone = command.abmxBones[index],
                    scale = new LiveVector3Document
                    {
                        x = command.abmxScales[offset],
                        y = command.abmxScales[offset + 1],
                        z = command.abmxScales[offset + 2],
                    },
                    length = command.abmxLengths[index],
                    position = new LiveVector3Document
                    {
                        x = command.abmxPositions[offset],
                        y = command.abmxPositions[offset + 1],
                        z = command.abmxPositions[offset + 2],
                    },
                    rotation = new LiveVector3Document
                    {
                        x = command.abmxRotations[offset],
                        y = command.abmxRotations[offset + 1],
                        z = command.abmxRotations[offset + 2],
                    },
                };
            }
            return documents;
        }

        private static void ValidateValues(float[] values, int expected, string label, float minimum, float maximum)
        {
            if (values == null || values.Length != expected)
                throw new InvalidOperationException(label + " must contain exactly " + expected + " values.");
            for (var index = 0; index < values.Length; index++)
                ValidateFiniteRange(values[index], label + "[" + index + "]", minimum, maximum);
        }

        private static void ValidateFiniteRange(float value, string label, float minimum, float maximum)
        {
            if (float.IsNaN(value) || float.IsInfinity(value) || value < minimum || value > maximum)
            {
                throw new InvalidOperationException(
                    label + " must be finite and inside "
                    + minimum.ToString(CultureInfo.InvariantCulture) + ".."
                    + maximum.ToString(CultureInfo.InvariantCulture) + ".");
            }
        }

        private static void ApplyCommand(ChaControl character, LiveCommandDocument command)
        {
            if (command.applyFace)
            {
                for (var index = 0; index < command.face.Length; index++)
                    character.SetShapeFaceValue(index, command.face[index]);
            }

            if (command.applyBody)
            {
                ExternalPluginCompatibility.ConfigurePushupExpectedBody(command.body);
                for (var index = 0; index < command.body.Length; index++)
                    character.SetShapeBodyValue(index, command.body[index]);
                ExternalPluginCompatibility.SyncPushupBaseData(character, command.body);
            }

            if (command.applyBodySettings)
            {
                character.chaFile.custom.body.typeBone = command.typeBone;
                character.chaFile.custom.body.bustSoftness = command.bustSoftness;
                character.chaFile.custom.body.bustWeight = command.bustWeight;
            }

            if (command.applyFace || command.applyBody || command.applyBodySettings)
            {
                character.UpdateShapeFaceValueFromCustomInfo();
                character.UpdateShapeBodyValueFromCustomInfo();
                character.UpdateShapeFace();
                character.UpdateShapeBodyCalcForce();
                character.UpdateBustSoftnessAndGravity();
            }
            if (command.applyAbmx)
                ExternalPluginCompatibility.ApplyAbmxModifiers(character, command.abmx, command.allowExtended);
            if (command.applyAccessory)
                ApplyAccessoryCommand(character, command);
        }

        private static void ApplyAccessoryCommand(ChaControl character, LiveCommandDocument command)
        {
            if (character.nowCoordinate == null || character.nowCoordinate.accessory == null
                || character.nowCoordinate.accessory.parts == null
                || command.accessorySlot >= character.nowCoordinate.accessory.parts.Length)
                throw new InvalidOperationException("Active character does not expose the requested accessory slot.");

            var part = character.nowCoordinate.accessory.parts[command.accessorySlot];
            if (part.type != command.expectedAccessoryType || part.id != command.expectedAccessoryId
                || part.parentKey != command.expectedAccessoryParentKey)
            {
                throw new InvalidOperationException(
                    "Accessory guard mismatch. Expected "
                    + command.expectedAccessoryType.ToString(CultureInfo.InvariantCulture) + "/"
                    + command.expectedAccessoryId.ToString(CultureInfo.InvariantCulture) + "/"
                    + command.expectedAccessoryParentKey + ", found "
                    + part.type.ToString(CultureInfo.InvariantCulture) + "/"
                    + part.id.ToString(CultureInfo.InvariantCulture) + "/" + part.parentKey + ".");
            }

            var rawQuaternion = command.accessoryRotationQuaternion;
            var magnitude = Mathf.Sqrt(
                rawQuaternion[0] * rawQuaternion[0]
                + rawQuaternion[1] * rawQuaternion[1]
                + rawQuaternion[2] * rawQuaternion[2]
                + rawQuaternion[3] * rawQuaternion[3]);
            var rotation = new Quaternion(
                rawQuaternion[0] / magnitude,
                rawQuaternion[1] / magnitude,
                rawQuaternion[2] / magnitude,
                rawQuaternion[3] / magnitude).eulerAngles;

            for (var correction = 0; correction < 2; correction++)
            {
                if ((command.accessoryCorrectionMask & (1 << correction)) == 0)
                    continue;
                if (!SetAccessoryVector(character, command.accessorySlot, correction, 0, command.accessoryPosition)
                    || !SetAccessoryVector(
                        character,
                        command.accessorySlot,
                        correction,
                        1,
                        new[] { rotation.x, rotation.y, rotation.z })
                    || !SetAccessoryVector(character, command.accessorySlot, correction, 2, command.accessoryScale))
                    throw new InvalidOperationException("Koikatu rejected the accessory calibration transform.");
            }
        }

        private static bool SetAccessoryVector(
            ChaControl character,
            int slot,
            int correction,
            int kind,
            float[] values)
        {
            for (var axis = 0; axis < 3; axis++)
            {
                var flag = 1 << axis;
                var accepted = kind == 0
                    ? character.SetAccessoryPos(slot, correction, values[axis], false, flag)
                    : kind == 1
                        ? character.SetAccessoryRot(slot, correction, values[axis], false, flag)
                        : character.SetAccessoryScl(slot, correction, values[axis], false, flag);
                if (!accepted)
                    return false;
            }
            return true;
        }

        private void Publish(ChaControl character)
        {
            try
            {
                _sequence++;
                var bodyRenderer = FindRendererContract(character, new[] { "o_body_a", "o_body_cf", "o_body_cm" });
                var faceRenderer = FindRendererContract(character, new[] { "cf_O_face" });
                var abmxAvailable = false;
                var abmx = new LiveAbmxModifierDocument[0];
                try
                {
                    abmx = ExternalPluginCompatibility.ReadAbmxModifiers(character, out abmxAvailable);
                    if (_lastError.StartsWith("ABMX state read failed:", StringComparison.Ordinal))
                        _lastError = string.Empty;
                }
                catch (Exception exception)
                {
                    ReportDiagnosticOnce("ABMX state read failed: " + exception);
                    _lastError = "ABMX state read failed: " + exception.Message;
                }
                var document = new LiveStateDocument
                {
                    schema = StateSchema,
                    bridgeVersion = Plugin.Version,
                    workflowCatalogSchema = WorkflowCatalog.Schema,
                    workflowDomains = WorkflowCatalog.Domains,
                    clothingStageOrder = WorkflowCatalog.ClothingStageOrder,
                    workflowFeatureIds = WorkflowCatalog.FeatureIds,
                    sequence = _sequence,
                    publishedAtUtc = DateTime.UtcNow.ToString("O"),
                    character = character.name,
                    face = (float[])character.chaFile.custom.face.shapeValueFace.Clone(),
                    body = (float[])character.chaFile.custom.body.shapeValueBody.Clone(),
                    bustSoftness = character.chaFile.custom.body.bustSoftness,
                    bustWeight = character.chaFile.custom.body.bustWeight,
                    typeBone = character.chaFile.custom.body.typeBone,
                    headId = character.chaFile.custom.face.headId,
                    uncensorBodyGuid = FindUncensorBodyGuid(character),
                    faceNames = SliderContract.FaceNames,
                    bodyNames = SliderContract.BodyNames,
                    bodyRenderer = bodyRenderer,
                    faceRenderer = faceRenderer,
                    bodyRendererName = bodyRenderer == null ? string.Empty : bodyRenderer.rendererName,
                    bodyRendererPath = bodyRenderer == null ? string.Empty : bodyRenderer.rendererPath,
                    bodyMeshName = bodyRenderer == null ? string.Empty : bodyRenderer.meshName,
                    bodyVertexCount = bodyRenderer == null ? 0 : bodyRenderer.vertexCount,
                    bodyTriangleCount = bodyRenderer == null ? 0 : bodyRenderer.triangleCount,
                    bodyBoneCount = bodyRenderer == null ? 0 : bodyRenderer.boneCount,
                    bodyContractKey = bodyRenderer == null ? string.Empty : bodyRenderer.contractKey,
                    faceRendererName = faceRenderer == null ? string.Empty : faceRenderer.rendererName,
                    faceRendererPath = faceRenderer == null ? string.Empty : faceRenderer.rendererPath,
                    faceMeshName = faceRenderer == null ? string.Empty : faceRenderer.meshName,
                    faceVertexCount = faceRenderer == null ? 0 : faceRenderer.vertexCount,
                    faceTriangleCount = faceRenderer == null ? 0 : faceRenderer.triangleCount,
                    faceBoneCount = faceRenderer == null ? 0 : faceRenderer.boneCount,
                    faceContractKey = faceRenderer == null ? string.Empty : faceRenderer.contractKey,
                    lastCommandId = _lastCommandId,
                    lastError = _lastError,
                    abmxAvailable = abmxAvailable,
                    abmx = abmx,
                    abmxCount = abmx.Length,
                    abmxBones = AbmxBones(abmx),
                    abmxScales = AbmxVectors(abmx, "scale"),
                    abmxLengths = AbmxLengths(abmx),
                    abmxPositions = AbmxVectors(abmx, "position"),
                    abmxRotations = AbmxVectors(abmx, "rotation"),
                };
                PublishAccessoryState(character, document, 0);
                WriteAtomic(_statePath, JsonUtility.ToJson(document, true));
                if (_lastError.StartsWith("ABMX state read failed:", StringComparison.Ordinal))
                    return;
                _lastError = string.Empty;
            }
            catch (Exception exception)
            {
                _lastError = exception.Message;
                ReportDiagnosticOnce("Live bridge state publish failed: " + exception);
            }
        }

        private static void PublishAccessoryState(
            ChaControl character,
            LiveStateDocument document,
            int slot)
        {
            document.accessoryAvailable = false;
            document.accessorySlot = slot;
            document.accessoryType = -1;
            document.accessoryId = -1;
            document.accessoryParentKey = string.Empty;
            document.accessoryPositions = new float[0];
            document.accessoryRotations = new float[0];
            document.accessoryRotationQuaternions = new float[0];
            document.accessoryScales = new float[0];
            if (character.nowCoordinate == null || character.nowCoordinate.accessory == null
                || character.nowCoordinate.accessory.parts == null
                || slot < 0 || slot >= character.nowCoordinate.accessory.parts.Length)
                return;

            var part = character.nowCoordinate.accessory.parts[slot];
            if (part == null || part.type == 0)
                return;
            document.accessoryAvailable = true;
            document.accessoryType = part.type;
            document.accessoryId = part.id;
            document.accessoryParentKey = part.parentKey ?? string.Empty;
            document.accessoryPositions = FlattenAccessoryVectors(part, 0);
            document.accessoryRotations = FlattenAccessoryVectors(part, 1);
            document.accessoryScales = FlattenAccessoryVectors(part, 2);
            document.accessoryRotationQuaternions = new float[8];
            for (var correction = 0; correction < 2; correction++)
            {
                var rotation = part.addMove[correction, 1];
                var quaternion = Quaternion.Euler(rotation.x, rotation.y, rotation.z);
                var offset = correction * 4;
                document.accessoryRotationQuaternions[offset] = quaternion.x;
                document.accessoryRotationQuaternions[offset + 1] = quaternion.y;
                document.accessoryRotationQuaternions[offset + 2] = quaternion.z;
                document.accessoryRotationQuaternions[offset + 3] = quaternion.w;
            }
        }

        private static float[] FlattenAccessoryVectors(ChaFileAccessory.PartsInfo part, int kind)
        {
            var result = new float[6];
            for (var correction = 0; correction < 2; correction++)
            {
                var value = part.addMove[correction, kind];
                var offset = correction * 3;
                result[offset] = value.x;
                result[offset + 1] = value.y;
                result[offset + 2] = value.z;
            }
            return result;
        }

        private static string[] AbmxBones(LiveAbmxModifierDocument[] documents)
        {
            var result = new string[documents.Length];
            for (var index = 0; index < documents.Length; index++)
                result[index] = documents[index].bone;
            return result;
        }

        private static float[] AbmxLengths(LiveAbmxModifierDocument[] documents)
        {
            var result = new float[documents.Length];
            for (var index = 0; index < documents.Length; index++)
                result[index] = documents[index].length;
            return result;
        }

        private static float[] AbmxVectors(LiveAbmxModifierDocument[] documents, string field)
        {
            var result = new float[documents.Length * 3];
            for (var index = 0; index < documents.Length; index++)
            {
                var vector = field == "scale"
                    ? documents[index].scale
                    : field == "position"
                        ? documents[index].position
                        : documents[index].rotation;
                var offset = index * 3;
                result[offset] = vector.x;
                result[offset + 1] = vector.y;
                result[offset + 2] = vector.z;
            }
            return result;
        }

        private void ReportDiagnosticOnce(string message)
        {
            if (message == _lastPublishedDiagnostic)
                return;
            _lastPublishedDiagnostic = message;
            _logInfo(message);
        }

        private static LiveRendererContractDocument FindRendererContract(ChaControl character, string[] preferredNames)
        {
            var renderers = character.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            SkinnedMeshRenderer best = null;
            for (var preferredIndex = 0; preferredIndex < preferredNames.Length; preferredIndex++)
            {
                for (var rendererIndex = 0; rendererIndex < renderers.Length; rendererIndex++)
                {
                    var candidate = renderers[rendererIndex];
                    if (candidate == null || candidate.sharedMesh == null || candidate.name != preferredNames[preferredIndex])
                        continue;
                    if (TransformPath(candidate.transform).IndexOf("Highlight_", StringComparison.OrdinalIgnoreCase) >= 0)
                        continue;
                    if (best == null || candidate.sharedMesh.vertexCount > best.sharedMesh.vertexCount)
                        best = candidate;
                }
                if (best != null)
                    break;
            }

            if (best == null)
                return null;

            var mesh = best.sharedMesh;
            var triangleCount = mesh.triangles.Length / 3;
            var boneCount = best.bones == null ? 0 : best.bones.Length;
            var contractKey = best.name + "|" + mesh.name + "|"
                + mesh.vertexCount.ToString(CultureInfo.InvariantCulture) + "|"
                + triangleCount.ToString(CultureInfo.InvariantCulture) + "|"
                + boneCount.ToString(CultureInfo.InvariantCulture);
            return new LiveRendererContractDocument
            {
                rendererName = best.name,
                rendererPath = TransformPath(best.transform),
                meshName = mesh.name,
                vertexCount = mesh.vertexCount,
                triangleCount = triangleCount,
                boneCount = boneCount,
                contractKey = contractKey,
            };
        }

        private static string FindUncensorBodyGuid(ChaControl character)
        {
            var components = character.gameObject.GetComponents<Component>();
            for (var index = 0; index < components.Length; index++)
            {
                var component = components[index];
                if (component == null)
                    continue;
                var type = component.GetType();
                if (type.FullName == null || type.FullName.IndexOf("UncensorSelectorController", StringComparison.Ordinal) < 0)
                    continue;
                var property = type.GetProperty(
                    "BodyGUID",
                    BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
                if (property == null)
                    return string.Empty;
                var value = property.GetValue(component, null);
                return value == null ? string.Empty : value.ToString();
            }
            return string.Empty;
        }

        private static string TransformPath(Transform transform)
        {
            var parts = new Stack<string>();
            for (var current = transform; current != null; current = current.parent)
                parts.Push(current.name);
            return string.Join("/", parts.ToArray());
        }

        private static void WriteAtomic(string path, string contents)
        {
            var tempPath = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                File.WriteAllText(tempPath, contents, new UTF8Encoding(false));
                Exception lastException = null;
                for (var attempt = 0; attempt < 12; attempt++)
                {
                    try
                    {
                        if (File.Exists(path))
                            File.Replace(tempPath, path, null);
                        else
                            File.Move(tempPath, path);
                        return;
                    }
                    catch (IOException exception)
                    {
                        lastException = exception;
                        Thread.Sleep(5);
                    }
                }

                throw new IOException("Could not atomically publish " + path + ".", lastException);
            }
            finally
            {
                try
                {
                    if (File.Exists(tempPath))
                        File.Delete(tempPath);
                }
                catch
                {
                    // A later tick uses a unique temporary name and is not blocked by cleanup.
                }
            }
        }
    }
}
