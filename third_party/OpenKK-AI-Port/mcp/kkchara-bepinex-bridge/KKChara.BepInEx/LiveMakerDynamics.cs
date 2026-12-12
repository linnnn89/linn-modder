using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using BepInEx.Bootstrap;
using UnityEngine;

namespace KKChara.BepInEx
{
    [Serializable] public sealed class MakerDynamicState
    {
        public string schema = "kkchara.dynamic-session.v1";
        public bool active, legacyEditorLoaded, distributionEditorLoaded, cardSaveRequired;
        public string sessionId, legacyEditorVersion, persistence, monitorPath, monitorState, monitorError;
        public int revision, monitorSamples;
        public float leaseRemainingSeconds;
        public MakerDynamicInfo[] components;
    }
    [Serializable] public sealed class MakerDynamicExport
    {
        public string schema = "kkchara.dynamic-runtime-export.v1";
        public string character, fullname, sessionId, capturedAtUtc;
        public int characterInstanceId, coordinate, revision;
        public bool zipmodWritten = false;
        public string scope = "Native DynamicBone snapshot; production asset/root/collider mapping required before P5 baking.";
        public MakerDynamicInfo[] components;
        public MakerPoseTrace[] poseTraces;
    }
    [Serializable] public sealed class MakerPoseTrace
    {
        public string pose, path;
        public int samples, animationStateHash, revision;
    }
    [Serializable] public sealed class MakerDynamicTraceHeader
    {
        public string schema = "kkchara.dynamic-trace.v1", kind = "header";
        public string sampling = "WaitForEndOfFrame after actual game LateUpdate; no synthetic physics steps", matrixLayout = "column-major";
        public MakerDynamicExport selection;
        public string rendererPath;
        public int rendererInstanceId, meshInstanceId;
        public int[] triangles;
    }
    [Serializable] public sealed class MakerDynamicTraceFrame
    {
        public string kind = "frame";
        public int frame, revision, animationStateHash;
        public float realtime, deltaTime, animationNormalizedTime;
        public MakerDynamicSample[] components;
        public float[] meshWorldVertices;
    }
    [Serializable] public sealed class MakerDynamicTraceEnd
    {
        public string kind = "end", reason, error;
        public int samples;
    }

    public sealed partial class LiveMakerControl
    {
        private const string LegacyDynamicGuid = "com.deathweasel.bepinex.dynamicboneeditor";
        private sealed class DynamicEntry
        {
            public DynamicBone bone;
            public Transform root;
            public string path;
            public MakerDynamicValues original, expected;
        }
        private sealed class DynamicSession
        {
            public ChaControl cha;
            public string fullname, token;
            public int coordinate, revision;
            public float expiresAt;
            public Dictionary<string,MakerPoseTrace> traces = new Dictionary<string,MakerPoseTrace>();
            public List<DynamicEntry> entries = new List<DynamicEntry>();
        }
        private sealed class DynamicMonitor
        {
            public DynamicSession session;
            public StreamWriter writer;
            public string path, state = "recording", error;
            public int samples, meshId, animationHash, startRevision;
            public string pose;
            public float until, interval;
            public SkinnedMeshRenderer renderer;
            public Mesh baked;
        }
        private DynamicSession _dynamicSession;
        private DynamicMonitor _dynamicMonitor;

        private static int DynamicAccessorySlot(ChaControl cha, DynamicBone bone)
        {
            var objects = cha.objAccessory;
            if (objects == null) return -1;
            for (int i = 0; i < objects.Length; i++)
                if (objects[i] != null && (bone.transform == objects[i].transform || bone.transform.IsChildOf(objects[i].transform))) return i;
            return -1;
        }
        private static MakerDynamicInfo DynamicInfo(ChaControl cha, DynamicBone b)
        {
            var info = LiveDynamicBoneRuntime.Describe(b);
            info.accessorySlot = DynamicAccessorySlot(cha, b);
            if (info.accessorySlot >= 0 && b.m_Root != null)
            {
                int sameName = 0;
                foreach (var other in cha.objAccessory[info.accessorySlot].GetComponentsInChildren<DynamicBone>(true))
                    if (other.m_Root != null && other.m_Root.name == b.m_Root.name) sameName++;
                info.legacyCardSupported = sameName == 1;
            }
            return info;
        }
        private MakerDynamicState DynamicState(ChaControl cha, bool inventory)
        {
            var r = new MakerDynamicState { active = _dynamicSession != null, persistence = "runtime-preview-only" };
            global::BepInEx.PluginInfo plugin;
            r.legacyEditorLoaded = Chainloader.PluginInfos.TryGetValue(LegacyDynamicGuid, out plugin) && plugin.Instance != null;
            r.legacyEditorVersion = plugin == null ? null : plugin.Metadata.Version.ToString();
            r.distributionEditorLoaded = Chainloader.PluginInfos.ContainsKey("org.njaecha.plugins.dbde");
            var list = new List<MakerDynamicInfo>();
            if (inventory) foreach (var b in cha.GetComponentsInChildren<DynamicBone>(true)) list.Add(DynamicInfo(cha, b));
            else if (_dynamicSession != null) foreach (var e in _dynamicSession.entries) if (e.bone != null) list.Add(DynamicInfo(cha, e.bone));
            r.components = list.ToArray();
            if (_dynamicSession != null)
            {
                r.sessionId = _dynamicSession.token; r.revision = _dynamicSession.revision;
                r.leaseRemainingSeconds = Mathf.Max(0, _dynamicSession.expiresAt - Time.realtimeSinceStartup);
            }
            if (_dynamicMonitor != null)
            {
                r.monitorPath = _dynamicMonitor.path; r.monitorState = _dynamicMonitor.state;
                r.monitorSamples = _dynamicMonitor.samples; r.monitorError = _dynamicMonitor.error;
            }
            return r;
        }
        private void CheckDynamicLifetime()
        {
            var s = _dynamicSession;
            if (s == null) return;
            bool valid = s.cha != null && s.cha.loadEnd && KKAPI.Maker.MakerAPI.InsideMaker
                && s.fullname == s.cha.chaFile.parameter.fullname && s.coordinate == (int)s.cha.fileStatus.coordinateType
                && Time.realtimeSinceStartup < s.expiresAt;
            foreach (var e in s.entries) valid &= e.bone != null && e.bone.m_Root == e.root;
            if (!valid) RestoreDynamics();
        }
        private void RestoreDynamics(bool strict = false)
        {
            StopDynamicMonitor("session-restored", null);
            var s = _dynamicSession;
            _dynamicSession = null;
            if (s == null) return;
            Exception failure = null;
            foreach (var e in s.entries)
                if (e.bone != null && e.bone.m_Root == e.root)
                    try { LiveDynamicBoneRuntime.Write(e.bone, e.original); }
                    catch (Exception ex) { failure = ex; Debug.LogError("KKLive dynamics restoration failed: " + ex); }
            if (strict && failure != null) { _dynamicSession = s; throw new InvalidOperationException("Dynamics restore incomplete; retry or reload garment.", failure); }
        }
        private static MakerDynamicPatch DynamicJob(LiveMakerRequest q, string schema)
        {
            if (string.IsNullOrEmpty(q.jobPath) || !Path.IsPathRooted(q.jobPath) || !File.Exists(q.jobPath)
                || new FileInfo(q.jobPath).Length > 1048576) throw new InvalidOperationException("Absolute dynamics job <=1 MiB required.");
            var bytes = File.ReadAllBytes(q.jobPath);
            if (!string.Equals(Hash(bytes), q.jobSha256, StringComparison.OrdinalIgnoreCase)) throw new InvalidOperationException("Dynamics job checksum changed.");
            var p = HeadFitJson.Read<MakerDynamicPatch>(Encoding.UTF8.GetString(bytes).TrimStart('\uFEFF'));
            if (p.schema != schema || p.edits == null || p.edits.Length == 0 || p.edits.Length > 256)
                throw new InvalidOperationException("Invalid dynamics job schema/count.");
            return p;
        }
        private DynamicSession RequireDynamicSession(LiveMakerRequest q, ChaControl cha)
        {
            var s = _dynamicSession;
            if (s == null || s.cha != cha || s.fullname != cha.chaFile.parameter.fullname || s.coordinate != q.coordinate
                || s.token != q.dynamicSessionId || s.revision != q.expectedDynamicRevision)
                throw new InvalidOperationException("Stale dynamics session/coordinate/revision; refresh dynamic-status.");
            foreach (var e in s.entries)
                if (e.bone == null || e.bone.m_Root != e.root || LiveDynamicBoneRuntime.PathOf(e.bone.transform) != e.path)
                    throw new InvalidOperationException("Dynamics hierarchy changed; restore and begin again.");
            return s;
        }
        private void DynamicCommand(LiveMakerRequest q, LiveMakerResponse r, ChaControl cha)
        {
            if (q.expectedCharacterInstanceId == 0 || string.IsNullOrEmpty(q.expectedCharacterFullname)
                || q.coordinate != (int)cha.fileStatus.coordinateType) throw new InvalidOperationException("Dynamics requires current card, character and coordinate guards.");
            if (q.action == "dynamic-inventory" || q.action == "dynamic-status")
            {
                r.dynamics = DynamicState(cha, q.action == "dynamic-inventory");
                if (q.action == "dynamic-inventory")
                {
                    var renderers = new List<MakerWeightRenderer>();
                    foreach (var renderer in cha.GetComponentsInChildren<SkinnedMeshRenderer>(true)) renderers.Add(WeightRenderer(renderer));
                    r.weightRenderers = renderers.ToArray();
                }
                return;
            }
            if (q.action == "dynamic-begin")
            {
                if (_dynamicSession != null) throw new InvalidOperationException("Restore/commit the existing dynamics preview first.");
                if (Chainloader.PluginInfos.ContainsKey("org.njaecha.plugins.dbde"))
                    throw new InvalidOperationException("Legacy mode requires DBDE disabled to avoid competing persistence/controllers.");
                Finite(q.dynamicLeaseSeconds, 30, 3600);
                var p = DynamicJob(q, "kkchara.dynamic-selection.v1");
                var s = new DynamicSession { cha = cha, fullname = cha.chaFile.parameter.fullname, coordinate = q.coordinate,
                    token = q.requestId, expiresAt = Time.realtimeSinceStartup + q.dynamicLeaseSeconds };
                var seen = new HashSet<int>();
                foreach (var e in p.edits)
                {
                    DynamicBone selected = null;
                    if (e == null || !seen.Add(e.componentInstanceId) || (e.changes != null && e.changes.Length != 0))
                        throw new InvalidOperationException("Invalid/duplicate selection; begin does not apply edits.");
                    foreach (var b in cha.GetComponentsInChildren<DynamicBone>(true))
                        if (b.GetInstanceID() == e.componentInstanceId && LiveDynamicBoneRuntime.PathOf(b.transform) == e.componentPath) selected = b;
                    if (selected == null || selected.m_Root == null) throw new InvalidOperationException("Stale component or missing dynamic root.");
                    s.entries.Add(new DynamicEntry { bone = selected, root = selected.m_Root, path = e.componentPath,
                        original = LiveDynamicBoneRuntime.Read(selected), expected = LiveDynamicBoneRuntime.Read(selected) });
                }
                _dynamicSession = s; r.dynamics = DynamicState(cha, false); return;
            }
            var session = RequireDynamicSession(q, cha);
            if (q.action == "dynamic-restore") { RestoreDynamics(true); r.dynamics = DynamicState(cha, false); return; }
            if (q.action == "dynamic-monitor-stop") { StopDynamicMonitor("requested", null); r.dynamics = DynamicState(cha, false); return; }
            foreach (var e in session.entries)
                if (!LiveDynamicBoneRuntime.Equal(e.expected, LiveDynamicBoneRuntime.Read(e.bone)))
                    throw new InvalidOperationException("A game/plugin/UI changed dynamics outside this session; restore before retrying.");
            if (q.action == "dynamic-apply")
            {
                var p = DynamicJob(q, "kkchara.dynamic-patch.v1");
                var proposed = new Dictionary<DynamicEntry, MakerDynamicValues>();
                foreach (var edit in p.edits)
                {
                    DynamicEntry selected = null;
                    foreach (var e in session.entries)
                        if (edit != null && e.bone.GetInstanceID() == edit.componentInstanceId && e.path == edit.componentPath) selected = e;
                    if (selected == null || proposed.ContainsKey(selected)) throw new InvalidOperationException("Unselected/duplicate dynamic component.");
                    proposed.Add(selected, LiveDynamicBoneRuntime.Changed(selected.expected, edit.changes));
                }
                try { foreach (var item in proposed) LiveDynamicBoneRuntime.Write(item.Key.bone, item.Value); }
                catch { foreach (var item in proposed) LiveDynamicBoneRuntime.Write(item.Key.bone, item.Key.expected); throw; }
                foreach (var item in proposed) item.Key.expected = item.Value;
                session.revision++;
            }
            else if (q.action == "dynamic-export")
            {
                DynamicOutputPath(q.path, ".json");
                if(q.requireG4 && !PhysicsPoses.All(p=>session.traces.ContainsKey(p) && session.traces[p].revision==session.revision))
                    throw new InvalidOperationException("G4 requires four completed pose traces at the current revision");
                var bytes = Encoding.UTF8.GetBytes(SerializeDto(DynamicExport(session)));
                WriteNew(q.path, bytes); r.outputPath = q.path; r.sha256 = Hash(bytes);
            }
            else if (q.action == "dynamic-monitor-start") StartDynamicMonitor(q, session);
            else if (q.action == "dynamic-commit-card") CommitLegacyDynamics(session);
            else throw new InvalidOperationException("Unsupported dynamics command.");
            r.dynamics = DynamicState(cha, false);
            if (q.action == "dynamic-commit-card")
            { r.dynamics.cardSaveRequired = true; r.dynamics.persistence = "legacy-editor-memory; invoke native save-card to a NEW card"; }
        }
        private static void DynamicOutputPath(string path, string extension)
        {
            if (string.IsNullOrEmpty(path) || !Path.IsPathRooted(path) || !path.EndsWith(extension, StringComparison.OrdinalIgnoreCase)
                || File.Exists(path) || !Directory.Exists(Path.GetDirectoryName(path))) throw new InvalidOperationException("New absolute " + extension + " output required.");
        }
        private static readonly string[] PhysicsPoses={"stand","turn","bend","sit"};
        private static MakerDynamicExport DynamicExport(DynamicSession s)
        {
            var rows = new List<MakerDynamicInfo>();
            foreach (var e in s.entries) rows.Add(DynamicInfo(s.cha, e.bone));
            return new MakerDynamicExport { character = s.cha.name, fullname = s.fullname, characterInstanceId = s.cha.GetInstanceID(),
                coordinate = s.coordinate, sessionId = s.token, revision = s.revision, capturedAtUtc = DateTime.UtcNow.ToString("O"), components = rows.ToArray(), poseTraces=s.traces.Values.OrderBy(p=>p.pose).ToArray() };
        }
        private void CommitLegacyDynamics(DynamicSession s)
        {
            global::BepInEx.PluginInfo plugin;
            if (!Chainloader.PluginInfos.TryGetValue(LegacyDynamicGuid, out plugin) || plugin.Instance == null)
                throw new InvalidOperationException("Installed legacy DynamicBoneEditor must be loaded for card commit.");
            if (plugin.Metadata.Version.ToString() != "1.0.5.1")
                throw new InvalidOperationException("Legacy card adapter is qualified against 1.0.5.1 only.");
            var type = plugin.Instance.GetType().Assembly.GetType("KK_Plugins.DynamicBoneEditor.CharaController", true);
            var controller = s.cha.GetComponent(type);
            if (controller == null) throw new InvalidOperationException("Legacy character controller unavailable.");
            var slots = new Dictionary<DynamicEntry, int>();
            foreach (var e in s.entries)
            {
                var info = DynamicInfo(s.cha, e.bone);
                if (!info.legacyCardSupported) throw new InvalidOperationException("Legacy card persistence supports accessories with unique root names only; clothes/body require export and native P5 bake.");
                slots.Add(e, info.accessorySlot);
            }
            var names = new[] { "Damping", "Elasticity", "Stiffness", "Inertia", "Radius", "Weight", "FreezeAxis" };
            foreach (var name in names) if (type.GetMethod("Set" + name) == null) throw new MissingMethodException(type.FullName, "Set" + name);
            // Preserve old plugin data in case any reflection/setter fails midway.
            var dataField = type.GetField("AccessoryDynamicBoneData", InstanceMembers);
            if (dataField == null) throw new MissingFieldException(type.FullName, "AccessoryDynamicBoneData");
            var oldList = (IList)dataField.GetValue(controller);
            var backup = (IList)Activator.CreateInstance(oldList.GetType());
            var clone = typeof(object).GetMethod("MemberwiseClone", InstanceMembers);
            foreach (var item in oldList) backup.Add(clone.Invoke(item, null));
            StopDynamicMonitor("card-commit", null);
            try
            {
                foreach (var e in s.entries)
                {
                    LiveDynamicBoneRuntime.Write(e.bone, e.original);
                    var v = e.expected;
                    object[] values = { v.damping, v.elasticity, v.stiffness, v.inertia, v.radius, v.weight, (DynamicBone.FreezeAxis)v.freezeAxis };
                    for (int i = 0; i < names.Length; i++) type.GetMethod("Set" + names[i]).Invoke(controller, new object[] { slots[e], e.bone, values[i] });
                }
            }
            catch
            {
                dataField.SetValue(controller, backup);
                foreach (var e in s.entries) LiveDynamicBoneRuntime.Write(e.bone, e.expected);
                throw;
            }
            _dynamicSession = null; // Native old-plugin save callbacks now own persistence.
        }
        private void StartDynamicMonitor(LiveMakerRequest q, DynamicSession s)
        {
            if (_dynamicMonitor != null && _dynamicMonitor.writer != null) throw new InvalidOperationException("Stop existing monitor first.");
            DynamicOutputPath(q.path, ".jsonl"); Finite(q.dynamicSampleHz, 1, 30); Finite(q.dynamicDurationSeconds, .1f, 60);
            var m = new DynamicMonitor { session = s, path = q.path, until = Time.realtimeSinceStartup + q.dynamicDurationSeconds, interval = 1 / q.dynamicSampleHz };
            if(!string.IsNullOrEmpty(q.physicsPose) && !PhysicsPoses.Contains(q.physicsPose))
                throw new InvalidOperationException("Invalid physicsPose");
            m.pose=q.physicsPose; m.startRevision=s.revision;
            var header = new MakerDynamicTraceHeader { selection = DynamicExport(s) };
            if (!string.IsNullOrEmpty(q.rendererPath))
            {
                foreach (var renderer in s.cha.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                    if (LiveDynamicBoneRuntime.PathOf(renderer.transform) == q.rendererPath && renderer.GetInstanceID() == q.expectedRendererInstanceId) m.renderer = renderer;
                if (m.renderer == null || m.renderer.sharedMesh == null || m.renderer.sharedMesh.GetInstanceID() != q.expectedMeshInstanceId
                    || m.renderer.sharedMesh.vertexCount * q.dynamicSampleHz * q.dynamicDurationSeconds > 5000000)
                    throw new InvalidOperationException("Stale renderer/mesh or mesh capture exceeds five million vertex samples.");
                m.meshId = m.renderer.sharedMesh.GetInstanceID();
                header.rendererPath = q.rendererPath; header.rendererInstanceId = q.expectedRendererInstanceId;
                header.meshInstanceId = m.meshId; header.triangles = m.renderer.sharedMesh.triangles;
                m.baked = new Mesh();
            }
            try
            {
                m.writer = new StreamWriter(new FileStream(q.path, FileMode.CreateNew, FileAccess.Write, FileShare.Read), new UTF8Encoding(false));
                m.writer.WriteLine(SerializeDto(header)); m.writer.Flush();
                _dynamicMonitor = m; StartCoroutine(DynamicMonitorFrames(m));
            }
            catch { if (m.writer != null) m.writer.Dispose(); if (m.baked != null) UnityEngine.Object.Destroy(m.baked); throw; }
        }
        private IEnumerator DynamicMonitorFrames(DynamicMonitor m)
        {
            float next = 0;
            while (_dynamicMonitor == m && m.writer != null)
            {
                yield return new WaitForEndOfFrame();
                if (m.writer == null) yield break;
                if (_dynamicSession != m.session || Time.realtimeSinceStartup >= m.until)
                { StopDynamicMonitor("completed", null); yield break; }
                if (Time.realtimeSinceStartup < next) continue;
                next = Time.realtimeSinceStartup + m.interval;
                try
                {
                    var frames = new List<MakerDynamicSample>();
                    foreach (var e in m.session.entries) frames.Add(LiveDynamicBoneRuntime.Sample(e.bone));
                    var frame = new MakerDynamicTraceFrame { frame = Time.frameCount, revision = m.session.revision,
                        realtime = Time.realtimeSinceStartup, deltaTime = Time.deltaTime, components = frames.ToArray() };
                    if (m.session.cha.animBody != null)
                    {
                        var state = m.session.cha.animBody.GetCurrentAnimatorStateInfo(0);
                        m.animationHash=state.fullPathHash;
                        frame.animationNormalizedTime = state.normalizedTime; frame.animationStateHash = state.fullPathHash;
                    }
                    if (m.baked != null)
                    {
                        if (m.renderer == null || m.renderer.sharedMesh == null || m.renderer.sharedMesh.GetInstanceID() != m.meshId)
                            throw new InvalidOperationException("Monitored mesh changed.");
                        m.renderer.BakeMesh(m.baked);
                        var vertices = m.baked.vertices; frame.meshWorldVertices = new float[vertices.Length * 3];
                        for (int i = 0; i < vertices.Length; i++)
                        {
                            var v = m.renderer.transform.TransformPoint(vertices[i]);
                            frame.meshWorldVertices[3*i] = v.x; frame.meshWorldVertices[3*i+1] = v.y; frame.meshWorldVertices[3*i+2] = v.z;
                        }
                    }
                    m.writer.WriteLine(SerializeDto(frame)); m.writer.Flush(); m.samples++;
                }
                catch (Exception ex) { StopDynamicMonitor("error", ex.ToString()); }
            }
        }
        private void StopDynamicMonitor(string reason, string error)
        {
            var m = _dynamicMonitor;
            if (m == null || m.writer == null) return;
            m.state = reason; m.error = error;
            if(!string.IsNullOrEmpty(m.pose) && error==null && (reason=="completed" || reason=="requested")
                && m.samples>=2 && m.animationHash!=0 && m.startRevision==m.session.revision)
                m.session.traces[m.pose]=new MakerPoseTrace {pose=m.pose,path=m.path,samples=m.samples,animationStateHash=m.animationHash,revision=m.startRevision};
            try { m.writer.WriteLine(SerializeDto(new MakerDynamicTraceEnd { reason = reason, error = error, samples = m.samples })); }
            finally { m.writer.Dispose(); m.writer = null; if (m.baked != null) UnityEngine.Object.Destroy(m.baked); }
        }
    }
}
