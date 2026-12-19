"""NX-process command executor and manual bridge lifecycle."""

from __future__ import annotations

import inspect
import math
import os
import secrets
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from shutil import rmtree
from typing import Any

from nx_mcp.bridge import (
    BRIDGE_PROTOCOL_VERSION,
    BridgeDescriptor,
    BridgeServer,
    MainThreadDispatcher,
    ObjectRegistry,
    default_descriptor_path,
    descriptor_startup_lock,
    refuse_live_descriptor,
)
from nx_mcp.runtime import NXToolError, ObjectKind
from nx_mcp.workspace import Workspace, WorkspaceViolation, validate_step_destination


class NXOpenExecutor:
    """Executes the certified bridge commands against one live NX session."""

    _MODEL_MUTATIONS = {
        "nx_create_sketch",
        "nx_sketch_line",
        "nx_sketch_rectangle",
        "nx_finish_sketch",
        "nx_extrude",
        "nx_make_solid",
        "nx_create_block",
        "nx_boolean",
    }

    def __init__(
        self,
        session: Any,
        nxopen: Any,
        nx_version: str,
        workspace: Workspace,
        *,
        enable_experimental: bool = False,
        enable_journal: bool = False,
    ) -> None:
        self.session = session
        self.nxopen = nxopen
        self.nx_version = nx_version
        self.workspace = workspace
        self.enable_experimental = enable_experimental
        self.enable_journal = enable_experimental and enable_journal
        self.objects = ObjectRegistry()
        self._undo_marks: list[Any] = []
        self._undo_part_id: str | None = None
        self._unsafe_parts: set[str] = set()
        self._handlers: dict[str, Callable[..., dict[str, Any]]] = {
            "nx_status": self._status,
            "nx_create_part": self._create_part,
            "nx_open_part": self._open_part,
            "nx_save_part": self._save_part,
            "nx_close_part": self._close_part,
            "nx_export_step": self._export_step,
            "nx_list_sketches": lambda: self._list_objects("Sketches", "sketch"),
            "nx_list_bodies": lambda: self._list_objects("Bodies", "body"),
            "nx_list_features": lambda: self._list_objects("Features", "feature"),
            "nx_create_sketch": self._create_sketch,
            "nx_sketch_line": self._sketch_line,
            "nx_sketch_rectangle": self._sketch_rectangle,
            "nx_finish_sketch": self._finish_sketch,
            "nx_extrude": self._extrude,
            "nx_create_block": self._create_block,
            "nx_boolean": self._boolean,
            "nx_measure_body": self._measure_body,
            "nx_get_bounding_box": self._get_bounding_box,
            "nx_measure_volume": self._measure_volume,
            "nx_measure_distance": self._measure_distance,
            "nx_make_solid": self._make_solid,
            "nx_export_stl": self._export_stl,
            "nx_undo": self._undo,
            "nx_fit_view": self._fit_view,
        }

    def execute(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        part = self._work_part(required=False)
        part_id = self._part_id(part) if part is not None else None
        self._sync_undo_part(part_id)
        if part_id in self._unsafe_parts and not (
            method in {"nx_status", "nx_list_sketches", "nx_list_bodies", "nx_list_features"}
            or method in {"nx_get_bounding_box", "nx_measure_volume", "nx_measure_distance"}
            or (method == "nx_close_part" and params.get("save") is False)
        ):
            raise NXToolError(
                "NX_ROLLBACK_FAILED",
                "This part requires recovery: close without saving and reopen, or restart the bridge.",
            )
        handler = self._handlers.get(method)
        if handler is None:
            if self.enable_experimental:
                from nx_mcp.experimental import execute_legacy

                return execute_legacy(
                    method,
                    params,
                    self.workspace,
                    enable_journal=self.enable_journal,
                )
            raise NXToolError("NX_TOOL_NOT_FOUND", f"Unsupported bridge command: {method}")
        self._validate_params(handler, params)
        undo_mark = None
        try:
            if method in self._MODEL_MUTATIONS:
                self._work_part()
                undo_mark = self.session.SetUndoMark(
                    self.nxopen.Session.MarkVisibility.Visible,
                    f"NX MCP: {method}",
                )
            result = handler(**params)
            current_part = self._work_part(required=False)
            self._sync_undo_part(self._part_id(current_part) if current_part is not None else None)
            if undo_mark is not None:
                self._undo_marks.append(undo_mark)
            return result
        except WorkspaceViolation as error:
            raise NXToolError("NX_PATH_OUTSIDE_WORKSPACE", str(error)) from error
        except NXToolError as error:
            if undo_mark is not None:
                self._rollback(undo_mark, error, part_id)
            raise
        except Exception as error:
            if undo_mark is not None:
                self._rollback(undo_mark, error, part_id)
            raise NXToolError(
                "NX_API_ERROR",
                str(error),
                nx_code=getattr(error, "ErrorCode", None),
            ) from error

    def _sync_undo_part(self, part_id: str | None) -> None:
        if self._undo_part_id != part_id:
            self._undo_marks.clear()
            self._undo_part_id = part_id

    @staticmethod
    def _number(value: Any) -> float:
        try:
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError
            return float(value)
        except (ValueError, OverflowError) as error:
            raise NXToolError(
                "NX_INVALID_ARGUMENT", "Coordinates and distances must be finite numbers"
            ) from error

    def _validate_params(self, handler: Callable[..., Any], params: dict[str, Any]) -> None:
        try:
            bound = inspect.signature(handler).bind(**params)
        except TypeError as error:
            raise NXToolError(
                "NX_INVALID_ARGUMENT", "Command parameters do not match its signature"
            ) from error
        bound.apply_defaults()
        values = bound.arguments
        for field, choices in (
            ("units", ("mm", "inch")),
            ("plane", ("XY", "XZ", "YZ")),
            ("operation", ("unite", "subtract", "intersect")),
        ):
            if field in values and values[field] not in choices:
                raise NXToolError("NX_INVALID_ARGUMENT", f"Invalid {field}")
        for field in ("path", "sketch_id", "body_id", "body_id_a", "body_id_b", "target_id"):
            if field in values and values[field] is not None and (
                not isinstance(values[field], str)
                or not values[field].strip()
                or "\0" in values[field]
            ):
                raise NXToolError("NX_INVALID_ARGUMENT", f"{field} must be a non-empty string")
        if values.get("name") is not None and not isinstance(values["name"], str):
            raise NXToolError("NX_INVALID_ARGUMENT", "name must be a string or null")
        for field in ("save", "reverse"):
            if field in values and type(values[field]) is not bool:
                raise NXToolError("NX_INVALID_ARGUMENT", f"{field} must be a boolean")
        if "distance" in values and self._number(values["distance"]) <= 0:
            raise NXToolError("NX_INVALID_ARGUMENT", "distance must be greater than zero")
        points = {}
        for field in ("start", "end", "corner1", "corner2"):
            if field in values:
                point = values[field]
                if not isinstance(point, dict) or set(point) != {"x", "y"}:
                    raise NXToolError("NX_INVALID_ARGUMENT", f"{field} must contain x and y")
                points[field] = (self._number(point["x"]), self._number(point["y"]))
        if "start" in points and points["start"] == points["end"]:
            raise NXToolError("NX_INVALID_ARGUMENT", "Line length must be non-zero")
        if "corner1" in points and any(
            a == b for a, b in zip(points["corner1"], points["corner2"], strict=True)
        ):
            raise NXToolError("NX_INVALID_ARGUMENT", "Rectangle width and height must be non-zero")
        if values.get("sketch_id") is not None:
            self.objects.resolve(
                values["sketch_id"],
                expected_kind="sketch",
                part_id=self._part_id(self._work_part()),
            )
        body_fields = [
            field
            for field in ("body_id", "body_id_a", "body_id_b")
            if values.get(field) is not None
        ]
        if body_fields:
            part_id = self._part_id(self._work_part())
            for field in body_fields:
                self.objects.resolve(values[field], expected_kind="body", part_id=part_id)

    def _rollback(self, undo_mark: Any, original_error: Exception, part_id: str | None) -> None:
        try:
            self.session.UndoToMark(undo_mark, None)
            self.session.DeleteUndoMark(undo_mark, None)
        except Exception as rollback_error:
            self._undo_marks.clear()
            if part_id is not None:
                self._unsafe_parts.add(part_id)
            raise NXToolError(
                "NX_ROLLBACK_FAILED",
                "Operation failed and rollback requires recovery: close without saving and reopen, or restart the bridge.",
                details={
                    "operation_error": str(original_error),
                    "rollback_error": str(rollback_error),
                },
            ) from rollback_error
        finally:
            if part_id is not None:
                self.objects.invalidate_part(part_id)

    def _work_part(self, *, required: bool = True) -> Any | None:
        part = getattr(self.session.Parts, "Work", None)
        if part is None and required:
            raise NXToolError(
                "NX_NO_WORK_PART",
                "No work part is open.",
                suggestion="Use nx_open_part or nx_create_part first.",
            )
        return part

    @staticmethod
    def _name(value: Any, fallback: str) -> str:
        name = getattr(value, "Name", fallback)
        return str(name() if callable(name) else name)

    @staticmethod
    def _part_id(part: Any) -> str:
        native_id = getattr(part, "Tag", None)
        return f"part_{native_id if native_id is not None else id(part)}"

    def _reference(self, value: Any, kind: ObjectKind, part: Any, fallback: str) -> dict[str, Any]:
        return self.objects.register(
            value,
            kind=kind,
            name=self._name(value, fallback),
            part_id=self._part_id(part),
        ).model_dump()

    def _status(self) -> dict[str, Any]:
        part = self._work_part(required=False)
        units = None
        if part is not None:
            native_units = part.PartUnits
            if native_units == self.nxopen.BasePart.Units.Millimeters:
                units = "mm"
            elif native_units == self.nxopen.BasePart.Units.Inches:
                units = "inch"
            else:
                raise NXToolError("NX_UNSUPPORTED_UNITS", "Unrecognized work part units")
        return {
            "connected": True,
            "nx_version": self.nx_version,
            "bridge_protocol": BRIDGE_PROTOCOL_VERSION,
            "bridge_implementation": "python_batch",
            "active_part": self._reference(part, "part", part, "Part") if part else None,
            "units": units,
        }

    def _list_objects(self, collection_name: str, kind: ObjectKind) -> dict[str, Any]:
        part = self._work_part()
        collection = getattr(part, collection_name)
        values = list(collection)
        return {
            "objects": [self._reference(value, kind, part, kind.title()) for value in values],
            "message": f"Found {len(values)} {kind}(s).",
        }

    def _create_part(self, path: str, units: str = "mm") -> dict[str, Any]:
        if units not in {"mm", "inch"}:
            raise NXToolError("NX_INVALID_ARGUMENT", "units must be 'mm' or 'inch'")
        destination = self.workspace.ensure_inside(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        builder = self.session.Parts.FileNew()
        try:
            builder.TemplateFileName = (
                "model-plain-1-mm-template.prt"
                if units == "mm"
                else "model-plain-1-inch-template.prt"
            )
            builder.Units = (
                self.nxopen.Part.Units.Millimeters
                if units == "mm"
                else self.nxopen.Part.Units.Inches
            )
            builder.NewFileName = str(destination)
            builder.DisplayPartOption = self.nxopen.DisplayPartOption.AllowAdditional
            part = builder.Commit() or self._work_part()
        finally:
            builder.Destroy()
        return {
            "part": self._reference(part, "part", part, destination.stem),
            "message": f"Created part: {self._name(part, destination.stem)}",
        }

    def _open_part(self, path: str) -> dict[str, Any]:
        source = self.workspace.ensure_inside(path)
        if not source.is_file():
            raise NXToolError("NX_FILE_NOT_FOUND", f"Part file does not exist: {source.name}")
        load_status = None
        try:
            part, load_status = self.session.Parts.OpenBaseDisplay(str(source))
        finally:
            if load_status is not None:
                load_status.Dispose()
        work_part = self._work_part(required=False)
        if work_part is not None:
            part = work_part
        return {
            "part": self._reference(part, "part", part, source.stem),
            "message": f"Opened part: {self._name(part, source.stem)}",
        }

    def _save_part(self) -> dict[str, Any]:
        part = self._work_part()
        path = getattr(part, "FullPath", "")
        if not isinstance(path, str) or not path or not Path(path).is_absolute():
            raise NXToolError("NX_INVALID_ARGUMENT", "The work part has no absolute save path")
        self.workspace.ensure_inside(path)
        save_status = None
        try:
            save_status = part.Save(
                self.nxopen.BasePart.SaveComponents.FalseValue,
                self.nxopen.BasePart.CloseAfterSave.FalseValue,
            )
            if save_status is not None and (
                save_status.NumberUnsavedParts or save_status.NumberUnsavedObjects
            ):
                raise NXToolError(
                    "NX_API_ERROR",
                    "The work part could not be fully saved; it remains open.",
                    nx_code=(
                        save_status.GetStatus(0)
                        if save_status.NumberUnsavedParts
                        else save_status.GetObjectStatus(0)
                    ),
                )
        finally:
            if save_status is not None:
                save_status.Dispose()
        self._undo_marks.clear()
        return {"message": f"Saved part: {self._name(part, 'Part')}"}

    def _close_part(self, save: bool = True) -> dict[str, Any]:
        part = self._work_part()
        part_name = self._name(part, "Part")
        part_id = self._part_id(part)
        if save:
            self._save_part()
        part.Close(
            self.nxopen.BasePart.CloseWholeTree.FalseValue,
            self.nxopen.BasePart.CloseModified.CloseModified,
            None,
        )
        self.objects.invalidate_part(part_id)
        self._unsafe_parts.discard(part_id)
        self._undo_marks.clear()
        return {"message": f"Closed part: {part_name}"}

    def _export_step(self, path: str) -> dict[str, Any]:
        part = self._work_part()
        destination = self.workspace.ensure_inside(path)
        validate_step_destination(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Translate into a temporary directory beside the destination and move the result
        # into place only once the translator wrote a non-empty file, so an earlier export
        # can never make a failed translation look successful. The file keeps its name
        # there: NX records that name in the STEP header.
        staging_directory = destination.parent / f".nx-mcp-{secrets.token_hex(4)}"
        staging = staging_directory / destination.name
        log = destination.with_suffix(".log")
        staging_directory.mkdir()
        try:
            self._translate_step(part, staging)
            if not staging.is_file() or staging.stat().st_size == 0:
                raise NXToolError(
                    "NX_OPERATION_FAILED",
                    f"The STEP translator wrote no output; see {log.name} in the workspace.",
                )
            staging.replace(destination)
        finally:
            # NX writes its translator log next to the output. Keep that log under the
            # destination's name, and never leave a partial export behind. Cleanup must
            # not mask the failure that brought us here.
            with suppress(OSError):
                staging_log = staging.with_suffix(".log")
                if staging_log.is_file():
                    staging_log.replace(log)
                rmtree(staging_directory, ignore_errors=True)
        return {
            "path": str(destination),
            "message": f"Exported STEP: {destination.name}",
        }

    def _translate_step(self, part: Any, destination: Path) -> None:
        builder = self.session.DexManager.CreateStepCreator()
        try:
            # NXOpen does not load the interactive STEP defaults (ugstep214.def): the
            # layer mask starts empty and every object type is off, so the file would
            # contain no geometry. A saved, unmodified part is translated from
            # InputFile, which also starts empty; a modified part still exports its
            # in-session model. Hold makes Commit wait for the translator.
            builder.InputFile = part.FullPath
            builder.LayerMask = "1-256"
            builder.ObjectTypes.Solids = True
            builder.ObjectTypes.Surfaces = True
            builder.ProcessHoldFlag = True
            builder.OutputFile = str(destination)
            builder.Commit()
        finally:
            builder.Destroy()

    def _create_sketch(self, plane: str = "XY", name: str | None = None) -> dict[str, Any]:
        normals = {"XY": (0.0, 0.0, 1.0), "XZ": (0.0, 1.0, 0.0), "YZ": (1.0, 0.0, 0.0)}
        if plane not in normals:
            raise NXToolError("NX_INVALID_ARGUMENT", "plane must be XY, XZ, or YZ")
        part = self._work_part()
        normal = self.nxopen.Vector3d(*normals[plane])
        placement_plane = part.Planes.CreatePlane(
            self.nxopen.Point3d(0.0, 0.0, 0.0),
            normal,
            self.nxopen.SmartObject.UpdateOption.WithinModeling,
        )
        builder = part.Sketches.CreateSketchInPlaceBuilder2(self.nxopen.Sketch.Null)
        try:
            builder.PlaneReference = placement_plane
            sketch = builder.Commit()
        finally:
            builder.Destroy()
        if name:
            sketch.SetName(name)
        sketch.Activate(self.nxopen.Sketch.ViewReorient.TrueValue)
        reference = self.objects.register(
            sketch,
            kind="sketch",
            name=self._name(sketch, name or "Sketch"),
            part_id=self._part_id(part),
        )
        return {
            "object": reference.model_dump(),
            "message": f"Created sketch: {reference.name}",
        }

    def _create_sketch_line(
        self,
        sketch: Any,
        part: Any,
        start: dict[str, Any],
        end: dict[str, Any],
    ) -> dict[str, Any]:
        origin, axes = sketch.Origin, sketch.Orientation.Element

        def model_point(point: dict[str, Any]) -> Any:
            x, y = float(point["x"]), float(point["y"])
            return self.nxopen.Point3d(
                origin.X + x * axes.Xx + y * axes.Yx,
                origin.Y + x * axes.Xy + y * axes.Yy,
                origin.Z + x * axes.Xz + y * axes.Yz,
            )

        curve = part.Curves.CreateLine(model_point(start), model_point(end))
        sketch.AddGeometry(curve, self.nxopen.Sketch.InferConstraintsOption.InferNoConstraints)
        return self._reference(curve, "curve", part, "Line")

    def _sketch_line(
        self,
        sketch_id: str,
        start: dict[str, Any],
        end: dict[str, Any],
    ) -> dict[str, Any]:
        part = self._work_part()
        sketch = self.objects.resolve(
            sketch_id,
            expected_kind="sketch",
            part_id=self._part_id(part),
        )
        reference = self._create_sketch_line(sketch, part, start, end)
        return {"object": reference, "message": f"Created line: {reference['name']}"}

    def _sketch_rectangle(
        self,
        sketch_id: str,
        corner1: dict[str, Any],
        corner2: dict[str, Any],
    ) -> dict[str, Any]:
        part = self._work_part()
        sketch = self.objects.resolve(
            sketch_id,
            expected_kind="sketch",
            part_id=self._part_id(part),
        )
        x1, y1 = float(corner1["x"]), float(corner1["y"])
        x2, y2 = float(corner2["x"]), float(corner2["y"])
        if x1 == x2 or y1 == y2:
            raise NXToolError("NX_INVALID_ARGUMENT", "Rectangle width and height must be non-zero")
        corners = [
            {"x": x1, "y": y1},
            {"x": x2, "y": y1},
            {"x": x2, "y": y2},
            {"x": x1, "y": y2},
        ]
        references = [
            self._create_sketch_line(sketch, part, corners[index], corners[(index + 1) % 4])
            for index in range(4)
        ]
        return {"objects": references, "message": "Created sketch rectangle"}

    def _finish_sketch(self, sketch_id: str) -> dict[str, Any]:
        part = self._work_part()
        sketch = self.objects.resolve(
            sketch_id,
            expected_kind="sketch",
            part_id=self._part_id(part),
        )
        sketch.Deactivate(
            self.nxopen.Sketch.ViewReorient.TrueValue,
            self.nxopen.Sketch.UpdateLevel.Model,
        )
        reference = self.objects.register(
            sketch,
            kind="sketch",
            name=self._name(sketch, "Sketch"),
            part_id=self._part_id(part),
        )
        return {"object": reference.model_dump(), "message": f"Finished sketch: {reference.name}"}

    def _extrude(self, sketch_id: str, distance: float, reverse: bool = False) -> dict[str, Any]:
        if distance <= 0:
            raise NXToolError("NX_INVALID_ARGUMENT", "distance must be greater than zero")
        part = self._work_part()
        sketch = self.objects.resolve(
            sketch_id,
            expected_kind="sketch",
            part_id=self._part_id(part),
        )
        bodies_before = list(part.Bodies)
        section = part.Sections.CreateSection()
        rule = part.ScRuleFactory.CreateRuleCurveFeature(
            [sketch.Feature],
            self.nxopen.DisplayableObject.Null,
            part.ScRuleFactory.CreateRuleOptions(),
        )
        section.AddToSection(
            [rule],
            self.nxopen.NXObject.Null,
            self.nxopen.NXObject.Null,
            self.nxopen.NXObject.Null,
            self.nxopen.Point3d(0.0, 0.0, 0.0),
            self.nxopen.Section.Mode.Create,
            False,
        )
        direction = part.Directions.CreateDirection(
            sketch,
            self.nxopen.Sense.Reverse if reverse else self.nxopen.Sense.Forward,
            self.nxopen.SmartObject.UpdateOption.WithinModeling,
        )
        builder = part.Features.CreateExtrudeBuilder(self.nxopen.Features.Feature.Null)
        try:
            builder.Section = section
            builder.Direction = direction
            builder.Limits.StartExtend.Value.RightHandSide = "0"
            builder.Limits.EndExtend.Value.RightHandSide = str(distance)
            builder.BooleanOperation.Type = (
                self.nxopen.GeometricUtilities.BooleanOperation.BooleanType.Create
            )
            builder.AllowSelfIntersectingSection(True)
            feature = builder.CommitFeature()
        finally:
            builder.Destroy()
        feature_bodies = list(feature.GetBodies()) if hasattr(feature, "GetBodies") else []
        if feature_bodies:
            body = feature_bodies[0]
        else:
            new_bodies = [body for body in part.Bodies if body not in bodies_before]
            if not new_bodies:
                raise NXToolError("NX_OPERATION_FAILED", "Extrude did not create a body")
            body = new_bodies[0]
        return {
            "feature": self._reference(feature, "feature", part, "Extrude"),
            "body": self._reference(body, "body", part, "Body"),
            "message": f"Extruded {self._name(sketch, 'Sketch')} by {distance}",
        }

    def _positive_length(self, value: Any, name: str) -> float:
        number = self._number(value)
        if number <= 0:
            raise NXToolError("NX_INVALID_ARGUMENT", f"{name} must be greater than zero")
        return number

    def _create_block(
        self,
        length: float,
        width: float,
        height: float,
        origin: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        part = self._work_part()
        length = self._positive_length(length, "length")
        width = self._positive_length(width, "width")
        height = self._positive_length(height, "height")
        point = origin if origin is not None else {"x": 0.0, "y": 0.0, "z": 0.0}
        if not isinstance(point, dict) or set(point) != {"x", "y", "z"}:
            raise NXToolError("NX_INVALID_ARGUMENT", "origin must contain x, y and z")
        corner = {axis: self._number(point[axis]) for axis in ("x", "y", "z")}
        bodies_before = list(part.Bodies)
        builder = part.Features.CreateBlockFeatureBuilder(self.nxopen.Features.Feature.Null)
        try:
            builder.Type = self.nxopen.Features.BlockFeatureBuilder.Types.OriginAndEdgeLengths
            builder.SetOrientation(
                self.nxopen.Vector3d(1.0, 0.0, 0.0),
                self.nxopen.Vector3d(0.0, 1.0, 0.0),
            )
            builder.SetOriginAndLengths(
                self.nxopen.Point3d(corner["x"], corner["y"], corner["z"]),
                str(length),
                str(width),
                str(height),
            )
            feature = builder.CommitFeature()
        finally:
            builder.Destroy()
        feature_bodies = list(feature.GetBodies()) if hasattr(feature, "GetBodies") else []
        if feature_bodies:
            body = feature_bodies[0]
        else:
            new_bodies = [item for item in part.Bodies if item not in bodies_before]
            if not new_bodies:
                raise NXToolError("NX_OPERATION_FAILED", "Block did not create a body")
            body = new_bodies[0]
        return {
            "feature": self._reference(feature, "feature", part, "Block"),
            "body": self._reference(body, "body", part, "Body"),
            "message": f"Created a block {length} x {width} x {height}",
        }

    _BOOLEAN_TYPES = {"unite": "Unite", "subtract": "Subtract", "intersect": "Intersect"}

    def _boolean(self, operation: str, target_id: str, tool_ids: list[str]) -> dict[str, Any]:
        part = self._work_part()
        if operation not in self._BOOLEAN_TYPES:
            raise NXToolError(
                "NX_INVALID_ARGUMENT", "operation must be unite, subtract or intersect"
            )
        if not isinstance(tool_ids, list) or not tool_ids:
            raise NXToolError("NX_INVALID_ARGUMENT", "tool_ids must contain at least one body id")
        if any(not isinstance(value, str) or not value for value in tool_ids):
            raise NXToolError("NX_INVALID_ARGUMENT", "tool_ids must contain non-empty strings")
        if target_id in tool_ids:
            raise NXToolError("NX_INVALID_ARGUMENT", "target_id cannot also be a tool id")
        part_id = self._part_id(part)
        target = self.objects.resolve(target_id, expected_kind="body", part_id=part_id)
        tools = [
            self.objects.resolve(value, expected_kind="body", part_id=part_id)
            for value in tool_ids
        ]
        target_tag = getattr(target, "Tag", None)
        if target_tag is not None and any(
            getattr(tool, "Tag", None) == target_tag for tool in tools
        ):
            raise NXToolError("NX_INVALID_ARGUMENT", "target_id cannot also be a tool id")
        builder = part.Features.CreateBooleanBuilder(None)
        try:
            builder.Operation = getattr(
                self.nxopen.Features.FeatureBooleanType, self._BOOLEAN_TYPES[operation]
            )
            builder.Target = target
            builder.Tools.Add(tools)
            feature = builder.CommitFeature()
        finally:
            builder.Destroy()
        feature_bodies = list(feature.GetBodies()) if hasattr(feature, "GetBodies") else []
        if not feature_bodies:
            raise NXToolError("NX_OPERATION_FAILED", "Boolean did not produce a body")
        bodies = [self._reference(body, "body", part, "Body") for body in feature_bodies]
        return {
            "feature": self._reference(feature, "feature", part, "Boolean"),
            "bodies": bodies,
            "message": f"{operation.capitalize()} committed ({len(bodies)} body/bodies)",
        }

    def _measure_body(self, body_id: str | None = None) -> dict[str, Any]:
        part = self._work_part()
        body = self._resolve_body(body_id, part)
        facet_body, up_to_date = None, False
        try:
            facet_body, up_to_date = body.GetFacetedBody()
        except Exception:
            facet_body = None
        bbox = self._bounding_box(body)
        return {
            "body": self._reference(body, "body", part, "Body"),
            "is_solid": bool(body.IsSolidBody),
            "is_sheet": bool(body.IsSheetBody),
            "is_convergent": bool(body.IsConvergentBody),
            "face_count": len(list(body.GetFaces())) if not body.IsConvergentBody else 1,
            "facet_count": int(body.GetNumberOfFacets()),
            "vertex_count": int(body.GetNumberOfVertices()),
            "volume": float(facet_body.Volume) if facet_body is not None else 0.0,
            "surface_area": float(facet_body.SurfaceArea) if facet_body is not None else 0.0,
            "bounding_box": bbox,
            "message": f"Measured body: {self._name(body, 'Body')}",
        }

    def _resolve_body(self, body_id: str | None, part: Any) -> Any:
        part_id = self._part_id(part)
        if body_id:
            return self.objects.resolve(body_id, expected_kind="body", part_id=part_id)
        bodies = list(part.Bodies)
        if not bodies:
            raise NXToolError("NX_NO_BODIES", "The work part contains no bodies.")
        if len(bodies) > 1:
            raise NXToolError(
                "NX_AMBIGUOUS_BODY",
                "The work part contains more than one body; pass body_id.",
            )
        return bodies[0]

    def _part_units(self, part: Any) -> str:
        units = getattr(part, "PartUnits", None)
        if units == self.nxopen.BasePart.Units.Millimeters:
            return "mm"
        if units == self.nxopen.BasePart.Units.Inches:
            return "inch"
        raise NXToolError("NX_UNSUPPORTED_UNITS", "Unrecognized work part units")

    # NX measures mass properties in millimetres and the reference NX2406
    # acceptance converts to the work part units. Requesting millimetres and
    # scaling here keeps inch parts correct without relying on the display part.
    _MASS_PROP_UNITS = (
        "SquareMilliMeter", "CubicMilliMeter", "Kilogram", "MilliMeter", "Newton",
    )
    _MM_PER_UNIT = {"mm": 1.0, "inch": 25.4}
    _LENGTH_UNIT_NAMES = {"mm": "MilliMeter", "inch": "Inch"}

    def _absolute_bounds(self, body: Any) -> tuple[dict[str, float], dict[str, float]]:
        """Exact UF geometry bounds in the work part's absolute Cartesian frame."""
        import NXOpen.UF

        uf_session = NXOpen.UF.UFSession.GetUFSession()
        values = list(uf_session.ModlGeneral.AskBoundingBox(body.Tag))
        if len(values) < 6:
            raise NXToolError("NX_API_ERROR", "NX returned an incomplete bounding box")
        minimum = {"x": float(values[0]), "y": float(values[1]), "z": float(values[2])}
        maximum = {"x": float(values[3]), "y": float(values[4]), "z": float(values[5])}
        for point in (minimum, maximum):
            if not all(math.isfinite(value) for value in point.values()):
                raise NXToolError("NX_API_ERROR", "NX returned a non-finite bounding box")
        return minimum, maximum

    def _get_bounding_box(self, body_id: str) -> dict[str, Any]:
        part = self._work_part()
        body = self.objects.resolve(body_id, expected_kind="body", part_id=self._part_id(part))
        minimum, maximum = self._absolute_bounds(body)
        return {
            "body": self._reference(body, "body", part, "Body"),
            "coordinate_system": "work_part_absolute",
            "units": self._part_units(part),
            # UF AskBoundingBox is axis-aligned in the absolute frame but
            # conservative for curved bodies; it does not claim a tight box.
            "exact": False,
            "bounding_box": {
                "minimum": minimum,
                "maximum": maximum,
                "dimensions": {
                    axis: maximum[axis] - minimum[axis] for axis in ("x", "y", "z")
                },
            },
            "message": f"Bounding box of {self._name(body, 'Body')}",
        }

    def _measure_volume(self, body_id: str) -> dict[str, Any]:
        part = self._work_part()
        body = self.objects.resolve(body_id, expected_kind="body", part_id=self._part_id(part))
        if not bool(body.IsSolidBody):
            raise NXToolError(
                "NX_NOT_SOLID",
                "Volume measurement requires a solid body.",
                suggestion="Measure a solid body, or convert this sheet with nx_make_solid first.",
                details={"is_sheet": bool(body.IsSheetBody)},
            )
        try:
            unit_collection = part.UnitCollection
            found = [unit_collection.FindObject(name) for name in self._MASS_PROP_UNITS]
            props = part.MeasureManager.NewMassProperties(found, 0.999, [body])
        except NXToolError:
            raise
        except Exception as error:
            raise NXToolError(
                "NX_API_ERROR",
                "NX could not compute the body mass properties.",
                nx_code=getattr(error, "ErrorCode", None),
            ) from error
        units = self._part_units(part)
        try:
            # The units array names the measurement system, but MeasureBodies
            # reports in its InformationUnit: part units by default. Request
            # millimetres explicitly, then scale to the work part units.
            measure_bodies = getattr(self.nxopen, "MeasureBodies", None)
            analysis = getattr(measure_bodies, "AnalysisUnit", None)
            if analysis is not None:
                props.InformationUnit = analysis.KilogramMillimeter
            volume = float(props.Volume) / self._MM_PER_UNIT[units] ** 3
        except Exception as error:
            raise NXToolError(
                "NX_API_ERROR",
                "NX returned invalid body mass properties.",
                nx_code=getattr(error, "ErrorCode", None),
            ) from error
        finally:
            with suppress(Exception):
                props.Dispose()
        if not math.isfinite(volume) or volume < 0:
            raise NXToolError("NX_API_ERROR", "NX returned an invalid body volume")
        return {
            "body": self._reference(body, "body", part, "Body"),
            "volume": volume,
            "units": f"{units}^3",
            "exact": True,
            "message": f"Volume of {self._name(body, 'Body')}",
        }

    def _measure_distance(self, body_id_a: str, body_id_b: str) -> dict[str, Any]:
        part = self._work_part()
        part_id = self._part_id(part)
        first = self.objects.resolve(body_id_a, expected_kind="body", part_id=part_id)
        second = self.objects.resolve(body_id_b, expected_kind="body", part_id=part_id)
        units = self._part_units(part)
        first_tag, second_tag = getattr(first, "Tag", None), getattr(second, "Tag", None)
        if first is second or (
            first_tag is not None and second_tag is not None and first_tag == second_tag
        ):
            distance = 0.0
        else:
            try:
                unit = part.UnitCollection.FindObject(
                    self._LENGTH_UNIT_NAMES[units]
                )
                measurement = part.MeasureManager.NewDistance(
                    unit, self.nxopen.MeasureManager.MeasureType.Minimum, first, second
                )
                distance = float(measurement.Value)
            except NXToolError:
                raise
            except Exception as error:
                raise NXToolError(
                    "NX_API_ERROR",
                    "NX could not measure the distance between the bodies.",
                    nx_code=getattr(error, "ErrorCode", None),
                ) from error
            if not math.isfinite(distance) or distance < 0:
                raise NXToolError("NX_API_ERROR", "NX returned an invalid body distance")
            with suppress(Exception):
                measurement.Dispose()
        return {
            "body_a": self._reference(first, "body", part, "Body"),
            "body_b": self._reference(second, "body", part, "Body"),
            "distance": distance,
            "units": units,
            "message": f"Distance between {self._name(first, 'Body')} and "
            f"{self._name(second, 'Body')}",
        }

    def _bounding_box(self, body: Any) -> dict[str, Any]:
        minimum, maximum = self._absolute_bounds(body)
        return {
            "minimum": minimum,
            "maximum": maximum,
            "size": {
                axis: round(maximum[axis] - minimum[axis], 6) for axis in ("x", "y", "z")
            },
        }

    def _make_solid(self, body_id: str | None = None) -> dict[str, Any]:
        part = self._work_part()
        body = self._resolve_body(body_id, part)
        if not body.IsConvergentBody and not body.IsSheetBody:
            raise NXToolError(
                "NX_INVALID_ARGUMENT",
                "Make Solid needs a convergent or sheet body.",
            )
        builder = part.Features.DesignFeatureCollection.CreateMakesolidBuilder(None)
        try:
            collector = builder.SheetBodies
            rule = part.ScRuleFactory.CreateRuleBodyDumb([body], True)
            collector.ReplaceRules([rule], False)
            feature = builder.CommitFeature()
        finally:
            builder.Destroy()
        bodies = list(feature.GetBodies()) if feature is not None else []
        return {
            "feature": self._reference(feature, "feature", part, "MakeSolid"),
            "bodies": [self._reference(item, "body", part, "Body") for item in bodies],
            "message": f"Converted {self._name(body, 'Body')} to a solid body",
        }

    def _export_stl(self, path: str, body_id: str | None = None) -> dict[str, Any]:
        part = self._work_part()
        body = self._resolve_body(body_id, part)
        destination = self.workspace.ensure_inside(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        creator = self.session.DexManager.CreateStlCreator()
        try:
            creator.OutputFile = str(destination)
            creator.OutputType = self.nxopen.STLCreator.OutputTypeEnum.Binary
            creator.ExportSelectionBlock.Clear()
            creator.ExportSelectionBlock.Add([body])
            creator.ProcessHoldFlag = True
            creator.Commit()
        finally:
            creator.Destroy()
        if not destination.is_file() or destination.stat().st_size == 0:
            raise NXToolError(
                "NX_OPERATION_FAILED", f"The STL writer wrote no output to {destination.name}."
            )
        return {"path": str(destination), "message": f"Exported STL: {destination.name}"}

    def _undo(self) -> dict[str, Any]:
        if not self._undo_marks:
            raise NXToolError("NX_UNDO_UNAVAILABLE", "No NX MCP operation is available to undo")
        part = self._work_part()
        self.session.UndoToMark(self._undo_marks[-1], None)
        self._undo_marks.pop()
        self.objects.invalidate_part(self._part_id(part))
        return {"message": "Undo successful"}

    def _fit_view(self) -> dict[str, Any]:
        part = self._work_part()
        part.ModelingViews.WorkView.Fit()
        return {"message": "View fitted"}


@dataclass
class BridgeRuntime:
    server: BridgeServer
    dispatcher: MainThreadDispatcher
    descriptor: BridgeDescriptor
    descriptor_path: Path

    def stop(self) -> None:
        self.dispatcher.stop()
        self.server.stop()
        try:
            # Serialize the token check and the delete against a replacing startup,
            # so a bridge shutting down cannot remove its successor's descriptor.
            with descriptor_startup_lock(self.descriptor_path):
                current = BridgeDescriptor.read(self.descriptor_path)
                if current.token == self.descriptor.token:
                    self.descriptor_path.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass


_runtime: BridgeRuntime | None = None


def _detect_nx_version(session: Any) -> str:
    try:
        value = session.GetEnvironmentVariableValue("UGII_VERSION")
        if value:
            return str(value)
    except Exception:
        pass
    return "NX build unknown"


def start_bridge(
    workspace_root: str | Path,
    *,
    descriptor_path: str | Path | None = None,
    allow_unverified_threading: bool = False,
) -> BridgeDescriptor:
    """Start the Python feasibility bridge from inside NX.

    NXOpen threading must be validated on the target build before this gate is
    enabled for a pilot. If it fails, the agreed fallback is a minimal C# bridge.
    """
    global _runtime
    if _runtime is not None:
        return _runtime.descriptor
    if (
        not allow_unverified_threading
        and os.environ.get("NX_MCP_ALLOW_UNVERIFIED_PYTHON_BRIDGE") != "1"
    ):
        raise RuntimeError(
            "Python bridge execution has not been verified on this NX build. "
            "Set NX_MCP_ALLOW_UNVERIFIED_PYTHON_BRIDGE=1 only for the real-NX feasibility test."
        )

    import NXOpen

    destination = Path(descriptor_path) if descriptor_path else default_descriptor_path()
    # One NX process at a time may check the descriptor, bind a port and publish.
    with descriptor_startup_lock(destination):
        refuse_live_descriptor(destination)
        session = NXOpen.Session.GetSession()
        executor = NXOpenExecutor(
            session,
            NXOpen,
            _detect_nx_version(session),
            Workspace(workspace_root),
            enable_experimental=os.environ.get("NX_MCP_ENABLE_EXPERIMENTAL") == "1",
            enable_journal=os.environ.get("NX_MCP_ENABLE_JOURNAL") == "1",
        )
        token = secrets.token_hex(32)
        dispatcher = MainThreadDispatcher(executor.execute)
        server = BridgeServer(dispatcher.call, token=token)
        try:
            server.start()
            descriptor = BridgeDescriptor.create(
                server.port,
                executor.nx_version,
                token=token,
            )
            descriptor.write(destination)
        except Exception:
            # Attempt every cleanup without hiding the startup failure.
            with suppress(Exception):
                dispatcher.stop()
            with suppress(Exception):
                server.stop()
            raise
        _runtime = BridgeRuntime(server, dispatcher, descriptor, destination)
    return descriptor


def pump_bridge(timeout: float = 0.1) -> int:
    """Run pending bridge calls on the NX journal's main thread."""
    if _runtime is None:
        return 0
    return _runtime.dispatcher.drain(timeout=timeout)


def stop_bridge() -> None:
    global _runtime
    if _runtime is not None:
        _runtime.stop()
        _runtime = None
