# NX MCP 原生安装程序

这是一个 WinForms 图形安装程序（单 EXE，不调用 PowerShell），按“燕秀式”方式把
NX MCP 便携包装进已安装的 Siemens NX：检测 NX 根目录、编译 C# GUI 桥、安装
菜单和按钮 DLL、记录安装状态，并把便携包自动接到 DSH/DSH 的 MCP 配置中。

![界面预览](ui-preview.html)

## 文件

| 文件 | 用途 |
| --- | --- |
| `NativeGUI.cs` | 安装程序全部 C# 源码（聊天窗口、检测、安装、卸载、接线） |
| `build_installer.cmd` | 用 Windows 自带 .NET Framework 4.x `csc.exe` 构建 EXE |
| `app-icon.png` | 窗口图标源 |
| `ui-preview.html` | 界面结构预览（无需编译即可查看） |

## 构建

在 Windows 上打开 CMD（不是 PowerShell）：

```cmd
cd /d D:\path\to\NX_MCP
installer\build_installer.cmd
```

脚本使用 `%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe`，并通过
`/codepage:65001` 按 UTF-8 编译中文字符串，输出仓库根目录的
`NX-MCP-Installer.exe`。不需要 Visual Studio、不需要 NuGet、不需要 Python。

如果 `build\nx-mcp-payload.zip` 存在（由 `dist\nx-mcp-portable\` 压缩、不含顶层目录），
构建脚本会把整个便携运行时嵌入 EXE 的资源 `NxMcpPortablePayload.zip` 中。
这样的 `NX-MCP-Installer.exe` 可以单独下载运行：发现同目录没有 `python.exe` 时，
会自动解压内嵌负载到 `%LOCALAPPDATA%\NX-MCP-Portable` 再安装。
`NX-MCP-Installer.exe --extract` 只解压运行时并输出路径，便于诊断。

## 运行

```cmd
NX-MCP-Installer.exe                     :: 图形界面
NX-MCP-Installer.exe --detect            :: 仅列出检测到的 NX 安装
NX-MCP-Installer.exe --install <NX根目录> :: 静默安装
NX-MCP-Installer.exe --uninstall <NX根目录> :: 静默卸载
```

界面中的 NX 路径是**可编辑输入框**：既可以下拉选择检测结果，也可以粘贴或输入
任意 `<NX根目录>`（例如 `D:\Program Files\Siemens\NX2312`），或点“浏览”选择。
安装前会自动校验该目录是否像 NX 安装（需存在 `UGII` 等结构）。

## MCP 客户端选择（AI 助手）

安装器自动检测本机已安装的 AI 助手，并在界面中以两列卡片网格列出（每张卡片有对应客户端的真实应用图标、名称、检测状态和“接入”勾选框；已检测的默认勾选）：

| 客户端 | 配置位置 | 格式 |
| --- | --- | --- |
| WorkBuddy | `~/.workbuddy/mcp.json` | `mcpServers` JSON |
| Codex | `~/.codex/config.toml` | `[mcp_servers.nx-mcp-portable]` TOML |
| Claude Code | `~/.claude/mcp.json` | `mcpServers` JSON |
| CodeBuddy | `~/.codebuddy/mcp.json` | `mcpServers` JSON |
| DeepSeek Harness (DSH) | `~/.dsh/profiles/desktop` | 合规 bundle（`package.json` 含 `dsh.bundle.patch`、locale/icon），并通过 `dsh plugin --profile desktop install` 同步依赖 |
| Cursor | `~/.cursor/mcp.json` | `mcpServers` JSON |
| Claude Desktop | `%APPDATA%/Claude/claude_desktop_config.json` | `mcpServers` JSON |
| VS Code | `%APPDATA%/Code/User/mcp.json` | `mcpServers` JSON |
| Windsurf | `~/.codeium/windsurf/mcp_config.json` | `mcpServers` JSON |

- 安装时只向勾选的客户端写入条目 `nx-mcp-portable`（`command` 为自带
  `python.exe`，`args` 为 `-m nx_mcp.server`，并带 `NX_MCP_WORKSPACE` /
  `NX_MCP_STATE_DIR` 环境变量）；原配置的其它 server 保留。
- 首次修改某个配置前会生成 `<配置文件>.nxmcp-backup`；卸载时从所有检测到的
  客户端中移除 `nx-mcp-portable` 条目。
- 未检测到的客户端仍可手动勾选（会创建其配置目录），适合客户端装在非默认
  位置的情况。
- DSH 接线由安装器生成合规 bundle 文件（含 `dsh.bundle.patch`、locale、icon），
  再调用 `dsh plugin --profile <name> install` 同步 pnpm 依赖；重启 DSH 后会
  加载 `@local/nx-mcp-portable`（26 个 NX MCP 工具）。
- 写入完成后需要重启/重载对应 AI 助手；WorkBuddy、Claude Code、Codex 等
  新会话启动时读取配置。

## 打包与发布

仓库不提交运行时数据和大体积便携产物。发布时另做一个 zip：

1. 按 `docs/portable-package.zh-CN.md` 组装 `nx-mcp-portable/`；
2. 将本目录构建的 `NX-MCP-Installer.exe` 放到便携包根目录；
3. 打 zip 传到 GitHub Releases，不要把 `state/`、`workspace/`、
   `YanxiuMoldUg16.1/` 或 `.dsh-pilot/` 提交到 Git。
