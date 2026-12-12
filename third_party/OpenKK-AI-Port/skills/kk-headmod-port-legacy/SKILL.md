---
name: kk-headmod-port-legacy
description: Build and validate Legacy V1 video-standard Koikatu (KK) headmods (H01-H17), including 115-expression Shape Keys with 4-grid visual acceptance, independent XYZ manual eye/mouth alignment, intact stock lower-neck splice, 4-UV binding, Head SB3 V002 packaging, companion hair/accessories, and KKLive/ME restoration.
whenToUse: "头模、115表情形态键、手动分轴眼嘴对齐、接颈、头发与头饰制作与验收；不用于纯衣服移植。"
metadata:
  display_name: "Koikatu Headmod Standard (Legacy V1)"
  parent_skill: "kk-clothing-port-legacy"
---

# Koikatu 头模制作流程（Legacy V1）

本技能位于 `skills/kk-headmod-port-legacy/`；阶段辅助脚本与 115 表情 ABI 资源位于 `../../tools/headmod-blender-helpers/`；FBX、Head SB3 与头模 Zipmod 打包工具位于 `../../tools/headmod-sb3-packer/`，索引见 [统一构建器索引](../../docs/BUILDERS.md)。

## 首先阅读：KKLive 后台操作

阅读 [后台摄像机、取景截图、原生人物卡保存与加载说明](../../docs/headmod-h01-h17/Headmod_KKLive_后台摄像机截图与人物卡读写_V001.md)。

游戏进入 Koikatsu (KK) Maker 后，取景、截图和人物卡读写统一使用 `../../mcp/kk-maker-me-mcp/`（或 `python -m kkchara.maker_control`），不再通过鼠标拖动、切换前台窗口或点击 UI 操作。ME 贴图导出/导入使用 `../../mcp/kk-me-texture-transfer/`（`KKMEWearableController`）。后台操作需要游戏运行；纯文档整理不启动游戏。

## 当前制作入口

教程正文与后台操作说明位于 `../../docs/headmod-h01-h17/`。先定位当前角色的最新已验收输入，按当前阶段读对应正文，不把历史案例的倍率、毫米数或位移量当作通用默认参数。

**各工序只负责当前改动和明确固定条件。** 已验收工序沿用结果，不在后续每一步默认重做表情图集或要求再次验收。修改器固化、拓扑变化所需的数据保全检查，不等于重新进行 H02 外观验收；发现具体异常或实际改动此前外形时，才检查受影响部分。四宫格视觉对比适用于形态键制作与修订验收，不扩展为所有工序的重复门槛。

### H03 独立分轴对齐与下巴约束

**H03 对齐与比例调整要求：目标模型的 X、Y、Z 三个轴必须分别独立设置和调整缩放；调整某一轴时，其余两轴的缩放值保持不变，无需调整的轴保留当前值。保持完整脸型和原下巴，使眼部与嘴部对齐官方模型，并使目标下巴低于官方下巴（世界 Z：目标下巴 Z < 官方下巴 Z）。** 分别记录各轴倍率、整体平移/姿态和实际下巴高差。

H03 验收通过后，接颈沿用已验收的目标比例、整体姿态和眼嘴位置，保持官方颈根衔接圆圈与原生下颈保留区固定，完成颈部平滑过渡并保留完整下巴形态。只切割文件仅作施工备份，不代替完整接颈结果。

| 工序 | 当前正文 |
| --- | --- |
| 总流程及验收边界 | [流程索引](../../docs/headmod-h01-h17/Headmod_00_通用流程索引与验收边界_V001.md) |
| H01 纯净头部提取 | [头部提取](../../docs/headmod-h01-h17/Headmod_01_纯净头部提取方法_V001.md) / [参考](references/h01-source-head-extraction.md) |
| H02 115 表情形态键及验收 | [形态键制作 V002](../../docs/headmod-h01-h17/Headmod_02_形态键制作与批量验收方法_V002.md) / [构建](references/h02-shapekey-construction.md) / [四宫格验收](references/h02-all-shapekey-visual-acceptance.md) |
| H03–H07 分轴对齐、接颈、层级、四 UV、权重与合并 | [合并工作](../../docs/headmod-h01-h17/Headmod_合并工作_V001.md) / [H03 对齐参考](references/h03-stock-template-alignment.md) |
| H08–H17 眼部拆分、材质、瞳孔烘焙、FBX/SB3 与绑定 | [材质处理工作](../../docs/headmod-h01-h17/Headmod_材质处理工作_V001.md) |
| 独立头发、光环、耳环等配套 | [头发与头饰](../../docs/headmod-h01-h17/Headmod_头发与头部饰品补全_V001.md) |
| 专用头型/配饰 CSV、包身份及部署 | [Zipmod 打包与部署](../../docs/headmod-h01-h17/Headmod_Zipmod打包与部署_V001.md) |
| 头部尺寸、配套相对变换与颈肩距离校准 | [运行时几何校准](../../docs/headmod-h01-h17/Headmod_运行时几何还原与构建器校准_V001.md) |
| ME、头发透明、表情法线与阴影修复 | [ME 和表情着色](../../docs/headmod-h01-h17/Headmod_KKLive_ME补强与表情着色修复_V001.md) |
| 素体 UV、肤色、反光及贴图传输 | [身体肤色衔接](../../docs/headmod-h01-h17/Headmod_身体肤色衔接与ME贴图导入导出_V001.md) |
| 最终卡、学生证照片及默认水印 | [人物卡封面](../../docs/headmod-h01-h17/Headmod_人物卡学生证封面与默认水印_V001.md) |
| 室内/室外同款鞋绑定 | [双鞋槽一致性](../../docs/headmod-h01-h17/Headmod_人物卡绑定与双鞋槽一致性_V001.md) |

打包工具链使用 `../../tools/headmod-sb3-packer/` 下的 `KKCharaHeadFbxExporterV001`、`KKCharaHeadSb3BuilderV002`（base / textures / materials / bindings / normals / calibration / runtime-card / me 接口）与 `KKCharaHeadmodZipmodControllerV002`；独立头发与头饰复用 `../../tools/clothing-sb3-packer/fast_pipeline_r048/`。

## 接颈前后部头型补建与原生下颈保留

1. **先查后脑与耳后缺口**：眼嘴对齐后先隐藏头发，检查后脑、耳后与后颈上缘是否完整。存在开放缺口或明显前缩时，先围绕可见颈部走势局部补建耳后下方与后颈上缘，再接官方颈根；默认不封满后脑、不外推原头发，禁止用斜拉颈部跨越缺口。
2. **原生颈部保留**："颈口底圈没动"不能证明原生颈部保留。须显式记录不可删除、不可压平的原生下颈顶点和面片，并在其上保留过渡原形余量，切割只能在保留区上方。逐项核对原生保留点坐标、完整原面、UV、法线与权重，再检查新过渡。
3. **局部位移与表情保全**：对原点的局部位移一致施加到 Basis 与相关形态键；新增过渡面继承接合边界的形态位移，原生下颈保持静止。几何验收后另存接缝整理版本：官方上接缝独占 `FaceBase`，法线仅在真实接缝邻接窄域处理。

## 115 形态键权威命名与四宫格视觉验收

新任务使用 `../../tools/headmod-blender-helpers/assets/kk-head-expression-workbook-authority-v004.json`：眉 34、眼 28、口 53，共 **115 个非 Basis 键**。保留精确大小写与原拼写，禁止套用旧 92 键简写或合并通道。

- 已经带原生形态键的共网格，按 [H02 V002](../../docs/headmod-h01-h17/Headmod_02_形态键制作与批量验收方法_V002.md) 第 3 节先验证材质拆分的键坐标、UV、权重与骨架保全，再执行 H01。
- **四宫格验收**：逐键上排显示标准正视、标准侧视，下排显示目标正视、目标侧视；固定中性相机与一致渲染设置，正式正面保留头发、侧面隐藏头发。机器排序参考见 [机器视觉分诊](references/h02-machine-vision-triage.md)，中文释义与闭眼着色/几何区分见 [中文释义与闭眼诊断](references/h02-chinese-labels-and-closure-diagnosis.md)。低分不等于通过，必须记录闭眼、左右侧、嘴形和舌头深度的视觉结论。

## Mod 目录与人物卡交付规则

- 最终安装目录统一为 `<KK_GAME_ROOT>/mods/<author_tag>/`（默认 `<author_tag>` = `openkk`，可在 `kkport.config.json` 配置），允许按角色建子目录。构建暂存在本轮输出目录，部署阶段才发布到 mods。
- 保存当前卡后使用后台原生读卡验证 ME、ABMX 和外观；读卡后不补写参数掩盖丢失。
- 正式交付由 `runtime-card` 的 `delivery` 配置统一命名为 `<角色名称>_v<迭代号>.png`，默认自动递增，同时保存至 `<KK_GAME_ROOT>/UserData/chara/female/<author_tag>/` 和 `<KK_GAME_ROOT>/mods/<author_tag>/<角色名称>/`。

## 可选末端长发优化与 MMD 渲染调节

- **长发联合检查**：头模与衣服 P3 完成后若需优化长发权重，按需读取 [长发权重与最终头模联合检查](../../docs/clothing-p0-p5/P3_末端可选长发权重优化与头模联合检查_V001.md)。
- **MMD 风格肌肤与后处理**：按需读取 [肌肤 ME、插件、后处理与原生 Outline 调节 V001](../../docs/headmod-h01-h17/Headmod_可选MMD风格肌肤ME与后处理调节_V001.md)。
- **金属反光与 MatCap**：铃铛、发夹、金属扣反光补全按需读取 [ME 金属反光与 MatCap 调节 V001](../../docs/headmod-h01-h17/Headmod_ME金属反光与MatCap调节_V001.md)。
