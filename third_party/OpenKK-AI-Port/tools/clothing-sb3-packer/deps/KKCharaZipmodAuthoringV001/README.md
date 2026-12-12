# Koikatsu zipmod 配置化编写与部署 V001

本工具把“主资源包、Maker CSV、预览图、manifest、冲突扫描、归档 fresh-open、部署”拆成可审计步骤。它不修改 FBX、P4/P5 主 bundle、人物卡或 Headmod。

## 入口

```powershell
& '<OPENKK_ROOT>\.venv\Scripts\python.exe' .\build_zipmod.py .\your-config.json
& '<OPENKK_ROOT>\.venv\Scripts\python.exe' .\deploy_zipmod.py .\your-config.json
```

构建器始终 fail-if-exists：`workDirectory`、zipmod 和证据文件只要已存在就拒绝覆盖。每轮测试应使用新的版本号、GUID/list ID 或至少新的输出版本目录。

## 可自定义内容

- `manifest`：GUID、mod 名称、版本、作者、说明、网站、适用游戏；
- `payloads`：任意数量的 `.unity3d` 或其他合法 zipmod 文件及其 zip 内路径，可固定 SHA-256；
- `makerLists`：任意 category、CSV 文件名、字段顺序和多行数据，因此 Top、Bottom、手套、袜子、鞋、头发、饰品等都能复用；
- `Name`：Maker 中显示的名称；
- `ID`：按 `(category, ID)` 做安装目录碰撞扫描；
- `MainAB/MainData`：主 bundle 的虚拟路径与精确 Animator/prefab 名；
- `thumbnail`：输入 PNG/JPG/TGA、Texture2D 名、缩略图 bundle 路径、最大尺寸；
- `ThumbAB/ThumbTex`：Maker 缩略图引用；
- `deployment`：游戏根、测试目录、阻断进程和部署证据路径。

## Maker Top CSV 合同

Top 使用 category `105`。当前原生字段顺序是：

```text
ID,Kind,Possess,Name,MainManifest,MainAB,MainData,NormalData,StateType,Coordinate,NotBra,Sex,OverBodyMaskAB,OverBodyMask,OverBraMaskAB,OverBraMask,MainTexAB,MainTex,ColorMaskAB,ColorMaskTex,MainTex02AB,MainTex02,ColorMask02AB,ColorMask02Tex,KokanHide,ThumbAB,ThumbTex
```

CSV 以 UTF-8 BOM 写入，前三行为 category、distribution number、原生表路径或 `0`。`MainAB` 和 `ThumbAB` 不带 `abdata/`；zip 内物理路径带 `abdata/`。构建器会验证两者闭包，并按 category+ID 扫描冲突。

## 预览图工序

预览图不能作为散装 PNG 直接填入 CSV。Unity `5.6.2f1` 项目把输入图片导入为唯一的 Texture2D，关闭 mipmap、Clamp、Bilinear，以确定名称构建独立 asset bundle。随后：

1. Unity 立即 fresh-reopen 该 bundle；
2. `SB3UtilityScript.exe` 再独立打开并按 Texture2D 名查找；
3. CSV 的 `ThumbAB/ThumbTex` 必须与归档路径和 Texture2D 名一致。

同理，主包可通过 `sb3Probes` 按 `Animator` 与 `MainData` 做只读 fresh-open。SB3 探针不保存资源包。

## 安全门禁

- 构建前固定输入文件哈希；
- 扫描游戏 `mods` 中所有 zipmod 的 GUID、category/list ID、zip 内路径；
- 随机抽取正常同 category 包，记录其 `MainAB/MainData/ThumbAB/ThumbTex` 结构；
- zip 创建后重新打开，执行 CRC、条目集合、逐条目字节和 CSV/manifest 解析；
- 部署前再次扫描碰撞，并在复制前、原子改名前、安装后执行游戏/Unity/SB3 进程门禁；
- 目标文件必须不存在，先写同目录独占临时文件、`fsync`、核对 SHA-256，再原子改名；
- 工具不启动游戏，不创建或修改人物卡。

部署完成只代表 `ZIP_INSTALLED`。仍需在 clean game session 中证明 Sideloader 解析、实际 bundle/Animator、运行时组件与视觉动作表现，才能继续标记 `SIDELOADER_RESOLVED`、`RUNTIME_PROVEN` 或 `VISUAL_ACCEPTED`。
