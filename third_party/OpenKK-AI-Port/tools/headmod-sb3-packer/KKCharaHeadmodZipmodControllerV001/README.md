# KKChara Headmod Zipmod Controller V001

本控制器复用已经通过服装 P5 实机验证的 `KKCharaZipmodAuthoringV001` 公共入口，不复制、不修改该通用工具。它只增加 Headmod 专用合同和第二层证据：

- 只接受精确哈希的 H09/H10 离线候选及其验收文件；
- 固定 Maker Head Type category `100` 与原生 17 列字段顺序；
- 固定 `p_cf_head_00` / `p_cf_head_00_hit` 为 `GameObject` fresh-open 探针；
- 固定 `cf_m_face_00`、`cf_face_00_t`、`cf_face_00_mc` 与缩略图 Texture2D 探针；
- 复用底层 GUID、category/list ID、归档路径碰撞扫描；
- 复用 Unity 5.6.2f1 缩略图 bundle、zip fresh-open/CRC/逐条目哈希；
- 明确区分 `headmodPayloadCount=1` 与 `headmodFilesModified=0`；
- 包构建与游戏部署是两个独立门禁。

## 构建

```powershell
& '<OPENKK_ROOT>\.venv\Scripts\python.exe' `
  'tools/headmod-sb3-packer/KKCharaHeadmodZipmodControllerV001\build_headmod_zipmod.py' `
  '<versioned-headmod-package-job.json>'
```

构建完成状态仅为 `PASS_HEADMOD_ZIPMOD_PACKAGE_FRESH_AUDIT_NOT_DEPLOYED`。这不是安装、Sideloader 解析、运行时或视觉验收。

## 部署

部署入口必须同时取得版本化 job 和独立的精确哈希授权文件：

```powershell
& '<OPENKK_ROOT>\.venv\Scripts\python.exe' `
  'tools/headmod-sb3-packer/KKCharaHeadmodZipmodControllerV001\deploy_headmod_zipmod.py' `
  '<same-job.json>' '<exact-hash-deployment-authorization.json>'
```

授权必须锁定 job、package evidence、zipmod、目标目录、GUID 与 Head Type list ID。底层仍执行进程门禁、部署前二次碰撞扫描、同目录临时文件、`fsync`、原子改名和安装后哈希核对。控制器不启动游戏，不创建或修改人物卡，也不覆盖已有 zipmod。

## 测试

```powershell
& '<OPENKK_ROOT>\.venv\Scripts\python.exe' -m unittest discover `
  -s 'tools/headmod-sb3-packer/KKCharaHeadmodZipmodControllerV001\tests' -v
```

工具使用 Python 标准库；不需要 `numpy`。`numpy` 仍可作为模型构建阶段依赖，但不应成为 zipmod 打包/部署控制器的额外故障点。
