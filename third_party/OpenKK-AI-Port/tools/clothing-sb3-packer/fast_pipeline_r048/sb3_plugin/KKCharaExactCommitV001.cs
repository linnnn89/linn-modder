using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Text;
using System.Collections.Generic;
using System.Security.Cryptography;
using SB3Utility;
using UnityPlugin;

namespace KKChara.FastPipeline.ExactCommitV001
{
    public static class ExactCommit
    {
        private const string MarkerPrefix = "__kkappearance_shader_v003_r006_";

        private static Texture2D UniqueTexture(UnityParser parser, string name)
        {
            Texture2D result = null;
            foreach (Component component in new List<Component>(parser.Cabinet.Components))
            {
                if (component.classID() != UnityClassID.Texture2D) continue;
                var texture = component as Texture2D ?? parser.Cabinet.LoadComponent(component.pathID) as Texture2D;
                if (texture == null || texture.m_Name != name) continue;
                if (result != null) throw new InvalidDataException("Ambiguous declared texture: " + name);
                result = texture;
            }
            if (result == null || result.image_data == null || result.image_data.Length == 0)
                throw new InvalidDataException("Missing declared texture payload: " + name);
            return result;
        }

        private static string TextureSignature(Texture2D texture)
        {
            using (var hash = SHA256.Create())
                return texture.m_Width + "x" + texture.m_Height + ":" + texture.m_TextureFormat + ":" + texture.m_MipCount
                    + ":" + texture.m_ColorSpace + ":" + BitConverter.ToString(hash.ComputeHash(texture.image_data)).Replace("-", "");
        }

        [Plugin]
        public static void RestoreDeclaredP4TexturesR048(UnityParser parser, UnityParser sourceParser, string namesCsv, string reportPath, bool auditOnly)
        {
            if (File.Exists(reportPath)) throw new IOException("Texture report already exists.");
            var rows = new List<string>(); var seen = new HashSet<string>(StringComparer.Ordinal);
            foreach (var name in namesCsv.Split(','))
            {
                if (String.IsNullOrEmpty(name) || !seen.Add(name)) throw new InvalidDataException("Empty or duplicate declared texture.");
                var source = UniqueTexture(sourceParser, name); var target = UniqueTexture(parser, name);
                var pathId = target.pathID;
                if (!auditOnly)
                {
                    source.CopyAttributesTo(target);
                    source.CopyImageTo(target);
                    // The source bytes are resident. Do not retain a placeholder's
                    // streamed payload descriptor or convert gamma/compression.
                    target.m_StreamData.offset = 0; target.m_StreamData.size = 0; target.m_StreamData.path = "";
                }
                if (pathId != target.pathID || TextureSignature(source) != TextureSignature(target))
                    throw new InvalidDataException("Declared P4 texture payload differs: " + name);
                rows.Add(name + "\t" + pathId + "\t" + TextureSignature(target));
            }
            if (rows.Count == 0) throw new InvalidDataException("No declared P4 textures.");
            rows.Add("status=PASS_DECLARED_P4_TEXTURE_PAYLOAD_R048");
            File.WriteAllLines(reportPath, rows.ToArray(), new UTF8Encoding(false));
        }

        // R004 can reuse only a committed shader. A newly allocated Shader is
        // resident and has PathID zero until SaveUnity3d assigns its real ID.
        // Do not materialize lazy components or guess/assign IDs here.
        public static bool HasPendingShader(AssetCabinet cabinet)
        {
            foreach (Component component in cabinet.Components)
            {
                Shader shader = component as Shader;
                if (shader == null || !shader.m_Name.StartsWith(MarkerPrefix, StringComparison.Ordinal)) continue;
                if (shader.file != cabinet || shader.m_Name.Length != MarkerPrefix.Length + 64)
                    throw new InvalidDataException("Invalid resident ExactMaterial shader marker");
                if (shader.pathID == 0) return true;
            }
            return false;
        }

        [Plugin]
        public static Unity3dEditor CommitPendingExactShaderV001(
            Unity3dEditor editor, string timingName, string timingPath)
        {
            if (editor == null || editor.Parser == null) throw new ArgumentNullException("editor");
            if (!HasPendingShader(editor.Parser.Cabinet)) return editor;
            Stopwatch timer = Stopwatch.StartNew();
            string path = editor.Parser.FilePath;
            editor.SaveUnity3d(keepBackup: false, backupExtension: ".unit-y3d",
                background: false, clearMainAsset: true, pathIDsMode: -1,
                compressionLevel: 2, compressionBufferSize: 262144);
            editor.Parser.Dispose();
            UnityParser reopened = new UnityParser(path);
            Unity3dEditor result;
            try
            {
                result = new Unity3dEditor(reopened);
                if (HasPendingShader(reopened.Cabinet))
                    throw new InvalidDataException("ExactMaterial shader remained uncommitted after save");
            }
            catch
            {
                reopened.Dispose();
                throw;
            }
            timer.Stop();
            if (!String.IsNullOrEmpty(timingPath))
                File.AppendAllText(timingPath, timingName + "\t"
                    + timer.Elapsed.TotalSeconds.ToString("R", CultureInfo.InvariantCulture)
                    + Environment.NewLine, new UTF8Encoding(false));
            return result;
        }

        [Plugin]
        public static UnityParser ExactEditorParserV001(Unity3dEditor editor)
        {
            return editor.Parser;
        }
    }
}
