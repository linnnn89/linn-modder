# KK Maker & MaterialEditor MCP Server (`mcp/kk-maker-me-mcp`)

Stdio JSON-RPC 2.0 MCP server bridging AI coding agents (Codex, Claude Code, Antigravity, etc.) to a live **Koikatsu (KK)** Character Maker session via local file queues serviced by `mcp/kkchara-bepinex-bridge/` (`KKChara.BepInEx`) and `mcp/kk-me-texture-transfer/` (`KKMEWearableController`).

## Exposed Tools (30 total)

- **KK Maker Control (12)**: `maker_status`, `maker_camera_get`, `maker_camera_set`, `maker_capture`, `maker_load_card`, `maker_save_card`, `maker_coordinate`, `maker_clothes_state`, `maker_pose_list`, `maker_pose_get`, `maker_pose_set`, `maker_zipmod_reload`
- **MaterialEditor & Body/Skin Control (18)**: `me_inventory`, `me_resolve`, `me_set_color`, `me_set_float`, `me_set_keyword`, `me_set_render_queue`, `me_set_renderer`, `me_set_shader`, `me_set_texture`, `me_set_texture_st`, `me_export_texture`, `me_reset_property`, `me_reset_renderer`, `me_revert_last`, `me_anatomy_get`, `me_anatomy_set`, `me_body_render_get`, `me_body_render_set`

## Running Tests

```powershell
python -m unittest discover -s mcp/kk-maker-me-mcp -p "test_*.py" -v
```
