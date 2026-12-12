# 通用头模 SB3 构建框架 V002

2026-09-09：最终 mod 部署统一到 `<gameRoot>/mods/openkk/`，允许其下角色子目录。`head_deploy.py` 省略 `targetDirectory` 时默认使用此目录；其他路径会在发布前拒绝。后台取景、截图与原生存卡/读卡见 [KKLive 操作说明](docs/headmod-h01-h17/Headmod_KKLive_后台摄像机截图与人物卡读写_V001.md)。

统一复用 H15 基础构筑、H16 贴图准备/材质写入、H17 PathID 与 FaceBlendShape 绑定。每次只运行指定阶段，角色参数留在 JSON；不会自动跨越视觉验收或进入游戏发布。

Morph 组归属由源网格与组名共同确定：Face 与左右瞳孔可各自声明 `eye_face`；同一源网格内部仍禁止重复组名。冬月的 24 组瞳孔伴随表情已通过此路径构建。

2026-09-06 绘麻已按用户“直接到 zipmod 部署”授权完成 H17、H19 封包与冷部署。离线构建和磁盘安装已完成，游戏中材料、全表情及保存重载仍需验收。新增独立 `Head_Deploy.cmd` 为已审核头模包提供显式冷部署入口，见文末；`Head_SB3` 四阶段和衣服流水线保持原接口。

## 新对话快速复用

先读制作总索引与《材质处理工作》§7.7–9，再从本目录 `examples` 复制对应作业。无需重查聊天历史或从头逆向 SB3 接口。

| `--stage` | 作业示例 | 输入 → 输出 |
|---|---|---|
| `base`（默认） | `examples/exusiai.json` | FBX、模板 → 基础头模 bundle |
| `textures` | `examples/exusiai-textures.json` | 原脸图、明确的 Blender 对象/UV 或几何快照 → face/special/dm 三图 |
| `materials` | `examples/exusiai-materials.json` | 基础 bundle、已准备的三图 → 材质配置 bundle |
| `bindings` | `examples/exusiai-bindings.json` | 材质 bundle、显式命名映射 → 绑定完成 bundle |

```bat
Head_SB3.cmd plan --stage textures --job examples/exusiai-textures.json
Head_SB3.cmd build --stage textures --job examples/exusiai-textures.json --output-dir "D:\head-work\textures-01"
Head_SB3.cmd plan --stage materials --job examples/exusiai-materials.json
Head_SB3.cmd build --stage materials --job examples/exusiai-materials.json --output-dir "D:\head-work\materials-01"
Head_SB3.cmd plan --stage bindings --job examples/exusiai-bindings.json
Head_SB3.cmd build --stage bindings --job examples/exusiai-bindings.json --output-dir "D:\head-work\bindings-01"
```

以上逐阶段执行，不是自动串联。示例读取明确的已有角色基线；将新纹理交给材料阶段时，把材料 JSON 的三张 PNG 路径改为该次 `textures` 输出；把新材料 bundle 交给绑定阶段时，更新绑定 JSON 的 `sourceBundle`。`--output-dir` 只改本次输出，不自动重写下一阶段的输入。

### 贴图准备配置

保留原 H16 配方字段 `character/source/output_directory/lut_cmd/features/feature_cutouts` 等，区域参数以完整示例为准。可二选一提供：

- `geometry`：已有几何 JSON，其对象包含 `world` 及 `triangles(vertices,uv,material)`。
- `geometrySource`：`blend`、`blender` 与 `objects:[{name,uvLayer}]`。后台只读 Basis 加对象世界变换，明确选择 UV，不改源 blend、不计算修改器变形。当前示例 Face→map0、mayuge→UVMap；列出所有取样同一图集的对象，以保护实际使用区。

`skin_objects`、`skin_materials`、`special_materials` 指定语义分区对象及材质。`feature_axes=[0,2,1]` 指水平/垂直/深度轴（X/Z/Y），`front_comparison=less` 使用深度小于 `front_y_max` 的前脸；换朝向必须同步调整。`features` 中 x/z 表示所选水平/垂直坐标，半径和清理 ROI 均需按角色校准，不把能天使坐标当通用默认效果。

未校色输入用 `color_transform=ps_to_kk`（默认），已校色输入用 `none`，防止重复 LUT。无需去眼线时可设 `special_cleanup_enabled=false`；筛选为空也会保留同像素副本并报告零编辑。输入为单张方形、0–1 UV 图集，不支持直接套用多图集或 UDIM。

输出根内保存几何/配方/日志，三张游戏 PNG 在 `textures` 子目录；`build-result.json` 返回准确路径。依赖已有 NumPy/Pillow 与 PS→KK CMD 的 FFmpeg，不需要 Photoshop。

### 材质与绑定配置

`materials` 直接接受 `kkchara.head.material-patch.v1`：`sourceBundle`、`faceTexture`、`specialTexture`、`detailMaskTexture`、`outputDirectory`、`outputBundleName`，可选 `sb3Root`。它复用现有五材质槽补丁，仍适配 bo_head_00 的标准 `cf_m_*`、主头/hit 节点和 Shader 属性；不是任意 Shader 转换器。Gamma/Linear、辅助纹理环境、未涉及材料与网格保持规则见制作正文 §8。

`bindings` 接受 `kkchara.head-bindings-patch.v1`，另填 `outputDirectory/outputBundleName`，可选 `sb3Root`。`foregroundEyes` 按 GO 名查真实 SetRenderQueue_Custom 组件；三个控制器的 `patternCount`、目标数量和 Close/Open 通道名由 JSON 决定，不写角色 PathID 或假定组内编号。

目标模式：`preserve` 保留完整原表；`mapped` 逐行指定精确 Unity 通道名（无 `_0` 帧后缀），显式 `null` 表示该端 −1；`disabled` 用明确指定的现有有效目标生成整表 −1。每个原目标仍须恰好保留一次，新增占位不覆盖真实鼻线/眼泪表。缺失形态键没有自动猜测回退；例中挤眼、咀嚼复用只适用于该案例，换模型按自己的几何和用户选择配置。

所有配置路径相对各 JSON 所在目录解析。`plan` 不启动 Blender/SB3、不创建输出；`build` 拒绝已存在的输出目录，并检查真实保存和新进程报告，不仅检查进程退出码。输入/输出状态不等于玩家视觉验收。

## 使用

在本目录打开终端：

```bat
Head_SB3.cmd plan --job examples/exusiai.json
Head_SB3.cmd build --job examples/exusiai.json
```

不指定 `--stage` 时保持旧行为：`plan` 只检查基础构建计划；`build` 执行第一段工序，保存 unity3d，再用新 SB3 进程重开检查。输出目录已存在则停止；再次构建使用新的目录：

```bat
Head_SB3.cmd build --job examples/exusiai.json --output-dir "D:\head-work\new-run"
```

所有 JSON 相对路径以**该 JSON 所在目录**为基准；命令行 `--output-dir` 相对路径以当前终端目录为基准。另一角色先复制示例 JSON 再修改，配置不会自动推断模型语义。

## 基础构建配置字段

| 位置 | 配置内容 |
|---|---|
| `schema` / `name` | 固定版本 `kkchara.head-sb3-job.v2` / 本次作业名称 |
| `inputs` | `fbx`、`template`、`materialDonor` 的只读路径 |
| `tools` | `blender` 可执行文件、`sb3Root` 工具目录 |
| `output` | 新 `directory`、不带目录的 `bundleName` |
| `backend` 根设置 | `mainRoot`、`hitRoot`、FBX `rigRoot`、保留的 `retainedParent`、`removeNodes` |
| `backend.meshes[]` | 四种语义角色、FBX `source`、模板 `target`、按槽序的 `materials`、`morphGroups`、`expectedChannels`、`zeroChannels`、可选 `expectedVertices` |
| `backend.materialDefinitions[]` | `id`、来源 template/donor、来源 `name`、`outputName`、`clearTextures`、`textures` 属性到图片路径、`transparent` |
| `backend.hit` | 来源 Face 网格、hit 目标节点、透明材料 id |

目前四种角色是 `face`、`brow`、`pupil_left`、`pupil_right`。每个 `materials` 槽写 `{ "source": "FBX 中的实际材料名", "target": "材料定义 id" }`，顺序必须与 FBX 一致，脸皮为 Face 第一槽。两个来源槽可共用一个 target id（例如上下牙）。

`morphGroups` 写 Workspace 组前缀（如 eye_face），`zeroChannels` 写最终 Unity 通道名（如 kuti_face.faiueo_cl），不是 `_0` 帧名。75/17、179 点和能天使贴图文件名只在示例配置里，不是通用构建条件。`textures` 支持每个实际 Shader 纹理属性的文件映射；`clearTextures=true` 清空 donor 遗留贴图。`transparent=true` 清空旧贴图，创建全透明图并设置透明颜色。

## 文件职责

- `head_builder.py`：读取/校验配置、plan、进程执行、分阶段结果。
- `texture_stage.py`、`read_uv_geometry.py`：贴图阶段配置与只读几何提取；复用 `KKCharaheadmod/prepare_head_textures.py` 像素算法。
- `head_extensions.py`：材料/绑定阶段的统一适配，调用现有 `KKCharaHeadSb3TexturesV001` 和 `KKCharaHeadSb3BindingsV001` 后端及重开检查。
- `read_job_transforms.py`：只读 FBX，按配置读取骨架与网格矩阵。
- `HeadBuildJobV002.cs`：材料、节点替换、分组 Morph、绑定和 hit；`HeadPostBuildAuditV002.cs`：按同一配置重开检查。
- `build_plugin.ps1`：编译新插件；`tests/test_job.py`：配置与输出保护测试。
- `examples/exusiai.json`：当前已验收流程的可执行示例，不修改旧验收文件。

依赖 Python 3（PATH 或 `KK_HEADMOD_PYTHON`）、Blender、.NET Framework C# 编译器、SB3UGS，以及旁边未修改的 `KKCharaHeadSb3BuilderV001`。后者复用已验证的模板加载/保存和 Morph 子网格来源算法；V002 不重新编译或覆盖 V001。当前 Windows 工具链路径由配置指定。

## 输出与扩展边界

基础构建输出目录包含 `resolved-job.json`、矩阵报告、构建/重开日志、`reopened-audit.json`、`build-result.json` 以及 `abdata/<bundleName>`。此 abdata 是离线输出目录，不是游戏目录。基础构建结果为 `READY_FOR_SB3_REVIEW`；三个扩展分别为 `READY_FOR_TEXTURE_REVIEW`、`READY_FOR_SB3_MATERIAL_REVIEW`、`READY_FOR_SB3_BINDING_REVIEW`，其产物与原生报告路径见各自 `build-result.json`。用户验收单独记录在制作主文档，不由程序自动生成。

当前适配 Blender 原生 XYZ Euler/无额外 Pivot 的 FBX、单位变换的 stock Renderer 节点、单 `_0` 帧的形态键。配置若遇到未支持的变换或实际命名/拓扑对应不符会停止；不是通用 FBX 格式转换器。正式换角色仍需其自己的实际输入验证。

沿用已验收流程：FBX 导出 Scale=100；SB3 已烘入的 Basis 与未烘入的 Morph 差量分别换算；保留 N_tonn_face；碰撞器指向 Mesh。不会套用服装的 0.01 规则。后续数字表仅在显式 `bindings` 阶段运行，不自动打包、部署或重做 Blender 制作工序。

2026-09-06 绘麻复用时修正了 Morph 共享引用的重复换算：FBX 导入器可能让同一拆分控制点的多个记录引用同一个 `ImportedVertex`，因此每个源网格对同一实例只变换一次位置、法线和切线。所有记录和子网格偏移仍完整保留，不能按坐标去重或删除记录。仅检查通道数和索引合法性不足以发现此问题；角色验收需要按来源点对应核对保存后的实际 Morph 差量。修复前原文件保留，不回写已验收 bundle 或上游 FBX。

制作方法及 H15 用户验收见 [材质处理工作 §7](<OPENKK_ROOT>/Standard_process/headmod标准制作教程/Headmod_材质处理工作_V001.md)。

## 运行时还原扩展（2026-09-07）

头模能加载不代表 Maker 初始化后的材质、最终头身比例或表情着色已正确。新增四个显式入口，旧四阶段接口保持；每次只执行当前选定阶段，不自动部署、启动游戏或跨阶段写卡。

| `--stage` | 命令 | 功能与输出 |
| --- | --- | --- |
| `normals` | `plan` / `build` | 由表情位置差重建相对法线/切线，经 SB3 原生保存、新进程重开和受保护字段检查 |
| `calibration` | `plan` / `build` | 消费 KKLive 已采样的指标响应，求有范围约束的参数候选；不会自动采样或应用 |
| `runtime-card` | `plan` / `build` | 从原卡派生新卡，写入声明的原生值、ABMX、配饰变换与 ME 配方；默认学生证原图封面 + 左下角 openkk 水印，并整卡重读 |
| `me` | `plan` / `apply` | 使用现有 KKLive ME 控制器恢复头部/头发/头饰纹理、颜色、浮点参数；不应用几何、不保存卡 |

详细流程分别见 [几何还原与校准](<OPENKK_ROOT>/Standard_process/headmod标准制作教程/Headmod_运行时几何还原与构建器校准_V001.md)、[ME 补强与表情着色](<OPENKK_ROOT>/Standard_process/headmod标准制作教程/Headmod_KKLive_ME补强与表情着色修复_V001.md)。本次 [绘麻阶段总结](<OPENKK_ROOT>/Standard_process/headmod标准制作教程/Headmod_92_绘麻运行时还原阶段总结_V001.md) 区分实测通过、代码验证和未完成视觉事项。

```bat
set KK_HEADMOD_PYTHON=<OPENKK_ROOT>\.venv\Scripts\python.exe
Head_SB3.cmd plan --stage calibration --job examples/ema-calibration-neck.json
Head_SB3.cmd build --stage calibration --job examples/ema-calibration-neck.json --output-dir E:\head-work\fit-01
Head_SB3.cmd build --stage runtime-card --job examples/ema-runtime-profile.json --output-dir E:\head-work\card-01
Head_SB3.cmd build --stage normals --job examples/ema-relative-shading.json --output-dir E:\head-work\normals-01
Head_SB3.cmd plan --stage me --job examples/ema-runtime-profile.json
```

确认当前角色配方后，用 `apply --stage me --job <本角色 JSON> --output-dir <新目录>` 才会写游戏。`me build` 和其他阶段的 `apply` 会拒绝。作业中的 `live.character`、coordinate 与当前 inventory 必须对应。不要为文档维护执行现场 `apply`。

### 校准作业 `kkchara.head-calibration.v1`

- 顶层：`name/outputDirectory/source/measurementDefinition/metrics/controls/baseline/samples`，可选 `notes`。
- `source`：`headWidthM/headHeightM/headDepthM/totalHeightM/neckGapM/heightBasis`；高度基准为 `bare-body` 或 `shoe-ground-estimate`。这些用于输出原模型比例，不隐式决定优化目标。
- `metrics[]`：`name/target/tolerance/unit`；单位为 `m/ratio/maker`。目标可为头高、头宽、深度、比例或同一空间中配饰锚点的坐标。源到目标的单位、姿势和测量关系写入 `measurementDefinition`。
- `controls[]`：`name/binding/value/lower/upper`；value 是采样基线值。binding 与下述 runtime profile 相同。
- `baseline`：指标名到值；每个 `samples[]` 为 `control/value/metrics`，只改指定一项控制，其他控制保持同一基线。正负多次采样有助于发现非线性。
- 输出 `parameters`、Jacobian、预测残差、容差内判定和样本非线性。不响应/不可区分的控制会拒绝；范围受限而达不到目标会如实返回残差。卡片和几何的实际生效必须另行复测。

### 卡片与 ME 作业 `kkchara.head-runtime-profile.v1`

顶层为 `name/templateCard/outputDirectory/parameters/accessoryGuards/appearance`，可选 `delivery/cardName/shoeBinding/cardCover/live/notes`。三个列表可为空，路径相对 JSON。正式交付配置 `delivery`，由角色名和迭代号生成文件名；旧的仅构建作业仍可使用不含目录的 `cardName`，不自动写入游戏目录。

### 最终人物卡命名与双路径保存

正式交付统一为 `<角色名称>_v<迭代号>.png`，例如 `Fuyutsuki_v1.png`。设置：

```json
"delivery": {
  "characterName": "Fuyutsuki",
  "iteration": "next",
  "gameRoot": "<KK_GAME_ROOT>",
  "zipmods": []
}
```

`iteration` 默认 `next`：扫描以下两处该角色的已有版本，取最大值加一；也可指定正整数。`plan` 显示本次解析出的版本与路径，不创建文件。构建结果通过整卡重读后，将完全相同的人物卡保存到：

- `<gameRoot>/UserData/chara/female/openkk/<角色名称>_vN.png`
- `<gameRoot>/mods/openkk/<角色名称>/<角色名称>_vN.png`

`zipmods` 可列出本角色已构建的 zipmod，一起保存在第二个角色目录；已在此目录且内容一致的文件直接复用。已安装在其他 mods 目录的包应先通过部署器迁移，避免重复加载。只保存人物卡时填空列表。写入前检查全部目标，同名不同内容拒绝覆盖，应递增版本；同名同内容不重复写入。中途失败回退本次新建的文件，保留原有文件。

填写 `delivery` 时无需 `cardName`；若同时填写，必须等于生成名称。结果增加 `delivery.cards/zipmods/files`，列出两处实际保存路径和校验值。此步骤不改变卡内角色名称，不自动加载游戏人物，也不改 zipmod 内容。

当前冬月迁移作业见 [fuyutsuki-card-delivery.json](examples/fuyutsuki-card-delivery.json)：沿用用户的 `Fuyutsuki_v1.png`，显式 `iteration=1`、`cardCover.mode=preserve`，只整理名称与位置。以后的新保存使用 `iteration=next` 和新的构建输出目录。

最终交付需要室内外同款鞋时设置 `shoeBinding: {"mode":"same-as-indoor","coordinates":"all"}`。构建器将室内鞋 slot 7 的原生 part、category 112 Sideloader 引用和完整 ME 行复制到室外鞋 slot 8，复用纹理字节并保持其他槽位；也支持指定坐标索引列表。`mode=preserve` 或缺省保留已有鞋款差异。源鞋必须有唯一且 ID 相符的 mod 引用，不能仅改 Status.shoesType。配置在最终写卡时执行，并使实际发生绑定修改的作业使用整卡保存。见 [双鞋槽绑定正文](<OPENKK_ROOT>/Standard_process/headmod标准制作教程/Headmod_人物卡绑定与双鞋槽一致性_V001.md) 和 [可执行示例](examples/ema-final-shoe-binding.json)。

`cardCover` 省略时默认 `{"mode":"student-id"}`：用卡内无边框学生证原图作为封面，沿用原图单色背景，在左下角添加 `openkk`。可选 `portraitPath` 指定 PNG 原图；显式 `{"mode":"preserve"}` 才保留旧装饰封面。内嵌原图不改写，不重复叠加水印；封面不是根据新参数重新渲染的截图。只改封面时原 PNG 之后的整段卡数据逐字节保持。有参数/ME 修改时仍做整卡重读。最终保存顺序、背景条件、Windows System.Drawing 依赖和实际作业见 [人物卡最终封面工序](<OPENKK_ROOT>/Standard_process/headmod标准制作教程/Headmod_人物卡学生证封面与默认水印_V001.md)。

`parameters[]` 写 `{binding, value}`，值是实际卡片单位：

| binding.kind | 其他字段 | 写入范围 |
| --- | --- | --- |
| `face` / `body` | `index` | 对应原生 52/44 参数数组中的一项 |
| `pupil` | `field` | pupilX、pupilY、pupilWidth、pupilHeight 之一 |
| `abmx` | `bone/field/axis/boneLocation` | field 为 scale/position/rotation，axis 为 0/1/2；与已有骨名合并 |
| `accessory` | `slot/coordinates/adjustment/field/axis` | coordinates 为整数列表或 all；adjustment 0/1 对应调整 01/02；field 为 position/rotation/scale |

配饰修改需要 `accessoryGuards[]` 的 `slot/coordinates/category/id/parent`，核验原卡稳定本地 ID 和挂点后才能写入。卡片参数不使用运行时解析 ID。当前 ABMX 经既有模块以 float32 序列化，不复制运行时插件产生的完整素体覆盖。

`appearance[]` 必填 `objectType/slot/coordinates/material/property/type/value/shader/renderers`。objectType 为 Character/Accessory/Hair，type 为 texture/float/color；纹理 value 是 PNG 路径，颜色是四个数，浮点是数值。Character 使用 coordinate `[0]`、slot 0，并限定 head 区域。材质实例本来不同而明确需要归一时，可设 `allowHeterogeneous=true`。新建颜色/浮点行需 `original` 原值，已有行保留原恢复值。暂不支持 Shader 切换、删除纹理/null、ST 编辑和任意 ME 属性。

同一 PNG 内容复用嵌入纹理，多个 coordinate 独立登记引用。原 ST 和其他 ME 字段保留；不要用静态 ST 修复原生瞳孔大小。现场 `live` 包含 `controllerRoot/character/coordinate`，适配器每次使用新 inventory/selection，只改当前 coordinate；卡片步骤可处理全部 coordinate。

### 相对着色作业 `kkchara.head-relative-shading.v1`

必填 `name/sourceBundle/outputDirectory/outputBundleName/bundleDirectory/meshNames/sb3Root/readerPython`。`meshNames` 指具备表情的 Mesh，空表情同名碰撞副本跳过，其余重名拒绝。`bundleDirectory` 必须在输出的 abdata 下并保留源资源文件布局；本例为 `abdata/chara/openkk`。不要为了磁盘展示名更改需要保留的 bundle 内资源文件名。

当前针对连续、每帧覆盖全部顶点的 dense delta 布局。输出只改所选网格的表情法线/切线与退化 Basis 切线，保留表情位置差、Basis 法线、UV、蒙皮、材料和其他序列化对象。`normals` 需在实际 Shader/表情验证前显式运行；`base` 的通道数量检查不代替着色增量检查。

### 依赖、实现与本次验证边界

卡片、校准与 ME 入口使用项目 `.venv` 的 kkchara/NumPy；法线 `readerPython` 需 UnityPy/NumPy，本机示例指向已有 Python 3.12。UnityPy 仅读取，写入仍经 SB3；本轮没有安装新的 Python 包或游戏插件。

新增实现为 `calibration_stage.py`、`runtime_profile.py`、`head_me.py`、`normals_stage.py`、`RelativeShading.cs` 和 `compile_relative_shading.ps1`。旧基础导入器/服装急速构建器不改写。所有构建输出使用新目录；示例是已存在案例数据，换角色应改测量、模板和目标，不能直接套用骨名、倍率和贴图。

绘麻实际卡生成、颈长样本求解和原生着色保存验证的回执集中在 `<OPENKK_ROOT>/artifacts/sakuraba-ema-koikatu-port/42-head-builder-followup-20260907-v001`。这些结果证明新接口的离线行为，不代表已完成新接口的现场 ME 修改、卡片冷加载或用户外观验收。实际 ME 适配复用本轮 36/41 已使用的控制器协议；本次扩展验证不改动游戏。

## 本次验证

2026-09-05：10 项配置测试通过；能天使示例经 CMD 入口构建成功，保存后新进程的 72 项配置检查通过。[实际运行结果](<OPENKK_ROOT>/artifacts/exusiai-new-covenant-koikatu-port/30-headmod-video-standard-v001/H15-sb3-framework-v002/replay-v002/build-result.json)记录输出和每个步骤。此次用 `--output-dir` 单独输出至 replay-v002；示例默认 build-v001 留作新的运行目录。replay-v001 是首次编译失败记录，不是可用成品。

当前只做这一种头模流程的配置化。多个槽要共享 donor 材料时使用相同 material id；donor 同名材料与模板冲突时会停止，不静默覆盖模板材质。已验收的 V001/H15 不因框架测试被替换。

H16/H17 扩展实跑结果在 [H18-builder-extensions-v001](<OPENKK_ROOT>/artifacts/exusiai-new-covenant-koikatu-port/30-headmod-video-standard-v001/H18-builder-extensions-v001)：`replay-textures-v001` 完成只读 Blender 提取与三图生成，三张输出与 H16 对应 PNG 逐像素相同；`replay-materials-v001`、`replay-bindings-v001` 均经统一 CMD 入口构建并通过原生重开检查。现有 38 项测试全部通过，覆盖旧 base 兼容性、新阶段路径/输出保护、失败报告判定及纹理配置。技能路由、制作正文和本入口保持同一条复用路径，回归输出不替换 H17 的待验收交付文件。

## 已授权头模包的冷部署

`Head_Deploy.cmd --job <绝对 JSON 路径>` 消费成功的 head-only ZIP 打包回执与独立部署授权，不重建模型，不自动启动游戏或保存人物卡。示例为 [绘麻部署作业](<OPENKK_ROOT>/projects/sakuraba-ema-koikatu-port/30-headmod-video-standard-20260904-v001/h19-cold-deploy-job-v001.json)。该示例目标已存在，重复执行会拒绝覆盖；新运行使用新的安装文件/输出目录。

作业 schema 为 `kkchara.head-cold-deploy.v1`，明确 `deploymentAuthorized=true`、`authorizationReceipt`、`packageReceipt`、`packageConfig`、`gameRoot`、`targetDirectory`、`outputDirectory`。当前字段使用绝对路径；目标限制在 gameRoot/mods。授权收据必须包含 deployment，包须为 `READY_FOR_ZIPMOD_REVIEW` 且 ZIP 内层回执为 `PASS_FAST_PIPELINE_ZIPMOD_FRESH_REOPEN_V001`。再次核对 GUID/类别 100/ID/归档路径冲突、包 SHA，再进行复制前及原子发布前的双进程检查。

依赖使用项目 `.venv/Scripts/python.exe` 和 `requirements-head-deploy.txt` 中的 psutil；可用 `KK_HEADMOD_DEPLOY_PYTHON` 指定同等依赖的解释器。Codex 的图片处理 Python 不一定有 psutil，不能默认所有阶段共用该解释器。部署保留制作包，独占临时文件写入、fsync、校验和同目录原子重命名；已有目标不覆盖。

实跑发现旧衣服冷部署模块把 Windows 无 EXE 路径的系统伪进程视为未知程序。头模入口通过 CIM 的 PID、父 PID、SessionId、精确名称及无文件路径，另证实 System Idle Process、System、Secure System 身份；普通未知进程、查询失败、游戏和编辑器仍拦截。未修改旧衣服模块及其发布闭包，也未清空 blocked 列表。

2026-09-06 新增 10 项冷部署测试，全部头模测试 **48/48 通过**；实机确认关闭游戏时无阻塞，并用实际 Python 进程验证游戏根目录内进程检测仍有效。实际头模部署回执为 `ZIP_INSTALLED_AWAITING_CLEAN_SESSION_RUNTIME_REVIEW`。证据和整体审查见 [绘麻构建器检查](<OPENKK_ROOT>/projects/sakuraba-ema-koikatu-port/30-headmod-video-standard-20260904-v001/H20_BUILDER_REVIEW_V001.md)。

当前 ZIP 制作仍由角色作业调用已复用的 `build_zipmod`、缩略图工具与冲突扫描器，并非 `Head_SB3 --stage package`；不宣称已经存在 H01 到游戏验收的零参数单命令构建器。模型语义、缺键复用、UV 区域和视觉检查仍由角色配置及验收决定。
