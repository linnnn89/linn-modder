# H04 曲面切割与约束接缝算法

当前流程权威：[合并工作](docs/headmod-h01-h17/Headmod_合并工作_V001.md)。V018/V019 分别覆盖曲面切割和接缝拟合；V020 在已放行接缝几何上处理权重与窄域法线。UV4、标准组/绑定、Join、焊接和游戏构建由后续工序执行。

## 2026-09-26 原颈部保留路线的入口边界

当前新工序以《合并工作》3.0 节为准：H01 保留跨材质的原角色颈部；P0 素体已求解并确认后才定版 H03/H04；目标原颈部上段保留，沿固定官方接口裁剪，并依据 P0 素体走势在目标侧窄域衔接。官方接口坐标及边连接不变。旧 V019 整段官方过渡网格重建不是这条路线的等价实现。

卡列尼娜已验收的项目适配器在 `projects/karenina-ember-generic-headmod-20260924-v001/30-headmod/H04-original-neck-v001/build_neck.py`，复用 V018 的重心裁剪函数，另提供真实接口高度场和窄域切向过渡；它是有明确角色输入的项目实现，不是已发布的通用 CLI。不得把其 26 点、14 mm 或对象名推广为默认。

几何通过后仍要完成接缝权重和窄域法线。V020 的双对象、等长重合接缝及保护带条件不满足时，必须按真实连接关系适配：固定身体参考法线，新颈部单侧向它衔接；上方真实重合点/表面覆盖按各自来源处理，不能移动接口来满足旧工具断言。UV4 与后续绑定/合并另行推进。

## V018：参数化曲面切割

入口：[build_h04_surface_cut_v018.py](scripts/build_h04_surface_cut_v018.py)。Blender 打开已固定的 H03 输入后传入 `-- --job <job.json>`。作业 schema 为 `kkchara.headmod.surface-cut-job.v18`。

| 参数 | 含义 |
| --- | --- |
| inputBlend / inputSha256 | 固定输入；必须与当前打开文件一致 |
| outputDirectory / outputFilename | 全新输出位置，已有输出或报告即拒绝 |
| objects | target、brow、official 的输入名及 outputTarget、outputBrow、outputBrowMesh |
| sourceBackComponent / officialMainComponent | 当前网格已核实的连通分量序号；不能按序号套用其他模型 |
| upperCut | slope、interceptFront、interceptRear、smoothingYStart/End；用五次 smoothstep 连接两端偏置 |
| rearCap | bottomWorld、topWorld、bottomDYDZ、topDYDZ；世界 Z 向上、Y 为前后方向的 Hermite 裁切 |
| chinTrim | startY/Z、startDZDY、endY/Z、endDZDY；当前下颌前端局部曲线 |
| officialSubdivisionLevels | 原面线性细分层数，新增点仍在原三角面上 |
| nativeLowerBoundaryOriginalVertexIds | 按实际边邻接取得的原生颈根保护点 |

目前入口针对上述明确的世界坐标与曲线族，调用者须为各项提供适用参数；不自动猜模型朝向或裁切界线。曲线参数从当前角色及用户选择取得，没有默认角色数值。

每个多边形沿符号场裁切，交点通过边上二分求根计算。输出重心来源用于位置、全部键与权重；UV 和自定义法线按原多边形角点处理。保留 `build-report.json`、`target-provenance.npz`、`official-provenance.npz`。新增顶点的单点来源为 -1，不得当作合法旧索引使用。后部轮廓、下颌小尖片、实际保留面积和原生颈根都要独立检查。

实际复现作业：[YYB Miku V018 job](<OPENKK_ROOT>/projects/yyb-miku-overtime-maid-headmod/00-governance/h04-surface-cut-v018-qualification/job.json)。[重开复现结果](<OPENKK_ROOT>/projects/yyb-miku-overtime-maid-headmod/00-governance/h04-surface-cut-v018-qualification/qualification.json)证明该配置与本例 v003 几何、键、UV、权重、法线一致，不能代替其他角色的切线验收。

## 原生颈部面片保留的适用边界

2026-09-13 初音默认版 v011 被用户否决：只保留原生底圈、重建其上的颈部不能满足“原生下颈不可切除，并留出原形过渡余量”。这类任务不能调用 V019 的整片颈部重建入口。应从完整原生输入显式保留面片/原点/角点数据和权重，只在上边界之外追加过渡；原生保留面积必须核对，原面不得被新面计数替代。[v012 历史修正及对照](<OPENKK_ROOT>/artifacts/yyb-hatsune-miku-headmod-20260913-v012-h04-native-neck-volume/README.md) 后因曲面不平滑被用户否决，v013 平滑实验未获用户验收即停止。当前 YYB 已按用户要求回到 [v014 H03 目标 XYZ 路线](<OPENKK_ROOT>/artifacts/yyb-hatsune-miku-headmod-20260913-v014-h03-target-xyz/README.md)，不继承这些颈部件；原生下颈保留及平滑过渡要求仍有效。本例距离、后缘高度和参数不默认推广到其他角色。

## V019：固定颈根的接缝候选

入口：[build_h04_constrained_seam_v019.py](scripts/build_h04_constrained_seam_v019.py)。独立重开检查：[audit_h04_constrained_seam_v019.py](scripts/audit_h04_constrained_seam_v019.py)。构建作业 schema 为 `kkchara.headmod.constrained-seam-job.v19`。

这条路线显式重建官方过渡网格，适用于本例“官方上边界过密且后缘修剪链通向固定颈根”的情况。它不把全部施工组吸到目标切口，不折叠多点制造一对一，也不移动目标原有顶点。旧 V016/V017 仍只适用于其声明的单链与点数关系。

作业提供 inputBlend / inputSha256、outputBlend、buildReport、targetObject、officialObject、boundaryPlan、intermediateFractions、seamToleranceWorld、minimumTriangleAreaWorld。输出与报告已存在时拒绝。`intermediateFractions` 是初始过渡层，算法按后缘曲率继续补层；`maximumPosteriorSegmentTurnDegrees` 和 `maximumPosteriorChordErrorWorld` 控制实际折角及弦误差，数值精度默认分别为 1.8°、0.00002 世界单位，调用者可按模型单位与要求显式调整。这些精度检查不替代视觉验收。

boundaryPlan 必须显式记录：

- `topCanonicalVertices`：实际物理目标接缝的唯一位置顺序。
- `targetFrontEdgeSplices`：必要补点的原边、比例、接缝别名；全部键下应与别名重合。允许空列表。
- `nativeBottomChain`：官方真实原生颈根链；首尾可为已声明的同坐标不同索引端点。
- `topParameters`、`bottomParameters`：上述已验证链上的单调参数，范围 0–1；不是由参数决定解剖对应。
- `centerXY`：该参数化采用的截面中心；用于方向检查。
- `rearCap`：继承已确定的后脑曲线参数。

先检查实际边邻接、参数顺序、源边补点和各键的别名误差。上缘逐点占用目标位置，底缘沿用原坐标；不同点数的过渡层按有序参数连接成三角面。UV 分裂的后中线可保留重复索引，需明确逐层别名；物理闭合检查只合并这些声明别名，不全局猜测或焊接。中间新表面的 UV/权重来自原官方三角形插值，原颈根点保留原数据。几何法线用于体积检查，后续接缝法线过渡和权重清理仍待执行。

构建命令形态：

```text
blender --background --factory-startup --disable-autoexec INPUT.blend --python-exit-code 1 --python build_h04_constrained_seam_v019.py -- --job JOB.json
blender --background --factory-startup --disable-autoexec OUTPUT.blend --python-exit-code 1 --python audit_h04_constrained_seam_v019.py -- --report BUILD_REPORT.json --output FRESH_AUDIT.json
```

当前案例：[接缝 job](<OPENKK_ROOT>/projects/yyb-miku-overtime-maid-headmod/30-headmod/H04-seam-fit-v005/seam-job-v005.json)、[边界计划](<OPENKK_ROOT>/projects/yyb-miku-overtime-maid-headmod/30-headmod/H04-seam-fit-v004/loft-boundary-plan.json)、[重开检查](<OPENKK_ROOT>/projects/yyb-miku-overtime-maid-headmod/30-headmod/H04-seam-fit-v005/fresh-open-audit-v005.json)。68 点、105 个颈根索引只是本例参数。最初 6 层过渡的后缘折角约 6.74°，不能延续切割版的平顺度；自适应补至 23 层后，实际网格最大相邻转角约 1.694°，弦误差约 0.0124 毫米。过渡层数由精度收敛决定，不能将本例层数当作跨模型常量。

检查终态 `PASS_H04_CONSTRAINED_SEAM_GEOMETRY_AND_DATA` 只证明本次几何和数据范围；人工外形验收、接缝权重、法线、焊接、绑定、导出及运行时均不由它放行。

## V020：接缝权重与窄域法线

入口：[build_h04_seam_finish_v020.py](scripts/build_h04_seam_finish_v020.py)，独立重开：[audit_h04_seam_finish_v020.py](scripts/audit_h04_seam_finish_v020.py)。作业 schema 为 `kkchara.headmod.seam-finish-job.v20`，实际参数见 [YYB Miku v006 job](<OPENKK_ROOT>/projects/yyb-miku-overtime-maid-headmod/30-headmod/H04-seam-finish-v006/finish-job-v006.json)。Blender 5.2 当前实际案例已检查；其他模型需提供真实完整接缝和别名映射。

输入提供 `inputBlend / inputSha256 / inputHandoff`、三个对象名、全新 `outputBlend`、`buildReport / freshOpenAudit`，以及 `normalTransition` 的 `rings / strength / iterations` 和检查用 `normalPairToleranceDegrees`。当前资格范围是尚未添加 FaceBase 的 V019 输入，Face 75 键、mayuge 17 键；不是已完成绑定/焊接场景的重复清理入口。

官方上边界逐点移除原分配，只留下 `cf_J_FaceBase=1`；官方其他点连同其施工组和原生骨组分配逐项保留。目标脸/眉只新增全点 FaceBase，不移除来源辅助组，原组分配另存构建报告。目标标准五组转换、施工组移除及绑定仍由后续步骤完成，不能把本阶段结果称为绑定完成。

法线使用逆转置转换到世界空间，以真实世界面面积加权。仅将交接中声明的别名作为同一物理点建立边邻接，不做全局坐标合并。接缝公共法线固定，两侧在各自 BFS 两圈内扩散；原生颈根不允许落入修改带。

Blender 的 `normals_split_custom_set` 会重算锐边标记，也可能重编码带外法线。必须恢复原 `sharp_edge`，再恢复带外 `custom_normal` 的 `INT16_2D / CORNER` 原载荷。输入没有自定义法线时，带外写零编码以继续使用几何法线；几何路径切换到自动角点法线路径可能产生 float32 舍入，本例最大分量差为 `1.1920928955078125e-7`，上限为两倍 float32 epsilon。已有自定义法线的目标带外要求逐项零差，不能借此浮点容差放宽目标保护。

重开按每一对接缝的**全部相邻角点**比较，不只比较顶点平均值。YYB Miku v006：目标带 139 点、官方带 278 点，68 对接缝最大角差约 0.006281°；目标带外 25,734 个角点原向量和编码均保留，官方带外 13,416 个角点保持自动几何法线编码。全部网格几何、92 键、UV、材质、原骨架和父子关系不变，105 个原生颈根点不动。

```text
blender --background --factory-startup --disable-autoexec INPUT.blend --python-exit-code 1 --python build_h04_seam_finish_v020.py -- --job JOB.json
blender --background --factory-startup --disable-autoexec OUTPUT.blend --python-exit-code 1 --python audit_h04_seam_finish_v020.py -- --job JOB.json
```

检查终态 `PASS_H04_SEAM_WEIGHTS_AND_NARROW_NORMALS` 仅覆盖上述范围。灰模不同灯光的视觉对比另存，原材质色差、带外折痕及最终游戏光照不能由角差统计代替验收。
