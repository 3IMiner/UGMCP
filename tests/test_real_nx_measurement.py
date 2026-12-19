"""Real-NX numeric acceptance for the read-only inspection tools.

This module is gated by the ``real_nx`` marker and NX_MCP_REAL_NX=1.
It must run on a dedicated runner with an owned bridge and no user work part.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

from nx_mcp.real_smoke import _call
from nx_mcp.runtime import NXToolError

pytestmark = pytest.mark.real_nx

BOX_TOLERANCE = 1e-6
VOLUME_TOLERANCE = 1e-3



async def _build_block(client, workspace: Path, path: str, units: str, *, reverse: bool):
    created = await _call(client, "nx_create_part", {"path": path, "units": units})
    owned_id = created["part"]["part_id"]
    try:
        sketch = await _call(client, "nx_create_sketch", {"plane": "XY"})
        sketch_id = sketch["object"]["id"]
        await _call(
            client,
            "nx_sketch_rectangle",
            {
                "sketch_id": sketch_id,
                "corner1": {"x": 0, "y": 0},
                "corner2": {"x": 20, "y": 10},
            },
        )
        await _call(client, "nx_finish_sketch", {"sketch_id": sketch_id})
        extruded = await _call(
            client,
            "nx_extrude",
            {"sketch_id": sketch_id, "distance": 12.5, "reverse": reverse},
        )
        return owned_id, extruded["body"]["id"]
    except BaseException:
        current = (await _call(client, "nx_status", {}))["active_part"]
        if current is not None and current["part_id"] == owned_id:
            await _call(client, "nx_close_part", {"save": False})
        raise


async def _check_block(client, body_id: str, units: str, *, reverse: bool) -> None:
    box = await _call(client, "nx_get_bounding_box", {"body_id": body_id})
    assert box["units"] == units
    assert box["coordinate_system"] == "work_part_absolute"
    assert box["exact"] is False
    z_min, z_max = (-12.5, 0.0) if reverse else (0.0, 12.5)
    expected = {
        "minimum": (0.0, 0.0, z_min),
        "maximum": (20.0, 10.0, z_max),
        "dimensions": (20.0, 10.0, 12.5),
    }
    for field, axes in (("minimum", "xyz"), ("maximum", "xyz"), ("dimensions", "xyz")):
        for axis, expected_value in zip(axes, expected[field], strict=True):
            assert abs(box["bounding_box"][field][axis] - expected_value) <= BOX_TOLERANCE, (
                field,
                axis,
                box["bounding_box"][field][axis],
                expected_value,
            )

    volume = await _call(client, "nx_measure_volume", {"body_id": body_id})
    assert volume["units"] == f"{units}^3"
    assert volume["exact"] is True
    assert abs(volume["volume"] - 2500.0) <= VOLUME_TOLERANCE, volume

    distance = await _call(
        client, "nx_measure_distance", {"body_id_a": body_id, "body_id_b": body_id}
    )
    assert distance["units"] == units
    assert distance["distance"] == 0.0


@pytest.mark.asyncio
@pytest.mark.parametrize("units", ["mm", "inch"])
async def test_real_nx_inspection_numbers_and_save_reopen(units) -> None:
    if os.environ.get("NX_MCP_REAL_NX") != "1":
        pytest.skip("requires a dedicated Siemens NX runner")
    workspace = Path(os.environ["NX_MCP_WORKSPACE"]).resolve()
    prefix = os.environ.get("NX_MCP_REAL_NX_RUN_PREFIX", "pytest-real-nx")
    path = f"{prefix}/inspection-{units}.prt"
    assert not (workspace / path).exists()
    parameters = StdioServerParameters(
        command=sys.executable, args=["-m", "nx_mcp.server"], env=dict(os.environ)
    )

    async with Client(parameters) as client:
        status = await _call(client, "nx_status", {})
        assert status["active_part"] is None, "Do not run against a user work part"
        owned_id, body_id = await _build_block(
            client, workspace, path, units, reverse=False
        )
        failed = False
        try:
            await _check_block(client, body_id, units, reverse=False)
            await _call(client, "nx_save_part", {})
            await _call(client, "nx_close_part", {"save": False})
            owned_id = None
            reopened = await _call(client, "nx_open_part", {"path": path})
            owned_id = reopened["part"]["part_id"]
            bodies = await _call(client, "nx_list_bodies", {})
            assert len(bodies["objects"]) == 1
            await _check_block(client, bodies["objects"][0]["id"], units, reverse=False)
        except BaseException:
            failed = True
            raise
        finally:
            if owned_id is not None:
                try:
                    current = (await _call(client, "nx_status", {}))["active_part"]
                    assert current is not None and current["part_id"] == owned_id
                    await _call(client, "nx_close_part", {"save": False})
                except Exception as cleanup_error:
                    if not failed:
                        raise
                    print(f"Inspection cleanup failed: {cleanup_error}", file=sys.stderr)


@pytest.mark.asyncio
async def test_real_nx_inspection_negative_extrusion_and_errors() -> None:
    if os.environ.get("NX_MCP_REAL_NX") != "1":
        pytest.skip("requires a dedicated Siemens NX runner")
    workspace = Path(os.environ["NX_MCP_WORKSPACE"]).resolve()
    prefix = os.environ.get("NX_MCP_REAL_NX_RUN_PREFIX", "pytest-real-nx")
    path = f"{prefix}/inspection-reverse.prt"
    assert not (workspace / path).exists()
    parameters = StdioServerParameters(
        command=sys.executable, args=["-m", "nx_mcp.server"], env=dict(os.environ)
    )

    async with Client(parameters) as client:
        status = await _call(client, "nx_status", {})
        assert status["active_part"] is None, "Do not run against a user work part"
        owned_id, body_id = await _build_block(
            client, workspace, path, "mm", reverse=True
        )
        failed = False
        try:
            await _check_block(client, body_id, "mm", reverse=True)
            sketch = await _call(client, "nx_list_sketches", {})
            with pytest.raises(RuntimeError, match="NX_OBJECT_TYPE_MISMATCH"):
                await _call(
                    client, "nx_measure_volume", {"body_id": sketch["objects"][0]["id"]}
                )
            with pytest.raises(RuntimeError, match="NX_OBJECT_NOT_FOUND"):
                await _call(client, "nx_get_bounding_box", {"body_id": "obj_unknown"})
        except BaseException:
            failed = True
            raise
        finally:
            if owned_id is not None:
                try:
                    current = (await _call(client, "nx_status", {}))["active_part"]
                    assert current is not None and current["part_id"] == owned_id
                    await _call(client, "nx_close_part", {"save": False})
                except Exception as cleanup_error:
                    if not failed:
                        raise
                    print(f"Inspection cleanup failed: {cleanup_error}", file=sys.stderr)
