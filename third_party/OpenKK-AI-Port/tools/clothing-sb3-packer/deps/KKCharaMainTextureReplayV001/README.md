# 衣物主贴图转换与 ME 外观回放 V002

这是现有 KKLive / MaterialEditor 离线控制器上的候选步骤，不是新游戏插件，也不代表视觉验收通过。

### R036 响应读取修复

2026-09-08 Exusiai 实机材质回放发现，控制器响应 JSON 尚未写完时客户端会提前解析。`transport_v002.py` 在原超时内继续读取同一个响应文件；不重新发送命令。完整的失败响应、错误身份和超时仍明确失败，当前待处理命令仍拒绝覆盖。5 项针对性测试覆盖分段响应、失败、错 ID、持续截断和命令冲突。旧 R035 收据和原始控制器 core 保留；使用新的 R036 候选清单。

## R037：同名 Shader 来源与原图色彩

2026-09-08 Exusiai 实机证明：Unity 模板的 `Shader Forge/main_opaque` 与游戏同名 Shader 不是同一渲染程序。前者的编译参数仅涉及 MainTex、NormalMap 和基础光照；ShadowColor 等属性虽能回读，实际不参与着色。已接受的配置若需要 ME 资源表中的游戏 Shader，在对应 appearance target 中保存 `"resolveShaderFromME": true`。Shader 阶段会对尚无该 ME override 的同名材质执行一次 `set-shader`，再恢复 MainTex/ST 和数值；已有匹配覆盖时 NOOP。捕获已接受配置时会保留这个来源条件。未完成这一阶段时，属性阶段拒绝把同名模板当作已恢复。旧配置不声明该条件时保持原行为。

颜色转换必须从原 sRGB 文件或 Blender `image.packed_file.data` 的原始字节取图。P3.5 `save_render` 导出的 PNG 可能已应用场景色彩管理，不能仅因文件来自 Blender 就当作原图。本例外套原 RGB `(20,24,26)` 曾变成导出图 `(6,9,11)`；随后再做正确 LUT 也无法消除此输入错误。只对原主图做一次 LUT，保留原图对应证明；normal/mask/MatCap 不转换。

R037 是新的实验候选清单，旧 R036 收据保留。此修复不等于所有 `main_opaque` 都有问题，也不把试调自动标为用户接受。当前案例和可回放配置见 [Exusiai 材质恢复记录](../../artifacts/exusiai-new-covenant-koikatu-port/30-render/me-restore-20260908-v002-original-color/REPORT.md)。

## 接入位置

服装极速迭代的入口是 [CANDIDATE-QUICKSTART.md](../KKCharaP3ToZipmodFastPipelineV001/CANDIDATE-QUICKSTART.md)。`pipeline_stage_v002.py` 已由该入口固定调用，保留未配置 appearanceProfile 的 V001 主贴图路径。完整参数见 [标准目录补充](../../Standard_process/身体或其他模型制作方法/极速构建器_后置材质颜色转换与ME回放_V002.md)。

`逐材质已接受配置 → 原主贴图仅一次 PS_to_KK_Color → 原有构建/部署 → 已声明 Shader → MainTex/ST → 非贴图参数 → 游戏内检查`

只调整主贴图时，无需重新导出 P3、运行 Unity / ExactMaterial 或重建 zipmod。模型、材质槽或衣物状态发生变化时，先走原候选流程，再使用匹配的新材质配置。这里不改冻结构建器、原模型、原贴图或 zipmod。

新的局部色调修正、共享材质保护及参考卡材质提取，见 [KKLive ME 局部校色与参考卡材质试调 V001](../../Standard_process/身体或其他模型制作方法/KKLive_ME局部校色与参考卡材质试调_V001.md)。该入口区分“试调后验收”和“已验收配方回放”，记录 Ema 前胸 v004 的接受资产；它不把临时 case JSON 自动转换为本工具 recipe/profile。

## 最短命令

普通项目优先用极速入口的 `--post-material-config`（注册）、`--defer-materials`（延后游戏写入）和 `--materials-only <先前iteration-result.json>`（不重建的材质续跑）。旧 profile 未配置时明确显示 `NOT_CONFIGURED`；冷部署或未成功刷新角色时明确 pending。结果写入原迭代 result 的 `postMaterial`。

以下独立命令保留用于离线转换、已登记配方重放和撤销，不是普通构建后必须手工补做的步骤。

所有 `NEW_*_DIR` 均须为不存在的新目录；失败目录不复用。下列配置、配方和回执文件名是占位符，应换成当前项目实际产物。

```powershell
$tool = 'tools/clothing-sb3-packer/deps/KKCharaMainTextureReplayV001'

# 离线转换原主贴图。仅执行一次，保留转换清单。
python "$tool/conversion_v001.py" --material-parameters FILE --output-dir NEW_CONVERSION_DIR

# 在当前角色上应用已转换贴图，保存本次配方、事务和回读记录。
python "$tool/replay_v001.py" apply --material-parameters FILE --conversion-manifest FILE --character chaF_001 --game-root <KK_GAME_ROOT> --output-dir NEW_APPLY_DIR

# 重载衣物、热加载或重启后回放；角色与游戏路径沿用配方。
python "$tool/replay_v001.py" replay --recipe FILE --output-dir NEW_REPLAY_DIR

# 仅撤销指定回执中本次仍在控制器 LIFO 历史里的事务。
python "$tool/replay_v001.py" undo --receipt FILE --output-dir NEW_UNDO_DIR
```

转换器依赖本地 FFmpeg；找不到时显式传 `--ffmpeg E:/absolute/path/ffmpeg.exe`，不自动安装。转换清单名称为 `conversion-manifest-v001.json`。

## 非贴图外观配置

`appearance_v001.py` 只捕获已有、经用户确认的效果，不推测源 roughness / IOR / MMD Reflect 如何对应游戏参数。`scope` 使用当前主贴图 recipe，锁定角色、材质及完整绑定；profile 不存会话临时 materialId。

```powershell
# 用户确认后，从 inventory 生成该项目逐材质配置；不是所有项目共用此数值。
python "$tool/appearance_v001.py" capture --inventory FILE --scope MAIN_TEX_RECIPE --acceptance-note '用户已确认当前外观' --output-dir NEW_PROFILE_DIR

# 仅非贴图独立回放；普通使用仍优先走极速入口。
python "$tool/appearance_v001.py" apply --profile PROFILE --game-root <KK_GAME_ROOT> --phase properties --output-dir NEW_APPLY_DIR

# 还原本次非贴图修改；先验证当前值未被他人改动。
python "$tool/appearance_v001.py" restore --receipt PROPERTIES_RECEIPT --game-root <KK_GAME_ROOT> --output-dir NEW_RESTORE_DIR
```

把 profile 的路径/SHA 填入 `postMaterial.appearanceProfile`。`textureReplay=false` 可仅跑参数，不要求贴图转换；此模式遇到 Shader 不一致会拒绝。默认同值 NOOP，`ensureMEOverrides=true` 仅用于显式补建缺失覆盖。Float、Color、Keyword、可选 RenderQueue 可恢复；不捕获 liquid/nail 或未公开的 Shader 私有数据。失败保留提交记录，通信结果不确定时不自动重复写入。

非贴图还原使用文件式 baseline，不依赖 20 条 LIFO；没有原 override 时先恢复旧值，再移除本次覆盖。Shader 切换可能重置无法完整捕获的属性或纹理，完整 Shader 回滚不受支持，不能用非贴图 receipt 假装恢复全部材质。

## 参数与验收边界

- 旧 V001 recipe 只覆盖声明的 MainTex/ST；V002 只有配置已接受的 appearanceProfile 才管理 Shader 和非贴图参数。两者均不改人物体型、骨骼或脸部。
- PS_to_KK_Color 只转换 RGB；尺寸与 alpha 必须逐像素保留。原图、LUT 和已转换文件均按清单固定；回放使用已有转换结果，不再对结果重复 LUT。
- UV 比例／偏移以当前配置为准并做回读核验；换主贴图不应把原 scale/offset 重置，也不为“保留”而无故追加相同的 ST 写入。
- 每次运行重新 inventory / resolve，按当前角色、衣物槽与材质身份匹配，不复用上一会话的运行时 ID。零匹配、多匹配、贴图校验失败或配置与当前目标不符均停止。
- 同一个 ME 材质目标可能包含 normal/half 的多个绑定；一次写入会作用于该目标的全部绑定，应以 fresh inventory 核对范围，不把材质 ID 当作单个 renderer ID。
- 袜子旧版本的双材质配置不能套用到新单材质版本；需要新配置，不自动补造旧 `SockCuff` 材质或扩大选择范围。
- 原 MainTex 控制器 `undo` 只保留最近 20 个事务，按 LIFO 撤销；其它操作插入历史、目标结构改变或相关事务已淘汰时必须拒绝。新非贴图 `restore` 不受此历史长度限制；完整 Shader/纹理回滚仍不在其范围。
- 本工具只应用内存中的 ME override，不保存人物卡／坐标卡、不安装插件、不修改 zipmod。数字回读成功是候选应用成功；外观仍需用户在游戏内确认。

## 日常读取范围

R038 修复仅参数模式的同名 Shader 来源检查：实际 Shader 差异计划只要包含替换（含 `resolveShaderFromME=true` 且缺匹配覆盖），就在任何写入前拒绝 `textureReplay=false`，不能仅比较 Shader 名称。已有来源匹配且参数相等时仍为 NOOP。离线合成回归位于 `tests/test_shader_source_pipeline_v003.py`，不依赖历史 Ema 文件或真实游戏。

恢复配置的编制顺序是“原图来源 → 一次转换结果 → Shader 实现来源 → 逐材质已调好的参数”。模板属性清单只用于知道有哪些字段，不能被当成恢复目标值。项目的待验收试调配置不能伪装成 `userAccepted=true`；原生衣物正式回放仍经 `postMaterial.appearanceProfile` 接入。Exusiai 衣服/翅膀当前试调入口另见其 `40-rendering/current-material-replay.json`，完整回放默认读取当前配置，局部回放仅能取其原样子集。

普通再次运行只需本页、当前材质参数／转换清单，以及所用 recipe 或 receipt；无需重读 P0–P5、Unity 材质配置或旧案例。更换模型／材质槽后先更新配置，再执行本步骤。
