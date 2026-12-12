using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Web.Script.Serialization;
using SB3Utility;
using SlimDX;
using UnityPlugin;

namespace KKCharaHeadSb3V001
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

        private static Component Load(Component component)
        {
            NotLoaded pending = component as NotLoaded;
            return pending == null ? component : pending.replacement ?? pending.file.LoadComponent(pending.pathID);
        }

        private static string Name(Transform transform)
        {
            return transform.m_GameObject.instance.m_Name;
        }

        private static UnityPlugin.Mesh MeshOf(SkinnedMeshRenderer renderer)
        {
            if (renderer == null || renderer.m_Mesh == null || renderer.m_Mesh.asset == null)
                throw new InvalidDataException("Renderer has no resolved Mesh");
            return (UnityPlugin.Mesh)Load(renderer.m_Mesh.asset);
        }

        private static SkinnedMeshRenderer Renderer(AnimatorEditor editor, string name)
        {
            SkinnedMeshRenderer[] matches = editor.Meshes.OfType<SkinnedMeshRenderer>()
                .Where(r => r.m_GameObject.instance.m_Name == name).ToArray();
            if (matches.Length != 1)
                throw new InvalidDataException("Expected one renderer " + name + ", found " + matches.Length);
            return matches[0];
        }

        private static Material[] Materials(SkinnedMeshRenderer renderer)
        {
            return renderer.m_Materials.Select(p => p == null || p.asset == null
                ? null : Load(p.asset) as Material).ToArray();
        }

        private static bool Finite(float value)
        {
            return !float.IsNaN(value) && !float.IsInfinity(value);
        }

        private static float MaximumDelta(UnityPlugin.Mesh mesh, MeshBlendShape shape)
        {
            float maximum = 0;
            for (uint i = shape.firstVertex; i < shape.firstVertex + shape.vertexCount; i++)
            {
                Vector3 delta = mesh.m_Shapes.vertices[(int)i].vertex;
                if (!Finite(delta.X) || !Finite(delta.Y) || !Finite(delta.Z))
                    throw new InvalidDataException("Non-finite blendshape position delta");
                maximum = Math.Max(maximum, delta.Length());
            }
            return maximum;
        }

        private static void Morphs(Audit audit, string label, SkinnedMeshRenderer renderer,
            int expectedCount, string expectedZeroChannel)
        {
            UnityPlugin.Mesh mesh = MeshOf(renderer);
            BlendShapeData data = mesh.m_Shapes;
            string[] names = data.channels.Select(c => c.name).ToArray();
            audit.Check(label + ".channel_count", names.Length == expectedCount,
                new { expected = expectedCount, actual = names.Length, names = names });
            bool shapeLayout = data.shapes.Count == expectedCount
                && data.fullWeights.Count == expectedCount
                && data.channels.Select(c => c.name).Distinct().Count() == expectedCount;
            for (int c = 0; shapeLayout && c < data.channels.Count; c++)
            {
                MeshBlendShapeChannel channel = data.channels[c];
                shapeLayout = channel.frameCount == 1 && channel.frameIndex == c
                    && channel.nameHash == Animator.StringToHash(channel.name)
                    && Finite(data.fullWeights[c]) && Math.Abs(data.fullWeights[c] - 100f) < 1e-5;
            }
            uint nextRecord = 0;
            for (int s = 0; shapeLayout && s < data.shapes.Count; s++)
            {
                MeshBlendShape shape = data.shapes[s];
                shapeLayout = shape.firstVertex == nextRecord
                    && shape.vertexCount == mesh.m_VertexData.m_VertexCount
                    && (long)shape.firstVertex + shape.vertexCount <= data.vertices.Count;
                for (uint v = 0; shapeLayout && v < shape.vertexCount; v++)
                {
                    BlendShapeVertex delta = data.vertices[(int)(shape.firstVertex + v)];
                    shapeLayout = delta.index == v && Finite(delta.normal.X) && Finite(delta.normal.Y)
                        && Finite(delta.normal.Z) && Finite(delta.tangent.X)
                        && Finite(delta.tangent.Y) && Finite(delta.tangent.Z);
                }
                nextRecord += shape.vertexCount;
            }
            shapeLayout = shapeLayout && nextRecord == data.vertices.Count;
            audit.Check(label + ".shape_serialization", shapeLayout,
                new { frames = data.shapes.Count, fullWeights = data.fullWeights.ToArray(),
                    deltaRecords = data.vertices.Count, meshVertices = mesh.m_VertexData.m_VertexCount });
            audit.Check(label + ".neutral_weights", renderer.m_BlendShapeWeights.Count == expectedCount
                && renderer.m_BlendShapeWeights.All(v => Finite(v) && Math.Abs(v) <= 1e-8),
                renderer.m_BlendShapeWeights.ToArray());
            if (!shapeLayout) return;
            Dictionary<string, float> maxima = new Dictionary<string, float>();
            foreach (MeshBlendShapeChannel channel in data.channels)
                maxima.Add(channel.name, MaximumDelta(mesh, data.shapes[channel.frameIndex]));
            audit.Details[label + ".delta_maxima"] = maxima;
            audit.Details[label + ".zero_displacement_channels"] = maxima
                .Where(pair => pair.Value <= 1e-8).Select(pair => pair.Key).ToArray();
            float zeroMaximum;
            audit.Check(label + ".source_zero_channel_retained",
                maxima.TryGetValue(expectedZeroChannel, out zeroMaximum) && zeroMaximum <= 1e-8,
                new { channel = expectedZeroChannel, maxDelta = zeroMaximum,
                    sourceEvidence = "H13 saved Blender source has an exactly zero position delta for this key" });
            if (label == "Face")
            {
                float maximum;
                audit.Check("Face.f21_distance", maxima.TryGetValue("eye_face.f21_special", out maximum)
                    && Math.Abs(maximum - 0.03f) <= 2e-5,
                    new { maximumDelta = maximum, expected = 0.03, tolerance = 0.00002 });
            }
        }

        private static void BindPose(Audit audit, string label, SkinnedMeshRenderer renderer)
        {
            UnityPlugin.Mesh mesh = MeshOf(renderer);
            Transform host = renderer.m_GameObject.instance.FindLinkedComponent(UnityClassID.Transform);
            bool layout = host != null && renderer.m_Bones.Count > 0
                && mesh.m_BindPose.Count == renderer.m_Bones.Count
                && mesh.m_BoneNameHashes.Count == renderer.m_Bones.Count;
            audit.Check(label + ".bind_layout", layout,
                new { bones = renderer.m_Bones.Count, bindPoses = mesh.m_BindPose.Count,
                    boneHashes = mesh.m_BoneNameHashes.Count });
            if (!layout) return;
            Matrix inverseHost = Matrix.Invert(Transform.WorldTransform(host));
            float maximum = 0;
            string worstBone = null;
            List<object> rows = new List<object>();
            for (int i = 0; i < renderer.m_Bones.Count; i++)
            {
                Transform bone = renderer.m_Bones[i] == null || renderer.m_Bones[i].asset == null
                    ? null : Load(renderer.m_Bones[i].asset) as Transform;
                if (bone == null) throw new InvalidDataException(label + " unresolved bone " + i);
                // Unity stores bind matrices transposed relative to SlimDX row vectors.
                // Confirmed against Operations.ComputeBoneMatrices in installed SB3.
                Matrix residual = Matrix.Transpose(mesh.m_BindPose[i])
                    * Transform.WorldTransform(bone) * inverseHost - Matrix.Identity;
                float error = residual.ToArray().Max(v => Math.Abs(v));
                if (!Finite(error)) throw new InvalidDataException(label + " non-finite inverse bind");
                if (error >= maximum) { maximum = error; worstBone = Name(bone); }
                rows.Add(new { bone = Name(bone), maxIdentityResidual = error });
            }
            audit.Check(label + ".neutral_inverse_binds", maximum <= 1e-4,
                new { maximumResidual = maximum, tolerance = 0.0001, worstBone = worstBone,
                    formula = "transpose(serializedBind) * boneWorld * inverse(hostWorld)", bones = rows });
        }

        private static void SpecialDirections(Audit audit, SkinnedMeshRenderer renderer)
        {
            UnityPlugin.Mesh mesh = MeshOf(renderer);
            MeshBlendShapeChannel channel = mesh.m_Shapes.channels
                .FirstOrDefault(c => c.name == "eye_face.f21_special");
            if (channel == null || mesh.m_SubMeshes.Count < 4)
            {
                audit.Check("Face.f21_submesh_directions", false, "Missing f21 or required submeshes");
                return;
            }
            MeshBlendShape shape = mesh.m_Shapes.shapes[channel.frameIndex];
            var records = mesh.m_Shapes.vertices.Skip((int)shape.firstVertex)
                .Take((int)shape.vertexCount).ToArray();
            string[] names = { "sirome", "eyeline", "special" };
            for (int s = 1; s <= 3; s++)
            {
                SubMesh submesh = mesh.m_SubMeshes[s];
                var deltas = records.Where(v => v.index >= submesh.firstVertex
                    && v.index < submesh.firstVertex + submesh.vertexCount).ToArray();
                Vector3 expected = new Vector3(0, 0, s == 3 ? 0.03f : -0.03f);
                float maximumError = deltas.Length == 0 ? float.MaxValue
                    : deltas.Max(v => (v.vertex - expected).Length());
                audit.Check("Face.f21_" + names[s - 1] + "_direction",
                    deltas.Length == submesh.vertexCount && maximumError <= 2e-5,
                    new { submesh = s, vertexCount = submesh.vertexCount, observedRecords = deltas.Length,
                        expectedDelta = new[] { expected.X, expected.Y, expected.Z },
                        minimumZ = deltas.Length == 0 ? 0 : deltas.Min(v => v.vertex.Z),
                        maximumZ = deltas.Length == 0 ? 0 : deltas.Max(v => v.vertex.Z),
                        maximumVectorError = maximumError, tolerance = 0.00002 });
            }
        }

        private static void PupilWeights(Audit audit, string label, SkinnedMeshRenderer renderer)
        {
            string[] bones = renderer.m_Bones.Select(p => p == null || p.asset == null
                ? null : Name((Transform)Load(p.asset))).ToArray();
            var vertices = new Operations.vMesh(renderer, false, false).submeshes
                .SelectMany(s => s.vertexList).ToArray();
            int invalid = 0;
            foreach (var vertex in vertices)
            {
                bool valid = vertex.weights != null && vertex.boneIndices != null
                    && vertex.weights.Length == vertex.boneIndices.Length;
                int active = 0;
                if (valid)
                {
                    for (int i = 0; i < vertex.weights.Length; i++)
                    {
                        float weight = vertex.weights[i];
                        if (!Finite(weight) || weight < 0) { valid = false; break; }
                        if (weight <= 1e-8) continue;
                        active++;
                        if (Math.Abs(weight - 1f) > 1e-6 || vertex.boneIndices[i] != 0)
                            valid = false;
                    }
                }
                if (!valid || active != 1) invalid++;
            }
            audit.Check(label + ".FaceBase_full_weight", bones.Length == 1
                && bones[0] == "cf_J_FaceBase" && vertices.Length == 179 && invalid == 0,
                new { bones = bones, vertices = vertices.Length, invalidVertices = invalid,
                    expectedWeight = 1.0 });
        }

        private static void PupilTextures(Audit audit, SkinnedMeshRenderer left, SkinnedMeshRenderer right)
        {
            Material[] materials = { Materials(left).SingleOrDefault(), Materials(right).SingleOrDefault() };
            Texture2D[] textures = new Texture2D[2];
            List<object> rows = new List<object>();
            string[] sides = { "L", "R" };
            bool valid = materials.All(m => m != null);
            for (int i = 0; i < materials.Length; i++)
            {
                Material material = materials[i];
                if (material == null) continue;
                var properties = material.m_SavedProperties.m_TexEnvs
                    .Where(e => e.Key.name == "_MainTex").ToArray();
                var pointer = properties.Length == 1 ? properties[0].Value.m_Texture : null;
                textures[i] = pointer == null || pointer.asset == null ? null
                    : Load(pointer.asset) as Texture2D;
                valid = valid && material.m_Name == "cf_m_hitomi_00_" + sides[i]
                    && pointer != null && pointer.m_FileID == 0 && pointer.m_PathID != 0
                    && textures[i] != null && textures[i].m_Name == "Exusiai_hitomi_" + sides[i] + "_KK";
                rows.Add(new { side = sides[i], material = material.m_Name, materialPathID = material.pathID,
                    texture = textures[i] == null ? null : textures[i].m_Name,
                    textureFileID = pointer == null ? (int?)null : pointer.m_FileID,
                    texturePathID = pointer == null ? (long?)null : pointer.m_PathID });
            }
            valid = valid && !System.Object.ReferenceEquals(materials[0], materials[1])
                && !System.Object.ReferenceEquals(textures[0], textures[1])
                && materials[0].pathID != materials[1].pathID
                && textures[0].pathID != textures[1].pathID;
            audit.Check("pupils.distinct_materials_and_texture_paths", valid, rows);
        }

        [Plugin]
        public static void AuditHeadBuiltV001(UnityParser parser, string reportPath)
        {
            Audit audit = new Audit();
            try
            {
                AnimatorEditor head = HeadBuilder.Open(parser, "p_cf_head_00");
                AnimatorEditor hit = HeadBuilder.Open(parser, "p_cf_head_00_hit");
                string[] removed = { "cf_O_canine", "cf_O_tooth", "cf_O_eyeline", "cf_O_eyeline_low",
                    "cf_Ohitomi_L", "cf_Ohitomi_R", "o_tang" };
                string[] remaining = removed.Where(n => head.Frames.Any(f => Name(f) == n)).ToArray();
                audit.Check("hierarchy.removed_seven", remaining.Length == 0,
                    new { expectedRemoved = removed, unexpectedlyPresent = remaining });
                audit.Check("hierarchy.retained_N_tonn_face", head.Frames.Any(f => Name(f) == "N_tonn_face")
                    && hit.Frames.Any(f => Name(f) == "N_tonn_face"), "required in visible and hit roots");
                SkinnedMeshRenderer face = Renderer(head, "cf_O_face");
                SkinnedMeshRenderer brow = Renderer(head, "cf_O_mayuge");
                SkinnedMeshRenderer left = Renderer(head, "cf_Ohitomi_L02");
                SkinnedMeshRenderer right = Renderer(head, "cf_Ohitomi_R02");
                SkinnedMeshRenderer collision = Renderer(hit, "cf_O_face_atari");
                Morphs(audit, "Face", face, 75, "kuti_face.faiueo_cl");
                Morphs(audit, "mayuge", brow, 17, "mayuge.mayu00");
                Material[] faceMaterials = Materials(face);
                audit.Check("Face.eight_materials_resolved", MeshOf(face).m_SubMeshes.Count == 8
                    && faceMaterials.Length == 8 && faceMaterials.All(m => m != null),
                    faceMaterials.Select(m => m == null ? null : m.m_Name).ToArray());
                string[] expectedFaceMaterials = { "cf_m_face_00", "cf_m_sirome_00", "cf_m_eyeline_00_up",
                    "cf_m_face_special", "cf_m_face_00", "cf_m_tang", "cf_m_tooth", "cf_m_tooth" };
                string[] actualFaceMaterials = faceMaterials.Select(m => m == null ? null : m.m_Name).ToArray();
                audit.Check("Face.material_submesh_mapping", actualFaceMaterials.SequenceEqual(expectedFaceMaterials),
                    new { expected = expectedFaceMaterials, actual = actualFaceMaterials });
                SpecialDirections(audit, face);
                foreach (SkinnedMeshRenderer pupil in new[] { left, right })
                {
                    UnityPlugin.Mesh mesh = MeshOf(pupil);
                    audit.Check(pupil.m_GameObject.instance.m_Name + ".179_vertices",
                        mesh.m_VertexData.m_VertexCount == 179, mesh.m_VertexData.m_VertexCount);
                }
                PupilWeights(audit, "pupil_left", left);
                PupilWeights(audit, "pupil_right", right);
                PupilTextures(audit, left, right);
                Material special = faceMaterials.Length > 3 ? faceMaterials[3] : null;
                audit.Check("material.special_texture_pointers_zero", special != null
                    && special.m_Name == "cf_m_face_special"
                    && special.m_SavedProperties.m_TexEnvs.All(e => e.Value.m_Texture != null
                        && e.Value.m_Texture.m_FileID == 0 && e.Value.m_Texture.m_PathID == 0),
                    special == null ? null : (object)special.m_SavedProperties.m_TexEnvs.Select(e => new {
                        property = e.Key.name, file = e.Value.m_Texture.m_FileID,
                        path = e.Value.m_Texture.m_PathID }).ToArray());
                Material[] collisionMaterials = Materials(collision);
                Material invisible = collisionMaterials.FirstOrDefault();
                bool invisibleBinding = invisible != null && invisible.m_Name == "cf_m_hit_alp"
                    && collisionMaterials.Length == MeshOf(collision).m_SubMeshes.Count
                    && collisionMaterials.All(m => System.Object.ReferenceEquals(m, invisible));
                audit.Check("hit.invisible_material_binding", invisibleBinding,
                    collisionMaterials.Select(m => m == null ? null : m.m_Name).ToArray());
                var colors = invisible == null ? new KeyValuePair<FastPropertyName, Color4>[0]
                    : invisible.m_SavedProperties.m_Colors.Where(c => c.Key.name == "_Color"
                        || c.Key.name == "_LineColor").ToArray();
                audit.Check("hit.invisible_alpha_zero", colors.Any(c => c.Key.name == "_Color")
                    && colors.All(c => Finite(c.Value.Alpha) && Math.Abs(c.Value.Alpha) <= 1e-8),
                    colors.Select(c => new { property = c.Key.name, alpha = c.Value.Alpha }).ToArray());

                var colliderEntries = collision.m_GameObject.instance.m_Component
                    .Where(c => c.Key == UnityClassID.MeshCollider).ToArray();
                LoadedByTypeDefinition collider = colliderEntries.Length == 1
                    ? Load(colliderEntries[0].Value.asset) as LoadedByTypeDefinition : null;
                UPPtr pointer = collider == null || collider.parser == null ? null
                    : collider.parser.type.Members.FirstOrDefault(t => t.Name == "m_Mesh") as UPPtr;
                Component colliderMesh = pointer == null || pointer.Value == null || pointer.Value.asset == null
                    ? null : Load(pointer.Value.asset);
                audit.Check("hit.collider_same_mesh", colliderMesh != null
                    && System.Object.ReferenceEquals(colliderMesh, MeshOf(collision)),
                    new { colliderCount = colliderEntries.Length, rendererMesh = MeshOf(collision).pathID,
                        colliderMesh = colliderMesh == null ? (long?)null : colliderMesh.pathID });

                BindPose(audit, "Face", face);
                BindPose(audit, "mayuge", brow);
                BindPose(audit, "pupil_left", left);
                BindPose(audit, "pupil_right", right);
                BindPose(audit, "hit", collision);
            }
            catch (Exception error)
            {
                audit.Check("audit.completed", false,
                    new { type = error.GetType().FullName, message = error.Message });
            }
            string directory = Path.GetDirectoryName(Path.GetFullPath(reportPath));
            Directory.CreateDirectory(directory);
            JavaScriptSerializer serializer = new JavaScriptSerializer();
            serializer.MaxJsonLength = int.MaxValue;
            File.WriteAllText(reportPath, serializer.Serialize(new {
                schema = "kkchara.head.post-build-audit.v1", source = parser.FilePath,
                status = audit.Failures.Count == 0 ? "PASS_OFFLINE_HEAD_BUILD" : "FAIL_OFFLINE_HEAD_BUILD",
                checks = audit.Checks, details = audit.Details, failures = audit.Failures,
                summary = new { passed = audit.Checks.Count(c => c.Value), failed = audit.Failures.Count },
                runtimePatternMapping = "Pending; numeric FaceBlendShape lifecycle tables are outside this audit",
                acceptance = "Serialized head structure and payload only; not in-game or visual acceptance"
            }), new System.Text.UTF8Encoding(false));
            if (audit.Failures.Count > 0)
                throw new InvalidDataException("Head post-build audit failed: " + string.Join(", ", audit.Failures));
            Report.ReportLog("HEAD_POSTBUILD_AUDIT_PASS " + reportPath);
        }
    }
}
