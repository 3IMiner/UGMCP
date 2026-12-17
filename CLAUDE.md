# CLAUDE.md

## Project

NX MCP is a two-process Siemens NX automation server. The external FastMCP
sidecar owns stdio and validation; an NX-journal-owned authenticated loopback
bridge owns NXOpen and the current NX session.

## Commands

```powershell
python -m pip install -e .
python -m nx_mcp.real_smoke --workspace D:\NX_MCP_WORKSPACE --iterations 20
```

The interactive bridge builds with `nx_gui_bridge\build.ps1`; the native
installer builds with `installer\build_installer.cmd`. The batch bridge journal
is `scripts\start_nx_bridge.py` (wrapped by `scripts\start-nx-bridge.ps1`).

## Production path

- `server.py`: sidecar entry point; explicitly exposes the certified surface.
- `certified.py`: typed FastMCP tools and workspace validation.
- `bridge.py`: authenticated loopback protocol, descriptor client, and object IDs.
- `nx_bridge.py`: live NX command executor and manual bridge lifecycle.
- `contracts.py`: Pydantic input/output and error contracts.

Modules under `tools/` are 0.1 legacy source. Default production startup must
not import them; `experimental.py` may load them only behind explicit flags.

## Conventions

- Keep NXOpen imports inside the NX bridge lifecycle; the sidecar must import
  without NX installed.
- Register public tools explicitly. Every input and output has a typed schema.
- File operations must pass `Workspace` validation on both process boundaries.
- Pass opaque object IDs between calls; never pass display-name strings to NX
  builders where an NX object is required.
- Every model mutation gets a visible undo mark and rolls back on failure.
- Builders use create → configure → commit → `Destroy()` in `finally`.
- Preserve the native NX exception code as `nx_code`; use stable domain error
  codes for callers.
- This trimmed repository keeps runtime source, installer build and Markdown
  documentation only. Do not assume the former tests/CI/demo folders exist;
  verify changes manually against a supported NX build.
