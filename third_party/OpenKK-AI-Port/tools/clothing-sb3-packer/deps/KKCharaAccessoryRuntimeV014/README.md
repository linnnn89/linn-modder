# KKCharaAccessoryRuntimeV014

## 结论与边界

V014 只修复并验证普通配饰 P4 payload 的运行时父节点空间与 P4.2 生命周期。它不修改网格、权重、P5、zipmod 或部署文件，也不宣称已经通过游戏内验收。

发布状态为 `READY_OFFLINE_ACCESSORY_RUNTIME_PARENT_V014_PENDING_CLEAN_GAME`，且必须保持：

- `productionAuthority=false`
- `cleanGameRuntimeAccepted=false`
- `finalMaterialClosureVerified=false`
- `p5Allowed=false`
- `packageAllowed=false`
- `deployAllowed=false`

## 根因

旧 V012 要求 `sourceAnchorName == makerParentAnchor`。V013 兼容层把 P3 的 source anchor 名字改写为 Maker anchor 后再调用 V012，因此虽然数值矩阵可能被保留，证据语义被混同：

- P3 source placement：头部为 `cf_j_head`，背部为 `cf_j_spine03`。
- Maker/runtime Parent：头部为 `a_n_headtop`，背部为 `a_n_back`。

SB3 静态视图不会执行 Maker 挂载。若 bundle 内仍保存角色世界/rest 坐标，游戏运行时再次乘上 `a_n_*` 的世界矩阵，就会整体悬空。

## V014 空间合同

SB3Utility 20.3.6 `Transform.WorldTransform` 使用 SlimDX 行向量、自子向父右乘。唯一有效公式是：

`freshBundleRendererWorld * nativeAnchorWorld == p3DesiredRestWorld`

因此 payload 局部矩阵为：

`payloadLocal = p3DesiredRestWorld * inverse(nativeAnchorWorld)`

旧的左乘写法 `nativeAnchorWorld * payloadLocal` 无效。测试使用非交换旋转加平移矩阵锁定乘法顺序，避免纯平移或单位 desired-rest 偶然通过。

头部 anchor 跨 bundle 组合顺序为：

`a_n_headtop_world_in_head * cf_j_head_world_in_body`

背部 `a_n_back` 直接使用 body authority。

## 路径与生命周期门禁

- Hair/Halo 类 Maker list `Parent=a_n_headtop`。
- White Wings/Red Wing Cloak 类 Maker list `Parent=a_n_back`。
- category root 与 `N_move` 保持 identity authoring；V014 在其下建立 `__kk_runtime_parent_rebase`。
- CreateFrame/InitLists 后旧 index 一律失效；插件以 Transform 对象及完整路径重新定位，并在 fresh reopen 后按 renderer 完整路径审计。
- `CHA_ACCESSORY_REND_HAIR`：`ChaAccessoryComponent.rendNormal` 与 `rendHair` 绑定同一受控 renderer 集，不要求 `ChaCustomHairComponent`。
- `CHA_CUSTOM_HAIR_REND_HAIR`：只有明确使用头发生命周期时才要求 `ChaCustomHairComponent`。

本回归仅校验 Maker list 合同字段，没有写 Maker list。

## P3 权威与指纹含义

只接受 `KKCharaP3FbxExporterV004` R003 production-v009。每个 renderer 必须提供 `desiredRestWorldMatrixSb3RowVector`、world geometry 与 positive-weight 指纹。V014 的 fresh SB3 审计只重新计算运行时 rest-world 矩阵；几何/权重指纹只是已验收 P3 authority pin：

- `freshBundleGeometryRecomputed=false`
- `freshBundlePositiveWeightsRecomputed=false`

不得把这些 pin 描述成 fresh bundle 几何或权重闭包。

## 唯一执行入口

```powershell
<OPENKK_ROOT>\.venv\Scripts\python.exe tools/clothing-sb3-packer/deps/KKCharaAccessoryRuntimeV014\runtime_parent_contract_v014.py prepare --job <v5-job.json>
<OPENKK_ROOT>\.venv\Scripts\python.exe tools/clothing-sb3-packer/deps/KKCharaAccessoryRuntimeV014\runtime_parent_contract_v014.py run --job <v5-job.json>
```

只有 release manifest 指定的 head/back v003 合并回归收据可作为本版本离线验收权威。游戏内 clean-session 验收前不得进入 P5、打包或部署。
