@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0.."
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" (
  echo .NET Framework compiler not found: %CSC%
  exit /b 1
)
echo Building installer from %~dp0NativeGUI.cs
set "PAYLOAD=%ROOT%\build\nx-mcp-payload.zip"
set "RESOURCE="
if exist "%PAYLOAD%" set RESOURCE=/resource:"%PAYLOAD%",NxMcpPortablePayload.zip
"%CSC%" /nologo /target:winexe /optimize+ /warn:4 /codepage:65001 /out:"%ROOT%\NX-MCP-Installer.exe" /reference:System.dll /reference:System.Core.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll %RESOURCE% "%~dp0NativeGUI.cs"
if errorlevel 1 (
  echo Build failed.
  exit /b 1
)
echo Built: %ROOT%\NX-MCP-Installer.exe
endlocal
