using System.Globalization;
using System.IO;
using System.Text;

namespace KKChara.BepInEx
{
    internal static class SkinningManifest
    {
        public static void Write(string path, SkinningDocument document)
        {
            using (var writer = new StreamWriter(path, false, new UTF8Encoding(false)))
            {
                writer.WriteLine("{");
                WriteStringProperty(writer, "schema", "kkchara.skinning.v1", true);
                WriteStringProperty(writer, "rendererName", document.rendererName, true);
                WriteStringProperty(writer, "rendererPath", document.rendererPath, true);
                writer.Write("  \"localVertices\": ");
                WriteFloatArray(writer, document.localVertices);
                writer.WriteLine(",");
                writer.Write("  \"runtimeVertices\": ");
                WriteFloatArray(writer, document.runtimeVertices);
                writer.WriteLine(",");
                writer.Write("  \"localJacobians\": ");
                WriteFloatArray(writer, document.localJacobians);
                writer.WriteLine(",");
                writer.WriteLine("  \"bones\": [");
                for (var index = 0; index < document.bones.Length; index++)
                {
                    var bone = document.bones[index];
                    writer.WriteLine("    {");
                    WriteStringProperty(writer, "name", bone.name, true, 6);
                    WriteStringProperty(writer, "path", bone.path, true, 6);
                    writer.Write("      \"rootMatrix\": ");
                    WriteFloatArray(writer, bone.rootMatrix);
                    writer.WriteLine();
                    writer.Write("    }");
                    writer.WriteLine(index + 1 < document.bones.Length ? "," : string.Empty);
                }
                writer.WriteLine("  ],");
                writer.WriteLine("  \"weights\": [");
                for (var index = 0; index < document.weights.Length; index++)
                {
                    var weight = document.weights[index];
                    writer.Write("    {\"weights\": ");
                    WriteFloatArray(writer, weight.weights);
                    writer.Write(", \"boneIndices\": ");
                    WriteIntArray(writer, weight.boneIndices);
                    writer.Write("}");
                    writer.WriteLine(index + 1 < document.weights.Length ? "," : string.Empty);
                }
                writer.WriteLine("  ]");
                writer.WriteLine("}");
            }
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

        private static void WriteIntArray(TextWriter writer, int[] values)
        {
            writer.Write("[");
            for (var index = 0; index < values.Length; index++)
            {
                if (index > 0)
                    writer.Write(", ");
                writer.Write(values[index].ToString(CultureInfo.InvariantCulture));
            }
            writer.Write("]");
        }

        private static void WriteStringProperty(TextWriter writer, string name, string value, bool comma, int indent = 2)
        {
            writer.Write(new string(' ', indent));
            WriteString(writer, name);
            writer.Write(": ");
            WriteString(writer, value);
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
