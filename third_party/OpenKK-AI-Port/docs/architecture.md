# OpenKK-AI-Port Architecture (Legacy V1)

## 1. Design Philosophy

OpenKK-AI-Port (Legacy V1) implements a **human-in-the-loop, contract-gated** porting pipeline for Koikatsu (KK):

1. **Immutable Source & Stage Separation**: Each phase (`P0 -> P1 -> P2 -> P3 -> P3.5/P4/P5 -> Zipmod`, and `H01 -> H17`) consumes explicit inputs and writes versioned outputs. No stage silently overwrites upstream accepted artifacts.
2. **Explicit Visual Acceptance Gates**: Automated checks (JSON schemas, SHA-256 checksums, null-weight detection, bindpose verification) prevent structural regressions, while **human visual inspection** (layer-color multi-angle renders for P1/P3; 115-expression 4-grid boards for H02; Maker runtime screenshots for P5/H17) remains the final appearance authority.
3. **File-Queue IPC with Identity Guards**: Neither the Python MCP server nor Blender invokes UI clicks or memory injection. Instead, `KKChara.BepInEx` and `KKMEWearableController` poll atomic JSON request queues under `<KK_GAME_ROOT>/UserData/KKChara/`, checking `characterInstanceId`, `cameraInstanceId`, `inventoryId`, `selectionDigest`, and file `sha256` before every write.

---

## 2. Clothing & Body Pipeline (P0–P5)

```text
Source 3D Model (MMD/PMX/FBX)
  │
  ▼ [P0] tools/p0-kklive-blender-addon + mcp/kkchara-bepinex-bridge
  │      Native KK body slider solve + ABMX residual + Authority snapshot
  │
  ▼ [P1–P3] Blender Human-in-the-Loop + docs/clothing-p0-p5/
  │         • Static clip sculpting & 3 editable review files (layer colors)
  │         • Rig cleanup & native dynamic bone preservation
  │         • Layered weight transfer, stress-pose audit & heel pose handoff
  │         • Optional legacy half-off (半脱) semantic trimming (normal/half)
  │
  ▼ [P3.5–P5] tools/clothing-sb3-packer/
  │           • P3 FBX export & runtime candidate validation
  │           • SB3UGS template-cloning & Unity 5.6 KMT prefab bridge
  │           • Zipmod authoring & MainTex LUT + ME appearance replay
  │
  ▼ [Runtime QA] mcp/kk-maker-me-mcp/
                 • Maker camera/pose/clothes-state (normal/half/off) capture
                 • ME material/texture/color fine-tuning & card persistence
```

---

## 3. Headmod Pipeline (H01–H17)

```text
Source Character Head
  │
  ▼ [H01–H02] tools/headmod-blender-helpers/ + docs/headmod-h01-h17/
  │           • Clean head extraction preserving native morphs & UVs
  │           • 115-expression Shape Key construction (workbook ABI v004)
  │           • 4-grid (front/profile standard vs target) visual acceptance
  │
  ▼ [H03–H13] Manual XYZ Axis Scaling & Splice
  │           • Independent X/Y/Z axis scaling, manual eye/mouth alignment
  │           • Intact stock lower-neck retention & smooth neck splice
  │           • 4-UV bind, material part split, pupil fitting & color bake
  │
  ▼ [H14–H17] tools/headmod-sb3-packer/
  │           • Head FBX export -> Head SB3 V002 assembly & binding/texture patch
  │           • Dedicated Headmod Zipmod Controller V002 packaging
  │           • KKLive geometry calibration, ME shading polish & card delivery
```

---

## 4. MCP & BepInEx Runtime Bridge

- **`mcp/kk-maker-me-mcp/kkchara_maker_me_mcp.py`**: Stdio JSON-RPC 2.0 MCP server exposing 12 native KK Maker tools (`maker_status`, `maker_camera_get`, `maker_camera_set`, `maker_capture`, `maker_load_card`, `maker_save_card`, `maker_coordinate`, `maker_clothes_state`, `maker_pose_list`, `maker_pose_get`, `maker_pose_set`, `maker_zipmod_reload`) and 18 MaterialEditor / anatomy tools (`me_*`).
- **`mcp/kkchara-bepinex-bridge/`**: Unity 5.6 (`net35`) BepInEx plugins (`KKChara.BepInEx` and `KKChara.LiveMakerControl`) servicing the `<KK_GAME_ROOT>/UserData/KKChara/live/maker` queue and P0 Blender live bridge.
- **`mcp/kk-me-texture-transfer/`**: `KKMEWearableController` (`net35`) servicing `<KK_GAME_ROOT>/UserData/KKChara/me-wearable-controller-v001` for guarded MaterialEditor inspection, texture staging/export, shader/color/float edits, undo, and native body/skin updates.
