using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Web.Script.Serialization;
using SB3Utility;
using SlimDX;
using UnityPlugin;

namespace KKCharaHeadSb3V002
{
    public static class HeadPostBuildAudit
    {
        private sealed class Audit
        {
            public readonly Dictionary<string, bool> Checks = new Dictionary<string, bool>();
            public readonly Dictionary<string, object> Details = new Dictionary<string, object>();
            public readonly List<string> Failures = new List<string>();
            public void Check(string name, bool pass, object detail)
            {
                Checks[name] = pass;
                Details[name] = detail;
                if (!pass) Failures.Add(name);
            }
        }

        private static Dictionary<string, object> Dict(object value)
        {
            var result = value as Dictionary<string, object>;
            if (result == null) throw new InvalidDataException("Expected a job object");
            return result;
        }

        private static object Value(Dictionary<string, object> value, string key)
        {
            object result;
            if (!value.TryGetValue(key, out result))
                throw new InvalidDataException("Missing job field: " + key);
            return result;
        }

        private static string Text(Dictionary<string, object> value, string key)
        {
            return Convert.ToString(Value(value, key));
        }

        private static object[] Items(object value)
        {
            return ((IEnumerable)value).Cast<object>().ToArray();
        }

        private static string[] Strings(Dictionary<string, object> value, string key)
        {
            return Items(Value(value, key)).Select(Convert.ToString).ToArray();
        }

        private static object Section(Dictionary<string, object> backend,
            Dictionary<string, object> job, string key)
        {
            object result;
            return backend.TryGetValue(key, out result) ? result : Value(job, key);
        }

        private static Component Load(Component component)
        {
            NotLoaded pending = component as NotLoaded;
            return pending == null ? component : pending.replacement ?? pending.file.LoadComponent(pending.pathID);
        }

        private static string Name(Transform transform)
        {
            return transform.m_GameObject.instance.m_Name;
        }

        private static bool Matches(AnimatorEditor editor, Transform frame, string configured)
        {
            return configured.IndexOf('/') < 0 ? Name(frame) == configured
                : editor.GetTransformPath(frame).Trim('/') == configured.Trim('/');
        }

        private static bool HasFrame(AnimatorEditor editor, string configured)
        {
            return editor.Frames.Any(frame => Matches(editor, frame, configured));
        }

        private static SkinnedMeshRenderer FindRenderer(AnimatorEditor editor, string target)
        {
            var matches = editor.Meshes.OfType<SkinnedMeshRenderer>().Where(renderer => {
                Transform host = renderer.m_GameObject.instance.FindLinkedComponent(UnityClassID.Transform);
                return host != null && Matches(editor, host, target);
            }).ToArray();
            if (matches.Length != 1)
                throw new InvalidDataException("Expected one renderer for " + target + ", found " + matches.Length);
            return matches[0];
        }

        private static UnityPlugin.Mesh MeshOf(SkinnedMeshRenderer renderer)
        {
            if (renderer.m_Mesh == null || renderer.m_Mesh.asset == null)
                throw new InvalidDataException("Renderer has no resolved Mesh");
            return (UnityPlugin.Mesh)Load(renderer.m_Mesh.asset);
        }

        private static Material[] Materials(SkinnedMeshRenderer renderer)
        {
            return renderer.m_Materials.Select(pointer => pointer == null || pointer.asset == null
                ? null : Load(pointer.asset) as Material).ToArray();
        }

        private static bool Finite(float value)
        {
            return !float.IsNaN(value) && !float.IsInfinity(value);
        }

        private static bool Finite(Vector3 value)
        {
            return Finite(value.X) && Finite(value.Y) && Finite(value.Z);
        }

        private static float[] XYZ(Vector3 value)
        {
            return new[] { value.X, value.Y, value.Z };
        }

        private static void Morphs(Audit audit, string role, SkinnedMeshRenderer renderer,
            Dictionary<string, object> config)
        {
            UnityPlugin.Mesh mesh = MeshOf(renderer);
            BlendShapeData data = mesh.m_Shapes;
            int expected = Convert.ToInt32(Value(config, "expectedChannels"));
            string[] names = data.channels.Select(channel => channel.name).ToArray();
            string[] expectedGroups = Strings(config, "morphGroups");
            string[] actualGroups = names.Select(name => name.Split('.')[0]).Distinct().ToArray();
            audit.Check(role + ".channel_count", names.Length == expected,
                new { expected = expected, actual = names.Length, names = names });
            audit.Check(role + ".morph_groups", new HashSet<string>(actualGroups)
                .SetEquals(expectedGroups), new { expected = expectedGroups, actual = actualGroups });
            bool layout = data.shapes.Count == expected && data.fullWeights.Count == expected
                && names.Distinct().Count() == expected;
            for (int i = 0; layout && i < data.channels.Count; i++)
            {
                MeshBlendShapeChannel channel = data.channels[i];
                layout = channel.frameCount == 1 && channel.frameIndex == i
                    && channel.nameHash == Animator.StringToHash(channel.name)
                    && Finite(data.fullWeights[i]) && data.fullWeights[i] > 0;
            }
            uint next = 0;
            for (int i = 0; layout && i < data.shapes.Count; i++)
            {
                MeshBlendShape shape = data.shapes[i];
                layout = shape.firstVertex == next && shape.vertexCount == mesh.m_VertexData.m_VertexCount
                    && (long)shape.firstVertex + shape.vertexCount <= data.vertices.Count;
                for (uint j = 0; layout && j < shape.vertexCount; j++)
                {
                    BlendShapeVertex delta = data.vertices[(int)(shape.firstVertex + j)];
                    layout = delta.index == j && Finite(delta.vertex)
                        && Finite(delta.normal) && Finite(delta.tangent);
                }
                next += shape.vertexCount;
            }
            layout = layout && next == data.vertices.Count;
            audit.Check(role + ".shape_serialization", layout,
                new { frames = data.shapes.Count, fullWeights = data.fullWeights.ToArray(),
                    deltaRecords = data.vertices.Count, meshVertices = mesh.m_VertexData.m_VertexCount });
            audit.Check(role + ".neutral_weights", renderer.m_BlendShapeWeights.Count == expected
                && renderer.m_BlendShapeWeights.All(weight => Finite(weight) && Math.Abs(weight) <= 1e-8),
                renderer.m_BlendShapeWeights.ToArray());
            if (!layout) return;
            Dictionary<string, float> maxima = new Dictionary<string, float>();
            foreach (MeshBlendShapeChannel channel in data.channels)
            {
                MeshBlendShape shape = data.shapes[channel.frameIndex];
                float maximum = 0;
                for (uint j = 0; j < shape.vertexCount; j++)
                    maximum = Math.Max(maximum, data.vertices[(int)(shape.firstVertex + j)].vertex.Length());
                maxima.Add(channel.name, maximum);
            }
            audit.Details[role + ".delta_maxima"] = maxima;
            audit.Details[role + ".zero_displacement_channels"] = maxima
                .Where(pair => pair.Value <= 1e-8).Select(pair => pair.Key).ToArray();
            foreach (string channel in Strings(config, "zeroChannels"))
            {
                float maximum;
                bool present = maxima.TryGetValue(channel, out maximum);
                audit.Check(role + ".declared_zero." + channel, present && maximum <= 1e-8,
                    new { channel = channel, present = present, maximumDelta = maximum });
            }

            // The job has no universal f21 distance or direction. Record the
            // actual data if present; its meaning remains character-specific.
            foreach (MeshBlendShapeChannel channel in data.channels
                .Where(c => c.name.EndsWith(".f21_special", StringComparison.Ordinal)))
            {
                MeshBlendShape shape = data.shapes[channel.frameIndex];
                var records = data.vertices.Skip((int)shape.firstVertex).Take((int)shape.vertexCount).ToArray();
                List<object> rows = new List<object>();
                for (int s = 0; s < mesh.m_SubMeshes.Count; s++)
                {
                    SubMesh submesh = mesh.m_SubMeshes[s];
                    var deltas = records.Where(v => v.index >= submesh.firstVertex
                        && v.index < submesh.firstVertex + submesh.vertexCount).Select(v => v.vertex).ToArray();
                    Vector3 minimum = Vector3.Zero, maximum = Vector3.Zero, sum = Vector3.Zero;
                    if (deltas.Length > 0) minimum = maximum = deltas[0];
                    foreach (Vector3 delta in deltas)
                    {
                        minimum = Vector3.Minimize(minimum, delta);
                        maximum = Vector3.Maximize(maximum, delta);
                        sum += delta;
                    }
                    rows.Add(new { submesh = s, records = deltas.Length, minimumXYZ = XYZ(minimum),
                        maximumXYZ = XYZ(maximum), meanXYZ = XYZ(deltas.Length > 0 ? sum / deltas.Length : sum) });
                }
                audit.Details[role + ".observed." + channel] = rows;
            }
        }

        private static void BindPose(Audit audit, string role, SkinnedMeshRenderer renderer)
        {
            UnityPlugin.Mesh mesh = MeshOf(renderer);
            Transform host = renderer.m_GameObject.instance.FindLinkedComponent(UnityClassID.Transform);
            bool layout = host != null && renderer.m_Bones.Count > 0
                && mesh.m_BindPose.Count == renderer.m_Bones.Count
                && mesh.m_BoneNameHashes.Count == renderer.m_Bones.Count;
            audit.Check(role + ".bind_layout", layout, new { bones = renderer.m_Bones.Count,
                bindPoses = mesh.m_BindPose.Count, boneHashes = mesh.m_BoneNameHashes.Count });
            if (!layout) return;
            Matrix inverseHost = Matrix.Invert(Transform.WorldTransform(host));
            float maximum = 0;
            List<object> rows = new List<object>();
            for (int i = 0; i < renderer.m_Bones.Count; i++)
            {
                Transform bone = renderer.m_Bones[i] == null || renderer.m_Bones[i].asset == null
                    ? null : Load(renderer.m_Bones[i].asset) as Transform;
                if (bone == null) throw new InvalidDataException(role + " unresolved bone " + i);
                Matrix residual = Matrix.Transpose(mesh.m_BindPose[i])
                    * Transform.WorldTransform(bone) * inverseHost - Matrix.Identity;
                float error = residual.ToArray().Max(value => Math.Abs(value));
                if (!Finite(error)) throw new InvalidDataException(role + " non-finite inverse bind");
                maximum = Math.Max(maximum, error);
                rows.Add(new { bone = Name(bone), maximumIdentityResidual = error });
            }
            audit.Check(role + ".neutral_inverse_binds", maximum <= 1e-4,
                new { maximumResidual = maximum, tolerance = 0.0001,
                    formula = "transpose(serializedBind) * boneWorld * inverse(hostWorld)", bones = rows });
        }

        private static void PupilWeights(Audit audit, string role, SkinnedMeshRenderer renderer)
        {
            string[] bones = renderer.m_Bones.Select(pointer => pointer == null || pointer.asset == null
                ? null : Name((Transform)Load(pointer.asset))).ToArray();
            var vertices = new Operations.vMesh(renderer, false, false).submeshes.SelectMany(s => s.vertexList).ToArray();
            int invalid = 0;
            foreach (var vertex in vertices)
            {
                bool valid = vertex.weights != null && vertex.boneIndices != null
                    && vertex.weights.Length == vertex.boneIndices.Length;
                int active = 0;
                if (valid) for (int i = 0; i < vertex.weights.Length; i++)
                {
                    float weight = vertex.weights[i];
                    if (!Finite(weight) || weight < 0) { valid = false; break; }
                    if (weight <= 1e-8) continue;
                    active++;
                    if (Math.Abs(weight - 1f) > 1e-6 || vertex.boneIndices[i] != 0) valid = false;
                }
                if (!valid || active != 1) invalid++;
            }
            audit.Check(role + ".FaceBase_full_weight", bones.Length == 1
                && bones[0] == "cf_J_FaceBase" && vertices.Length > 0 && invalid == 0,
                new { bones = bones, vertices = vertices.Length, invalidVertices = invalid, expectedWeight = 1.0 });
        }

        private static Dictionary<string, Material> AuditMaterials(Audit audit, UnityParser parser,
            Dictionary<string, Dictionary<string, object>> definitions)
        {
            Material[] all = parser.Cabinet.Components.ToArray()
                .Where(component => component.classID1 == UnityClassID.Material)
                .Select(component => Load(component) as Material).Where(material => material != null).ToArray();
            Dictionary<string, Material> result = new Dictionary<string, Material>();
            var texturesBySource = new Dictionary<string, Texture2D>(StringComparer.OrdinalIgnoreCase);
            var sourcesByTexture = new Dictionary<long, string>();
            foreach (var pair in definitions)
            {
                string id = pair.Key;
                Dictionary<string, object> definition = pair.Value;
                string outputName = Text(definition, "outputName");
                Material[] found = all.Where(candidate => candidate.m_Name == outputName).ToArray();
                audit.Check("material." + id + ".resolved_output", found.Length == 1,
                    new { outputName = outputName, matchingAssets = found.Length });
                if (found.Length != 1) continue;
                Material material = found[0];
                result.Add(id, material);
                var textures = Dict(Value(definition, "textures"));
                bool transparent = Convert.ToBoolean(Value(definition, "transparent"));
                var slots = material.m_SavedProperties.m_TexEnvs;
                foreach (var binding in textures)
                {
                    var matches = slots.Where(slot => slot.Key.name == binding.Key).ToArray();
                    PPtr<Texture2D> pointer = matches.Length == 1 ? matches[0].Value.m_Texture : null;
                    Texture2D texture = pointer == null || pointer.asset == null
                        ? null : Load(pointer.asset) as Texture2D;
                    audit.Check("material." + id + ".texture." + binding.Key,
                        texture != null && pointer.m_FileID == 0 && pointer.m_PathID != 0,
                        new { configuredImage = Convert.ToString(binding.Value), property = binding.Key,
                            actualTexture = texture == null ? null : texture.m_Name,
                            textureFileID = pointer == null ? (int?)null : pointer.m_FileID,
                            texturePathID = pointer == null ? (long?)null : pointer.m_PathID });
                    if (texture != null && pointer.m_FileID == 0 && pointer.m_PathID != 0)
                    {
                        string source = Convert.ToString(binding.Value);
                        Texture2D previousTexture;
                        string previousSource;
                        bool sharedSource = texturesBySource.TryGetValue(source, out previousTexture);
                        bool sharedTexture = sourcesByTexture.TryGetValue(texture.pathID, out previousSource);
                        audit.Check("material." + id + ".texture_source_mapping." + binding.Key,
                            (!sharedSource || System.Object.ReferenceEquals(previousTexture, texture))
                            && (!sharedTexture || StringComparer.OrdinalIgnoreCase.Equals(previousSource, source)),
                            new { configuredImage = source, texturePathID = texture.pathID,
                                previousTexturePathID = sharedSource ? (long?)previousTexture.pathID : null,
                                previousImage = sharedTexture ? previousSource : null });
                        if (!sharedSource) texturesBySource.Add(source, texture);
                        if (!sharedTexture) sourcesByTexture.Add(texture.pathID, source);
                    }
                }
                if (Convert.ToBoolean(Value(definition, "clearTextures")) || transparent)
                {
                    var remaining = slots.Where(slot => !textures.ContainsKey(slot.Key.name)
                        && !(transparent && slot.Key.name == "_MainTex")).ToArray();
                    audit.Check("material." + id + ".unassigned_texture_pointers_zero",
                        remaining.All(slot => slot.Value.m_Texture != null
                            && slot.Value.m_Texture.m_FileID == 0 && slot.Value.m_Texture.m_PathID == 0),
                        remaining.Select(slot => new { property = slot.Key.name,
                            file = slot.Value.m_Texture == null ? (int?)null : slot.Value.m_Texture.m_FileID,
                            path = slot.Value.m_Texture == null ? (long?)null : slot.Value.m_Texture.m_PathID }).ToArray());
                }
                if (transparent)
                {
                    var colors = material.m_SavedProperties.m_Colors
                        .Where(color => color.Key.name == "_Color" || color.Key.name == "_LineColor").ToArray();
                    audit.Check("material." + id + ".transparent_alpha_zero",
                        colors.Any(color => color.Key.name == "_Color")
                        && colors.All(color => Finite(color.Value.Alpha) && Math.Abs(color.Value.Alpha) <= 1e-8),
                        colors.Select(color => new { property = color.Key.name, alpha = color.Value.Alpha }).ToArray());
                }
            }
            return result;
        }

        private static void MaterialMapping(Audit audit, string role, SkinnedMeshRenderer renderer,
            string[] expectedIds, Dictionary<string, Material> materials)
        {
            Material[] actual = Materials(renderer);
            bool valid = MeshOf(renderer).m_SubMeshes.Count == expectedIds.Length
                && actual.Length == expectedIds.Length;
            for (int i = 0; valid && i < expectedIds.Length; i++)
            {
                Material expected;
                valid = materials.TryGetValue(expectedIds[i], out expected)
                    && actual[i] != null && System.Object.ReferenceEquals(actual[i], expected);
            }
            audit.Check(role + ".material_submesh_mapping", valid,
                new { expectedMaterialIds = expectedIds,
                    actualMaterials = actual.Select(material => material == null ? null : material.m_Name).ToArray() });
        }

        private static void Collider(Audit audit, SkinnedMeshRenderer renderer)
        {
            var entries = renderer.m_GameObject.instance.m_Component
                .Where(component => component.Key == UnityClassID.MeshCollider).ToArray();
            LoadedByTypeDefinition collider = entries.Length == 1
                ? Load(entries[0].Value.asset) as LoadedByTypeDefinition : null;
            UPPtr pointer = collider == null || collider.parser == null ? null
                : collider.parser.type.Members.FirstOrDefault(member => member.Name == "m_Mesh") as UPPtr;
            Component colliderMesh = pointer == null || pointer.Value == null || pointer.Value.asset == null
                ? null : Load(pointer.Value.asset);
            audit.Check("hit.collider_same_mesh", colliderMesh != null
                && System.Object.ReferenceEquals(colliderMesh, MeshOf(renderer)),
                new { colliderCount = entries.Length, rendererMesh = MeshOf(renderer).pathID,
                    colliderMesh = colliderMesh == null ? (long?)null : colliderMesh.pathID });
        }

        [Plugin]
        public static void AuditHeadJobV002(UnityParser parser, string jobPath, string reportPath)
        {
            Audit audit = new Audit();
            JavaScriptSerializer serializer = new JavaScriptSerializer();
            serializer.MaxJsonLength = int.MaxValue;
            try
            {
                var job = serializer.Deserialize<Dictionary<string, object>>(File.ReadAllText(jobPath));
                var backend = Dict(Value(job, "backend"));
                AnimatorEditor head = KKCharaHeadSb3V001.HeadBuilder.Open(parser, Text(backend, "mainRoot"));
                AnimatorEditor hit = KKCharaHeadSb3V001.HeadBuilder.Open(parser, Text(backend, "hitRoot"));
                string retained = Text(backend, "retainedParent");
                string rig = Text(backend, "rigRoot");
                audit.Check("hierarchy.retained_parent", HasFrame(head, retained) && HasFrame(hit, retained), retained);
                // rigRoot identifies the source FBX root used to measure export
                // units. The template keeps its own rig, not that FBX object.
                audit.Details["source.fbx_rig_root"] = rig;
                string[] removed = Strings(backend, "removeNodes");
                string[] present = removed.Where(name => HasFrame(head, name)).ToArray();
                audit.Check("hierarchy.removed_nodes", present.Length == 0,
                    new { expectedRemoved = removed, unexpectedlyPresent = present });
                var definitions = Items(Section(backend, job, "materialDefinitions"))
                    .Select(Dict).ToDictionary(definition => Text(definition, "id"));
                Dictionary<string, Material> materials = AuditMaterials(audit, parser, definitions);
                var meshConfigs = Items(Section(backend, job, "meshes")).Select(Dict).ToArray();
                foreach (var config in meshConfigs)
                {
                    string role = Text(config, "role");
                    var renderer = FindRenderer(head, Text(config, "target"));
                    var mesh = MeshOf(renderer);
                    audit.Check(role + ".source_mesh_name", mesh.m_Name == Text(config, "source"),
                        new { expected = Text(config, "source"), actual = mesh.m_Name });
                    object expectedVertices;
                    if (config.TryGetValue("expectedVertices", out expectedVertices))
                        audit.Check(role + ".declared_vertex_count",
                            mesh.m_VertexData.m_VertexCount == Convert.ToInt32(expectedVertices),
                            new { expected = Convert.ToInt32(expectedVertices), actual = mesh.m_VertexData.m_VertexCount });
                    var bindings = Items(Value(config, "materials")).Select(Dict).ToArray();
                    audit.Details[role + ".declared_source_material_order"] = bindings.Select(b => Text(b, "source")).ToArray();
                    MaterialMapping(audit, role, renderer, bindings.Select(b => Text(b, "target")).ToArray(), materials);
                    Morphs(audit, role, renderer, config);
                    BindPose(audit, role, renderer);
                    if (role == "pupil_left" || role == "pupil_right") PupilWeights(audit, role, renderer);
                }
                var hitConfig = Dict(Section(backend, job, "hit"));
                var hitRenderer = FindRenderer(hit, Text(hitConfig, "target"));
                audit.Check("hit.source_mesh_name", MeshOf(hitRenderer).m_Name == Text(hitConfig, "source"),
                    new { expected = Text(hitConfig, "source"), actual = MeshOf(hitRenderer).m_Name });
                MaterialMapping(audit, "hit", hitRenderer, Enumerable.Repeat(Text(hitConfig, "material"),
                    MeshOf(hitRenderer).m_SubMeshes.Count).ToArray(), materials);
                Collider(audit, hitRenderer);
                BindPose(audit, "hit", hitRenderer);
            }
            catch (Exception error)
            {
                audit.Check("audit.completed", false,
                    new { type = error.GetType().FullName, message = error.Message });
            }
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(reportPath)));
            bool passed = audit.Failures.Count == 0;
            string status = passed ? "PASS_OFFLINE_HEAD_JOB_V002" : "FAIL_OFFLINE_HEAD_JOB_V002";
            File.WriteAllText(reportPath, serializer.Serialize(new {
                schema = "kkchara.head.job.post-build-audit.v2", source = parser == null ? null : parser.FilePath,
                job = Path.GetFullPath(jobPath), status = status, checks = audit.Checks,
                details = audit.Details, failures = audit.Failures,
                summary = new { passed = audit.Checks.Count(check => check.Value), failed = audit.Failures.Count },
                runtimePatternMapping = "Pending; numeric FaceBlendShape lifecycle tables are outside this audit",
                acceptance = "Configured serialized head structure and payload only; not in-game or visual acceptance"
            }), new System.Text.UTF8Encoding(false));
            if (!passed) throw new InvalidDataException(status + ": " + string.Join(", ", audit.Failures));
            Report.ReportLog(status + " " + reportPath);
        }
    }
}
