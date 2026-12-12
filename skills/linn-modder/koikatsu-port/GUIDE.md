# 恋活 (Koikatsu / KK) 服装与头模移植

上游工具链 OpenKK-AI-Port（Legacy V1）以原样快照放在 `third_party/OpenKK-AI-Port/`。本主题负责路由、边界和验证口径；阶段细节以上游 SKILL 与流程文档为准。

## 什么时候用

- 把 MMD/PMX/FBX 源模型移植为恋活服装、配饰或身体，含 `normal` / 半脱 `half` 双状态。
- 制作 115 表情头模：纯净头部提取、分轴对齐、接颈、四套 UV、瞳孔烘焙、Head SB3 V002 与 `.zipmod`。
- 后台驱动 KK Maker（相机、截图、姿态、服装状态、读/存卡、热重载）或 MaterialEditor（材质、贴图、肤色、ABMX）。
- 只维护文档或核对流程时，不启动游戏，也不调用桥接。

不适用于其他 Illusion 作品、非 Unity 5.6 管线，以及分发游戏原版资源、第三方私模或绕过正版校验的请求。

## 输入

- 合法本地 Koikatsu 安装与 BepInEx 5；`KKAPI`、`KKABMX`、`KK_MaterialEditor`，按需 `KK_DynamicBoneEditor`、`ModBoneImplantor`、`KK_Stiletto`。
- Blender 4.x/5.x、.NET SDK、SB3UGS v21.0.3、Unity 5.6.2f1 + KMT 工程。
- 自备参考素体 FBX、原版或捐赠 `.unity3d`、LUT 等；仓库不附带二进制、游戏资源或私模，清单见 `third_party/OpenKK-AI-Port/ASSETS_CHECKLIST.md`。
- `kkport.config.json`：由 `kkport.config.example.json` 复制，填写 `kkGameRoot`、`blenderExe`、`sb3ugsDir`、`unity56Exe`、`authorTag` 与素材路径，禁止提交。

## 工作流

1. 核对快照：`python scripts/sync_openkk_vendor.py --check`。缺失或需升级时运行 `python scripts/sync_openkk_vendor.py`，按固定提交下载、SHA-256 校验并整体替换。
2. 配置后运行 `python third_party/OpenKK-AI-Port/scripts/check_env.py --config kkport.config.json`，再按需编译 BepInEx 插件与 SB3UGS 插件，安装 KKLive Blender 插件。
3. 选路线并读上游入口：
   - 服装/身体：`third_party/OpenKK-AI-Port/skills/kk-clothing-port-legacy/SKILL.md`，按 P0→P5 推进。
   - 头模：`third_party/OpenKK-AI-Port/skills/kk-headmod-port-legacy/SKILL.md`，按 H01→H17 推进；可与服装线并行，最终汇合到同一张卡。
   - 阶段正文、工具与门禁对照见[阶段表](references/stage-map.md)。
4. 需要后台操作时按[运行时桥](references/runtime-bridge.md)注册 MCP；先调用 `maker_status` 与 `me_inventory` 验证连通。
5. 在 `MODLOG.md` 记录准备好的文件、格式校验和游戏内验证三个独立状态。PASS 失败关闭且合取：退出码 0、`PASS_` 日志或生成文件都不等于验收。
6. 交付：`.zipmod` 部署到 `<KK_GAME_ROOT>/mods/<author_tag>/`；人物卡按 `<角色名称>_v<迭代号>.png` 命名并存到 `UserData/chara/female/<author_tag>/`。

## 边界

- 不缩放、不 Apply Scale、不重存或覆盖冻结的源模型；P3.5 独占一次 `0.01` 单位边界。
- 源模型、教程、捐赠模板、已验收基线和人物卡都是只读输入。项目运行失败不授权改写通用构建器或另起临时包装/一次性插件。
- 同一失败出现两次、authority 混用、捐赠污染、零权重或超过四权重、未加权顶点、SB3 尖刺/塌陷、验收证据被覆盖时停止，回到负责该缺陷的阶段。
- 上游为 GPL-3.0，作为独立目录聚合分发，不改变本仓库 MIT 许可；使用他人模型须遵守原作者二次分发与非商用条款，禁止批量倒卖。见 `third_party/OpenKK-AI-Port/LICENSE` 与 `THIRD_PARTY_NOTICES.md`。
- 官方总览：`third_party/OpenKK-AI-Port/README.md`、`QUICKSTART.md`、`docs/BUILDERS.md`。
