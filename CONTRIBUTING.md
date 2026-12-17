# Contributing

NX MCP changes are tracked against [Roadmap #10](https://github.com/3IMiner/UGMCP/issues/10).
Check existing issues and PRs before substantial work. Keep each PR focused on
one coherent change. New certified tools, bridge protocol changes, or large
non-trivial changes require an issue or RFC first. Both bridges must implement
the same certified command contract.

## Local development

Use Python 3.10+ in a dedicated environment and PowerShell 7 on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m pip wheel . --no-deps -w dist
```

Rebuild the C# GUI bridge with `nx_gui_bridge\build.ps1 -NxRoot <NX root>` and
the native installer from CMD with `installer\build_installer.cmd`.

This repository is trimmed to runtime source, installer build and Markdown
documentation. The former automated test suite, CI workflows, demo scripts and
skills folder are not included. The validation documents are retained as
historical evidence from the full upstream repository; their old pytest/CI
commands are not runnable here.

Follow the existing four-space indentation, double quotes and 100-character
line-length target. Keep sidecar imports independent of NX, and keep the Python
NX bridge independent of `mcp` and `pydantic`. Run NXOpen calls on NX's main
thread. Preserve validation at both process boundaries and opt-in gates.

For a fix or new tool, verify manually on a disposable workspace with the
supported NX build, including rejected inputs and rollback behavior. A C# build
does not certify native CAD behavior. Describe the manual checks actually run
in the PR description.

## Evidence and safety

When claiming native NX behavior, record the NX release/build, bridge
implementation, exact Git commit, working-tree state, commands and results.
Mark unperformed checks as pending and separate test failures from runner,
startup or licence failures. Do not promote `0.2.0.dev0` or remove opt-in gates
based on historical results; follow [RELEASE.md](RELEASE.md).

Write documentation in your own words. Do not copy Siemens documentation or
videos. Never commit or upload NX assemblies, licence files, tokens,
descriptors, raw protocol traffic or customer CAD. Use a small, shareable
sample to describe a reproducible problem.

## Pull requests

Use `feat:`, `fix:`, `docs:` or `chore:` commit subjects. Link the tracking
issue, explain the resulting behavior and include the manual checks actually
run. Disclose AI assistance; the human author remains responsible for every
line and reported validation. Use [SECURITY.md](SECURITY.md) for security
findings.
