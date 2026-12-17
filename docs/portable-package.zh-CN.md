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
  scripts/start_nx_bridge.py             # 可选：批处理桥入口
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
4. 创建空的 `workspace/` 和 `state/`；如需批处理桥，将仓库
   `scripts/start_nx_bridge.py` 复制到便携包 `scripts/`，并同时复制
   `scripts/start-nx-bridge.ps1`、`scripts/stop-nx-bridge.ps1` 以便启动和停止。
5. 把 `installer/NativeGUI.cs`、`installer/app-icon.png` 复制到便携包的
   `setup/`，并将仓库根的 `NX-MCP-Installer.exe` 放到便携包根目录。
6. 在便携包根目录执行安装程序（图形界面或
   `NX-MCP-Installer.exe --install <NX根目录>`）。安装器会在目标 NX 下创建
   `<NX根目录>\NXMCP\startup` 与 `application`，写 `custom_dirs.dat`，并记录到
   `state/nx-mcp-installs.json`。

## 构建安装程序本体

见 [installer/README.zh-CN.md](../installer/README.zh-CN.md)。它使用 Windows
自带的 .NET Framework 编译器，不需要 PowerShell。

## 发布到 GitHub Releases

- Git 仓库只提交源码、文档、安装程序源码和构建/打包脚本。
- zip 作为 Release 附件发布，不提交进仓库。
- 在 Release 说明里写明支持的 NX 版本、DSH 重载步骤和 `state/` 含令牌不可分享。
