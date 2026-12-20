"""Run UGMCP Python-batch real-NX acceptance on one installed Siemens NX.

Usage (from the repository root)::

    python -m nx_mcp.real_runner --nx-root "D:/Program Files/Siemens/NX2412"

Steps: runtime probe journal, start examples/start_nx_bridge.py through NX
run_journal.exe, run the real-NX pytest files through the MCP stdio sidecar,
stop the bridge, run the two-process restart acceptance, then start the bridge
again to collect an evidence JSON. The runner uses only the Python standard
library and never modifies the NX installation.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path


class AcceptanceError(RuntimeError):
    """A step of the real-NX acceptance failed."""


def _wait_until(predicate, timeout: float, interval: float = 0.5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


def _tail(path: Path, lines: int = 20) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:])


def default_label(nx_root: Path) -> str:
    label = re.sub(r"[^A-Za-z0-9]+", "-", nx_root.name).strip("-").lower()
    return label or "nx"


class RealNxRunner:
    """Owns one isolated real-NX acceptance run against one NX installation."""

    def __init__(
        self,
        nx_root: str | Path,
        *,
        label: str | None = None,
        iterations: int = 2,
        bridge_start_timeout: float = 150.0,
        run_prefix: str | None = None,
        build_root: str | Path | None = None,
        repo_root: str | Path | None = None,
    ) -> None:
        self.repo = Path(repo_root or Path.cwd()).resolve()
        if not (self.repo / "pyproject.toml").is_file():
            raise AcceptanceError(f"Run from the UGMCP checkout: {self.repo}")
        self.nx_root = Path(nx_root)
        self.journal = self.nx_root / "NXBIN" / "run_journal.exe"
        if not self.journal.is_file():
            raise AcceptanceError(f"run_journal.exe not found: {self.journal}")
        self.label = label or default_label(self.nx_root)
        self.iterations = iterations
        self.bridge_start_timeout = bridge_start_timeout
        self.root = Path(build_root or (self.repo / "build")) / f"real-nx-{self.label}"
        self.workspace = self.root / "workspace"
        self.state = self.root / "state"
        self.stop_file = self.root / "stop.txt"
        self.probe_out = self.root / "probe.json"
        self.acceptance_xml = self.root / "acceptance.xml"
        self.restart_xml = self.root / "restart.xml"
        self.evidence_out = self.root / "evidence.json"
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.run_prefix = run_prefix or f"{self.label}-{stamp}"
        self.env = os.environ.copy()
        self.process: subprocess.Popen[bytes] | None = None

    def prepare(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.workspace.mkdir(parents=True, exist_ok=True)
        if self.state.exists():
            shutil.rmtree(self.state)
        self.state.mkdir(parents=True)
        for path in (
            self.stop_file,
            self.probe_out,
            self.acceptance_xml,
            self.restart_xml,
            self.evidence_out,
        ):
            path.unlink(missing_ok=True)
        self.env.update(
            {
                "NX_MCP_WORKSPACE": str(self.workspace),
                "NX_MCP_STATE_DIR": str(self.state),
                "NX_MCP_BRIDGE_STOP_FILE": str(self.stop_file),
                "NX_MCP_ALLOW_UNVERIFIED_PYTHON_BRIDGE": "1",
                "NX_MCP_REAL_NX": "1",
                "NX_MCP_REAL_NX_RUN_PREFIX": f"{self.run_prefix}-accept",
                "NX_MCP_REAL_NX_ITERATIONS": str(self.iterations),
                "NX_MCP_EXPECTED_BRIDGE": "python_batch",
                "NX_MCP_RUN_JOURNAL_SWITCHES": "[]",
                "NX_MCP_PROBE_OUTPUT": str(self.probe_out),
                "NX_RUN_JOURNAL": str(self.journal),
            }
        )
        self.env.pop("NX_MCP_REAL_NX_GUI_RESTART", None)

    def run_probe(self) -> dict:
        script = self.repo / "examples" / "nx_runtime_probe.py"
        subprocess.run(
            [str(self.journal), str(script)],
            env=self.env,
            cwd=self.repo,
            timeout=180,
        )
        if not self.probe_out.is_file():
            raise AcceptanceError("runtime probe wrote no JSON")
        probe = json.loads(self.probe_out.read_text(encoding="utf-8"))
        if probe.get("bridge_import_error"):
            raise AcceptanceError(f"bridge import failed: {probe['bridge_import_error']}")
        print(
            f"  NX {probe['nx_version']} build {probe['nx_build']}, "
            f"Python {probe['python_version'].split()[0]}, "
            f"git {str(probe['git_commit'])[:7]} dirty={probe['git_dirty']}"
        )
        return probe

    def start_bridge(self) -> None:
        script = self.repo / "examples" / "start_nx_bridge.py"
        out_log = self.root / f"bridge-{uuid.uuid4().hex[:8]}.out.log"
        err_log = self.root / "bridge-err.log"
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with out_log.open("wb") as out, err_log.open("wb") as err:
            self.process = subprocess.Popen(
                [str(self.journal), str(script)],
                env=self.env,
                cwd=str(self.repo),
                stdout=out,
                stderr=err,
                creationflags=flags,
            )
        descriptor = self.state / "bridge.json"
        published = _wait_until(
            lambda: descriptor.exists() or self.process.poll() is not None,
            self.bridge_start_timeout,
        )
        if not published or not descriptor.exists():
            detail = _tail(err_log)
            code = self.process.poll()
            if self.process.poll() is None:
                self.process.terminate()
            self.process = None
            raise AcceptanceError(
                f"NX bridge did not publish a descriptor (journal exit={code})"
                + (f"\n{detail}" if detail else "")
            )
        data = json.loads(descriptor.read_text(encoding="utf-8"))
        print(f"  bridge online: NX {data.get('nx_version')}, pid {data.get('pid')}")

    def stop_bridge(self) -> None:
        process = self.process
        if process is None:
            return
        self.stop_file.touch()
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired as error:
            process.kill()
            process.wait(timeout=10)
            self.process = None
            raise AcceptanceError(
                f"NX bridge pid {process.pid} did not stop after the stop file"
            ) from error
        self.process = None
        descriptor = self.state / "bridge.json"
        if not _wait_until(lambda: not descriptor.exists(), 5.0, 0.2):
            raise AcceptanceError("bridge.json remained after the bridge stopped")
        self.stop_file.unlink(missing_ok=True)

    def run_pytest(self, targets: list[str], junit: Path, *, prefix: str) -> int:
        original = self.env.get("NX_MCP_REAL_NX_RUN_PREFIX")
        self.env["NX_MCP_REAL_NX_RUN_PREFIX"] = prefix
        try:
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "-p",
                    "no:cacheprovider",
                    "-m",
                    "real_nx",
                    *targets,
                    f"--junitxml={junit}",
                ],
                cwd=str(self.repo),
                env=self.env,
            )
            return completed.returncode
        finally:
            if original is not None:
                self.env["NX_MCP_REAL_NX_RUN_PREFIX"] = original

    def run(self, *, skip_restart: bool = False, skip_evidence: bool = False) -> Path:
        self.prepare()
        print(f"== [{self.label}] 1/4 runtime probe ==")
        self.run_probe()
        try:
            print(f"== [{self.label}] 2/4 acceptance through MCP ==")
            self.start_bridge()
            code = self.run_pytest(
                [
                    "tests/test_real_nx.py",
                    "tests/test_real_nx_measurement.py",
                    "tests/test_real_nx_modeling.py",
                    "tests/test_real_nx_contract.py",
                ],
                self.acceptance_xml,
                prefix=f"{self.run_prefix}-accept",
            )
            self.stop_bridge()
            if code != 0:
                raise AcceptanceError(f"acceptance failed (pytest exit {code})")
            if not skip_restart:
                print(f"== [{self.label}] 3/4 two-process restart ==")
                code = self.run_pytest(
                    [
                        "tests/test_real_nx_restart.py::"
                        "test_real_nx_client_reconnects_after_restart"
                    ],
                    self.restart_xml,
                    prefix=f"{self.run_prefix}-restart",
                )
                if code != 0:
                    raise AcceptanceError(f"restart acceptance failed (pytest exit {code})")
            else:
                print("  skipped (skip_restart)")
            if not skip_evidence:
                print(f"== [{self.label}] 4/4 runtime evidence ==")
                self.start_bridge()
                completed = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "nx_mcp.evidence",
                        "--probe",
                        str(self.probe_out),
                        "--output",
                        str(self.evidence_out),
                        "--bridge",
                        "python_batch",
                    ],
                    cwd=str(self.repo),
                    env=self.env,
                )
                self.stop_bridge()
                if completed.returncode != 0:
                    raise AcceptanceError(
                        f"evidence collection failed (exit {completed.returncode})"
                    )
            else:
                print("  skipped (skip_evidence)")
            print(f"== [{self.label}] PASSED ==")
            print(f"  artifacts: {self.root}")
            return self.root
        finally:
            self._cleanup()

    def _cleanup(self) -> None:
        process = self.process
        if process is None:
            return
        try:
            self.stop_file.touch()
            process.wait(timeout=15)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass
        self.process = None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--nx-root",
        required=True,
        help="Installed Siemens NX root, e.g. D:/Program Files/Siemens/NX2412",
    )
    parser.add_argument(
        "--label", help="Artifact label under build/real-nx-<label> (default: NX folder name)"
    )
    parser.add_argument(
        "--iterations", type=int, default=2, help="Certified workflow iterations (default: 2)"
    )
    parser.add_argument("--bridge-start-timeout", type=float, default=150.0)
    parser.add_argument("--skip-restart", action="store_true")
    parser.add_argument("--skip-evidence", action="store_true")
    parser.add_argument("--run-prefix", help="Unique prefix for generated part/STEP files")
    parser.add_argument("--build-root", help="Artifact root (default: <checkout>/build)")
    args = parser.parse_args(argv)
    try:
        runner = RealNxRunner(
            args.nx_root,
            label=args.label,
            iterations=args.iterations,
            bridge_start_timeout=args.bridge_start_timeout,
            run_prefix=args.run_prefix,
            build_root=args.build_root,
        )
        runner.run(skip_restart=args.skip_restart, skip_evidence=args.skip_evidence)
        return 0
    except AcceptanceError as error:
        print(f"real-NX acceptance failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
