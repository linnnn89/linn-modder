# External Assets & Prerequisites Checklist

**OpenKK-AI-Port** intentionally bundles **zero** third-party binaries, game bundles, donor `.zipmod` templates, LUTs, or private models. Before running the porting pipeline, prepare the following external prerequisites locally and configure their paths in `kkport.config.json` (copied from `kkport.config.example.json`).

---

## 1. Core Software

- [ ] **Python 3.10+** (with `numpy`, `Pillow`, `jsonschema`; optional `scipy` for P0/headmod helpers)
- [ ] **Blender 4.x or 5.x** (recommended: Blender 4.2+ / 5.x with `mmd_tools` if importing PMX models)
- [ ] **.NET SDK** (for building `net35` BepInEx C# plugins under `mcp/kkchara-bepinex-bridge/` and `mcp/kk-me-texture-transfer/`)
- [ ] **SB3UGS (SB3UtilityGUI / SB3UtilityScript) v21.0.3** (or compatible Unity 5.6 build from upstream `enimaroah/SB3Utility`)
- [ ] **Unity 5.6.2f1** (exact engine version required for Koikatsu `.unity3d` AssetBundles) + **KoikatsuModdingTools (KMT)** project workspace
- [ ] **Koikatsu (KK)** legal local installation (`Koikatu.exe`)

## 2. Koikatsu Community Plugins (Installed in `<KK_GAME_ROOT>\BepInEx\`)

- [ ] **BepInEx 5.x** (`BepInEx\core\BepInEx.dll`, `0Harmony.dll`)
- [ ] **KKAPI** (`IllusionModdingAPI`)
- [ ] **BepisPlugins / KK_Sideloader** (community build supporting background `ReloadZipmods` if using hot-reload)
- [ ] **KKABMX** (required for P0 ABMX residual fitting and body scaling)
- [ ] **KK_MaterialEditor** (required for ME texture/color/shader replay and `KKMEWearableController`)
- [ ] **KK_DynamicBoneEditor** (optional, required for P5 dynamic bone tuning)
- [ ] **ModBoneImplantor** (required in Unity 5.6 workspace & game runtime for clothing bone implantation)
- [ ] **KK_Stiletto / Heels** (optional, required when porting high-heeled footwear via `P3_高跟鞋应用姿态与权重交接补充_V003.md`)

## 3. User-Supplied Reference & Template Files (Extract / Acquire Locally)

Configure these locations in `kkport.config.json` or per-job JSON manifests:

- [ ] **KK Base Female Body FBX** (`KK body female.fbx` — exported from your own KK game data or community modding template; used as P0/P1 reference body)
- [ ] **Stock Game / Donor Unity3D Bundles** (extracted from your own KK installation under `abdata/` or user-chosen community donor `.zipmod`s):
  - `oo_base.unity3d` / clothing category donor `.unity3d` bundles
  - `bo_head_00.unity3d` (stock head donor for H03–H17 headmod splicing & SB3 template cloning)
  - `kk_shaders.unity3d` & `ramp.unity3d` (for Unity 5.6 KMT shader/material building)
- [ ] **Color Conversion LUT (`PS_to_KK_Color.cube` or equivalent)** (optional, for MainTex Photoshop-to-Koikatsu color space conversion described in `docs/clothing-p0-p5/极速构建器_后置材质颜色转换与ME回放_V002.md`)
- [ ] **Headmod Expression Reference Workbook & Reference Blend** (optional reference for H02 115-expression 4-grid comparison; the canonical 115-key ABI JSON is included at `tools/headmod-blender-helpers/assets/kk-head-expression-workbook-authority-v004.json`)
- [ ] **Unity 5.6 Editor Helper Drop-in**: Copy the C# scripts from `tools/clothing-sb3-packer/unity-editor-scripts/` into your local KMT Unity 5.6 project's `Assets/FastPipeline/Editor/` (and `Assets/Editor/` for the thumbnail builder). See `tools/clothing-sb3-packer/unity-editor-scripts/README.md`.

## 4. Environment Check

After placing the prerequisites and editing `kkport.config.json`, run:

```bash
python scripts/check_env.py --config kkport.config.json
```
