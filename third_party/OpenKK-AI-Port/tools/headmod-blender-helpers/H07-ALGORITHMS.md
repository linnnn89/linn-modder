# H07 映射合并、精确焊接与皮肤材质归一

入口：[build_h07_mapped_join_weld_v001.py](scripts/build_h07_mapped_join_weld_v001.py)，重开检查：[audit_h07_mapped_join_weld_v001.py](scripts/audit_h07_mapped_join_weld_v001.py)。依据：[合并工作第 9–10 节](docs/headmod-h01-h17/Headmod_合并工作_V001.md)。

此路线以已验收的 H05/H06 文件和显式接缝交接为输入，重建合并后的 Face，保留眉毛及来源附件。仅焊接给定对应点与已证明等价的别名，不运行全网格 Merge by Distance，不平滑位置或重画 UV。

## 输入及适用范围

schema：`kkchara.headmod.mapped-join-weld-job.v1`。作业包含 `inputBlend / inputSha256 / inputHandoff`，新的 `outputBlend / buildReport / freshOpenAudit`，`targetObject / officialObject / browObject / officialRig / skinMaterial`，以及坐标换算和法线编码的检查容差。实际例子：[YYB Miku H07 v001 job](<OPENKK_ROOT>/projects/yyb-miku-overtime-maid-headmod/30-headmod/H07-joined-welded-v001/h07-job-v001.json)。

交接提供 `targetCanonicalSeam / officialTopSeam / targetAliasPairs / officialBackMidlineAliases / fixedNativeBoundary`。当前入口支持来源重复补点位于目标数组末端，因此删除别名后原目标顶点索引保持；不符合此条件时拒绝，不能默默重排目标编号。合并别名的坐标、全部键和权重必须已一致。官方输入不带形态键，双方必须已有官方骨架绑定及 map0–map3。

## 数据职责

1. 目标别名映射到原目标点；官方上缘映射到目标接缝，官方后中线按声明别名合一，其余官方点转换到目标局部坐标后追加。
2. 面保留原顺序和角点顺序，只有顶点引用改变；源脸面在前，官方面在后。四 UV 按角点原样拼接，来源材质槽及面分配保留，官方全部面改用指定目标皮肤槽。
3. 每个目标键按同一索引映射保留。只有新增的官方非接缝点在全部键中等于 Basis；共享点继承目标键坐标。相同坐标的别名先验证全部键一致再合并。
4. 共享点保留目标五组；新增官方点保留原生权重。共同的 cf_J_FaceBase 组只建立一次，不把两侧权重相加，不统一归一化。
5. 保留原目标边顺序，保护未焊接目标顶点的法线空间及锐边标记，恢复其原 short2 自定义法线载荷。官方法线经过世界空间转换到目标局部坐标，重新编码；不能将官方旧 short2 直接复制到不同局部法线空间。
6. 新旧顶点映射和原生颈根的新索引全部写入报告。下一阶段必须使用新映射，不能继续拿旧 H04/H05 编号解释追加网格。

## 当前实际案例

YYB Miku H05 v001 已获用户明确“验收通过”。H07 v001 合并 Face 4927 点和官方 2588 点，焊接 68 对上缘、2 对目标末端别名和 24 对官方后中线别名，输出 7421 点、13692 面、41110 角点。原目标 4925 个唯一点保留，官方追加 2496 个唯一点。

独立重开确认 68 条共享接缝边各有两面且两侧来源各一；24 条后中线边闭合。原生 105 个输入索引中的重复端点合一，得到 104 个唯一连接点，保留开放素体接口。坐标空间换算最大颈根差约 7.81e-8 米；原目标全部键局部坐标和 92 键实际求值坐标零差。

目标接缝以外 26105 个角点的原法线向量及编码逐项保留；官方转入目标局部空间时最大法线编码角误差约 0.03654°。焊接处目标/官方相邻角点法线夹角为 0°。这些结果是本例验证数值，不是跨模型自动放宽的许可。

```text
blender --background --factory-startup --disable-autoexec INPUT.blend --python-exit-code 1 --python build_h07_mapped_join_weld_v001.py -- --job JOB.json
blender --background --factory-startup --disable-autoexec OUTPUT.blend --python-exit-code 1 --python audit_h07_mapped_join_weld_v001.py -- --job JOB.json
```

机器通过状态仅为 `PASS_H07_MAPPED_JOIN_WELD_DATA_AND_BINDING`。还需检查实际保存材质和不同灯光。不能把原头皮贴图中的色块、图案或随光移动的曲率阴影一律当作裂缝。若发现 UV 基础色断层，按当前角色实际 UV 岛处理；本例目标与官方的 UV 岛距离较远，不能未经采样便把官方上缘 UV 拉到目标岛，避免把中间的眼线等图案扫进新增面。
