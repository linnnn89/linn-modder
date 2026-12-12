# Accessory P4/P5 workflow

当前生产入口：

- P4 schema：`kkchara.kklive.p4-accessory-job.v3`；V1/V2 仅历史兼容。
- P4 runner：`tutorial_accessory.py`。
- 运行时父节点插件：`tools/clothing-sb3-packer/deps/KKCharaAccessoryRuntimeV012\KKCharaAccessoryRuntimeV012.dll`。
- 精确外观：`tools/clothing-sb3-packer/deps/KKCharaExactMaterialClosureV003`。
- P5 schema：`kkchara.kklive.p5-accessory-job.v1`。

冻结 P3 源模型不得缩放。FBX 只在导出边界执行一次单位换算。普通 `N_move` 配饰只导出其正权重骨闭包；只有真正依赖衣物/人物共享骨架的 `ACCESSORY_CLOTHES` 才走植骨路线。

## 运行时父节点

SB3 静态显示正确不能证明游戏内位置正确。V3 要求：

- `parentAnchor == makerParentAnchor == sourceAnchorName`；
- `runtimeParent.mode=SOURCE_ANCHOR_INVERSE_BELOW_N_MOVE`；
- 固定中间根为 `N_move/__kk_runtime_parent_rebase`；
- 16 元重基准矩阵来自冻结 P3 source-anchor world inverse；
- 所有 payload 与 Renderer 位于该根下；
- Maker CSV `Parent` 与 job anchor 一致。

这一步只改变运行时父子坐标语义，不缩放源模型、不改 mesh、权重或 bindpose。Hair/Halo/Wings/Cloak 等必须通过 clean-game equip/reload 验证，SB3 Renderer 视图不能单独判 PASS。

## 生命周期

- 普通饰品和“头发造型饰品”使用 `ChaAccessoryComponent.rendNormal`。
- 只有真正原生头发槽才使用 `ChaCustomHairComponent.rendHair`。
- `ACCESSORY_CLOTHES` 可使用衣物骨架和 `BoneImplantProcess`。
- 普通静态配饰不创建 DynamicBone；自包含动态链可创建 DynamicBone；只有缺少运行时宿主骨的根才植骨。

`OpenVirtualAnimator` 不是实际 Animator/Avatar 证据。用户要求 SB3 骨架审阅时，必须提供真实可审阅候选；运行时位置仍由游戏验收。

## 材质

V3 的结构 bundle 必须保持 `finalMaterialClosureVerified=false` 与 `p5Allowed=false`，并自动写出 `p4-accessory-structure-authority-result-v3.json`；执行对话不得手写或猜这份 authority。每个 Renderer submesh 都要声明 `semanticMaterialId`，随后由 `KKCharaTutorialClothingBuilderV006/prepare_exact_material_closure_job.py` 展开完整 bundle-root/`N_move/__kk_runtime_parent_rebase` Renderer 路径，并通过 ExactMaterialClosureV003 按 canonical path/kind/submesh 绑定完整外观。不得以材质数量、MainTex 存在或模板壳材质作为 PASS。黑白错配、内侧透明、偏暗与石膏感分别由语义映射、Cull/双面和完整 Shader 属性门禁覆盖。

所有 runner 调用必须提供其声明的 marker/warning 合同；任何构建错误不得继续标为 PASS。最终还需 Maker Parent、clean-session 日志、位置、材质和生命周期的游戏内验收。
