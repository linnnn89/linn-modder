# 极速构建器：资源名称与配饰坐标输入修订（2026-09-08，R032）

适用当前 `KKCharaP3ToZipmodFastPipelineV001` 技术候选入口。修复依据是 Exusiai 的真实运行时缺槽与配饰整体 90° 错位；本页补充已冻结历史文档，不修改旧收据或把实验发布升级为正式 READY。

后续 R035 增补衣物运行时空骨修复与槽位归属：参见 [runtime-skin-null-weight.md](runtime-skin-null-weight.md)。素体捕获中的骨骼矩阵不能证明衣物自动重绑定可用；需要实际空骨证据、明确不可自动绑定分支和合法 P5 移植。正常态专属部件使用 P3.5 `normalOnlyObjects`；退休的配饰输出使用模板 `execution.slotSelection.removedSlots`，必须恰好等于旧包有而新包不再有的槽位集合，不能据此跳过保留槽位的复用校验。

## 输入由谁决定

| 输入 | 权威与处理 |
| --- | --- |
| `maker.mainAB` | 本槽位实际打包的 bundle 路径；不允许指向另一槽位 |
| `maker.mainData` | 最终 AssetBundle 的 prefab 资源名称。衣物模板变更时，recipe 从当前 `slot.templateRootName` 派生，与 Unity 生成的文件名一致；旧 P5 seed 的文件名、旧 CSV 和 GameObject 显示名称均不能替代容器资源名 |
| 配饰 source/FBX | 现有 P3.5 技术回执固定的 FBX、根骨、Renderer、单位和绑定；普通执行不改源模型、不凭截图调整导出角度 |
| 配饰骨架根 | 从回执 `rootBone` 唯一解析完整 FBX 路径。旧 `importFrames` 的数字只作兼容输入，不作为选骨权威；当前单根路线要求一项、目标 `N_move`，多根/多 Renderer 使用另行支持的合同 |
| FBX 骨架祖先 | 必须保留全部世界变换，可保留层级，或由已验证算法将省略祖先矩阵合入根局部矩阵；不能只合并第一个骨节点并丢掉 `Armature` 的轴转换 |
| Maker Parent | 来自原生挂点捕获；与源模型定位骨分开。只在 N_move 下执行原有挂点逆矩阵，不写卡片 ±90° 补偿 |

## 两个坐标条件需要同时成立

R006 的 Renderer host 轴中性只证明裸网格基底正确，**不证明骨架祖先与 bindpose 闭合**。一条正确的 FBX 可以同时具有中性网格 host 和带坐标变换的 Armature。

构建器先复用 `AddCandidateRigPreserveWorldV002`：按根名称解析完整源世界矩阵，合入被省略的祖先，校验每个子骨世界矩阵和 Unity TRS 可表达性。保留源 FBX、网格、权重、bindpose、子骨局部矩阵和既有 P5 动骨路径。

R030 同时修复该函数的嵌套根查找：`N_move/<rootBone>` 本身也必须进入完整路径映射，不能只找到它的后代。R029 首轮真实构建在此处失败且未发布模型；R030 保留 R029 的报告 ABI。

R031 的资源容器检查只读取内存中的 bundle 元数据，不保留 UnityPy 对临时文件的 Windows 句柄；检查结束后原子发布和临时目录清理仍可执行。该边界以真实 bundle 的检查后移动/删除回归验证。

R032 接受 AssetBundle 中实际存在且类型为 GameObject 的原生/SB3 根名条目（例如 `p_cf_head_00`），不强制资源键带 `.prefab` 后缀。名称必须真实可解析；显示名称、同名 Texture/Material、空容器仍不能通过。此修订只修正资源检查器，不改变已构建的网格、骨架或包内容。

随后在 P4 保存前和最终文件 fresh reopen 中逐骨验证（Unity 列向量写法）：

`inverse(rendererWorld) × boneWorld × bindpose ≈ Identity`，最大元素误差不超过 `1e-5`。

所有 palette PPtr 必须非空，数量与 bindpose 一致。SB3 的实现使用等价的转置/行向量写法。检查失败报 `ACCESSORY_REST_SKIN_NOT_IDENTITY`，不能通过重写 bindpose、增加容差或运行时旋转来通过。

## 构建和部署边界

- 打包前对每个新建或复用 bundle 检查 MainData 是否唯一解析到 prefab GameObject；缺失、同短名冲突或类型错误报 `MAKER_PREFAB_REFERENCE_INVALID`，给出实际可选资源名，不能产出 zipmod。通过证据保存在 package `makerRows[].prefabReference`。
- P4 证据新增 `accessory-rig-ancestry-v029.tsv`、`accessory-skin-closure-v029-presave.tsv`、`accessory-skin-closure-v029-fresh.tsv`，由原有精确终端校验消费。
- 普通项目只提供当前 profile 和变更槽位，运行固定入口；本页不要求每次项目构建重复工具资格或人工算矩阵。
- 修改构建器需新发实验 manifest，保留旧版本。代码/输入/文档修复后先做反例和真实 bundle 验证，再部署测试；不把 SB3 可打开、磁盘替换完成或一次静态矩阵 PASS 写成用户视觉验收。
- CSV/MainData 变更可能被 Sideloader 启动缓存保留。热更新是否可用由部署器实际返回决定；若需重启，明确交代待加载的新包与原因，不能把磁盘新包的结果冒充为当前 Maker 结果。

樱庭绘麻参考任务 `01a06b69-ff66-73c2-94dc-5fd0189893f8` 的头发配饰导入保留了 Frame 0 Armature；这说明需要保持完整骨架基底，并不支持所有配饰统一添加或移除 90°。该任务的米制导出合同与本项目的厘米制合同不同，不可照抄比例参数；已清理的历史工具和中间文件也不是当前入口。
