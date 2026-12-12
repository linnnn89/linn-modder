using System;
using System.Globalization;
using System.IO;
using System.Text;

namespace KKChara.BepInEx
{
    // Unity 5.6 JsonUtility silently omitted arrays of nested user-defined capture
    // records in the deployed 0.9.2 bridge. Keep this writer deliberately narrow
    // and explicit so a completion marker can never accompany an empty renderer or
    // hash manifest again.
    internal static class HeadHairCaptureJson
    {
        public static void WriteCapture(string path, HeadHairCaptureDocument document)
        {
            var builder = new StringBuilder(16384);
            builder.Append('{');
            AppendStringProperty(builder, "schema", document.schema, false);
            AppendStringProperty(builder, "captureKind", document.captureKind, true);
            AppendStringProperty(builder, "pluginGuid", document.pluginGuid, true);
            AppendStringProperty(builder, "pluginVersion", document.pluginVersion, true);
            AppendStringProperty(builder, "character", document.character, true);
            AppendStringProperty(builder, "capturedAtUtc", document.capturedAtUtc, true);
            AppendStringProperty(builder, "coordinateSpace", document.coordinateSpace, true);
            AppendIntProperty(builder, "headId", document.headId, true);
            AppendIntProperty(builder, "coordinateType", document.coordinateType, true);
            AppendFloatArrayProperty(builder, "face", document.face, true);
            AppendFloatArrayProperty(builder, "body", document.body, true);
            AppendIntProperty(builder, "rendererCount", document.rendererCount, true);
            AppendIntProperty(builder, "headRendererCount", document.headRendererCount, true);
            AppendIntProperty(builder, "hairRendererCount", document.hairRendererCount, true);
            AppendStringProperty(builder, "rendererManifest", document.rendererManifest, true);
            AppendStringProperty(builder, "boneManifest", document.boneManifest, true);
            AppendStringProperty(builder, "fileHashManifest", document.fileHashManifest, true);
            AppendStringProperty(builder, "completionMarker", document.completionMarker, true);
            AppendPropertyName(builder, "accessories", true);
            builder.Append('[');
            var accessories = document.accessories ?? new HeadHairAccessoryDocument[0];
            for (var index = 0; index < accessories.Length; index++)
            {
                if (index > 0) builder.Append(',');
                AppendAccessory(builder, accessories[index]);
            }
            builder.Append(']');
            AppendPropertyName(builder, "keyTransforms", true);
            builder.Append('[');
            var transforms = document.keyTransforms ?? new HeadHairTransformDocument[0];
            for (var index = 0; index < transforms.Length; index++)
            {
                if (index > 0) builder.Append(',');
                AppendTransform(builder, transforms[index]);
            }
            builder.Append(']');
            AppendPropertyName(builder, "neutralRootAudit", true);
            AppendNeutralRootAudit(builder, document.neutralRootAudit);
            builder.Append('}');
            Write(path, builder);
        }

        public static void WriteRendererManifest(string path, HeadHairRendererManifestDocument document)
        {
            var builder = new StringBuilder(262144);
            builder.Append('{');
            AppendStringProperty(builder, "schema", document.schema, false);
            AppendStringProperty(builder, "coordinateSpace", document.coordinateSpace, true);
            AppendPropertyName(builder, "renderers", true);
            builder.Append('[');
            var renderers = document.renderers ?? new HeadHairRendererDocument[0];
            for (var index = 0; index < renderers.Length; index++)
            {
                if (index > 0) builder.Append(',');
                AppendRenderer(builder, renderers[index]);
            }
            builder.Append(']');
            builder.Append('}');
            Write(path, builder);
        }

        public static void WriteFileHashManifest(string path, HeadHairFileHashManifestDocument document)
        {
            var builder = new StringBuilder(16384);
            builder.Append('{');
            AppendStringProperty(builder, "schema", document.schema, false);
            AppendPropertyName(builder, "files", true);
            builder.Append('[');
            var files = document.files ?? new HeadHairFileHashDocument[0];
            for (var index = 0; index < files.Length; index++)
            {
                if (index > 0) builder.Append(',');
                var file = files[index];
                builder.Append('{');
                AppendStringProperty(builder, "path", file.path, false);
                AppendLongProperty(builder, "bytes", file.bytes, true);
                AppendStringProperty(builder, "sha256", file.sha256, true);
                builder.Append('}');
            }
            builder.Append(']');
            builder.Append('}');
            Write(path, builder);
        }

        private static void AppendAccessory(StringBuilder builder, HeadHairAccessoryDocument document)
        {
            builder.Append('{');
            AppendIntProperty(builder, "slot", document.slot, false);
            AppendIntProperty(builder, "type", document.type, true);
            AppendIntProperty(builder, "id", document.id, true);
            AppendStringProperty(builder, "parentKey", document.parentKey, true);
            builder.Append('}');
        }

        private static void AppendTransform(StringBuilder builder, HeadHairTransformDocument document)
        {
            builder.Append('{');
            AppendStringProperty(builder, "name", document.name, false);
            AppendStringProperty(builder, "path", document.path, true);
            AppendStringProperty(builder, "parentPath", document.parentPath, true);
            AppendFloatArrayProperty(builder, "localPosition", document.localPosition, true);
            AppendFloatArrayProperty(builder, "localRotation", document.localRotation, true);
            AppendFloatArrayProperty(builder, "localScale", document.localScale, true);
            AppendFloatArrayProperty(builder, "localToCharacterRoot", document.localToCharacterRoot, true);
            AppendFloatArrayProperty(builder, "localToWorld", document.localToWorld, true);
            AppendFloatArrayProperty(builder, "worldToLocal", document.worldToLocal, true);
            builder.Append('}');
        }

        private static void AppendNeutralRootAudit(
            StringBuilder builder,
            HeadHairNeutralRootAuditDocument document)
        {
            if (document == null)
            {
                builder.Append("null");
                return;
            }
            builder.Append('{');
            AppendStringProperty(builder, "schema", document.schema, false);
            AppendFloatProperty(builder, "neutralValue", document.neutralValue, true);
            AppendFloatProperty(builder, "parameterTolerance", document.parameterTolerance, true);
            AppendFloatProperty(builder, "rootScaleTolerance", document.rootScaleTolerance, true);
            AppendFloatArrayProperty(builder, "faceRootValues", document.faceRootValues, true);
            AppendFloatProperty(builder, "headSize", document.headSize, true);
            AppendBoolProperty(builder, "neutralParametersPass", document.neutralParametersPass, true);
            AppendBoolProperty(builder, "requiredTransformsFound", document.requiredTransformsFound, true);
            AppendFloatArrayProperty(builder, "cfSHeadScale", document.cfSHeadScale, true);
            AppendFloatArrayProperty(builder, "cfJFaceBaseScale", document.cfJFaceBaseScale, true);
            AppendFloatArrayProperty(builder, "combinedScale", document.combinedScale, true);
            AppendFloatProperty(
                builder,
                "combinedScaleMaximumErrorFromOne",
                document.combinedScaleMaximumErrorFromOne,
                true);
            AppendFloatProperty(
                builder,
                "combinedScaleAnisotropy",
                document.combinedScaleAnisotropy,
                true);
            AppendBoolProperty(builder, "rootScalePass", document.rootScalePass, true);
            AppendBoolProperty(builder, "pass", document.pass, true);
            AppendBoolProperty(
                builder,
                "inverseVertexCompensationAllowed",
                document.inverseVertexCompensationAllowed,
                true);
            AppendStringProperty(builder, "failureAction", document.failureAction, true);
            builder.Append('}');
        }

        private static void AppendRenderer(StringBuilder builder, HeadHairRendererDocument document)
        {
            builder.Append('{');
            AppendIntProperty(builder, "index", document.index, false);
            AppendStringProperty(builder, "name", document.name, true);
            AppendStringProperty(builder, "path", document.path, true);
            AppendStringProperty(builder, "rendererType", document.rendererType, true);
            AppendStringProperty(builder, "category", document.category, true);
            AppendStringProperty(builder, "role", document.role, true);
            AppendBoolProperty(builder, "enabled", document.enabled, true);
            AppendBoolProperty(builder, "activeInHierarchy", document.activeInHierarchy, true);
            AppendStringProperty(builder, "meshName", document.meshName, true);
            AppendIntProperty(builder, "sourceVertices", document.sourceVertices, true);
            AppendIntProperty(builder, "bakedVertices", document.bakedVertices, true);
            AppendIntProperty(builder, "triangles", document.triangles, true);
            AppendIntProperty(builder, "uv0", document.uv0, true);
            AppendIntProperty(builder, "normals", document.normals, true);
            AppendIntProperty(builder, "subMeshes", document.subMeshes, true);
            AppendIntProperty(builder, "blendShapeCount", document.blendShapeCount, true);
            AppendStringArrayProperty(builder, "blendShapeNames", document.blendShapeNames, true);
            AppendFloatArrayProperty(builder, "blendShapeWeights", document.blendShapeWeights, true);
            AppendStringProperty(builder, "rootBonePath", document.rootBonePath, true);
            AppendIntProperty(builder, "boneCount", document.boneCount, true);
            AppendIntProperty(builder, "bindposeCount", document.bindposeCount, true);
            AppendBoolProperty(builder, "bindposesReadable", document.bindposesReadable, true);
            AppendBoolProperty(builder, "boneWeightsReadable", document.boneWeightsReadable, true);
            AppendStringArrayProperty(builder, "bonePaths", document.bonePaths, true);
            AppendStringProperty(builder, "bindposeSha256", document.bindposeSha256, true);
            AppendStringProperty(builder, "boneWeightSha256", document.boneWeightSha256, true);
            AppendFloatArrayProperty(builder, "localToCharacterRoot", document.localToCharacterRoot, true);
            AppendFloatArrayProperty(builder, "localToWorld", document.localToWorld, true);
            AppendFloatArrayProperty(builder, "worldToLocal", document.worldToLocal, true);
            AppendFloatArrayProperty(builder, "rootBoneToCharacterRoot", document.rootBoneToCharacterRoot, true);
            AppendPropertyName(builder, "bindings", true);
            builder.Append('[');
            var bindings = document.bindings ?? new HeadHairBoneBindingDocument[0];
            for (var index = 0; index < bindings.Length; index++)
            {
                if (index > 0) builder.Append(',');
                AppendBinding(builder, bindings[index]);
            }
            builder.Append(']');
            AppendFloatProperty(builder, "bindposeCurrentMaxAbsError", document.bindposeCurrentMaxAbsError, true);
            AppendFloatProperty(builder, "bindposeCurrentRmsError", document.bindposeCurrentRmsError, true);
            AppendFloatArrayProperty(builder, "boundsCenter", document.boundsCenter, true);
            AppendFloatArrayProperty(builder, "boundsSize", document.boundsSize, true);
            AppendStringProperty(builder, "meshFile", document.meshFile, true);
            AppendStringProperty(builder, "meshSha256", document.meshSha256, true);
            AppendPropertyName(builder, "materials", true);
            builder.Append('[');
            var materials = document.materials ?? new HeadHairMaterialDocument[0];
            for (var index = 0; index < materials.Length; index++)
            {
                if (index > 0) builder.Append(',');
                AppendMaterial(builder, materials[index]);
            }
            builder.Append(']');
            builder.Append('}');
        }

        private static void AppendBinding(StringBuilder builder, HeadHairBoneBindingDocument document)
        {
            builder.Append('{');
            AppendIntProperty(builder, "index", document.index, false);
            AppendStringProperty(builder, "bonePath", document.bonePath, true);
            AppendBoolProperty(builder, "bonePresent", document.bonePresent, true);
            AppendBoolProperty(builder, "bindposePresent", document.bindposePresent, true);
            AppendFloatArrayProperty(builder, "boneToCharacterRoot", document.boneToCharacterRoot, true);
            AppendFloatArrayProperty(builder, "boneLocalToWorld", document.boneLocalToWorld, true);
            AppendFloatArrayProperty(builder, "boneWorldToLocal", document.boneWorldToLocal, true);
            AppendFloatArrayProperty(builder, "bindpose", document.bindpose, true);
            AppendFloatArrayProperty(builder, "expectedBindposeAtCapture", document.expectedBindposeAtCapture, true);
            AppendFloatArrayProperty(builder, "skinFromMeshToCharacterRoot", document.skinFromMeshToCharacterRoot, true);
            AppendFloatProperty(builder, "bindposeCurrentMaxAbsError", document.bindposeCurrentMaxAbsError, true);
            AppendFloatProperty(builder, "bindposeCurrentRmsError", document.bindposeCurrentRmsError, true);
            builder.Append('}');
        }

        private static void AppendMaterial(StringBuilder builder, HeadHairMaterialDocument document)
        {
            builder.Append('{');
            AppendIntProperty(builder, "index", document.index, false);
            AppendStringProperty(builder, "name", document.name, true);
            AppendStringProperty(builder, "shader", document.shader, true);
            AppendIntProperty(builder, "renderQueue", document.renderQueue, true);
            AppendFloatArrayProperty(builder, "color", document.color, true);
            AppendStringProperty(builder, "mainTextureName", document.mainTextureName, true);
            AppendStringProperty(builder, "mainTextureFile", document.mainTextureFile, true);
            AppendStringProperty(builder, "mainTextureSha256", document.mainTextureSha256, true);
            AppendFloatArrayProperty(builder, "mainTextureScale", document.mainTextureScale, true);
            AppendFloatArrayProperty(builder, "mainTextureOffset", document.mainTextureOffset, true);
            builder.Append('}');
        }

        private static void AppendPropertyName(StringBuilder builder, string name, bool comma)
        {
            if (comma) builder.Append(',');
            AppendString(builder, name);
            builder.Append(':');
        }

        private static void AppendStringProperty(StringBuilder builder, string name, string value, bool comma)
        {
            AppendPropertyName(builder, name, comma);
            AppendString(builder, value);
        }

        private static void AppendIntProperty(StringBuilder builder, string name, int value, bool comma)
        {
            AppendPropertyName(builder, name, comma);
            builder.Append(value.ToString(CultureInfo.InvariantCulture));
        }

        private static void AppendLongProperty(StringBuilder builder, string name, long value, bool comma)
        {
            AppendPropertyName(builder, name, comma);
            builder.Append(value.ToString(CultureInfo.InvariantCulture));
        }

        private static void AppendBoolProperty(StringBuilder builder, string name, bool value, bool comma)
        {
            AppendPropertyName(builder, name, comma);
            builder.Append(value ? "true" : "false");
        }

        private static void AppendFloatProperty(StringBuilder builder, string name, float value, bool comma)
        {
            AppendPropertyName(builder, name, comma);
            AppendFloat(builder, value);
        }

        private static void AppendFloatArrayProperty(StringBuilder builder, string name, float[] values, bool comma)
        {
            AppendPropertyName(builder, name, comma);
            AppendFloatArray(builder, values);
        }

        private static void AppendStringArrayProperty(StringBuilder builder, string name, string[] values, bool comma)
        {
            AppendPropertyName(builder, name, comma);
            builder.Append('[');
            var safeValues = values ?? new string[0];
            for (var index = 0; index < safeValues.Length; index++)
            {
                if (index > 0) builder.Append(',');
                AppendString(builder, safeValues[index]);
            }
            builder.Append(']');
        }

        private static void AppendFloatArray(StringBuilder builder, float[] values)
        {
            builder.Append('[');
            var safeValues = values ?? new float[0];
            for (var index = 0; index < safeValues.Length; index++)
            {
                if (index > 0) builder.Append(',');
                AppendFloat(builder, safeValues[index]);
            }
            builder.Append(']');
        }

        private static void AppendFloat(StringBuilder builder, float value)
        {
            if (float.IsNaN(value) || float.IsInfinity(value)) builder.Append("null");
            else builder.Append(value.ToString("R", CultureInfo.InvariantCulture));
        }

        private static void AppendString(StringBuilder builder, string value)
        {
            builder.Append('"');
            foreach (var character in value ?? string.Empty)
            {
                switch (character)
                {
                    case '"': builder.Append("\\\""); break;
                    case '\\': builder.Append("\\\\"); break;
                    case '\b': builder.Append("\\b"); break;
                    case '\f': builder.Append("\\f"); break;
                    case '\n': builder.Append("\\n"); break;
                    case '\r': builder.Append("\\r"); break;
                    case '\t': builder.Append("\\t"); break;
                    default:
                        if (character < 32)
                            builder.Append("\\u").Append(((int)character).ToString("X4", CultureInfo.InvariantCulture));
                        else
                            builder.Append(character);
                        break;
                }
            }
            builder.Append('"');
        }

        private static void Write(string path, StringBuilder builder)
        {
            File.WriteAllText(path, builder.ToString(), new UTF8Encoding(false));
        }
    }
}
