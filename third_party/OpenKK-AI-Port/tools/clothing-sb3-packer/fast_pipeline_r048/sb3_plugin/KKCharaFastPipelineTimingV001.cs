using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Text;
using SB3Utility;

namespace KKChara.FastPipeline.TimingV001
{
    public static class StageTiming
    {
        private static readonly Dictionary<string, Stopwatch> Active = new Dictionary<string, Stopwatch>();

        [Plugin]
        public static void BeginFastStageTimerV001(string name)
        {
            if (Active.ContainsKey(name)) throw new InvalidOperationException("Timer already active: " + name);
            Active.Add(name, Stopwatch.StartNew());
        }

        [Plugin]
        public static void EndFastStageTimerV001(string name, string reportPath)
        {
            Stopwatch timer;
            if (!Active.TryGetValue(name, out timer)) throw new InvalidOperationException("Timer not active: " + name);
            timer.Stop();
            Active.Remove(name);
            Directory.CreateDirectory(Path.GetDirectoryName(reportPath));
            File.AppendAllText(reportPath, name + "\t" + timer.Elapsed.TotalSeconds.ToString("R", CultureInfo.InvariantCulture)
                + Environment.NewLine, new UTF8Encoding(false));
        }
    }
}
