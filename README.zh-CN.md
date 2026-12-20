# UGMCP — Siemens NX MCP 服务器

**把 Siemens NX 接到本地 MCP 客户端：26 个类型化工具、Design Contract（设计契约）工作流，以及一个自包含的多客户端安装器。**

[English](README.md) · [Releases](https://github.com/3IMiner/UGMCP/releases) · [变更记录](CHANGELOG.md) · [MIT 许可证](LICENSE)

> 当前开发线：**0.2.0.dev0**，最新打包版本 **V1.6**。这是开发预览版；哪些经过验证、哪些还没有，见[验证状态](#验证状态)。

## UGMCP 是什么

UGMCP 是面向 Siemens NX 的本地 MCP（Model Context Protocol）服务器。支持 MCP 的 AI 助手通过 stdio 启动 Python sidecar；sidecar 负责校验类型化请求，再通过本机带认证的 NX 桥，把 NXOpen 调用放到 NX 主线程执行。这样，智能体拿到的是一套有类型、可检查的 CAD 工具面。

客户端配置里的 `command` / `args`（例如 `python.exe -m nx_mcp.server`）是**本地 stdio MCP 服务器的标准启动方式**；Node 写的 MCP 通常在同一位置写 `npx`。真正的协议是 MCP JSON-RPC，Python 只是这个 sidecar 的实现语言，不是“套壳”。

### 这一线做了什么

- **Design Contract（设计契约）**：`nx_capture_contract` 和 `nx_verify_contract` 把“这次修改有没有把模型改坏”变成可重复的测量校验。它编排已有检查工具，不是把 CAD 工具清单再抄一遍。
- **自包含安装器 + 多客户端接线**：一个 EXE 内嵌 Python 运行时、安装 NX 桥，自动检测 9 个 AI 助手；你勾选谁，它就为谁写对应的 MCP 配置，并保留备份、生成合规的 DeepSeek Harness bundle。每张客户端卡片使用该客户端的**真实应用图标**。
- **真实 NX 验收**：当前线在 NX2312 和 NX2412 上做了带数值断言的验收，覆盖设计契约完整往返和两进程重启。

## 安装（推荐）

从 [Releases](https://github.com/3IMiner/UGMCP/releases/tag/V1.6) 下载：

- **`NX-MCP-Installer.exe`**：单文件自包含安装器（约 37 MB），不需要另外安装 Python。
- **`NX-MCP-Portable-V1.6.zip`**：便携包，内含同样的安装器与运行时。

步骤：

1. **完全关闭 Siemens NX**；
2. 运行安装器，选择 NX 安装根目录（例如 `D:/Program Files/Siemens/NX2412`）；
3. 在 **“AI 助手 / MCP 客户端”** 卡片网格里勾选要接入的助手（已检测到的默认勾选）；
4. 点击 **安装**；
5. **重新启动 NX**，让启动桥加载；**重启所选的 AI 助手**（DeepSeek Harness / DSH 需要完全退出再打开）；
6. 让助手调用 `nx_status`；桥在线时会返回 `connected: true`、NX 版本与 `bridge_implementation`。

运行位置：

| 项目 | 位置 |
| --- | --- |
| 便携运行时与 `nx_mcp` 包 | `%LOCALAPPDATA%/NX-MCP-Portable` |
| NX 桥 DLL 与菜单文件 | `<NX 根目录>/NXMCP` |
| 桥状态与 `bridge.json` | `%LOCALAPPDATA%/NX-MCP-Portable/state` |
| 默认工作区 | `%LOCALAPPDATA%/NX-MCP-Portable/workspace` |
| 设计契约文件 | `<工作区>/contracts/<name>.json` |

### 安装器支持的 AI 助手

| 助手 | 写入位置 |
| --- | --- |
| WorkBuddy | `~/.workbuddy/mcp.json`（`mcpServers` JSON） |
| Codex | `~/.codex/config.toml`（`[mcp_servers.nx-mcp-portable]` TOML） |
| Claude Code | `~/.claude/mcp.json` |
| CodeBuddy | `~/.codebuddy/mcp.json` |
| DeepSeek Harness（DSH） | profile bundle `@local/nx-mcp-portable`，用 `dsh plugin --profile desktop install` 同步依赖 |
| Cursor | `~/.cursor/mcp.json` |
| Claude Desktop | `%APPDATA%/Claude/claude_desktop_config.json` |
| VS Code | `%APPDATA%/Code/User/mcp.json` |
| Windsurf | `~/.codeium/windsurf/mcp_config.json` |

安装器只增删 `nx-mcp-portable` 这一项，保留其他 MCP server；第一次修改已有配置前会写 `<配置>.nxmcp-backup`；卸载时只移除本条目。DSH bundle 带有规范的 `dsh.bundle.patch` 清单、locale/icon 元数据和正确的 profile 依赖链接。

## 手动开发环境

需要：Windows、本机 Siemens NX、Python 3.10+、Git，以及支持 stdio 的 MCP 客户端。

```powershell
git clone https://github.com/3IMiner/UGMCP.git
cd UGMCP
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -e ".[dev]"
```

开发检出的 MCP 配置示例（用绝对路径，并保证桥与 sidecar 的 `NX_MCP_STATE_DIR` 相同）：

```json
{
  "mcpServers": {
    "nx-mcp-portable": {
      "command": "C:/src/UGMCP/.venv/Scripts/python.exe",
      "args": ["-m", "nx_mcp.server"],
      "env": {
        "NX_MCP_WORKSPACE": "C:/NX_MCP_WORKSPACE",
        "NX_MCP_STATE_DIR": "C:/Users/<you>/.nx-mcp"
      }
    }
  }
}
```

C# GUI 桥的构建、签名与启动加载见 [GUI bridge](docs/gui-bridge.md)；Python 批处理桥的启动与验收命令见 [真实 NX 验收](docs/real-nx-validation.md)。CAD 调用前需要先启动桥；`nx_status` 可以在没有桥时调用，用来查看连接状态。

## 默认的 26 个工具

| 类别 | 工具 |
| --- | --- |
| 会话 | `nx_status` |
| 零件文件 | `nx_create_part`、`nx_open_part`、`nx_save_part`、`nx_close_part` |
| 草图 | `nx_create_sketch`、`nx_sketch_line`、`nx_sketch_rectangle`、`nx_finish_sketch` |
| 建模 | `nx_create_block`、`nx_extrude`、`nx_make_solid`、`nx_boolean` |
| 测量 | `nx_get_bounding_box`、`nx_measure_body`、`nx_measure_volume`、`nx_measure_distance` |
| 查询 | `nx_list_sketches`、`nx_list_bodies`、`nx_list_features` |
| 导出 | `nx_export_step`、`nx_export_stl` |
| 恢复与视图 | `nx_undo`、`nx_fit_view` |
| 设计契约 | `nx_capture_contract`、`nx_verify_contract` |

所有工具都有类型化输入、结构化结果和 MCP 操作提示。几何与测量值使用当前工作零件的原生单位（`nx_status.units` 为 `mm` 或 `inch`）。工具返回的对象 ID 只属于当前 NX 会话，重开零件后不是永久标识。

0.1 的旧工具默认隐藏、不在本工具面中，见[0.1 → 0.2 迁移](docs/migration-0.2.md)。STEP → USD 是独立的验证示例，不是 MCP 工具；测量语义见[测量契约](docs/inspection-contract.md)。

## Design Contract：这一版的新层

设计契约是当前工作零件的 JSON 几何快照：保存一次，继续改模型，然后在修改后、重开后或换 NX 版本后验证。

```text
nx_create_part({"path":"demo/block.prt","units":"mm"})
nx_create_block({"length":20,"width":10,"height":5})
nx_capture_contract({"name":"block-v1"})
nx_verify_contract({"name":"block-v1"})       → passed: true

nx_create_block({"length":5,"width":5,"height":5,"origin":{"x":0,"y":0,"z":0}})
nx_boolean({"operation":"subtract","target_id":"<body id>","tool_ids":["<cutter id>"]})
nx_verify_contract({"name":"block-v1"})       → passed: false; issues: ["volume expected 1000, actual 875 ..."]
```

`nx_capture_contract(name)` 会把 body 数量、每个 body 的类型（solid 或 other）、solid 体积与单位、绝对坐标系包围盒（minimum、maximum、dimensions）、特征数与草图数写入工作区的 `contracts/<name>.json`。名字只允许 1–64 个 `[A-Za-z0-9._-]` 字符，且目标路径必须落在工作区内。

`nx_verify_contract(name, rel_tol=1e-4, abs_tol=1e-6)` 重新测量当前零件，按几何特征匹配契约里的 body 与当前 body，不依赖会失效的对象 ID。返回 `passed`、`matched_bodies`、期望/实际的单位与 body 数，以及列出体积、包围盒、单位或 body 数量变化的 `issues`。两个容差都可配置；单位变化直接判定失败。

设计说明：

- 这是 **body 级的几何契约**，用于回归和智能体验证，不是完整的特征历史或 PMI 检查器；
- 包围盒取工作零件绝对坐标系，因此平移也会判为变化；曲面件包围盒来自 NX 查询，可能是保守值；
- 非 solid 的 body 不检查体积，但仍检查包围盒与数量；
- 这两个工具在 sidecar 编排已有测量工具，**不增加桥命令**，也刻意不依赖 `nx_measure_body`（见已知缺口）。

## 示例流程：建块，再验证一次修改

| 步骤 | 调用 | 说明 |
| --- | --- | --- |
| 1 | `nx_status` | 确认桥状态，检查没有意外的活动零件 |
| 2 | `nx_create_part` | `{"path":"demo/block.prt","units":"mm"}` |
| 3 | `nx_create_block` | `{"length":20,"width":10,"height":5}` |
| 4 | `nx_capture_contract` | `{"name":"block-v1"}` |
| 5 | `nx_verify_contract` | `{"name":"block-v1"}`：应为 `passed: true` |
| 6 | `nx_save_part`、`nx_close_part`、`nx_open_part` | 重开后再次验证：契约不依赖对象 ID |
| 7 | `nx_create_block` + `nx_boolean` | 加一个 cutter block 并做切除 |
| 8 | `nx_verify_contract` | 应为 `passed: false`，issues 指向体积变化 |
| 9 | `nx_undo` 两次 + `nx_verify_contract` | 撤销 boolean 与 cutter；应为 `passed: true` |

保存、关闭、重开都使用工作区相对路径。刚打开的零件会得到新的对象 ID，继续建模前先用 `nx_list_bodies` 查询。

## 安全与范围

- **工作区：** 文件参数都是工作区相对路径，两端都会检查边界；命令作用于当前工作零件，不遍历整个装配树。
- **状态目录：** 桥只监听 `127.0.0.1` 并校验请求认证；`bridge.json` 含会话令牌，请保持状态目录私有。一个状态目录只对应一个桥。
- **恢复：** 若 `details.execution_state` 为 `unknown`，不要盲目重放修改命令，应先检查模型。回滚失败会阻止后续写入直到显式恢复，见[恢复约定](docs/architecture.md#object-and-operation-lifecycle)。
- **保存/关闭：** 保存失败会返回错误并保留撤销历史；“保存后关闭”不会静默丢弃零件。
- **不在范围内：** 远程网络暴露、Teamcenter 托管会话、装配级修改。

## 验证状态

| 范围 | 结果 |
| --- | --- |
| 非 NX 测试套件 | 528 passed、28 skipped；4 个既有的 Windows ACL GUI 启动测试在本环境失败，本功能线之前也同样失败。 |
| 真实 NX2412（Python 批处理桥） | 11 个验收测试通过（原有 10 个 + 设计契约 1 个），另加两进程重启测试 1 个；产物在 `build/real-nx-nx2412-contract3`。 |
| 真实 NX2312（Python 批处理桥） | 11 个验收测试通过 + 重启测试 1 个；产物在 `build/real-nx-nx2312-contract`。 |
| C# GUI 桥 | 能针对 NX 程序集构建，并通过 parity / host 测试；本候选的交互式 GUI 桥真实 NX 验收仍需重跑。 |

已知缺口：

- `nx_measure_body` 在 NX2412 上对普通实体返回 NX 的“expects a facet topology”API 错误；Design Contract 流程已避开它，修复该工具属于后续工作。
- XZ/YZ 平面的草图直线/矩形坐标处理仍需修正；目前验证过的是 XY 路径。
- 真实 NX 证据覆盖 Python 批处理桥；GUI 桥请按它自己的指南与限制使用。

真实证据位于构建工作区的 `build/real-nx-nx2412-contract3` 与 `build/real-nx-nx2312-contract`；命令与判定标准见[真实 NX 验收](docs/real-nx-validation.md)。mock 测试不能代替真实 NX 行为认证。

## 开发与测试

```powershell
python -m pytest -q -p no:cacheprovider -m "not real_nx" --basetemp .pytest-tmp
python -m nx_mcp.real_runner --nx-root "D:/Program Files/Siemens/NX2412"
```

`nx_mcp.real_runner` 会启动批处理桥、运行真实 NX 测试文件、停止桥、执行两进程重启检查并收集运行时证据。新工具应补单元测试与真实 NX 测试，并保持输入/输出 schema 类型化；参见 [CONTRIBUTING.md](CONTRIBUTING.md) 与 `CLAUDE.md`。

## 仓库结构

| 路径 | 内容 |
| --- | --- |
| `src/nx_mcp/` | sidecar 服务与工具（`certified.py`、`design_contract.py`）、契约、桥客户端、真实运行器 |
| `nx_gui_bridge/` | C# NX GUI 桥及构建脚本 |
| `installer/` | WinForms 安装器、客户端图标、README |
| `tests/` | 单元、集成、fake-NX 与真实 NX 测试 |
| `docs/` | 架构、验收、迁移、契约与指南 |
| `examples/` | 批处理桥 journal 与示例 |

## 文档

- [架构](docs/architecture.md)：进程边界、回环协议、对象生命周期与恢复
- [GUI 桥](docs/gui-bridge.md)：构建、签名、启动加载、配置
- [真实 NX 验收](docs/real-nx-validation.md)：runner、判定标准、证据
- [便携安装包](docs/portable-package.zh-CN.md)：安装器与运行时布局（中文）
- [从 siemens-nx-mcp 移植](docs/porting-from-siemens-nx-mcp.md)：参考工具如何映射进本项目
- [测量契约](docs/inspection-contract.md)：测量语义与单位
- [MCP SDK v2 迁移](docs/migration-mcp-sdk-2.md)：官方 SDK 依赖与客户端兼容性
- [0.1 → 0.2 迁移](docs/migration-0.2.md)：旧工具变化
- [STEP → USD 验证](docs/usd-validation.md)：独立转换检查
- [变更记录](CHANGELOG.md) · [发布检查清单](RELEASE.md) · [安全策略](SECURITY.md)

## 来源与归属

本仓库的早期代码与提交历史源自 [DreamEnding/NX_MCP](https://github.com/DreamEnding/NX_MCP)（MIT 许可证，原作者包括 Chream 与 Skyf0l）；原项目的版权与 MIT 许可声明适用于那部分代码。block/boolean 实现同时参考了本机 `skyf0l/siemens-nx-mcp` 参考项目，见[从 siemens-nx-mcp 移植](docs/porting-from-siemens-nx-mcp.md)。

在导入基线之后，本仓库新增的工作包括：类型化测量与检查工具、在 NX2312 与 NX2412 上的 block/boolean 验收、带多客户端 MCP 配置与 DSH bundle 支持的自包含安装器，以及 Design Contract 工具。本 README 为本项目重写，没有复刻原项目的文档正文。

## 许可证

MIT，见 [LICENSE](LICENSE)。
