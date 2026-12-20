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

## 打包与发布

仓库不提交运行时数据和大体积便携产物。发布时另做一个 zip：

1. 按 `docs/portable-package.zh-CN.md` 组装 `nx-mcp-portable/`；
2. 将本目录构建的 `NX-MCP-Installer.exe` 放到便携包根目录；
3. 打 zip 传到 GitHub Releases，不要把 `state/`、`workspace/`、
   `YanxiuMoldUg16.1/` 或 `.dsh-pilot/` 提交到 Git。
