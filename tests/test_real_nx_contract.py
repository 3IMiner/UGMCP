"""Real-NX acceptance for the Design Contract capture/verify workflow."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

from nx_mcp.real_smoke import _call

pytestmark = pytest.mark.real_nx


def _client() -> Client:
    parameters = StdioServerParameters(
        command=sys.executable, args=["-m", "nx_mcp.server"], env=dict(os.environ)
    )
    return Client(parameters)


def _issue_text(result):
    assert "issues" in result or "content" in result
    return str(result)


@pytest.mark.asyncio
async def test_real_nx_design_contract_roundtrip() -> None:
    if os.environ.get("NX_MCP_REAL_NX") != "1":
        pytest.skip("requires a dedicated Siemens NX runner")
    workspace = Path(os.environ["NX_MCP_WORKSPACE"]).resolve()
    prefix = os.environ.get("NX_MCP_REAL_NX_RUN_PREFIX", "pytest-real-nx")
    name = prefix.replace("/", "-") + "-contract"
    path = f"{prefix}/contract-block.prt"
    assert not (workspace / path).exists()
    assert not (workspace / "contracts" / (name + ".json")).exists()

    async with _client() as client:
        status = await _call(client, "nx_status", {})
        assert status["active_part"] is None, "Do not run against a user work part"
        created = await _call(client, "nx_create_part", {"path": path, "units": "mm"})
        owned_id = created["part"]["part_id"]
        failed = False
        try:
            block = await _call(
                client,
                "nx_create_block",
                {"length": 20, "width": 10, "height": 5},
            )
            body_id = block["body"]["id"]
            captured = await _call(client, "nx_capture_contract", {"name": name})
            assert captured["body_count"] == 1
            assert captured["units"] == "mm"
            assert (workspace / "contracts" / (name + ".json")).is_file()

            passed = await _call(client, "nx_verify_contract", {"name": name})
            assert passed["passed"] is True, passed
            assert passed["matched_bodies"] == 1
            assert passed["issues"] == []

            await _call(client, "nx_save_part", {})
            await _call(client, "nx_close_part", {"save": False})
            owned_id = None
            reopened = await _call(client, "nx_open_part", {"path": path})
            owned_id = reopened["part"]["part_id"]
            after_reopen = await _call(client, "nx_verify_contract", {"name": name})
            assert after_reopen["passed"] is True, after_reopen

            status = await _call(client, "nx_status", {})
            body_id = (await _call(client, "nx_list_bodies", {}))["objects"][0]["id"]
            cutter = await _call(
                client,
                "nx_create_block",
                {
                    "length": 5,
                    "width": 5,
                    "height": 5,
                    "origin": {"x": 0, "y": 0, "z": 0},
                },
            )
            subtracted = await _call(
                client,
                "nx_boolean",
                {
                    "operation": "subtract",
                    "target_id": body_id,
                    "tool_ids": [cutter["body"]["id"]],
                },
            )
            assert subtracted["bodies"], subtracted
            changed = await _call(client, "nx_verify_contract", {"name": name})
            assert changed["passed"] is False, changed
            assert changed["issues"], changed
            assert any("volume" in issue for issue in changed["issues"]), changed

            await _call(client, "nx_undo", {})
            # The cutter block creation was a separate mutation: undo it too.
            await _call(client, "nx_undo", {})
            restored = await _call(client, "nx_verify_contract", {"name": name})
            assert restored["passed"] is True, restored
        except BaseException:
            failed = True
            raise
        finally:
            if owned_id is not None:
                try:
                    current = (await _call(client, "nx_status", {}))["active_part"]
                    if current is not None and current["part_id"] == owned_id:
                        await _call(client, "nx_close_part", {"save": False})
                except Exception as cleanup_error:
                    if not failed:
                        raise
                    print(f"Contract acceptance cleanup failed: {cleanup_error}", file=sys.stderr)
