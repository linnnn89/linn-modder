# Third-Party Notices & Licensing

## Project License: GPL-3.0

**OpenKK-AI-Port** is released under the **GNU General Public License v3.0 (GPL-3.0)** (see [LICENSE](LICENSE)).

### Rationale for GPL-3.0

1. **Blender Python (`bpy`) integration**: The Blender add-on (`tools/p0-kklive-blender-addon/`) and Blender Python helper scripts (`tools/headmod-blender-helpers/`, `tools/clothing-sb3-packer/`) directly import and execute against Blender's GPL-3.0 Python API (`bpy`).
2. **`KK_MaterialEditor` integration**: The C# BepInEx bridge (`mcp/kkchara-bepinex-bridge/`) and wearable ME controller (`mcp/kk-me-texture-transfer/`) reference `KK_MaterialEditor` APIs, which are licensed under GPL-3.0.
3. Releasing the entire repository under GPL-3.0 ensures unambiguous copyleft license compatibility across the Python/Blender scripts and C#/BepInEx components.

---

## Upstream Tools, Plugins & Tutorials (Not Bundled)

**No third-party binaries, compiled DLLs, executables, Unity asset bundles, LUTs, or copyrighted tutorial assets are distributed in this repository.** Users obtain the following dependencies directly from their upstream sources:

| Upstream Project / Author | Upstream Source | License / Terms | Relationship to OpenKK-AI-Port |
| --- | --- | --- | --- |
| **coolcoffee** (Tutorials) | Pixiv ID `15435629` ([Profile](https://www.pixiv.net/users/15435629), [Clothing 21-ep](https://www.pixiv.net/artworks/102008813), [Headmod 7-ep](https://www.pixiv.net/artworks/113208684)) | Free sharing, non-commercial; do not re-upload videos | Methodological inspiration for clothing template-cloning, UV/rigging conventions, and headmod workflow. No videos or original files are redistributed. |
| **Eleanor** (Written Headmod Guide) | Pixiv ID `45994978` ([Profile](https://www.pixiv.net/users/45994978)) | Community tutorial (`KK Head mod教程 v0.2.3`) | Reference for headmod morphs, eye/mouth structure, and material conventions. Original document is not redistributed. |
| **SB3Utility / SB3UGS** | https://github.com/enimaroah/SB3Utility | No explicit OSS license | Invoked externally by user-configured `SB3UGS_DIR`. **Zero SB3Utility source, binaries, or decompiled code are included.** |
| **KoikatsuModdingTools (KMT)** | https://github.com/IllusionMods/KoikatsuModdingTools | MIT | Used inside user-supplied Unity 5.6.2f1 workspace for AssetBundle/prefab tooling. |
| **KK_MaterialEditor** | https://github.com/IllusionMods/KK_Plugins | GPL-3.0 | Referenced at compile/runtime by `KKChara.BepInEx` and `KKMEWearableController`. |
| **BepInEx (v5.x)** | https://github.com/BepInEx/BepInEx | LGPL-2.1 | Plugin loader runtime for Koikatsu (KK). |
| **KKAPI (IllusionModdingAPI)** | https://github.com/IllusionMods/IllusionModdingAPI | LGPL-3.0 | Maker API hooks referenced by `KKChara.BepInEx` and `KKMEWearableController`. |
| **KKABMX** | https://github.com/ManlyMarco/KKABMX | LGPL-3.0 | Bone modifier runtime referenced for P0 ABMX residual fitting and ME anatomy sync. |
| **BepisPlugins / Sideloader** | https://github.com/IllusionMods/BepisPlugins | LGPL-3.0 | `.zipmod` loading and community hot-reload API. |
| **ModBoneImplantor** | https://github.com/IllusionMods/ModBoneImplantor | MIT | Referenced as external Unity/runtime bone-implantation component; no source or DLL is bundled. |
| **KK_DynamicBoneEditor** | IllusionMods community ecosystem | Community / OSS | Referenced in P5 dynamic bone documentation (`KKLive_动骨后台控制与发布边界_V001.md`). |
| **Blender (4.x / 5.x)** | https://www.blender.org | GPL-3.0 | External 3D modeling and scripting host. |
| **Unity 5.6.2f1** | Unity Technologies | Proprietary (free personal / archive installer) | External AssetBundle compiler matching Koikatsu's Unity 5.6 engine ABI. |

---

## No Game Assets Included

All references to Koikatsu (KK) game paths, internal bone names (`cf_j_*`, `cf_n_*`, `cf_s_*`), shader names, mesh names (`o_body_a`, `cf_O_face`), and AssetBundle names (`oo_base.unity3d`, `bo_head_00.unity3d`, etc.) exist solely for interoperability with a legally owned local installation of Koikatsu. No proprietary game files or assets are included in this repository.
