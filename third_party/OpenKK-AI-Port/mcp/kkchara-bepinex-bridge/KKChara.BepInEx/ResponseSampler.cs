using System;
using System.Collections;
using System.IO;

namespace KKChara.BepInEx
{
    internal static class ResponseSampler
    {
        public static IEnumerator Run(
            ChaControl character,
            string directory,
            float delta,
            int settleFrames,
            Action<string> log)
        {
            var originalFace = (float[])character.chaFile.custom.face.shapeValueFace.Clone();
            var originalBody = (float[])character.chaFile.custom.body.shapeValueBody.Clone();
            var headId = character.chaFile.custom.face.headId;
            if (originalFace.Length != SliderContract.FaceNames.Length
                || originalBody.Length != SliderContract.BodyNames.Length)
            {
                throw new InvalidOperationException(
                    "Unexpected slider counts: face=" + originalFace.Length + ", body=" + originalBody.Length);
            }

            try
            {
                var faceDocuments = new[]
                {
                    CreateDocument("face", SliderContract.FaceNames, originalFace, "cf_O_face", headId, delta, settleFrames),
                    CreateDocument("face", SliderContract.FaceNames, originalFace, "cf_O_eyeline", headId, delta, settleFrames),
                    CreateDocument("face", SliderContract.FaceNames, originalFace, "cf_O_eyeline_low", headId, delta, settleFrames),
                    CreateDocument("face", SliderContract.FaceNames, originalFace, "cf_Ohitomi_L", headId, delta, settleFrames),
                    CreateDocument("face", SliderContract.FaceNames, originalFace, "cf_Ohitomi_R", headId, delta, settleFrames),
                    CreateDocument("face", SliderContract.FaceNames, originalFace, "cf_Ohitomi_L02", headId, delta, settleFrames),
                    CreateDocument("face", SliderContract.FaceNames, originalFace, "cf_Ohitomi_R02", headId, delta, settleFrames),
                };
                var faceFiles = new[]
                {
                    "face-response.json",
                    "face-eyeline-response.json",
                    "face-eyeline-low-response.json",
                    "face-sclera-left-response.json",
                    "face-sclera-right-response.json",
                    "face-iris-left-response.json",
                    "face-iris-right-response.json",
                };
                for (var frame = 0; frame < settleFrames; frame++)
                    yield return null;
                foreach (var document in faceDocuments)
                {
                    document.baselineFeatures = MeshCapture.SampleVertices(
                        character,
                        document.rendererName,
                        out document.rendererPath);
                    document.vertexCount = document.baselineFeatures.Length / 3;
                    document.sampleFeatures = new float[originalFace.Length][];
                }

                for (var index = 0; index < originalFace.Length; index++)
                {
                    if (index > 0)
                        character.SetShapeFaceValue(index - 1, originalFace[index - 1]);
                    var sampleValue = ChooseSampleValue(originalFace[index], delta);
                    foreach (var document in faceDocuments)
                        document.sampleValues[index] = sampleValue;
                    character.SetShapeFaceValue(index, sampleValue);
                    UpdateFace(character);
                    for (var frame = 0; frame < settleFrames; frame++)
                        yield return null;
                    foreach (var document in faceDocuments)
                    {
                        document.sampleFeatures[index] = MeshCapture.SampleVertices(
                            character,
                            document.rendererName,
                            out document.rendererPath);
                    }
                    if (log != null)
                        log("Sampled face slider " + (index + 1) + "/" + originalFace.Length + ".");
                }
                character.SetShapeFaceValue(originalFace.Length - 1, originalFace[originalFace.Length - 1]);
                UpdateFace(character);
                for (var index = 0; index < faceDocuments.Length; index++)
                    WriteAtomically(Path.Combine(directory, faceFiles[index]), faceDocuments[index]);

                for (var frame = 0; frame < settleFrames; frame++)
                    yield return null;
                var body = CreateDocument(
                    "body", SliderContract.BodyNames, originalBody, "o_body_a", headId, delta, settleFrames);
                var bodyFace = CreateDocument(
                    "body",
                    SliderContract.BodyNames,
                    originalBody,
                    "cf_O_face",
                    headId,
                    delta,
                    settleFrames);
                var bodyBones = CreateDocument(
                    "body",
                    SliderContract.BodyNames,
                    originalBody,
                    string.Empty,
                    headId,
                    delta,
                    settleFrames);
                bodyBones.featureKind = "bone-positions";
                bodyBones.featureNames = (string[])SliderContract.BodyBoneNames.Clone();
                body.baselineFeatures = MeshCapture.SampleVertices(character, body.rendererName, out body.rendererPath);
                body.vertexCount = body.baselineFeatures.Length / 3;
                body.sampleFeatures = new float[originalBody.Length][];
                bodyFace.baselineFeatures = MeshCapture.SampleVertices(
                    character,
                    bodyFace.rendererName,
                    out bodyFace.rendererPath);
                bodyFace.vertexCount = bodyFace.baselineFeatures.Length / 3;
                bodyFace.sampleFeatures = new float[originalBody.Length][];
                bodyBones.baselineFeatures = BoneCapture.SamplePositions(
                    character,
                    bodyBones.featureNames,
                    out bodyBones.featurePaths);
                bodyBones.sampleFeatures = new float[originalBody.Length][];

                for (var index = 0; index < originalBody.Length; index++)
                {
                    if (index > 0)
                        character.SetShapeBodyValue(index - 1, originalBody[index - 1]);
                    var sampleValue = ChooseSampleValue(originalBody[index], delta);
                    body.sampleValues[index] = sampleValue;
                    bodyFace.sampleValues[index] = sampleValue;
                    bodyBones.sampleValues[index] = sampleValue;
                    character.SetShapeBodyValue(index, sampleValue);
                    UpdateBody(character);
                    for (var frame = 0; frame < settleFrames; frame++)
                        yield return null;
                    body.sampleFeatures[index] = MeshCapture.SampleVertices(character, body.rendererName, out body.rendererPath);
                    bodyFace.sampleFeatures[index] = MeshCapture.SampleVertices(
                        character,
                        bodyFace.rendererName,
                        out bodyFace.rendererPath);
                    string[] sampledBonePaths;
                    bodyBones.sampleFeatures[index] = BoneCapture.SamplePositions(
                        character,
                        bodyBones.featureNames,
                        out sampledBonePaths);
                    if (log != null)
                        log("Sampled body slider " + (index + 1) + "/" + originalBody.Length + ".");
                }
                character.SetShapeBodyValue(originalBody.Length - 1, originalBody[originalBody.Length - 1]);
                UpdateBody(character);
                WriteAtomically(Path.Combine(directory, "body-response.json"), body);
                WriteAtomically(Path.Combine(directory, "body-face-response.json"), bodyFace);
                WriteAtomically(Path.Combine(directory, "body-bones-response.json"), bodyBones);

                if (log != null)
                    log("Completed slider response sampling in " + directory);
            }
            finally
            {
                Restore(character, originalFace, originalBody);
                if (log != null)
                    log("Restored the character values that were active before sampling.");
            }
        }

        private static ResponseDocument CreateDocument(
            string domain,
            string[] names,
            float[] baseline,
            string rendererName,
            int headId,
            float delta,
            int settleFrames)
        {
            return new ResponseDocument
            {
                domain = domain,
                headId = headId,
                sliderNames = (string[])names.Clone(),
                baselineValues = (float[])baseline.Clone(),
                sampleValues = new float[baseline.Length],
                featureKind = "baked-mesh-vertices",
                rendererName = rendererName,
                sampleDelta = delta,
                settleFrames = settleFrames,
            };
        }

        private static float ChooseSampleValue(float baseline, float delta)
        {
            if (baseline < 0.0f)
                return baseline + delta;
            if (baseline > 1.0f)
                return baseline - delta;
            if (baseline + delta <= 1.0f)
                return baseline + delta;
            return baseline - delta;
        }

        private static void UpdateFace(ChaControl character)
        {
            character.UpdateShapeFaceValueFromCustomInfo();
            character.UpdateShapeFace();
        }

        private static void UpdateBody(ChaControl character)
        {
            character.UpdateShapeBodyValueFromCustomInfo();
            character.UpdateShapeBodyCalcForce();
        }

        private static void Restore(ChaControl character, float[] face, float[] body)
        {
            for (var index = 0; index < face.Length; index++)
                character.SetShapeFaceValue(index, face[index]);
            for (var index = 0; index < body.Length; index++)
                character.SetShapeBodyValue(index, body[index]);
            UpdateFace(character);
            UpdateBody(character);
        }

        private static void WriteAtomically(string path, ResponseDocument document)
        {
            var temporary = path + ".tmp";
            ResponseModelWriter.Write(temporary, document);
            File.Move(temporary, path);
        }
    }
}
