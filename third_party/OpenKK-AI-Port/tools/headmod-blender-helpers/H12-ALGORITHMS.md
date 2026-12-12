# H12：官方瞳孔校色、贴图烘焙及权重整理

输入为当前角色已通过 H11 定位检查的文件。本实现复用教程的 PS→KK 色表工具和已有 H12 Cycles 烘焙方法，将角色数值放入作业文件；不重新导入、移动、缩放或修改官方瞳孔曲面。

## 入口与当前验证范围

- `scripts/build_h12_pupil_color_bake_v001.py -- --job <job.json>`：Blender 后台构建。
- `scripts/audit_h12_pupil_color_bake_v001.py -- --job <job.json>`：独立进程重开输入/输出，核对数据、材料、贴图和实际权重响应。
- `../KKCharaheadmod/PS_to_KK_Color.ps1 <source.png> <source_KK.png>`：固定 64³ LUT，FFmpeg 四面体插值、保留 Alpha、拒绝原地覆盖。
- 当前作业：[YYB Miku H12 v001](<OPENKK_ROOT>/projects/yyb-miku-overtime-maid-headmod/30-headmod/H12-pupil-color-bake-v001/h12-job-v001.json)。已用 Blender 5.2 构建并独立重开通过，H12 外观仍待用户验收。

运行 Blender 时使用 `--background --factory-startup --disable-autoexec --python-exit-code 1 --python <script.py> -- --job <job.json>`。输入哈希、H11 验收收据、校色图哈希、LUT 检查结果由作业指定；输出必须使用尚不存在的新阶段路径。校色应先完成，随后依次构建、审计、实际渲染。

## 来源与一次校色

先检查 SourceIris_Reference 的真实材料链、图像和 map0。导出打包原图时保留原字节，并与用户模型目录中的作者图比较；旧图像路径可能指向作者电脑，不能据此误报源文件损坏。源图集可包含其他身体/五官区域；只在临时烘焙源中引用校色副本，禁止全局替换共享原图。

PS→KK LUT 直接作用于 RGB 编码值，不求逆、不叠加第二次转换；Alpha 全像素保持。四面体插值独立检查应同时包含全图和本角色虹膜 UV 区域。产出的左右烘焙图已含预补偿，不再运行 LUT。

YYB Miku 源图为 2048² body.png，左右各 209 点 / 384 面，均取样 U≈0.388940–0.547880、V≈0.636870–0.811170 的虹膜岛。原 eyes 的 Color 同时接基础色和自发光，烘焙源仅提取校色后的基础色。图中的亮点属于基础图内容；H01 另有隐藏 Eye_Highlight（100 点 / 128 面，HL 材料），它保留为独立参考，本次基础虹膜烘焙不将该参考合入或改写。后续需要独立高光时应单独处理。

## 烘焙与透明区域

1. 输入所有键中性。复制原参考作为临时烘焙源，复制其网格和键，保持变换及 Armature 修改器；用单独的新源材质明确读取 map0。原 SourceIris_Reference 的几何、材料和隐藏状态不改。
2. 两官方承载面逐侧烘焙，179 点 / 322 面、map0–map2、法线和 H11 世界位置保持。目标图分别为 1024² RGBA/sRGB。
3. Cycles DIFFUSE，Color 开启、Direct/Indirect 关闭、Selected to Active、8 samples、EXTEND margin 8。本角色源虹膜在承载面前方，作业选 Extrusion=0.025、Max Ray Distance=0.06；这是本角色参数，换模型应重新核对实际曲面相对位置并看烘焙结果。不是承载面位移，也不改变曲面。
4. 颜色 pass 不连接源 Alpha。独立将源 Alpha 接 Emission，以相同射线条件烘焙到 Non-Color 浮点图，写回目标 Alpha；未命中来源区域保持透明。这里的像素合成仅是确定性的烘焙通道处理，不生成或重画图案。
5. 直接保存 PNG，再打包同一文件；不从 AgX/灯光渲染截图取色。目标材料 `cf_m_hitomi_00_L/R` 明确读取 map0，Color→Base Color、Alpha→Alpha，Straight Alpha、Dithered、Roughness=.65、Specular IOR Level=0，无新增自发光。源材料配方以独立数据块保留，临时对象删除。

## 权重与必要检查

只清除两个新瞳孔的全部顶点组，重建唯一 `cf_J_FaceBase` 并赋每点 1.000。现有 Armature 父级及修改器保持；不删除 H11 添加的两根骨，不修改其他网格权重。

新进程审计确认：全部原对象和原始参考存在；原网格坐标/拓扑/UV/键/法线、骨静止和姿态矩阵、可见性、原材料及打包图像精确保持。仅新瞳孔的材料和权重不同。实际比较 Face、mayuge、SourceIris_Reference 的 170 个含 Basis 状态，最大误差 0。每侧仍无形态键。

重绑后中性求值误差最大约 2.04e-8 米；FaceBase 临时位移 1 毫米，所有瞳孔点响应并复原，测试姿态不保存。两张目标图已打包且字节与外部 PNG 一致；有效 Alpha 区约 13.89% / 13.91%，其余区域透明。数据报告为 `PASS_H12_GEOMETRY_LUT_TEXTURE_BINDING`，不替代用户外观验收。

## 验收和交接范围

用实际保存材料渲染正面、左右 50°/65°、斜上/斜下，检查虹膜大小、左右朝向、瞳仁、边缘和透明区域。固定官方曲面的 H11 残余眼白边缘保留。LUT 预补偿加上 Blender 光照会呈现当前灰绿色，不能以通用 Blender 材质冒称最终游戏颜色。

H12 通过后进入 H13 对象合并和标准层级，并完成导出前全眼键伴随遮挡/跟随检查。新瞳孔目前没有表情键，H10 原眼部验收和 H12 的原键保持不能当作新瞳孔闭眼、特殊表情联动或实机验收。参考、配套与独立高光保持可恢复，后续明确选择导出对象。
