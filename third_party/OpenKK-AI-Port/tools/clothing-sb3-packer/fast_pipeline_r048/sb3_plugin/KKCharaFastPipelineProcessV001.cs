using SB3Utility;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

namespace KKChara.FastPipeline.V001
{
    public static class FastPipelineProcess
    {
        private const string UnityMarker = "PASS_FAST_PIPELINE_UNITY_BATCH_V001";
        private const string ReadyMarker = "READY_FAST_PIPELINE_UNITY_RAW_P5_V001";
        private const string FinalizeMarker = "FINALIZE_FAST_PIPELINE_UNITY_POST_EXACT_V001";
        private static Process residentUnity;
        private static string residentLogPath;
        private static string residentFinalizeRequestPath;
        private static int residentTimeoutSeconds;

        private static string Sha256(string path)
        {
            using (FileStream stream = File.OpenRead(path))
            using (SHA256 digest = SHA256.Create())
            {
                byte[] value = digest.ComputeHash(stream);
                StringBuilder text = new StringBuilder(value.Length * 2);
                foreach (byte item in value) text.Append(item.ToString("X2"));
                return text.ToString();
            }
        }

        private static string Quote(string value)
        {
            return "\"" + value.Replace("\"", "\\\"") + "\"";
        }

        private static void PatchRuntimeJobs(string patchTsv)
        {
            foreach (string raw in File.ReadAllLines(patchTsv, Encoding.UTF8))
            {
                string line = raw.Trim();
                if (line.Length == 0 || line.StartsWith("#", StringComparison.Ordinal)) continue;
                string[] columns = line.Split('\t');
                if (columns.Length != 4) throw new InvalidDataException("Invalid runtime hash patch row: " + line);
                string template = Path.GetFullPath(columns[0]);
                string runtime = Path.GetFullPath(columns[1]);
                string input = Path.GetFullPath(columns[2]);
                string token = columns[3];
                if (!File.Exists(template) || !File.Exists(input))
                    throw new FileNotFoundException("Runtime hash patch input is missing: " + line);
                if (File.Exists(runtime)) throw new IOException("Refusing to overwrite runtime Unity job: " + runtime);
                string text = File.ReadAllText(template, Encoding.UTF8);
                int first = text.IndexOf(token, StringComparison.Ordinal);
                if (first < 0 || text.IndexOf(token, first + token.Length, StringComparison.Ordinal) >= 0)
                    throw new InvalidDataException("Runtime hash token must occur exactly once: " + token);
                Directory.CreateDirectory(Path.GetDirectoryName(runtime));
                File.WriteAllText(runtime, text.Replace(token, Sha256(input)), new UTF8Encoding(false));
            }
        }

        private static void PatchPostExactJobs(string patchTsv)
        {
            foreach (string raw in File.ReadAllLines(patchTsv, Encoding.UTF8))
            {
                string line = raw.Trim();
                if (line.Length == 0 || line.StartsWith("#", StringComparison.Ordinal)) continue;
                string[] columns = line.Split('\t');
                if (columns.Length != 6) throw new InvalidDataException("Invalid post-Exact hash patch row: " + line);
                string template = Path.GetFullPath(columns[0]);
                string runtime = Path.GetFullPath(columns[1]);
                string componentJob = Path.GetFullPath(columns[2]);
                string componentToken = columns[3];
                string bundle = Path.GetFullPath(columns[4]);
                string bundleToken = columns[5];
                if (!File.Exists(template) || !File.Exists(componentJob) || !File.Exists(bundle))
                    throw new FileNotFoundException("Post-Exact hash patch input is missing: " + line);
                if (File.Exists(runtime)) throw new IOException("Refusing to overwrite post-Exact Unity job: " + runtime);
                if (componentToken == bundleToken) throw new InvalidDataException("Post-Exact hash tokens must be distinct");
                string text = File.ReadAllText(template, Encoding.UTF8);
                text = ReplaceExactlyOnce(text, componentToken, Sha256(componentJob));
                text = ReplaceExactlyOnce(text, bundleToken, Sha256(bundle));
                Directory.CreateDirectory(Path.GetDirectoryName(runtime));
                File.WriteAllText(runtime, text, new UTF8Encoding(false));
            }
        }

        private static string ReplaceExactlyOnce(string text, string token, string value)
        {
            int first = text.IndexOf(token, StringComparison.Ordinal);
            if (first < 0 || text.IndexOf(token, first + token.Length, StringComparison.Ordinal) >= 0)
                throw new InvalidDataException("Runtime hash token must occur exactly once: " + token);
            return text.Replace(token, value);
        }

        private static void PublishMarker(string path, string marker)
        {
            string full = Path.GetFullPath(path);
            Directory.CreateDirectory(Path.GetDirectoryName(full));
            string temporary = full + ".tmp." + Process.GetCurrentProcess().Id;
            if (File.Exists(full) || File.Exists(temporary)) throw new IOException("Refusing to overwrite resident marker: " + full);
            File.WriteAllText(temporary, marker + Environment.NewLine, new UTF8Encoding(false));
            File.Move(temporary, full);
        }

        private static void DisposeResident(bool kill)
        {
            if (residentUnity != null)
            {
                if (kill)
                {
                    try { if (!residentUnity.HasExited) residentUnity.Kill(); } catch { }
                }
                try { residentUnity.Dispose(); } catch { }
            }
            residentUnity = null;
            residentLogPath = null;
            residentFinalizeRequestPath = null;
            residentTimeoutSeconds = 0;
        }

        private static void ValidateUnityTerminalLog()
        {
            if (String.IsNullOrEmpty(residentLogPath) || !File.Exists(residentLogPath))
                throw new FileNotFoundException("Unity batch log is missing", residentLogPath);
            string log = File.ReadAllText(residentLogPath, Encoding.UTF8);
            int markerCount = 0;
            int offset = 0;
            while ((offset = log.IndexOf(UnityMarker, offset, StringComparison.Ordinal)) >= 0)
            {
                markerCount++;
                offset += UnityMarker.Length;
            }
            if (markerCount != 1) throw new InvalidDataException("Unity batch requires one exact terminal marker");
        }

        [Plugin]
        public static void DisposeSb3StreamOwnerV001(object value)
        {
            if (value == null || value.GetType().FullName != "UnityPlugin.UnityParser")
                throw new ArgumentException("SB3 stream owner must be a UnityParser", "value");
            IDisposable disposable = value as IDisposable;
            if (disposable == null) throw new InvalidOperationException("UnityParser is not disposable");
            disposable.Dispose();
            Console.WriteLine("PASS_FAST_PIPELINE_SB3_STREAM_OWNER_DISPOSE_V001");
        }

        [Plugin]
        public static void CollectReleasedSb3ObjectsV001()
        {
            GC.Collect();
            GC.WaitForPendingFinalizers();
            GC.Collect();
            Console.WriteLine("PASS_FAST_PIPELINE_SB3_OBJECT_COLLECT_V001");
        }

        [Plugin]
        public static int EncodeTextureEditorIndexV001(int componentIndex)
        {
            if (componentIndex < 0) throw new ArgumentOutOfRangeException("componentIndex");
            int encoded = checked(-componentIndex - 1);
            Console.WriteLine("PASS_FAST_PIPELINE_TEXTURE_EDITOR_INDEX_V001 componentIndex="
                + componentIndex + " encoded=" + encoded);
            return encoded;
        }

        [Plugin]
        public static void StartUnityBatchV001(
            string unityExe, string unityProject, string runtimeManifest, string hashPatchTsv,
            string readyPath, string finalizeRequestPath, string logPath, int timeoutSeconds)
        {
            if (residentUnity != null) throw new InvalidOperationException("A resident Unity batch is already active");
            if (!File.Exists(unityExe) || !Directory.Exists(unityProject) || !File.Exists(runtimeManifest) ||
                !File.Exists(hashPatchTsv))
                throw new FileNotFoundException("Unity batch executable, project, manifest, or patch plan is missing");
            if (timeoutSeconds < 1 || timeoutSeconds > 3600) throw new ArgumentOutOfRangeException("timeoutSeconds");
            if (File.Exists(logPath) || File.Exists(readyPath) || File.Exists(finalizeRequestPath))
                throw new IOException("Refusing to overwrite a resident Unity output or handshake path");
            PatchRuntimeJobs(hashPatchTsv);
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(logPath)));
            ProcessStartInfo info = new ProcessStartInfo();
            info.FileName = Path.GetFullPath(unityExe);
            info.Arguments = "-batchmode -quit -nographics -projectPath " + Quote(Path.GetFullPath(unityProject))
                + " -executeMethod KKCharaFastUnityBatchV001.BuildAll -fastManifest "
                + Quote(Path.GetFullPath(runtimeManifest)) + " -fastParentPid " + Process.GetCurrentProcess().Id
                + " -logFile " + Quote(Path.GetFullPath(logPath));
            info.WorkingDirectory = Path.GetDirectoryName(Path.GetFullPath(unityExe));
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            try
            {
                residentUnity = Process.Start(info);
                if (residentUnity == null) throw new InvalidOperationException("Unity process could not be started");
                residentLogPath = Path.GetFullPath(logPath);
                residentFinalizeRequestPath = Path.GetFullPath(finalizeRequestPath);
                residentTimeoutSeconds = timeoutSeconds;
                Stopwatch timer = Stopwatch.StartNew();
                while (!File.Exists(readyPath))
                {
                    if (residentUnity.HasExited)
                        throw new InvalidOperationException("Unity batch exited before its raw-P5 ready boundary, exit code " + residentUnity.ExitCode);
                    if (timer.Elapsed.TotalSeconds > timeoutSeconds)
                        throw new TimeoutException("Unity batch exceeded its raw-P5 ready timeout");
                    Thread.Sleep(200);
                }
                if (File.ReadAllText(readyPath, Encoding.UTF8).Trim() != ReadyMarker)
                    throw new InvalidDataException("Unity raw-P5 ready marker is invalid");
            }
            catch
            {
                DisposeResident(true);
                throw;
            }
        }

        [Plugin]
        public static void FinishUnityBatchV001(string postExactHashPatchTsv)
        {
            if (residentUnity == null || String.IsNullOrEmpty(residentFinalizeRequestPath))
                throw new InvalidOperationException("No resident Unity batch is active");
            bool completed = false;
            try
            {
                if (!File.Exists(postExactHashPatchTsv))
                    throw new FileNotFoundException("Post-Exact hash patch plan is missing", postExactHashPatchTsv);
                PatchPostExactJobs(postExactHashPatchTsv);
                PublishMarker(residentFinalizeRequestPath, FinalizeMarker);
                if (!residentUnity.WaitForExit(residentTimeoutSeconds * 1000))
                    throw new TimeoutException("Unity batch exceeded its post-Exact audit timeout");
                if (residentUnity.ExitCode != 0)
                    throw new InvalidOperationException("Unity batch returned exit code " + residentUnity.ExitCode);
                ValidateUnityTerminalLog();
                completed = true;
            }
            finally
            {
                DisposeResident(!completed);
            }
        }
    }
}
