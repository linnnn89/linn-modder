# KKLive ME：局部校色与参考卡材质试调 V001

日期：2026-09-06。适用于已有正常模型与部署包，只需纠正颜色、透明度、阴影或高光的材质迭代。沿用 [后置材质颜色转换与 ME 回放 V002](极速构建器_后置材质颜色转换与ME回放_V002.md) 的目标匹配、差异回放与状态分层，不重复 P0–P5、FBX、Unity、ExactMaterial 或 zipmod 构建。

## 1. 先区分恢复与试调

| 任务 | 输入与执行 | 完成依据 |
| --- | --- | --- |
| 恢复已验收效果 | 读取该模型的已接受贴图/参数配方，精确匹配后仅写差异；相等即 NOOP | 回读通过，并保留原验收范围 |
| 新视觉试调或增强 | 明确参照部位/人物卡、限定材质与参数，另存版本，在当前游戏小范围对比 | 回读通过后仍须用户接受本次效果 |

“回放当前值”不是新增阴影/高光，也不是自动还原 Blender/MMD 的全部艺术效果。通用的是执行协议，不是某套衣服的 RGB、Shader 或丝袜参数。只有当前 Shader 与控制器公开支持的属性才可写入。

## 2. 固定入口与稳定目标

既有工具入口：

- 极速入口：`tools/clothing-sb3-packer/fast_pipeline_r048/run_candidate_iteration_v001.py`。
- ME 外观引擎：`tools/clothing-sb3-packer/deps/KKCharaMainTextureReplayV001/appearance_v001.py`；游戏侧通过已部署的 KKLive ME 离线控制器通信，不用 UnityExplorer。
- 颜色转换：`tools/headmod-sb3-packer/PS_to_KK_Color.cmd`。

每轮用新 inventory 解析角色、坐标、原生衣物槽、稳定材质名、对象根与声明的 Renderer 绑定集合，再取得本轮 materialId/选择守卫。不要硬编码上轮运行时 ID，也不要仅凭模型前缀向所有材质写入。全装和半脱的合法绑定均需匹配；多 Renderer 或多材质本身不是袜子错误。

先持久保存 before-state：Shader、公开属性、贴图来源或可恢复文件、ST、ME override 存在性及绑定身份。控制器最近 20 条撤销记录不是长期备份。恢复时只还原本轮范围，并拒绝覆盖用户之后的冲突修改；没有完整纹理备份不能承诺跨 Shader 的完整一键恢复。

## 3. 同材质局部色差：先确定共享范围

前胸、背面、蝴蝶结可能共用一个材质。修改 BaseColor、Shader 或整张图会同时影响共享部位；只需前胸匹配背面时，应在原始颜色图上编辑前胸对应 UV，保护背面、蝴蝶结、边饰和其他区域。

最小步骤：

1. 固定待比较部位、相机与光照，确认目标材质及共享对象。对照图像应尽量使用同一种截取方式；截图 RGB 受光照和后处理影响，不直接当源贴图 RGB。
2. 复用已有网格/UV 选区数据，包含真正显示的层；扣除共享 UV 的保护区。发现选区漏层只修选区，不据此推断模型法线或骨骼损坏。
3. 从只读原始 sRGB 主图产生新衍生图。只调选区 RGB，可向内羽化，保留 Alpha、尺寸、UV、ST 和选区外像素。
4. 对这张新源色图运行 CMD **一次**，再通过 ME 只写目标 MainTex。已经转换的同源结果直接复用，不对 KK 色图叠加转换。
5. 回读目标绑定、贴图身份与 ST；核对保护区、其他材质和体型未变，再请用户比较前后效果。

色调问题已经明确时，不重启骨骼、权重、法线、整套 Shader 或模型重建调查。确需诊断时一次只改变一个变量，例如临时白色主图与当前 Shader 对照；保存基线并及时还原，不把诊断色或无效 Shader 试验带进最终配方。

## 4. 参考人物卡：提取材质，不替换整个人物

离线读取参考卡的 ME 数据，明确坐标、源槽位、材质名及 Shader。建立源→当前目标的逐属性映射，只复用语义兼容、当前 Shader 支持的浮点/颜色/关键字/queue 与纹理依赖。参考卡的坐标或槽位可以不同，不能直接作为当前目标 ID。

- 不加载整张参考人物卡覆盖当前角色、体型、衣物或原有 ME 配置。
- 不因同为丝袜而复制另一模型的 MainTex 图集；源 UV 不同会错贴。先保留当前模型自己的 MainTex/ST。
- MatCap、mask、normal 不是待转换的原始主颜色图，不走 `PS_to_KK_Color.cmd`。已经在游戏参考卡内使用的纹理按验证后的原字节复用。
- 更换 Shader 需先写 Shader，再恢复依赖贴图/ST，最后写该 Shader 支持的非贴图属性；只调数值时保持 Shader 和纹理不变。
- 阴影、高光、MatCap 可以作为新试调，但参考参数不是适配证明；按该目标效果单独验收。

## 5. 樱庭绘麻前胸 v004：已验收案例

用户在本次对话明确“验收通过，补充 skill 和文档”。验收范围是前胸 v004 与背面色调一致的当前效果，不自动扩展为袜子新候选、其他姿态/角色或冷启动验收。

| 项目 | 本例记录 |
| --- | --- |
| 精确目标 | `chaF_001`，坐标 0，slot 0/top，`ct_clothesTop`，`Mt_SakurabaEma_Clothes01` |
| 保持的 Shader / queue | `Shader Forge/main_opaque` / 2450 |
| 绑定 | 全装与半脱共 2 个绑定；本次仅写此材质的 MainTex |
| 选区 | Collar 的 407 顶点层，344 个前侧三角形；排除背面、侧面过渡及 ChestRibbon UV |
| 原图颜色调整 | 内部 RGB `(25,32,44)` → `(110,118,128)`；增量 `(85,86,84)`，边缘向内羽化 |
| 变更像素 | 24,840 个源图像素；4096×4096 尺寸与 Alpha 保持 |
| 保护结果 | 转换后选区外与原转换结果逐字节相同；背面、蝴蝶结、其他材质、身体/脸参数不变 |

这些 RGB 与选区身份是本例参数，不是通用默认。v001/v002 曾漏选实际暗面层，v003 仍偏暗偏蓝，均不作为本次接受资产。局部源色调整解决本例色调，不证明所有色差的根因都是主图，也不建立法线/骨骼错误结论。

本例文件根目录：

`tools/clothing-sb3-packer/fast_pipeline_r048/qualification/runtime/ema-me-chest-socks-trial-v001`

相对此根目录的复用与证据：

- `Clothes01_FrontCollarLift_sRGB_v004.png`：局部源色衍生图。
- `Clothes01_FrontCollarLift_PS_to_KK_v004.png`：已转色的接受主图；SHA256 为 `F5D0D39CCE43EAE9393D58558C05755DB061CBC591D119CD91234FC1AA932E5E`。
- `collar-uv-mask-data.json`、`prepare-collar-texture.ps1`：本例选区与颜色制作实现。
- `apply_collar_texture.py`：本例精确匹配、MainTex 写入及保护项回读实现。
- `collar-local-texture-v004/` 下的 `receipt.json`、`texture-audit.json`、`before-inventory.json`、`after-inventory.json`：当时执行证据。执行回执的 pending 状态是当时事实，不篡改为当时已通过。
- `accepted-front-collar-v004.json`：本次用户验收记录，固定具体资产、前胸范围及未自动注册 profile 的状态。
- `CURRENT_TRIAL.json`：当前指针与范围；验收记录与执行回执共同解释状态。

下面是 v004 的历史制作/试写命令。准备脚本使用 **Windows PowerShell 5.1（powershell.exe）**；其内部调用 CMD 一次，不能在外面再转一次：

```powershell
$trialRoot = 'tools/clothing-sb3-packer/fast_pipeline_r048/qualification/runtime/ema-me-chest-socks-trial-v001'
& 'C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe' -NoProfile -ExecutionPolicy Bypass -File "$trialRoot/prepare-collar-texture.ps1" -Variant v004
& '%LOCALAPPDATA%/Programs/Python/Python312/python.exe' "$trialRoot/apply_collar_texture.py" v004
```

**已有 v004 文件和回执时不要重跑以上命令。** 两个脚本拒绝覆盖，且试写脚本不是重复回放接口；不要删回执或旧图强行重跑。之后同源部署应复用已转换的 v004 图，在新的材质参数/profile 衍生中固定来源，再走 V002 的 `--materials-only` 差异回放。新试调才建立新版本及其选区/参数，不能把未支持的 variant 名称直接传给旧脚本。

## 6. 同轮袜子参考候选与验收边界

参考卡：`<KK_GAME_ROOT>/UserData/chara/female/Koikatu_F_20260814202122598_春野 千佳.png`。

源为坐标 0、slot 5 的 `afu_panst_full_gray`；当前目标是 slot 6 的 `Mt_SakurabaEma_Socks_P1_Provisional`，使用 `KKUTSalpha`。提取数据位于 `<WORK_DIR>/sakuraba-ema-koikatu-port/material-reference-chika-readonly-20260906-v001/reference-hosiery-me.json`。

已做的候选试调记录在上述 trial 根目录的 `socks-reference-properties-v001/receipt.json` 与 `socks-reference-matcap-v001/receipt.json`：数值差异实际写入 10 项，另外原字节复制 `MatCap_Sampler` 和 `Set_MatcapMask`；保持绘麻自己的 MainTex 与 UV/ST，不复制参考卡异 UV 的整条丝袜主图。本次前胸色调验收不为这些袜子候选新增视觉通过状态。

## 7. 接入与快速复用

普通恢复只读取当前 profile、精确材质配方、已有转换结果及必要回执；不重读整套合同，也不重新导出没有变化的模型。缓存可复用源图转换结果、接受的选区、材质映射、Shader 支持参数与基础包；每次只重新解析会变化的运行时 ID 并写差异。

接受后保留具体材质的来源、版本、绑定、转换身份和用户验收范围。将新贴图纳入极速 profile 时必须创建符合现有 schema 的参数衍生并完成真实回放，不能把本例临时脚本改名当作通用 `appearanceProfile`。

本次发布补充流程与入口，不表示 v004 已自动接入某个极速 profile。当前效果属于游戏内 ME 覆盖加可复用文件，未写入 zipmod、未保存人物卡；这些持久化操作需要各自的任务与结果。通用构建器的材质恢复、新的视觉增强、用户验收和持久化继续分开记录。
