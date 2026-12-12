# KKLive 动骨后台控制与发布边界 V001

2026-09-24。Maker 服务 **0.19.0 / r001（程序集 0.19.0.1）**。依据本机旧版 `KK_DynamicBoneEditor.dll` **1.0.5.1**；不依赖 DBDE 2.0.0。这里的后台/离线控制指外部 Python/JSON 文件队列，不操作插件面板；实时模拟、监控、存卡仍要求游戏正在运行并进入 Maker。

本轮完成构建、离线原生组件适配测试和部署。用户明确选择本轮不做 Maker 实机验证。**不可称为实机通过、存卡重载通过、整个人物物理验收或通用自动求解器。**

## 所在阶段

正式参数优化与整个人物联合验收放在服装、头部、头发、接颈、体型、高跟和材质还原之后、最终发布之前。P2/P3 提前保留并检查完整动骨链、附着关系、根、有效权重和基础动作；不在P3强制固化摆动范围、冻结轴或碰撞参数，最终限制由游戏内实测决定。最终调参不能替代这些结构修复。

## 已实现入口

- 服务：[LiveMakerDynamics.cs](mcp/kkchara-bepinex-bridge/KKChara.BepInEx/LiveMakerDynamics.cs)。扩展现有 KKLive Maker 队列，没有额外 eval/脚本执行接口。
- 原生适配：[LiveDynamicBoneRuntime.cs](mcp/kkchara-bepinex-bridge/KKChara.BepInEx/LiveDynamicBoneRuntime.cs)。调用游戏内 `DynamicBone`，没有新求解器。
- Python：[dynamic_control.py](mcp/kk-maker-me-mcp/src/kkchara/dynamic_control.py)。复用 `maker_control` 的人物身份、UUID、时间和文件队列。
- 安装：[install-maker-dynamics.ps1](<OPENKK_ROOT>/scripts/install-maker-dynamics.ps1)。依赖已安装的旧编辑器和现有 Script Loader，部署不可变版本目录。DBDE 2.0.0 移出插件目录保留备份，避免两个持久化控制器同时写参数；旧编辑器及其批量设置扩展保留。

支持旧编辑器同样的七项：`damping`、`elasticity`、`stiffness`、`inertia`、`radius`、`weight`、`freezeAxis`。当前只处理标准 `DynamicBone` 类型，不暗示支持其他版本的求解器。分布曲线、重力、外力、排除骨、碰撞体和终端参数目前读取/导出，不在本版写接口范围内。

| 动作 | 行为 |
| --- | --- |
| `dynamic-inventory` | 标准动骨、精确组件 ID/路径、根、当前值、曲线、碰撞体、旧版饰品存卡资格；附带蒙皮网格列表 |
| `dynamic-begin` | 按精确选择开启临时会话，保存七项原值，不改变参数 |
| `dynamic-status` | 会话版本、参数读回、监控状态 |
| `dynamic-apply` | 验证整批修改后应用；刷新实际粒子参数；返回递增 revision |
| `dynamic-monitor-start` | 异步写 JSONL，之后仍可接收参数调节请求 |
| `dynamic-monitor-stop` | 结束采样、关闭文件并写结束记录 |
| `dynamic-export` | 新 JSON 保存原生参数快照与引用上下文，`zipmodWritten=false` |
| `dynamic-restore` | 恢复原值，结束临时会话和监控 |
| `dynamic-commit-card` | 仅将符合旧插件寻址条件的饰品七项值交给旧插件存卡控制器；还需原生 `save-card` 保存新卡 |

每次写入要求人物实例、人物名、coordinate、session UUID 和 revision 匹配；组件选择另外要求实例 ID 与精确层级路径。检测到外部修改时不继续覆盖。默认临时会话 600 秒，可设 30–3600 秒；离开 Maker、对象失效或服务退出时恢复。动态预览期间阻止后台存卡、换卡、换服装和模型重载，避免把临时调节误报成持久化。请在到期前导出结果。

参数刷新先恢复粒子记录的输入变换，再调用原生 `SetupParticles`，避免把上一帧模拟后的形状重新记作基准。每次调参是一次离散刷新，会重置该链的模拟状态；不应每帧重新设置参数。

## Python 示例

在 `<OPENKK_ROOT>`，使用项目 `.venv/Scripts/python.exe`。Maker 必须已加载人物。

```python
from kkchara import dynamic_control as db
from kkchara.maker_control import call

game = "<KK_GAME_ROOT>"
inv = db.inventory(game)
for c in inv["dynamics"]["components"]:
    print(c["componentInstanceId"], c["rootName"], c["componentPath"], c["values"])

# 使用上面返回且由制作语义明确选中的组件 ID，不按衣物名字模糊批量匹配。
selected_id = ...
s = db.begin(game, inv, [selected_id])
try:
    # 输出父目录须事先存在，文件必须不存在。
    s = db.monitor(game, s, "E:/review/dynamic-trace-v001.jsonl", seconds=10, hz=10)
    s = db.apply(game, s, {selected_id: {"damping": 0.3, "stiffness": 0.7}})
    # 每次调用返回值含当前 revision；后续写入继续用新 s。
    # 此处可用现有 pose-list/pose-set 播放实际动作，或外部读取 JSONL。
    s = db.export(game, s, "E:/review/dynamic-values-v001.json")
finally:
    db.restore(game, s)
```

上述示例展示 API，不会自动等待完整动作结束。真实测试应在动作完成后查询 `dynamic-status` 或显式停止监控再汇总。状态查询可用 `call(game, "dynamic-status")`，收到返回的新会话状态后再操作。

需要最终蒙皮时，从 `inv['weightRenderers']` 选择一个精确网格，将其作为 `renderer=` 传给 `monitor`。采样限制为 1–30 Hz、0.1–60 秒，单次网格总计最多 500 万顶点样本。骨骼监控可以同时选择多条链，当前单个监控流可附带一个网格。

## 实际效果监控

在游戏真实 `LateUpdate` 完成后的 `WaitForEndOfFrame` 采样：实际粒子及其有效参数、粒子/骨节点世界位置、owner/root 矩阵、实际碰撞体位置和配置、动画状态/normalizedTime、frame/deltaTime，以及可选 `BakeMesh` 的世界顶点。每帧带参数 revision，外部工具可区分调参前后。JSONL 每个样本刷新到磁盘，可边运行边读取。

本版采集真实数据，不把粒子位置等同于完整衣物碰撞，也不从一张截图声称已验证穿模。完整网格碰撞、自动动作集、同帧基准评分、自动参数搜索是后续消费者，不是本版已完成能力。

下一阶段建议固定动作集、初态和预热。关闭所选动骨采用临时 `weight=0` 基准，保留其他人物动画；正式候选恢复 `weight=1`。同一帧同一边用 `r = 动骨开启边长 / 动骨关闭边长`，目标接近 1；同时检查压缩、局部极值、接缝、穿模和衰减。不能用“所有顶点位置越靠近关物理越好”作为唯一目标，否则最优会退化为关闭物理。监控/调节完成后恢复或明确提交，不能让自动调参永久驻留并持续改变玩家物理。

## 三种保存途径

| 途径 | 可保存范围 | 玩家要求 |
| --- | --- | --- |
| KKLive 临时预览 | 本版七项，所有被选择的标准 DynamicBone | 当前游戏内有效；不写卡、不改 zipmod |
| 旧编辑器人物卡／服装卡数据 | 本机 1.0.5.1 的实现只保存饰品：coordinate + accessory slot + root name，七项值 | 需要能读取该插件数据的旧编辑器／兼容实现；不需要 KKLive 来读取普通旧编辑器数据 |
| 原生 AssetBundle → zipmod 默认值 | 原生序列化的阻尼、弹性、刚度、惯性、半径、冻结轴，以及当前 P5 支持的曲线等字段 | 不需要参数编辑器或 KKLive；仍需服装包原有 Sideloader/BoneImplant 等运行依赖 |

**例外：`Weight`。** 本机游戏 `DynamicBone.m_Weight` 是没有 `[SerializeField]` 的私有运行时字段，默认 1；`SetWeight` 不会把它变成 AssetBundle 字段。当前 P5 schema 也没有 weight。非 1 的 Weight 不能宣称已原生烘焙到 zipmod；需要运行时覆盖，或重新调整其他参数并使用 Weight=1。导出每个组件的 `weightNeedsRuntimeOverride` 明确标记这一点。

饰品存卡要求同一个饰品槽里 root name 唯一，否则旧插件按名字重载会误命中。KKLive 的 commit 会拒绝服装/身体组件及重复根名字；不会伪造它们的存卡成功。commit 只移交到旧插件内存，成功后另存新人物卡并重载核验，才可宣称保存成功。

写入 zipmod 需要将导出的运行时组件映射回实际 slot/bundle/asset 与原生骨架路径，再走现有 P5/工厂构建。场景 InstanceID 和运行时身体碰撞体引用不能直接写入资源包。跨资源的身体碰撞体需明确生产绑定方案。卡内既有覆盖值可能遮住包内新默认参数，最终验证须排除此影响。本版仅导出，尚未实现直接修改任意已部署 zipmod；不更改工厂源代码或现有角色包。

## 验证与本轮状态

- .NET 3.5 / 当前游戏程序集编译：0 警告，0 错误。
- 新增 Python 协议测试：14 项通过。
- Unity 5.6.2f1 中执行本地游戏实际 DynamicBone IL 的适配测试：50 项检查通过，包含实际粒子系数、分布曲线、反复运动/调节的基准保护、无效参数拒绝与恢复。此测试没有加载游戏 Harmony 补丁或 Maker 生命周期，不能替代实机验证。
- Maker 既有测试 + 本次测试：33 通过，3 个既有头部接口测试失败；修改前备份同样 3 失败、19 通过，原因是既有 Python 客户端未暴露 head-inventory/head-export/head-fit。本轮没有扩大到头部接口修复。
- Unity 测试结束时仍有旧版编辑器 `ms_Instance != NULL` 退出断言，50 项结果已在退出前写出；没有将日志称为完全无警告。
- 本轮用户选择只构建和部署。游戏内加载、饰品存卡重载、最终蒙皮采样和整个人物视觉验收均待实机验证。

证据：[本轮目录](<WORK_DIR>/kklive-dynamics-v001/)。安装至 `<KK_GAME_ROOT>/UserData/KKChara/services/maker/0.19.0.1/`，服务由现有 `KKLiveMakerBootstrap.cs` 启动。
