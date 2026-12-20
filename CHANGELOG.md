# Changelog

## Unreleased — 0.2.0.dev0

### Added

- Design Contract tools: `nx_capture_contract` snapshots body count, solid volumes and bounding boxes under workspace/contracts; `nx_verify_contract` re-measures and compares with relative/absolute tolerances, returning pass/fail issues. Uses existing inspection tools; sidecar-only, no bridge change. Default tools are now 26.
- Added README source/attribution sections: the early codebase derives from
  DreamEnding/NX_MCP (MIT), and the block/boolean port refers to
  skyf0l/siemens-nx-mcp.
- Client cards now use official client application icons (WorkBuddy, Codex,
  Claude Code/Desktop, CodeBuddy, DeepSeek Harness, Cursor, VS Code, Windsurf)
  embedded in the installer EXE as resources; extracted from installed client
  executables or official brand assets.
- Redesigned installer MCP client selection as a two-column card grid: each
  client card shows the real application icon of that client, its name, detection
  status and an "接入" checkbox; larger window with an independent log area (no more cramped
  scrolling checkbox strip).
- Installer now offers multi-client MCP configuration: it detects installed AI
  assistants (WorkBuddy, Codex, Claude Code, CodeBuddy, DeepSeek Harness/DSH,
  Cursor, Claude Desktop, VS Code, Windsurf) and writes `nx-mcp-portable` into
  the selected clients' MCP configs (JSON `mcpServers` or Codex TOML), removing
  it on uninstall and backing up each edited config once. Also fixes the NX
  process check to recognize `ugraf` so installing while NX is open is blocked.
- `nx_mcp.real_runner` (`nx-mcp-accept`): Python-only one-command real-NX
  acceptance for any installed NX root (runtime probe, MCP acceptance,
  two-process restart, evidence JSON). Verified on NX2312 and NX2412 on
  2026-12-20: 10 acceptance + 1 restart passed on both; C# GUI bridge compiles
  against both releases.
- Ported modeling capability from the local `siemens-nx-mcp` reference:
  `nx_create_block` (block feature at an optional corner origin) and `nx_boolean`
  (`unite`/`subtract`/`intersect` over opaque body ids). Both bridges, typed
  contracts, parity checks, fake-NX tests and NX2312 numeric acceptance
  (subtract 875, unite 1000, intersect 125) are included; the mapping and
  recipe for more ports are in `docs/porting-from-siemens-nx-mcp.md`.
- M2 inspection tools on both bridges and the certified MCP surface:
  `nx_get_bounding_box` (exact absolute-frame bounds), `nx_measure_volume`
  (exact mass-properties volume, `NX_NOT_SOLID` for sheet bodies) and
  `nx_measure_distance` (minimum separation, zero for self-distance). All three
  return explicit native units, are read-only during rollback recovery and use
  opaque body IDs with the shared object-registry error codes.
- Settled inspection contract and gated real-NX numeric acceptance tests for
  metric/inch blocks, negative extrusion and save/reopen.
- Python batch bridge validated on NX2312 (`ugraf.exe` 2312.3001, embedded Python
  3.10.12): 8 real-NX acceptance tests and the two-process restart test passed on
  the development tree (10 real-NX tests now including the ported block and boolean
  tools). The C# GUI bridge also compiles against NX2312.
- Independent STEP B-rep checker for the canonical smoke block: explicit units,
  absolute bounds, closed-solid count and volume, with isolated OCP tests in CI.
- M2 foundation: native work-part units in `nx_status` for both bridges, with
  `null` for no part or an older bridge; unit-aware modeling guidance.
- Explicit `readOnlyHint` and `destructiveHint` on all 16 certified MCP tools.
- Metric/inch save-and-reopen acceptance and status-output parity checks.
- Inspection contract draft for the remaining M2 measurement tools.
- Official MCP Python SDK v2 stdio sidecar with typed certified tool contracts.
- Authenticated loopback protocol v1, workspace confinement, session-scoped IDs,
  and explicit mutation rollback/recovery behavior.
- C# interactive GUI bridge and Python batch bridge for the existing 16 tools.
- Hosted-CI parity checks for command parameters/defaults, mutation sets,
  protocol version, message limit, receive deadline and certified tool names.
- `nx_status.bridge_implementation` (`python_batch` or `csharp_gui`). The
  sidecar reports `unknown` when an older protocol-v1 bridge omits the field.
- Versioned runtime/evidence JSON with exact NX build, embedded Python, OS,
  launch switches, commit/working-tree state and observed bridge identity.
- An operator-assisted GUI/NX restart acceptance test producing JUnit evidence.
- Contribution, security, validation-report and release checklists/templates.

### Fixed

- DSH bundle manifest now follows the official format (`dsh.bundle.patch`, `type`,
  `exports` with locale/icon, `files`, locale en/zh, 128px icon). After wiring the
  prefix, the installer runs `dsh plugin --profile <name> install` so pnpm writes
  the dependency into the lockfile and keeps the profile bundle link across DSH
  restarts. Previously DSH reported `availability: missing` because the manifest
  lacked `dsh.bundle.patch` and the link was pruned on every restart.
- Standalone `NX-MCP-Installer.exe` now embeds the portable Python runtime
  (`NxMcpPortablePayload.zip`) and extracts it to `%LOCALAPPDATA%\NX-MCP-Portable`
  when no local `python.exe` is beside the EXE, so the single downloaded installer
  works without separately unzipping the portable package. Added `--extract`
  diagnostic flag; `installer/build_installer.cmd` embeds `build/nx-mcp-payload.zip`
  when present.
- `nx_measure_volume` sets `MeasureBodies.InformationUnit` to `KilogramMillimeter`
  before reading the volume. `NewMassProperties` reports in the part unit by
  default, so an inch part was previously divided by 25.4^3 twice; the real
  NX2312 acceptance run caught it. `Body.GetMassProperties()` is absent on
  NX2312 and is no longer used.
- Corrected the inspection tools against a locally available, NX2406-validated
  NX MCP implementation: bounding boxes now report `exact: false` because UF
  `AskBoundingBox` is conservative; volume uses `NewMassProperties` with mm
  units scaled to the work part (inch parts divide by 25.4^3) instead of an
  unverified `GetMassProperties` unit; distance uses the explicit
  `MeasureType.Minimum` overload with the part unit instead of a null unit. Both
  bridges dispose native measurement objects.
- Both bridges reject unsaved parts or objects reported by NX's save status,
  preserve the native error code and undo history, and keep the part open
  when save-before-close fails.
- GUI restart acceptance confirms the original NX process exited and rejects
  changed NX installations, file builds, releases or candidate revisions.
- Restart JUnit records candidate/runtime provenance and the acceptance run prefix.
- Sketch-line acceptance runs through MCP and proves a four-line profile can
  extrude and export solid STEP geometry; metadata-only responses cannot pass.
- Modeling errors remain primary when failure cleanup also fails; normal-path
  cleanup failures still fail acceptance without retrying the close.
- STEP export stages output and rejects empty/stale translator results in both bridges.
- Both bridges serialize descriptor startup across processes, use per-writer
  temporary files and refuse an authenticated live descriptor.
- Canonical `run_journal.exe <journal-file>` launch no longer adds `-nx`.

### Release status

`0.2.0` is pending fresh, clean-candidate acceptance and restart evidence for
Python batch/NX2506 and C# GUI/NX2206 at the same revision. Historical runs,
fake-NX tests and uncommitted-tree evidence do not satisfy this gate. See
[RELEASE.md](RELEASE.md) and [validation](docs/real-nx-validation.md).
