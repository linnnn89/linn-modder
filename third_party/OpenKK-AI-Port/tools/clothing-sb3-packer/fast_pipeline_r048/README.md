# R047：辅助骨仿射路径与动态组件兼容

从 R042 独立派生，旧发行未修改。P5 将植骨根映射到固定的仿射 helper，将动态根及碰撞／排除／参考对象路径映射到 helper 下原物理骨，保持数值参数不变。只有声明的直接父子关系可使用 `implantRootPath`，禁止把 helper 本身作为模拟起点。组件构建、独立进程重开和实际项目重新导出分别留证。

动态衣物作业必须通过 `p3Dynamics` 固定 `kkchara.p3-dynamics-handoff.v1`，设置 `runtime.dynamicBoneRequired=true`；P3/P5 根集合须完全一致。无交接、漏链或零组件失败。现有静态作业保持兼容。

配套 P3.5 V003 在显式 `sharedRigIndependentPalettes=true` 和 `requiredRigBoneNames` 下，保留正常／半脱联合骨链，允许两状态拥有独立正权重骨骼表。源骨架静止矩阵及导出蒙皮仍分别验证。通过显式 `exportMaskModifiers` 应用内存副本的 Mask，源文件不改写；`exportMetadataGroups` 仅移除无骨骼／修改器引用的审阅分组。

当前为离线实验候选发行；游戏动态、碰撞和视觉验收另行记录。旧章节中“仿射路径仅允许零动骨”的限制由本版取代。

## 继承的 R042 能力

本版本从 R041 独立派生。R041 保留原目录，另有备份包；SB3 程序不变。

在 P4 candidateAuthority 中显式声明 `bindSpacePolicy: P0_NATIVE_BIND_REFERENCE_PRESERVING_V001`。
使用同一份 `nativeRigSources.nativeCapture` 的 `currentRootMatrix` 作为参考姿态、`bindPose` 作为身体原生绑定空间。原始 P3/FBX 保持可编辑和贴合外观；构建时在法线及切线准备完成后换算存储坐标及绑定矩阵。非素体皮肤骨保留原始绑定，原生及辅助骨架层级不变。

每个顶点满足 `sum(w*R*B_new)*v_new = sum(w*R*B_old)*v_old`。权重及骨骼索引不归一化、不裁剪；UV、颜色、三角索引逐字节保护。法线和切线使用已通过游戏实验的方向换算，重新计算包围盒。奇异矩阵、来源不符或保护数据改变均报错。当前仅支持已声明 STATIC_BASIS_ONLY 的运行时网格；编辑源的形态键保留。

常态与半脱分别编码，保持一个 Maker 槽位。同槽共享骨架总数量没有 255 限制；SB3 的单个导入绘制网格使用紧凑骨骼表，超过该输入格式容量时应使用同槽多渲染器分区。不得为通过检查而删骨或截断权重。R042 继承 R041 的分区能力，并将单渲染器检查前置；345 骨骼共享上衣骨架是回归样例。

重新构建用新版 `run_candidate_iteration_v001.py`；只选择改变的槽位，复用已验证包的其他槽位。材质已在角色卡中验收时禁用旧 postMaterial 配方，部署保留当前 ME/角色状态。资格证据见 `R042-QUALIFICATION.md`。

以下为继承的通用接口说明：

# KKChara P3 To Zipmod Fast Pipeline V001

## R032：Maker 资源与配饰骨架输入修复

完整输入说明：[资源名称、骨架祖先及部署校验](../../skills/build-koikatu-model-port-pipeline/references/builder-input-runtime-gates.md)。本修订保持实验候选状态，旧发布不改写。

衣物 recipe 根据当前模板派生 `maker.mainData`。打包前从最终 bundle 的资源容器验证每个 MainData 唯一对应 prefab GameObject，包含复用 bundle；失败报 `MAKER_PREFAB_REFERENCE_INVALID` 并列出实际资源名。

普通单根配饰按 P3.5 回执的根骨名称导入，复用完整 FBX 祖先世界矩阵算法；`importFrames` 数字不再决定根骨，不能漏掉 Armature 的坐标变换。中性 Renderer host 仍保留。P4 保存前及最终重开逐骨检查 `inverse(hostWorld) * boneWorld * bindpose = Identity`（Unity 列向量），容差 `1e-5`，失败报 `ACCESSORY_REST_SKIN_NOT_IDENTITY`。源模型、网格、权重、bindpose、P5 动骨根与 Maker 旋转参数不变。

这是 P3/P3.5 → P4/P4.2 → Bridge V008 → P5 → 可选 ExactMaterial → Sideloader Zipmod 的单命令、失败关闭流水线。它只在本目录写入新缓存、索引、证据和发布物；旧工程、冻结 Blend/FBX、Donor、模板与既有接受证据均只读。人物卡和 Headmod 不属于本产品。

生产资格以新建的 `release-manifest-v001.json` 为准。`release-manifest-v001.template.json` 永远只是 `NOT_RELEASED_PENDING_QUALIFICATION` 模板，不能当作 READY，也不会被资格流程覆盖。公开 BUILD/PREFLIGHT 在 READY 缺失、状态不符、机器 Schema 不符、公开入口/Job Schema/依赖清单/资格证据 pin 不符，或递归发布文件闭包漂移时都会在构建分发前失败；BUILD 还会在公开发布前再次验证同一个 READY manifest SHA 和闭包，并把 manifest、公开入口与 Job Schema pin 写入成功收据。INDEX_INITIALIZE 与内部 QUALIFY build 保持 pre-READY 可用。

## 公开命令

### 运行时空骨权重门禁（2026-09-05）

候选 recipe 检查 normal/half 全部正权重辅助骨的移植覆盖，不再只检查新增骨或靠 `cf_` 猜原生身份。既有缺失植骨也会在生成 recipe 前报告；显式 legacy 的 `NOT_CHECKED` 不冒充 PASS。

迭代 profile 可配置 `postSkinAudit`（`enabled/character/coordinateType/rendererPrefix/targets:[{name,vertexCount?}]/includeGeometry/timeoutSeconds`），部署确认热加载后、ME 前只读检查实际绑定。正权重 null、角色外骨、越界下标、缺根骨、非法权重会阻断后续材质阶段；磁盘已部署的事实仍保留，不伪称回滚。没有部署/游戏待加载为 pending，旧 profile 未配置为 `NOT_CONFIGURED`。材质-only 不重复此阶段。

`python run_runtime_skin_audit_v001.py --profile profile.json --output 全新目录` 可独立检查当前加载模型，不改游戏状态。示例 `qualification/runtime-skin-v001/ema-readonly-profile.json`。PASS 仅是同帧骨骼绑定，不是动作/美术/包身份/视觉验收。

P3 已证实空骨权重修复使用独立 `../KKCharaP3NullWeightRepairV001`，只输出新 Blend + fresh verify，停在 `HANDOFF_REQUIRED`；不自动删固定骨名或在 P4/P5 补偿。完整说明：`<OPENKK_ROOT>/Standard_process/身体或其他模型制作方法/极速构建器_运行时空骨权重检查与P3受限修复_V001.md`。

### 原生骨架坐标修复与跨槽复用（V004，2026-09-05）

运行候选的 `candidateAuthority.rigCoordinatePolicy` 默认是 `NATIVE_SEMANTIC_V004`。P4 保留源 FBX 几何与辅助骨世界坐标，原生骨采用当前人物捕获的完整矩阵，不再额外镜像几何而保留原来的左右权重。全装、半脱共用同一原生 rig；既有半脱默认 `REUSE_NORMAL_VERTEX_MAP` 不变。类别不支持半脱时不创建伪半脱 Renderer。

项目只配置以下两种原生权威之一：

- `nativeRigAuthority`：与当前 normal FBX/preparedSkin 匹配的已固定权威回执；
- `nativeRigSources`：`nativeCapture`、`p2Report`、`p3Manifest`、`rootFrameworkCatalog` 四个 `{path, sha256}`，以及可选 `frameworkPrefab`。构建器内部根据当前候选 receipt/slot 自动生成新权威并进入 V004，无需对话逐槽制作矩阵 TSV。

槽位由实际 `makerSlot/makerCategory` 解析，不硬编码角色名或 `skirt/co_top`。`frameworkPrefab` 仅提供未加权 `cf_j_root` 框架，不是目标衣物 prefab，也不能替代人物体型或原生骨矩阵。缺失 native 参数、P0/P2/P3 来源不一致、旧权威与新 FBX 不匹配均在构建早期报错，不静默回退。重新导出时若声明了 sources，构建器重新派生所需权威；不能沿用旧 FBX 的 derived pin。

历史 source-FBX 路线只允许显式 `LEGACY_SOURCE_FBX_V002`，用于原先独立验证过的坐标合同，不是新衣物的默认值。V004 坐标算法、源顶点/三角形验证和原生骨原点检查属于通用构建器；项目只需要参数与既有输入，不应重新刷 P3 权重或按截图交换左右骨名。

### 原生骨与辅助骨之间的无损矩阵桥接（V005）

存在原生骨→辅助骨边界时，构建器自动使用 V005：每处边界插入一个未加权 `__kk_aux_affine__<原辅助根名>` Transform，用两层 TRS 无损表达原局部仿射矩阵。几何坐标策略仍为 V004，不改变原辅助骨名称、蒙皮骨序、权重和源世界矩阵。没有辅助边界的槽位继续 V004；已接受且未重建的 Bundle 原字节复用。

P5 仅在本轮生成的映射中把植骨源改为 helper，目标原生父骨、owner、植骨数量不变；原映射与项目种子只读。helper plan 与派生映射保留在构建证据内。当前只资格化 `expectedDynamicBoneCount=0`；有辅助 helper 且非零动态骨时提前报 `AFFINE_AUX_DYNAMIC_ROUTE_NOT_QUALIFIED`，不擅自改动态骨根或物理语义。矩阵、fresh reopen、动作数值检查仍使用 0.001 容差，不以最近 TRS 近似替代剪切。

### 通用非生产游戏测试候选入口（2026-09-05）

正式 `release-manifest-v001.json` 尚未发布；不能把 Exusiai Top 单槽性能或用户部署授权冒充为“两次完整九槽各 ≤120 秒”的正式 QUALIFY。缺 READY 时，旧公开 BUILD/PREFLIGHT 继续拒绝执行。

已明确授权的项目游戏测试使用独立实验发布 `runtime-test-release-v001.json` 和通用入口，不依赖 Exusiai 名称、GUID、热加载配置或基准收据：

```powershell
python tools/clothing-sb3-packer/fast_pipeline_r048/run_runtime_test_v001.py --request E:/absolute/project/runtime-test-request.json --preflight
python tools/clothing-sb3-packer/fast_pipeline_r048/run_runtime_test_v001.py --request E:/absolute/project/runtime-test-request.json
```

请求模板是 `examples/runtime-test-request.template.json`。请求固定一个原有 V1 pipeline job，并单独记录明确用户测试授权、来源任务、测试目的、已知视觉问题及 `p3FinalVisualAccepted=false`。模板占位值不可执行；不要复制 Exusiai 的模型、Maker、材质或包身份。

支持多个项目、多槽 `ALL_SLOTS_FRESH`，以及有合法基准时的 `CHANGED_ONLY_REUSE_RECEIPT_V001`；新六槽项目不需要旧包。每槽仍须真实 R005/R006 导出的 V004 P3.5 delivery receipt、normal/half FBX、一套 rig、P4 job seed、P5 job seed、完整材质源映射和 Maker 配置。`p3Authority.status=ACCEPTED_P3_5` 在这里仅表示机器验证通过的 P3.5 交付，不能由项目伪造，也不表示 MMD/最终 P3 视觉已验收。仅有 Blend/对象清单不是可执行输入；本入口不负责制作模型、转移半脱权重或绕过 exporter。

Pipeline job 使用 `execution.operation=BUILD`、显式 `deploy=false`、完整 ExactMaterial；`releaseQualification=false`（或省略）。`execution.maxSeconds` 是真实的构建超时预算，例如多槽测试可声明 1200 秒，不承诺所有槽位 120/180 秒完成。`paths.outputDirectory` 必须是工具根内全新目录，cache/index 也在工具根内；索引自动增量同步，缺失/过期时完整重建并计时。`--preflight` 不构建、不部署、不新建输出目录。失败必须更换输出目录。

构建复用同一个核心，完整保留输入/依赖、P3.5、stateRig、材质、P4/P5、序列化、冲突、fresh reopen 和失败回退校验；入口及核心均在发布前重验实验发布 pin。核心收据、结果及 `runtime-test-result.json` 均记录 `productionAuthority=false`、`runtimeTestCandidate=true`、`p3FinalVisualAccepted=false`、`gameVisibleProven=false`。唯一候选终态为 `PASS_FAST_PIPELINE_RUNTIME_TEST_CANDIDATE_NOT_ACCEPTED_V001`，不是正式 READY。实验发布源码漂移会关闭入口，由构建器任务另发新版本；项目任务不得修 pin 或源码。

本入口不部署、不热刷新、不修改游戏/卡片。成功候选之后，由项目独立执行已授权的进程门禁、GUID/list/bundle 冲突检查与可恢复原子部署；不要反向把部署授权改写成此入口的 `deploy=true`。

### 已授权的 Top 热迭代快捷入口（2026-09-04）

当前项目的普通重复执行只读 `qualification/jobs/exusiai-top-hot-iteration-v001.json` 及其输入参数，不重复审阅本 README 或 Unity/SB3 源码。命令：

```powershell
python tools/clothing-sb3-packer/fast_pipeline_r048/run_hot_iteration_v001.py --profile tools/clothing-sb3-packer/fast_pipeline_r048/qualification/jobs/exusiai-top-hot-iteration-v001.json
```

这是用户显式授权的内部 qualification 构建＋热部署入口，不是公开 BUILD 的 READY 资格声明。每次新建输出目录，现有已接受 P3 Top normal/half 均重新导出 FBX，保留完整 ExactMaterial，其他 8 槽复用成功基准；计时包含首次/过期索引重建、构建、备份、部署和热刷新。实际修改 P3 输入后，仍需按原参数合同更新对应输入 pin/权威，不能绕过输入变更校验。

仅允许固定游戏路径的一个 Koikatu 进程、固定 SHA 的已启用 Sideloader 热加载版本、Ctrl+F6 和无额外未索引 mods 目录。原 `deploy_v001.py` 关游戏门禁保持不变；新入口使用 Windows 原生进程查询，不依赖 psutil。游戏应停在 Maker，加载 `Exusiai NCV - Top (Normal + Half-Off)`。

只替换同 GUID 且 Maker ID/Bundle 身份不变的本项目包；外部冲突拒绝。旧包按原相对路径备份至 `<OPENKK_ROOT>/runtime-backups/exusiai-hot-zipmods`，不留在仍会被递归扫描的 `mods/_Quarantine` 内。源包保留；落盘失败会回退。触发刷新后出现错误不自动反向刷新；记录新包和备份位置，供明确恢复。已落盘同 SHA 的重试只刷新，不重复移动。

结果为每次目录的 `hot-iteration-result.json`、`hot-deploy-result.json`。`gameVisibleProven` 永远不由注册表日志推断；Ctrl+F6 摘要先于异步材质恢复，入口额外观察 2 秒即时错误，但仍需用户确认视觉结果。已发现 MaterialEditor 3.5.0.2 与当前热加载插件的四参数 `LoadData` 恢复接口不匹配；出现此警告必须报告 `RELOADED_WITH_MATERIAL_OR_DYNAMICS_RESTORE_FAILURE`，不能用摘要中的 0 failures 掩盖。不擅自升级游戏插件或重启游戏。

仅调试已成功包的部署阶段时，可加 `--existing-benchmark-result <已有 benchmark-result.json>`；该模式不计为新鲜 P3 导出测试。异常退出遗留 `.hot-iteration.lock` 时，先核实原命令已结束，再移除这个明确的锁文件，禁止盲目抢占。

### 原公开 BUILD 入口

```powershell
python tools/clothing-sb3-packer/fast_pipeline_r048/kkchara_p3_to_zipmod_fast_v001.py `
  --job E:/absolute/path/to/job.json
```

公开 Job Schema 为 `kkchara.p3-to-zipmod-fast-pipeline-job.v1`，机器 Schema 位于 `schema/kkchara-p3-to-zipmod-fast-pipeline-job.v1.schema.json`；发布 manifest Schema 位于 `schema/kkchara-p3-to-zipmod-fast-pipeline-release-manifest.v1.schema.json`。运行时严格拒绝这些 Schema 中所有 `additionalProperties: false` 边界的未知字段。所有输入文件都以 `{path, sha256}` 固定；运行时会重新验证路径、字节和 SHA-256。示例中的 `_replace`、`ABSOLUTE/PATH` 与全零哈希是故意不可执行的占位值。

## 操作

| `execution.operation` | 结果 | 进程 | 部署 |
|---|---|---:|---:|
| `INDEX_INITIALIZE` | 完整扫描已安装 Zipmod，建立 SQLite 身份索引和 NTFS USN 游标 | 0 | 否 |
| `PREFLIGHT` | 验证 Job、输入 pin、P3.5 接受收据及 R006 权威 | 0 | 否 |
| `BUILD` | 构建一个全新 Zipmod、收据、性能和证据闭包 | Blender 0/1、SB3 1、Unity 1 | 默认否 |
| `QUALIFY` | 测试、负例、fixture、两次真实九输出构建并在最后发布 READY | 每次构建同上 | 强制否 |

成功 BUILD 的总终点为 `PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_V001`。失败绝不会部署；普通 BUILD 在公开终点前不会把本次 Zipmod 作为成功交付。失败收据会指向一个独立、不可覆盖的诊断目录，其中保留已有的日志、报告、运行时 Job 和常驻 SB3 脚本，不复制大型中间 Bundle。QUALIFY 的原子回滚范围是 benchmark、qualification authority 与 READY 等资格权威；其内部 `deploy=false` fixture/real-build 候选输出是诊断工件，晚期失败后可能保留，但不能据此宣称 READY。

## 首次索引与冲突分配

先填写并运行 `examples/index-initialize-job.template.json`。首次完整索引不计入后续 120 秒 BUILD 窗口。索引只读取 manifest 和 Maker CSV 等身份成员，不解压数百 GiB 的 AssetBundle payload；记录：

- manifest GUID、Mod 名、作者、版本；
- Maker `(Category, ID)`；
- Bundle/Asset 身份，包括共享 Bundle 的多个材质、纹理、ShapeAnime、NormalData、mask 与 thumbnail 字段；
- 归档路径、大小、时间、NTFS file reference 和 USN cursor。

CSV 解析支持真实安装库中的 UTF-8、UTF-8 BOM、CP932、GB18030 和带 BOM UTF-16，以及标量、逗号填充和带 legacy metadata 的 authority rows。body paint、face paint、eyeline、pattern、layout 与旧衣装多资源列按审核过的字段关系提取；空白尾行不会伪造 ID，`0/null/-1` 不会变成 Bundle/Asset 冲突。

初始化后只消费 `modsRoot` 范围内的 USN 事件。卷变化、Journal 重建/翻卷、未知作用域记录或确实位于 `modsRoot` 内的危险目录 rename/delete 会要求重新完整索引；卷上其他目录的已证明越界事件不会使索引失效。

显示增量、稳定 GUID、Mod 名和各 Maker Category 的 List ID 通过 SQLite `BEGIN IMMEDIATE` 事务保留。默认 Mod 名是 `【openkk】<character><increment>`。稳定 GUID owner 是大小写折叠后的 author+character；后续 increment 沿用同一个 GUID。所有公开文件拒绝覆盖。

## BUILD 数据流与预算

1. 增量同步已安装索引，并事务保留身份/List ID。
2. 验证已接受 P3.5；内容缓存只命中完整、SHA 闭合的成功 construction slice。
3. 所有缓存 miss 在一个 Blender 进程内批量导出；全命中时 Blender 为 0。
4. 一个常驻 SB3 进程完成全部需构建的 P4/P4.2，并启动唯一 Unity。
5. 同一个 Unity 依次执行 Bridge V008 和 P5；完整模式保持驻留到 post-Exact 审计完成，跳过模式直接以 P5 fresh-reopen Bundle 为打包权威。
6. 完整模式由 SB3 在驻留窗口内逐材质执行 copy → save → reopen → rehydrate → apply → save → reopen，完成绑定/清理后保存最终 Bundle，并逐槽再做一次最终 fresh reopen；`SKIP_USE_RAW_P5_V001` 不加载 Exact 插件、不生成 Exact 命令或报告。
7. 完整模式由 Unity 对 post-Exact component/P4 payload 做最终 fresh reopen 审计；两种模式都在同一 Unity 进程内从 `identity.preview` 构建并 fresh-reopen Maker 缩略图 Bundle。
8. 生成一套带 `ThumbAB/ThumbTex` 的 Maker CSV、一个 Zipmod，并仅 fresh reopen 最终 Zip 一次。
9. 最后一次 USN 冲突同步通过后，事务提交；收据/证据先发布，`.zipmod` 最后原子可见。

单次 BUILD 的硬进程预算：Blender ≤1、SB3UtilityScript =1、Unity =1。`execution.maxSeconds` 覆盖依赖验证、增量索引、构建、打包和预发布门；资格构建固定为 120 秒。`performance.processCounts` 和各 stage 秒数写入性能收据。

普通项目循环默认采用参数执行合同：对话只读取当前 Job、变更槽位的 P3/P4/P5/材质/Maker 参数，以及显式声明的基准收据；不重复阅读 Unity/SB3 实现、完整 P0-P5 合同、教程/案例或发布资格证据。只有通用 builder/plugin/Schema/route/manifest 改变、合法参数触发硬失败、权威迁移或最终严格验收才进入完整合同审阅。

槽位级增量构建使用：

```json
"slotSelection": {
  "mode": "CHANGED_ONLY_REUSE_RECEIPT_V001",
  "changedSlots": ["top"],
  "baseReceipt": {"path": "E:/absolute/base.receipt.json", "sha256": "64_HEX"},
  "basePackage": {"path": "E:/optional/relocated/base.zipmod", "sha256": "BASE_PACKAGE_SHA"}
}
```

`basePackage` 仅在基准包安装/移动后用于定位同一 SHA 的字节，可省略。流水线逐槽比较当前 Job 与基准 Job；未变化槽位必须完全相等，并从成功基准包提取后重新核对 SHA/bytes。只有 `changedSlots` 进入 P3 缓存解析、P4、Bridge、P5/Exact；失败、部分、人工修改或 Exact 模式不同的基准不得复用。收据记录 `slotExecution.changedSlots/reusedSlots/reuseAuthority`，`performance.slotReuseSeconds` 记录复用耗时。

`dependency-manifest-v001.json` 固定 48 个实际运行依赖，包括 Blender/Unity/SB3 可执行文件、SB3 runtime/plugins、P3 producer release、P4 clothing/accessory generator、运行时插件、ExactMaterial 插件以及 Unity shader/ramp/implant schema 资产。每次非 INDEX Job 加载都强制重新读取并计算全部 48 项 SHA-256，不以同进程早先的 stat/cache 命中代替本次验证。

## 槽位合同

每个槽位必须：

- 选择 `CLOTHING`、`LOCAL_ROOT_ACCESSORY` 或 `ACCESSORY_CLOTHES`；
- 精确定义 `states.normal` 和 `states.half`；两者共享一个 `rigAuthority`；
- normal/half 共用一个 runtime rig 和一条 Maker entry；
- 提供 SHA 固定的 P4、P5 以及 P3/ExactMaterial 权威；
- 只在顶层声明 runtime 摘要：`parent`、`rootPolicy`、`implantCount`、`dynamicBoneCount`；可选 `dynamicBoneRequired=true` 表达本项目明确要求动骨，默认不强制；
- 使用 `exactMaterial.mode=FULL_EXACT_V003_R006_R007`。

`p3Authority.status=ACCEPTED_P3_5` 必须由 V004 READY 收据闭合 normal/half FBX 的路径和哈希。`REQUIRES_BATCH_EXPORT` 必须固定 source Blend、source authority、P3 seed、真实 slotId 和对象列表；同一 seed/state group 不可拆分。

### LOCAL_ROOT R006

`LOCAL_ROOT_ACCESSORY` 固定：

```json
"axisContract": {
  "p3": "R006_AXIS_NEUTRAL",
  "p4RendererHost": "IDENTITY",
  "runtimeRotationCompensation": [0, 0, 0]
}
```

P3 使用 `-Z Forward / Y Up` staging-copy 轴中和，P4 Renderer host 必须 Identity；禁止 ±90°、100/0.01 或 runtime rotation 补偿。public runtime 必须为 `SELF_CONTAINED_NO_IMPLANTS`、0 Implant；DynamicBone 可以为 0 或正整数，**无植骨不等于无动骨，也不强制所有配饰都有动骨**。

有动骨时须提供 SHA 固定的 P5 V2 `dynamicPlanJson/dynamicPlanSha256`，数量与 public runtime 和 `expectedDynamicBoneCount` 相同。owner 为 `N_move`，root 为其子孙；Collider、Exclusion、notRoll、referenceObject 引用均在 `N_move` 内。完整计划原样进入 P5 创建、prefab/Bundle 重开，以及完整模式的 post-Exact 校验；不删骨、不改权重，也不生成静态替代。实际 Transform 是否存在、组件 ABI、参数与引用由 P5 验证。

旧 `p5Normalization` 仅保留给源/目标均为 0 DynamicBone 的显式授权静态转换；存在非空动态计划或要求正数动骨时直接拒绝，不再清空计划来通过。动态配饰应提供新建的 self-contained P5 seed，旧输入只读。

修订说明与参数入口：[通用配饰 P5 动骨接入与无植骨策略修订 V001](<OPENKK_ROOT>/Standard_process/身体或其他模型制作方法/通用配饰_P5动骨接入与无植骨策略修订_V001.md)。实验候选发行 `runtime-test-release-v002-accessory-dynamics-r004.json` 保留 V002 ABI，不授予 READY/部署/游戏验收权限。资格夹具 `qualification/dynamic-accessory-p5-v001/run_fixture.py --run-id v003` 只生成全新合成样本：1/4 条加权骨链，真实 P5 build + 独立 Unity 进程重开；不是实际头发、P3、Bridge、ExactMaterial、Zipmod 或游戏验收。

消费已有 R006 P4 时，`acceptedP4` 同时固定最终 Bundle 和顶层 `kkchara.accessory.runtime-parent-atomic-result.v014.r006` sidecar。验证会递归闭合 R006 wrapper、P3 方向、Identity host、Bundle 和 predecessor；顶层 R005 sidecar 冒充 R006 必须失败。

Bridge V008 只移除确认惰性的 BoneImplant/Dynamic placeholder；合法 `DynamicBoneCollider` 必须保留。它不改变几何、比例、权重、bindpose 或冻结源。

Unity 5.6 对 `SkinnedMeshRenderer.localBounds` 的惰性重算按 Bridge/P5 共用的固定合同处理：任何 Mesh 读取前按 renderer 路径捕获 canonical bounds，center/extents 六个分量逐一执行绝对误差 `<=0.001`、有限值与非负 extents 审计；结构指纹使用 canonical 值，其余 mesh、材质、rootBone、骨骼顺序和 bindpose 仍精确比较。Bridge 对独立 `Mesh.bounds` 的审计仍保持 `<=0.000001`，不随 renderer `localBounds` 放宽。P5 prefab、fresh Bundle、post-material 与 post-Exact 每一门均须报告 `rendererBoundsAllGatesPassed=true`，且容差不可由 job 配置。

### ExactMaterial

`execution.exactMaterialMode` 默认为 `FULL_EXACT_V003_R006_R007`。实验性 `SKIP_USE_RAW_P5_V001` 明确取消 ExactMaterial 和 post-Exact 审计，直接打包 P5 builder 已 fresh-reopen 的 raw Bundle；收据必须写明 skip，不能伪造 Exact PASS。QUALIFY 只接受完整模式，因此跳过模式产物必须在游戏内验证材质表现后再决定是否采用。

ExactMaterial 可以使用 SHA 固定的 job seed、直接 renderer/submesh→source material mapping，或 `P4_MATERIAL_CONTRACT_SOURCE_MAP`。直接 mapping 至少固定 semantic ID、renderer/submesh、source Bundle/SHA、source Material 名/有符号 PathID 和目标 Material。互不冲突的材质共享 copy、shader staging 和 apply 的保存/重开边界；staging 中途只有发现新建、尚无持久化 PathID 的 shader marker 时才额外提交。`KKCharaExactCommitV001` 不猜测或分配 PathID，不改 R004 算法；其完整 Shader 指纹检查与非零 ID 要求仍由原插件执行。同源多目标、跨材质名称冲突会自动拆分批次。流水线随后从固定源比较完整语义：Shader、keywords、TexEnv/纹理、Texture ST、floats、colors、renderQueue、flags、Cull 和 double-side；每个 material 必须报告 `propertiesExact=true`。这不是 NoExact，也不减少最终校验。用 `build_exact_commit_plugin_v001.ps1` 编译增量插件；回执 `exactSummary.saveReopenCount` 记录实测提交次数，`saveReopenUpperBound` 仅为规划上限。

### 含真实 P3 重导的性能测试

`benchmark_p3_to_zipmod_v001.py --job <benchmark-job.json>` 是通用构建器资格测试入口，强制从冻结 P3 Blend 重新导出所选正常/半脱状态，再生成参数化 P4 seed 和公开 pipeline job，运行 changed-only 完整构建。它不部署、不改变模型；使用新输出根和自有冲突索引，并把索引初始化、Blender 启动、导出准备、两次 fresh import、状态/证据计算、参数交接及下游构建都计入 `benchmark-result.json.totalSeconds`。游戏热刷新不在这个离线时间内。

配置的 `pipelineJob`、`p3Job` 均为路径/SHA pin；`slots` 显式映射公开槽位到 seed 的 normal/half Slot ID。不同状态分别更新 FBX、skin、state-rig、batch、material handoff 引用，不把正常态 FBX 填成半脱。每次测试必须使用全新 outputRoot（位于本工具根内）。示例见 `qualification/jobs/top-reexport-benchmark-r006.json`。

Blender 批量入口在本次进程内对既有 exporter 的文件 SHA-256 调用使用 Windows 内置 CNG，避免其内置 OpenSSL 的慢速路径；仍逐字节计算同一种 SHA-256，不跳过文件校验。完整证据计算仅在同次调用、输入/证据重新哈希一致时复用；失败不缓存，退出恢复原函数，不改固定 exporter 文件。`timings.validationReuse` 记录后端和复用数。

性能收据的 `sb3StageTimings` 分别记录 P4、Unity 至 raw P5、Exact 总计及 copy/shaderStage/saveReopen/apply、Unity post-Exact/退出。Exact 子项包含在 Exact 总计内，不能重复相加；Unity resident 时间含等待 Exact 的时段，也不能作为独立工序再相加。

`doubleSided=true` 只允许 `cull=0`。混合或未知 Cull 权威失败。Exact mapping 先绑定 P4 renderer/submesh，再清理 staging material，不能靠同名猜测覆盖其他 renderer。

## Maker、打包和证据

`maker.mainAB` 是 `abdata` 下的安全相对路径，不能包含 drive、遍历或 `abdata/` 前缀；`maker.listZipPath` 必须位于 `abdata/list/`。省略 `maker.listId` 时按 Category 从 `allocation.minimumListId` 起事务分配。

若提供 `identity.preview`，常驻 Unity 会把它导入为一个独立 Texture2D AssetBundle；打包器同时保留根目录 `preview.*`，并把所有 Maker 行的 `ThumbAB/ThumbTex` 指向 `abdata/chara/thumb/<assetStem>_thumb.unity3d` 与 `<assetStem>_thumb`。Unity 报告和 Zip 收据都固定缩略图 SHA，避免仅有 mod-manager preview、游戏内图标为空。

成功输出包括：

- 一个新 `.zipmod`；
- `<assetStem>.receipt.json`；
- `<assetStem>.perf.json`；
- `<assetStem>.evidence/` 和逐文件 SHA manifest。

SB3 最终 Bundle 固定写入临时闭包的 `final-bundles/abdata/<mainAB>`；Zip 中必须位于 `abdata/<mainAB>`。若 Unity/SB3 生成同名 `.resS` 或 `.resource` sibling，它们必须留在相同 `abdata` 相对目录并一同打包、哈希和 fresh-reopen 验证。

证据目录保留 `reports/`、`p4-jobs/`、`unity-jobs/`、`logs/`、常驻 SB3 脚本和 P4 报告。收据内的临时路径会改写成持久路径；Zip 内最终 Bundle 及 sibling resource 的 SHA/字节必须与 SB3 输出一致。Accessory MonoBehaviour 诊断只允许由同组 `CONTROLLED_HYDRATE_PASS`/`PREHYDRATE` PathID 闭合，单 PathID 次数与组件号受限；ExactMaterial 只允许显式 BEGIN/END 槽位组内、与 job seed 声明完全相等的 unique PathID 数和每 PathID 次数。Unity 警告/异常采用逐条 exact-string、exact-count allowlist。任何未分组、额外、少报、错组件或超次数诊断都会失败；`non-Identity transformation` 永不 allowlist。任何终点、fresh reopen、诊断分类、证据或预发布冲突门失败都会回滚事务 claim；资格权威按上文范围回滚，`deploy=false` 诊断候选可能保留。

## 部署

默认 `deploy=false`。只有一个全新 Job 同时设置以下字段才有授权：

```json
"deploy": true,
"explicitDeployAuthorization": true
```

还必须提供 `paths.deploymentDirectory`。复制前和原子 rename 前都会执行进程门，阻止 Koikatu、CharaStudio、Unity、SB3Utility、KKManager 及游戏根内的运行程序；未知进程信息失败关闭。staging 与目标必须同卷，目标存在时绝不覆盖。QUALIFY 永远禁止部署。

## 发布资格 QUALIFY

QUALIFY 是通用 builder/route/schema 发布门，不是普通角色构建。顶层 `qualification` 必须固定：

```json
"qualification": {
  "fixtureSet": {"path": "<ACCESSORY_CLOTHES_BUILD_JOB>", "sha256": "<64_HEX>"},
  "realBuildProfile": {"path": "<TOOL_OWNED_EXUSIAI_NINE_OUTPUT_PROFILE>", "sha256": "<64_HEX>"},
  "requiredRealBuilds": 2,
  "maxSecondsPerBuild": 120,
  "requireAccessoryClothesFixture": true,
  "requireR005SubstitutionNegative": true
}
```

当前 V001 发布资格只接受工具自带、SHA 固定的 Exusiai New Covenant 九输出 profile，并重新验证 profile 内嵌 Maker package authority 的当前路径/SHA，以及 `deploy=false`、两次构建、每次 120 秒字段。它依次执行：完整单元测试、R005 顶层替代负例、独立 `ACCESSORY_CLOTHES` fixture、两次全新的九输出 BUILD。两次必须稳定 GUID、连续 increment、Category-scoped List ID 不重叠，结构/normal-half/ExactMaterial/component 语义一致，各自 ≤120 秒，且没有部署。

QUALIFY 在任何测试或构建前冻结完整发布文件闭包，在构建后以及 READY 原子 rename 的紧前一刻逐路径比较 SHA/bytes。闭包包含全部工具代码、Schema、测试/示例/资格 Job、SB3 资产、Unity 根二进制资产与静态 `FastPipeline`/`Runtime`/`Scripts` 树（包括 `.meta` GUID sidecar）以及全部 `ProjectSettings`；逐构建 `FastPipelineGenerated` 与 Unity Library/Temp/Logs 明确排除。资格输出先写入唯一 attempt staging；测试日志、benchmark、qualification authority 原子发布，READY `release-manifest-v001.json` 最后发布。晚期失败会删除本次已发布的资格权威和 attempt，允许同一 Job 安全重试；内部 `deploy=false` fixture/real-build 候选可以作为诊断输出保留。READY 已存在时拒绝覆盖。

## 示例与资格工件

- `examples/index-initialize-job.template.json`：首次完整索引。
- `examples/build-clothing-job.template.json`：normal/half 共 rig 的服装。
- `examples/build-local-root-r006-job.template.json`：已接受 R006 LOCAL_ROOT 配饰。
- `examples/qualify-job.template.json`：QUALIFY 字段骨架；真实资格必须使用工具自带九槽 job/profile。
- `qualification/jobs/`：固定的 index、四槽 R006、ACCESSORY_CLOTHES fixture、九槽 profile 和 QUALIFY job。
- `release-manifest-v001.template.json`：永不提升的 pending 模板。

模板均不得直接运行。生产 READY 只能由完整 QUALIFY 事务新建，不能凭 exit code、文件存在或某个孤立 `PASS_` 字符串声明。

候选模型注册、局部重建、失败部署恢复及对话计时的简明入口见 [P3 候选快速迭代](CANDIDATE-QUICKSTART.md)。
# Runtime binding correction R035

The experimental runtime candidate release adds witnessed `runtimeUnavailableNativeBranches` to clothing recipe authority. A captured native rest matrix does not establish membership in the game's clothing bone dictionary. SHA-pinned same-frame KKLive null-weight evidence and a matching P4 palette witness disqualify an explicitly named branch from automatic binding coverage; an explicit valid P5 implant remains required. Geometry, original weights and matrices are preserved. P3.5 also supports explicitly declared normal-only attachments with independent half-state weights. This release does not claim visual acceptance or formal READY status.

For partial rebuilds that retire an old output, declare the exact `execution.slotSelection.removedSlots` in the pipeline template. It must equal the successful base inventory minus the current inventory; undeclared removal and slot additions still fail. Unchanged slots retain exact source/config and bundle byte checks. This permits moving an attachment to clothing without rebuilding unrelated slots or retaining a duplicate accessory entry.
