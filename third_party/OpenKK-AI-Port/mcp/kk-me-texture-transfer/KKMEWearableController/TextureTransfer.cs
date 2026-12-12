using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using UnityEngine;
using Object = UnityEngine.Object;

namespace KKMEWearableController;

public sealed partial class Plugin
{
    [Serializable]
    public sealed class TextureExportState
    {
        public string schema = "kkme.texture-export.v1";
        public string inventoryId;
        public string characterId;
        public string objectType;
        public int coordinateIndex;
        public int slot;
        public string materialId;
        public string materialName;
        public string propertyName;
        public string textureColorSpace;
        public string projectColorSpace;
        public string directory;
        public string manifestPath;
        public bool materialChanged = false;
        public bool cardSaved = false;
        public TextureExportBinding[] bindings;
    }

    [Serializable]
    public sealed class TextureExportBinding
    {
        public string rendererId;
        public string rendererPath;
        public string region;
        public int materialSlot;
        public string sourceTextureName;
        public string sourceTextureType;
        public int sourceTextureInstanceId;
        public int width;
        public int height;
        public string offset;
        public string scale;
        public string path;
        public string sha256;
    }

    private TextureExportState ExportTexture(RuntimeModel model, RuntimeCommand command, SelectionState selection)
    {
        if (string.IsNullOrEmpty(command.characterId) || string.IsNullOrEmpty(command.materialId)
            || selection.targetCount != 1 || selection.targetIds[0] != command.materialId)
            throw new InvalidOperationException("export-texture requires an exact characterId, materialId and one resolved material.");
        if (command.textureColorSpace != "srgb" && command.textureColorSpace != "linear")
            throw new InvalidOperationException("export-texture requires textureColorSpace=srgb for color or linear for data textures.");
        MaterialTarget target = model.Materials.Single(item => item.Id == command.materialId);
        string property = "_" + command.propertyName;
        var bindings = target.Bindings.ToArray();
        // Validate every binding before producing files. A grouped ME key can have different textures.
        foreach (var binding in bindings)
        {
            Texture source = binding.Material.GetTexture(property);
            if (source == null || (!(source is Texture2D) && !(source is RenderTexture)))
                throw new InvalidOperationException("Texture is null or is not Texture2D/RenderTexture at " + binding.RendererTarget.Path);
            var renderTexture = source as RenderTexture;
            if (renderTexture != null && renderTexture.dimension != UnityEngine.Rendering.TextureDimension.Tex2D)
                throw new InvalidOperationException("Only two-dimensional runtime textures can be exported.");
            if (source.width <= 0 || source.height <= 0 || source.width > 8192 || source.height > 8192
                || (long)source.width * source.height > 16777216L)
                throw new InvalidOperationException("Texture exceeds the 16 megapixel PNG readback limit.");
        }
        string directory = Path.Combine(Path.Combine(_root, "texture_exports"), command.commandId);
        if (Directory.Exists(directory) || File.Exists(directory))
            throw new InvalidOperationException("Texture export directory already exists: " + directory);
        Directory.CreateDirectory(directory);
        var result = new TextureExportState {
            inventoryId = model.InventoryId, characterId = target.Wearable.Character.Id,
            objectType = target.Wearable.ObjectTypeName, coordinateIndex = CoordinateIndexForObject(target.Wearable),
            slot = target.Wearable.Slot, materialId = target.Id, materialName = target.Name,
            propertyName = command.propertyName, textureColorSpace = command.textureColorSpace,
            projectColorSpace = QualitySettings.activeColorSpace.ToString(), directory = directory,
            manifestPath = Path.Combine(directory, "manifest.json")
        };
        var outputs = new Dictionary<int, TextureExportBinding>();
        var records = new List<TextureExportBinding>();
        foreach (var binding in bindings)
        {
            Texture source = binding.Material.GetTexture(property);
            int id = source.GetInstanceID();
            TextureExportBinding exported;
            if (!outputs.TryGetValue(id, out exported))
            {
                string path = Path.Combine(directory, "texture-" + outputs.Count.ToString("D3") + ".png");
                byte[] png = ReadRuntimePng(source, command.textureColorSpace == "linear");
                using (var file = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                    file.Write(png, 0, png.Length);
                exported = new TextureExportBinding { path = path, sha256 = Sha256Bytes(png) };
                outputs.Add(id, exported);
            }
            Vector2 offset = binding.Material.GetTextureOffset(property);
            Vector2 scale = binding.Material.GetTextureScale(property);
            records.Add(new TextureExportBinding {
                rendererId = binding.RendererTarget.Id, rendererPath = binding.RendererTarget.Path,
                region = binding.RendererTarget.Region, materialSlot = binding.MaterialSlot,
                sourceTextureName = source.name, sourceTextureType = source.GetType().Name,
                sourceTextureInstanceId = id, width = source.width, height = source.height,
                offset = offset.x.ToString("R", System.Globalization.CultureInfo.InvariantCulture) + "," + offset.y.ToString("R", System.Globalization.CultureInfo.InvariantCulture),
                scale = scale.x.ToString("R", System.Globalization.CultureInfo.InvariantCulture) + "," + scale.y.ToString("R", System.Globalization.CultureInfo.InvariantCulture),
                path = exported.path, sha256 = exported.sha256
            });
        }
        result.bindings = records.ToArray();
        using (var file = new FileStream(result.manifestPath, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        {
            byte[] json = new UTF8Encoding(false).GetBytes(ResponseJson.Serialize(result));
            file.Write(json, 0, json.Length);
        }
        return result;
    }

    private static byte[] ReadRuntimePng(Texture source, bool linear)
    {
        RenderTexture previous = RenderTexture.active;
        bool previousSrgbWrite = GL.sRGBWrite;
        RenderTexture temporary = null;
        Texture2D readable = null;
        try
        {
            temporary = RenderTexture.GetTemporary(source.width, source.height, 0, RenderTextureFormat.ARGB32,
                linear ? RenderTextureReadWrite.Linear : RenderTextureReadWrite.sRGB);
            GL.sRGBWrite = !linear && QualitySettings.activeColorSpace == ColorSpace.Linear;
            Graphics.Blit(source, temporary);
            RenderTexture.active = temporary;
            readable = new Texture2D(source.width, source.height, TextureFormat.RGBA32, false, linear);
            readable.ReadPixels(new Rect(0, 0, source.width, source.height), 0, 0, false);
            readable.Apply(false, false);
            return readable.EncodeToPNG();
        }
        finally
        {
            RenderTexture.active = previous;
            GL.sRGBWrite = previousSrgbWrite;
            if (readable != null) Object.Destroy(readable);
            if (temporary != null) RenderTexture.ReleaseTemporary(temporary);
        }
    }
}
