# Quick Start Guide / 快速上手指南

This guide walks through configuring **OpenKK-AI-Port**, compiling the Koikatsu (KK) BepInEx bridge plugins, and connecting the MCP server and Agent Skills to Codex, Claude Code, Antigravity, or any MCP-capable coding agent.

---

## Step 1: Configure Local Paths

Copy `kkport.config.example.json` to `kkport.config.json` (git-ignored):

```powershell
Copy-Item kkport.config.example.json kkport.config.json
```

Edit `kkport.config.json` with your local paths (or set the corresponding environment variables `OPENKK_ROOT`, `KK_GAME_ROOT`, `SB3UGS_DIR`, `UNITY56_EXE`, `BLENDER_EXE`, `OPENKK_AUTHOR_TAG`):

```json
{
  "openkkRoot": ".",
  "authorTag": "openkk",
  "kkGameRoot": "C:/Games/Koikatsu",
  "blenderExe": "C:/Program Files/Blender Foundation/Blender 4.2/blender.exe",
  "sb3ugsDir": "C:/Tools/SB3UGS",
  "unity56Exe": "C:/Program Files/Unity562f1/Editor/Unity.exe",
  "unity56ProjectDir": "C:/Tools/KMT_Unity56_Project",
  "assets": {
    "kkBaseBodyFbx": "C:/KKAssets/KK_body_female.fbx",
    "stockHeadBundle": "C:/KKAssets/bo_head_00.unity3d",
    "psToKkLutCube": "C:/KKAssets/PS_to_KK_Color.cube"
  }
}
```

Run the environment checker:

```powershell
python scripts/check_env.py --config kkport.config.json
```

---

## Step 2: Install Python Dependencies

```powershell
python -m pip install numpy pillow jsonschema
```

Run the MCP self-test (uses temporary queues; does not require the game to be running):

```powershell
python -m unittest discover -s mcp/kk-maker-me-mcp -p "test_*.py" -v
```

---

## Step 3: Build & Install the KK BepInEx Plugins

Ensure you have the `.NET SDK` installed and `KK_GAME_ROOT` points to your Koikatsu installation containing `BepInEx\core\BepInEx.dll`, `KKAPI.dll`, `KKABMX.dll`, and `KK_MaterialEditor.dll`.

### 3.1 Build `KKChara.BepInEx` (Maker Bridge + P0 Live Fitter)

```powershell
dotnet build mcp/kkchara-bepinex-bridge/KKChara.BepInEx/KKChara.BepInEx.csproj -c Release -p:KKGameDir="C:\Games\Koikatsu"
```

Copy the resulting `KKChara.BepInEx.dll` into `<KK_GAME_ROOT>\BepInEx\plugins\KKChara\`.

### 3.2 Build `KKMEWearableController` (MaterialEditor Bridge)

```powershell
dotnet build mcp/kk-me-texture-transfer/KKMEWearableController.csproj -c Release -p:KKGameDir="C:\Games\Koikatsu"
```

Copy the resulting `KKMEWearableController.dll` into `<KK_GAME_ROOT>\BepInEx\plugins\KKChara\`.

### 3.3 Install the P0 KKLive Blender Add-on

Zip or symlink `tools/p0-kklive-blender-addon/` into Blender's add-ons folder as `kkchara_live`, enable it in Blender Preferences, and set the live queue directory to `<KK_GAME_ROOT>\UserData\KKChara\live`.

---

## Step 4: Compile SB3UGS Helper Plugins & Install Unity 5.6 Editor Scripts

1. **Clothing & Headmod SB3 plugins**: Run the `.ps1` build scripts inside `tools/clothing-sb3-packer/fast_pipeline_r048/` and `tools/headmod-sb3-packer/` with `-Sb3Dir "$env:SB3UGS_DIR"` to compile the C# SB3Utility plugins against your local `SB3UGS` DLLs.
2. **Unity 5.6 Editor scripts**: Copy the `.cs` files in `tools/clothing-sb3-packer/unity-editor-scripts/` into your KMT Unity 5.6.2f1 workspace following `tools/clothing-sb3-packer/unity-editor-scripts/README.md`.

---

## Step 5: Connect the MCP Server to Your AI Agent

Register `mcp/kk-maker-me-mcp/kkchara_maker_me_mcp.py` as a stdio MCP server in your agent configuration:

```json
{
  "mcpServers": {
    "openkk-maker-me": {
      "command": "python",
      "args": ["-u", "<OPENKK_ROOT>/mcp/kk-maker-me-mcp/kkchara_maker_me_mcp.py"],
      "env": {
        "KK_GAME_ROOT": "C:/Games/Koikatsu"
      }
    }
  }
}
```

### Installing Agent Skills

Copy or symlink the two skill directories into your agent's skills directory (for example `.codex/skills/`, `.claude/skills/`, or Antigravity skills):

- `skills/kk-clothing-port-legacy/` — Clothing P0–P5, layer-color gates, legacy half-off (`半脱`) semantic trimming, and SB3 packaging
- `skills/kk-headmod-port-legacy/` — Headmod H01–H17, 115-expression 4-grid acceptance, manual XYZ alignment, neck splice, and Head SB3 V002 packaging

---

## Step 6: Start Porting

1. Launch Koikatsu (`Koikatu.exe`) and enter Character Maker (Female).
2. Verify MCP connectivity by calling `maker_status` and `me_inventory`.
3. Follow `skills/kk-clothing-port-legacy/SKILL.md` for clothing/body ports or `skills/kk-headmod-port-legacy/SKILL.md` for headmods.
