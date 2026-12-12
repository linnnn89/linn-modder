using System.Globalization;
using System.IO;
using System.Text;

namespace KKChara.BepInEx
{
    internal static class BoneManifest
    {
        public static void Write(string path, BoneDocument[] bones)
        {
            using (var writer = new StreamWriter(path, false, new UTF8Encoding(false)))
            {
                writer.WriteLine("[");
                for (var index = 0; index < bones.Length; index++)
                {
                    var bone = bones[index];
                    writer.WriteLine("  {");
                    WriteStringProperty(writer, "name", bone.name, true);
                    WriteStringProperty(writer, "path", bone.path, true);
                    WriteStringProperty(writer, "parent", bone.parent, true);
                    writer.Write("    \"position\": [");
                    for (var component = 0; component < bone.position.Length; component++)
                    {
                        if (component > 0)
                            writer.Write(", ");
                        writer.Write(bone.position[component].ToString("R", CultureInfo.InvariantCulture));
                    }
                    writer.WriteLine("]");
                    writer.Write("  }");
                    writer.WriteLine(index + 1 < bones.Length ? "," : string.Empty);
                }
                writer.WriteLine("]");
            }
        }

        private static void WriteStringProperty(TextWriter writer, string name, string value, bool comma)
        {
            writer.Write("    ");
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
