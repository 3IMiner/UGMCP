# 构建 NX MCP 便携包

本文只讲如何把仓库源码组成一个可双击安装的 zip。普通开发者可继续按
`README.zh-CN.md` 的源码方式安装；便携包是给最终用户或 DSH 插件场景准备的。

## 目录结构

```
nx-mcp-portable/
  python.exe, python311.dll, Lib/, ...   # 内嵌 Python 3.11 + mcp/pydantic/pywin32
  nx-gui-bridge/
    NxMcpGuiBridge.cs, EntryLoader.cs, build.ps1, menus/
  dsh-bundle/
    cordis.patch.yml, package.json
  workspace/                             # 空目录
  state/                                 # 空目录
  examples/
  Python source of nx_mcp under Lib/site-packages/nx_mcp
  NX-MCP-Installer.exe                   # 由 installer/build_installer.cmd 构建
```

便携包中大件（Python 运行时、`dist/`、state/workspace、下载的燕秀样例）都通过
`.gitignore` 排除；只有 `installer/` 的源码和构建脚本入库。

## 组装步骤（Windows）

1. 准备一个 Python 3.11 内嵌发行版，安装依赖到 `Lib/site-packages`：
   `mcp>=2.2,<3`、`pydantic>=2.12,<3`、`pywin32`。
2. 把仓库 `src/nx_mcp/` 作为 `nx_mcp` 包复制到 `Lib/site-packages/`。
3. 复制仓库 `nx_gui_bridge/`（含 `EntryLoader.cs` 与 `menus/`）为便携包的
   `nx-gui-bridge/`。
4. 复制仓库 `examples/` 到便携包 `examples/`，创建空的 `workspace/` 和
   `state/`。
5. 把 `installer/NativeGUI.cs`、`installer/app-icon.png` 复制到便携包的
   `setup/`，并将仓库根的 `NX-MCP-Installer.exe` 放到便携包根目录。
6. 在便携包根目录执行安装程序（图形界面或
   `NX-MCP-Installer.exe --install <NX根目录>`）。安装器会在目标 NX 下创建
   `<NX根目录>\NXMCP\startup` 与 `application`，写 `custom_dirs.dat`，并记录到
   `state/nx-mcp-installs.json`。

## 构建安装程序本体

见 [installer/README.zh-CN.md](../installer/README.zh-CN.md)。它使用 Windows
自带的 .NET Framework 编译器，不需要 PowerShell。

## 单文件安装器与内嵌负载

如果只想分发一个安装器 EXE：

1. 先把 `dist\nx-mcp-portable\` 压缩成 `build\nx-mcp-payload.zip`（条目相对目录根，
   不含顶层 `nx-mcp-portable/` 目录，可不包含其中的 `NX-MCP-Installer.exe`）；
2. 运行 `installer\build_installer.cmd` 重编，脚本会把它作为资源
   `NxMcpPortablePayload.zip` 嵌入 `NX-MCP-Installer.exe`；
3. 单独运行该 EXE 时，若同目录没有 `python.exe`，安装器会解压内嵌负载到
   `%LOCALAPPDATA%\NX-MCP-Portable`，读写该目录下的 `state/` 与 `workspace/`。
   如果 EXE 位于解压后的便携包根目录，则直接使用旁边的目录，不触发解压。
   `--extract` 可以只做解压并打印路径。

## AI 助手客户端接线

安装器界面会自动检测本机已安装的 AI 助手/MCP 客户端（WorkBuddy、Codex、
Claude Code、CodeBuddy、DeepSeek Harness/DSH、Cursor、Claude Desktop、
VS Code、Windsurf）并默认勾选已检测项；安装时把 `nx-mcp-portable` 写入所选
客户端的 MCP 配置，卸载时移除。详见 [installer/README.zh-CN.md](../installer/README.zh-CN.md)。

## 发布到 GitHub Releases

- Git 仓库只提交源码、文档、安装程序源码和构建/打包脚本。
- zip 作为 Release 附件发布，不提交进仓库。
- 在 Release 说明里写明支持的 NX 版本、DSH 重载步骤和 `state/` 含令牌不可分享。
