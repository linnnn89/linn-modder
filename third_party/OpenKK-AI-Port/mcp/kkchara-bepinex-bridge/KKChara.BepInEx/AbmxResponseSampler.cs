using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace KKChara.BepInEx
{
    internal static class AbmxResponseSampler
    {
        public const string PlanSchema = "kkchara.abmx-sampling-plan.v1";

        public static IEnumerator Run(
            ChaControl character,
            string directory,
            string planPath,
            Action<string> log)
        {
            if (!File.Exists(planPath))
                throw new InvalidOperationException("ABMX sampling plan was not found: " + planPath);
            var plan = JsonUtility.FromJson<AbmxSamplingPlanDocument>(File.ReadAllText(planPath));
            ValidatePlan(plan);

            bool available;
            var original = ExternalPluginCompatibility.ReadAbmxModifiers(character, out available);
            if (!available)
                throw new InvalidOperationException("KKABMX is not available on the active character.");
            var baseline = BuildBaseline(original, plan);
            var settleFrames = Math.Max(1, plan.settleFrames);

            try
            {
                ExternalPluginCompatibility.ApplyAbmxModifiers(character, baseline, false);
                for (var frame = 0; frame < settleFrames; frame++)
                    yield return null;

                string rendererPath;
                var response = new ResponseDocument
                {
                    domain = "abmx",
                    sliderNames = (string[])plan.parameterNames.Clone(),
                    baselineValues = new float[plan.parameterNames.Length],
                    sampleValues = Filled(plan.parameterNames.Length, 1f),
                    featureKind = "baked-mesh-vertices",
                    rendererName = plan.rendererName,
                    sampleDelta = 1f,
                    settleFrames = settleFrames,
                    sourcePlan = planPath,
                };
                response.baselineFeatures = MeshCapture.SampleVertices(
                    character,
                    response.rendererName,
                    out rendererPath);
                response.rendererPath = rendererPath;
                response.vertexCount = response.baselineFeatures.Length / 3;
                response.sampleFeatures = new float[plan.parameterNames.Length][];

                for (var index = 0; index < plan.parameterNames.Length; index++)
                {
                    var sample = BuildSample(baseline, plan, index);
                    ExternalPluginCompatibility.ApplyAbmxModifiers(character, sample, false);
                    for (var frame = 0; frame < settleFrames; frame++)
                        yield return null;
                    response.sampleFeatures[index] = MeshCapture.SampleVertices(
                        character,
                        response.rendererName,
                        out rendererPath);
                    if (log != null)
                        log("Sampled ABMX parameter " + (index + 1) + "/"
                            + plan.parameterNames.Length + ": " + plan.parameterNames[index] + ".");
                    ExternalPluginCompatibility.ApplyAbmxModifiers(character, baseline, false);
                    for (var frame = 0; frame < settleFrames; frame++)
                        yield return null;
                }

                var responsePath = Path.Combine(directory, "abmx-response.json");
                var temporary = responsePath + ".tmp";
                ResponseModelWriter.Write(temporary, response);
                File.Move(temporary, responsePath);
                File.Copy(planPath, Path.Combine(directory, "abmx-sampling-plan.json"), true);
                if (log != null)
                    log("Completed ABMX response sampling in " + directory);
            }
            finally
            {
                try
                {
                    ExternalPluginCompatibility.ApplyAbmxModifiers(character, baseline, false);
                    if (log != null)
                        log("Restored the ABMX state that was active before sampling.");
                }
                catch (Exception exception)
                {
                    if (log != null)
                        log("Failed to restore ABMX state after sampling: " + exception);
                }
            }
        }

        private static LiveAbmxModifierDocument[] BuildBaseline(
            LiveAbmxModifierDocument[] original,
            AbmxSamplingPlanDocument plan)
        {
            var result = new List<LiveAbmxModifierDocument>();
            for (var index = 0; index < original.Length; index++)
                result.Add(Clone(original[index]));
            for (var index = 0; index < plan.bones.Length; index++)
            {
                if (Find(result, plan.bones[index]) == null)
                    result.Add(Default(plan.bones[index]));
            }
            return result.ToArray();
        }

        private static LiveAbmxModifierDocument[] BuildSample(
            LiveAbmxModifierDocument[] baseline,
            AbmxSamplingPlanDocument plan,
            int parameterIndex)
        {
            var result = new List<LiveAbmxModifierDocument>();
            for (var index = 0; index < baseline.Length; index++)
                result.Add(Clone(baseline[index]));

            var start = plan.parameterStarts[parameterIndex];
            var end = start + plan.parameterCounts[parameterIndex];
            for (var index = start; index < end; index++)
            {
                var document = Find(result, plan.bones[index]);
                if (document == null)
                    throw new InvalidOperationException("ABMX baseline is missing " + plan.bones[index] + ".");
                document.scale.x += plan.scaleDeltaX[index];
                document.scale.y += plan.scaleDeltaY[index];
                document.scale.z += plan.scaleDeltaZ[index];
                document.length += plan.lengthDelta[index];
                document.position.x += plan.positionDeltaX[index];
                document.position.y += plan.positionDeltaY[index];
                document.position.z += plan.positionDeltaZ[index];
                document.rotation.x += plan.rotationDeltaX[index];
                document.rotation.y += plan.rotationDeltaY[index];
                document.rotation.z += plan.rotationDeltaZ[index];
            }
            var documents = result.ToArray();
            ExternalPluginCompatibility.ValidateAbmxModifiers(documents, false);
            return documents;
        }

        private static void ValidatePlan(AbmxSamplingPlanDocument plan)
        {
            if (plan == null || plan.schema != PlanSchema)
                throw new InvalidOperationException("ABMX sampling plan schema must be " + PlanSchema + ".");
            if (string.IsNullOrEmpty(plan.rendererName))
                throw new InvalidOperationException("ABMX sampling plan rendererName is required.");
            var parameterCount = plan.parameterNames == null ? 0 : plan.parameterNames.Length;
            if (parameterCount == 0
                || plan.parameterStarts == null || plan.parameterStarts.Length != parameterCount
                || plan.parameterCounts == null || plan.parameterCounts.Length != parameterCount)
                throw new InvalidOperationException("ABMX sampling parameter arrays have inconsistent lengths.");
            var recordCount = plan.bones == null ? 0 : plan.bones.Length;
            if (recordCount == 0
                || !HasLength(plan.scaleDeltaX, recordCount)
                || !HasLength(plan.scaleDeltaY, recordCount)
                || !HasLength(plan.scaleDeltaZ, recordCount)
                || !HasLength(plan.lengthDelta, recordCount)
                || !HasLength(plan.positionDeltaX, recordCount)
                || !HasLength(plan.positionDeltaY, recordCount)
                || !HasLength(plan.positionDeltaZ, recordCount)
                || !HasLength(plan.rotationDeltaX, recordCount)
                || !HasLength(plan.rotationDeltaY, recordCount)
                || !HasLength(plan.rotationDeltaZ, recordCount))
                throw new InvalidOperationException("ABMX sampling bone arrays have inconsistent lengths.");

            var names = new List<string>();
            for (var index = 0; index < parameterCount; index++)
            {
                if (string.IsNullOrEmpty(plan.parameterNames[index]) || names.Contains(plan.parameterNames[index]))
                    throw new InvalidOperationException("ABMX sampling parameter names must be non-empty and unique.");
                names.Add(plan.parameterNames[index]);
                var start = plan.parameterStarts[index];
                var count = plan.parameterCounts[index];
                if (start < 0 || count <= 0 || start + count > recordCount)
                    throw new InvalidOperationException("ABMX sampling parameter record range is invalid.");
            }
            for (var index = 0; index < recordCount; index++)
            {
                var document = Default(plan.bones[index]);
                document.scale.x += plan.scaleDeltaX[index];
                document.scale.y += plan.scaleDeltaY[index];
                document.scale.z += plan.scaleDeltaZ[index];
                document.length += plan.lengthDelta[index];
                document.position.x += plan.positionDeltaX[index];
                document.position.y += plan.positionDeltaY[index];
                document.position.z += plan.positionDeltaZ[index];
                document.rotation.x += plan.rotationDeltaX[index];
                document.rotation.y += plan.rotationDeltaY[index];
                document.rotation.z += plan.rotationDeltaZ[index];
                ExternalPluginCompatibility.ValidateAbmxModifiers(
                    new[] { document },
                    false);
            }
        }

        private static bool HasLength(float[] values, int expected)
        {
            return values != null && values.Length == expected;
        }

        private static float[] Filled(int count, float value)
        {
            var result = new float[count];
            for (var index = 0; index < count; index++)
                result[index] = value;
            return result;
        }

        private static LiveAbmxModifierDocument Find(
            List<LiveAbmxModifierDocument> documents,
            string bone)
        {
            for (var index = 0; index < documents.Count; index++)
            {
                if (documents[index].bone == bone)
                    return documents[index];
            }
            return null;
        }

        private static LiveAbmxModifierDocument Default(string bone)
        {
            return new LiveAbmxModifierDocument
            {
                bone = bone,
                scale = new LiveVector3Document { x = 1f, y = 1f, z = 1f },
                length = 1f,
                position = new LiveVector3Document(),
                rotation = new LiveVector3Document(),
            };
        }

        private static LiveAbmxModifierDocument Clone(LiveAbmxModifierDocument source)
        {
            return new LiveAbmxModifierDocument
            {
                bone = source.bone,
                scale = new LiveVector3Document
                {
                    x = source.scale.x,
                    y = source.scale.y,
                    z = source.scale.z,
                },
                length = source.length,
                position = new LiveVector3Document
                {
                    x = source.position.x,
                    y = source.position.y,
                    z = source.position.z,
                },
                rotation = new LiveVector3Document
                {
                    x = source.rotation.x,
                    y = source.rotation.y,
                    z = source.rotation.z,
                },
            };
        }
    }
}
