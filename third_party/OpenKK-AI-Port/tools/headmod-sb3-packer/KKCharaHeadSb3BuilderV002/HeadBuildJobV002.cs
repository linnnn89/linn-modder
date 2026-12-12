using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using SB3Utility;
using UnityPlugin;
using SlimDX;
using KKCharaHeadSb3V001;

namespace KKCharaHeadSb3V002
{
    // Explicit offline-stage contract. Role labels describe operations, not character names.
    public sealed class BackendSpec
    {
        public string mainRoot;
        public string hitRoot;
        public string retainedParent;
        public string rigRoot;
        public string[] removeNodes;
        public MeshSpec[] meshes;
        public MaterialDefinition[] materialDefinitions;
        public HitSpec hit;
    }
    public sealed class SubmeshMaterialSpec { public string source; public string target; }
    public sealed class MeshSpec
    {
        public string role;
        public string source;
        public string target;
        public SubmeshMaterialSpec[] materials;
        public string[] morphGroups;
        public int expectedChannels;
        public string[] zeroChannels;
        public int? expectedVertices;
    }
    public sealed class MaterialDefinition
    {
        public string id;
        public string source;
        public string name;
        public string outputName;
        public bool clearTextures;
        public Dictionary<string, string> textures;
        public bool transparent;
    }
    public sealed class HitSpec { public string source; public string target; public string material; }
    public sealed class HeadJob
    {
        public string schema;
        public BackendSpec backend;
        public MeshSpec[] meshes;
        public MaterialDefinition[] materialDefinitions;
        public HitSpec hit;
    }

    public static class HeadBuildJob
    {
        public static void Require(bool condition, string message)
        {
            if (!condition) throw new InvalidDataException("Head job V002: " + message);
        }

        public static HeadJob ReadJob(string path)
        {
            var serializer = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
            HeadJob job = serializer.Deserialize<HeadJob>(File.ReadAllText(path));
            Require(job != null && job.schema == "kkchara.head-sb3-job.v2", "Unsupported job schema");
            Require(job.backend != null, "Missing backend configuration");
            // Canonical JSON nests stage inputs under backend; convenience fields
            // below are populated only after loading, not separate JSON contracts.
            job.meshes = job.backend.meshes;
            job.materialDefinitions = job.backend.materialDefinitions;
            job.hit = job.backend.hit;
            Require(job.hit != null, "Missing hit configuration");
            Require(job.meshes != null && job.materialDefinitions != null, "Missing mesh/material definitions");
            string[] required = { "face", "brow", "pupil_left", "pupil_right" };
            Require(job.meshes.Length == required.Length && required.All(role => job.meshes.Count(m => m.role == role) == 1),
                "This first-stage backend requires exactly face, brow, pupil_left and pupil_right roles");
            Require(job.meshes.Select(m => m.source).Distinct().Count() == job.meshes.Length
                && job.meshes.Select(m => m.target).Distinct().Count() == job.meshes.Length,
                "Mesh source and target names must be unique");
            Require(job.materialDefinitions.All(m => !string.IsNullOrWhiteSpace(m.id) && !string.IsNullOrWhiteSpace(m.name)
                && !string.IsNullOrWhiteSpace(m.outputName) && (m.source == "template" || m.source == "donor")),
                "Every material needs id, source(template/donor), name and outputName");
            Require(job.materialDefinitions.Select(m => m.id).Distinct().Count() == job.materialDefinitions.Length,
                "Material definition IDs must be unique");
            Require(job.materialDefinitions.Select(m => m.outputName).Distinct().Count() == job.materialDefinitions.Length,
                "Material output names must be unique; reuse an ID to share a material");
            var ids = new HashSet<string>(job.materialDefinitions.Select(m => m.id), StringComparer.Ordinal);
            Require(job.backend.removeNodes != null && !string.IsNullOrWhiteSpace(job.backend.mainRoot)
                && !string.IsNullOrWhiteSpace(job.backend.hitRoot) && !string.IsNullOrWhiteSpace(job.backend.retainedParent),
                "Missing root/retained-parent/removal declaration");
            Require(job.backend.mainRoot != job.backend.hitRoot, "Main and hit roots must differ");
            Require(job.backend.removeNodes.Distinct().Count() == job.backend.removeNodes.Length
                && job.backend.removeNodes.All(n => !string.IsNullOrWhiteSpace(n)), "Duplicate/empty removal names");
            foreach (MeshSpec mesh in job.meshes)
            {
                Require(!string.IsNullOrWhiteSpace(mesh.source) && !string.IsNullOrWhiteSpace(mesh.target), "Missing mesh source/target");
                Require(mesh.materials != null && mesh.materials.Length > 0 && mesh.materials.All(m =>
                    !string.IsNullOrWhiteSpace(m.source) && ids.Contains(m.target)), "Invalid material map for " + mesh.source);
                Require(mesh.morphGroups != null && mesh.zeroChannels != null, "Explicit morphGroups/zeroChannels arrays required: " + mesh.source);
                Require(mesh.expectedChannels >= 0 && (mesh.morphGroups.Length == 0) == (mesh.expectedChannels == 0),
                    "Morph groups and expectedChannels disagree: " + mesh.source);
                Require(mesh.expectedVertices == null || mesh.expectedVertices > 0, "Invalid expectedVertices: " + mesh.source);
                Require(mesh.zeroChannels.Distinct().Count() == mesh.zeroChannels.Length, "Duplicate zeroChannels: " + mesh.source);
            }
            Require(job.hit.source == job.meshes.Single(m => m.role == "face").source && ids.Contains(job.hit.material)
                && !string.IsNullOrWhiteSpace(job.hit.target), "Hit must use the configured face source and a defined material");
            return job;
        }

        public static Component Load(Component component)
        {
            var pending = component as NotLoaded;
            if (pending == null) return component;
            if (pending.replacement != null) return pending.replacement;
            // The installed SB3 type lookup is not reliable for these MonoBehaviours.
            // Preserve the accepted V001 type-tree hydration, including compressed reopen.
            if (pending.classID2 == UnityClassID.MonoBehaviour)
            {
                var behavior = new MonoBehaviour(pending.file, pending.pathID, pending.classID1, pending.classID2);
                UnityParser parser = pending.file.Parser;
                Stream stream = parser.SourceStream ?? parser.Uncompressed;
                bool owns = stream == null;
                if (owns) stream = File.OpenRead(parser.FilePath);
                long previous = stream.Position;
                try { stream.Position = pending.offset; behavior.LoadFrom(stream); }
                finally { if (owns) stream.Dispose(); else stream.Position = previous; }
                pending.file.ReplaceSubfile(pending.file.Components.IndexOf(pending), behavior, pending);
                return behavior;
            }
            return pending.file.LoadComponent(pending.pathID);
        }

        public static string Name(Transform transform) { return transform.m_GameObject.instance.m_Name; }
        public static UnityPlugin.Mesh MeshOf(SkinnedMeshRenderer renderer)
        {
            Require(renderer != null && renderer.m_Mesh != null && renderer.m_Mesh.asset != null, "Unresolved renderer Mesh");
            return (UnityPlugin.Mesh)Load(renderer.m_Mesh.asset);
        }

        static void Write(string path, object value)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(path)));
            var serializer = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
            File.WriteAllText(path, serializer.Serialize(value), new System.Text.UTF8Encoding(false));
        }

        static UType Member(UType type, string name) { return type.Members.FirstOrDefault(m => m.Name == name); }
        static Uarray ArrayField(UType type, string name) { return (Uarray)Member(type, name).Members[0]; }
        static Matrix Mirror(Matrix value) { Matrix reflection = Matrix.Scaling(-1, 1, 1); return reflection * value * reflection; }

        static bool Live(Component component, UnityParser parser)
        {
            var pending = component as NotLoaded;
            if (pending != null) component = pending.replacement;
            return component != null && parser.Cabinet.Components.Contains(component);
        }

        static void RefreshType(UType type, UnityParser parser)
        {
            var pointer = type as UPPtr;
            if (pointer != null)
            {
                if (pointer.Value != null && pointer.Value.m_FileID == 0 && pointer.Value.asset is NotLoaded)
                {
                    Component loaded = Load(pointer.Value.asset);
                    if (loaded != null) pointer.Value = new PPtr<UnityPlugin.Object>(loaded, parser.Cabinet);
                }
                return;
            }
            var array = type as Uarray;
            if (array != null && array.Value != null) foreach (UType value in array.Value) RefreshType(value, parser);
            foreach (UType value in type.Members) RefreshType(value, parser);
        }

        static void RefreshPointers(UnityParser parser)
        {
            foreach (Component raw in parser.Cabinet.Components.ToArray())
            {
                if (raw.classID1 != UnityClassID.GameObject) continue;
                var gameObject = (GameObject)Load(raw);
                for (int i = 0; i < gameObject.m_Component.Count; i++)
                {
                    var row = gameObject.m_Component[i];
                    if (!(row.Value.asset is NotLoaded)) continue;
                    Component loaded = Load(row.Value.asset);
                    if (loaded != null) gameObject.m_Component[i] =
                        new KeyValuePair<UnityClassID, PPtr<Component>>(row.Key, new PPtr<Component>(loaded, parser.Cabinet));
                }
            }
            foreach (MonoBehaviour behavior in parser.Cabinet.Components.OfType<MonoBehaviour>().ToArray())
                RefreshType(behavior.Parser.type, parser);
        }

        static Material FindMaterial(UnityParser parser, string name)
        {
            var matches = new List<Material>();
            foreach (Component raw in parser.Cabinet.Components.ToArray())
                if (raw.classID1 == UnityClassID.Material)
                {
                    var material = (Material)Load(raw);
                    if (material.m_Name == name) matches.Add(material);
                }
            Require(matches.Count == 1, "Expected one material " + name + "; found " + matches.Count);
            return matches[0];
        }

        static void SetTexture(Material material, string property, Texture2D texture)
        {
            var rows = material.m_SavedProperties.m_TexEnvs.Where(t => t.Key.name == property).ToArray();
            Require(rows.Length == 1, "Missing/duplicate texture property " + material.m_Name + "/" + property);
            rows[0].Value.m_Texture = new PPtr<Texture2D>(texture, material.file);
        }

        static void SetColor(Material material, string property, Color4 color, bool required)
        {
            var values = material.m_SavedProperties.m_Colors;
            int found = 0;
            for (int i = 0; i < values.Count; i++)
                if (values[i].Key.name == property)
                {
                    values[i] = new KeyValuePair<FastPropertyName, Color4>(values[i].Key, color);
                    found++;
                }
            Require(!required || found == 1, "Missing/duplicate color property " + material.m_Name + "/" + property);
        }

        static Texture2D AddTexture(UnityParser parser, string path, string name)
        {
            Require(Path.IsPathRooted(path) && File.Exists(path), "Texture path missing or unresolved: " + path);
            var imported = new ImportedTexture(path) { Name = name + ".png" };
            Texture2D texture = parser.AddTexture(imported, false, false);
            texture.m_Name = name;
            return texture;
        }

        static Dictionary<string, Material> PrepareMaterials(UnityParser parser, UnityParser donor, HeadJob job, string reportPath)
        {
            var result = new Dictionary<string, Material>(StringComparer.Ordinal);
            var textureCache = new Dictionary<string, Texture2D>(StringComparer.OrdinalIgnoreCase);
            string transparentPath = Path.Combine(Path.GetDirectoryName(Path.GetFullPath(reportPath)), "transparent.png");
            foreach (MaterialDefinition spec in job.materialDefinitions)
            {
                UnityParser origin = spec.source == "template" ? parser : donor;
                Require(origin != null, "Material donor required for " + spec.id);
                Material source = FindMaterial(origin, spec.name);
                Material material;
                if (spec.source == "template" && spec.outputName == spec.name) material = source;
                else
                {
                    // Cross-cabinet Clone silently reuses destination assets by
                    // original name. This first framework rejects that ambiguity.
                    if (spec.source == "donor")
                        Require(!parser.Cabinet.Components.Where(c => c.classID1 == UnityClassID.Material)
                            .ToArray().Select(c => (Material)Load(c)).Any(m => m.m_Name == spec.name),
                            "Donor material name collides with an existing template material: " + spec.name);
                    // Resolve the shader before copying so the saved bundle owns it.
                    if (source.m_Shader.asset != null)
                        source.m_Shader = new PPtr<Shader>((Shader)Load(source.m_Shader.asset));
                    material = source.Clone(parser.Cabinet, spec.source == "donor" && !spec.clearTextures && !spec.transparent);
                    material.m_Name = spec.outputName;
                }
                if (spec.clearTextures || spec.transparent)
                    foreach (var row in material.m_SavedProperties.m_TexEnvs)
                        row.Value.m_Texture = new PPtr<Texture2D>((Texture2D)null);
                if (spec.textures != null)
                    foreach (var assignment in spec.textures)
                    {
                        Texture2D texture;
                        if (!textureCache.TryGetValue(assignment.Value, out texture))
                        {
                            texture = AddTexture(parser, assignment.Value,
                                "HeadJob_" + spec.id + "_" + assignment.Key.TrimStart('_'));
                            textureCache.Add(assignment.Value, texture);
                        }
                        SetTexture(material, assignment.Key, texture);
                    }
                if (spec.transparent)
                {
                    Require(spec.textures == null || spec.textures.Count == 0,
                        "transparent=true cannot also assign ordinary texture files: " + spec.id);
                    if (!File.Exists(transparentPath))
                        using (var bitmap = new System.Drawing.Bitmap(2, 2, System.Drawing.Imaging.PixelFormat.Format32bppArgb))
                            bitmap.Save(transparentPath, System.Drawing.Imaging.ImageFormat.Png);
                    SetTexture(material, "_MainTex", AddTexture(parser, transparentPath, "HeadJob_" + spec.id + "_zero"));
                    SetColor(material, "_Color", new Color4(0f, 1f, 1f, 1f), true);
                    SetColor(material, "_LineColor", new Color4(0f, 0f, 0f, 0f), false);
                }
                result.Add(spec.id, material);
            }
            return result;
        }

        static WorkspaceMesh MeshByName(ImportedEditor workspace, string name)
        {
            var matches = workspace.Meshes.Where(m => m.Name == name).ToArray();
            Require(matches.Length == 1, "Expected one imported mesh " + name + "; found " + matches.Length);
            return matches[0];
        }

        static WorkspaceMorph MorphByName(ImportedEditor workspace, MeshSpec mesh, string group)
        {
            // Clip names alone are not unique when another mesh has the same group.
            var matches = workspace.Morphs.Where(m => m.Name == group + " [" + mesh.source + "]"
                || (m.Name == group && !m.Name.Contains(" ["))).ToArray();
            Require(matches.Length == 1, "Expected one morph group " + group + " for " + mesh.source);
            return matches[0];
        }

        static Matrix MatrixFromRows(object raw)
        {
            var values = ((System.Collections.IEnumerable)raw).Cast<object>()
                .SelectMany(row => ((System.Collections.IEnumerable)row).Cast<object>()).Select(Convert.ToSingle).ToArray();
            Require(values.Length == 16 && values.All(v => !float.IsNaN(v) && !float.IsInfinity(v)), "Expected finite 4x4 model matrix");
            return new Matrix { M11 = values[0], M12 = values[1], M13 = values[2], M14 = values[3],
                M21 = values[4], M22 = values[5], M23 = values[6], M24 = values[7],
                M31 = values[8], M32 = values[9], M33 = values[10], M34 = values[11],
                M41 = values[12], M42 = values[13], M43 = values[14], M44 = values[15] };
        }

        static object NormalizeWorkspace(ImportedEditor workspace, HeadJob job, string transformPath)
        {
            var serializer = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
            var info = serializer.Deserialize<Dictionary<string, object>>(File.ReadAllText(transformPath));
            float units = Convert.ToSingle(info["measured_export_to_donor_scale"]);
            Require(units > 0 && !float.IsNaN(units) && !float.IsInfinity(units), "Invalid measured export unit factor");
            var models = (Dictionary<string, object>)info["models"];
            var transformed = new HashSet<WorkspaceMorph>();
            int morphVerticesTransformed = 0, morphAliasRecordsSkipped = 0;
            foreach (MeshSpec spec in job.meshes)
            {
                WorkspaceMesh mesh = MeshByName(workspace, spec.source);
                foreach (ImportedSubmesh submesh in mesh.SubmeshList)
                {
                    // The installed FBX importer already applies global TRS to Basis.
                    foreach (ImportedVertex vertex in submesh.VertexList) vertex.Position /= units;
                    submesh.WorldCoords = false;
                }
                if (spec.morphGroups.Length == 0) continue;
                Require(models.ContainsKey(spec.source), "Missing FBX model matrix for " + spec.source);
                var model = (Dictionary<string, object>)models[spec.source];
                Matrix linear = Matrix.Transpose(MatrixFromRows(model["normalized_matrix"]));
                linear.M41 = linear.M42 = linear.M43 = 0;
                Matrix normals = Matrix.Transpose(Matrix.Invert(linear));
                // ImportedVertex is a reference type. FBX can reuse one instance
                // in several records of a split control point; its local delta
                // must receive this source mesh's transform only once.
                var transformedVertices = new HashSet<ImportedVertex>();
                foreach (string group in spec.morphGroups)
                {
                    WorkspaceMorph morph = MorphByName(workspace, spec, group);
                    Require(transformed.Add(morph), "Morph group reused between mesh declarations: " + morph.Name);
                    foreach (ImportedMorphKeyframe key in morph.KeyframeList)
                        foreach (ImportedVertex vertex in key.VertexList)
                        {
                            if (!transformedVertices.Add(vertex))
                            {
                                morphAliasRecordsSkipped++;
                                continue;
                            }
                            morphVerticesTransformed++;
                            // Shape payloads are still LOCAL differences; no translation.
                            vertex.Position = Vector3.TransformNormal(vertex.Position, linear);
                            vertex.Normal = Vector3.TransformNormal(vertex.Normal, normals);
                            Vector3 tangent = Vector3.TransformNormal(new Vector3(vertex.Tangent.X, vertex.Tangent.Y, vertex.Tangent.Z), linear);
                            vertex.Tangent = new Vector4(tangent, vertex.Tangent.W);
                        }
                }
            }
            return new { factor = units, basis = "divide already-global positions", morph = "per-source normalized linear matrix, once per ImportedVertex reference",
                morphVerticesTransformed = morphVerticesTransformed, morphAliasRecordsSkipped = morphAliasRecordsSkipped };
        }

        static Transform UniqueFrame(AnimatorEditor editor, string name)
        {
            var matches = editor.Frames.Where(f => Name(f) == name).ToArray();
            Require(matches.Length == 1, "Expected one frame " + name + "; found " + matches.Length);
            return matches[0];
        }

        static void ValidateDeletion(AnimatorEditor editor, HeadJob job)
        {
            Transform parent = UniqueFrame(editor, job.backend.retainedParent);
            string parentPath = editor.GetTransformPath(parent);
            string[] protectedNames = job.meshes.Select(m => m.target).Concat(new[] { job.backend.mainRoot,
                job.backend.retainedParent }).ToArray();
            string[] protectedPaths = job.meshes.Select(m => editor.GetTransformPath(UniqueFrame(editor, m.target))).ToArray();
            foreach (string name in job.backend.removeNodes)
            {
                Require(!protectedNames.Contains(name), "Removal includes a protected node: " + name);
                string path = editor.GetTransformPath(UniqueFrame(editor, name));
                Require(path.StartsWith(parentPath + "/", StringComparison.Ordinal), "Removal outside retained-parent subtree: " + name);
                Require(!protectedPaths.Any(p => p == path || p.StartsWith(path + "/", StringComparison.Ordinal)),
                    "Removal would delete a retained mesh target/ancestor: " + name);
                Require(!job.backend.removeNodes.Where(n => n != name).Any(n =>
                    editor.GetTransformPath(UniqueFrame(editor, n)).StartsWith(path + "/", StringComparison.Ordinal)),
                    "Redundant nested removal declarations are unsupported: " + name);
            }
        }

        static int Replace(AnimatorEditor editor, WorkspaceMesh mesh, string target)
        {
            int rendererId = editor.GetMeshRendererId(target);
            Require(rendererId >= 0, "Target renderer missing: " + target);
            editor.RemoveMeshRenderer(rendererId);
            int frameId = editor.GetFrameId(target);
            Require(frameId >= 0, "Target frame missing: " + target);
            Matrix host = Transform.WorldTransform(editor.Frames[frameId]);
            Require((host - Matrix.Identity).ToArray().All(v => Math.Abs(v) < 1e-5),
                "Nonidentity target host requires a later explicit local-space adapter: " + target);
            foreach (ImportedBone bone in mesh.BoneList)
            {
                string leaf = bone.Name.Substring(bone.Name.LastIndexOf('/') + 1);
                Transform targetBone = UniqueFrame(editor, leaf);
                bone.Matrix = Mirror(host * Matrix.Invert(Transform.WorldTransform(targetBone)));
            }
            int replaced = editor.ReplaceMeshRenderer(mesh, frameId, false, "Replace", "Replace", false);
            Require(replaced >= 0, "ReplaceMeshRenderer failed: " + target);
            editor.CalculateNormals(replaced, -1);
            editor.CalculateTangents(replaced);
            MeshOf((SkinnedMeshRenderer)editor.Meshes[replaced]).m_Name = mesh.Name;
            return replaced;
        }

        static void Bind(AnimatorEditor editor, int meshId, Material[] materials)
        {
            var renderer = (SkinnedMeshRenderer)editor.Meshes[meshId];
            Require(MeshOf(renderer).m_SubMeshes.Count == materials.Length, "Material/submesh counts differ");
            renderer.m_Materials.Clear();
            foreach (Material material in materials) renderer.m_Materials.Add(new PPtr<Material>(material, renderer.file));
        }

        static object CleanReferences(UnityParser parser)
        {
            var changes = new List<object>();
            foreach (Component raw in parser.Cabinet.Components.ToArray())
            {
                if (raw.classID2 != UnityClassID.MonoBehaviour) continue;
                var behavior = (MonoBehaviour)Load(raw);
                behavior.Parser.UpdatePointers();
                MonoScript script = AssetCabinet.LoadMonoScript(behavior);
                if (script == null) continue;
                if (script.m_ClassName == "FaceBlendShape")
                    foreach (string name in new[] { "EyesCtrl", "MouthCtrl", "EyebrowCtrl" })
                    {
                        UType controller = Member(behavior.Parser.type, name);
                        if (controller == null) continue;
                        Uarray array = ArrayField(controller, "FBSTarget");
                        int before = array.Value.Length;
                        array.Value = array.Value.Where(value => {
                            var pointer = (UPPtr)Member(value, "ObjTarget");
                            return pointer.Value != null && Live(pointer.Value.asset, parser);
                        }).ToArray();
                        changes.Add(new { field = name + ".FBSTarget", before = before, after = array.Value.Length });
                    }
                if (script.m_ClassName == "ChaForegroundComponent")
                {
                    Uarray array = ArrayField(behavior.Parser.type, "lstSrqcEyes");
                    int before = array.Value.Length;
                    array.Value = array.Value.Where(value => {
                        var pointer = (UPPtr)value;
                        return pointer.Value != null && Live(pointer.Value.asset, parser);
                    }).ToArray();
                    changes.Add(new { field = "lstSrqcEyes", before = before, after = array.Value.Length });
                }
            }
            return changes;
        }

        static object BindCollider(AnimatorEditor editor, int rendererId)
        {
            var renderer = (SkinnedMeshRenderer)editor.Meshes[rendererId];
            var colliderRows = renderer.m_GameObject.instance.m_Component.Where(c => c.Key == UnityClassID.MeshCollider).ToArray();
            Require(colliderRows.Length == 1, "Expected one MeshCollider on hit target");
            var collider = Load(colliderRows[0].Value.asset) as LoadedByTypeDefinition;
            Require(collider != null, "MeshCollider type tree missing");
            var pointer = Member(collider.parser.type, "m_Mesh") as UPPtr;
            Require(pointer != null, "MeshCollider.m_Mesh pointer missing");
            pointer.Value = new PPtr<UnityPlugin.Object>(MeshOf(renderer), collider.file);
            return new { host = renderer.m_GameObject.instance.m_Name, renderer = renderer.pathID,
                mesh = MeshOf(renderer).pathID, collider = collider.pathID };
        }

        static object MorphMetrics(UnityPlugin.Mesh mesh)
        {
            var rows = new List<object>();
            foreach (MeshBlendShapeChannel channel in mesh.m_Shapes.channels)
            {
                MeshBlendShape shape = mesh.m_Shapes.shapes[channel.frameIndex];
                var records = mesh.m_Shapes.vertices.Skip((int)shape.firstVertex).Take((int)shape.vertexCount).ToArray();
                var bySubmesh = mesh.m_SubMeshes.Select((submesh, index) => {
                    var selected = records.Where(v => v.index >= submesh.firstVertex
                        && v.index < submesh.firstVertex + submesh.vertexCount).Select(v => v.vertex).ToArray();
                    return new { submesh = index, count = selected.Length,
                        maxDelta = selected.Length == 0 ? 0f : selected.Max(v => v.Length()),
                        minZ = selected.Length == 0 ? 0f : selected.Min(v => v.Z),
                        maxZ = selected.Length == 0 ? 0f : selected.Max(v => v.Z) };
                }).ToArray();
                rows.Add(new { name = channel.name, maxDelta = records.Length == 0 ? 0f : records.Max(v => v.vertex.Length()),
                    submeshes = bySubmesh });
            }
            return rows;
        }

        [Plugin]
        public static void BuildHeadJobV002(UnityParser parser, UnityParser materialDonor, ImportedEditor workspace,
            string jobPath, string transformPath, string reportPath)
        {
            HeadJob job = ReadJob(jobPath);
            AnimatorEditor main = HeadBuilder.Open(parser, job.backend.mainRoot);
            RefreshPointers(parser);
            ValidateDeletion(main, job);
            // Reject mismatched source contracts before material/geometry mutation.
            foreach (MeshSpec spec in job.meshes)
            {
                WorkspaceMesh source = MeshByName(workspace, spec.source);
                Require(source.SubmeshList.Select(s => s.Material).SequenceEqual(spec.materials.Select(m => m.source)),
                    "FBX material order differs from declared map: " + spec.source);
                int vertices = source.SubmeshList.Sum(s => s.VertexList.Count);
                Require(!spec.expectedVertices.HasValue || vertices == spec.expectedVertices.Value,
                    "Source vertex count differs from declared expectedVertices: " + spec.source);
                foreach (string group in spec.morphGroups) MorphByName(workspace, spec, group);
                foreach (ImportedBone bone in source.BoneList)
                    UniqueFrame(main, bone.Name.Substring(bone.Name.LastIndexOf('/') + 1));
            }
            object normalization = NormalizeWorkspace(workspace, job, transformPath);
            Dictionary<string, Material> materials = PrepareMaterials(parser, materialDonor, job, reportPath);
            foreach (string name in job.backend.removeNodes) main.RemoveFrame(main.GetFrameId(name));
            var editor = new Unity3dEditor(parser);
            editor.BeginTransfer();
            var results = new List<object>();
            foreach (MeshSpec spec in job.meshes)
            {
                WorkspaceMesh source = MeshByName(workspace, spec.source);
                int targetId = Replace(main, source, spec.target);
                Bind(main, targetId, spec.materials.Select(m => materials[m.target]).ToArray());
                HeadMorphImport.Result morphResult = null;
                if (spec.morphGroups.Length > 0)
                    morphResult = HeadMorphImport.Build(main, targetId, source,
                        spec.morphGroups.Select(group => MorphByName(workspace, spec, group)).ToArray(), true);
                var renderer = (SkinnedMeshRenderer)main.Meshes[targetId];
                UnityPlugin.Mesh mesh = MeshOf(renderer);
                Require(mesh.m_Shapes.channels.Count == spec.expectedChannels,
                    "Output morph count differs from declaration: " + spec.source);
                foreach (string zero in spec.zeroChannels)
                {
                    MeshBlendShapeChannel channel = mesh.m_Shapes.channels.SingleOrDefault(c => c.name == zero);
                    Require(channel != null, "Declared zero channel missing: " + zero);
                    MeshBlendShape frame = mesh.m_Shapes.shapes[channel.frameIndex];
                    Require(mesh.m_Shapes.vertices.Skip((int)frame.firstVertex).Take((int)frame.vertexCount)
                        .All(v => v.vertex.Length() <= 1e-8), "Declared zero channel moves: " + zero);
                }
                results.Add(new { role = spec.role, source = spec.source, target = spec.target,
                    vertices = mesh.m_VertexData.m_VertexCount, submeshes = mesh.m_SubMeshes.Count,
                    materials = spec.materials, morphImport = morphResult, morphMetrics = MorphMetrics(mesh) });
            }
            AnimatorEditor hit = HeadBuilder.Open(parser, job.backend.hitRoot);
            UniqueFrame(hit, job.backend.retainedParent);
            WorkspaceMesh hitSource = MeshByName(workspace, job.hit.source);
            int hitId = Replace(hit, hitSource, job.hit.target);
            Bind(hit, hitId, Enumerable.Repeat(materials[job.hit.material], hitSource.SubmeshList.Count).ToArray());
            object collider = BindCollider(hit, hitId);
            object references = CleanReferences(parser);
            editor.EndTransfer();
            Write(reportPath, new { schema = "kkchara.head-sb3-build-report.v2", status = "BUILT_FOR_OFFLINE_REVIEW",
                job = Path.GetFullPath(jobPath), removed = job.backend.removeNodes, retainedParent = job.backend.retainedParent,
                normalization = normalization, meshes = results, collider = collider, references = references,
                runtimePatternMapping = "Not performed: stock numeric FaceBlendShape tables require a later stage",
                boundary = "Offline template assembly only; no packaging, game deployment or visual acceptance" });
            Report.ReportLog("HEAD_JOB_BUILD_DONE " + reportPath);
        }
    }
}
