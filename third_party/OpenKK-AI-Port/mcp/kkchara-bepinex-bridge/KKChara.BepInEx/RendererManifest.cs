using System.Globalization;
using System.IO;
using System.Text;

namespace KKChara.BepInEx
{
    internal static class RendererManifest
    {
        public static void Write(string path, RendererDocument[] renderers)
        {
            using (var writer = new StreamWriter(path, false, new UTF8Encoding(false)))
            {
                writer.WriteLine("[");
                for (var index = 0; index < renderers.Length; index++)
                {
                    var renderer = renderers[index];
                    writer.WriteLine("  {");
                    WriteProperty(writer, "name", renderer.name, true);
                    WriteProperty(writer, "path", renderer.path, true);
                    WriteProperty(writer, "category", renderer.category, true);
                    WriteProperty(writer, "vertices", renderer.vertices, true);
                    WriteProperty(writer, "triangles", renderer.triangles, true);
                    WriteProperty(writer, "uvs", renderer.uvs, true);
                    WriteProperty(writer, "subMeshes", renderer.subMeshes, true);
                    WriteProperty(writer, "meshFile", renderer.meshFile, true);
                    WriteStringArray(writer, "materials", renderer.materials, true);
                    WriteStringArray(writer, "shaders", renderer.shaders, true);
                    WriteStringArray(writer, "mainTextureNames", renderer.mainTextureNames, true);
                    WriteStringArray(writer, "mainTextureFiles", renderer.mainTextureFiles, true);
                    WriteFloatArray(writer, "mainTextureScale", renderer.mainTextureScale, true);
                    WriteFloatArray(writer, "mainTextureOffset", renderer.mainTextureOffset, false);
                    writer.Write("  }");
                    writer.WriteLine(index + 1 < renderers.Length ? "," : string.Empty);
                }
                writer.WriteLine("]");
            }
        }

        private static void WriteProperty(TextWriter writer, string name, string value, bool comma)
        {
            writer.Write("    ");
            WriteString(writer, name);
            writer.Write(": ");
            WriteString(writer, value);
            writer.WriteLine(comma ? "," : string.Empty);
        }

        private static void WriteProperty(TextWriter writer, string name, int value, bool comma)
        {
            writer.Write("    ");
            WriteString(writer, name);
            writer.Write(": ");
            writer.Write(value.ToString(CultureInfo.InvariantCulture));
            writer.WriteLine(comma ? "," : string.Empty);
        }

        private static void WriteStringArray(TextWriter writer, string name, string[] values, bool comma)
        {
            writer.Write("    ");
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

        private static void WriteFloatArray(TextWriter writer, string name, float[] values, bool comma)
        {
            writer.Write("    ");
            WriteString(writer, name);
            writer.Write(": [");
            for (var index = 0; index < values.Length; index++)
            {
                if (index > 0)
                    writer.Write(", ");
                writer.Write(values[index].ToString("R", CultureInfo.InvariantCulture));
            }
            writer.WriteLine(comma ? "]," : "]");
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
