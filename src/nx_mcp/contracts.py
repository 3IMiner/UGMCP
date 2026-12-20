"""Typed public contracts shared by MCP tools and the NX bridge."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from nx_mcp.runtime import NXToolError, ObjectKind, ObjectRef

__all__ = [
    "AbsoluteBoundingBox",
    "BlockResult",
    "BooleanResult",
    "BoundingBoxResult",
    "DistanceResult",
    "ExportResult",
    "ExtrudeResult",
    "MakeSolidResult",
    "MeasureResult",
    "NXToolError",
    "ObjectKind",
    "ObjectListResult",
    "ObjectRef",
    "ObjectResult",
    "OperationResult",
    "PartResult",
    "Point2D",
    "StatusResult",
    "ToolSuccess",
    "VolumeResult",
]


class Point2D(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)


class ToolSuccess(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    message: str = ""
    data: dict[str, Any] = Field(default_factory=dict)


class OperationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    message: str


class StatusResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    connected: bool
    nx_version: str
    bridge_protocol: int
    bridge_implementation: Literal["python_batch", "csharp_gui", "unknown"] = "unknown"
    active_part: ObjectRef | None = None
    units: Literal["mm", "inch"] | None = None


class PartResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    part: ObjectRef
    message: str = ""


class ObjectResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    object: ObjectRef
    message: str = ""


class ObjectListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    objects: list[ObjectRef]
    message: str = ""


class ExtrudeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    feature: ObjectRef
    body: ObjectRef
    message: str = ""


class ExportResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    path: str
    message: str = ""


class Point3D(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)
    z: float = Field(allow_inf_nan=False)


class BoundingBox(BaseModel):
    model_config = ConfigDict(extra="forbid")

    minimum: Point3D
    maximum: Point3D
    size: Point3D


class AbsoluteBoundingBox(BaseModel):
    """An axis-aligned box in the work part's absolute Cartesian frame."""

    model_config = ConfigDict(extra="forbid")

    minimum: Point3D
    maximum: Point3D
    dimensions: Point3D


class MeasureResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    body: ObjectRef
    is_solid: bool
    is_sheet: bool
    is_convergent: bool
    face_count: int
    facet_count: int
    vertex_count: int
    volume: float
    surface_area: float
    bounding_box: BoundingBox
    message: str = ""


class BlockResult(BaseModel):
    """A block feature and the solid body it created."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    feature: ObjectRef
    body: ObjectRef
    message: str = ""


class BooleanResult(BaseModel):
    """The committed boolean feature and its resulting bodies."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    feature: ObjectRef
    bodies: list[ObjectRef]
    message: str = ""


class BoundingBoxResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    body: ObjectRef
    coordinate_system: Literal["work_part_absolute"] = "work_part_absolute"
    units: Literal["mm", "inch"]
    exact: bool
    bounding_box: AbsoluteBoundingBox
    message: str = ""


class VolumeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    body: ObjectRef
    volume: float = Field(allow_inf_nan=False, ge=0)
    units: Literal["mm^3", "inch^3"]
    exact: bool
    message: str = ""


class DistanceResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    body_a: ObjectRef
    body_b: ObjectRef
    distance: float = Field(allow_inf_nan=False, ge=0)
    units: Literal["mm", "inch"]
    message: str = ""


class MakeSolidResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    feature: ObjectRef
    bodies: list[ObjectRef]
    message: str = ""
