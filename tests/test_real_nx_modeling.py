"""Real-NX numeric acceptance for the ported block and boolean tools."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

from nx_mcp.real_smoke import _call

pytestmark = pytest.mark.real_nx

VOLUME_TOLERANCE = 1e-3
BOX_TOLERANCE = 1e-6


def _client() -> Client:
    parameters = StdioServerParameters(
        command=sys.executable, args=["-m", "nx_mcp.server"], env=dict(os.environ)
    )
    return Client(parameters)


async def _close(client) -> None:
    current = (await _call(client, "nx_status", {}))["active_part"]
    if current is not None:
        await _call(client, "nx_close_part", {"save": False})


@pytest.mark.asyncio
async def test_real_nx_create_block_and_subtract() -> None:
    if os.environ.get("NX_MCP_REAL_NX") != "1":
        pytest.skip("requires a dedicated Siemens NX runner")
    workspace = Path(os.environ["NX_MCP_WORKSPACE"]).resolve()
    prefix = os.environ.get("NX_MCP_REAL_NX_RUN_PREFIX", "pytest-real-nx")
    path = f"{prefix}/modeling-block.prt"
    assert not (workspace / path).exists()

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
            box = await _call(client, "nx_get_bounding_box", {"body_id": body_id})
            for axis, expected in (("x", 20.0), ("y", 10.0), ("z", 5.0)):
                assert abs(box["bounding_box"]["dimensions"][axis] - expected) <= BOX_TOLERANCE
            volume = await _call(client, "nx_measure_volume", {"body_id": body_id})
            assert abs(volume["volume"] - 1000.0) <= VOLUME_TOLERANCE, volume
            assert volume["units"] == "mm^3"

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
            result = await _call(
                client,
                "nx_boolean",
                {
                    "operation": "subtract",
                    "target_id": body_id,
                    "tool_ids": [cutter["body"]["id"]],
                },
            )
            assert result["feature"]["kind"] == "feature"
            assert result["bodies"], result
            after = await _call(
                client, "nx_measure_volume", {"body_id": result["bodies"][0]["id"]}
            )
            assert abs(after["volume"] - 875.0) <= VOLUME_TOLERANCE, after
        except BaseException:
            failed = True
            raise
        finally:
            if not failed:
                try:
                    current = (await _call(client, "nx_status", {}))["active_part"]
                    assert current is not None and current["part_id"] == owned_id
                    await _call(client, "nx_close_part", {"save": False})
                except Exception as cleanup_error:
                    print(f"Modeling cleanup failed: {cleanup_error}", file=sys.stderr)
            else:
                try:
                    await _close(client)
                except Exception:
                    pass


@pytest.mark.asyncio
async def test_real_nx_boolean_unite_and_intersect() -> None:
    if os.environ.get("NX_MCP_REAL_NX") != "1":
        pytest.skip("requires a dedicated Siemens NX runner")
    workspace = Path(os.environ["NX_MCP_WORKSPACE"]).resolve()
    prefix = os.environ.get("NX_MCP_REAL_NX_RUN_PREFIX", "pytest-real-nx")
    path = f"{prefix}/modeling-boolean.prt"
    assert not (workspace / path).exists()

    async with _client() as client:
        status = await _call(client, "nx_status", {})
        assert status["active_part"] is None, "Do not run against a user work part"
        created = await _call(client, "nx_create_part", {"path": path, "units": "mm"})
        owned_id = created["part"]["part_id"]
        failed = False
        try:
            first = await _call(
                client, "nx_create_block", {"length": 20, "width": 10, "height": 5}
            )
            second = await _call(
                client, "nx_create_block", {"length": 5, "width": 5, "height": 5}
            )
            united = await _call(
                client,
                "nx_boolean",
                {
                    "operation": "unite",
                    "target_id": first["body"]["id"],
                    "tool_ids": [second["body"]["id"]],
                },
            )
            assert len(united["bodies"]) == 1, united
            merged_id = united["bodies"][0]["id"]
            merged = await _call(client, "nx_measure_volume", {"body_id": merged_id})
            assert abs(merged["volume"] - 1000.0) <= VOLUME_TOLERANCE, merged
            count = await _call(client, "nx_list_bodies", {})
            assert len(count["objects"]) == 1

            third = await _call(
                client, "nx_create_block", {"length": 5, "width": 5, "height": 5}
            )
            intersected = await _call(
                client,
                "nx_boolean",
                {
                    "operation": "intersect",
                    "target_id": merged_id,
                    "tool_ids": [third["body"]["id"]],
                },
            )
            assert intersected["bodies"], intersected
            cut = await _call(
                client, "nx_measure_volume", {"body_id": intersected["bodies"][0]["id"]}
            )
            assert abs(cut["volume"] - 125.0) <= VOLUME_TOLERANCE, cut
        except BaseException:
            failed = True
            raise
        finally:
            if not failed:
                try:
                    current = (await _call(client, "nx_status", {}))["active_part"]
                    assert current is not None and current["part_id"] == owned_id
                    await _call(client, "nx_close_part", {"save": False})
                except Exception as cleanup_error:
                    print(f"Boolean cleanup failed: {cleanup_error}", file=sys.stderr)
            else:
                try:
                    await _close(client)
                except Exception:
                    pass
