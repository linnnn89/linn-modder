# 当前配饰导出与 SB3 交接

- 源 Blender 只读。准备副本以 `Scale @ original_world` 分别处理网格和骨架，不丢对象变换、不只缩网格、不把动态权重重刷为单根静态权重。
- 原生 KK 骨骼由完整路径表识别，不能只看 cf 前缀。普通局部配件保留正权重骨、必要父链、动态子骨/末端；`SELF_CONTAINED_NO_IMPLANTS` 允许 DynamicBone。
- 中性 Renderer host 与完整骨骼父链分别保留。FBX 单位以实际元数据为准；Blender 正确回导不能证明 SB3 已转成米。
- P4 组合 `inverse(nativeAnchor) @ sourceToCharacter @ unitsToMeters`，公共父层同时作用于网格和局部骨架。头局部源与人物根源分开；挂点从主 prefab 的完整路径取，不取 `_hit` 同名节点。
- 工厂将旧配方绑定到本轮导出，最终实际蒙皮/骨骼按米制比较源尺寸、中心和位置。读取 `physicalSpaceAudit`；不能用矩阵自洽或卡片补偿代替实际结果。
- 动骨声明必须对应真实 P5 组件与本配件内有效根链。算法可能漏选，DeepSeek 仍独立查看 Blender 的动态候选与风险，告知使用者。
- 默认不追加哈希、ExactMaterial 参数或人工重复审核；实际序列化、缺骨、引用和坐标错误仍须修复。游戏摆动和碰撞需要实际观察。

没有当前任务需要时，不复查历史资格测试或教程全文。SB3 虚拟 Animator 界面不等于 bundle 中存在真实 Animator；需要骨骼界面诊断时按实际组件读取，不伪造检查通过。
