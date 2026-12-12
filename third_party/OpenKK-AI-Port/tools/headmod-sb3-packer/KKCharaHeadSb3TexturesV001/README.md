# Head SB3 material patch V001

This tool updates texture slots in a copy of the accepted H15 bundle. It does not rebuild meshes.

```powershell
.\run_material_patch.ps1 -Manifest E:\work\material-manifest.json -Plan
.\run_material_patch.ps1 -Manifest E:\work\material-manifest.json
```

Manifest fields (all paths absolute):

```json
{
  "schema": "kkchara.head.material-patch.v1",
  "sourceBundle": "E:/work/input.unity3d",
  "outputDirectory": "E:/work/H16-new-output",
  "outputBundleName": "Exusiai_Head_H16_review.unity3d",
  "faceTexture": "E:/work/face.png",
  "specialTexture": "E:/work/special.png",
  "detailMaskTexture": "E:/work/dm.png"
}
```

Optional `sb3Root` overrides the installed KoikatsuModdingTools SB3 directory. The output directory must not already exist. The runner compiles this independent plugin, saves beneath the new `abdata` output directory, then starts a fresh SB3 process to compare against the original bundle. V001/V002 head builders are not rebuilt or edited.

The patch clears the face material's `_overtex*` image pointers; binds face PNG to `_MainTex` on face, upper eyeliner, sclera and eyebrows; binds special PNG to special `_MainTex`; and shares dm PNG on face/special `_DetailMask`. Special receives the complete face `_NormalMask`, `_Texture2`, `_Texture3` and `_liquidmask` texture environments, including their scale and offset. Other material fields remain unchanged.

`reopened-audit.json` must report `PASS_HEAD_TEXTURES_V001`. It checks original Mesh/SMR/Transform/GameObject/MeshCollider and unrelated Material records byte-for-byte, checks edited materials against only the requested slot changes, and compares all three saved image payloads with an independent native SB3 import of the supplied PNGs. The accepted face and DM textures are DXT5, which is preserved; DXT5 compression quantizes PNG colors, so this check does not claim lossless pixel equality to PNG. Face/special inherit the original face Gamma (1) color-space field, while DM inherits the original DM Linear (0) field; fresh reopen checks both metadata and format. The collision reference is inspected and kept, not calculated by adding one.

Confirmed accepted H15 hit IDs: renderer `9179734476688544548`, Mesh `9179734476688544549`, collider `6833580833580293917`, collider Mesh pointer `9179734476688544549`. The existing renderer-to-Mesh numeric difference happens to be one and already satisfies the requirement.

Plugin APIs:

- `InspectHeadTexturesV001(parser, reportPath)` — read-only material/hit report.
- `PatchHeadTexturesV001(parser, manifestPath, reportPath)` — in-memory slot patch; caller saves separately.
- `AuditHeadTexturesV001(parser, baseline, manifestPath, reportPath)` — reopened comparison; no save.

The existing `KKCharaHeadSb3BuilderV001/KKCharaHeadSb3V001.dll` supplies accepted loading/saving behavior. `inspect_baseline.sb3.txt` is a read-only probe of the accepted H15; its resulting `baseline-inspection.json` records actual slots, texture scale/offset, and collision IDs.
