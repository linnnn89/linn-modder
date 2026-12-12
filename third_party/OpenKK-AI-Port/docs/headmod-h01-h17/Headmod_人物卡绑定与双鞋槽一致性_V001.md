# 人物卡最终绑定：室内与室外鞋一致性

2026-09-07。在几何、服装与 ME 外观验收后，最终写卡需要明确室内/室外鞋的交付意图。同一角色要在两种显示模式下穿同款鞋时，使用本工序，随后完成 [学生证封面与水印](Headmod_人物卡学生证封面与默认水印_V001.md)。skill 仅提供入口，实际实现位于 [shoe_binding.py](tools/headmod-sb3-packer/KKCharaHeadSb3BuilderV002/shoe_binding.py)，由通用构建器的 `runtime-card` 阶段调用。

## 问题与决定

KK 的鞋子分为 `clothes.parts[7]` 室内鞋、`parts[8]` 室外鞋，但女性两槽都使用 Sideloader 类别 **112**。只绑定室内鞋而保留默认室外鞋，会导致显示随 Maker 当前模式变化。打开室内鞋编辑页会主动切换到室内鞋；“点击后才正常”不能据此判定鞋模型加载失败。

Maker 的常规 `LoadFileLimited` 读卡不复制 Status。因此把卡中 `Status.shoesType` 写成 0，不能替代双槽绑定。本例完整证据见 [第 48 阶段诊断](<WORK_DIR>/sakuraba-ema-koikatu-port/48-shoes-maker-load-diagnosis-20260907-v001/diagnosis.md)。

最终卡作业按角色意图填写 `shoeBinding`：

```json
"shoeBinding": {
  "mode": "same-as-indoor",
  "coordinates": "all"
}
```

`same-as-indoor` 用于室内外同款鞋。`coordinates` 可为 `all` 或明确的坐标索引列表，如 `[0,1]`。本例七套坐标全部启用。明确需要不同鞋款时使用 `{"mode":"preserve"}`；旧作业缺省也保持原鞋槽，避免对既有角色的不同鞋款作自动推断。**以后同款鞋的最终交付作业应直接使用以上配置或本页示例，不再只写 slot 7。**

## 构建器完成的工作

1. 核对源室内鞋具有唯一的 category 112 Sideloader 引用，卡内 ID 与引用中的稳定 `Slot` 相符。缺少引用或 ID 不一致时停止写卡，不猜测资源，也不把运行时 `LocalSlot` 当成包内 ID。
2. 复制整个室内鞋原生 part 到室外鞋：鞋款、颜色、图案、徽章、显示选项等随同复制。
3. 为各 coordinate 复制 `outfitN.ChaFileClothes.ClothesShoesInner` 及其同前缀引用，目标改为 `ClothesShoesOuter`；保留 GUID、类别、稳定 ID 及引用内容。未涉及的 resolver 原始记录保持字节不变。
4. 复制该 coordinate 内 `ObjectType=1 / Slot=7` 的 ME 行到 Slot 8，包括材质、Shader、浮点、颜色、纹理、ST、原恢复值及 renderer 设置；先清除旧室外鞋的对应 ME 行，避免残留默认鞋的修改。只复用已有 `TextureDictionary`，不重新校色或重复嵌入 PNG。
5. 在已声明的角色/ME 修改之后完成绑定，在封面生成之前执行。保存后整卡重读；`build-result.json.shoeBinding` 列出各坐标 ID、GUID、引用数量、ME 行数与 changed。重复执行不会增加重复引用或 ME 行。

此入口同步已解析的 mod 室内鞋到室外鞋，不新增鞋模型、zipmod 表格或游戏插件。它不操作 Maker UI，也不靠临时切换显示类型掩盖卡片缺项。

## 使用与复现

[通用示例作业](tools/headmod-sb3-packer/KKCharaHeadSb3BuilderV002/examples/ema-final-shoe-binding.json) 以已备份的绘麻最终卡为输入。另一角色替换模板与输出路径，并选择自己的坐标范围。

```bat
set KK_HEADMOD_PYTHON=<OPENKK_ROOT>\.venv\Scripts\python.exe
Head_SB3.cmd plan --stage runtime-card --job examples/ema-final-shoe-binding.json
Head_SB3.cmd build --stage runtime-card --job examples/ema-final-shoe-binding.json --output-dir E:\head-work\final-shoes-01
```

只做绑定时，`parameters/accessoryGuards/appearance` 均可为空；但这属于角色数据修改，不能走只替换封面、直接复制原 PNG 尾部的分支。构建器会自动选用整卡保存，并保持默认学生证原图 + <author_tag> 水印。

## 绘麻实跑与验证

- [本次作业](<WORK_DIR>/sakuraba-ema-koikatu-port/49-shoes-card-binding-20260907-v001/runtime-profile.json)、[构建结果](<WORK_DIR>/sakuraba-ema-koikatu-port/49-shoes-card-binding-20260907-v001/build-v001/build-result.json)。七套服装的两鞋槽均为 `1234567893`，新增 7 条室外鞋引用、14 条室外鞋 ME MainTex 行。
- [已更新人物卡](<<KK_GAME_ROOT>/UserData/chara/female/Koikatu_F_20260907172917973_Sakuraba Ema_Ema.png>) 与 [修复前备份](<WORK_DIR>/sakuraba-ema-koikatu-port/49-shoes-card-binding-20260907-v001/source-card.png)。[安装及完整性结果](<WORK_DIR>/sakuraba-ema-koikatu-port/49-shoes-card-binding-20260907-v001/card-result.json) 记录实际文件与验收状态。
- 10 项回归检查通过：6 项鞋绑定测试、4 项封面测试。覆盖全坐标复制、其他字段保持、ME 完整行与 ST 保持、重复构建、源引用异常、部分坐标、保留不同鞋款及封面默认行为。
- 游戏验证需重新加载修复后的卡，先不进入鞋子编辑页，检查鞋子直接显示正确，再切换室内/室外两种模式。通过 KKLive ME 只读库存检查两个节点都使用 mod 鞋及正确纹理；卡片离线重读不能冒充该游戏验证。实际结果以安装回执和后续回读为准。

本例用户已确认 **“通过，加载即正确且两种模式一致”**，见 [本次验收](<WORK_DIR>/sakuraba-ema-koikatu-port/49-shoes-card-binding-20260907-v001/user-acceptance.json)。收尾时的只读库存已是原生头型、无绘麻材质和配饰的另一状态，所以该库存标记为不适用，不用它声称绘麻两个鞋槽的独立机器回读通过。离线全卡检查与用户首载/双模式验收分别记录。
