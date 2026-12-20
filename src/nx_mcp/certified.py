"""The explicitly certified v0.2 MCP tool surface."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError as MCPToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from nx_mcp import __version__
from nx_mcp.contracts import (
    BlockResult,
    BooleanResult,
    BoundingBoxResult,
    DistanceResult,
    ExportResult,
    ExtrudeResult,
    MakeSolidResult,
    MeasureResult,
    NXToolError,
    ObjectListResult,
    ObjectResult,
    OperationResult,
    PartResult,
    Point2D,
    Point3D,
    StatusResult,
    VolumeResult,
)
from nx_mcp.design_contract import register_design_contract_tools
from nx_mcp.workspace import Workspace, WorkspaceViolation, validate_step_destination


class BridgeCaller(Protocol):
    async def call(self, method: str, params: dict[str, Any]) -> dict[str, Any]: ...


CERTIFIED_TOOL_NAMES = {
    "nx_status",
    "nx_create_part",
    "nx_open_part",
    "nx_save_part",
    "nx_close_part",
    "nx_export_step",
    "nx_list_sketches",
    "nx_list_bodies",
    "nx_list_features",
    "nx_create_sketch",
    "nx_sketch_line",
    "nx_sketch_rectangle",
    "nx_finish_sketch",
    "nx_extrude",
    "nx_create_block",
    "nx_boolean",
    "nx_measure_body",
    "nx_get_bounding_box",
    "nx_measure_volume",
    "nx_measure_distance",
    "nx_make_solid",
    "nx_export_stl",
    "nx_undo",
    "nx_fit_view",
    "nx_capture_contract",
    "nx_verify_contract",
}

SIDECAR_ONLY_TOOL_NAMES = {"nx_capture_contract", "nx_verify_contract"}

def create_certified_server(
    bridge: BridgeCaller,
    workspace: Workspace | None = None,
    *,
    enable_experimental: bool = False,
    enable_journal: bool = False,
) -> MCPServer:
    mcp = MCPServer(
        "nx-mcp",
        instructions="Certified Siemens NX tools for a local NX session.",
        version=__version__,
    )

    async def call(method: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            return await bridge.call(method, params)
        except NXToolError as error:
            raise MCPToolError(json.dumps(error.as_dict(), ensure_ascii=False)) from error

    def resolve_path(path: str) -> str:
        if workspace is None:
            raise MCPToolError(
                json.dumps(
                    NXToolError(
                        "NX_WORKSPACE_NOT_CONFIGURED",
                        "NX_MCP_WORKSPACE must be configured before file operations are used.",
                    ).as_dict(),
                    ensure_ascii=False,
                )
            )
        try:
            return str(workspace.resolve(path))
        except WorkspaceViolation as error:
            tool_error = NXToolError("NX_PATH_OUTSIDE_WORKSPACE", str(error))
            raise MCPToolError(json.dumps(tool_error.as_dict(), ensure_ascii=False)) from error

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False))
    async def nx_status() -> StatusResult:
        """Report bridge, NX version, active part, and its native units (mm/inch)."""
        return StatusResult(**await call("nx_status", {}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
    async def nx_create_part(path: str, units: Literal["mm", "inch"] = "mm") -> PartResult:
        """Create a part inside the configured workspace."""
        return PartResult(
            **await call("nx_create_part", {"path": resolve_path(path), "units": units})
        )

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
    async def nx_open_part(path: str) -> PartResult:
        """Open a part from the configured workspace."""
        return PartResult(**await call("nx_open_part", {"path": resolve_path(path)}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=True))
    async def nx_save_part() -> OperationResult:
        """Save the active work part."""
        return OperationResult(**await call("nx_save_part", {}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=True))
    async def nx_close_part(save: bool = True) -> OperationResult:
        """Close the active work part, optionally saving it first."""
        return OperationResult(**await call("nx_close_part", {"save": save}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=True))
    async def nx_export_step(path: str) -> ExportResult:
        """Export the active work part as STEP inside the configured workspace."""
        destination = resolve_path(path)
        try:
            validate_step_destination(Path(destination))
        except NXToolError as error:
            raise MCPToolError(json.dumps(error.as_dict())) from error
        return ExportResult(**await call("nx_export_step", {"path": destination}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False))
    async def nx_list_sketches() -> ObjectListResult:
        """List sketches in the active work part."""
        return ObjectListResult(**await call("nx_list_sketches", {}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False))
    async def nx_list_bodies() -> ObjectListResult:
        """List bodies in the active work part."""
        return ObjectListResult(**await call("nx_list_bodies", {}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False))
    async def nx_list_features() -> ObjectListResult:
        """List features in the active work part."""
        return ObjectListResult(**await call("nx_list_features", {}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
    async def nx_create_sketch(
        plane: Literal["XY", "XZ", "YZ"] = "XY", name: str | None = None
    ) -> ObjectResult:
        """Create and activate a sketch on a principal datum plane."""
        return ObjectResult(**await call("nx_create_sketch", {"plane": plane, "name": name}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
    async def nx_sketch_line(sketch_id: str, start: Point2D, end: Point2D) -> ObjectResult:
        """Add a line to an explicit sketch reference, using the work part's native units."""
        return ObjectResult(
            **await call(
                "nx_sketch_line",
                {"sketch_id": sketch_id, "start": start.model_dump(), "end": end.model_dump()},
            )
        )

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
    async def nx_sketch_rectangle(
        sketch_id: str, corner1: Point2D, corner2: Point2D
    ) -> ObjectListResult:
        """Add a rectangle to an explicit sketch reference, using the work part's native units."""
        return ObjectListResult(
            **await call(
                "nx_sketch_rectangle",
                {
                    "sketch_id": sketch_id,
                    "corner1": corner1.model_dump(),
                    "corner2": corner2.model_dump(),
                },
            )
        )

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
    async def nx_finish_sketch(sketch_id: str) -> ObjectResult:
        """Deactivate and finish an explicit sketch reference."""
        return ObjectResult(**await call("nx_finish_sketch", {"sketch_id": sketch_id}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
    async def nx_extrude(
        sketch_id: str,
        distance: Annotated[float, Field(gt=0, allow_inf_nan=False)],
        reverse: bool = False,
    ) -> ExtrudeResult:
        """Extrude a sketch into a new body; distance uses the work part's native units."""
        return ExtrudeResult(
            **await call(
                "nx_extrude",
                {"sketch_id": sketch_id, "distance": distance, "reverse": reverse},
            )
        )

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
    async def nx_create_block(
        length: Annotated[float, Field(gt=0, allow_inf_nan=False)],
        width: Annotated[float, Field(gt=0, allow_inf_nan=False)],
        height: Annotated[float, Field(gt=0, allow_inf_nan=False)],
        origin: Point3D | None = None,
    ) -> BlockResult:
        """Create a block solid at a corner origin, in the work part's native units."""
        params: dict[str, Any] = {"length": length, "width": width, "height": height}
        if origin is not None:
            params["origin"] = origin.model_dump()
        return BlockResult(**await call("nx_create_block", params))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=True))
    async def nx_boolean(
        operation: Literal["unite", "subtract", "intersect"],
        target_id: str,
        tool_ids: list[str],
    ) -> BooleanResult:
        """Unite, subtract or intersect tool bodies with a target body; tools are consumed."""
        return BooleanResult(
            **await call(
                "nx_boolean",
                {"operation": operation, "target_id": target_id, "tool_ids": tool_ids},
            )
        )
    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False))
    async def nx_measure_body(body_id: str | None = None) -> MeasureResult:
        """Measure one body: topology flags, facet counts, volume, area, bounding box."""
        return MeasureResult(**await call("nx_measure_body", {"body_id": body_id}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False))
    async def nx_get_bounding_box(body_id: str) -> BoundingBoxResult:
        """Measure a body's bounds in the work part's absolute Cartesian frame."""
        return BoundingBoxResult(**await call("nx_get_bounding_box", {"body_id": body_id}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False))
    async def nx_measure_volume(body_id: str) -> VolumeResult:
        """Measure the exact volume of a solid body in native cubic units."""
        return VolumeResult(**await call("nx_measure_volume", {"body_id": body_id}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False))
    async def nx_measure_distance(body_id_a: str, body_id_b: str) -> DistanceResult:
        """Measure the minimum distance between two bodies in the current work part."""
        return DistanceResult(
            **await call(
                "nx_measure_distance", {"body_id_a": body_id_a, "body_id_b": body_id_b}
            )
        )

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=True))
    async def nx_make_solid(body_id: str | None = None) -> MakeSolidResult:
        """Convert a convergent or sheet body into a solid body with the Make Solid feature."""
        return MakeSolidResult(**await call("nx_make_solid", {"body_id": body_id}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=True))
    async def nx_export_stl(path: str, body_id: str | None = None) -> ExportResult:
        """Export one body to a binary STL inside the configured workspace."""
        return ExportResult(
            **await call("nx_export_stl", {"path": resolve_path(path), "body_id": body_id})
        )

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=True))
    async def nx_undo() -> OperationResult:
        """Undo the last visible NX MCP operation."""
        return OperationResult(**await call("nx_undo", {}))

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
    async def nx_fit_view() -> OperationResult:
        """Fit the active modeling view."""
        return OperationResult(**await call("nx_fit_view", {}))

    register_design_contract_tools(mcp, call, workspace)

    if enable_experimental:
        from nx_mcp.experimental import add_experimental_tools

        add_experimental_tools(
            mcp,
            call,
            CERTIFIED_TOOL_NAMES,
            workspace,
            enable_journal=enable_journal,
        )

    return mcp
