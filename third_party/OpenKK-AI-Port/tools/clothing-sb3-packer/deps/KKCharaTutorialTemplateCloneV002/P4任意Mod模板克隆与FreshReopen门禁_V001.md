# P4 任意 Mod 模板克隆与 Fresh Reopen 门禁 V001

## 结论

P4 模板不再限定为游戏官方资源。可以使用任意已在游戏或 SB3 中证明可正常打开的 zipmod / Unity3D 作为相同槽位 donor；TOP 的当前回归基准是 `hajime_ssr.unity3d` 中的 `SSR4_TOP`。原始 donor 和空模板均保持只读，所有产物必须新版本命名。

本工具只负责教程第一步的完整 GameObject 闭包克隆以及独立重开审计。后续 P4 必须删除 donor 的 `cf_j_root`、旧 renderer、网格、材质和贴图，再导入本项目 FBX/贴图；最终产物仍须通过 donor 私有污染为 0 的门禁。

## 权威工具

- DLL：`tools/clothing-sb3-packer/deps/KKCharaTutorialTemplateCloneV002\KKCharaTutorialTemplateCloneV002.dll`
- SB3：`<OPENKK_ROOT>/tools\portable-tools\SB3UGS\SB3UtilityScript.exe`
- 构建器：`tools/p0-kklive-blender-addon\tutorial_clothing.py`
- P4 Job 新必填字段：`templateClonePluginDll`

公开方法：

1. `CloneTutorialGameObjectClosureV002`：从指定 donor component index 克隆完整根、Transform、renderer、MonoBehaviour、MonoScript 与引用闭包。
2. `PreloadTutorialGameObjectClosureV002`：每次 fresh reopen 后，以 SB3 正确的 skipped-component 读取作用域恢复正 type-index 的 MonoBehaviour。
3. `AuditTutorialTemplateCloneByRootNameV002`：独立重开后验证唯一根、全部根组件、唯一指定生命周期组件、owner 和本地 MonoScript 闭包。

## donor 选择门禁

1. donor 必须与目标槽位一致，例如 TOP 对应 `ChaClothesComponent`，不可用饰品模板冒充衣服模板。
2. donor 根名和 component index 必须由当前文件实测，不得猜测。
3. donor 与空模板的 Unity version / serialized format 必须兼容；当前已验证组合均为 Unity `5.6.2f1`、format `17`。
4. donor 可以来自任意 mod，但不能把 donor 私有网格、材质、贴图、骨名、GUID、list ID 或动态骨参数保留到最终作品。
5. 输出路径必须位于标准 `abdata/chara/...` 目录结构内，且不得覆盖旧文件。

## 通用构建器使用

P4 job 同时填写：

- `tutorialSourcePluginDll`：既有材质、法向和 P5 通用方法插件。
- `templateClonePluginDll`：本目录的 V002 DLL。
- `lifecyclePluginDll`：既有 `KKCharaTutorialP42LifecycleV002.dll`，本次没有修改它。
- `donorBundle`、`emptyTemplate` 与各自 SHA256。
- `slot.donorRootComponentIndex`：donor 中槽位根的实测 index。
- 对一组件空模板，克隆后的根 component index 为 `1`，故 `slot.targetRootComponentIndex` 填 `1`。

构建器第 1 阶段现在执行：克隆、保存、重新打开、`AuditTutorialTemplateCloneByRootNameV002`。第 2 至第 8 阶段每次重开都会先执行 `PreloadTutorialGameObjectClosureV002`，再进行结构、贴图、材质、submesh、法向和 P4.2 生命周期操作。

## PASS / FAIL 规则

SB3 20.3.6 对正 type-index MonoBehaviour 的默认分派会先打印 `Failed to load MonoBehaviour`，随后 V002 会在正确读取作用域中手工恢复。只有满足下列任一证据时，这类默认分派信息才可判定为已恢复：

- 同一阶段出现 `TEMPLATE_CLONE_V002_FRESH_REOPEN_AUDIT_OK`；或
- 同一阶段出现 `TEMPLATE_CLONE_V002_PRELOAD_PASS monoBehaviours=N`，且 `N > 0`。

若没有恢复证据，或出现异常、未解析引用、缺失 renderer、缺失根、缺失 `ChaClothesComponent`、非本地 MonoScript、脚本非零退出，则阶段必须 FAIL；不能因为末尾存在 `PASS_...` 字样而放行。

## 已验证回归

- donor：`hajime_ssr.unity3d / SSR4_TOP`
- 克隆输出：`smoke-output\hajime-stable-v001\abdata\chara\hajime_ssr4_top_clone_stable_v001.unity3d`
- fresh reopen：唯一 `SSR4_TOP`，根 PathID `2`，根链接组件 `28`，MonoBehaviour `27`，唯一 `ChaClothesComponent` PathID `508`，本地 MonoScript PathID `541`。
- Python 回归：`tests/test_kklive_tutorial_clothing.py`，5 项通过。
