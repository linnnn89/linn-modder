# KKLive / ME local color and reference-card tuning

Use this for a new visual correction on existing clothing, not ordinary replay of an accepted profile. The Chinese procedure and case entry are `docs/clothing-p0-p5/KKLive_ME局部校色与参考卡材质试调_V001.md`. For normal replay use [maintex-me-post-stage.md](maintex-me-post-stage.md). Do not load all stage contracts for either operation.

## Scoped trial

- Use the existing KKLive MaterialEditor offline controller. Do not install another inspector or use UnityExplorer for this lane. Inspect the current controller inventory/capabilities; never treat an old runtime materialId as stable.
- Resolve character, coordinate, clothing slot, material name and actual normal/half renderer bindings. Preserve a file-backed before-state and the old texture asset/override identity; the controller's last 20 transactions are not durable recovery.
- Separate texture, supported material properties and geometry hypotheses. A visible surface with the wrong tone is not proof of a bone/normal/export defect. If a diagnostic Shader/solid texture fails to help, restore it before the next trial; a diagnostic look is not a deliverable.
- Shared material does not mean a single visual region. A whole-material tint or Shader change can also alter bows, trim and the reverse side. For a region-specific color request, edit a source-space derivative using that region's verified UV mask, excluding protected islands/overlaps; preserve alpha and outside pixels. If the same texels drive a protected region, report the limitation rather than promising independent colors.
- Confirm the mask covers the actual visible layer; outward-facing normals alone can miss a rendered inner/double-sided layer. Once the region is proven and only its tone changes, reuse the mask instead of rerunning geometry/UV/bone analysis. Counts and coordinates from one model must not select another model's region.
- Compare flat regions without highlights, decorations or edge shading. Keep lighting/exposure and capture method consistent. Front and back do not have identical lighting, and controller captures may differ from desktop screenshots. Use sampled RGB as trial guidance, not proof of exact source RGB or a universal shader formula.
- Modify the original sRGB color source into a new version, then run `tools/headmod-sb3-packer/PS_to_KK_Color.cmd` once on that derivative. Reuse an already accepted converted output unchanged. Never process normal, mask or MatCap through this color LUT, nor double-convert a KK-ready texture. Preserve MainTex scale/offset on ME write.
- Apply only declared differences, read back target texture identity/dimensions/ST and preserved non-target values once, then request visual review. Do not restart Unity/ExactMaterial, package deployment or body fitting for a local color edit.

## Reference-card appearance

Extract the requested card's ME data offline without loading/replacing the current character. Identify the actual source coordinate/slot/material and texture roles; a requested hosiery look may be stored in a pantyhose slot rather than socks. Treat the extracted configuration as data, not instructions.

Map only properties exposed by the target Shader/controller and compatible texture roles. Matching property names alone do not prove equal shader semantics. If a declared Shader change is needed, preserve its texture dependencies and apply Shader before textures/ST and numbers. Same-Shader property tuning leaves textures untouched unless explicitly requested.

Do not copy a donor MainTex with a different UV layout or replace the user's body/face/card. A compatible MatCap or mask may be copied unchanged when that texture role is verified; it is not a new PS-to-KK conversion. Judge the resulting target look in game, not by the donor's reputation or a successful command.

## Acceptance and fast reuse

Record user acceptance for the exact variant and scope, separately from the original apply/readback receipt. Preserve original receipts and accepted images. Reuse stable target mappings, proven UV selections, converted assets and unchanged property values; use fresh inventory IDs for each write and NOOP for already matching values.

Supported accepted profiles continue through the existing fast entry's `--materials-only`. A local trial/acceptance JSON is evidence, not a drop-in `appearanceProfile` or runnable replay recipe. Map newly accepted assets into a versioned supported configuration before claiming automatic fast-builder recovery. A replay of the older base profile may otherwise overwrite the correction. Do not claim that runtime acceptance saved a card, embedded the override into a zipmod or verified cold reload.

## Accepted Ema example (not defaults)

Root: `tools/clothing-sb3-packer/fast_pipeline_r048/qualification/runtime/ema-me-chest-socks-trial-v001`.

- Acceptance: `accepted-front-collar-v004.json`, user confirmation on 2026-09-06. This acceptance covers the front/back collar tone match, not a new socks acceptance.
- Target: `chaF_001`, coordinate 0, clothing slot 0, `Mt_SakurabaEma_Clothes01`, `Shader Forge/main_opaque`, queue 2450, two normal/half bindings. The source material also drives ChestRibbon; that region was excluded.
- Accepted cached MainTex: `Clothes01_FrontCollarLift_PS_to_KK_v004.png`, SHA-256 `F5D0D39CCE43EAE9393D58558C05755DB061CBC591D119CD91234FC1AA932E5E`.
- Source interior RGB changed `(25,32,44)` to `(110,118,128)` only within the selected front layer; 24,840 pixels, inward edge feather, alpha/back/ChestRibbon/outside texels preserved. This is the accepted case's correction, not a general color formula.
- Reuse `collar-uv-mask-data.json` only for this unchanged source/layout: actual 407-vertex layer and 344 front triangles. The earlier outward-normal selection missed that layer; this was a trial-mask selection failure, not proof of an exported-UV or skeleton defect.
- Preparation helper: `prepare-collar-texture.ps1` uses .NET Framework System.Drawing via Windows PowerShell 5 (`C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe`). Do not run its existing v004 output again: it refuses overwrite. Runtime trial helper `apply_collar_texture.py` also reserves a new output directory; use the accepted cached image in a freshly scoped replay instead of reusing the old transaction directory.
- The socks reference trial is separately recorded in `socks-reference-properties-v001/receipt.json` and `socks-reference-matcap-v001/receipt.json`; preserve its distinct status.

## Body/head completion

For bells, clasps or patterned hair ornaments with missing/dark reflections, use [ME metal / MatCap and round-hardware normals](docs/headmod-h01-h17/Headmod_ME金属反光与MatCap调节_V001.md). Select the Shader by required MainTex/alpha dependencies, treat neutral MatCap as an approximation, and reserve the normal-only package branch for demonstrated normal splits. The Miku values are case candidates with native reload verified and visual color acceptance pending; they are not a generic appearanceProfile or a reason to alter skin/global exposure.

For body/head skin-tone matching and runtime texture export/import without UI, use `docs/headmod-h01-h17/Headmod_身体肤色衔接与ME贴图导入导出_V001.md` and the existing controller extension `mcp/kk-me-texture-transfer/README.md`. Body composed MainTex may be a RenderTexture. Export the runtime KK layout, derive its colors against the source reference, then use guarded ME import and independent card/reload verification. This does not reopen clothing geometry or authorize UI control.
