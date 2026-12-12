# ME 金属反光、MatCap 与圆形头饰法线调节 V001

维护日期：2026-09-10。用于已载入游戏的铃铛、金属扣、发夹和珠状金属装饰缺少反光、反光偏黑褐或出现碎面时，补全保留原贴图的 ME 材质工序。衣服上的同类五金可参考判断方法，但须使用其实际 Clothing 目标协议；本例的 Accessory 槽位不能套到衣服上。

按需读取，不新增强制 H/P 阶段。纯文档整理不启动游戏、重放参数或修改人物卡。材质回读、保存重载和用户视觉验收分别记录；Miku 案例前两项已通过，最终颜色视觉验收仍待定，不能把本例参数称为通用已验收预设。

目录：[定位与选材](#1-先定位反光问题) · [反射图制作](#3-matcap-制作算法) · [ME 参数与应用](#4-me-应用顺序与案例参数) · [法线算法](#5-仅在证据指向法线时处理圆形硬件) · [保存验证](#6-保存重载与复现边界) · [案例证据](#7-miku-案例与复用入口)

## 1. 先定位反光问题

保存当前角色与目标材质基线，固定相机、灯光、动作及截图方式，分别比较反射图、Shader 分支和法线。颜色不对本身不足以判定网格有错。

| 现象与可检查证据 | 下一步 |
|---|---|
| 源材质金属度高、反射明显，游戏中只有平白颜色 | 检查当前 Shader 是否有可用反射通道、反射图绑定及受支持参数；仅有 `Metallic` 数字不代表已有环境反射输入 |
| 换 Shader 后变黑褐，或反射图本身偏暖 | 分别核对主图/遮罩依赖、反射混合方式、MatCap 颜色和场景后处理；不能据此统一漂白主图或全局加曝光 |
| 银色图案、黑底纹样在增亮后消失 | 检查是否换到不读取 MainTex 的 Shader，或反射叠加压过主图；恢复纹理依赖并减弱该图案材质的反射 |
| 反光按面片跳变，同位置顶点有明显不同法线 | 在限定圆形金属子网格内检查法线分裂，再决定是否进入第 5 节；不要平滑全部模型 |
| 换场景/截图方式后整体色调改变 | 区分材质、灯光、PPE、外部 ReShade。原生 `Camera.Render` 截图不包含外部 ReShade，不能混用截图声称像素级还原 |

读当前 ME inventory/capabilities，以角色、coordinate、ObjectType、slot、材质名及 Renderer 绑定集合解析目标。重新取得运行时 ID，并用 inventoryId、selectionDigest、目标数量守卫写入。基线须包含 Shader、纹理内容与覆盖身份、ST、受支持数值和原卡；不能只依赖控制器最近 20 条撤销记录。

## 2. 按主图依赖选择 Shader

| 材质条件 | 本例选用路线 | 保留范围 |
|---|---|---|
| 纯白主图的圆形铃铛/金属珠，无需图案或主图 Alpha | `BetterMatcap`，反射图导入 `Matcap` | 本机此 Shader 无 MainTex 属性，因此只用于已核实主图纯白、无其他图案依赖的材质 |
| 有黑底、银线等原图案的发夹或带扣 | `xukmi/MainItemPlus`，保留 MainTex，反射图导入 `ReflectionMapCap` | 保留图案、兼容纹理及 ST；图案饰片与纯金属带扣分别调反射强度 |
| 已有其他可工作的金属 Shader | 先检查实际支持的纹理和参数再决定是否更换 | 不因本文示例就替换整套材质，也不把同名属性视为相同着色语义 |

复用现有 ME 与 [KKMETextureTransferV0083](mcp/kk-me-texture-transfer/README.md)。Miku 本轮已安装的上述 Shader 即可使用，没有新增插件；其他环境先查可用性，再按任务需要及会话授权处理依赖，不规定同时安装全部替代 Shader。

本例 KKUTS 试验曾产生黑褐色外观并被淘汰。这说明该案例的试验配置不适用，不说明 KKUTS 普遍不能做金属。`Metallic`、`Smoothness`、Blender Roughness 等也不存在本例已经证明的跨 Shader 一对一换算。

## 3. MatCap 制作算法

MatCap 将预先渲染的球面明暗与反射存为图片，Shader 再根据观察方向和表面法线取样。它适合近似源模型的银色环境反光，不是随当前场景物体实时变化的完整环境反射。各 Shader 的坐标翻转和混合细节以实际实现为准。

1. **确认反射来源。** 读取源 Blender 材质及图片的实际数据，区分颜色图、法线、球面贴图、环境图和材质数值。源图已有可兼容 MatCap 时优先复用；没有时才制作新的派生反射图。
2. **选择并记录环境。** 使用可确认的原环境；无法确认时按参考图作视觉选择并明确标注。Miku 保存的视口都是 Solid，不能由文件中残留的视口环境字段断言截图使用了该环境；本例的 `forest.exr` 是根据树木反射选择的近似环境。
3. **只在临时场景中复制源金属材质。** 平滑单位球置于原点，正交相机正对球心，以球直径填满方形画幅，输出朝向一致的反射图。源 blend 保持只读。本例使用 128×64 分段球、相机 `(0,-4,0)`、正交尺寸 2、512×512 RGBA、Cycles 64 samples 和去噪；这些是案例分辨率与采样设置，不是通用质量阈值。
4. **需要中性银色时，先去除环境色偏。** 本例将环境节点饱和度设为 0，保留明暗反射结构。复制的源材质金属度约 0.84727，粗糙度从约 0.09818 试调到 0.16，以略微展宽反光。保留可归因的单项调整，不同时用主图漂白和曝光补偿。
5. **输出并验证语义。** 本例采用 Standard、Look=None、Exposure=0、Gamma=1 的 sRGB PNG；记录颜色管理、环境、旋转、强度、材质与输出路径。这里的渲染图属于派生 MatCap，不冒充源贴图原始字节。MatCap、法线与遮罩不经过 `PS_to_KK_Color.cmd` 主颜色 LUT。
6. **在目标上检查方向、边缘和颜色。** 先确认上下左右反射方向与亮度，再调各材质的反射贡献。即使 MatCap 去色，Shader 光照和后处理仍可能使结果带暖色，不能用“图片是灰色”代替游戏颜色验收。

## 4. ME 应用顺序与案例参数

使用当前角色自己的新版本配置，按 **Shader → 兼容原图/反射图与 ST → 受支持浮点/颜色 → 回读** 的顺序应用。Shader 变化后重新查询属性，不静默丢失原图或沿用失效字段；不编辑共享 Shader 资产。匹配的值跳过重复写入，需把仅运行时存在的反射图持久化到 ME 时，明确创建纹理覆盖并验证卡内引用。

下列名称是本机 ME 注册名称，数值是 Miku 的局部候选参数。换版本时核对实际属性，尤其 `ReflectiveMulOrAdd` 的数值语义；不要根据拼写擅自把 `SpeclarHeight` 改成猜测的名称。

| 参数 | 圆形金属 | 金属带扣 | 带图案发夹/饰片 |
|---|---|---|---|
| Shader | `BetterMatcap` | `xukmi/MainItemPlus` | `xukmi/MainItemPlus` |
| 反射贴图属性 | `Matcap` | `ReflectionMapCap` | `ReflectionMapCap` |
| `Metallic` / `Smoothness` | 0.35 / 0.8 | 本例不设 | 本例不设 |
| `SpecularPower` | 本例不设 | 0.55 | 0.22 |
| `SpeclarHeight` | 本例不设 | 0.8 | 0.8 |
| `UseKKMetal` / `UseMatCapReflection` | 本例不设 | 0 / 1 | 0 / 1 |
| `AnotherRampFull` | 本例不设 | 1 | 0.3 |
| `Reflective` / `ReflectiveBlend` | 本例不设 | 0.8 / 0.45 | 0.8 / 0.12 |
| `ReflectiveMulOrAdd` / `ReflectColMix` | 本例不设 | 1 / 0 | 1 / 0 |
| `DisableShadowedMatcap` | 本例不设 | 1 | 1 |
| `OutlineOn` | 本例不设 | 0 | 0 |

本例 MainItemPlus 的 `Color/Color2/Color3=(1,1,1,1)`、`SpecularColor=(0.7,0.7,0.7,1)`、`ShadowColor=(0.85,0.87,0.9,1)`，`notusetexspecular=1`。本次目标的 `NormalMapScale`、`DetailNormalMapScale`、`SpecularNormalScale`、`SpecularDetailNormalScale` 设为 0；其他模型有有效法线细节时不能照抄清零。完整目标与字段见 [candidate-current.json](<WORK_DIR>/yyb-miku-overtime-maid/63-eye-head-metal-v001/candidate-current.json)。

图案饰片弱反射、金属扣强反射属于按语义分别调节，不能按名称前缀给所有头饰统一换 Shader 或调白。这里的局部 `OutlineOn` 与 [肌肤/PPE 文档](Headmod_可选MMD风格肌肤ME与后处理调节_V001.md) 所述原生全局 Outline 是不同设置。

## 5. 仅在证据指向法线时处理圆形硬件

Miku 圆形头饰在补上反射后显出碎面。同位置顶点的原法线存在分裂；仅对指定子网格作面积加权的原法线平均，未重建所有顶点法线，也未焊接顶点。

对目标三角形集合 `T`，位置 `p_i`，原单位法线 `u_i`：

```text
a_t = length(cross(p_b - p_a, p_c - p_a))  # 三角形双倍面积
w_i = sum(a_t for t in T incident to i)
G_i = 目标内与 i 同位置的顶点组
S_i = {j in G_i | dot(u_j, u_i) > cos(theta)}
v_i = sum(w_j * u_j for j in S_i)
n'_i = normalize(v_i)                     # 总量过小时保留原法线
```

本例 `G_i` 使用网格局部坐标四舍五入至 6 位小数分组，`theta=50°`。加权对象是**原单位顶点法线**，相邻三角形面积提供权重，不是重新计算面法线再直接平均。筛选始终对原始 `u_i` 进行，避免逐顶点更新影响后续结果。改变网格单位、拓扑或物体尺寸时重新确定位置容差；50° 也是本例保护折角的参数，不是全部金属默认值。

应用前确认目标身份与子网格，目标顶点没有被受保护子网格共用。重合的不同零件、硬边、薄片正反面不能仅凭同位置就混合；按实际连通关系、原法线和部件语义筛选，歧义未解决时不修改。本文实证范围是圆形配件的 Basis 法线，不自动适用于表情法线增量、稀疏 BlendShape 或强法线贴图材质。

本例两处目标分别修改 14,689 与 548 条法线，共 15,237 条。写入流程为 UnityPy 只读/准备差量，SB3 写新 bundle，独立 SB3 进程重开；随后比较受保护序列化字段。顶点位置、索引、UV、权重、绑定、切线及其他对象保持一致。此例保留原切线经过范围验证，不能推广为任意法线修改都无需检查切线。

该分支会产生新网格着色数据与 zipmod 版本，必须按当前任务授权和所属构建工序交付，不能包装成“仅改 ME 参数”。只调金属材质且没有法线证据时，不触发此分支或重跑 FBX/Unity。

## 6. 保存、重载与复现边界

- 将反射图和材质参数保存在当前角色的新版本卡中。跨坐标同步时，先确认目标饰品的类型、ID、父挂点和绑定确为同件，不能把本例七坐标/槽 1 作为通用目标。
- 原生加载保存卡后，回读 Shader、反射图身份/ST、数值、保留的原图和非目标 ME；不要追加热重放来掩盖卡内缺失。核对实际交付路径与使用坐标。纯材质配置保存卡；法线修正另随包保存；全局 PPE/灯光另有保存范围。
- 固定条件观察正面、斜侧和背面的圆形反射连续性、银色/暖色、纹样及锐边。法线包发生变化时，再核实游戏已加载新包及目标网格数据；没有发生包修改时不用重复结构审计。
- 已匹配数据的恢复使用现有控制器与当前配置。项目试验 JSON 不自动成为通用 `appearanceProfile`，尤其头饰 Shader/辅助贴图不能被宣称已经获得衣服回放器的跨对象支持。
- 区分 `applied/readback`、卡内保存、原生重载、冷启动、用户视觉接受。Miku 同进程重载成功不能写成冷启动通过，暖色残差也不能由机器检查判定已接受。

普通肤色与局部材质的目标保护、基线和恢复方法见 [KKLive/ME 局部调色](skills/kk-clothing-port-legacy/references/kklive-me-local-color-tuning.md)。后台截图与存读卡使用 [现有原生接口](Headmod_KKLive_后台摄像机截图与人物卡读写_V001.md)。

## 7. Miku 案例与复用入口

案例根目录：`<WORK_DIR>/yyb-miku-overtime-maid/63-eye-head-metal-v001`。本例金属目标材质名前缀为 `<author_tag>_yyb_miku_head_accessories_`：`part00_v001_m03`、`part02_v001_m00` 使用 BetterMatcap；`part00_v001_m01/m05/m06` 使用 MainItemPlus。这些名字、Mesh pathID、槽位及基线仅标识本例。

- [最终配置与工序说明](<WORK_DIR>/yyb-miku-overtime-maid/63-eye-head-metal-v001/README.md)、[最终目标 JSON](<WORK_DIR>/yyb-miku-overtime-maid/63-eye-head-metal-v001/candidate-current.json)：包含本例眼睛目标，复用金属算法时只映射需要的金属目标，不顺带改变其他角色眼睛。
- [反射图制作代码](<WORK_DIR>/yyb-miku-overtime-maid/63-eye-head-metal-v001/bake_viewport_reflection.py)、[实际来源记录](<WORK_DIR>/yyb-miku-overtime-maid/63-eye-head-metal-v001/reflection-viewport/neutral-provenance.json)、[中性银色图](<WORK_DIR>/yyb-miku-overtime-maid/63-eye-head-metal-v001/reflection-viewport/neutral-silver.png)：来源状态以回执为准，`forest.exr` 为视觉选定，不能从脚本历史标题推断恢复了作者环境。
- [法线算法代码](<WORK_DIR>/yyb-miku-overtime-maid/63-eye-head-metal-v001/build_hardware_normals.py)、[SB3 写入代码](<WORK_DIR>/yyb-miku-overtime-maid/63-eye-head-metal-v001/HardwareNormals.cs)、[法线验证](<WORK_DIR>/yyb-miku-overtime-maid/63-eye-head-metal-v001/hardware-normals/result.json)、[游戏回读](<WORK_DIR>/yyb-miku-overtime-maid/63-eye-head-metal-v001/normal-deployment/runtime-mesh-readback.json)：历史脚本按该例结构选子网格，通用复用须显式映射目标，不能按子网格数量推断其他模型的铃铛。
- [最终交付检查](<WORK_DIR>/yyb-miku-overtime-maid/63-eye-head-metal-v001/delivery-result.json)、[实图对比](<WORK_DIR>/yyb-miku-overtime-maid/63-eye-head-metal-v001/index.html)：v6 卡配 Headmod v1.0.3；首个卡路径验证七坐标，第二路径验证坐标 0，并原生再保存比较。`userVisualAccepted=false` 保持不变。

以上为代码/证据入口，不是要求重新运行历史作业。旧 `candidate-v001.json` 与 `apply_candidate.py` 主入口生成的是淘汰方案；最终候选在 `candidate-current.json`。本例受保护的 `apply(config, output)` 可供维护时参考，但更换模型必须重新建立目标、基线和新输出，不能直接执行历史部署或制卡脚本。
