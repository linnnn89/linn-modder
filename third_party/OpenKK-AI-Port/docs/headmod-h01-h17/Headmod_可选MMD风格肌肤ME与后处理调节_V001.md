# 可选：模仿 MMD 渲染的肌肤 ME 与后处理调节 · V001

维护日期：2026-09-10。适用于身体／头模已经正确载入游戏，用户希望保留角色原贴图，并向参考 MMD 的肤色、柔和体积和阴影层次靠拢的材质迭代。方法从 YYB Miku 加班女仆的肌肤调节与去描边实测整理。

这是按需使用的外观选项，不是新增的 H 或 P 必经阶段。用户要求 MMD 质感、参考卡肌肤调节、PPE 配置或相应描边处理时读取；普通移植、权重修复和已接受模型不自动套用。只整理文档时，不启动 Maker、重新制作人物卡或重跑模型工序。

这里提供可复用的方法与一个有回执的案例参数。不同贴图、UV、法线、头身结构和照明需要分别调整，不能把本例数值作为所有角色的默认值，也不能据此承诺与 MMD 或作者整套 ReShade 画面逐像素一致。用户已确认技术路线可行；原案例回执的最终视觉验收仍为 `userAccepted=false`，本次整理不改写该状态。

## 1. 配置分层与保存位置

| 配置层 | 用途 | 保存／生效范围 | 复用时要做什么 |
|---|---|---|---|
| MaterialEditor（ME）肌肤 Shader、受支持的浮点／颜色参数及贴图绑定 | 决定皮肤本身的着色 | ME 数据随人物卡保存；Shader 资源另依赖已安装 zipmod | 保存新版本卡后原生重载，确认无需补写 ME 仍然有效 |
| KKUSS／KKUTS Shader zipmod | 提供可选 Shader 及属性 | 游戏安装环境；不是人物卡内完整打包的插件 | 核对已安装版本、Shader 可用性和实际支持的属性 |
| PostProcessingEffects（PPE） | AO、ACES、曝光、白平衡和屏幕描边 | 全局插件配置，影响启用 PPE 的场景与其他角色 | 记录改动前值、实际回读及独立预设；不要只交付人物卡 |
| Maker 主光方向与阴影强度 | 调整鼻翼、下颌及发丝投影 | 当前场景；读卡或切换场景可能重置 | 单独保存灯光参数，并在需要恢复外观时应用 |
| 游戏原生 Outline | 使用原生全局参数的轮廓描边 | `UserData/config/system.xml` 的 `lineWidth` 与运行时全局值 | 作为独立可选设置，说明全局范围，保存原值用于恢复 |
| 外部 ReShade | 游戏输出后的额外后处理 | 安装环境及其全局／指定预设 | 单独记录是否参与；原生相机／卡片截图不包含这层效果 |

ME、PPE、场景灯光和原生 Outline 不能互相代替。只关闭原生 Outline 不需要新人物卡或 zipmod；只调 ME／后处理不需要返回 FBX、SB3、几何或权重工序。

## 2. 插件与本机实测环境

以下版本是 2026-09-10 本机已安装并用于此次比较的版本记录，不代表通用最低版本或最新版本要求。本次既有插件已满足需求，没有新增安装或升级。

| 组件 | 本次使用方式 | 本机位置／识别信息 |
|---|---|---|
| MaterialEditor | 读取、调整并保存 Character 肌肤材质 | 复用当前安装的 ME 及现有 KKLive ME 控制器；本例不另行规定 ME 版本 |
| KKUSS 1.10 | 本例最终肌肤 Shader | `<KK_GAME_ROOT>/mods/BasisAndShaders/[nHaruka] KKUSS v1.10.zipmod` |
| KKUTS 2.3 | 可选对比方案；本例试验组合较平，未选用 | `<KK_GAME_ROOT>/mods/KK_-ExclusivesAndUncensors/KK Exclusives/[nHaruka] KKUTS v2.3.zipmod` |
| PostProcessingEffects 4.4 | AO、Color Grading、Sobel | GUID：`org.bepinex.plugins.PostProcessingEffectsV3`；DLL 为 `BepInEx/plugins/PostProcessingEffect.dll` 与 `PostProcessingRuntime.dll` |
| PPE 配置 | 保存全局后处理 | `<KK_GAME_ROOT>/BepInEx/config/org.bepinex.plugins.PostProcessingEffectsV3.cfg` |
| BepInEx／ScriptEngine 与 KKLive | 现有后台原生调用和回读，不是新的画质插件 | 复用已安装环境；一次性助手收到回执后移除，只移除本任务创建的文件 |
| ReShade | 作者参考效果的一部分；本例保留原环境，未修改预设 | `<KK_GAME_ROOT>/dxgi.dll`、`ReShade.ini`、`ReShadePreset.ini` |

开始调节前先清点现有能力。无需为了使用本方法同时安装 KKUSS、KKUTS 与 ReShade：所选 Shader 和所用 PPE 功能可用即可；对比替代 Shader 或复现外部后处理时，再处理对应依赖。需要下载时核对发布来源、游戏版本与现有安装，遵循当前会话授权，不把本案例的安装许可当成其他任务的永久许可。

## 3. 保留原贴图的 ME 调节方法

1. **保存当前目标角色基线。** 记录正在编辑的角色、实际坐标、肌肤材质与 Renderer 绑定、Shader、ME 覆盖、MainTex、兼容的法线／遮罩及纹理 ST。以当前最新编辑现场为准，不为套参数载入旧案例卡。
2. **离线读取参考卡。** 提取有效的 Shader 与数值思路；不加载参考卡覆盖当前角色，不把参考卡身体／脸贴图直接放到不同 UV 的目标上。检查目标 Shader 实际暴露的属性，过滤其他 Shader 留下的失效字段。
3. **限定肌肤目标。** 使用新 inventory 的角色、坐标、对象类型、槽位和 Renderer／材质信息寻址，避免同名材质误写。每次修改前确认目标仍匹配，角色已切换时先重新解析目标。眼睛、衣服和头发不随肌肤方案批量换 Shader。
4. **按依赖顺序应用。** 先选择 Shader，再确认兼容的原贴图、ST 与贴图覆盖仍存在，随后设置该 Shader 支持的浮点和颜色，最后回读。遇到不兼容绑定，应记录并解决映射，不能静默丢图后只看正面截图。
5. **分层比较。** 固定相机、动作和照明，先看 ME，再比较 PPE，最后调整主光。每次只改变可归因的一组参数，检查脸身色差、鼻翼和眼下阴影、下颌与颈部、手臂高光及发丝投影。不要同时漂白原图、提高曝光和改肤色来掩盖问题。
6. **保存与复现。** 将选择的参数保存为本角色预设；ME 修改保存到新版本卡。原生重载时先验证卡内材质，不补写 ME 掩盖保存失败；之后可单独恢复全局 PPE 和场景灯光，并在展示记录中说明。

参考卡中的 `1st_ShadeColor_*`、`Is_BlendAddToHiColor`、`Is_BlendAddToMatCap`、`RimLight`、`OutlineAdjust` 等字段在本机 KKUSS 上不受支持，已过滤。卡内留有某字段不等于当前 Shader 正在使用它。KKUTS 在此次特定参数比较中未被选择，也不等于它不适合其他角色。

本例修改 `cf_m_body`、`cf_m_face_00`、`cf_m_face_special` 三个 Character 材质，共四个 Renderer 材质绑定。此数量与名称用于说明案例，其他模型应重新解析。运行时 signature 的 `coordinateIndex` 跟随当前坐标；本例序列化 Character ME 记录是 `ObjectType=4, CoordinateIndex=0, Slot=0`，不能拿运行时坐标值直接替换其序列化语义。

### Miku 肌肤数值示例

数据源为 [candidate-v003.json](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/candidate-v003.json)。下表的字段名为本机 ME 注册名称，适合作为同类试验的起点，实际复用须检查目标 Shader 支持情况。

| 参数 | 身体 `cf_m_body` | 脸与特殊脸 |
|---|---|---|
| Shader | KKUSS | KKUSS |
| ShadowPower | 0.60 | 0.58 |
| DetailNormalMapScale | 1 | 1 |
| DetailMaskScale | 0.4449783 | 1 |
| ShadowExtend | 1 | 0 |
| Addcolor（RGBA） | 1, 1, 1, 1 | 1, 1, 1, 1 |
| Occlusion | 1 | 1 |
| Emission | 0 | 0 |
| SpecularPower | 0 | 0 |
| notusetexspecular | 1 | 1 |
| Metallic | 0 | 0 |
| Glossiness | 0.4 | 0.4 |
| SpecularColor（RGBA） | 1, 1, 1, 1 | 0.40625, 0.1160714179, 0.1160714179, 1 |

参考卡的身体／脸 `ShadowPower` 分别为 0.4636322／0.431971；本例结合 PPE 后改为上表值。原 MainTex、兼容贴图与 ST、原生肤色保留，没有把原贴图重新上 LUT、重绘或漂白。

## 4. PPE 与灯光示例

完整字段以 [ppe-miku-v004.json](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/ppe-miku-v004.json) 为准；[完整导出 cfg](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/PostProcessingEffects.Miku.v004.cfg) 用于核对。跨角色复用时按字段合并实际需要的设置，避免整份覆盖后来修改的其他全局选项。

| 配置组 | 本次 Miku 值 |
|---|---|
| 主开关 | `OnOff=true`；`Enabled In Maker (USE WITH CAUTION!)=true` |
| AO | 启用；UseNewMode=true；SampleCount=Ultra；DownSampling=1 |
| AO 强度与半径 | Intensity=1.35；Radius=0.20 |
| AO 光照 | Distance=1；Bias=0.35；LightingContribution=0.26 |
| AO 模糊 | HighQualityBilateral；BlurDownsampling=false；BlurPasses=1；Threshold=10 |
| AO 距离 | MaxDistance=150；Falloff=50 |
| Color Grading | 启用；GradingMode=HighDefinitionRange；ToneMapper=ACES |
| 白平衡 | Temperature=7.96；Tint=0 |
| 曝光与颜色 | PostExposure=0.55；ColorFilter=FFFFFFFF（白）；HueShift／Saturation／Contrast 均为 0 |
| SobelColorOutline | 启用；OutlineWidth=0.015；OutlineColor=FFFFFFFF（白）；ColorPower=2 |
| 抗锯齿 | 实际 AA=None；保留 SMAA Quality=Medium，但它不代表 SMAA 生效 |
| Maker 主光 | 相机联动主光的局部欧拉角为 14, -18, 0 度；阴影强度 0.55 |
| 其他 | 本例不改环境光、外部 ReShade 预设与其他 PPE 效果；相机保持实际 LDR |

本机 PPE 配置中的 AO 分组拼写为 `Ambient Occulusion`，写入时使用插件实际键名。作者图的 AO 强度／半径为 1.65／0.25，曝光为 0.45，Sobel 宽度为 0.02；Miku 版减轻了 AO 并略增曝光。作者主光数值未知，表中的主光方向和阴影强度来自本地试验，不能标成作者配置。

PPE 会影响整个画面，白色衣服和背景也会随曝光、ACES、白平衡而变。这种视觉变化不表示衣服 ME 被修改。先观察高光是否丢失和阴影是否发灰，再决定是否继续调整，不能仅以肤色变亮作为完成依据。

### Maker 实际限制

本机 PPE 4.4 的 `Update` 在 Maker 主动关闭 `Camera.allowHDR`、`allowMSAA` 和 `PostProcessLayer` 抗锯齿。仅写入 HDR／SMAA 配置并不能使其实际运行；本例最终回读为相机 HDR=false、AA=None。`Color Grading.GradingMode=HighDefinitionRange` 是调色功能的模式，与相机 `allowHDR` 不是同一个开关。证据见 [最终运行时回读](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/ppe-final-v004-readback.txt)。换版本或运行环境后重新确认实际行为，不把这个限制推断为所有 PPE 版本都相同。

原生 `Camera.Render`／人物卡截图不包含外部 ReShade。用它们比较 ME 与 PPE 时应保持同一捕获路径；需要评价作者包含 ReShade 的最终画面时，应另记录包含外部后处理的截图及其预设，不能混用两种捕获结果声称完整复现。

## 5. 可选去描边：先找出黑线来自哪一层

| 可能来源 | 识别方式 | 对应处理与范围 |
|---|---|---|
| PPE SobelColorOutline | 单独关闭该效果，保持其余条件，再作局部对照 | 改 PPE 全局效果；不是所有衣服黑边的来源 |
| Shader 自身的局部描边 | 查看当前 Shader 实际暴露的属性，再试验对应材质 | 仅在确有受支持的局部参数时调整，不凭名字猜测 `OutlineWidth` |
| 游戏原生 Outline | 比较原生宽度调整前后，并回读运行时全局值 | 使用 `_linewidthG` 的 Shader 都可能受影响，不能称为只关闭衣服描边 |
| 原贴图黑色花纹／材质阴影 | 描边关闭后仍随贴图或光照保留 | 不能用 Outline 设置消除；保留原图时不要误删蕾丝、缎带和眉眼 |

本例单独关闭 PPE Sobel 后，袜子及褶边细黑线仍在；把游戏原生宽度从 **0.3025641 调为 0** 后，这些线在实际对照中消失。最终将 PPE Sobel 恢复为前述开启配置，AO、ACES 与肌肤 ME 保持。

原生调用关系为 `Manager.Config.EtcData.lineWidth` → `ChaShader.ChangeLineWidth(width)` → Shader 全局 `_linewidthG`；持久化字段在 `UserData/config/system.xml`。本例服装使用的 `Shader Forge/main_opaque` 未暴露可用的单材质线宽开关，因此采用原生全局值。回读应同时覆盖配置文件、原生字段和 Shader 全局值，不能只改 XML 就声称当前画面已应用。

这是独立可选项：本例关闭原生 Outline 也会影响使用同一全局参数的脸、头发和其他衣服。用户明确要求只改衣服时，要先寻找并验证当前 Shader 支持的局部方案；全局归零不能作为“只改衣服”的完成结果。恢复时使用本轮记录的原值；0.3025641 是 Miku 会话的原值，不是游戏通用默认值。

实现与结果见 [原生 Outline 预设](<WORK_DIR>/yyb-miku-overtime-maid/62-clothing-outline-v001/native-outline-profile.json)、[前后对照](<WORK_DIR>/yyb-miku-overtime-maid/62-clothing-outline-v001/index.html) 和 [交付回执](<WORK_DIR>/yyb-miku-overtime-maid/62-clothing-outline-v001/delivery-result.json)。此修改未改人物卡、zipmod、贴图或几何；65 个目标的 ME override 状态保持。这里不声称动态 inventory 整体逐字节不变。

## 6. 复用现有工具与分层恢复

跨角色执行复用 [MainTex／ME 后处理工序](skills/kk-clothing-port-legacy/references/maintex-me-post-stage.md) 和 [KKLive 局部颜色调节](skills/kk-clothing-port-legacy/references/kklive-me-local-color-tuning.md) 的控制器、目标保护与读回方法。材质应用先 Shader 后贴图／ST、再受支持数值；使用当前角色自己的预设和新输出版本。纯参数调节不另写一套通用构建器，也不触发无关模型工序。

以下脚本是 Miku 案例的应用／恢复入口，内含角色与路径限定。仅在目标确为本例 Miku、配置适用时使用；其他角色重新建立自己的目标记录、基线和输出路径，不绕过保护或直接运行历史制卡脚本覆盖最新编辑。

| 操作 | 现有入口 | 实际作用 |
|---|---|---|
| 应用 Miku 后处理 | [应用当前肌肤后处理.ps1](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/应用当前肌肤后处理.ps1) | 应用本例 PPE 与场景灯光；不修改当前 ME 或原生 Outline |
| 比较作者 PPE | [比较作者PPE原参数.ps1](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/比较作者PPE原参数.ps1) | 切换 PPE／灯光，保留当前 ME；不等于加载作者完整材质与 ReShade |
| 恢复调节前后处理 | [恢复调整前的后处理.ps1](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/恢复调整前的后处理.ps1) | 恢复本工序触及的 PPE 字段与原灯光；不恢复 ME／人物卡 |
| 关闭原生 Outline | [关闭原生Outline.ps1](<WORK_DIR>/yyb-miku-overtime-maid/62-clothing-outline-v001/关闭原生Outline.ps1) | 写入原生宽度 0 并回读；不改 PPE 与 ME |
| 恢复原生 Outline | [恢复原生Outline.ps1](<WORK_DIR>/yyb-miku-overtime-maid/62-clothing-outline-v001/恢复原生Outline.ps1) | 只恢复本例宽度 0.3025641，保留后来调整的其他系统字段 |

需要检查实现时，肌肤目标应用见 [skin_runtime.py](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/skin_runtime.py)，PPE 的 `miku/author/before` 模式见 [apply_ppe_look.py](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/apply_ppe_look.py)，原生 Outline 的 `off/restore` 模式见 [apply_native_outline.py](<WORK_DIR>/yyb-miku-overtime-maid/62-clothing-outline-v001/apply_native_outline.py)。它们复用既有 ScriptEngine，在收到回执后移除本任务的一次性助手；不删除其他任务的助手。

恢复 ME 使用本轮目标角色的材质基线，或在确需整卡恢复时使用本轮保存卡。历史 v5 仅是本例肌肤验收证据，之后可能已有服装、鞋子等更新，不能无条件载入 v5“恢复当前人物”。PPE、灯光、原生 Outline 各自恢复；不要用整份旧系统配置覆盖其他改动。原生 Outline 实现只替换一个 `lineWidth` 节点并保留文件编码与其余内容。

## 7. 验证与交付范围

只执行本次改动需要的验证，不因使用这份可选文档重新资格化整套工具或重开已完成的 H／P 工序。

| 实际改动 | 必要的验证／交付 |
|---|---|
| 仅 ME 肌肤参数 | 目标与 Shader／数值回读；原贴图及 ST 保留；与本轮范围外 ME 对照；新版本卡原生重载，覆盖实际使用坐标；交付卡与参数记录 |
| PPE／灯光 | 已安装插件的实际运行值和统一条件截图；单独记录全局配置与场景灯光及恢复入口；不以配置写入代替生效证明 |
| 原生 Outline | 配置及运行时宽度回读、同条件局部轮廓对照、ME 保持与全局影响说明；无需重发卡／包 |
| 文档整理 | 核对案例配置、证据和链接以及技能入口；不调用游戏或修改验收状态 |

本例肌肤卡原生重载检查覆盖 7 坐标 × 3 材质 × 12 属性，共 252 项；实际 GPU 导出 MainTex 像素差为 0。全部 ME 贴图列表、非肌肤 ME、原生 Custom／Coordinate 与 ABMX 保持；读卡后没有补写材质或几何。此后为展示单独重放了 PPE／场景灯光，两者需明确区分。

证据见 [原生重载结果](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/native-reload-v002/result.json) 和 [最终展示上下文](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/final-review-v001/context.json)。前者记录当时 PPE v003，最终展示另采用 PPE v004；卡内肌肤参数均为 candidate-v003，不能把两份记录的后处理版本混写。本例没有启动新游戏进程，不能把热重载结果称为冷启动通过。

后续交付写清：卡内材质是否已保存、PPE／灯光／原生 Outline 各自是否应用及保存、原生重载是否完成、截图是否包含 ReShade，以及用户视觉验收范围。技术检查完成与视觉接受分别记录；用户说“技术路线可行”不自动接受所有后续参数。

## 8. 案例与参考入口

同一角色的铃铛、发夹等需要补全金属反光时，另读 [ME 金属反光、MatCap 与圆形头饰法线调节 V001](Headmod_ME金属反光与MatCap调节_V001.md)。该选项保留原图案，按目标材质处理反射图和混合参数；不要为局部金属色偏批量改本节肌肤参数或全局曝光。补充中的法线分支仅在网格着色证据成立时使用。

- [Miku 肌肤阶段记录](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/README.md) 与 [肌肤效果比较](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/index.html)：历史试验、交付及验证来源。
- [Miku 去描边阶段记录](<WORK_DIR>/yyb-miku-overtime-maid/62-clothing-outline-v001/README.md)：原生 Outline 的来源、保存和恢复。
- [作者 PPE 参数参考图（项目留存）](<WORK_DIR>/yyb-miku-overtime-maid/61-skin-reference-v001/ppe-author-v001/author-settings-reference.png)：用于核对作者图与本地适配值。
- [赛琳娜作者设置页](https://www.pixiv.net/artworks/113317858)、[ReShade 与 PPE 组合说明](https://www.pixiv.net/artworks/97800460)、[角色原发布页](https://www.pixiv.net/artworks/113289934)：作者效果涉及材质、后处理与照明；本方法没有把其视为一套适用于所有 MMD 移植卡的固定 ME 参数。

## 9. 跨模式过曝：材质保留，场景灯光不同

Miku 后续进入 H 场景 `PDHM014 / Luka_Apartment` 时皮肤变为近纯白，但回读确认 KKUSS、肌肤参数、纹理绑定及 PPE 均仍生效。固定帧分别测试 HDR、原生画面效果、场景灯和人物主光后，排除三盏场景点光对人物层 10 的照射即可恢复肤色及下颌层次。不能从“离开 Maker 变白”直接推断 ME 丢失或统一关闭 HDR。

此例最初提供可选 [Maker 人物打光预设与恢复入口](<WORK_DIR>/yyb-miku-overtime-maid/64-cross-mode-light-v001/README.md)：保留场景灯对其他层的照明，人物方向光使用原 Maker 角度与阴影强度，保留 HDR/PPE/ME。早期专用脚本仅在匹配 Miku 的 H 场景运行，人物效果随后获用户接受。人物层共享，因此同层其他角色也受影响，不能称为 Miku 私有照明。早期脚本现已退出运行，由下一节的独立 F1 预设取代；历史开关往返与脚本重载证据保留，不能当作新服务全模式冷启动验收。

复用方法时先核实当前相机、灯的 cullingMask、人物 Renderer 层及材质是否保存，再做可撤回对照。该例地图名、人物层位、主光角度与过滤方案不是所有场景通用默认；若证据来自环境光/探针或后处理，回到对应层诊断，不反复漂白或重写皮肤贴图。

## 10. 可选 F1 中英面板：独立光影预设

需要自行调节并保存当前效果时使用 [KKLive F1 光影预设 V001](<OPENKK_ROOT>/tools/KKLiveLightingPresetsV001/README.md)。入口为 **F1 → 搜索 KKLive → KKChara Fitter Bridge → Lighting / 光影 · 独立预设**，`Language / 语言` 支持 `zh-CN / en`。文件单独保存到 `UserData/KKChara/lighting/presets/`，不按地图分类或自动绑定地图。

面板可调整环境灯倍率、人物主光角度/强度/阴影、PPE 曝光/色温/AO；“保存当前效果”读取当前灯光控制值以及 PPE 全部视觉配置。本次包含 119 项 PPE 值；代理与用户面板调节使用同一个接口，因而代理调好的当前效果也可直接保存。重名另存后缀版本，载入时校验键与值，恢复按钮关闭控制并恢复本轮原灯光。语言偏好不属于光影文件。

本例增加环境灯强度至 1.12×，人物主光保持强度 1.0、角度 14°/−18°、阴影 0.55；PPE 仍为曝光 0.55、色温 7.96、AO 1.35。环境灯按记录的原值乘倍率，不能按上一轮应用值连续累乘。65 阶段 Studio 实测点光由 0.64235276 提升至 0.71943510。材质贴图、卡片 ME、原生 Outline、环境探针及 ReShade 仍各自管理，独立光影文件不是完整人物卡/场景文件。Studio 原生效果的可选接管范围见下文。

范围说明：排除环境灯对人物的影响针对共享 Layer 10；环境倍率作用于实时灯，不能提亮烘焙进贴图的内容；曝光同时影响人物与环境。不同地图的烘焙光和反射不同，手动载入同一预设不保证逐像素等于 Maker。新服务的中英 F1 实际渲染、完整保存/改值/加载和原生恢复已在 Studio 验证；游戏本体冷启动及其他场景仍按 [本次阶段记录](<WORK_DIR>/yyb-miku-overtime-maid/65-lighting-presets-v001/README.md) 的实际状态报告。

### Studio 专项：消除原生调色与重复 AO 的叠加

若载入 `MMD_柔和明亮_v001` 后仍有明显差异，先回读主相机上的原生效果。66 阶段确认 `AmplifyColorEffect` 的场景 LUT 与 `AmplifyOcclusionEffect` 仍开启；旧预设只恢复 PPE 与灯光，无法接管这两层。该例新增服务 0.1.9.0 的两个可保存、中英双语选项：“Studio：关闭场景自带调色”和“Studio：关闭场景 AO，保留 PPE AO”。它们分别暂时关闭原生调色与原生 AO，保留 PPE 的 `SSAOPro` / `PostProcessLayer`。

本例另存 [MMD_柔和明亮_Studio_v002.json](<KK_GAME_ROOT>/UserData/KKChara/lighting/presets/MMD_柔和明亮_Studio_v002.json)，全部 119 项 PPE 与主光/环境倍率沿用原 v001，只增加 `disableStudioColorGrading=true`、`disableStudioAO=true`。原 v001 不覆盖；缺失字段默认 false。取消选项、恢复原打光或载入旧预设时，释放覆盖并恢复本轮记录的原生组件状态。LUT 资源、AO 的原始数值和其他原生效果保留。

这两个开关仅在 Studio 作用于当前主相机，不按地图自动选文件。实际组件状态、保存/重载和旧版恢复往返已验证，最终保持 Studio_v002；本轮自动截图裁剪无效，不用作视觉通过依据。工程与回执见 [66 阶段记录](<WORK_DIR>/yyb-miku-overtime-maid/66-studio-light-restore-v001/README.md)。不得把关闭原生效果当作所有场景的固定前提：没有叠加证据时保留它们，由当前模型、光照和实际对照决定。

## 9. 2026-09-26：头身统一与残留 AO 斑影补充

卡列尼娜案例将脸部与素体统一为 KKUTS 并匹配 ME 阴影/高光，保留目标脸图与 KK 身体 UV；剩余鼻周斑块和后颈色带经对照确认为 PPE AO 参与产生。纯蓝 DetailMask 未解决，最终恢复原图与 AO，只将 Face_ Render Queue 2450→2501，Maker 原生重载保持修复。完整参数、失败试验、后颈保护、排序风险及证据见[身体肤色衔接第 6 节](Headmod_身体肤色衔接与ME贴图导入导出_V001.md)。

本例不替换第 3 节原有 Miku KKUSS 配方，也不把 2501 当成通用默认。全局 AO 诊断必须记录并恢复，最终是否关闭 AO 或采用局部渲染参数，应按实际对照与用户目标记录。使用身体穿脱遮罩时，最终验收同时遵守[遮罩文档第 5—6 节](../身体或其他模型制作方法/ME_服装槽位驱动身体UV遮罩与局部穿模处理_V001.md)，避免材质检查本身干扰原生状态更新。

## 露西亚接颈返修：区分跨岛 UV 与实时投影（2026-09-26）

下巴棕色锯齿与颈部三角形阴影可能同时存在，不能统一归因于法线。此例重建几何后，独立最近面 UV 投射仍产生跨岛三角形；按原接缝所属图岛延伸补面、补齐皮肤贴图边缘后，棕色锯齿消除。无光照原贴图检查与实际三角形 UV 检查应先完成。关闭 Sobel 或原生 OUTLINE 对此类贴图错误无效，白贴图只是诊断手段。

残余大块三角形阴影通过 ME 对脸部网格 `cf_O_face` 单独设置 `ReceiveShadows=0` 后消失，人物卡原生保存并重载后仍有效。仅在用户需要此类 MMD 脸部风格且已排除实际折面时使用；它会去除头发、衣饰等其他物体投到该脸部网格的实时阴影，也会作用于同一网格上的脸部材料，不能声称完全保留投影。材质自身光照、贴图与场景其他网格的接收阴影并未因此关闭。不要把此值写成所有角色的默认参数。

必须同时交付带 ME 数据的人物卡与修正的头模包。只换 zipmod 不会把人物卡内的 Renderer 属性一并更新；只热更新材质不等于已持久保存。最后以原生读卡后的同角度左右侧、正面和仰视截图验收。

### 露西亚后续修正：后颈色带与新增皮肤材质

案例链接：[露西亚接颈返修记录与交付文件 · 1.0.18 / Blender v021](<WORK_DIR>/lucia-neck-rebuild-20260926-v001/README-1.0.18.md)；[本地四宫格与实机截图](<WORK_DIR>/lucia-neck-rebuild-20260926-v001/review.html)。后者保留同目录原图，即使临时网页服务停止也可从本地查阅。下文记录 1.0.16 已确认的材质方法；最终 1.0.18 另修正 Blender 内嵌图片并重新正式构建，完整版本以案例记录为准。

前述“沿原 UV 岛延伸”的处理只解决跨岛锯齿，仍可能把耳后的烘焙暗色拉到后颈。1.0.16 使用同一已焊接 Face 网格上的 Face_Neck 材质与独立 UV，补颈底色匹配当前身体平坦色样；只替换该材质 MainTex，保留身体原花纹和面部主图。此例 KK-ready 色样为 RGB (236,219,206)，不是其他角色通用值。最终 Blender 使用原始色图，人物卡保存转换后的 ME 图。

游戏可能给新增的头部皮肤材质同步原生腮红。Face_Neck 的 overtex2 需检查并清为透明，Face_ 原腮红/眼妆保持。最终 Face_、Face_Neck、cf_m_body 仍用 KKUSS、队列 2350，原高光参数保留。细节遮罩改蓝通道、关闭高光、队列改 2501 在本例未解决目标问题，最终撤回，不能照抄卡列尼娜案例。

本次实际保存的是 cf_O_face 与 o_body_a 两个 Renderer 的 ReceiveShadows=0；范围包括脸部和身体所有对应材质，会去掉头发/衣物等投到皮肤上的实时阴影。它不是只作用于接缝的开关，材质本身受光仍保留。此设置随人物卡交付，不随 zipmod 自动更新。原生读卡后检查左右侧、仰视及后颈，不在最终遮罩验收中插入可能改变原生状态的库存读取。下颌较浅的自然曲率明暗应如实展示，不以调平整张皮肤代替接缝修复。
