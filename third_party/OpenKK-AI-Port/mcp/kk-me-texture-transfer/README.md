# KKLive ME texture transfer 0.8.4

Version 0.8.4 enumerates the renderer's shared materials for inventory and when resolving the actual bindings for undo. This preserves the native body material association used by clothing masks.

The built DLL goes in the existing `BepInEx/plugins/KKMEWearableControllerV001/KKMEWearableController.dll` location. Deploy it with Koikatu and CharaStudio closed, replacing the prior version in that location.

This is a derivative of the 0.8.2 unified controller. It keeps the same plugin GUID, directory, native Maker/ABMX actions, ME import actions and undo behavior. Install it in place of the old DLL, never alongside it.

New `export-texture` reads a selected runtime texture through Unity and writes PNG files plus binding metadata. It supports the existing Character (body/head), Clothing, Accessory and Hair targets. It works with non-readable Texture2D and two-dimensional RenderTexture, including the composed KK body MainTex. It does not change a material or save a card. A shared ME material key may have several texture instances: each distinct texture is exported once and every renderer/material-slot binding points to its own output.

Import continues to use the existing `set-texture` action. The client stages the file, sends its SHA-256 and validates the ME override and unchanged UV scale/offset. It does not reimplement the MaterialEditor loader, infer UV compatibility, or automatically save a card. Restoring the source texture is separate from restoring all material parameters.

## CLI

Use the project Python runtime. Every command requires a new output directory. `--region body` protects this example from matching a shared head/body material.

```powershell
python mcp/kk-me-texture-transfer/transfer.py export --character chaF_001 --object-type Character --slot 0 --material cf_m_body --region body --property MainTex --color-space srgb --output <WORK_DIR>/body-export-v001

python mcp/kk-me-texture-transfer/transfer.py import --character chaF_001 --object-type Character --slot 0 --material cf_m_body --region body --property MainTex --texture <WORK_DIR>/body-tuned-v001.png --output <WORK_DIR>/body-import-v001
```

Use `srgb` for a color texture and `linear` for a verified data texture. The setting controls GPU readback, not a color-styling LUT. Runtime KK-ready color exports must not receive the PS-to-KK LUT again. Linear/data PNG exports are readback artifacts; import color-space handling still follows the existing ME loader and must be checked for that shader/property before using them as a data-map replacement.

## Wire protocol

1. `inventory` supplies the exact character/material IDs and inventory ID.
2. `resolve` with `plannedAction: export-texture`, exact IDs and `propertyName` returns the selection digest.
3. `export-texture` supplies those IDs, `expectedInventoryId`, `expectedSelectionDigest`, `expectedTargetCount: 1`, and `textureColorSpace: srgb|linear`.
4. The response `textureExport` contains `directory`, `manifestPath`, dimensions, source texture type/instance, renderer bindings, PNG paths/SHA-256 and UV scale/offset.

Outputs are created in `UserData/KKChara/me-wearable-controller-v001/texture_exports/<commandId>/`. Existing directories are never overwritten. The interface requires exactly one resolved ME material; it rejects null textures, non-texture properties, unsupported dimensions and textures over 16 megapixels. GPU render-target and sRGB-write state are restored and temporary textures released even if readback fails. An incomplete export directory has no completed manifest and must not be treated as a successful export.

ME import still requires a PNG/JPEG under `texture_staging`, a matching file hash, a fresh inventory/selection digest and target count. Character ME uses coordinate 0. Clothing/accessory coordinates follow the active coordinate. Never copy a source-model body texture onto KK body UV directly: derive from the KK body export and use the source texture as the color/material reference.

## Validation status

Compilation: .NET 3.5 / installed game assemblies, zero warnings and errors. Runtime 0.8.3+ qualification verified body RenderTexture export/import/re-export with zero pixel difference, identical alpha, unchanged ST, and clean undo restoration.
