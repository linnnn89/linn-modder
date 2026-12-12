---
name: linn-modder
description: >-
  用于已有离线游戏的 MOD 制作、修改与排错。当用户要找游戏/MOD/Steam 创意工坊目录、判断游戏能否改、安装或修复模组、更新兼容或忠实移植旧 MOD、换角色头像/立绘/皮肤/纹理/音效、制作二次元内容、改 HUD/菜单/布局/字体/汉化、调整配置/数据/脚本/存档数值、分析或解包回封资源、查找模组工具与教程、验证或打包发布 MOD 时使用；即使请求没有写出“MOD”也适用。根据游戏与版本选择路线，按需读取子文件夹，并联网查证工具和格式。
  Use for offline game modding, Steam Workshop paths, asset swaps, UI/localization, save edits, mod troubleshooting and packaging.
  Koikatsu (KK) clothing/headmod ports and background Maker/MaterialEditor control; 恋活服装、头模与后台操作。
  ゲームMOD制作・導入、不具合修正、立ち絵差し替え、UI改造、日本語化。
---

# Linn Modder

Owned offline games: back up saves/config; edit workspace copies. Read one topic
and current reference; reuse loaded routes. Log evidence/unknowns in `MODLOG.md`:
prepared files, format checks and in-game verification are separate outcomes.

| Task / 任务 | Read |
|---|---|
| Whole mod; port/update an existing mod / 制作与旧 MOD 迁移 | [Workflow](mod-any-game/GUIDE.md) |
| Locate game/Workshop, install/debug mods / 目录与排错 | [Recon](game-recon/GUIDE.md) |
| Unknown tools/formats or version changes / 联网查证 | [Research](mod-research/GUIDE.md) |
| HUD, menus, fonts, localization / 界面汉化 | [UI](ui-mod/GUIDE.md) |
| TKEditor; config, scripts, saves, textures/audio, unpack/repack / 文件修改 | [Files](file-mod/GUIDE.md) |
| CK3 design/scripts/saves/portraits/compatibility; anime characters/factions / CK3 与二次元策略 | [Strategy](anime-strategy-mod/GUIDE.md) |
| Koikatsu clothing/headmod port; KK Maker/ME / 恋活服装、头模与后台 | [Koikatsu](koikatsu-port/GUIDE.md) |
| Portraits, transparency, PSD/Live2D, sprites/3D / 素材 | [Assets](asset-pipeline/GUIDE.md) |
| Unknown binaries, internals, round trips / 逆向 | [Reverse](reverse-engineering/GUIDE.md) |
| Explicit fal generation | [fal](fal-assets/GUIDE.md) |
| Capture/input / 游戏操作 | [Automation](game-automation/GUIDE.md) |
| Cross-game mechanics / 玩法融合 | [Mashups](mashup-mods/GUIDE.md) |
| Trailer/video | [Video](showcase-video/GUIDE.md) |
| Package/release | [Publish](publish-mod/GUIDE.md) |
| Reuse/contribute findings | [Knowledge](share-field-notes/GUIDE.md) |

Research unfamiliar tools/formats and version changes first. Distribute mod files only.

## Runtime design and verification

- Prefer native rules, then lifecycle callbacks and bounded sets; poll only for
  demonstrated coverage gaps. Preserve gameplay and the scope of each effect.
- Give each state change one owner. Deduplicate requests before side effects,
  apply only changed state, and make completion/cancellation safe to repeat.
- Trace frequency × fan-out × nested work. Retire obsolete repairs within the
  requested compatibility scope; retain necessary recovery.
- Verify changed files and direct callers using an explicit manifest. Do not
  repeatedly scan/hash the whole project during delivery; preserve required save
  protection. Script counts are not measured game speed.

For CK3 maintenance and activities, read the [focused guide](anime-strategy-mod/references/ck3-runtime-performance.md).

Resolve links from this file's directory. MCP `um://guide` and `um://workflow` return
this entry; `manual_read` uses collection `skills` and path `linn-modder/<topic>/GUIDE.md`.
Tools, knowledge and installation: [interfaces](references/tools.md).
