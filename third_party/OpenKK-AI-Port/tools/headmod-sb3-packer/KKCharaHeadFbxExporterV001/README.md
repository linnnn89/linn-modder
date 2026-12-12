# Head FBX Exporter V001

独立头模入口。参考 P3 V004→V001 的后台 Blender、明确选择和原生 FBX 调用方法；**不加载或复用 P3 的 Job、门禁、收据、0.01 换算、骨架裁剪或权重规范化**。

```bat
"tools/headmod-sb3-packer/KKCharaHeadFbxExporterV001\Export_Head_FBX.cmd" "D:\work\head.blend" "D:\work\export\head.fbx"
```

必须给出输入 blend 和新的输出 fbx 路径。不要拖入未保存的工程：工具只读磁盘保存版本，不接管当前 Blender 窗口。默认 Blender 5.2；可在命令末尾传 `-Blender "D:\Blender\blender.exe"`。不依赖系统 Python，使用 Blender 自带 numpy。

固定导出配置：

- 仅选 `Armature`、`Face`、`mayuge`、`cf_Ohitomi_L02_0`、`cf_Ohitomi_R02_0`，活动对象 Face；缺少对象就报错，不自动扩展选择。
- FBX 面板 **Scale=100**、All Local、Apply Unit 开、−Z Forward / Y Up。不是在源工程 S100；没有附加 0.01。报告记录场景单位和实际往返倍率。
- Mesh + Armature；不应用网格修改器，不三角化，不加叶骨，不烘焙动画；输出自定义法线和全部相对 Shape Keys。导出前只在内存中归零键值、置骨架 Rest。
- 只读源 blend，不保存、不改名骨骼、不重刷权重；存在未固化的其他活动修改器则停止，让制作阶段明确处理。
- 保留材料名称/槽/逐面分配。已识别的 MMD 基础色在临时内存中转为简单 BSDF，以便 FBX 带图；这不是游戏 Shader 的完整转换。原工程节点不变。
- 输出同名 `.textures` 文件夹（PNG，包括原材料的辅助图）和 `.report.json`。FBX 使用相对路径，交接时将 FBX 和整个同名图片文件夹一起带走。

独立头模检查：重新导入 FBX，比较对象/骨骼层级、尺寸倍率、几何/全部键、UV、逐面材料、角点法线、实际骨骼权重及基础色图片路径。输出存在、对象缺失等问题返回非零退出码；FAIL 文件不能进入下一阶段，不自动删除失败证据。

FBX Skin 不携带没有同名骨骼的辅助顶点组；原 blend 中这些组全部保留并在报告列出。左右瞳孔的 `cf_J_FaceBase=1` 随 Skin 保留。工具不会把 Face 套成瞳孔单组规则。

**Scale=100 在本例单位为 1 的工程中，往返 Blender 后确实是原尺寸的 100 倍。** 这个检查证明参数执行正确，不证明 SB3/donor 的最终比例正确。后续在 SB3 对照 donor 骨架/尺寸另验，不暗中抵消倍率。

制作步骤、当前交付及验收边界统一见 [材质处理工作·第 6 节](../../Standard_process/headmod标准制作教程/Headmod_材质处理工作_V001.md)，这里不另立制作日志。
