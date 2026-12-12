# Head SB3 基础构建器 V001

仅执行视频标准头模的第一段 SB3 离线替换：保留 stock 骨架/节点，替换脸、眉、两侧瞳孔和 hit 碰撞网格，指定材料并导入源表情。不会部署游戏、打 zipmod 或复用 P3/P4 服装门禁。

```bat
Build_Head_SB3.cmd -Fbx "D:\head\head.fbx" -TextureDir "D:\head\head.textures" -OutputDir "D:\head\sb3-review-v001"
```

必须使用**不存在的新输出目录**。不会覆盖输入 FBX、Blender、stock 或 Mizuki 模板。命令在后台运行，不操作已打开的 SB3/Blender 窗口。

依赖本机 Blender 5.2、.NET Framework C# 编译器、KMT 附带 SB3UGS；默认路径在 `build_head.ps1`，可通过 `-Blender`、`-Sb3Root` 覆盖。模板参数为 `-Template` 和 `-MaterialDonor`。

当前 V001 的已实测输入契约是 Exusiai H14：`Face` 八材料槽（faceA 第一）、`mayuge`、`cf_Ohitomi_L02_0`、`cf_Ohitomi_R02_0`；24 个 eye_face + 51 个 kuti_face + 17 个 mayuge 通道；贴图名 `Ex_facenew.png`、`Exusiai_hitomi_L_KK.png`、`Exusiai_hitomi_R_KK.png`。技术模块可复用，但其他角色需配置其贴图映射与真实通道数量，不能宣称任意 FBX 即插即用。

输出 `abdata/Exusiai_Head_H15_review.unity3d`、构建日志、坐标矩阵、重开结构清单和检查报告。输出里的 abdata 只是 SB3 写资源文件要求的目录名，**不是游戏安装目录**。仅在保存成功且新进程检查状态为 `PASS_OFFLINE_HEAD_BUILD` 时返回成功。SB3 原生进程可能异常后仍返回 0，因此不能只看原生退出码。

## 与 P4 相同和不同的部分

- 复用 SB3 脚本进程、C# 插件、模板类型树加载和导入/保存方式；不导入旧 P4 验收模块、衣服槽或构建收据。
- `inspect_fbx_model_transforms.py` 只读 FBX，测量骨架导出尺度。本次 SB3 Basis 已烘入世界矩阵，除以 10000；Morph 差量未烘入，乘各自网格线性矩阵/10000。FBX 导出的 Scale=100 不改，不给 Basis 再乘一次矩阵。
- `HeadMorphImportV001.cs` 按原始子网格块顺序对应 Morph，再按键名匹配块内通道。上下牙都是 230 点，不能用“第一个同点数网格”查找。保留零差量通道。
- 每个新网格沿用源权重，使用 stock 对应骨 Rest 世界矩阵重算 inverse bind；不换整套骨架、不做自动权重。
- 先加载并重绑定 GO/MonoBehaviour 的缓存指针，再移除七个旧子节点；否则旧 SB3 会遗留空引用甚至保存失败。压缩文件重开读取解压流，不把压缩文件偏移当原始数据偏移。

## 当前边界

Face 75、眉毛 17 个源 Morph 导入已完成；stock `FaceBlendShape` 数字索引表仍是原生表，**尚未映射至新通道**，不保证游戏自动驱动正确。本版仅用于 SB3 结构、网格、材料及手动 Morph 验收，不是可发布 headmod。

完整制作顺序、八槽映射、MeshCollider 指针含义及验收范围见 `<OPENKK_ROOT>/Standard_process/headmod标准制作教程/Headmod_材质处理工作_V001.md` 第 7 节。
