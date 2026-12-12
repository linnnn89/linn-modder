using System;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using System.Text;
using BepInEx;
using BepInEx.Bootstrap;
using UnityEngine;

namespace KKChara.BepInEx
{
    [Serializable] public sealed class MakerPoseInfo
    {
        public string id, label, bundle, asset, state;
        public int index;
    }
    [Serializable] public sealed class MakerReloadInfo
    {
        public bool commitSucceeded, refreshCompleted;
        public int added, updated, removed, failed, refreshedCharacters, refreshedMakerLists, refreshFailures;
        public string[] addedFiles, updatedFiles, removedFiles, failures;
    }

    public sealed partial class LiveMakerControl
    {
        private const BindingFlags InstanceMembers = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
        private static bool ReadOnlyAction(string action)
        {
            return action == "status" || action == "camera-get" || action == "pose-list"
                || action == "pose-get";
        }

        private static ChaCustom.CustomBase CustomBase()
        {
            var value = UnityEngine.Object.FindObjectOfType<ChaCustom.CustomBase>();
            if (value == null || value.lstPose == null || value.lstPose.Count == 0)
                throw new InvalidOperationException("Maker pose catalog is not ready.");
            return value;
        }
        private static MakerPoseInfo[] PoseCatalog()
        {
            var rows = CustomBase().lstPose;
            var result = new List<MakerPoseInfo>();
            for (int i = 0; i < rows.Count; i++)
            {
                var row = rows[i].list;
                if (row.Count < 5) throw new InvalidOperationException("Malformed Maker pose catalog.");
                // Base/DLC catalogs reuse numeric IDs. The row plus pinned catalog identity is unique.
                result.Add(new MakerPoseInfo { id = row[0] + ":" + i, bundle = row[1], asset = row[2], label = row[3], state = row[4], index = i });
            }
            return result.ToArray();
        }
        private static string PoseHash(MakerPoseInfo[] poses)
        {
            var text = new StringBuilder();
            foreach (var pose in poses) text.Append(SerializeDto(pose)).Append('\n');
            return Hash(Encoding.UTF8.GetBytes(text.ToString()));
        }
        private static void FillPose(LiveMakerResponse result, ChaControl cha, bool includeCatalog)
        {
            var catalog = PoseCatalog(); var current = CustomBase();
            result.poseCatalogSha256 = PoseHash(catalog);
            if (includeCatalog) result.poses = catalog;
            foreach (var pose in catalog)
                if (pose.bundle == current.animeAssetBundleName && pose.asset == current.animeAssetName && pose.state == current.animeStateName)
                { result.pose = pose; break; }
            if (cha.animBody != null) result.normalizedTime = cha.animBody.GetCurrentAnimatorStateInfo(0).normalizedTime % 1f;
        }
        private static void SetPose(LiveMakerRequest request)
        {
            var poses = PoseCatalog();
            if (!string.Equals(request.expectedPoseCatalogSha256, PoseHash(poses), StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Maker pose catalog changed; refresh pose-list.");
            MakerPoseInfo selected = null;
            foreach (var pose in poses) if (pose.id == request.poseId) selected = pose;
            if (selected == null) throw new InvalidOperationException("Pose ID is not available for this character.");
            var draw = UnityEngine.Object.FindObjectOfType<ChaCustom.CvsDrawCtrl>();
            if (draw == null) throw new InvalidOperationException("Maker draw controller is unavailable.");
            // Synchronize native dropdown state without screen input, then use the native force API
            // so re-selecting the current pose also applies the requested normalized time.
            var dropdown = typeof(ChaCustom.CvsDrawCtrl).GetField("ddPose").GetValue(draw);
            dropdown.GetType().GetProperty("value").SetValue(dropdown, selected.index, null);
            draw.ChangeAnimationForce(selected.index, request.normalizedTime);
        }

        private static object ReadProperty(object obj, string name)
        {
            return obj.GetType().GetProperty(name, BindingFlags.Instance | BindingFlags.Public).GetValue(obj, null);
        }
        private IEnumerator ReloadZipmods(LiveMakerResponse response)
        {
            BaseUnityPlugin plugin = null; FieldInfo busy = null, pending = null; object result = null;
            bool ownsBusy = false;
            try
            {
                global::BepInEx.PluginInfo info;
                if (!Chainloader.PluginInfos.TryGetValue("com.bepis.bepinex.sideloader", out info) || info.Instance == null)
                    throw new InvalidOperationException("Loaded Sideloader plugin not found.");
                plugin = info.Instance; var type = plugin.GetType();
                busy = type.GetField("_hotReloadInProgress", InstanceMembers);
                pending = type.GetField("_hotReloadPendingAssetRefreshes", InstanceMembers);
                var method = type.GetMethod("ReloadZipmods", Type.EmptyTypes);
                if (busy == null || pending == null || method == null)
                    throw new InvalidOperationException("Installed Sideloader lacks the qualified background reload API.");
                if ((bool)busy.GetValue(plugin) || (int)pending.GetValue(plugin) != 0)
                    throw new InvalidOperationException("Another Sideloader reload/refresh is in progress.");
                busy.SetValue(plugin, true); ownsBusy = true;
                result = method.Invoke(plugin, null);
            }
            catch (Exception error) { response.message = error.ToString(); }
            if (result != null)
            {
                var deadline = Time.realtimeSinceStartup + 60;
                while ((int)pending.GetValue(plugin) > 0 && Time.realtimeSinceStartup < deadline) yield return null;
                try
                {
                    response.zipmodReload = new MakerReloadInfo {
                        commitSucceeded = (bool)ReadProperty(result, "CommitSucceeded"),
                        refreshCompleted = (int)pending.GetValue(plugin) == 0,
                        added = (int)ReadProperty(result, "AddedCount"), updated = (int)ReadProperty(result, "UpdatedCount"),
                        removed = (int)ReadProperty(result, "RemovedCount"), failed = (int)ReadProperty(result, "FailedCount"),
                        refreshedCharacters = (int)ReadProperty(result, "RefreshedCharacterCount"),
                        refreshedMakerLists = (int)ReadProperty(result, "RefreshedMakerListCount"),
                        refreshFailures = (int)ReadProperty(result, "AssetRefreshFailureCount"),
                        addedFiles = (string[])ReadProperty(result, "AddedFiles"), updatedFiles = (string[])ReadProperty(result, "UpdatedFiles"),
                        removedFiles = (string[])ReadProperty(result, "RemovedFiles"), failures = (string[])ReadProperty(result, "FailureDetails")
                    };
                    var r = response.zipmodReload;
                    if (!r.commitSucceeded || !r.refreshCompleted || r.failed != 0 || r.refreshFailures != 0)
                        response.message = "Sideloader reload/refresh incomplete; inspect zipmodReload. Do not blindly retry.";
                }
                catch (Exception error) { response.message = error.ToString(); }
            }
            if (ownsBusy) busy.SetValue(plugin, false);
        }
        // Unity 5.6 JsonUtility drops nested DTOs from byte-loaded sidecar assemblies.
        // This serializer is limited to our public-field response DTOs and primitive arrays.
        internal static string SerializeDto(object value)
        {
            if (value == null) return "null";
            if (value is string)
            {
                var text = new StringBuilder("\"");
                foreach (char c in (string)value)
                {
                    if (c == '"' || c == '\\') text.Append('\\').Append(c);
                    else if (c < 32) text.Append("\\u").Append(((int)c).ToString("x4"));
                    else text.Append(c);
                }
                return text.Append('"').ToString();
            }
            if (value is bool) return (bool)value ? "true" : "false";
            if (value is int || value is long) return Convert.ToString(value, System.Globalization.CultureInfo.InvariantCulture);
            if (value is float || value is double)
            {
                double number = Convert.ToDouble(value);
                if (double.IsNaN(number) || double.IsInfinity(number)) throw new InvalidOperationException("Nonfinite DTO number.");
                return number.ToString("R", System.Globalization.CultureInfo.InvariantCulture);
            }
            var array = value as Array;
            var parts = new List<string>();
            if (array != null)
            {
                foreach (var item in array) parts.Add(SerializeDto(item));
                return "[" + string.Join(",", parts.ToArray()) + "]";
            }
            if (value.GetType().Assembly != typeof(LiveMakerResponse).Assembly)
                throw new InvalidOperationException("Unsupported response DTO type.");
            foreach (var field in value.GetType().GetFields(BindingFlags.Public | BindingFlags.Instance))
                parts.Add(SerializeDto(field.Name) + ":" + SerializeDto(field.GetValue(value)));
            return "{" + string.Join(",", parts.ToArray()) + "}";
        }
    }
}
