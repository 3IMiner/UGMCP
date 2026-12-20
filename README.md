# UGMCP — Siemens NX MCP server

**Local MCP automation for Siemens NX: 26 typed tools, Design Contracts, and a self-contained multi-client installer.**

[简体中文](README.zh-CN.md) · [Releases](https://github.com/3IMiner/UGMCP/releases) · [Changelog](CHANGELOG.md) · [MIT License](LICENSE)

> Current development line: **0.2.0.dev0**, latest packaged release **V1.6**. Development preview — see [Validation status](#validation-status) for what is and is not proven.

## What UGMCP is

UGMCP is a local MCP (Model Context Protocol) server for Siemens NX. An MCP-capable AI assistant launches the Python sidecar over stdio. The sidecar validates typed requests and talks to a local authenticated NX bridge, which executes NXOpen on the NX main thread. The result is a typed, inspectable CAD tool surface for agents.

A `command` / `args` pair such as `python.exe -m nx_mcp.server` in an MCP client configuration is the normal way to launch a local stdio MCP server; Node-based servers commonly use `npx` in the same place. The wire protocol is MCP JSON-RPC; Python is simply this sidecar's implementation language.

### What this line adds

- **Design Contract** — `nx_capture_contract` and `nx_verify_contract` turn "did my change break the part?" into a repeatable measurement check. This is a new orchestration layer over existing inspection tools, not another copy of a CAD kernel tool list.
- **Self-contained installer with multi-client wiring** — one EXE embeds the Python runtime, installs the NX bridge, detects nine AI assistants, writes the appropriate MCP configuration for the ones you tick, keeps backups, and prepares a compliant DeepSeek Harness bundle. Each client card shows that client's real application icon.
- **Real-NX acceptance** — the current line has been exercised with numeric checks on NX2312 and NX2412, including a full design-contract round trip and a two-process restart check.

## Install (recommended path)

Download from [Releases](https://github.com/3IMiner/UGMCP/releases/tag/V1.6):

- **`NX-MCP-Installer.exe`** — single self-contained executable (about 37 MB); no separate Python installation is needed.
- **`NX-MCP-Portable-V1.6.zip`** — portable package with the same installer and runtime.

1. **Close Siemens NX completely.**
2. Run the installer and choose the NX installation root (for example `D:/Program Files/Siemens/NX2412`).
3. In the **AI 助手 / MCP 客户端** card grid, tick the assistants you want connected. Detected clients are ticked by default.
4. Click **安装 (Install)**.
5. **Start NX again** so the startup bridge loads. **Restart the selected AI assistants** — for DeepSeek Harness (DSH), quit and reopen it fully.
6. Ask the assistant to call `nx_status`. A live bridge reports `connected: true`, the NX version and `bridge_implementation`.

Runtime locations:

| Item | Location |
| --- | --- |
| Portable runtime and `nx_mcp` package | `%LOCALAPPDATA%/NX-MCP-Portable` |
| NX bridge and menu files | `<NX root>/NXMCP` |
| Bridge state and `bridge.json` | `%LOCALAPPDATA%/NX-MCP-Portable/state` |
| Default workspace | `%LOCALAPPDATA%/NX-MCP-Portable/workspace` |
| Design contracts | `<workspace>/contracts/<name>.json` |

### AI assistants the installer can configure

| Assistant | Configuration |
| --- | --- |
| WorkBuddy | `~/.workbuddy/mcp.json` — `mcpServers` JSON |
| Codex | `~/.codex/config.toml` — `[mcp_servers.nx-mcp-portable]` TOML |
| Claude Code | `~/.claude/mcp.json` |
| CodeBuddy | `~/.codebuddy/mcp.json` |
| DeepSeek Harness (DSH) | profile bundle `@local/nx-mcp-portable`, synced with `dsh plugin --profile desktop install` |
| Cursor | `~/.cursor/mcp.json` |
| Claude Desktop | `%APPDATA%/Claude/claude_desktop_config.json` |
| VS Code | `%APPDATA%/Code/User/mcp.json` |
| Windsurf | `~/.codeium/windsurf/mcp_config.json` |

The installer only adds or removes the `nx-mcp-portable` server. Other MCP servers are preserved. Before its first edit of an existing config it writes `<config>.nxmcp-backup`. Uninstall removes only this server. The DSH bundle has the required `dsh.bundle.patch` manifest, locale/icon metadata, and a proper profile dependency link.

## Manual development setup

Requirements: Windows, a local Siemens NX installation, Python 3.10+, Git, and an MCP client with stdio support.

```powershell
git clone https://github.com/3IMiner/UGMCP.git
cd UGMCP
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -e ".[dev]"
```

An MCP client entry for a development checkout looks like this (use absolute paths, and give the bridge and the sidecar the same `NX_MCP_STATE_DIR`):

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

Bridge options, signing and startup loading are covered in [GUI bridge](docs/gui-bridge.md); batch-bridge setup and acceptance commands are in [Real-NX validation](docs/real-nx-validation.md). Start the bridge before issuing CAD calls; `nx_status` can be called before a bridge exists and will report the connection state.

## The 26 default tools

| Group | Tools |
| --- | --- |
| Session | `nx_status` |
| Part files | `nx_create_part`, `nx_open_part`, `nx_save_part`, `nx_close_part` |
| Sketches | `nx_create_sketch`, `nx_sketch_line`, `nx_sketch_rectangle`, `nx_finish_sketch` |
| Modeling | `nx_create_block`, `nx_extrude`, `nx_make_solid`, `nx_boolean` |
| Measurement | `nx_get_bounding_box`, `nx_measure_body`, `nx_measure_volume`, `nx_measure_distance` |
| Inspection | `nx_list_sketches`, `nx_list_bodies`, `nx_list_features` |
| Export | `nx_export_step`, `nx_export_stl` |
| Recovery and view | `nx_undo`, `nx_fit_view` |
| Design contract | `nx_capture_contract`, `nx_verify_contract` |

All tools have typed inputs, structured results and MCP operation hints. Geometry and measurement values use the work part's native units (`nx_status.units` is `mm` or `inch`). Object IDs returned by tools live in the current NX session and are not persistent identifiers across reopen.

The older 0.1 tool set is hidden by default and not part of this surface; see [0.1 → 0.2 migration](docs/migration-0.2.md). STEP → USD conversion is a separate validation example, not an MCP tool. The [inspection contract](docs/inspection-contract.md) describes implemented measurement semantics.

## Design Contract: the new layer

A design contract is a JSON snapshot of what the current work part is expected to look like. Capture it once, keep working, then verify it after an edit, a reopen, or a change of NX version.

```text
nx_create_part({"path":"demo/block.prt","units":"mm"})
nx_create_block({"length":20,"width":10,"height":5})
nx_capture_contract({"name":"block-v1"})
nx_verify_contract({"name":"block-v1"})       → passed: true

nx_create_block({"length":5,"width":5,"height":5,"origin":{"x":0,"y":0,"z":0}})
nx_boolean({"operation":"subtract","target_id":"<body id>","tool_ids":["<cutter id>"]})
nx_verify_contract({"name":"block-v1"})       → passed: false; issues: ["volume expected 1000, actual 875 ..."]
```

`nx_capture_contract(name)` records the body count, per-body kind (solid or other), solid volume and unit, absolute-frame bounding box (minimum, maximum, dimensions), feature count and sketch count into `contracts/<name>.json` in the configured workspace. Only `[A-Za-z0-9._-]` names of 1–64 characters are accepted, and the destination is validated against the workspace boundary.

`nx_verify_contract(name, rel_tol=1e-4, abs_tol=1e-6)` re-measures the current part and pairs recorded bodies with actual bodies using their geometry, not stale object IDs. It returns `passed`, `matched_bodies`, expected/actual units and body counts, and an `issues` list describing volume, bounding box, unit or body-count changes. Both tolerances are configurable; a unit change is reported as a failure.

Design notes:

- This is a **body-level geometric contract** — useful for regression and agent verification, not a full featured-model history or PMI checker.
- Bounding boxes are in the work part's absolute frame, so translation counts as a change; curved-body boxes come from NX's bounding-box query and may be conservative.
- For non-solid bodies there is no volume check; their bounding box and count still participate.
- The tools compose the existing inspection tools in the sidecar and add **no new bridge commands**. They do not call `nx_measure_body`; see Known gaps.

## Example workflow: block, then verify a change

| Step | Call | Notes |
| --- | --- | --- |
| 1 | `nx_status` | Confirm bridge and check there is no unexpected active part |
| 2 | `nx_create_part` | `{"path":"demo/block.prt","units":"mm"}` |
| 3 | `nx_create_block` | `{"length":20,"width":10,"height":5}` |
| 4 | `nx_capture_contract` | `{"name":"block-v1"}` |
| 5 | `nx_verify_contract` | `{"name":"block-v1"}` — expect `passed: true` |
| 6 | `nx_save_part`, `nx_close_part`, `nx_open_part` | Reopen the part; verify again — the contract survives without object IDs |
| 7 | `nx_create_block` + `nx_boolean` | Add a cutter and subtract it from the body |
| 8 | `nx_verify_contract` | Expect `passed: false` with a volume issue |
| 9 | `nx_undo` twice, `nx_verify_contract` | Undo the boolean and the cutter; expect `passed: true` again |

For saving, closing and reopening, use workspace-relative paths. A freshly opened part receives new object IDs; query `nx_list_bodies` before another modeling call.

## Safety and scope

- **Workspace:** all file arguments are workspace-relative; both sides check the path boundary. Commands operate on the current work part, not an entire assembly tree.
- **State:** the bridge binds to `127.0.0.1` and authenticates requests. `bridge.json` contains a session token, so keep the state directory private. Use one bridge per state directory.
- **Recovery:** never blindly replay a mutation whose `details.execution_state` is `unknown`. Inspect the model first. A rollback failure blocks further writes until recovery is explicit; see the [recovery contract](docs/architecture.md#object-and-operation-lifecycle).
- **Save/close:** a failed save raises an error and preserves undo history; save-before-close will not silently discard a part.
- **Out of scope:** remote network exposure, Teamcenter-managed sessions and assembly-wide edits.

## Validation status

| Scope | Result |
| --- | --- |
| Non-NX test suite | 528 passed, 28 skipped. Four existing Windows ACL GUI-startup tests fail in this environment and also failed before this feature line. |
| Real NX2412 (Python batch bridge) | 11 acceptance tests passed (10 existing + design contract), plus the two-process restart test; artifacts in `build/real-nx-nx2412-contract3`. |
| Real NX2312 (Python batch bridge) | 11 acceptance tests passed plus restart; artifacts in `build/real-nx-nx2312-contract`. |
| C# GUI bridge | Builds against NX assemblies and passes the parity/host tests; interactive GUI-bridge acceptance for the current candidate remains to be re-run. |

Known gaps:

- `nx_measure_body` returns an NX facet-topology API error for ordinary solid bodies on NX2412. The Design Contract workflow deliberately does not depend on it. Fixing this tool is follow-up work.
- XZ/YZ sketch line/rectangle coordinate handling still needs correction; the XY path is validated.
- Real-NX evidence covers the Python batch bridge; use the GUI bridge only within the limits described in its guide.

Evidence lives under `build/real-nx-nx2412-contract3` and `build/real-nx-nx2312-contract` in the build workspace; commands and criteria are in [Real-NX validation](docs/real-nx-validation.md). Mock tests do not certify native CAD behavior.

## Development and tests

```powershell
python -m pytest -q -p no:cacheprovider -m "not real_nx" --basetemp .pytest-tmp
python -m nx_mcp.real_runner --nx-root "D:/Program Files/Siemens/NX2412"
```

`nx_mcp.real_runner` starts the batch bridge, runs the real-NX pytest files, stops the bridge, performs the two-process restart check and collects runtime evidence. New tools should add unit tests, a real-NX test, and keep input/output schemas typed; see [CONTRIBUTING.md](CONTRIBUTING.md) and `CLAUDE.md`.

## Repository map

| Path | Contents |
| --- | --- |
| `src/nx_mcp/` | Sidecar server and tools (`certified.py`, `design_contract.py`), contracts, bridge client, real runner |
| `nx_gui_bridge/` | C# NX GUI bridge and build script |
| `installer/` | Native WinForms installer, client icons, README |
| `tests/` | Unit, integration, fake-NX and real-NX tests |
| `docs/` | Architecture, validation, migration, contracts and guides |
| `examples/` | Batch bridge journal and examples |

## Documentation

- [Architecture](docs/architecture.md) — process boundary, loopback protocol, object lifecycle, recovery
- [GUI bridge](docs/gui-bridge.md) — build, signing, startup loading, configuration
- [Real-NX validation](docs/real-nx-validation.md) — runner, criteria, evidence
- [Portable package](docs/portable-package.zh-CN.md) — installer and runtime layout (Chinese)
- [Porting from siemens-nx-mcp](docs/porting-from-siemens-nx-mcp.md) — how reference tools map into this project
- [Inspection contract](docs/inspection-contract.md) — measurement semantics and units
- [MCP SDK v2 migration](docs/migration-mcp-sdk-2.md) — official SDK dependencies and client compatibility
- [0.1 → 0.2 migration](docs/migration-0.2.md) — legacy tool changes
- [STEP → USD validation](docs/usd-validation.md) — independent conversion checks
- [Changelog](CHANGELOG.md) · [Release checklist](RELEASE.md) · [Security policy](SECURITY.md)

## Source and attribution

The early codebase and commit history of this repository derive from [DreamEnding/NX_MCP](https://github.com/DreamEnding/NX_MCP) (MIT License; original authors include Chream and Skyf0l). Its original copyright and MIT permission notice apply to that code. The block/boolean work also refers to the local `skyf0l/siemens-nx-mcp` reference; see [Porting from siemens-nx-mcp](docs/porting-from-siemens-nx-mcp.md).

Work added after that baseline includes: typed measurement and inspection tools, block/boolean validation on NX2312 and NX2412, the self-contained installer with multi-client MCP configuration and DSH bundle support, and the Design Contract tools. This README was rewritten for this project; the original project's documentation is not reproduced here.

## License

MIT — see [LICENSE](LICENSE).
