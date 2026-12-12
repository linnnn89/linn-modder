# 运行时桥（Maker / MaterialEditor）

上游用本地文件队列把 MCP 请求交给 BepInEx 插件执行，仓库不附带任何 DLL，需要按本机路径自行编译。所有路径相对 `third_party/OpenKK-AI-Port/`。

## 编译与安装

1. `dotnet build mcp/kkchara-bepinex-bridge/KKChara.BepInEx/KKChara.BepInEx.csproj -c Release -p:KKGameDir="<KK_GAME_ROOT>"`
2. 将 `KKChara.BepInEx.dll` 放入 `<KK_GAME_ROOT>/BepInEx/plugins/KKChara/`。
3. `dotnet build mcp/kk-me-texture-transfer/KKMEWearableController.csproj -c Release -p:KKGameDir="<KK_GAME_ROOT>"`，同一目录放 `KKMEWearableController.dll`。
4. KKLive Blender 插件：把 `tools/p0-kklive-blender-addon/` 打包或链接为 `kkchara_live`，在 Blender 偏好里启用，实时队列指向 `<KK_GAME_ROOT>/UserData/KKChara/live`。
5. SB3UGS 插件：用 `tools/clothing-sb3-packer/fast_pipeline_r048/` 与 `tools/headmod-sb3-packer/` 下的 `.ps1`，带 `-Sb3Dir "<SB3UGS_DIR>"` 编译。
6. Unity 5.6 脚本：把 `tools/clothing-sb3-packer/unity-editor-scripts/` 复制进 KMT 工程的 `Assets/FastPipeline/Editor/`。

## 注册 MCP

仓库根 `.mcp.json` 已带一个默认关闭的 `kk-maker-me` 条目，把 `args` 里的相对路径改成本机实际路径后启用；也可手动注册：

```json
{
  "mcpServers": {
    "kk-maker-me": {
      "command": "python",
      "args": ["-u", "<OPENKK_ROOT>/mcp/kk-maker-me-mcp/kkchara_maker_me_mcp.py"],
      "env": { "KK_GAME_ROOT": "<KK_GAME_ROOT>" }
    }
  }
}
```

自检不需要游戏：`python -m unittest discover -s mcp/kk-maker-me-mcp -p "test_*.py" -v`。

## 工具面

- Maker 12 个：`maker_status`、`maker_camera_get/set`、`maker_capture`、`maker_load_card`、`maker_save_card`、`maker_coordinate`、`maker_clothes_state`、`maker_pose_list/get/set`、`maker_zipmod_reload`。
- MaterialEditor 18 个：`me_inventory`、`me_resolve`、`me_set_*`、`me_export_texture`、`me_reset_*`、`me_revert_last`、`me_anatomy_get/set`、`me_body_render_get/set`。

先 `maker_status` 与 `me_inventory`，确认实例身份和队列后再改状态。

## 约束

- 后台操作需要游戏运行并已进入 Maker；不要用鼠标拖拽、前台窗口或点击 UI 完成取景、截图和读卡。
- 桥接带 SHA-256 与实例身份门禁；不要手改队列文件、绕过门禁或伪造回执。
- `maker_zipmod_reload` 依赖社区版 Sideloader 的后台 `ReloadZipmods`；热重载后仍需重新读卡验证外观。
- ME 修改是单变量、可回放的；`me_revert_last` 与重新读卡是不同层次的恢复手段，交付前以读卡结果为准。
