---
name: kk-clothing-port-legacy
description: Orchestrate Legacy V1 source-model-to-Koikatu (KK) clothing & body ports, including P0 KKLive body solving, P1-P3 human-in-the-loop fitting/rigging/layered-weight repair with layer-color visual gates, legacy half-off (半脱) cloth semantic trimming, SB3/Unity 5.6 packaging, MainTex LUT/ME replay, and Maker/ME MCP verification.
whenToUse: "Audit and execute Legacy V1 Koikatu (KK) clothing/body ports, P0-P5 gates, half-off cloth trimming, and ME appearance replay."
metadata:
  display_name: "Koikatu Clothing Port Pipeline (Legacy V1)"
  default_prompt: "Use the kk-clothing-port-legacy skill to initialize, audit, resume, repair, or hand off a reproducible Legacy V1 model-to-Koikatu clothing/body port with exact P0-P5 authority and document routing."
  codex_default_prompt: "Use $kk-clothing-port-legacy to initialize, audit, resume, repair, or hand off a reproducible Legacy V1 model-to-Koikatu clothing/body port with exact P0-P5 authority and document routing."
---

# Koikatu Clothing Port Pipeline (Legacy V1)

文档与技能根目录为本仓库根目录（`<OPENKK_ROOT>`），构建脚本与插件源码位于 `../../tools/` 与 `../../mcp/`。请从 [README](../../README.md) 与 [构建器索引](../../docs/BUILDERS.md) 查找当前工具与路径配置（`kkport.config.json`）。

## 首先阅读：KKLive 后台操作与 Mod 目录

阅读 [后台摄像机、取景截图、原生存卡和读卡说明](../../docs/headmod-h01-h17/Headmod_KKLive_后台摄像机截图与人物卡读写_V001.md)。进入 Maker 后通过 `mcp/kk-maker-me-mcp/` 提供的 MCP 工具或 `python -m kkchara.maker_control` 在后台操作；不要通过鼠标拖动、前台窗口或点击 UI 完成这些动作。ME 材质与贴图传输使用 `../../mcp/kk-me-texture-transfer/`（离线文件队列控制器）。后台操作需要游戏运行；纯文档维护不启动游戏。

极速构建器与头模构建器的最终部署统一到 `<KK_GAME_ROOT>/mods/<author_tag>/`（`<author_tag>` 在 `kkport.config.json` 中配置，默认 `openkk`），可按角色建子目录。构建暂存在本轮输出目录，发布时才写入 mods。

头模只走 [当前头模制作流程](../kk-headmod-port-legacy/SKILL.md)，使用 `../../tools/headmod-sb3-packer/` 与 `../../tools/headmod-blender-helpers/`。

正式人物卡通过 `runtime-card` 构建器的 `delivery` 配置交付，文件名为 `<角色名称>_v<迭代号>.png`，默认 `iteration: "next"`，同步保存至 `<KK_GAME_ROOT>/UserData/chara/female/<author_tag>/` 与 `<KK_GAME_ROOT>/mods/<author_tag>/<角色名称>/`。命名与封面规则见 [人物卡交付说明](../../docs/headmod-h01-h17/Headmod_人物卡学生证封面与默认水印_V001.md)。

## Purpose

Clothing and accessory packaging uses `../../tools/clothing-sb3-packer/fast_pipeline_r048/` and its sibling stage packages under `../../tools/clothing-sb3-packer/deps/`.

For missing Maker slots despite valid SB3 structure, or accessories rotated after deployment, read [builder input and runtime gates](references/builder-input-runtime-gates.md). The fast candidate route must resolve MainData against the actual prefab container and preserve complete FBX bone ancestry independently of neutral mesh hosts. Do not infer a universal ±90° export/card correction from the symptom.

Route a character port through the smallest valid dependency slice. Accepted sources, receipts, builders, donors, cards, packages, and deployed files are immutable. New work always uses a new path/version.

## Mode router — decide before reading project documents

Documentation-only maintenance of an already accepted material case reads the relevant material references and case receipts; it does not trigger P0–P5 tool qualification or another game run unless the requested change alters that implementation or authority.

Default to **PARAMETER_ONLY_PROJECT_EXECUTION** when the user does not explicitly request a tool/contract/route change, authority migration, diagnosis of a hard builder failure, or final strict acceptance, and an accepted input/orchestrator or successful base receipt exists.

In this default mode:

1. Read only the current job/config, the exact changed-slot inputs, and any base receipt named by that job.
2. Invoke `../../tools/clothing-sb3-packer/fast_pipeline_r048/kkchara_p3_to_zipmod_fast_v001.py` and consume its machine result.
3. Do **not** repeat hashes, geometry, normals, UV, weights, bindposes, fresh-import, fresh-open, SB3 structure, or tool-release audits already owned by the accepted receipt and orchestrator.

Use **FULL_CONTRACT_REVIEW** when at least one trigger is true:

- the user requests a general builder, plugin, schema, route, contract, or manifest change;
- an accepted receipt is missing, invalid, or cannot represent the requested inputs;
- a legal parameter set produces a demonstrated hard builder/runtime blocker;
- stage authority is being established or migrated;
- the user requests the final strict acceptance, release, or handoff audit.

For full review, read:

1. [references/pipeline-sop.md](references/pipeline-sop.md)
2. [references/project-schema.md](references/project-schema.md)
3. For clothing: [references/clothing-p0-p5-reproduction.md](references/clothing-p0-p5-reproduction.md) and [docs/BUILDERS.md](../../docs/BUILDERS.md)
4. For accessories: [references/accessory-fbx-and-sb3-gates.md](references/accessory-fbx-and-sb3-gates.md)

## P0 最优素体计算入口

**必须使用 KKLive 插件求解，不得由项目脚本自行求解。** 新建/重算 P0 时同时执行 [KKLive 插件唯一求解入口与项目脚本边界补充 V001](../../docs/clothing-p0-p5/P0_KKLive插件唯一求解入口与项目脚本边界补充_V001.md)：项目脚本仅准备输入、调用现有插件和记录/导出输出；禁止自行实现或复制拟合算法、生成替代 ABMX 结果或伪造插件报告。插件失败不得自写求解器兜底，须保留实际联合入口及插件原始两阶段报告证据。

P0 体型计算统一采用 **KKLive 最优素体求解（原生身体参数）＋ABMX 残差计算**，按 [P0 V005](../../docs/clothing-p0-p5/P0_专属人物卡最优素体导出与Authority门禁_V005.md) 第 2.1 节调用 `../../tools/p0-kklive-blender-addon/` 中的 `bpy.ops.kkchara.solve_send_recapture()`。完成原生求解、实机基线回捕、ABMX 残差计算及最终发送/回捕，再执行新卡保存/重载和完整素体导出验证。单次原生拟合仅为中间候选。

求解前确认源身体与 Maker 的共同 T-Pose，并消费 [P1 V006](../../docs/clothing-p0-p5/P1_雕刻修模与静态穿模处理经验_V006.md) 第 9.8 节的高跟/平脚判断与比较脚姿准备。胸部保持游戏原生形态；计算成功仍须完成 Authority 与源模型/实机双重视觉对照。视觉否决记录 `P0_VISUAL_REJECTED`，停止 P1，纠正输入后调用同一联合入口重算。

## Clothing P1 / P2 / P3 & Legacy Half-Off (`半脱`) Entries

1. **P1 静态修模与高跟判断**：按 [P1 V006](../../docs/clothing-p0-p5/P1_雕刻修模与静态穿模处理经验_V006.md) 执行静态穿模处理。在 P1 鞋类导入阶段应用第 9.8 节高跟判断：抬高内脚床、带姿源脚、脚部形变/Shape Key 或 Stiletto/ABMX 补偿均触发 [高跟鞋应用姿态与权重交接补充 V003](../../docs/clothing-p0-p5/P3_高跟鞋应用姿态与权重交接补充_V003.md)。平外底不是排除理由。
2. **P2 骨架清理与原生动骨保留**：按 [P2 V002](../../docs/clothing-p0-p5/P2_接骨骨架清理与原生动骨保留规则_V002.md) 与 [P2/P4 最优素体贴合与原生绑定空间交接补充 V001](../../docs/clothing-p0-p5/P2_P4_最优素体贴合与原生绑定空间交接补充_V001.md) 整理骨架并保留原生动骨层级。固定项目输入以适配已发布构建器，不要为了迁就单一项目骨架去破坏构建器自检契约。
3. **P3 分层权重修复与多视角验收**：按 [P3 V009](../../docs/clothing-p0-p5/P3_衣物分层权重修复与极限多视角验收_V009.md) 完成语义分层权重、合法原生修正骨、接触锚定刚性饰件、袖缝与衬里权重匹配，以及双侧 60°/75°/90° 极限弯曲姿态的前/后/左/右多视角验收。裙摆/柔性悬挂物须按 V009 声明动态意图与逐链交接；动骨后台调参边界见 [KKLive 动骨后台控制与发布边界 V001](../../docs/clothing-p0-p5/KKLive_动骨后台控制与发布边界_V001.md)。
4. **Legacy 半脱（`半脱` / `half`）衣物语义裁剪与导出前验收**：需要支持恋活半脱态（`normal` / `half` 双状态）的服装，按 [P3 半脱衣物语义裁剪与导出前验收 V001](../../docs/clothing-p0-p5/P3_半脱衣物语义裁剪与导出前验收_V001.md) 执行半脱态语义裁剪、裸露区域与切口检查、共享单骨架校验及导出前视觉验收，并交由 `../../tools/clothing-sb3-packer/fast_pipeline_r048/` 打包为同一 Maker 条目下的 `normal` + `half` 状态。
5. **身体 UV 遮罩与配饰动骨**：服装槽位驱动的局部身体遮罩见 [ME 服装槽位驱动身体 UV 遮罩 V001](../../docs/clothing-p0-p5/ME_服装槽位驱动身体UV遮罩与局部穿模处理_V001.md)；配饰无植骨动骨策略见 [通用配饰 P5 动骨接入与无植骨策略修订 V001](../../docs/clothing-p0-p5/通用配饰_P5动骨接入与无植骨策略修订_V001.md)。

## P1/P3 editable review and optional final long-hair stage

For P1 fitting and P3 weight calculations/checks, use [three editable review files and mandatory layer colors](../../docs/clothing-p0-p5/P1_P3_三份可编辑验收文件与分色校验补充_V001.md) together with [P1 V006](../../docs/clothing-p0-p5/P1_雕刻修模与静态穿模处理经验_V006.md) and [P3 V009](../../docs/clothing-p0-p5/P3_衣物分层权重修复与极限多视角验收_V009.md). Deliver the original T-pose separated clothing baseline once at P1 and reuse it later, plus two current optimal-body clothing-only editable files: original materials and actual layer-color rendering. Exclude head, hair, head accessories, and earrings from the fitted clothing pair. All P1/P3 visual checks during calculation use layer colors; original-material appearance checks remain an additional requirement.

Only when requested for long hair after clothing and head completion, use [optional final long-hair refinement](../../docs/clothing-p0-p5/P3_末端可选长发权重优化与头模联合检查_V001.md). Bring the final head/hair into the final P3 frame, preserve the accessory's own rig, test head/body/clothing contacts, and return the verified weights to the accessory source.

## Fast-builder material post-stage & runtime checks

- **MainTex LUT & ME Replay**: Read [references/maintex-me-post-stage.md](references/maintex-me-post-stage.md) and [极速构建器后置材质颜色转换与 ME 回放 V002](../../docs/clothing-p0-p5/极速构建器_后置材质颜色转换与ME回放_V002.md). Configure `profile.postMaterial` and `appearanceProfile`; use `--materials-only` for material-only iterations without repeating geometry/Unity/SB3 packaging.
- **Local Color & Reference Card Tuning**: Read [references/kklive-me-local-color-tuning.md](references/kklive-me-local-color-tuning.md) and [KKLive ME 局部校色与参考卡材质试调 V001](../../docs/clothing-p0-p5/KKLive_ME局部校色与参考卡材质试调_V001.md).
- **Runtime Null-Weight Repair**: For runtime-only stretching/drooping or missing bone bindings, read [references/runtime-skin-null-weight.md](references/runtime-skin-null-weight.md) and [极速构建器运行时空骨权重检查与 P3 受限修复 V001](../../docs/clothing-p0-p5/极速构建器_运行时空骨权重检查与P3受限修复_V001.md).
- **Optional MMD-Style Skin / Metal MatCap**: See [可选 MMD 风格肌肤 ME 与后处理调节 V001](../../docs/headmod-h01-h17/Headmod_可选MMD风格肌肤ME与后处理调节_V001.md) and [ME 金属反光与 MatCap 调节 V001](../../docs/headmod-h01-h17/Headmod_ME金属反光与MatCap调节_V001.md).

## Incremental dependency slicing

- Rebuild only the lowest changed dependency and its downstream slice.
- A change limited to one slot such as `top` rebuilds that slot through its required P3.5/P4/Bridge/P5 stages; unchanged slots are reused only from a SHA-pinned successful base receipt/package.
- The job must name changed slots explicitly. Never infer them from timestamps.
- Failed, partial, manually edited, unpinned, or mixed-mode outputs are never reusable.

## Non-negotiable boundaries

- Never scale, Apply Scale to, resave, or overwrite the frozen source. Existing centimetre-source routes keep their sole FBX-output `0.01` conversion. Metre `ao_hair/121` technical candidates use the explicit unit/placement entry in [references/accessory-fbx-and-sb3-gates.md](references/accessory-fbx-and-sb3-gates.md); never apply the centimetre conversion to them again.
- Donors provide schema and lifecycle examples, not target bones, weights, bindposes, names, PathIDs, components, or material identity.
- Normal/half-off states share the declared single runtime rig and one Maker entry.
- Ordinary/hair local-root accessories remain self-contained and follow the active axis/runtime-parent authority; only clothes-like accessories may use implanted body-root semantics.
- Exit code `0`, file existence, a `PASS_` substring, or an SB3 preview alone is not acceptance. Require the orchestrator's exact terminal and serialized-reference closure.
- Any fatal/unclassified warning, missing reference, wrong root/palette/bindpose, donor contamination, or output collision stops downstream work.
- Packaging, deployment, card binding, Sideloader resolution, runtime proof, and visual acceptance remain separate states.

## 新制人物卡默认姿势与背景

新制正式人物卡默认使用**站姿 1＋纯白背景**。通过 `maker_save_card`（或 `kkchara.maker_control.call(game_root, "save-card", {"path": 新PNG路径})`）先生成当前外观的新照片，再走 `runtime-card` 封面与版本交付；技术备份显式使用 `portrait="preserve"`。规则与例外见 [制卡默认工序](../../docs/headmod-h01-h17/Headmod_人物卡学生证封面与默认水印_V001.md)。
