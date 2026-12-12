# Legacy V1 Builders & Tool Index (`docs/BUILDERS.md`)

All executable tools, scripts, and C# plugin sources in **OpenKK-AI-Port** are organized cleanly under `tools/` and `mcp/`. Paths below are relative to the repository root (`OPENKK_ROOT`).

---

## 1. Body Fitting & Live Blender Bridge (P0)

| Component | Path | Purpose |
| --- | --- | --- |
| KKLive Blender Add-on | `tools/p0-kklive-blender-addon/` | Native KK body slider solver, ABMX residual calculator, live Maker bridge (`addon.py`, `core.py`, `native_body_snapshot.py`). |
| Accepted ME Restore Core | `tools/p0-kklive-blender-addon/accepted_me_restore.py` | Shared ME replay/restore helper consumed by MainTex post-stage scripts. |

---

## 2. Clothing & Accessory SB3 Packer (P3.5–P5 & Zipmod)

| Component | Path | Purpose |
| --- | --- | --- |
| Fast Pipeline R048 | `tools/clothing-sb3-packer/fast_pipeline_r048/` | Main clothing/accessory orchestrator (`kkchara_p3_to_zipmod_fast_v001.py`), `normal`/`half` state handling, SB3 plugin sources (`sb3_plugin/*.cs`), schemas, and tests. |
| Unity 5.6 Editor Scripts | `tools/clothing-sb3-packer/unity-editor-scripts/` | Original C# Unity 5.6 Editor scripts (`KKCharaFastUnityBatchV001.cs`, `KKCharaQuaternionRoundtripR044.cs`, `KKCharaSb3P4UnityPrefabBridgeV008.cs`, `KKCharaUnityP5ComponentsBuilderV002.cs`, `KKCharaZipmodThumbnailBuilderV001.cs`) for drop-in use inside a user's KMT Unity 5.6.2f1 workspace. |
| P3 FBX Exporters | `tools/clothing-sb3-packer/deps/KKCharaP3FbxExporterV004/`<br>`tools/clothing-sb3-packer/deps/KKCharaP3FbxExporterV001/` | Blender-to-FBX clothing/accessory exporters and contract validators. |
| P3.5 Runtime Candidates | `tools/clothing-sb3-packer/deps/KKCharaP35RuntimeCandidateV001/`..`V003/`<br>`tools/clothing-sb3-packer/deps/KKCharaP35LocalAccessoryCandidateV001/` | Technical receipt generators and local-root accessory candidate exporters. |
| P4/P5 SB3 & Material Builders | `tools/clothing-sb3-packer/deps/KKCharaTutorialClothingBuilderV010/`<br>`tools/clothing-sb3-packer/deps/KKCharaAccessoryRuntimeV014/`<br>`tools/clothing-sb3-packer/deps/KKCharaExactMaterialClosureV003R006/`<br>`tools/clothing-sb3-packer/deps/KKCharaTutorialTemplateCloneV002/`<br>`tools/clothing-sb3-packer/deps/KKCharaTutorialP42LifecycleV002/` | SB3 template-cloning, runtime-parent rebasing, lifecycle component wiring, and exact material closure plugins/scripts. |
| MainTex Replay & Null-Weight Repair | `tools/clothing-sb3-packer/deps/KKCharaMainTextureReplayV001/`<br>`tools/clothing-sb3-packer/deps/KKCharaP3NullWeightRepairV001/` | Post-stage LUT MainTex conversion + ME replay and runtime null-weight repair. |
| Zipmod Authoring | `tools/clothing-sb3-packer/deps/KKCharaZipmodAuthoringV001/` | `.zipmod` manifest, CSV list generation, and deployment helper. |

---

## 3. Headmod Blender Helpers & SB3 Packer (H01–H17)

| Component | Path | Purpose |
| --- | --- | --- |
| Headmod Blender Helpers | `tools/headmod-blender-helpers/` | Sep-2026 `H04-ALGORITHMS.md`..`H13-ALGORITHMS.md`, canonical 115-expression ABI JSON (`assets/kk-head-expression-workbook-authority-v004.json`), and H01–H13 Blender audit/build helper scripts. |
| Head FBX Exporter | `tools/headmod-sb3-packer/KKCharaHeadFbxExporterV001/` | Standard head FBX export script & wrappers. |
| Head SB3 Builders | `tools/headmod-sb3-packer/KKCharaHeadSb3BuilderV001/`<br>`tools/headmod-sb3-packer/KKCharaHeadSb3BuilderV002/` | Head SB3 assembly, normals, calibration, ME material restore, and formal card delivery (`head_builder.py`, `head_deploy.py`, `card_cover.py`). |
| Head SB3 Bindings & Textures | `tools/headmod-sb3-packer/KKCharaHeadSb3BindingsV001/`<br>`tools/headmod-sb3-packer/KKCharaHeadSb3TexturesV001/` | SB3 C# plugins for head binding/material/texture patching. |
| Headmod Zipmod Controllers | `tools/headmod-sb3-packer/KKCharaHeadmodZipmodControllerV001/`<br>`tools/headmod-sb3-packer/KKCharaHeadmodZipmodControllerV002/` | Dedicated headmod `.zipmod` packaging and deployment controllers. |
| Head Texture Prep | `tools/headmod-sb3-packer/prepare_head_textures.py` | Head texture preparation utility. |

---

## 4. Maker / MaterialEditor MCP & BepInEx Bridges

| Component | Path | Purpose |
| --- | --- | --- |
| KK Maker & ME MCP Server | `mcp/kk-maker-me-mcp/` | Stdio MCP server (`kkchara_maker_me_mcp.py`), Python client library (`src/kkchara/`), and unit test suite (`test_kkchara_maker_me_mcp.py`). |
| KKChara BepInEx Bridge | `mcp/kkchara-bepinex-bridge/` | `KKChara.BepInEx` and `KKChara.LiveMakerControl` C# plugin sources for Koikatsu (KK). |
| ME Texture Transfer Bridge | `mcp/kk-me-texture-transfer/` | `KKMEWearableController` C# plugin source and Python `transfer.py` helper. |

---

## 5. Skills & Process Documentation

- Clothing Skill: `skills/kk-clothing-port-legacy/SKILL.md`
- Headmod Skill: `skills/kk-headmod-port-legacy/SKILL.md`
- Clothing P0–P5 Docs (including legacy half-off trimming): `docs/clothing-p0-p5/`
- Headmod H01–H17 Docs: `docs/headmod-h01-h17/`
