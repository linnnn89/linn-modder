# H05 标准组、原位四 UV 与官方绑定

当前入口：[build_h05_standard_uv_bind_v002.py](scripts/build_h05_standard_uv_bind_v002.py)，独立重开：[audit_h05_standard_uv_bind_v002.py](scripts/audit_h05_standard_uv_bind_v002.py)。工序依据：[合并工作第 6–8 节](docs/headmod-h01-h17/Headmod_合并工作_V001.md)。

本路线用于有效 UV 数组和窄域自定义法线均完整的输入。旧 build_h05_four_uv_map_v001.py 的 main 会无条件重建网格存储，不适用于这类输入；新入口只复用其 map0 缩放平移函数，不执行该 main。保存为新文件，不覆盖输入。

## 作业和数据范围

schema：`kkchara.headmod.standard-uv-bind-job.v2`。实际例子：[YYB Miku H05 v001 job](<OPENKK_ROOT>/projects/yyb-miku-overtime-maid-headmod/30-headmod/H05-standard-uv-bind-v001/h05-job-v001.json)。

- 输入与边界：`inputBlend / inputSha256 / inputHandoff`；新 `outputBlend / buildReport / freshOpenAudit / jobPath`。
- 对象：`targetFaceObject / browObject / officialNeckObject / officialRig / sourceRig`。
- 五组：`targetGroupRecipe.neckSource / headSources / headFallbackSources`。Neck 保留来源首组；Head 优先逐点取头/眼最大值，仅对没有主来源值的点用已核实的回退组最大值。l/r 依本接口支持的局部 X 正负划分，FaceBase 全点 1。不会归一化所有组。
- UV：`targetSourceUV` 精确复制至 map0–3；官方必须已有完整同序 map0–3，原 map1–3 保持；`officialMap0TargetBounds` 只作用于 map0。肤色矩形由当前角色实际皮肤岛采样获得，目标原 UV 不变。
- 精度：`worldTolerance / uvTolerance` 针对求值浮点与 UV 写入；原局部几何、键、自定义法线及其编码要求逐项一致。

原来源组和官方施工组分配先记入构建报告，目标整理为 Neck / Head / l / r / cf_J_FaceBase；官方只移除 H04_ 施工组，全部原生组权重保留。源头发和配饰不变。三个合并对象统一指向官方骨架，各自只有一个有效 Armature 修改器，保存/恢复世界矩阵。Face 数据名为 Face，mayuge 数据名为 Face.002，官方为 cf_O_face_0。

这里不 Apply Transform、不重建 Mesh、不重算法线、不 Join/焊接，也不改材质。目标形态键若有旧顶点组遮罩，入口会拒绝自动删组，需明确迁移规则。

## 本例检查

YYB Miku 的 147 个舌头点仅带来源舌骨权重，回退列表明确包含舌１/舌２/舌３；不是将所有来源骨组混入 Head。Face 的 Head/FaceBase 均覆盖 4927 点，眉覆盖 212 点。首组保留 Face 154 点。官方 68 个上缘点独占 FaceBase，其余 2520 点原生权重保留。

独立重开比较全部场景网格的局部几何、键、法线原向量和 short2 编码、材质、来源附件及骨架数据。目标四 UV 与旧 UVMap 精确一致；官方 map1–3 逐项不变，map0 按固定矩形独立验证算术结果。

逐个将 92 个游戏键设为 1，比较换绑前后的实际求值世界坐标，再复位；本例最大误差约 4.856e-7 世界单位（模型按米计约 0.000486 毫米）。临时令官方 FaceBase 沿本地 Y 转动 10°，验证脸/眉按该骨骼变换运动且 68 对接缝保持贴合，临时姿态不保存。这是离线绑定检查，不等于游戏运行时验证。

```text
blender --background --factory-startup --disable-autoexec INPUT.blend --python-exit-code 1 --python build_h05_standard_uv_bind_v002.py -- --job JOB.json
blender --background --factory-startup --disable-autoexec OUTPUT.blend --python-exit-code 1 --python audit_h05_standard_uv_bind_v002.py -- --job JOB.json
```

PASS 状态仅为 `PASS_H05_STANDARD_GROUPS_UV4_OFFICIAL_BINDING`。UV 图与临时同图像着色器预览另存；官方施工材质仍保留，正式材质归一和精确焊接在后续进行。
