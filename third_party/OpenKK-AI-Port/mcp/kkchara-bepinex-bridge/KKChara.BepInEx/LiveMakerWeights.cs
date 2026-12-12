using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEngine;

namespace KKChara.BepInEx
{
    [Serializable]
    public sealed class MakerWeightRenderer
    {
        public string path, name, meshName;
        public int rendererInstanceId, meshInstanceId, vertexCount, boneCount, subMeshCount;
        public bool enabled, active;
        public string[] materials;
    }

    [Serializable]
    public sealed class MakerWeightState
    {
        public string schema = "kkchara.weight-session.v1";
        public bool active;
        public string sessionId, characterFullname, rendererPath, meshName;
        public string baselinePath, baselineSha256, patchPath, patchSha256;
        public int revision, vertexCount, boneCount, originalMeshInstanceId, previewMeshInstanceId, changedVertices;
        public float leaseRemainingSeconds;
        public string[] boneNames, bonePaths;
        public int[] boneNameHashes;
    }

    public sealed partial class LiveMakerControl
    {
        private sealed class WeightPreview
        {
            public ChaControl cha;
            public string fullname, token, baselinePath, baselineHash;
            public SkinnedMeshRenderer renderer;
            public Mesh original, clone;
            public Transform[] bones;
            public BoneWeight[] baseline;
            public List<BoneWeight[]> undo = new List<BoneWeight[]>();
            public int revision;
            public float expiresAt;
        }
        private WeightPreview _weightPreview;

        private static string WeightPath(Transform t)
        {
            var parts = new Stack<string>();
            for (; t != null; t = t.parent)
                parts.Push(Uri.EscapeDataString(t.name) + "[" + t.GetSiblingIndex() + "]");
            return string.Join("/", parts.ToArray());
        }

        private void CheckWeightLifetime()
        {
            var s = _weightPreview;
            if (s == null) return;
            if (s.cha == null || s.renderer == null || s.clone == null || s.original == null
                || s.cha.chaFile.parameter.fullname != s.fullname || s.renderer.sharedMesh != s.clone
                || Time.realtimeSinceStartup >= s.expiresAt) RestoreWeights();
        }

        private void RestoreWeights()
        {
            var s = _weightPreview;
            if (s == null) return;
            if (s.renderer != null && s.renderer.sharedMesh == s.clone)
            {
                if (s.original == null)
                {
                    Debug.LogWarning("KKLive weight baseline was unloaded; retaining live clone until garment reload.");
                    return;
                }
                s.renderer.sharedMesh = s.original;
            }
            if (s.clone != null) UnityEngine.Object.Destroy(s.clone);
            _weightPreview = null;
        }

        private static MakerWeightRenderer WeightRenderer(SkinnedMeshRenderer r)
        {
            var m = r.sharedMesh; var materials = r.sharedMaterials;
            var names = new string[materials.Length];
            for (int i = 0; i < names.Length; i++) names[i] = materials[i] == null ? null : materials[i].name;
            return new MakerWeightRenderer { path = WeightPath(r.transform), name = r.name,
                meshName = m == null ? null : m.name, rendererInstanceId = r.GetInstanceID(),
                meshInstanceId = m == null ? 0 : m.GetInstanceID(), vertexCount = m == null ? 0 : m.vertexCount,
                boneCount = r.bones.Length, subMeshCount = m == null ? 0 : m.subMeshCount,
                enabled = r.enabled, active = r.gameObject.activeInHierarchy, materials = names };
        }

        private void WeightCommand(LiveMakerRequest q, LiveMakerResponse r, ChaControl cha)
        {
            // Card identity is mandatory even if ChaControl is reused by the native loader.
            if (q.expectedCharacterInstanceId == 0 || string.IsNullOrEmpty(q.expectedCharacterFullname))
                throw new InvalidOperationException("Weight commands require exact character ID and fullname.");
            if (q.action == "weight-inventory")
            {
                var list = new List<MakerWeightRenderer>();
                foreach (var renderer in cha.GetComponentsInChildren<SkinnedMeshRenderer>(true)) list.Add(WeightRenderer(renderer));
                r.weightRenderers = list.ToArray();
                r.weights = WeightState(); return;
            }
            if (q.action == "weight-begin")
            {
                if (_weightPreview != null) throw new InvalidOperationException("Export/restore the active weight session first.");
                Finite(q.weightLeaseSeconds, 10, 3600);
                SkinnedMeshRenderer selected = null;
                foreach (var renderer in cha.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                    if (WeightPath(renderer.transform) == q.rendererPath && renderer.GetInstanceID() == q.expectedRendererInstanceId)
                    { if (selected != null) throw new InvalidOperationException("Ambiguous renderer."); selected = renderer; }
                if (selected == null || selected.sharedMesh == null || q.expectedMeshInstanceId == 0
                    || selected.sharedMesh.GetInstanceID() != q.expectedMeshInstanceId)
                    throw new InvalidOperationException("Stale renderer/mesh; refresh weight-inventory.");
                var mesh = selected.sharedMesh;
                if (mesh.name.IndexOf("__KKLive", StringComparison.Ordinal) >= 0)
                    throw new InvalidOperationException("Restore other KKLive rig previews before weight editing.");
                if (mesh.vertexCount > 500000 || mesh.boneWeights.Length != mesh.vertexCount
                    || mesh.bindposes.Length != selected.bones.Length || selected.bones.Length == 0)
                    throw new InvalidOperationException("Unsupported mesh size or skin palette mismatch.");
                string dir = Path.Combine(_root, "weights"); Directory.CreateDirectory(dir);
                var s = new WeightPreview { cha = cha, fullname = cha.chaFile.parameter.fullname,
                    renderer = selected, original = mesh, bones = selected.bones, baseline = mesh.boneWeights,
                    token = q.requestId, baselinePath = Path.Combine(dir, q.requestId + ".meshbin"),
                    expiresAt = Time.realtimeSinceStartup + q.weightLeaseSeconds };
                byte[] baseline = WeightBaseline(mesh);
                WriteNew(s.baselinePath, baseline); s.baselineHash = Hash(baseline);
                s.clone = UnityEngine.Object.Instantiate(mesh) as Mesh;
                if (s.clone == null) throw new InvalidOperationException("Cannot clone readable rest mesh.");
                s.clone.name = mesh.name + "__KKLiveWeights"; s.clone.hideFlags = HideFlags.HideAndDontSave;
                _weightPreview = s; selected.sharedMesh = s.clone;
                r.weights = WeightState(); WriteWeightMetadata(q, r); return;
            }
            var state = _weightPreview;
            if (q.action == "weight-status" && state == null) { r.weights = WeightState(); return; }
            if (state == null || state.cha != cha || state.fullname != cha.chaFile.parameter.fullname
                || (q.action != "weight-status" && (state.token != q.weightSessionId || state.revision != q.expectedWeightRevision)))
                throw new InvalidOperationException("Stale session/card/revision; recover status before retrying.");
            if (state.renderer == null || state.renderer.sharedMesh != state.clone || state.original == null)
                throw new InvalidOperationException("Session mesh was replaced or unloaded.");
            var currentBones = state.renderer.bones;
            if (currentBones.Length != state.bones.Length) throw new InvalidOperationException("Bone palette changed.");
            for (int i = 0; i < currentBones.Length; i++)
                if (currentBones[i] != state.bones[i]) throw new InvalidOperationException("Bone palette order/reference changed.");
            Finite(q.weightLeaseSeconds, 10, 3600);
            state.expiresAt = Time.realtimeSinceStartup + q.weightLeaseSeconds;
            if (q.action == "weight-restore")
            {
                RestoreWeights();
                if (_weightPreview != null) throw new InvalidOperationException("Cannot restore unloaded baseline.");
            }
            else if (q.action == "weight-apply")
            {
                if (!Path.IsPathRooted(q.patchPath ?? "") || !File.Exists(q.patchPath))
                    throw new InvalidOperationException("Absolute patch file required.");
                if (new FileInfo(q.patchPath).Length > 20000012) throw new InvalidOperationException("Patch exceeds 20 MB.");
                var bytes = File.ReadAllBytes(q.patchPath);
                if (!string.Equals(Hash(bytes), q.patchSha256, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException("Patch SHA256 differs.");
                var previous = state.clone.boneWeights;
                var next = (BoneWeight[])previous.Clone();
                using (var reader = new BinaryReader(new MemoryStream(bytes)))
                {
                    if (Encoding.ASCII.GetString(reader.ReadBytes(8)) != "KKWPAT01" || reader.ReadInt32() != next.Length)
                        throw new InvalidOperationException("Patch schema/vertex count differs.");
                    int count = reader.ReadInt32(); var seen = new HashSet<int>();
                    if (count < 1 || count > next.Length || bytes.Length != 16L + count * 36L)
                        throw new InvalidOperationException("Invalid patch length/count.");
                    for (int i = 0; i < count; i++)
                    {
                        int vertex = reader.ReadInt32();
                        if (vertex < 0 || vertex >= next.Length || !seen.Add(vertex))
                            throw new InvalidOperationException("Duplicate or invalid vertex ID.");
                        var weight = new BoneWeight { boneIndex0 = reader.ReadInt32(), boneIndex1 = reader.ReadInt32(),
                            boneIndex2 = reader.ReadInt32(), boneIndex3 = reader.ReadInt32(), weight0 = reader.ReadSingle(),
                            weight1 = reader.ReadSingle(), weight2 = reader.ReadSingle(), weight3 = reader.ReadSingle() };
                        ValidateWeight(weight, state.bones); next[vertex] = weight;
                    }
                }
                // Every row is validated before the one mesh assignment. Pose vertices are never assigned.
                state.clone.boneWeights = next;
                if (state.undo.Count == 16) state.undo.RemoveAt(0);
                state.undo.Add(previous); state.revision++;
            }
            else if (q.action == "weight-undo")
            {
                if (state.undo.Count == 0) throw new InvalidOperationException("No undo step remains.");
                int last = state.undo.Count - 1; state.clone.boneWeights = state.undo[last];
                state.undo.RemoveAt(last); state.revision++;
            }
            else if (q.action == "weight-export")
            {
                var baselineBytes = File.ReadAllBytes(state.baselinePath);
                var currentBytes = WeightBaseline(state.clone);
                int geometryBytes = baselineBytes.Length - state.baseline.Length * 32;
                if (currentBytes.Length != baselineBytes.Length || Hash(baselineBytes) != state.baselineHash)
                    throw new InvalidOperationException("Baseline or mesh layout changed during preview.");
                for (int i = 0; i < geometryBytes; i++) if (baselineBytes[i] != currentBytes[i])
                    throw new InvalidOperationException("Another tool changed rest geometry/topology/bindposes during preview.");
                var weights = state.clone.boneWeights;
                foreach (var w in weights) ValidateWeight(w, state.bones);
                byte[] patch = WeightPatch(state.baseline, weights);
                string path = Path.Combine(Path.Combine(_root, "weights"), q.requestId + ".weightpatch");
                WriteNew(path, patch); r.weights = WeightState();
                r.weights.patchPath = path; r.weights.patchSha256 = Hash(patch);
                WriteWeightMetadata(q, r); return;
            }
            else if (q.action == "weight-capture")
            {
                var baked = new Mesh(); byte[] bytes;
                try
                {
                    state.renderer.BakeMesh(baked);
                    using (var stream = new MemoryStream())
                    using (var writer = new BinaryWriter(stream))
                    {
                        writer.Write(Encoding.ASCII.GetBytes("KKWPOS01")); writer.Write(baked.vertexCount);
                        foreach (var v in baked.vertices) { writer.Write(v.x); writer.Write(v.y); writer.Write(v.z); }
                        bytes = stream.ToArray();
                    }
                }
                finally { UnityEngine.Object.Destroy(baked); }
                string path = Path.Combine(Path.Combine(_root, "weights"), q.requestId + ".posedbin");
                WriteNew(path, bytes); r.outputPath = path; r.sha256 = Hash(bytes);
            }
            else if (q.action != "weight-status") throw new InvalidOperationException("Unknown weight operation.");
            r.weights = WeightState();
        }

        private void WriteWeightMetadata(LiveMakerRequest q, LiveMakerResponse r)
        {
            string path = Path.Combine(Path.Combine(_root, "weights"), q.requestId + ".json");
            var bytes = Encoding.UTF8.GetBytes(SerializeDto(r.weights));
            WriteNew(path, bytes); r.outputPath = path; r.sha256 = Hash(bytes);
        }

        private MakerWeightState WeightState()
        {
            var s = _weightPreview;
            if (s == null) return new MakerWeightState { active = false };
            var names = new string[s.bones.Length]; var paths = new string[s.bones.Length]; var hashes = new int[s.bones.Length];
            for (int i = 0; i < names.Length; i++) if (s.bones[i] != null)
            { names[i] = s.bones[i].name; paths[i] = WeightPath(s.bones[i]); hashes[i] = Animator.StringToHash(names[i]); }
            int changed = 0; var weights = s.clone.boneWeights;
            for (int i = 0; i < weights.Length; i++) if (!SameWeight(s.baseline[i], weights[i])) changed++;
            return new MakerWeightState { active = true, sessionId = s.token, revision = s.revision,
                characterFullname = s.fullname, rendererPath = WeightPath(s.renderer.transform), meshName = s.original.name,
                baselinePath = s.baselinePath, baselineSha256 = s.baselineHash, vertexCount = s.original.vertexCount,
                boneCount = names.Length, originalMeshInstanceId = s.original.GetInstanceID(), previewMeshInstanceId = s.clone.GetInstanceID(),
                changedVertices = changed, leaseRemainingSeconds = Math.Max(0, s.expiresAt - Time.realtimeSinceStartup),
                boneNames = names, bonePaths = paths, boneNameHashes = hashes };
        }

        private static void ValidateWeight(BoneWeight w, Transform[] bones)
        {
            var indices = new[] { w.boneIndex0, w.boneIndex1, w.boneIndex2, w.boneIndex3 };
            var values = new[] { w.weight0, w.weight1, w.weight2, w.weight3 };
            float sum = 0; var used = new HashSet<int>();
            for (int i = 0; i < 4; i++)
            {
                Finite(values[i], 0, 1); sum += values[i];
                if (indices[i] < 0 || indices[i] >= bones.Length) throw new InvalidOperationException("Invalid palette index.");
                if (values[i] > 0 && (bones[indices[i]] == null || !used.Add(indices[i])))
                    throw new InvalidOperationException("Positive weight targets a null or repeated bone.");
            }
            if (Math.Abs(sum - 1) > 0.00001f) throw new InvalidOperationException("Weights must sum to one.");
        }

        private static bool SameWeight(BoneWeight a, BoneWeight b)
        {
            return a.boneIndex0 == b.boneIndex0 && a.boneIndex1 == b.boneIndex1 && a.boneIndex2 == b.boneIndex2
                && a.boneIndex3 == b.boneIndex3 && a.weight0 == b.weight0 && a.weight1 == b.weight1
                && a.weight2 == b.weight2 && a.weight3 == b.weight3;
        }
        private static void WriteWeight(BinaryWriter w, BoneWeight b)
        {
            w.Write(b.boneIndex0); w.Write(b.boneIndex1); w.Write(b.boneIndex2); w.Write(b.boneIndex3);
            w.Write(b.weight0); w.Write(b.weight1); w.Write(b.weight2); w.Write(b.weight3);
        }
        private static byte[] WeightPatch(BoneWeight[] baseline, BoneWeight[] current)
        {
            using (var stream = new MemoryStream())
            using (var w = new BinaryWriter(stream))
            {
                int count = 0; for (int i = 0; i < current.Length; i++) if (!SameWeight(baseline[i], current[i])) count++;
                w.Write(Encoding.ASCII.GetBytes("KKWPAT01")); w.Write(current.Length); w.Write(count);
                for (int i = 0; i < current.Length; i++) if (!SameWeight(baseline[i], current[i])) { w.Write(i); WriteWeight(w, current[i]); }
                return stream.ToArray();
            }
        }
        private static byte[] WeightBaseline(Mesh mesh)
        {
            using (var stream = new MemoryStream())
            using (var w = new BinaryWriter(stream))
            {
                w.Write(Encoding.ASCII.GetBytes("KKWMSH01")); w.Write(mesh.vertexCount);
                var binds = mesh.bindposes; w.Write(binds.Length); w.Write(mesh.subMeshCount);
                foreach (var v in mesh.vertices) { w.Write(v.x); w.Write(v.y); w.Write(v.z); }
                foreach (var bind in binds) for (int r = 0; r < 4; r++) for (int c = 0; c < 4; c++) w.Write(bind[r, c]);
                for (int sub = 0; sub < mesh.subMeshCount; sub++)
                {
                    var indices = mesh.GetIndices(sub); w.Write((int)mesh.GetTopology(sub)); w.Write(indices.Length);
                    foreach (var index in indices) w.Write(index);
                }
                foreach (var weight in mesh.boneWeights) WriteWeight(w, weight);
                return stream.ToArray();
            }
        }
    }
}
