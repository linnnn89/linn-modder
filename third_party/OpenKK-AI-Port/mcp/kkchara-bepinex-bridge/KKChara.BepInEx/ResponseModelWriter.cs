using System.Globalization;
using System.IO;
using System.Text;

namespace KKChara.BepInEx
{
    internal static class ResponseModelWriter
    {
        public static void Write(string path, ResponseDocument document)
        {
            using (var writer = new StreamWriter(path, false, new UTF8Encoding(false)))
            {
                writer.WriteLine("{");
                WriteStringProperty(writer, "schema", "kkchara.response.v1", true);
                WriteStringProperty(writer, "domain", document.domain, true);
                writer.WriteLine("  \"context\": {");
                WriteIntegerProperty(writer, "head_id", document.headId, false, 4);
                writer.WriteLine("  },");
                WriteStringArrayProperty(writer, "slider_names", document.sliderNames, true);
                WriteFloatArrayProperty(writer, "baseline_values", document.baselineValues, true);
                WriteFloatArrayProperty(writer, "sample_values", document.sampleValues, true);
                WriteFloatArrayProperty(writer, "baseline_features", document.baselineFeatures, true);
                WriteFloatMatrixProperty(writer, "sample_features", document.sampleFeatures, true);
                writer.WriteLine("  \"feature_descriptor\": {");
                WriteStringProperty(writer, "kind", document.featureKind, true, 4);
                if (document.featureKind == "bone-positions")
                {
                    WriteStringArrayProperty(writer, "bone_names", document.featureNames, true, 4);
                    WriteStringArrayProperty(writer, "bone_paths", document.featurePaths, true, 4);
                    WriteIntegerProperty(writer, "bone_count", document.featureNames.Length, true, 4);
                }
                else
                {
                    WriteStringProperty(writer, "renderer_name", document.rendererName, true, 4);
                    WriteStringProperty(writer, "renderer_path", document.rendererPath, true, 4);
                    WriteIntegerProperty(writer, "vertex_count", document.vertexCount, true, 4);
                }
                WriteStringProperty(writer, "components", "xyz", true, 4);
                WriteStringProperty(writer, "space", "ChaControl-local", false, 4);
                writer.WriteLine("  },");
                writer.WriteLine("  \"sampling\": {");
                WriteStringProperty(writer, "method", "one-sided-local-perturbation", true, 4);
                WriteFloatProperty(writer, "requested_delta", document.sampleDelta, true, 4);
                WriteIntegerProperty(
                    writer,
                    "settle_frames",
                    document.settleFrames,
                    !string.IsNullOrEmpty(document.sourcePlan),
                    4);
                if (!string.IsNullOrEmpty(document.sourcePlan))
                    WriteStringProperty(writer, "source_plan", document.sourcePlan, false, 4);
                writer.WriteLine("  }");
                writer.WriteLine("}");
            }
        }

        private static void WriteStringProperty(TextWriter writer, string name, string value, bool comma)
        {
            WriteStringProperty(writer, name, value, comma, 2);
        }

        private static void WriteStringProperty(TextWriter writer, string name, string value, bool comma, int indent)
        {
            WriteIndent(writer, indent);
            WriteString(writer, name);
            writer.Write(": ");
            WriteString(writer, value);
            writer.WriteLine(comma ? "," : string.Empty);
        }

        private static void WriteIntegerProperty(TextWriter writer, string name, int value, bool comma, int indent)
        {
            WriteIndent(writer, indent);
            WriteString(writer, name);
            writer.Write(": ");
            writer.Write(value.ToString(CultureInfo.InvariantCulture));
            writer.WriteLine(comma ? "," : string.Empty);
        }

        private static void WriteFloatProperty(TextWriter writer, string name, float value, bool comma, int indent)
        {
            WriteIndent(writer, indent);
            WriteString(writer, name);
            writer.Write(": ");
            WriteFloat(writer, value);
            writer.WriteLine(comma ? "," : string.Empty);
        }

        private static void WriteStringArrayProperty(TextWriter writer, string name, string[] values, bool comma)
        {
            WriteStringArrayProperty(writer, name, values, comma, 2);
        }

        private static void WriteStringArrayProperty(
            TextWriter writer,
            string name,
            string[] values,
            bool comma,
            int indent)
        {
            WriteIndent(writer, indent);
            WriteString(writer, name);
            writer.Write(": [");
            for (var index = 0; index < values.Length; index++)
            {
                if (index > 0)
                    writer.Write(", ");
                WriteString(writer, values[index]);
            }
            writer.Write("]");
            writer.WriteLine(comma ? "," : string.Empty);
        }

        private static void WriteFloatArrayProperty(TextWriter writer, string name, float[] values, bool comma)
        {
            WriteIndent(writer, 2);
            WriteString(writer, name);
            writer.Write(": ");
            WriteFloatArray(writer, values);
            writer.WriteLine(comma ? "," : string.Empty);
        }

        private static void WriteFloatMatrixProperty(TextWriter writer, string name, float[][] values, bool comma)
        {
            WriteIndent(writer, 2);
            WriteString(writer, name);
            writer.WriteLine(": [");
            for (var index = 0; index < values.Length; index++)
            {
                WriteIndent(writer, 4);
                WriteFloatArray(writer, values[index]);
                writer.WriteLine(index + 1 < values.Length ? "," : string.Empty);
            }
            WriteIndent(writer, 2);
            writer.Write("]");
            writer.WriteLine(comma ? "," : string.Empty);
        }

        private static void WriteFloatArray(TextWriter writer, float[] values)
        {
            writer.Write("[");
            for (var index = 0; index < values.Length; index++)
            {
                if (index > 0)
                    writer.Write(",");
                WriteFloat(writer, values[index]);
            }
            writer.Write("]");
        }

        private static void WriteFloat(TextWriter writer, float value)
        {
            writer.Write(value.ToString("R", CultureInfo.InvariantCulture));
        }

        private static void WriteIndent(TextWriter writer, int count)
        {
            for (var index = 0; index < count; index++)
                writer.Write(' ');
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
                        case '\b': writer.Write("\\b"); break;
                        case '\f': writer.Write("\\f"); break;
                        case '\n': writer.Write("\\n"); break;
                        case '\r': writer.Write("\\r"); break;
                        case '\t': writer.Write("\\t"); break;
                        default:
                            if (character < 0x20)
                            {
                                writer.Write("\\u");
                                writer.Write(((int)character).ToString("x4", CultureInfo.InvariantCulture));
                            }
                            else
                            {
                                writer.Write(character);
                            }
                            break;
                    }
                }
            }
            writer.Write('"');
        }
    }
}
