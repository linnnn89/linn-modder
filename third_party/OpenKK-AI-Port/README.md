# OpenKK-AI-Port (Legacy V1)

[中文说明](#中文简介) | [English Overview](#english-overview)

---

## 中文简介

**OpenKK-AI-Port** 是一套面向 **Koikatsu / 恋活 (KK)** 社区的开源 AI 辅助 3D 模型移植（Porting）工作流、工艺文档、Blender / SB3UGS / Unity 5.6 打包脚本与 Maker / MaterialEditor (ME) MCP 控制桥接工具集（Legacy V1 路线）。

本仓库完整开源了 **人机协同（Human-in-the-Loop）Legacy V1 移植体系**，面向支持 Agent Skill / MCP 的任意 AI 编程助手（Codex、Claude Code、Antigravity 等）以及熟悉 Blender 与恋活 Mod 制作的创作者：

- **P0 素体拟合（KKLive 原生参数 + ABMX 残差）**：通过 Blender 插件 `tools/p0-kklive-blender-addon/` 与 `KKChara.BepInEx` 实时桥接，对源模型执行原生身体滑块拟合 + ABMX 残差求解，导出带 Authority 门禁的专属素体。
- **P1 / P2 / P3 服装修模、接骨与分层权重（人工视觉门禁）**：以 AI 辅助脚本 + 三份可编辑验收工程（源 T-Pose 服装、原始材质拟合、实际分色渲染）完成静态穿模处理、原生动骨保留、分层权重修复、极限多视角姿态校验，以及 **传统半脱（`半脱` / `half`）衣物语义裁剪与导出前验收**（见 [docs/clothing-p0-p5/P3_半脱衣物语义裁剪与导出前验收_V001.md](docs/clothing-p0-p5/P3_半脱衣物语义裁剪与导出前验收_V001.md)）。
- **P4 / P5 服装与配饰白模打包（SB3 模板克隆路线）**：使用 `tools/clothing-sb3-packer/` 基于 SB3UGS 与 Unity 5.6.2f1 + KMT 将 `normal` / `half` 双状态服装及配饰打包为标准 `.zipmod`，支持 MainTex LUT 校色与 ME 后置回放。
- **H01 – H17 头模标准流程**：涵盖纯净头部提取、115 表情形态键制作与网页四宫格视觉验收、独立 XYZ 分轴缩放与眼嘴手动对齐、完整原生下颈保留与平滑接颈、四套 UV 绑定、瞳孔烘焙与 `Head SB3 V002` 打包交付。
- **AI Maker & MaterialEditor MCP (`mcp/kk-maker-me-mcp/`)**：提供基于本地文件队列的 Koikatsu (KK) Maker 后台相机、截图、姿态、服装状态（正常/半脱/全脱）、读/存卡、热重载与 MaterialEditor 材质/贴图/肤色/ABMX 控制工具，全流程带 SHA-256 与实例身份门禁。

> **生态自由组合提示**：GitHub 社区中目前已存在多种 **Unity MCP 自动打包、自动化权重迁移与自动贴合** 等相关开源项目——**也就意味着，社区里已经有人把最难的部分解决了**。本仓库旨在提供一条完整跑通的工程串联参考（给大伙指一个方向），你可以完全按照自己的喜好与项目需求，自由组合、替换社区中的各类开源工具与更强的 AI 模型。

> **开源边界说明**：本仓库**仅包含纯源码、工艺文档、Agent Skill 与配置模板**，**不包含**任何第三方二进制程序（`.dll` / `.exe`）、游戏原版资源（`.unity3d`）、第三方 `.zipmod` 模板、颜色查找表（`.cube`）或角色私模。请先阅读 [ASSETS_CHECKLIST.md](ASSETS_CHECKLIST.md) 与 [QUICKSTART.md](QUICKSTART.md) 准备外部前置工具。

---

## English Overview

**OpenKK-AI-Port** is an open-source (GPL-3.0) **Legacy V1** AI-assisted 3D-character-to-**Koikatsu (KK)** porting toolkit, process documentation suite, Blender/SB3UGS/Unity 5.6 packaging pipeline, and stdio MCP server for Maker & MaterialEditor control.

> **Mix & Match with Community OSS**: Several open-source projects on GitHub already exist for Unity MCP packaging, automated weight transfer, and automated garment fitting — meaning **the hardest technical pieces have already been solved by the community**. This repository is shared as an end-to-end reference to point a practical direction; feel free to swap in or combine any open-source tools and AI models according to your own workflow preferences.

### Key Capabilities

| Module | Directory | Description |
| --- | --- | --- |
| **Agent Skills** | `skills/kk-clothing-port-legacy/`<br>`skills/kk-headmod-port-legacy/` | Self-contained SOP skills for Codex / Claude Code / Antigravity covering clothing P0–P5 (including legacy half-off `normal`/`half` cloth trimming) and headmod H01–H17 (115 expressions + manual XYZ alignment). |
| **Process Docs** | `docs/clothing-p0-p5/`<br>`docs/headmod-h01-h17/` | Full step-by-step engineering specifications, visual gate checklists, layer-color review rules, half-off garment semantics, high-heel pose handoff, and headmod splice/UV/material guides. |
| **P0 KKLive Addon** | `tools/p0-kklive-blender-addon/` | Blender add-on and live bridge for KK native body slider solving + ABMX residual fitting + ME restore helpers. |
| **Clothing SB3 Packer** | `tools/clothing-sb3-packer/` | SB3UGS template-cloning packer (`fast_pipeline_r048`), sibling stage deps (`deps/`), and Unity 5.6 Editor C# scripts supporting `normal`/`half` clothing states, accessories, and MainTex LUT/ME replay. |
| **Headmod SB3 Packer & Helpers** | `tools/headmod-sb3-packer/`<br>`tools/headmod-blender-helpers/` | Head FBX exporter, Head SB3 V001/V002 builders, binding/texture patchers, zipmod controllers, 115-expression ABI JSONs, and H01–H13 Blender helper scripts. |
| **Maker & ME MCP + Plugins** | `mcp/kk-maker-me-mcp/`<br>`mcp/kkchara-bepinex-bridge/`<br>`mcp/kk-me-texture-transfer/` | Stdio JSON-RPC MCP server for KK Maker & MaterialEditor, plus C# source for `KKChara.BepInEx`, `KKChara.LiveMakerControl`, and `KKMEWearableController`. |
| **Utilities** | `scripts/` | Environment prerequisite verifier (`check_env.py`) and open-source hygiene auditor (`audit_open_source_hygiene.py`). |

---

## Architecture / 总体架构

```mermaid
flowchart LR
    SRC["Source 3D Model<br/>(MMD / PMX / FBX)"] --> P0["P0: KKLive Body Solver<br/>(Native Sliders + ABMX)"]
    P0 --> P13["P1–P3: Blender Fitting, Rigging,<br/>Weights & Half-Off Trimming<br/>(Layer-Color Visual Gates)"]
    P13 --> CL_PK["P4–P5: Clothing SB3 Packer<br/>(SB3UGS + Unity 5.6 KMT)"]
    SRC --> H01["H01–H02: Head Extraction &<br/>115-Expression 4-Grid QA"]
    H01 --> H03["H03–H13: Manual XYZ Align,<br/>Neck Splice, 4-UV & Pupils"]
    H03 --> HD_PK["H14–H17: Head SB3 V002<br/>& Zipmod Packaging"]
    CL_PK --> KK["Koikatsu (KK) Maker Runtime"]
    HD_PK --> KK
    MCP["AI Agent / MCP Client<br/>(kk-maker-me-mcp)"] <-->|"File Queue + SHA-256 Guards"| BRIDGE["KKChara.BepInEx &<br/>KKMEWearableController"]
    BRIDGE <--> KK
```

---

## Quick Start / 快速开始

1. Check required external tools & assets in **[ASSETS_CHECKLIST.md](ASSETS_CHECKLIST.md)**.
2. Copy `kkport.config.example.json` to `kkport.config.json` and fill in your local tool paths (`KK_GAME_ROOT`, `SB3UGS_DIR`, `UNITY56_EXE`, `BLENDER_EXE`, etc.).
3. Verify your environment:
   ```bash
   python scripts/check_env.py --config kkport.config.json
   ```
4. Follow **[QUICKSTART.md](QUICKSTART.md)** to compile the BepInEx plugins and register `mcp/kk-maker-me-mcp/kkchara_maker_me_mcp.py` with your AI coding assistant.

---

## Credits & Attribution / 致谢与鸣谢

This project stands on the shoulders of generous Koikatsu modding educators and open-source maintainers:

- **`coolcoffee`** (Pixiv ID `15435629`, https://www.pixiv.net/users/15435629) — Deepest gratitude for the 21-episode Koikatsu clothing creation tutorial ([artworks/102008813](https://www.pixiv.net/artworks/102008813)), the 7-episode Koikatsu headmod demonstration ([artworks/113208684](https://www.pixiv.net/artworks/113208684)), and the template-cloning methodology that inspired this entire workflow. We strictly honor `coolcoffee`'s explicit wishes: **free sharing, non-commercial use only, and never re-uploading tutorial videos to public video sites.**
- **`Eleanor`** (Pixiv ID `45994978`, https://www.pixiv.net/users/45994978) — Thank you for the foundational written headmod guide (`KK Head mod教程 v0.2.3`).
- **`SB3Utility` / `SB3UGS`** (https://github.com/enimaroah/SB3Utility) — Essential Unity asset / prefab inspection and assembly engine used externally by the SB3 packers. Because `SB3Utility` carries no explicit open-source license, **no SB3Utility binaries or source code are bundled in this repository**; users must obtain it directly from upstream.
- **`IllusionMods` Community Ecosystem** — Thank you to the authors and maintainers of `KoikatsuModdingTools` (MIT), `KK_MaterialEditor` (GPL-3.0), `BepInEx` (LGPL-2.1), `KKAPI` (LGPL-3.0), `KKABMX` (LGPL-3.0), `BepisPlugins` / `Sideloader` (LGPL-3.0), `ModBoneImplantor` (MIT), and `KK_DynamicBoneEditor`.

See **[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)** for the full license matrix and GPL-3.0 rationale.

---

## Community Ethics & Anti-Abuse Notice / 社区伦理与反滥用声明

- **Respect Original Model Authors / 尊重原作者分发协议**：在使用本工具链移植任何 MMD、游戏解包或第三方 3D 模型前，必须严格遵守原始模型作者的二次分发、改造与非商用条款。
- **Non-Commercial & No Bulk Reposting / 禁止商用与批量倒卖**：严禁使用本工具链批量盗搬、倒卖、付费售卖或商业变现他人模型作品。
- **Research & Personal Modding / 仅供学习与个人制作**：本项目以 GPL-3.0 开源发布，旨在促进技术交流与个人创作，任何违反第三方版权或社区规范的行为均与本项目无关。

---

## License

Licensed under the **GNU General Public License v3.0 (GPL-3.0)**. See [LICENSE](LICENSE).
