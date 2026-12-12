using System.Globalization;
using System.IO;
using System.Text;

namespace KKChara.BepInEx
{
    internal static class NativeBodySnapshotManifest
    {
        public static void Write(string path, NativeBodySnapshotDocument document)
        {
            using (var writer = new StreamWriter(path, false, new UTF8Encoding(false)))
            {
                writer.WriteLine("{");
                WriteStringProperty(writer, "schema", document.schema, true);
                WriteStringProperty(writer, "character", document.character, true);
                WriteStringProperty(writer, "capturedAtUtc", document.capturedAtUtc, true);
                WriteStringProperty(writer, "poseMode", document.poseMode, true);
                WriteStringProperty(writer, "coordinateSpace", document.coordinateSpace, true);
                WriteStringProperty(writer, "rendererName", document.rendererName, true);
                WriteStringProperty(writer, "rendererPath", document.rendererPath, true);
                WriteStringProperty(writer, "rootBoneName", document.rootBoneName, true);
                WriteStringProperty(writer, "rootBonePath", document.rootBonePath, true);
                WriteStringProperty(writer, "skeletonRootName", document.skeletonRootName, true);
                WriteStringProperty(writer, "skeletonRootPath", document.skeletonRootPath, true);
                WriteStringProperty(writer, "hierarchyRootPath", document.hierarchyRootPath, true);
                WriteStringProperty(writer, "hierarchyRootParentPath", document.hierarchyRootParentPath, true);
                WriteStringProperty(writer, "hierarchyPolicy", document.hierarchyPolicy, true);
                WriteIntProperty(writer, "vertexCount", document.vertexCount, true);
                WriteIntProperty(writer, "subMeshCount", document.subMeshCount, true);
                WriteIntProperty(writer, "skinBoneCount", document.skinBoneCount, true);
                WriteIntProperty(writer, "bindPoseCount", document.bindPoseCount, true);
                WriteIntProperty(writer, "hierarchyBoneCount", document.hierarchyBoneCount, true);
                WriteIntProperty(writer, "blendShapeCount", document.blendShapeCount, true);
                WriteFloatArrayProperty(writer, "rendererToCharacterMatrix", document.rendererToCharacterMatrix, true);
                WriteFloatArrayProperty(writer, "rendererLocalToWorldMatrix", document.rendererLocalToWorldMatrix, true);
                WriteFloatArrayProperty(writer, "characterWorldToLocalMatrix", document.characterWorldToLocalMatrix, true);
                WriteFloatArrayProperty(writer, "boundsCenter", document.boundsCenter, true);
                WriteFloatArrayProperty(writer, "boundsExtents", document.boundsExtents, true);
                WriteStringArrayProperty(writer, "materials", document.materials, true);
                WriteDataFiles(writer, document.dataFiles);
                writer.WriteLine(",");
                WriteSubMeshes(writer, document.subMeshes);
                writer.WriteLine(",");
                WriteBones(writer, document.bones);
                writer.WriteLine(",");
                WriteBlendShapes(writer, document.blendShapes);
                writer.WriteLine();
                writer.WriteLine("}");
            }
        }

        private static void WriteDataFiles(TextWriter writer, NativeBodyDataFileDocument[] records)
        {
            writer.WriteLine("  \"dataFiles\": [");
            for (var index = 0; index < records.Length; index++)
            {
                var record = records[index];
                writer.WriteLine("    {");
                WriteStringProperty(writer, "role", record.role, true, 6);
                WriteStringProperty(writer, "file", record.file, true, 6);
                WriteStringProperty(writer, "elementType", record.elementType, true, 6);
                WriteIntProperty(writer, "components", record.components, true, 6);
                WriteIntProperty(writer, "count", record.count, true, 6);
                WriteLongProperty(writer, "bytes", record.bytes, true, 6);
                WriteStringProperty(writer, "sha256", record.sha256, false, 6);
                writer.Write("    }");
                writer.WriteLine(index + 1 < records.Length ? "," : string.Empty);
            }
            writer.Write("  ]");
        }

        private static void WriteSubMeshes(TextWriter writer, NativeBodySubMeshDocument[] records)
        {
            writer.WriteLine("  \"subMeshes\": [");
            for (var index = 0; index < records.Length; index++)
            {
                var record = records[index];
                writer.WriteLine("    {");
                WriteIntProperty(writer, "index", record.index, true, 6);
                WriteIntProperty(writer, "materialIndex", record.materialIndex, true, 6);
                WriteIntProperty(writer, "triangleCount", record.triangleCount, true, 6);
                WriteStringProperty(writer, "triangleRole", record.triangleRole, false, 6);
                writer.Write("    }");
                writer.WriteLine(index + 1 < records.Length ? "," : string.Empty);
            }
            writer.Write("  ]");
        }

        private static void WriteBones(TextWriter writer, NativeBodyBoneDocument[] records)
        {
            writer.WriteLine("  \"bones\": [");
            for (var index = 0; index < records.Length; index++)
            {
                var record = records[index];
                writer.WriteLine("    {");
                WriteStringProperty(writer, "name", record.name, true, 6);
                WriteStringProperty(writer, "path", record.path, true, 6);
                WriteStringProperty(writer, "parentPath", record.parentPath, true, 6);
                WriteIntProperty(writer, "skinIndex", record.skinIndex, true, 6);
                WriteStringProperty(writer, "transformAuthority", record.transformAuthority, true, 6);
                WriteFloatArrayProperty(writer, "localPosition", record.localPosition, true, 6);
                WriteFloatArrayProperty(writer, "localRotation", record.localRotation, true, 6);
                WriteFloatArrayProperty(writer, "localScale", record.localScale, true, 6);
                WriteFloatArrayProperty(writer, "localMatrix", record.localMatrix, true, 6);
                WriteFloatArrayProperty(writer, "currentRootMatrix", record.currentRootMatrix, true, 6);
                WriteFloatArrayProperty(writer, "worldMatrix", record.worldMatrix, true, 6);
                WriteFloatArrayProperty(writer, "bindPose", record.bindPose, true, 6);
                WriteFloatArrayProperty(writer, "bindRootMatrix", record.bindRootMatrix, false, 6);
                writer.Write("    }");
                writer.WriteLine(index + 1 < records.Length ? "," : string.Empty);
            }
            writer.Write("  ]");
        }

        private static void WriteBlendShapes(TextWriter writer, NativeBodyBlendShapeDocument[] records)
        {
            writer.WriteLine("  \"blendShapes\": [");
            for (var index = 0; index < records.Length; index++)
            {
                var record = records[index];
                writer.WriteLine("    {");
                WriteIntProperty(writer, "index", record.index, true, 6);
                WriteStringProperty(writer, "name", record.name, true, 6);
                writer.WriteLine("      \"frames\": [");
                for (var frameIndex = 0; frameIndex < record.frames.Length; frameIndex++)
                {
                    var frame = record.frames[frameIndex];
                    writer.WriteLine("        {");
                    WriteIntProperty(writer, "index", frame.index, true, 10);
                    WriteFloatProperty(writer, "weight", frame.weight, true, 10);
                    WriteStringProperty(writer, "deltaPositionRole", frame.deltaPositionRole, true, 10);
                    WriteStringProperty(writer, "deltaNormalRole", frame.deltaNormalRole, true, 10);
                    WriteStringProperty(writer, "deltaTangentRole", frame.deltaTangentRole, false, 10);
                    writer.Write("        }");
                    writer.WriteLine(frameIndex + 1 < record.frames.Length ? "," : string.Empty);
                }
                writer.WriteLine("      ]");
                writer.Write("    }");
                writer.WriteLine(index + 1 < records.Length ? "," : string.Empty);
            }
            writer.Write("  ]");
        }

        private static void WriteFloatArrayProperty(
            TextWriter writer,
            string name,
            float[] values,
            bool comma,
            int indent = 2)
        {
            writer.Write(new string(' ', indent));
            WriteString(writer, name);
            writer.Write(": ");
            WriteFloatArray(writer, values);
            writer.WriteLine(comma ? "," : string.Empty);
        }

        private static void WriteStringArrayProperty(
            TextWriter writer,
            string name,
            string[] values,
            bool comma,
            int indent = 2)
        {
            writer.Write(new string(' ', indent));
            WriteString(writer, name);
            writer.Write(": [");
            for (var index = 0; index < values.Length; index++)
            {
                if (index > 0)
                    writer.Write(", ");
                WriteString(writer, values[index]);
            }
            writer.WriteLine(comma ? "]," : "]");
        }

        private static void WriteFloatArray(TextWriter writer, float[] values)
        {
            writer.Write("[");
            for (var index = 0; index < values.Length; index++)
            {
                if (index > 0)
                    writer.Write(", ");
                writer.Write(values[index].ToString("R", CultureInfo.InvariantCulture));
            }
            writer.Write("]");
        }

        private static void WriteStringProperty(
            TextWriter writer,
            string name,
            string value,
            bool comma,
            int indent = 2)
        {
            writer.Write(new string(' ', indent));
            WriteString(writer, name);
            writer.Write(": ");
            WriteString(writer, value);
            writer.WriteLine(comma ? "," : string.Empty);
        }

        private static void WriteIntProperty(
            TextWriter writer,
            string name,
            int value,
            bool comma,
            int indent = 2)
        {
            WriteNumberProperty(writer, name, value.ToString(CultureInfo.InvariantCulture), comma, indent);
        }

        private static void WriteLongProperty(
            TextWriter writer,
            string name,
            long value,
            bool comma,
            int indent = 2)
        {
            WriteNumberProperty(writer, name, value.ToString(CultureInfo.InvariantCulture), comma, indent);
        }

        private static void WriteFloatProperty(
            TextWriter writer,
            string name,
            float value,
            bool comma,
            int indent = 2)
        {
            WriteNumberProperty(writer, name, value.ToString("R", CultureInfo.InvariantCulture), comma, indent);
        }

        private static void WriteNumberProperty(
            TextWriter writer,
            string name,
            string value,
            bool comma,
            int indent)
        {
            writer.Write(new string(' ', indent));
            WriteString(writer, name);
            writer.Write(": ");
            writer.Write(value);
            writer.WriteLine(comma ? "," : string.Empty);
        }

        private static void WriteString(TextWriter writer, string value)
        {
            writer.Write('"');
            if (value != null)
            {
                for (var index = 0; index < value.Length; index++)
                {
                    var character = value[index];
                    switch (character)
                    {
                        case '"': writer.Write("\\\""); break;
                        case '\\': writer.Write("\\\\"); break;
                        case '\n': writer.Write("\\n"); break;
                        case '\r': writer.Write("\\r"); break;
                        case '\t': writer.Write("\\t"); break;
                        default: writer.Write(character); break;
                    }
                }
            }
            writer.Write('"');
        }
    }
}
