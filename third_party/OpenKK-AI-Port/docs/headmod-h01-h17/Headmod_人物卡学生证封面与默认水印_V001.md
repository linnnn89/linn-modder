# 人物卡最终工序：学生证原图封面与默认水印

## 默认拍照机位：卡列尼娜 v7（2026-09-26）

用户指定 `<KK_GAME_ROOT>/UserData/chara/female/<author_tag>/卡列尼娜 烬航 泛用式_v7.png` 的动作与角度为今后制卡默认。采用 **站姿1 `Stand_00_00`、旋转 `[-20,155,0]`（与 `[340,155,0]` 等价）、FOV 23°、纯白背景、240×320**。保留现有基于实际蒙皮脸部网格的取景：中心上移脸高的 0.15，垂直跨度为脸高的 2.15，并按横向尺寸与 3:4 画幅容纳；目标点和距离随人物脸部尺寸计算，不照搬卡列尼娜的世界坐标。

来源为原生存卡请求 `28ee09a3-acf8-4cea-a36a-dc08fc7bb2a3` 与站姿请求 `36056f41-6e5e-4331-bcee-6917abe1f757`；参考卡内嵌照片与当时 `native-finished-v007.png` 相同。存卡回执中的 target/direction 是恢复后的工作镜头，不是照片最终取景，不能将它们当固定照相坐标。

`kkchara.maker_control.call(..., "save-card", {"path": ...})` 已默认应用 `portraitCamera="karenina-v7"`，保存后恢复工作镜头和姿势。显式 `portraitCamera="current"` 可保留用户另选的角度；`portrait="preserve"` 技术备份不改机位、不重拍。封面沿用学生证原图与 `<author_tag>` 水印。既有人物卡只更新照片时，用原生新拍照片更新原卡的外层/内嵌照片，逐块验证其余原生和插件数据保持，再经 runtime-card 双路径交付。

**2026-09-24 高跟制卡修正：** [人物卡高跟内嵌与热加载基准保护 V001](docs/clothing-p0-p5/人物卡_高跟参数内嵌与热加载基准保护_V001.md)明确卡内记录与普通界面恢复的区别。高跟卡按“人物卡＋鞋包＋实际鞋名 Stiletto 配置”成套交付，并完成普通界面冷启动验收；不能因后台加载通过就省略配置。既有封面、水印与双目录规则不变。

2026-09-07。通用头模构建器 `Head_SB3.cmd build --stage runtime-card` 默认将卡内无边框的学生证原图作为外层 PNG，在左下角添加小字 `<author_tag>`。这项默认也适用于没有填写 `cardCover` 的既有作业。实现位于 [runtime_profile.py](tools/headmod-sb3-packer/KKCharaHeadSb3BuilderV002/runtime_profile.py) 和同目录 `card_cover.py`、`render_card_cover.ps1`。

## 放在流程结尾

完成模型、比例、服装与 ME 验收后，先按下面的默认拍照工序生成新照片并原生存卡，再将这张最终卡作为 `templateCard`。先按角色意图完成 [室内/室外鞋绑定](Headmod_人物卡绑定与双鞋槽一致性_V001.md)，同款鞋使用 `shoeBinding.mode=same-as-indoor`。需要只做封面时，`parameters`、`accessoryGuards`、`appearance` 都填空列表，并保留既有鞋绑定；启用实际鞋绑定修改时构建器会使用整卡保存。使用新的输出目录执行：

```bat
set KK_HEADMOD_PYTHON=<OPENKK_ROOT>\.venv\Scripts\python.exe
Head_SB3.cmd build --stage runtime-card --job <本角色作业.json> --output-dir <新输出目录>
```

构建器仍可在同一次写卡中应用几何/ME 配方；封面来自输入卡已保存的照片，并不会根据新参数重新渲染人物。最终交付照片应来自已经保存好当前外观的卡。无须操作游戏 UI、重新导出模型或重新打包 zipmod。

## 高跟人物卡的保存与发布前置检查（2026-09-24）

1. 使用本鞋已接受的 P3／游戏校准交接，不重新猜角度，也不复制参考角色的数值。按 [P3 高跟角度保存方法](docs/clothing-p0-p5/P3_高跟鞋应用姿态与权重交接补充_V003.md#601-高跟角度的实际保存方法2026-09-24) 保存完整 12 项参数到 `BepInEx/config/Stiletto/Heels/<实际鞋显示名>.txt`，含有意为零及单位缩放的项。文件按游戏鞋条目名称命名，不按人物卡名命名。
2. 配置重新加载后核对实际鞋身份、有效参数和最终脚姿，再原生存卡。存在 HeelCard 块时核对其完整值、资源身份和声明坐标；仅有插件键、保存成功或 runtime-card 构建通过，均不能证明普通界面会恢复角度。已有正确卡无需仅因补配 txt 就改写或升版。
3. 使用最终交付卡做普通界面冷启动验收：新游戏进程中由用户完整载入卡、不先调滑条，不用后台 `load-card` 代替；随后只读检查参数、左右脚／鞋姿和视觉效果。后台入口有额外数据转交，热加载成功不能冒充此项。穿脱、室内/室外与声明坐标分别记录，未测项保持未测。
4. 人物卡、鞋 zipmod、鞋名 txt 及 Stiletto 等依赖一起列入交付说明，明确 txt 的实际安装目录。以下双目录归档与封面生成不会自动安装这个外部配置；不要把 txt 仅放在 mods 归档目录便宣布已部署，也不要把卡称为单文件自包含。具体兼容范围和卡内方案例外按高跟制卡文档执行。

森亚案例在保留原 `MoriaLuluka_v4.png`、模型和校准参数的情况下，仅补齐 `MoriaHalfOffFinal shoes.txt` 即经普通界面冷启动恢复。参见 [已接受修复记录](<WORK_DIR>/moria-heel-cold-fix-20260924-v001/README.md)。因此本检查是制卡配套交付工序，不能用修改 Blender 或永久脚骨偏转来代替。

## 新制卡默认拍照工序（2026-09-16）

适用于头模、服装移植与完整人物卡的正式制作。默认使用游戏原生 **站姿1**（基础 `custom/custompose.unity3d` / `custom_pose` / `Stand_00_00`）和 **纯白背景**；不沿用当前 T Pose、其他姿势或旧橙色照片。每次从实际姿势目录解析 ID，不硬编码数字编号。

1. 完成当前角色的外形和 ME 配置。
2. 用 `kkchara.maker_control.call(game, "save-card", {"path": 新的绝对PNG路径})` 保存新照片。省略 `portrait` 默认生成头像；显式 `portrait="head"` 同样使用站姿1和白底。客户端锁定当前人物、暂时切姿势，原生生成卡外层照片和内嵌照片，然后恢复原姿势、镜头和背景。
3. 白底在 Maker 0.18.1 的制卡环节完成：保留正常材质/后处理渲染，另取同帧无后处理 alpha 覆盖通道，再合成纯白背景。不能只设置摄像机白色后就声称输出纯白；不得以肤色/衣服颜色阈值抠图。
4. 将新卡送入 `runtime-card`，保留默认 `student-id` 封面与 `<author_tag>` 水印，按原有版本号和双目录交付。
5. 查看照片：默认取景使用实际蒙皮脸部网格，确认站姿1、合适的人物占比、脸部/头饰裁切、白色衣物和头纱边缘；检查空背景像素为纯白，再按原有流程重载正式人物卡。水印投影区域不属于纯白像素检查区域。

显式例外：技术备份或原封面归档使用 `portrait="preserve"`；用户指定其他姿势时用 `portraitPose=<实际目录ID>`，保留当前姿势用 `portraitPose="current"`；其他背景传 `background` 和 `useBackground=True`，使用当前背景传 `useBackground=False`。`pureWhiteBackground=False` 可显式保留白色清屏经游戏调色后的效果。仅命名迁移旧卡时不重拍。

实机证明与样卡：[站姿1白底资格验证](<WORK_DIR>/card-portrait-standing1-white-20260916-v001/README.md)。低层文件队列与离线构建器不会自行切姿势；正式制作统一经过上述 Python/CLI 拍照入口，禁止以旧 `templateCard` 的照片代替本轮默认拍照。

## 封面约定与可选配置

- 默认 `cardCover: {"mode":"student-id"}`：读取 `card.face_image`，保留其原尺寸、人物姿势和背景，去掉外层恋活默认装饰框；白色小字加轻微暗色投影，水印位于左下角。
- 原始学生证照片 `face_image` 始终不改写。重复构建从原图重新加一次水印，不从旧水印封面叠加。
- 新制人物卡默认 **240×320、站姿1、纯白背景（RGB 255,255,255）**。旧绘麻案例的橙色背景仅为历史记录，不再作为新卡默认。离线封面程序仅处理已有照片和水印，不负责纠正旧照片的姿势或背景。
- 需要指定其他单色学生证原图时，填 `cardCover: {"mode":"student-id","portraitPath":"portrait.png"}`；路径相对作业 JSON。图片需为 PNG，宽高均至少 120 像素，原尺寸输出。缺少有效学生证图时会提示提供此路径。
- 只有明确复现旧封面时才设 `cardCover: {"mode":"preserve"}`。默认水印固定为 `<author_tag>`，不增加学生信息栏、边框、标志或其他文字。

依赖当前 Windows 工具链已有的 Windows PowerShell 5 / System.Drawing，无新增游戏插件。`plan` 只列出所选封面配置，不生成照片；`build` 才执行封面合成。

## 数据保存与输出检查

### 正式文件名与存放位置（2026-09-09）

正式保存默认同名原地更新 `<characterName>.png`，例如 `Fuyutsuki.png`。`runtime-card` 作业配置 `delivery.characterName` 和 `delivery.gameRoot`。使用 `--versioned` 或 `delivery.iteration: "next"` 时，从两个交付目录的同角色版本中取最大值加一，生成 `<characterName>_v<iteration>.png`。显式正整数仍可指定固定版本。

卡经过原有整卡重读检查后，两个位置保存完全相同的内容：

- `<KK_GAME_ROOT>/UserData/chara/female/<author_tag>/<角色名称>_vN.png`
- `<KK_GAME_ROOT>/mods/<author_tag>/<角色名称>/<角色名称>_vN.png`

第二个目录同时存放本角色 zipmod；`delivery.zipmods` 声明需要归档的已构建包。已经安装在该目录且内容一致时复用，不重复安装。已安装在其他目录的同包先由部署器迁移。同名但不同内容拒绝覆盖；中途失败回退本次新建的副本。`plan` 只读展示版本和两处路径，`build` 才实际保存。旧作业未声明 `delivery` 时仍只写工作目录，用于兼容技术中间卡；正式交付必须走新规则。

命名与目录迁移保留当前卡的内容和封面，使用 `cardCover.mode=preserve`。需要重新制作封面时继续按上文默认学生证原图加水印。后台原生 `save-card` 仍可使用临时技术文件名，最终交付再经过本构建步骤。参见 [构建器字段与示例](tools/headmod-sb3-packer/KKCharaHeadSb3BuilderV002/README.md)。

只改封面的作业直接替换外层 PNG，原 PNG 结束后的全部人物卡数据逐字节保留，包括学生证原图、原生角色数据、七套服装配饰、ABMX、ME 嵌入贴图及未知插件数据。有参数或 ME 变更的作业沿用现有序列化与整卡重读校验，原始学生证图和未涉及字段仍需保持。

结果中的 `cardCover` 记录来源、尺寸、水印和是否变化；`cardPayloadByteIdentical=true` 表示本次只改封面且卡数据原样复制。检查输出能重读，并实际查看水印及裁切。文件检查不冒充一次新的游戏加载或玩家验收。

构建器输出到新目录。用户要求替换现有人物卡时，先保存完整原卡备份，再核对源文件未被中途重存，最后替换指定文件。默认格式属于本构建器的最后写卡步骤；游戏自身的普通“保存”仍可能重新生成恋活装饰框，之后再运行这一步即可。

## 绘麻实跑记录

- 用户指定的手工最终卡：[当前游戏卡](<<KK_GAME_ROOT>/UserData/chara/female/Koikatu_F_20260907172917973_Sakuraba Ema_Ema.png>)。
- 原卡不可变备份：[source-card.png](<WORK_DIR>/sakuraba-ema-koikatu-port/47-card-cover-20260907-v001/source-card.png)。本次使用这张手工卡，不回退到第 46 阶段的较早 Final 卡。
- [实际作业](<WORK_DIR>/sakuraba-ema-koikatu-port/47-card-cover-20260907-v001/runtime-profile.json) 故意省略 `cardCover`，验证默认行为；重复复现时通过 `--output-dir` 指定新目录。
- [构建结果](<WORK_DIR>/sakuraba-ema-koikatu-port/47-card-cover-20260907-v001/build-v001/build-result.json) 与 [替换及验证记录](<WORK_DIR>/sakuraba-ema-koikatu-port/47-card-cover-20260907-v001/completion.json)。全卡原始数据一致；原 252×352 装饰封面换成 240×320 单色学生证图，左下角加水印。

回归测试 `tests/test_card_cover.py` 覆盖默认封面、照片水印区域以外像素保持、原始卡数据保持、重复构建不叠字、声明参数写入、旧封面显式保留和缺少原图时的处理。测试默认使用本例归档原卡，也可通过 `KK_HEADMOD_TEST_CARD` 指定具有学生证图的测试卡。
