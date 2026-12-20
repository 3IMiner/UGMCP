"""Design Contract sidecar tools: capture, reverify, and mismatch diagnostics."""

import pytest
from mcp.client import Client

from nx_mcp.server import create_server
from nx_mcp.workspace import Workspace

pytestmark = pytest.mark.integration


class ContractBridge:
    def __init__(self) -> None:
        self.volume = 1000.0
        self.dim_x = 10.0
        self.dim_y = 20.0
        self.dim_z = 5.0
        self.units = "mm"

    async def call(self, method: str, params: dict):
        if method == "nx_status":
            return {
                "connected": True,
                "nx_version": "NX test",
                "bridge_protocol": 1,
                "bridge_implementation": "python_batch",
                "active_part": {"id": "part:1", "name": "block.prt"},
                "units": self.units,
            }
        if method == "nx_list_bodies":
            return {"objects": [{"id": "body:1", "kind": "body"}]}
        if method == "nx_list_features":
            return {"objects": [{"id": "feature:1", "kind": "feature"}]}
        if method == "nx_list_sketches":
            return {"objects": []}
        if method == "nx_measure_body":
            return {"is_solid": True, "is_sheet": False, "face_count": 6}
        if method == "nx_measure_volume":
            return {"volume": self.volume, "units": "mm^3" if self.units == "mm" else "inch^3"}
        if method == "nx_get_bounding_box":
            return {
                "bounding_box": {
                    "minimum": {"x": 0.0, "y": 0.0, "z": 0.0},
                    "maximum": {"x": self.dim_x, "y": self.dim_y, "z": self.dim_z},
                    "dimensions": {"x": self.dim_x, "y": self.dim_y, "z": self.dim_z},
                }
            }
        raise AssertionError("unexpected bridge call: " + method)


@pytest.mark.asyncio
async def test_capture_contract_writes_file_and_verify_passes(tmp_path):
    bridge = ContractBridge()
    async with Client(create_server(bridge, Workspace(tmp_path))) as client:
        captured = await client.call_tool("nx_capture_contract", {"name": "block-v1"})
        assert not captured.is_error, captured.content
        data = captured.structured_content
        assert data["body_count"] == 1
        assert data["feature_count"] == 1
        assert data["units"] == "mm"
        saved = tmp_path / "contracts" / "block-v1.json"
        assert saved.exists()
        verified = await client.call_tool("nx_verify_contract", {"name": "block-v1"})
        assert not verified.is_error
        assert verified.structured_content["passed"] is True
        assert verified.structured_content["matched_bodies"] == 1
        assert verified.structured_content["issues"] == []


@pytest.mark.asyncio
async def test_verify_contract_reports_volume_and_box_changes(tmp_path):
    bridge = ContractBridge()
    async with Client(create_server(bridge, Workspace(tmp_path))) as client:
        await client.call_tool("nx_capture_contract", {"name": "block-v1"})
        bridge.volume = 875.0
        changed = await client.call_tool("nx_verify_contract", {"name": "block-v1"})
        assert changed.structured_content["passed"] is False
        assert changed.structured_content["issues"]
        assert "volume" in changed.structured_content["issues"][0]
        bridge.volume = 1000.0
        bridge.dim_x = 11.0
        box_changed = await client.call_tool("nx_verify_contract", {"name": "block-v1"})
        assert box_changed.structured_content["passed"] is False
        assert "dimensions.x" in box_changed.structured_content["issues"][0]


@pytest.mark.asyncio
async def test_verify_contract_honors_tolerance_and_units(tmp_path):
    bridge = ContractBridge()
    async with Client(create_server(bridge, Workspace(tmp_path))) as client:
        await client.call_tool("nx_capture_contract", {"name": "block-v1"})
        bridge.volume = 1000.05
        loose = await client.call_tool("nx_verify_contract", {"name": "block-v1"})
        assert loose.structured_content["passed"] is True
        tight = await client.call_tool(
            "nx_verify_contract", {"name": "block-v1", "rel_tol": 1e-6, "abs_tol": 1e-9}
        )
        assert tight.structured_content["passed"] is False
        bridge.volume = 1000.0
        bridge.units = "inch"
        units = await client.call_tool("nx_verify_contract", {"name": "block-v1"})
        assert units.structured_content["passed"] is False
        assert "units changed" in units.structured_content["issues"][0]


@pytest.mark.asyncio
async def test_verify_rejects_missing_or_unsafe_contract_names(tmp_path):
    async with Client(create_server(ContractBridge(), Workspace(tmp_path))) as client:
        missing = await client.call_tool("nx_verify_contract", {"name": "not-there"})
        assert missing.is_error
        assert "NX_CONTRACT_NOT_FOUND" in missing.content[0].text
        unsafe = await client.call_tool("nx_capture_contract", {"name": "../escape"})
        assert unsafe.is_error
        assert "NX_INVALID_ARGUMENT" in unsafe.content[0].text
