# 阶段与文件对照

路径相对 `third_party/OpenKK-AI-Port/`。验收条款以对应正文为准，本表只做定位；先读上游 SKILL，再按当前阶段读一个正文。

## 服装 / 身体（P0–P5）

| 阶段 | 负责的改动 | 主要正文 | 工具入口 |
|---|---|---|---|
| P0 | 身体权威路线 | `docs/clothing-p0-p5/P0_KKLive插件唯一求解入口与项目脚本边界补充_V001.md`、`P0_专属人物卡最优素体导出与Authority门禁_V005.md` | `tools/p0-kklive-blender-addon/` |
| P1 | 几何与静态贴合 | `P1_雕刻修模与静态穿模处理经验_V006.md`、`P1_P3_三份可编辑验收文件与分色校验补充_V001.md` | Blender 工程 |
| P2 | 骨架归属 | `P2_接骨骨架清理与原生动骨保留规则_V002.md`、`P2_P4_最优素体贴合与原生绑定空间交接补充_V001.md` | Blender 工程 |
| P3 | 语义权重与明确授权的几何修复 | `P3_衣物分层权重修复与极限多视角验收_V009.md`、`P3_半脱衣物语义裁剪与导出前验收_V001.md`、`P3_高跟鞋应用姿态与权重交接补充_V003.md` | Blender 工程 |
| P3.5 | 部署 FBX（一次 `0.01` 边界） | `skills/kk-clothing-port-legacy/references/pipeline-sop.md` | `tools/clothing-sb3-packer/deps/KKCharaP3FbxExporterV004/` |
| P4.1 | 模板克隆与渲染载荷 | `skills/kk-clothing-port-legacy/references/builder-input-runtime-gates.md` | `tools/clothing-sb3-packer/fast_pipeline_r048/`、`deps/KKCharaTutorialClothingBuilderV010/`、`unity-editor-scripts/` |
| P4.2 | 生命周期与精确外观 | `skills/kk-clothing-port-legacy/references/clothing-p0-p5-reproduction.md` | `deps/KKCharaExactMaterialClosureV003R006/` |
| P5 | 当前服装运行组件与外观恢复 | `docs/clothing-p0-p5/通用配饰_P5动骨接入与无植骨策略修订_V001.md`、`docs/clothing-p0-p5/KKLive_动骨后台控制与发布边界_V001.md` | `deps/KKCharaAccessoryRuntimeV014/` |
| 配饰 | 配饰 FBX / SB3 门禁 | `skills/kk-clothing-port-legacy/references/accessory-fbx-and-sb3-gates.md` | `tools/clothing-sb3-packer/deps/KKCharaP35LocalAccessoryCandidateV001/` |
| 后置 | MainTex LUT 与 ME 回放 | `docs/clothing-p0-p5/极速构建器_后置材质颜色转换与ME回放_V002.md` | `deps/KKCharaMainTextureReplayV001/` |
| 后置 | 空骨权重检查与 P3 受限修复 | `docs/clothing-p0-p5/极速构建器_运行时空骨权重检查与P3受限修复_V001.md` | `deps/KKCharaP3NullWeightRepairV001/` |
| 发布 | `.zipmod` 清单与部署 | `skills/kk-clothing-port-legacy/references/project-schema.md` | `deps/KKCharaZipmodAuthoringV001/` |

服装权威在 P0 一次选定：具备完整同源几何、骨架、矩阵与权重时用 `OPTIMAL_BODY_EXCLUSIVE`，否则从 P1 起用 `STANDARD_KK_BODY`，不得混用或中途切换。

## 头模（H01–H17）

| 工序 | 正文 |
|---|---|
| 总流程与验收边界 | `docs/headmod-h01-h17/Headmod_00_通用流程索引与验收边界_V001.md` |
| H01 纯净头部提取 | `docs/headmod-h01-h17/Headmod_01_纯净头部提取方法_V001.md`、`skills/kk-headmod-port-legacy/references/h01-source-head-extraction.md` |
| H02 115 表情形态键 | `docs/headmod-h01-h17/Headmod_02_形态键制作与批量验收方法_V002.md`、`references/h02-shapekey-construction.md`、`references/h02-all-shapekey-visual-acceptance.md`、`references/h02-machine-vision-triage.md` |
| H03–H07 分轴对齐、接颈、层级、四 UV、权重与合并 | `docs/headmod-h01-h17/Headmod_合并工作_V001.md`、`skills/kk-headmod-port-legacy/references/h03-stock-template-alignment.md` |
| H08–H17 眼部、材质、瞳孔烘焙、FBX/SB3 与绑定 | `docs/headmod-h01-h17/Headmod_材质处理工作_V001.md` |
| 头发与头部饰品 | `docs/headmod-h01-h17/Headmod_头发与头部饰品补全_V001.md` |
| Zipmod 打包与部署 | `docs/headmod-h01-h17/Headmod_Zipmod打包与部署_V001.md` |
| 运行时几何与构建器校准 | `docs/headmod-h01-h17/Headmod_运行时几何还原与构建器校准_V001.md` |
| ME、表情法线与阴影 | `docs/headmod-h01-h17/Headmod_KKLive_ME补强与表情着色修复_V001.md` |
| 肤色衔接与贴图传输 | `docs/headmod-h01-h17/Headmod_身体肤色衔接与ME贴图导入导出_V001.md` |
| 人物卡封面与水印 | `docs/headmod-h01-h17/Headmod_人物卡学生证封面与默认水印_V001.md` |
| 双鞋槽一致性 | `docs/headmod-h01-h17/Headmod_人物卡绑定与双鞋槽一致性_V001.md` |
| 后台相机、截图、读/存卡 | `docs/headmod-h01-h17/Headmod_KKLive_后台摄像机截图与人物卡读写_V001.md` |

头模阶段脚本与 115 键 ABI 在 `tools/headmod-blender-helpers/`（权威 JSON：`assets/kk-head-expression-workbook-authority-v004.json`）；FBX、Head SB3 与 Zipmod 打包在 `tools/headmod-sb3-packer/`。眉 34、眼 28、口 53，共 115 个非 Basis 键，大小写与拼写不可改写。

## 验收要点

- P0/P1/P2/P3 各自关门：P0 只定身体权威，P1 不通过骨架/权重，P2 不带运行时组件，P3 权重与多视角回归不过不进入 FBX。
- 半脱 `half` 必须与 `normal` 同一份语义裁剪证据，导出前完成验收。
- H02 用四宫格（标准正视/侧视 + 目标正视/侧视）逐键比对；低分不等于通过，需记录闭眼、左右侧、嘴形与舌头深度结论。
- 打包、部署、人物卡绑定、Sideloader 解析、运行时来源与视觉验收是彼此独立的状态。
