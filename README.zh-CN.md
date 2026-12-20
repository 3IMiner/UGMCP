# UGMCP — Siemens NX MCP 服务器

**把 Siemens NX 接到本地 MCP 客户端：26 个类型化工具、Design Contract（设计契约）工作流，以及一个自包含的多客户端安装器。**

[English](README.md) · [Releases](https://github.com/3IMiner/UGMCP/releases) · [变更记录](CHANGELOG.md) · [MIT 许可证](LICENSE)

> 当前开发线：**0.2.0.dev0**，最新打包版本 **V1.6**。这是开发预览版；哪些经过验证、哪些还没有，见[验证状态](#验证状态)。

## 我们的工具是什么、整合了哪些项目

UGMCP 是一个**整合型**的 Siemens NX 本地 MCP 服务器：它以两个现有开源项目为基础，再叠加我们自己的验收工作和新的设计契约层。

| 来源 | 在本项目中的角色 | 整合进 UGMCP 的内容 |
| --- | --- | --- |
| [DreamEnding/NX_MCP](https://github.com/DreamEnding/NX_MCP)（MIT） | **基础项目** | 本仓库的早期代码和提交历史来自它：Python sidecar、Pydantic 类型化契约、带认证的回环 NX 桥（Python 批处理与 C# GUI 两个实现）、最初的 certified 工具，以及测试结构。 |
| [skyf0l/siemens-nx-mcp](https://github.com/skyf0l/siemens-nx-mcp)（本机参考实现） | **参考项目** | 研究其 NXOpen 调用链和验收经验；`nx_create_block`、`nx_boolean` 按 UGMCP 自己的桥/工具架构适配（不是整体照搬），映射见[从 siemens-nx-mcp 移植](docs/porting-from-siemens-nx-mcp.md)。 |
| 本仓库——导入基线之后的工作 | **整合与新增层** | 测量/检查工具（包围盒、体积、距离）、block/boolean 移植、NX2312/NX2412 真实 NX 验收、带真实客户端图标与 DSH bundle 支持的自包含多客户端安装器，以及 **Design Contract** 工具。 |

当前开发线：**0.2.0.dev0**，最新打包版本 **V1.6**，默认 MCP 工具面 **26 个工具**。

### 这一版真正新增的东西

- **Design Contract**：`nx_capture_contract` / `nx_verify_contract`——保存当前零件的 body 几何，在修改、重开或换版本后重新校验。这层编排已有检查工具，不是又一个 CAD 内核工具清单。
- **自包含安装器 + 多客户端接线**：一个 EXE 内嵌 Python、安装 NX 桥、检测 9 个 AI 助手；勾选谁就为谁写对应 MCP 配置，保留备份，并生成合规 DSH bundle。客户端卡片用该客户端的真实应用图标。
- **可复现验收**：当前线在 NX2312 与 NX2412 上做了带数值断言的真实 NX 运行，包括设计契约流程和两进程重启检查。

许可与来源说明在文末[来源与归属](#来源与归属)也有，核心是：基础代码来自 MIT 上游项目，必须保留其归属。

## 一次 MCP 调用到底调用了什么

MCP 客户端不会直接和 NX 对话。一次 `tools/call` 的路径是：

```text
AI 客户端（WorkBuddy、Codex、DSH 等）
  │ stdio，MCP JSON-RPC（initialize / tools/list / tools/call）
  ▼
nx_mcp.server sidecar（python.exe -m nx_mcp.server）
  │ Pydantic 校验 + 工作区路径检查
  │ BridgeClient.call(method, params) —— 带认证的回环 JSON-RPC
  ▼
NX 桥（C# GUI add-in 或 Python 批处理 journal，运行在 NX 主线程）
  │ NXOpen
  ▼
Siemens NX 工作零件
```

所以 `mcpServers.nx-mcp-portable` 只是告诉客户端**如何启动本地 stdio MCP 服务器**：`command`、`args`、环境变量。协议是 MCP；Python 是这个 sidecar 的实现语言。Node 写的 MCP 在同一个位置通常写 `npx`。

- sidecar 注册 **26 个类型化 MCP 工具**；其中 **24 个**一一映射到两个桥都实现的桥命令（`src/nx_mcp/nx_bridge.py` 与 `nx_gui_bridge/NxMcpGuiBridge.cs`，由 `tests/test_bridge_parity.py` 检查一致性）。
- **2 个**是 sidecar-only：`nx_capture_contract`、`nx_verify_contract`。它们在内部调用其它 MCP sidecar 工具，**不新增桥命令**。
- MCP 服务器本身基于官方 Python `mcp` SDK（`mcp.server.mcpserver.MCPServer`，stdio transport）。

| MCP 工具 | 调用的桥命令 | 实际发生的事 |
| --- | --- | --- |
| `nx_status` | `nx_status` | 读取桥/连接状态、NX 版本、活动零件与原生单位 |
| `nx_create_block` | `nx_create_block` | NXOpen 块特征构建器：创建、设置原点/长宽高、提交、设撤销标记 |
| `nx_boolean` | `nx_boolean` | NXOpen 布尔特征构建器，支持 unite / subtract / intersect |
| `nx_extrude` | `nx_extrude` | 对选中的草图执行 NXOpen 拉伸构建器 |
| `nx_measure_volume` | `nx_measure_volume` | NX 质量属性测量，并换算成工作零件单位 |
| `nx_capture_contract` | **无（sidecar-only）** | 依次调用 `nx_status`、`nx_list_bodies`、`nx_list_features`、`nx_list_sketches`、`nx_get_bounding_box`、`nx_measure_volume`，写出 `contracts/<name>.json` |
| `nx_verify_contract` | **无（sidecar-only）** | 调用同一批测量工具，按几何匹配 body 并报告差异 |

完整列表见下文[默认的 26 个工具](#默认的-26-个工具)。0.1 的旧工具默认隐藏，不在这个工具面里。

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

## 从源码构建

源码开发需要：Windows、本机 Siemens NX、Python 3.10+、Git，以及支持 stdio 的 MCP 客户端。

```powershell
git clone https://github.com/3IMiner/UGMCP.git
cd UGMCP
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -e ".[dev]"
```

包源码在 `src/nx_mcp`，会安装三个命令入口：`nx-mcp`（MCP 服务器）、`nx-mcp-smoke` 与 `nx-mcp-accept`（真实 NX runner `nx_mcp.real_runner`）。测试与静态检查：

```powershell
python -m pytest -q -p no:cacheprovider -m "not real_nx" --basetemp .pytest-tmp
python -m ruff check src tests
python -m mypy src/nx_mcp
```

针对某个 NX 安装构建 C# GUI 桥（它在打开的 NX 窗口里执行 NXOpen）：

```powershell
./nx_gui_bridge/build.ps1 -NxRoot "D:/Program Files/Siemens/NX2412"
# 输出：nx_gui_bridge/build/NxMcpGuiBridge.dll
```

构建脚本使用 .NET Framework `csc.exe` 与该 NX 安装的 `NXOpen.dll` 系列程序集。运行 Python 批处理桥和完整真实 NX 验收：

```powershell
python -m nx_mcp.real_runner --nx-root "D:/Program Files/Siemens/NX2412" --label NX2412
```

桥的加载方式（NX 启动加载或 File → Execute → NX Open）、签名、环境变量与配置见 [GUI 桥](docs/gui-bridge.md)；批处理桥启动与验收标准见[真实 NX 验收](docs/real-nx-validation.md)。

开发检出的 MCP 客户端条目示例（用绝对路径；桥和 sidecar 必须使用同一个 `NX_MCP_STATE_DIR`）：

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

## 安装器与便携包怎么构建

安装器是原生 WinForms 可执行文件，用 Windows 自带的 .NET Framework 编译器构建；构建时不需要 Visual Studio、NuGet 或 Python。仓库只存安装器源码和图标，不存大体积运行时。构建顺序：

1. **组装便携运行时** 到 `dist/nx-mcp-portable/`：一个可嵌入/分发的 Python 3.11（含 DLL 与标准库），并在 `Lib/site-packages` 里装好 `mcp>=2.2,<3`、`pydantic>=2.12,<3`、`pywin32`。同时放入：
   - `Lib/site-packages/nx_mcp/` ← 复制 `src/nx_mcp`
   - `nx-gui-bridge/` ← 复制 `nx_gui_bridge/`（C# 源码、菜单、构建脚本）
   - `examples/`，以及空的 `workspace/`、`state/`
   - `setup/` ← `installer/NativeGUI.cs`、`build_installer.cmd`、`app-icon.png`、`nxmcp-icon.png`、`icons/`（客户端图标）
2. **生成负载 zip**：把 `dist/nx-mcp-portable` 的**内容**（条目相对其根目录，不要顶层 `nx-mcp-portable/` 文件夹）压成 `build/nx-mcp-payload.zip`。先清掉 `__pycache__`；可以不含它自己那份 `NX-MCP-Installer.exe`。
3. **构建安装器**：在仓库根目录用 CMD 运行：

   ```cmd
   installer\build_installer.cmd
   ```

   脚本调用 `%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe`（`/codepage:65001`），在仓库根目录输出 `NX-MCP-Installer.exe`。它把客户端图标（`installer/icons/*.png` → `ClientIcons.<id>.png` 资源）嵌入；如果 `build/nx-mcp-payload.zip` 存在，也会把整个负载嵌入为 `NxMcpPortablePayload.zip`。没有负载时是依赖旁边 `python.exe` 的本地安装器；有负载时才是可单独分发的约 37 MB 单文件安装器。
4. **生成 Release zip**：把构建出的 `NX-MCP-Installer.exe` 复制到 `dist/nx-mcp-portable/`，再把该目录压成 `dist/NX-MCP-Portable-Vx.y.zip`，两个附件一起上传 GitHub Release。

运行时，独立安装器发现旁边没有 `python.exe` 时，会把自己内嵌的负载解压到 `%LOCALAPPDATA%\NX-MCP-Portable`；`--extract` 只解压并打印路径。入口：

```cmd
NX-MCP-Installer.exe
NX-MCP-Installer.exe --detect
NX-MCP-Installer.exe --install <NX 根目录>
NX-MCP-Installer.exe --uninstall <NX 根目录>
```

更完整的布局/打包说明见[构建 NX MCP 便携包](docs/portable-package.zh-CN.md)；安装器内部、客户端配置位置与资源嵌入见 [installer/README.zh-CN.md](installer/README.zh-CN.md)。下一节列出这些客户端接线会写入什么。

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
