# 身体肤色衔接与 KKLive ME 贴图导入导出

2026-09-09 补充：取景、画面验证、原生存卡和读卡统一可走 [KKLive 后台 Maker 接口](Headmod_KKLive_后台摄像机截图与人物卡读写_V001.md)。游戏未置前时优先用 Camera.Render 新帧，不能用旧桌面帧判断贴图修改是否生效。

用于头模、头发和几何已验收后，KK 原生身体与移植头部仍有底色或反光差异的补强工序。复用现有 KKLive ME 控制器，不重建头模、服装或身体几何，不操作 MaterialEditor UI。入口见 [控制器 0.8.3 与命令](mcp/kk-me-texture-transfer/README.md)。

## 1. 明确材质与数据来源

- 先保存 inventory，以当前角色、ObjectType、slot、材质名和实际 renderer bindings 定位身体。绘麻的目标是 `Character / 0 / cf_m_body / o_body_a`；这只是该案例，不作为所有素体的固定名称。
- 身体 MainTex 可能是游戏合成后的 RenderTexture，而不是 bundle 内的 Texture2D。导出实际运行时纹理才能包含当时的肤色合成结果。
- 原模型身体贴图用于确定色调、局部明暗和反光方向。源 PMX 的 UV 与 KK 身体 UV 不同，不能把原图直接套到 KK 身体上；有些模型只提供四肢贴图，也不能假定存在完整原素体。
- 检查 Shader、主图、ShadowColor、SpecularPower、法线及 DetailMask。底色、高光和几何着色分别验证，不能因肤色不一致就删除 DetailMask 或重算法线。

## 2. 无 UI 导出与导入

0.8.3 在同一个 ME 插件 GUID 下增加 `export-texture`；导入沿用已有 `set-texture`。新 DLL 替换旧 DLL，不能同时安装两份。控制器字段与命令示例以其 README 为准。

导出顺序是 `inventory → resolve(export-texture) → export-texture`，提交准确 characterId/materialId、最新 inventoryId、selectionDigest 和 `expectedTargetCount=1`。颜色贴图明确使用 `textureColorSpace=srgb`，已确认的数据图使用 `linear`。

每次导出建立独立目录，保存 PNG、SHA-256、尺寸、运行时纹理类型、所有 renderer/material-slot 绑定以及 ST。共享 ME 材质键可能指向不同纹理实例：逐实例导出，再由各绑定引用对应文件，不能默默只取 Primary。null、非纹理属性、非二维纹理及超过 16MP 的纹理会被拒绝。

导入前将新 PNG/JPEG 放入 controller 的 `texture_staging`，校验哈希，重新解析目标后提交。回读 ME TextureOverride 身份与 ST；不要把“写入命令成功”当成纹理方向、色调或人物卡保存成功。颜色图原样导出→导入→再导出可验证 GPU 色彩转换和 Alpha；数据图的导入解释仍由现有 ME loader 决定，需要针对属性验证，不能用颜色图通过的结果替代数据图验收。

## 3. 保留 KK UV 的校色

若目标是让衣物覆盖区的身体随穿脱隐藏，而非肤色校正，转到[ME：服装槽位驱动身体 UV 遮罩](../身体或其他模型制作方法/ME_服装槽位驱动身体UV遮罩与局部穿模处理_V001.md)。复用本章纹理读回接口，遮罩作为数据图处理；条件合成由穿戴状态驱动，不能用固定身体 ME 贴图覆盖代替。该专项也区分身体 UV 与内层衣物 UV，避免隐藏错误表面。

1. 保存 KK 身体原导出和当前脸部导出，取没有装饰、边缘、强阴影的平坦肤色样本。
2. 原模型未经转换的 RGB 参考图按既有 PS-to-KK 方法转换一次。游戏导出的 KK-ready 图不再经过该 LUT；法线、DetailMask 等数据图不参与颜色 LUT。
3. 从 KK 身体导出建立新的版本。只校正颜色基准或经验证的局部 UV 区域；保护 Alpha、UV 布局和本来需要的纹理细节。单纯肤色差异不需要重新采样、抹平细节或改模型。
4. 高光单独匹配。原 FX 的参数与 KK Shader 参数未必同义，不能数值照抄。以原模型反光特征和已验收的头部在同一游戏环境中的表现共同判断。
5. 应用后确认未改头部、头发、帽花、服装、renderer 开关及几何。检查颈部、肩部、手臂、膝部等衔接，并取得用户视觉确认。

将 SpecularPower 设为 0、统一 ShadowColor、调整 DetailNormalMapScale 都不是默认通用修复。只保留本次对照试验实际需要的改动。

## 4. 保存与重载

身体 Character ME 行使用 `ObjectType=4, CoordinateIndex=0, Slot=0`。纹理写入人物卡 TextureDictionary，高光等浮点值按 ME 的字符串格式保存；新增覆盖的 ValueOriginal 来自真实回读。不要把身体覆盖写进 Accessory/Clothing 的七套坐标行。

现有 `runtime-card` 支持上述 Character appearance 的离线写卡。头模 `me` 适配器仍有 head-region 限制；身体现场操作使用新 texture transfer 客户端与现有 ME 标量接口，不能把身体配方误称为可由 head-only `me apply` 重放。保留原始 profile/模板卡，输出新卡。

保存新候选卡后，使用已授权的原生后台 `load-card` 重载，确认无需补写 ME 即可恢复。用户明确要求自行读卡时再由用户操作；后台接口不属于鼠标/UI 控制。存在身体穿脱遮罩时，ME inventory/导出检查完成后须再次原生重载，最终状态切换验收期间不再插入 ME inventory；详见遮罩章节第 5 节。不能在加载后补一次热重放来掩盖卡内遗漏。

ME 人物卡覆盖与原生 zipmod 是不同交付物。该工序没有改 bundle 时，不能声称身体贴图已写入 zipmod。

## 5. 绘麻已验收案例

详细配方、验收和持久化证据见 [第 46 阶段](<WORK_DIR>/sakuraba-ema-koikatu-port/46-body-head-material-match-20260907-v001/README.md)。

原模型身体参考主色 `(249,235,238)` 经既有 LUT 后为 `(240,235,234)`，现有脸部主色为 `(245,239,238)`。KK 身体运行时主色是 `(255,231,223)`；在导出图上执行 RGB 位移 `(-15,+4,+11)`，保留 KK 布局、细节与 Alpha。高光 SpecularPower 从 `0.203` 改为 `0`，与当前脸部一致；其余参数和 DetailMask/法线保持。用户于 2026-09-07 回复“通过”。以上数值只适用于本次模板卡与贴图。

控制器实测覆盖 RenderTexture、Texture2D、共享绑定及颜色图往返。身体主图原样导出/导入/导出像素差为 0，Alpha 完全相同；撤销恢复无覆盖状态。过期 inventory、错误 digest、缺少颜色空间、歧义目标、浮点属性冒充纹理和错误导入哈希均被拒绝。最终卡状态以阶段报告为准。

## 6. 脸部与素体统一：卡列尼娜 v6／v7 案例（2026-09-26）

### 6.1 先统一着色，再判断接缝来源

本例保留目标脸部主贴图与 UV 特征、KK 原生身体 UV 及原生合成身体主图。用户要求头身一致，因此将 `Face_` 与 `cf_m_body` 都设为 **KKUTS**，然后统一实际支持的基础色、两级阴影、法线参与、高光和边缘光参数。统一 Shader 不等于将脸部图复制到身体，也不等于重排身体 UV。

应用顺序：备份当前卡及实际材质 → Shader → 保留/核对各自贴图及 ST → 支持的颜色/浮点参数 → 保存候选 → 原生重载 → 头颈正侧背与身体穿脱检查。每次变更重新 resolve，使用同一次响应的 inventoryId 与 selectionDigest；材质 ID 不能跨读卡硬编码。

本例 v6 参数摘要（仅为本角色已应用配方，不是所有皮肤默认值）：

| 属性 | 脸部与身体共同值 |
| --- | --- |
| Shader | KKUTS |
| BaseColor / Addcolor | 白色 |
| 1st_ShadeColor / 2nd_ShadeColor | 白色，取消额外分级压暗 |
| Use_BaseAs1st / Use_1stAs2nd | 1 / 1 |
| Set_SystemShadowsToBase | 0 |
| Is_NormalMapToBase / ToHighColor / ToRimLight | 0 / 0 / 0 |
| DetailNormalMapScale / DetailMaskScale | 0 / 0 |
| HighColor_Power / MatCap / RimLight | 0 / 0 / 0 |
| SpecularPower / SpecularPowerNail / rimV / rimpower | 0 |
| GI_Intensity / Unlit_Intensity | 0 / 1 |
| Is_LightColor_Base | 1 |
| 1st step / feather；2nd step / feather | 0.5 / 0.3；0 / 0.3 |

完整值见 [v6 配方](<WORK_DIR>/karenina-ember-generic-clothing-20260925-v001/40-runtime/face-body-me-v001/unified-profile.json)。原生皮肤颜色来自该角色目标颈部色样；不要将案例 RGB、强度或 Shader 名机械套用到其他模型。v6 消除了身体原有橙褐色硬阴影，但用户随后指出斜侧脸仍有斑块，因此 v6 的阴影修复不是最终结论。

### 6.2 残留斑块及后颈圆弧色带：区分 ME 与后处理 AO

用户的斜侧近景暴露鼻周、脸颊、下颌斑影及后颈圆弧色带。本例对照结果：

1. 原脸部主图不含对应多边形斑块；纯蓝 DetailMask 替换及重载未消除异常。不能把“蓝色”直接解释为所有 Shader 的无阴影通道。
2. 调整剔除/受光、Renderer 投影、细节法线与液体遮罩，以及纯色 MainTex 诊断，均未消除后颈色带。诊断图与无效参数试验最终撤回。
3. 通过现有 `KKLiveLightingPresetsV001` 接口临时关闭 PPE `Ambient Occulusion / Ambient Occulusion Enable`，斑影和后颈色带消失；恢复 AO 后异常可通过局部材质处理规避。这支持本例异常来自 AO 后处理参与，而非证明颈部接口顶点错误。
4. 恢复本轮原始卡、全部原贴图及 AO 开启状态，仅将 `Face_` 的 **Render Queue 从 2450 改为 2501**，本机画面中的脸部斑影和后颈色带保持消除。此项随 ME 存入 v7 卡；身体继续 KKUTS，未全局关闭 AO。

Render Queue 2501 是本机 KKUTS/PPE 组合下经对照验证的规避方法，不是修改脸部法线或修复所有 AO 算法。它改变材质在渲染/深度相关流程中的参与，必须检查眼睛、嘴部、眉睫、透明头发、衣领的遮挡和排序；其他 Shader、AO 模式、景深/深度效果及 Studio 要分别验证。不要承诺“所有场景绝对无阴影”，也不要用这个方法掩盖确实存在的几何缝隙。

后颈处理先分别排查纹理色差、Shader 参数、法线以及 AO。保持已验收的官方颈部接口顶点与接缝形状不变；确有法线/纹理问题才回到相应工序。本例后颈平滑由消除 AO 色带实现，未重算法线、重新切割或涂抹原图。

### 6.3 保存、状态及案例证据

- [v6 统一材质记录](<WORK_DIR>/karenina-ember-generic-clothing-20260925-v001/40-runtime/face-body-me-v001/STATUS.md)：原生重载与全装→半脱→脱下检查，脱下恢复完整四肢。
- [v7 原因排查及交付记录](<WORK_DIR>/karenina-ember-generic-clothing-20260925-v001/40-runtime/face-detailmask-v001/STATUS.md)、[采用项及纹理保持检查](<WORK_DIR>/karenina-ember-generic-clothing-20260925-v001/40-runtime/face-detailmask-v001/preservation-check.json)。ME TextureDictionary 的编号可能在存卡时重排；比较绑定解析后的图像内容，不以 TexID 变化判断换图。
- [斜侧脸重载效果](<WORK_DIR>/karenina-ember-generic-clothing-20260925-v001/40-runtime/face-detailmask-v001/reload-face-oblique.png)、[后颈重载效果](<WORK_DIR>/karenina-ember-generic-clothing-20260925-v001/40-runtime/face-detailmask-v001/reload-back.png)。
- v7 已双目录交付并完成 Maker 原生重载；AO 恢复开启，未新增插件，未改 zipmod/几何/UV。最终采用的新增项只有脸部 Render Queue。用户要求将方法收录为参考；这不扩大为未测试的 Studio、冷启动或任意光影环境验收。
