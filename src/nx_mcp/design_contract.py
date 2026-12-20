"""Design Contract tools: save and re-check a work part's expected geometry."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, NoReturn

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError as MCPToolError
from mcp.types import ToolAnnotations

from nx_mcp.contracts import (
    CaptureContractResult,
    ContractBody,
    DesignContract,
    VerifyContractResult,
)
from nx_mcp.runtime import NXToolError
from nx_mcp.workspace import Workspace, WorkspaceViolation

Call = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]
_NAME_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")


def register_design_contract_tools(
    mcp: MCPServer,
    call: Call,
    workspace: Workspace | None,
) -> None:
    """Register the capture and verify tools on the certified server."""

    def fail(code: str, message: str) -> NoReturn:
        raise MCPToolError(json.dumps(NXToolError(code, message).as_dict(), ensure_ascii=False))

    def contract_path(name: str) -> Path:
        if workspace is None:
            fail(
                "NX_WORKSPACE_NOT_CONFIGURED",
                "NX_MCP_WORKSPACE must be configured before design contracts are used.",
            )
        if not name or len(name) > 64 or any(ch not in _NAME_CHARS for ch in name):
            fail(
                "NX_INVALID_ARGUMENT",
                "Contract name must be 1-64 characters: letters, digits, dot, dash or underscore.",
            )
        try:
            return workspace.resolve("contracts/" + name + ".json")
        except WorkspaceViolation as error:
            fail("NX_PATH_OUTSIDE_WORKSPACE", str(error))

    async def describe_current_bodies() -> list[ContractBody]:
        listed = await call("nx_list_bodies", {})
        bodies: list[ContractBody] = []
        for obj in listed.get("objects", []):
            body_id = obj["id"]
            box = await call("nx_get_bounding_box", {"body_id": body_id})
            kind = "other"
            volume = None
            volume_units = None
            try:
                measured_volume = await call("nx_measure_volume", {"body_id": body_id})
                kind = "solid"
                volume = float(measured_volume["volume"])
                volume_units = measured_volume["units"]
            except MCPToolError as error:
                # A sheet/convergent body is valid geometry but has no solid volume.
                if "NX_NOT_SOLID" not in str(error):
                    raise
            bounding_box = box["bounding_box"]
            bodies.append(
                ContractBody(
                    kind=kind,
                    volume=volume,
                    volume_units=volume_units,
                    minimum=bounding_box["minimum"],
                    maximum=bounding_box["maximum"],
                    dimensions=bounding_box["dimensions"],
                )
            )
        return bodies

    def compare_body(
        expected: ContractBody,
        actual: ContractBody,
        rel_tol: float,
        abs_tol: float,
    ) -> tuple[float, str]:
        if expected.kind != actual.kind:
            return 2.0, f"kind expected {expected.kind}, actual {actual.kind}"
        if expected.volume is None:
            if actual.volume is not None:
                return 2.0, f"volume expected none, actual {actual.volume:g}"
        elif actual.volume is None:
            return 2.0, "volume expected, actual none"

        worst_ratio = 0.0
        worst_detail = ""

        def add(field: str, expected_value: float, actual_value: float) -> None:
            nonlocal worst_ratio, worst_detail
            error = abs(expected_value - actual_value)
            bound = max(abs_tol, rel_tol * max(abs(expected_value), abs(actual_value)))
            if error == 0:
                ratio = 0.0
            elif bound <= 0:
                ratio = float("inf")
            else:
                ratio = error / bound
            if ratio > worst_ratio:
                worst_ratio = ratio
                worst_detail = (
                    f"{field} expected {expected_value:g}, actual {actual_value:g} "
                    f"(diff {error:g}, tolerance {bound:g})"
                )

        if expected.volume is not None and actual.volume is not None:
            add("volume", expected.volume, actual.volume)
        if expected.volume_units != actual.volume_units:
            return 2.0, (
                f"volume units expected {expected.volume_units}, actual {actual.volume_units}"
            )
        for axis in ("x", "y", "z"):
            add(
                "dimensions." + axis,
                float(getattr(expected.dimensions, axis)),
                float(getattr(actual.dimensions, axis)),
            )
            add(
                "minimum." + axis,
                float(getattr(expected.minimum, axis)),
                float(getattr(actual.minimum, axis)),
            )
            add(
                "maximum." + axis,
                float(getattr(expected.maximum, axis)),
                float(getattr(actual.maximum, axis)),
            )
        return worst_ratio, worst_detail

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
    async def nx_capture_contract(name: str) -> CaptureContractResult:
        """Capture the current part's bodies, volumes and bounding boxes as a reusable contract."""
        target = contract_path(name)
        status = await call("nx_status", {})
        if not status.get("active_part"):
            fail("NX_NO_WORK_PART", "Open or create a part before capturing a design contract.")
        units = status.get("units")
        if units not in ("mm", "inch"):
            fail("NX_UNSUPPORTED_UNITS", "The work part units must be mm or inch.")
        bodies = await describe_current_bodies()
        features = await call("nx_list_features", {})
        sketches = await call("nx_list_sketches", {})
        captured_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
        part = status.get("active_part") or {}
        part_name = part.get("name") if isinstance(part, dict) else None
        contract = DesignContract(
            name=name,
            captured_utc=captured_utc,
            units=units,
            part_name=part_name or None,
            body_count=len(bodies),
            feature_count=len(features.get("objects", [])),
            sketch_count=len(sketches.get("objects", [])),
            bodies=bodies,
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(contract.model_dump(), ensure_ascii=False, indent=2) + chr(10),
            encoding="utf-8",
        )
        return CaptureContractResult(
            name=name,
            path=str(target),
            units=units,
            body_count=contract.body_count,
            feature_count=contract.feature_count,
            sketch_count=contract.sketch_count,
            captured_utc=captured_utc,
            message=f"Captured {contract.body_count} bodies into contract '{name}'.",
        )

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False))
    async def nx_verify_contract(
        name: str,
        rel_tol: float = 1e-4,
        abs_tol: float = 1e-6,
    ) -> VerifyContractResult:
        """Re-measure the current part and compare it with a saved design contract."""
        if rel_tol < 0 or abs_tol < 0 or rel_tol != rel_tol or abs_tol != abs_tol:
            fail("NX_INVALID_ARGUMENT", "Tolerances must be finite and non-negative.")
        if rel_tol == float("inf") or abs_tol == float("inf"):
            fail("NX_INVALID_ARGUMENT", "Tolerances must be finite and non-negative.")
        target = contract_path(name)
        if not target.exists():
            fail("NX_CONTRACT_NOT_FOUND", f"Design contract '{name}' was not found at {target}.")
        try:
            contract = DesignContract.model_validate_json(target.read_text(encoding="utf-8"))
        except Exception as error:
            fail("NX_CONTRACT_INVALID", f"Design contract '{name}' is invalid: {error}")
        status = await call("nx_status", {})
        if not status.get("active_part"):
            fail("NX_NO_WORK_PART", "Open a part before verifying a design contract.")
        actual_units = status.get("units")
        if actual_units not in ("mm", "inch"):
            actual_units = None
        listed = await call("nx_list_bodies", {})
        actual_body_count = len(listed.get("objects", []))
        if actual_units != contract.units:
            return VerifyContractResult(
                name=name,
                passed=False,
                units_expected=contract.units,
                units_actual=actual_units,
                body_count_expected=contract.body_count,
                body_count_actual=actual_body_count,
                matched_bodies=0,
                rel_tol=rel_tol,
                abs_tol=abs_tol,
                issues=[f"units changed: expected {contract.units}, actual {actual_units or 'unknown'}"],
                message=f"Contract '{name}' failed: part units changed.",
            )
        actual_bodies = await describe_current_bodies()
        issues: list[str] = []
        if len(actual_bodies) != contract.body_count:
            issues.append(
                f"body count changed: expected {contract.body_count}, actual {len(actual_bodies)}"
            )
        unused = set(range(len(actual_bodies)))
        matched = 0
        for index, expected_body in enumerate(contract.bodies):
            best_score = float("inf")
            best_index: int | None = None
            best_detail = ""
            for candidate in sorted(unused):
                score, detail = compare_body(
                    expected_body, actual_bodies[candidate], rel_tol, abs_tol
                )
                if score < best_score:
                    best_score = score
                    best_index = candidate
                    best_detail = detail
            if best_index is not None and best_score <= 1.0:
                unused.remove(best_index)
                matched += 1
            else:
                issues.append(
                    f"body[{index}] ({expected_body.kind}) not matched: "
                    + (best_detail or "no actual body available")
                )
        passed = not issues and matched == len(contract.bodies)
        if passed:
            message = f"Contract '{name}' passed: {matched} bodies match."
        else:
            message = f"Contract '{name}' failed with {len(issues)} issue(s)."
        return VerifyContractResult(
            name=name,
            passed=passed,
            units_expected=contract.units,
            units_actual=actual_units,
            body_count_expected=contract.body_count,
            body_count_actual=len(actual_bodies),
            matched_bodies=matched,
            rel_tol=rel_tol,
            abs_tol=abs_tol,
            issues=issues,
            message=message,
        )
