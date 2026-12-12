using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using SB3Utility;
using UnityPlugin;
using KKCharaHeadSb3V001;

namespace KKCharaHeadSb3TexturesV001
{
    public sealed class TextureManifest
    {
        public string schema;
        public string sourceBundle;
        public string outputDirectory;
        public string outputBundleName;
        public string faceTexture;
        public string specialTexture;
        public string detailMaskTexture;
        public string sb3Root;
    }

    public static class HeadTextures
    {
        // These names are the actual saved H15 material/property contract.
        static readonly string[] FaceUsers = { "cf_m_face_00", "cf_m_eyeline_00_up", "cf_m_sirome_00", "cf_m_mayuge_00" };
        static readonly string[] Aux = { "_NormalMask", "_Texture2", "_Texture3", "_liquidmask" };
        const string Special = "cf_m_face_special";
        static readonly HashSet<UnityClassID> PreservedClasses = new HashSet<UnityClassID> {
            UnityClassID.Mesh, UnityClassID.SkinnedMeshRenderer, UnityClassID.Material,
            UnityClassID.Transform, UnityClassID.GameObject, UnityClassID.MeshCollider
        };

        static void Require(bool value, string message)
        {
            if (!value) throw new InvalidDataException(message);
        }

        static TextureManifest Read(string path)
        {
            var job = new JavaScriptSerializer().Deserialize<TextureManifest>(File.ReadAllText(path));
            Require(job != null && job.schema == "kkchara.head.material-patch.v1", "Unsupported material manifest");
            foreach (string input in new[] { job.sourceBundle, job.faceTexture, job.specialTexture, job.detailMaskTexture })
                Require(!string.IsNullOrWhiteSpace(input) && Path.IsPathRooted(input) && File.Exists(input), "Missing absolute input: " + input);
            return job;
        }

        static void Write(string path, object report)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(path)));
            var serializer = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
            File.WriteAllText(path, serializer.Serialize(report), new System.Text.UTF8Encoding(false));
        }

        static Component Load(Component component)
        {
            var pending = component as NotLoaded;
            return pending == null ? component : pending.replacement ?? pending.file.LoadComponent(pending.pathID);
        }

        static void OpenRoots(UnityParser parser)
        {
            // V001 Open hydrates compressed MonoBehaviours with the accepted ABI.
            HeadBuilder.Open(parser, "p_cf_head_00");
            HeadBuilder.Open(parser, "p_cf_head_00_hit");
        }

        static Dictionary<string, Material> Materials(UnityParser parser)
        {
            return parser.Cabinet.Components.ToArray().Where(c => c.classID1 == UnityClassID.Material)
                .Select(c => (Material)Load(c)).ToDictionary(m => m.m_Name, StringComparer.Ordinal);
        }

        static UnityTexEnv Slot(Material material, string property)
        {
            var rows = material.m_SavedProperties.m_TexEnvs.Where(row => row.Key.name == property).ToArray();
            Require(rows.Length == 1, "Expected one property: " + material.m_Name + "/" + property);
            return rows[0].Value;
        }

        static Texture2D Texture(UnityTexEnv slot)
        {
            return slot.m_Texture == null || slot.m_Texture.asset == null ? null : Load(slot.m_Texture.asset) as Texture2D;
        }

        static byte[] Bytes(Component component)
        {
            using (var stream = new MemoryStream()) { component.WriteTo(stream); return stream.ToArray(); }
        }

        static byte[] EnvBytes(UnityTexEnv environment)
        {
            using (var stream = new MemoryStream()) { environment.WriteTo(stream); return stream.ToArray(); }
        }

        static void CopyEnvironment(Material source, Material target, string property)
        {
            UnityTexEnv original = Slot(source, property), destination = Slot(target, property);
            // Copy the entire serialized texture environment, not just the image ID.
            using (var stream = new MemoryStream(EnvBytes(original))) destination.LoadFrom(stream);
        }

        static void Assign(Material material, string property, Texture2D texture, bool numericPointer)
        {
            Slot(material, property).m_Texture = numericPointer
                ? new PPtr<Texture2D>((Texture2D)null) { m_FileID = 0, m_PathID = texture.pathID }
                : new PPtr<Texture2D>(texture, material.file);
        }

        static void ValidateSlots(Dictionary<string, Material> materials)
        {
            foreach (string name in FaceUsers.Concat(new[] { Special })) Require(materials.ContainsKey(name), "Missing material " + name);
            Material face = materials[FaceUsers[0]], special = materials[Special];
            foreach (string name in FaceUsers) Slot(materials[name], "_MainTex");
            Slot(special, "_MainTex"); Slot(face, "_DetailMask"); Slot(special, "_DetailMask");
            foreach (string property in Aux)
            {
                UnityTexEnv source = Slot(face, property); Slot(special, property);
                Require(source.m_Texture != null && source.m_Texture.m_FileID == 0
                    && source.m_Texture.m_PathID != 0 && Texture(source) != null, "Face auxiliary is unresolved: " + property);
            }
            Require(face.m_SavedProperties.m_TexEnvs.Any(row => row.Key.name.StartsWith("_overtex", StringComparison.OrdinalIgnoreCase)),
                "Face has no OverTex slots");
        }

        static void Apply(Dictionary<string, Material> materials, Texture2D[] images, bool numericPointer)
        {
            Material face = materials[FaceUsers[0]], special = materials[Special];
            foreach (var row in face.m_SavedProperties.m_TexEnvs
                .Where(row => row.Key.name.StartsWith("_overtex", StringComparison.OrdinalIgnoreCase)))
                row.Value.m_Texture = new PPtr<Texture2D>((Texture2D)null);
            foreach (string name in FaceUsers) Assign(materials[name], "_MainTex", images[0], numericPointer);
            foreach (string property in Aux) CopyEnvironment(face, special, property);
            Assign(special, "_MainTex", images[1], numericPointer);
            Assign(face, "_DetailMask", images[2], numericPointer);
            Assign(special, "_DetailMask", images[2], numericPointer);
        }

        static Texture2D Import(UnityParser parser, string path, string name)
        {
            Require(!parser.Textures.ToArray().Any(raw => ((Texture2D)Load(raw)).m_Name == name), "Texture output name exists: " + name);
            Texture2D texture = parser.AddTexture(new ImportedTexture(path) { Name = name + ".png" }, false, false);
            texture.m_Name = name;
            return texture;
        }

        static void InheritImageMetadata(Texture2D image, Texture2D original)
        {
            Require(original != null, "Missing source texture metadata for " + image.m_Name);
            Require(image.m_TextureFormat == original.m_TextureFormat,
                "Native imported format differs from original texture: " + image.m_Name);
            image.m_ColorSpace = original.m_ColorSpace;
        }

        static Dictionary<long, byte[]> Snapshot(UnityParser parser, bool includeEditedMaterials)
        {
            var excluded = new HashSet<string>(FaceUsers.Concat(new[] { Special }), StringComparer.Ordinal);
            var result = new Dictionary<long, byte[]>();
            foreach (Component raw in parser.Cabinet.Components.ToArray())
            {
                if (!PreservedClasses.Contains(raw.classID1)) continue;
                Component component = Load(raw);
                var material = component as Material;
                if (!includeEditedMaterials && material != null && excluded.Contains(material.m_Name)) continue;
                result.Add(component.pathID, Bytes(component));
            }
            return result;
        }

        static object Hit(UnityParser parser)
        {
            AnimatorEditor editor = HeadBuilder.Open(parser, "p_cf_head_00_hit");
            var renderer = editor.Meshes.OfType<SkinnedMeshRenderer>()
                .Single(r => r.m_GameObject.instance.m_Name == "cf_O_face_atari");
            var mesh = (UnityPlugin.Mesh)Load(renderer.m_Mesh.asset);
            var entries = renderer.m_GameObject.instance.m_Component.Where(c => c.Key == UnityClassID.MeshCollider).ToArray();
            Require(entries.Length == 1, "Expected one hit MeshCollider");
            var collider = (LoadedByTypeDefinition)Load(entries[0].Value.asset);
            var pointer = (UPPtr)collider.parser.type.Members.Single(member => member.Name == "m_Mesh");
            Require(pointer.Value != null && pointer.Value.m_FileID == 0 && pointer.Value.m_PathID == mesh.pathID,
                "Hit collider must point to the renderer's Mesh asset");
            Require(mesh.pathID != 0 && mesh.pathID != renderer.pathID, "Hit Mesh/SMR identity invalid");
            return new { rendererPathID = renderer.pathID, meshPathID = mesh.pathID,
                colliderPathID = collider.pathID, colliderMeshPathID = pointer.Value.m_PathID,
                meshMinusRenderer = mesh.pathID - renderer.pathID, changed = false };
        }

        static object MaterialReport(Dictionary<string, Material> materials)
        {
            return FaceUsers.Concat(new[] { Special }).Select(name => {
                Material material = materials[name];
                return new { name = name, pathID = material.pathID,
                    textures = material.m_SavedProperties.m_TexEnvs.Select(row => new {
                        property = row.Key.name, fileID = row.Value.m_Texture.m_FileID,
                        pathID = row.Value.m_Texture.asset == null ? row.Value.m_Texture.m_PathID : row.Value.m_Texture.asset.pathID,
                        texture = Texture(row.Value) == null ? null : Texture(row.Value).m_Name,
                        format = Texture(row.Value) == null ? null : Texture(row.Value).m_TextureFormat.ToString(),
                        colorSpace = Texture(row.Value) == null ? (int?)null : Texture(row.Value).m_ColorSpace,
                        scale = new[] { row.Value.m_Scale.X, row.Value.m_Scale.Y },
                        offset = new[] { row.Value.m_Offset.X, row.Value.m_Offset.Y }
                    }).ToArray() };
            }).ToArray();
        }

        [Plugin]
        public static void InspectHeadTexturesV001(UnityParser parser, string reportPath)
        {
            OpenRoots(parser);
            var materials = Materials(parser);
            ValidateSlots(materials);
            Write(reportPath, new { status = "INSPECTED_HEAD_TEXTURES_V001", source = parser.FilePath,
                hit = Hit(parser), materials = MaterialReport(materials) });
            Report.ReportLog("INSPECTED_HEAD_TEXTURES_V001 " + reportPath);
        }

        [Plugin]
        public static void PatchHeadTexturesV001(UnityParser parser, string manifestPath, string reportPath)
        {
            try { Patch(parser, manifestPath, reportPath); }
            catch (Exception error)
            {
                Write(reportPath, new { status = "FAILED_HEAD_TEXTURES_PATCH_V001", error = error.ToString() });
                Report.ReportLog(error.ToString());
                throw;
            }
        }

        static void Patch(UnityParser parser, string manifestPath, string reportPath)
        {
            TextureManifest manifest = Read(manifestPath);
            Require(StringComparer.OrdinalIgnoreCase.Equals(Path.GetFullPath(parser.FilePath), Path.GetFullPath(manifest.sourceBundle)),
                "Parser source differs from manifest baseline");
            OpenRoots(parser);
            var materials = Materials(parser);
            ValidateSlots(materials);
            object hit = Hit(parser);
            var before = Snapshot(parser, false);
            string[] sources = { manifest.faceTexture, manifest.specialTexture, manifest.detailMaskTexture };
            Texture2D originalFace = Texture(Slot(materials[FaceUsers[0]], "_MainTex"));
            Texture2D originalMask = Texture(Slot(materials[FaceUsers[0]], "_DetailMask"));
            var images = sources.Select(path => Import(parser, path, Path.GetFileNameWithoutExtension(path))).ToArray();
            InheritImageMetadata(images[0], originalFace);
            InheritImageMetadata(images[1], originalFace);
            InheritImageMetadata(images[2], originalMask);
            Apply(materials, images, false);
            var after = Snapshot(parser, false);
            Require(before.Count == after.Count && before.All(pair => after.ContainsKey(pair.Key) && pair.Value.SequenceEqual(after[pair.Key])),
                "Material patch changed a protected component");
            Write(reportPath, new { status = "PATCHED_HEAD_TEXTURES_V001", source = parser.FilePath, hit = hit,
                unchangedComponents = before.Count, materials = MaterialReport(materials),
                imageEncoding = "Native DXT5 import preserves the original texture format; block compression quantizes PNG colors",
                images = images.Select(t => new { name = t.m_Name, width = t.m_Width, height = t.m_Height,
                    format = t.m_TextureFormat.ToString(), colorSpace = t.m_ColorSpace, imageBytes = t.image_data.Length }).ToArray() });
            Report.ReportLog("PATCHED_HEAD_TEXTURES_V001 " + reportPath);
        }

        [Plugin]
        public static void AuditHeadTexturesV001(UnityParser parser, UnityParser baseline, string manifestPath, string reportPath)
        {
            var checks = new Dictionary<string, bool>();
            var details = new Dictionary<string, object>();
            Action<string, bool, object> check = (name, pass, detail) => { checks[name] = pass; details[name] = detail; };
            try
            {
                TextureManifest manifest = Read(manifestPath);
                Require(StringComparer.OrdinalIgnoreCase.Equals(Path.GetFullPath(baseline.FilePath), Path.GetFullPath(manifest.sourceBundle)),
                    "Audit baseline differs from manifest");
                OpenRoots(baseline); OpenRoots(parser);
                var originalMaterials = Materials(baseline);
                var actualMaterials = Materials(parser);
                ValidateSlots(originalMaterials); ValidateSlots(actualMaterials);
                check("material_inventory_unchanged", originalMaterials.Keys.OrderBy(x => x).SequenceEqual(actualMaterials.Keys.OrderBy(x => x)),
                    new { before = originalMaterials.Count, after = actualMaterials.Count });
                var before = Snapshot(baseline, false);
                var after = Snapshot(parser, false);
                var changed = before.Where(pair => !after.ContainsKey(pair.Key) || !pair.Value.SequenceEqual(after[pair.Key]))
                    .Select(pair => pair.Key).ToArray();
                check("mesh_morph_weights_hierarchy_and_other_materials_byte_identical",
                    before.Count == after.Count && changed.Length == 0,
                    new { before = before.Count, after = after.Count, changedPathIDs = changed });
                details["hit"] = Hit(parser);
                check("hit_reference_unchanged", new JavaScriptSerializer().Serialize(Hit(baseline))
                    == new JavaScriptSerializer().Serialize(details["hit"]), details["hit"]);
                var images = new[] { Texture(Slot(actualMaterials[FaceUsers[0]], "_MainTex")),
                    Texture(Slot(actualMaterials[Special], "_MainTex")), Texture(Slot(actualMaterials[FaceUsers[0]], "_DetailMask")) };
                var previousImages = new[] { Texture(Slot(originalMaterials[FaceUsers[0]], "_MainTex")),
                    Texture(Slot(originalMaterials[Special], "_MainTex")), Texture(Slot(originalMaterials[FaceUsers[0]], "_DetailMask")) };
                var metadataSources = new[] { previousImages[0], previousImages[0], previousImages[2] };
                string[] sources = { manifest.faceTexture, manifest.specialTexture, manifest.detailMaskTexture };
                string[] imageNames = sources.Select(path => Path.GetFileNameWithoutExtension(path)).ToArray();
                long[] originalIds = baseline.Cabinet.Components.Select(c => c.pathID).ToArray();
                var added = parser.Cabinet.Components.Where(c => !originalIds.Contains(c.pathID)).ToArray();
                check("only_three_textures_added", added.Length == 3 && added.All(c => c.classID1 == UnityClassID.Texture2D),
                    added.Select(c => new { pathID = c.pathID, type = c.classID1.ToString() }).ToArray());
                for (int i = 0; i < images.Length; i++)
                {
                    Texture2D actual = images[i];
                    Require(actual != null, "Missing imported image " + imageNames[i]);
                    Texture2D expected = Import(baseline, sources[i], imageNames[i]);
                    int importerDefaultColorSpace = expected.m_ColorSpace;
                    InheritImageMetadata(expected, metadataSources[i]);
                    check("texture_metadata." + imageNames[i], actual.m_ColorSpace == metadataSources[i].m_ColorSpace
                        && actual.m_TextureFormat == metadataSources[i].m_TextureFormat,
                        new { sourceTexture = metadataSources[i].m_Name, expectedColorSpace = metadataSources[i].m_ColorSpace,
                            actualColorSpace = actual.m_ColorSpace, expectedFormat = metadataSources[i].m_TextureFormat.ToString(),
                            actualFormat = actual.m_TextureFormat.ToString(), importerDefaultColorSpace = importerDefaultColorSpace });
                    check("image." + imageNames[i], actual.m_Name == imageNames[i] && actual.m_Width == expected.m_Width
                        && actual.m_Height == expected.m_Height && actual.m_TextureFormat == expected.m_TextureFormat
                        && actual.m_MipCount == expected.m_MipCount && actual.image_data.SequenceEqual(expected.image_data),
                        new { source = sources[i], name = actual.m_Name, pathID = actual.pathID,
                            width = actual.m_Width, height = actual.m_Height, format = actual.m_TextureFormat.ToString(),
                            colorSpace = actual.m_ColorSpace, expectedColorSpace = expected.m_ColorSpace,
                            originalTexture = previousImages[i] == null ? null : previousImages[i].m_Name,
                            originalColorSpace = previousImages[i] == null ? (int?)null : previousImages[i].m_ColorSpace });
                }
                // Build only the expected material records in the read-only baseline
                // parser; reference actual saved IDs without cross-cabinet linkage.
                Apply(originalMaterials, images, true);
                foreach (string name in FaceUsers.Concat(new[] { Special }))
                    check("material_exact_patch." + name, originalMaterials[name].pathID == actualMaterials[name].pathID
                        && Bytes(originalMaterials[name]).SequenceEqual(Bytes(actualMaterials[name])),
                        new { pathID = actualMaterials[name].pathID, expectedOnly = "specified texture slots; all other fields preserved" });
                foreach (string property in Aux)
                    check("special_full_environment." + property,
                        EnvBytes(Slot(actualMaterials[FaceUsers[0]], property)).SequenceEqual(EnvBytes(Slot(actualMaterials[Special], property))),
                        new { source = FaceUsers[0], target = Special, property = property });
                details["materials"] = MaterialReport(actualMaterials);
                details["image_comparison"] = "Saved native DXT5 payload matches an independent SB3 import of each PNG; DXT5 quantizes colors, so this is not lossless pixel equality to the PNG";
            }
            catch (Exception error)
            {
                check("audit_completed", false, new { type = error.GetType().FullName, message = error.Message, exception = error.ToString() });
            }
            bool passed = checks.Count > 0 && checks.Values.All(value => value);
            string status = passed ? "PASS_HEAD_TEXTURES_V001" : "FAIL_HEAD_TEXTURES_V001";
            Write(reportPath, new { status = status, source = parser.FilePath, baseline = baseline.FilePath,
                checks = checks, details = details, failed = checks.Where(pair => !pair.Value).Select(pair => pair.Key).ToArray() });
            if (!passed) throw new InvalidDataException(status);
            Report.ReportLog(status + " " + reportPath);
        }
    }
}
