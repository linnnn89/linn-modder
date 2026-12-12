# KKLive：后台摄像机、人物姿势、zipmod 刷新与人物卡读写

**2026-09-26 默认机位更新：** 用户指定卡列尼娜 烬航 泛用式 v7 为默认参考。Python `save-card` 新照片自动采用站姿1、相机旋转 `[-20,155,0]`、FOV 23°、实际脸部网格自动取景和纯白背景；保存后恢复工作镜头和姿势。默认 `portraitCamera="karenina-v7"`，显式 `portraitCamera="current"` 保留另选角度；`portrait="preserve"` 不改变照片和机位。证据与取景规则见 [默认制卡机位](Headmod_人物卡学生证封面与默认水印_V001.md)。无需更新游戏 DLL。

**2026-09-16 高跟制卡更新：** [人物卡高跟内嵌与热加载基准保护 V001](docs/clothing-p0-p5/人物卡_高跟参数内嵌与热加载基准保护_V001.md)补齐 V003 runtime-card、卡内 12 项高跟参数、服装坐标脚部补偿和 ABMX 热加载基准保护。新卡配套 KKChara.HeelCard 1.0.3；旧卡的外部配置交付规则保留，不能把旧收据改为已内嵌。

**2026-09-16 当前制卡版本：Maker 0.18.1 / r002（程序集 0.18.1.2）。** 新制 save-card 默认站姿1＋纯白背景；按实际蒙皮脸部网格取景，避免渲染器安全包围盒导致人物过小。安装器同时部署 CharaStudio 进程守卫，防止旧 Maker 组件抢读请求。实机成品、镜头/姿势恢复与参数保全已通过：[验证记录](<WORK_DIR>/card-portrait-standing1-white-20260916-v001/README.md)。下文旧部署版本保留为历史记录。

2026-09-12，当前服务 0.16.0 / 实机实现 r003（程序集 0.16.0.3），增加完整头部捕获，保留 0.15.0.3 的相机修复；下文保留前期接口的验证记录。游戏已进入 Maker 后，使用本地文件队列操作，无需鼠标、键盘、窗口置前或点击存卡界面。后台是指控制正在运行的游戏；游戏关闭时不会生成游戏画面。

## 入口与能力

在 `<OPENKK_ROOT>` 使用 `.venv/Scripts/python.exe -m kkchara.cli maker-control`，也可直接导入 `kkchara.maker_control.call`。`python -m kkchara.maker_control` 是等效独立入口。

| 动作 | 内容 |
| --- | --- |
| `status` / `camera-get` | 活动人物、coordinate、摄像机实例、位置/旋转/距离/FOV、帧号与后台运行状态 |
| `camera-set` | 设置完整原生摄像机参数，或按 `head` / `body` 自动取景 |
| `capture` | `Camera.Render` 直接生成新 PNG；可用当前、头部或全身取景；完成后恢复摄像机 |
| `save-card` | 调用原生 SaveCharaFile 与已安装插件存档回调，保存当前 ME、ABMX 等数据 |
| `load-card` | 校验指定卡内容，执行 Maker 完整读卡与 Reload，等待实际游戏帧 |
| `coordinate` | 原生切换服装 coordinate，范围 0–6 |
| `pose-list` / `pose-get` | 读取当前角色可用的原生姿势列表、完整列表校验值、当前动画与时间 |
| `pose-set` | 按 `poseId` 调用原生 `ChangeAnimationForce`，同步 Maker 下拉框；可传 `normalizedTime`（0–1，默认 -1 从原生默认时间播放） |
| `zipmod-reload` | 直接调用当前 Sideloader，等待异步资产刷新；返回新增、更新、删除、失败和材质/动骨恢复失败数 |
| `head-inventory` / `head-export` | 当前 Maker 头部中性几何和完整工程数据；包含未启用网格，瞳孔独立；使用新的绝对 `.json` 输出路径。坐标、内容和实例见 [历史备份：Maker 脸部导出实验](<OPENKK_ROOT>/backup/工艺文档_20260923/moved/_process/headmod标准制作教程/Headmod_Maker脸部求解与工程导出实验_V001.md) |

读状态：

```powershell
& ./.venv/Scripts/python.exe -m kkchara.cli maker-control status
```

后台截图、存卡与加载的 Python 用法：

```python
from kkchara.maker_control import call
game = '<KK_GAME_ROOT>'
state = call(game, 'camera-get')
call(game, 'capture', {
    'path': 'E:/review/head-new.png',  # 父目录预先存在，输出必须为新文件
    'framing': 'head', 'width': 900, 'height': 1200,
    'useBackground': True, 'background': [1, .65, .3, 1],
})
call(game, 'save-card', {
    'path': '<KK_GAME_ROOT>/UserData/chara/female/new-character.png',
    # 不传 portrait：默认站姿1、白底新照片；备份时显式 portrait='preserve'。
})
call(game, 'load-card', {'path': '<KK_GAME_ROOT>/UserData/chara/female/new-character.png'})
```

姿势测试先 `poses = call(game, 'pose-list')`，从 `poses['poses']` 选择实际返回的 `id`，再 `call(game, 'pose-set', {'poseId': selected_id, 'normalizedTime': 0})`。原生基础包与扩展包会重复使用数字编号，因此不得把单独的原生数字编号当作唯一 ID；客户端会自动锁定本次列表校验值。需要跨命令固定角色时，同时传入 `expectedCharacterFullname` 与实例 ID，以防同一 `ChaControl` 被换卡。

部署文件后运行 `call(game, 'zipmod-reload', timeout=90)`，或 `python -m kkchara.maker_control zipmod-reload --timeout 90`。无需 Ctrl+F6。仅 `commitSucceeded=true`、`refreshCompleted=true`、`failed=0`、`refreshFailures=0` 表示此轮注册和刷新完成；这不等于服装视觉验收。0 项变更只是空扫描。超时属于结果未知，保留请求 ID 查回执，不盲目重试。此接口不执行 BepInEx DLL 更新。

当前扩展实测：姿势往返与空扫描（原引用文件本机缺失，路径保留在文档备份）、zipmod 新增/替换/移除（原引用文件本机缺失，路径保留在文档备份）。1676 项姿势列表成功读取，切换后恢复原姿势及镜头，测试包已移除。Unity 5.6 的 `JsonUtility` 会遗漏动态 sidecar 的嵌套响应类型，r003 使用有限 public-field DTO 序列化保证姿势与刷新结果完整。

CLI 写操作使用 `--job <JSON文件>` 传入同样的字段，可用 `--output <新JSON>` 保存回执。完整摄像机设置提供 `target`、`rotation`、`direction`、`fieldOfView`；使用 `camera-get` 返回值可精确恢复。前三者对应游戏原生 CameraData，涉及 transBase 的局部坐标，不能直接当作世界坐标。另有 `cameraPosition/cameraRotation` 供世界坐标观测。

## 截图与封面

`capture` 输出摄像机渲染，不抓桌面；当前 UI、学生证边框及额外背景摄像机不合成进图。`background` 是临时摄像机清屏色，会受到当前游戏渲染效果影响。渲染使用原生 CustomCapture 的颜色空间选择与 LDR 路径；恢复 targetTexture、视口、aspect、HDR、清屏色、控制器启用状态和原生取景。头部/全身取景依据活动脸/素体包围盒，特殊外扩配饰需要自行调整距离。

**相机宽高比必须恢复模式，不能只恢复数值。** 旧 `Render` 在截图后执行 `cam.aspect = oldAspect`，把原本自动适配的相机锁成固定值；Maker 空格隐藏 UI 将视口从 1080×900 扩展到 1600×900 时，投影仍为 1.2，造成横向拉伸。0.15.0.3 在不渲染、不跨帧的临时视口探测后，记录自动／手动模式；退出截图（包括异常）时自动模式调用 `ResetAspect()`，手动模式才还原原数值。手动值即使恰好等于当前视口比例，也必须保留为手动。此规则同样适用于调用该 Render 的原生头像生成，历史独立截图脚本不能继续照抄旧恢复写法。

修复与实机回执见 [Maker 隐藏 UI 拉伸修复](<WORK_DIR>/kklive-maker-aspect-v001/README.md)。本例已一次性恢复正在运行的受影响相机，并热部署修复；验证了正式截图接口后 UI 显隐、横竖尺寸截图、手动比例和异常清理，没有重启游戏或重制人物卡。重用测试使用 [qualify-maker-aspect.py](<OPENKK_ROOT>/scripts/qualify-maker-aspect.py)，针对正常自动比例的当前 Maker，不加载角色卡或修改材质。

Python/CLI 的 `save-card` 新制卡入口默认 `portrait=head`、**站姿1＋纯白背景**，使用 Maker 0.18.1 的同帧 alpha 背景合成，生成 240×320 的外层照片与内嵌照片。站姿1由实际目录的基础 `Stand_00_00` 解析；存完恢复原姿势、镜头、背景和内存旧照片。纯白合成保留正常人物着色，避免游戏 LUT 把背景染灰。显式 `portrait=preserve` 用于技术备份/旧封面归档，不重拍；`portraitPose=current` 或实际 pose ID 可覆盖姿势，`background`/`useBackground` 可覆盖背景。底层协议保持兼容，不替离线旧卡自动重拍。正式封面继续按 [默认制卡与水印工序](Headmod_人物卡学生证封面与默认水印_V001.md) 添加 `<author_tag>`。

原生存卡会记录当前 Status，例如衣物显隐、当前/上次 coordinate；与静态输入卡的 Status 不必逐字相同。服装选项、身体参数、ME 和 ABMX 必须核对。ME 会重编号 TextureDictionary，比较时按实际贴图内容和绑定关系归一；ABMX 按解压后的骨骼记录比较，不能以压缩字节变化认定丢失。`load-card` 保留 Maker 当前显示状态，与原生完整加载按钮流程一致，不强制人物重新穿衣或改变表情。

## 本机部署

Maker 服务通过现有 C# Script Loader 常驻加载；本次相机修复 DLL 安装在 `<KK_GAME_ROOT>/UserData/KKChara/services/maker/0.15.0.3/`，启动脚本为 `<KK_GAME_ROOT>/scripts/KKLiveMakerBootstrap.cs`。这是同一服务源码的独立 MonoBehaviour 组件，不注册第二个 BepInEx 插件，也不复制 ME 或 ABMX DLL；本次没有替换 BepInEx 核心桥接 DLL。

复现安装：`scripts/install-maker-control.ps1 -GameRoot <KK_GAME_ROOT>`。脚本先构建，校验不可变版本目录，再原子更新 bootstrap，并备份已有脚本。热更后通过 status 确认 `serviceVersion=0.15.0`、`implementationRevision=r003`；文件监视器异步加载期间不能把旧服务回执当新版验证。替换服务前确认没有进行中的权重预览或队列作业，避免服务退出时恢复尚未交付的预览。

共享服务源码包含同一组件及重复实例检测；整包核心 DLL 仍遵循已有的游戏关闭后部署工序。本次只部署 Maker sidecar，未替换运行中的 BepInEx 核心 DLL。此次已验证的工作方式不需要重启游戏。没有 Script Loader 的环境应使用正常冷部署。

## 协议与验证

队列在 `UserData/KKChara/live/maker`，包含 requests/responses/processed/rejected/captures。请求 schema 为 `kkchara.live-maker-command.v1`，回执为 `kkchara.live-maker-response.v1`。客户端自动添加唯一 UUID、UTC 时间和当前人物/摄像机实例守卫；读卡自动计算 SHA-256。所有输出只写新文件。超时代表结果未知：按报错中的 requestId 查回执，不重复盲发存卡。

`LoadFileLimited` 在此版本游戏中即使成功也固定返回 false。实现先用 LoadCharaFile 预读校验，再按 Maker 的真实调用顺序忽略该恒定返回值、复制照片、ChangeCoordinateType、Reload；读卡后不重放 ME 来掩盖存档丢失。

实测证据：qualification（原引用文件本机缺失，路径保留在文档备份）。游戏未置前，正侧面截图来自不同新帧，摄像机精确恢复；存卡、带新头像存卡、重新加载及 coordinate 0→1→0 均通过。保留原生 Custom/Coordinate/Parameter、27 项 ABMX、337 项 ME float、164 项 color、159 项 texture 绑定、85 项 shader，以及其余插件数据。另有 13 项客户端测试通过。

复现测试工具：[qualify-maker-control.py](<OPENKK_ROOT>/scripts/qualify-maker-control.py)。这是会加载指定人物卡并切换 coordinate 的实机验证工具，应在对应 Maker 人物已保存后运行。它恢复原摄像机，最后保留重新加载的测试卡。
