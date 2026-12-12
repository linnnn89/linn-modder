# KKLive tutorial-template P4/P5 workflow

KKLive 的新生产入口使用教程模板语义，不再把“结构构建完成”误称为完整 P4 PASS：

- P4 结构 schema：`kkchara.kklive.p4-tutorial-job.v3`；V1/V2 仅作历史兼容。
- 精确外观 schema：`kkchara.material-appearance-closure-job.v3`。
- P5 schema：`kkchara.kklive.p5-tutorial-job.v2`。
- 实现：`tutorial_clothing.py`、`KKCharaExactMaterialClosureV003`、`KKCharaSb3P4UnityPrefabBridgeV002`。

旧 `p4_sb3.py` v1-v5 不是默认生产入口。它没有完整复现同槽位模板克隆、单一正式骨架、正常/半脱双状态 Renderer、语义材质闭包与 fresh reopen 审计。

## P3.5 -> P4 FBX

FBX 必须由已验收 P3 的版本化准备副本生成；不得缩放或重存冻结源模型。SB3 导入视图必须包含：

```text
ImportedFrame/Armature/p_cf_body_00/cf_j_root
ImportedMesh/M_Body
ImportedTexture/*
```

坐标/单位转换只在 FBX 导出边界执行一次；`add_leaf_bones=false`。P4/P5 禁止追加 100、0.01、正负 90 度或任何“逆补偿”。

## P4 v3：结构与状态

结构构建器从同槽位模板出发，在新的 output root 中按 fresh-process 阶段执行：完整克隆模板、删除 donor Renderer 后删除 donor `cf_j_root`、加入正常态 FBX 的唯一 `cf_j_root`、导入声明的 Renderer/Texture、计算法线和切线、绑定 P4.2 生命周期、fresh reopen 审计。

结构结果状态必须是：

```text
READY_KKLIVE_P4_V3_STRUCTURE_PLACEHOLDER_FOR_EXACT_APPEARANCE_CLOSURE
```

并且 `finalMaterialClosureVerified=false`、`p5Allowed=false`。runner 会在同一新版本根自动写出 `p4-structure-authority-result-v3.json`，其中固定 `finalBundle`、`finalBundleSha256`、状态和 pending-material 标志；执行对话不得再手写这份 authority。它不是 P4 PASS，不能进入 P5、打包或部署。

### 正常/半脱：一套骨架，两组 Renderer

正常和半脱属于同一个 Maker 条目：

- 正常态 Renderer -> `ChaClothesComponent.rendNormal01`；
- 半脱态 Renderer -> `ChaClothesComponent.rendNormal02`；
- 只导入正常态的一套 `cf_j_root`；
- `stateRigContract.mode=ONE_RIG_FROM_REND_NORMAL01`；
- `halfOffRigImportAllowed=false`；
- 默认半脱必须复用对应正常 Renderer 的骨骼、权重和 bindpose，不做 transfer、smooth、normalize、prune 或第二套 Implant；
- 一个状态可以有多个 Renderer，但每个半脱 Renderer 必须显式指向其正常态 `weightSourceRenderer`，默认策略下正权重指纹必须相等。

`rendAlpha01/02` 只在确有独立 alpha Renderer 时设置，否则清空。final fresh reopen 必须逐 Renderer 审计材质槽、rootBone、骨序、bindpose、正权重指纹和生命周期 PPtr。

## 精确外观闭包 V003

每个 submesh 必须携带 `semanticMaterialId`，并由 P3 材质交接文件绑定到恰好一个 source authority。闭包必须复现 Shader、keywords、renderQueue、flags、颜色、floats、TexEnv、offset/scale，以及声明的 normal/sphere/MatCap 等纹理。双面材质必须显式声明 `surfaceIntent`、Cull 属性与期望值。

V003 按“复制源材质 -> 应用到目标名 -> 清理 obsolete/source 材质 -> 按 canonical Renderer path/kind/submesh 绑定 -> 一次 fresh reopen 语义审计”执行。`KKCharaTutorialClothingBuilderV006/prepare_exact_material_closure_job.py` 从 P4 v3 job、自动 authority result 和 handoff V2 生成闭包 job。只有结果为 `PASS_KKCHARA_MATERIAL_APPEARANCE_CLOSURE_BUILT_V003`，且输入结构 authority、P3 handoff 和输出均精确绑定时，才允许把 P4 交给用户验收。

## SB3 -> Unity -> P5

用户接受完成精确外观闭包的 P4.2 bundle 后，用 `KKCharaSb3P4UnityPrefabBridgeV002` 生成结构等价 prefab。桥接必须保留层级、Transform、SkinnedMeshRenderer 或 MeshRenderer+MeshFilter、mesh/bone/weight/bindpose、材质槽和 Cha 生命周期数组；正常/半脱数量必须与输入一致。桥接只提供 P5 输入，不修复 P4，也不构成最终材质验收。

P5 植入通用组件后必须再次执行精确材质闭包和 post-material 结构不变审计，因为 Unity 写回可能改变材质资源。

## 快速运行时迭代（稳定后启用）

权威合同允许后，执行任务只提交已冻结的模型、材质、模板、组件和打包参数并调用单一编排器。哈希、缓存身份和最低 fail-closed 门禁由构建器内部完成；对话不得重复人工扫描、手写校验或临时修构建器。候选状态固定为 `RAPID_RUNTIME_CANDIDATE_NOT_ACCEPTED`，只用于隔离的 clean-game 视觉验证；用户选定且不再改动候选后只做一次完整生产验收。

Maker 搜索、运行时父节点、位置/尺度、穿脱、世界中心投影、Implant/Dynamic 生命周期及最终视觉仍只能由 clean-game session 证明。
