"""Local contract tests for the read-only inspection tools.

These tests use a fake NXOpen seam; they validate dispatch, units, exactness
flags, opaque-ID rules and error codes. They are not real-NX acceptance.
"""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace

import pytest

from nx_mcp.contracts import NXToolError
from nx_mcp.nx_bridge import NXOpenExecutor
from nx_mcp.workspace import Workspace
from tests.test_nx_executor import FAKE_NXOPEN, FakePart, FakeSession

pytestmark = [pytest.mark.integration, pytest.mark.fake_nx]

BOXES: dict[int, tuple[float, ...]] = {}


class _ModlGeneral:
    @staticmethod
    def AskBoundingBox(tag: int) -> tuple[float, ...]:
        return BOXES[tag]


class _UFSession:
    ModlGeneral = _ModlGeneral

    @staticmethod
    def GetUFSession():
        return _UFSession


UF_MODULE = types.ModuleType("NXOpen.UF")
UF_MODULE.UFSession = _UFSession

NXOPEN = SimpleNamespace(
    **vars(FAKE_NXOPEN),
    MeasureManager=SimpleNamespace(
        MeasureType=SimpleNamespace(Minimum="minimum")
    ),
)

@pytest.fixture(autouse=True)
def fake_uf(monkeypatch):
    nxopen = types.ModuleType("NXOpen")
    nxopen.UF = UF_MODULE
    monkeypatch.setitem(sys.modules, "NXOpen", nxopen)
    monkeypatch.setitem(sys.modules, "NXOpen.UF", UF_MODULE)
    BOXES.clear()
    yield


def make_body(
    tag: int,
    name: str,
    bounds: tuple[float, ...] = (0.0, 0.0, 0.0, 20.0, 10.0, 12.5),
    volume: float = 2500.0,
    *,
    solid: bool = True,
    sheet: bool = False,
    mass_properties_error: Exception | None = None,
):
    body = SimpleNamespace(
        Tag=tag,
        Name=name,
        IsSolidBody=solid,
        IsSheetBody=sheet,
        IsConvergentBody=False,
    )
    BOXES[tag] = bounds

    def get_mass_properties():
        if mass_properties_error is not None:
            raise mass_properties_error
        return SimpleNamespace(Volume=volume)

    body.GetMassProperties = get_mass_properties
    body.GetFaces = lambda: []
    body.GetNumberOfFacets = lambda: 0
    body.GetNumberOfVertices = lambda: 0
    body.GetFacetedBody = lambda: (None, False)
    return body


class FakeMeasureManager:
    def __init__(self, value: float, volume_mm3: float = 2500.0):
        self.value = value
        self.volume_mm3 = volume_mm3
        self.calls: list[tuple] = []

    def NewDistance(self, unit, measure_type, first, second):
        self.calls.append((unit, measure_type, first, second))
        return SimpleNamespace(Value=self.value, Dispose=lambda: None)

    def NewMassProperties(self, units, accuracy, bodies):
        self.mass_calls = (units, accuracy, bodies)
        return SimpleNamespace(Volume=self.volume_mm3, Dispose=lambda: None)


class FakeUnitCollection:
    def FindObject(self, name):
        return name

def make_executor(tmp_path, *, units: str = "mm", distance: float = 7.5):
    session = FakeSession()
    part = session.Parts.Work
    part.PartUnits = {"mm": "base-mm", "inch": "base-inch"}.get(units, units)
    part.Bodies.values = [make_body(201, "BODY(1)"), make_body(202, "BODY(2)")]
    part.MeasureManager = FakeMeasureManager(distance)
    part.UnitCollection = FakeUnitCollection()
    executor = NXOpenExecutor(session, NXOPEN, "NX fake", Workspace(tmp_path))
    listed = executor.execute("nx_list_bodies", {})
    return executor, session, part, [item["id"] for item in listed["objects"]]


def test_bounding_box_is_absolute_frame_conservative_box(tmp_path):
    executor, session, part, ids = make_executor(tmp_path)
    view = SimpleNamespace(Name="rotated-WCS")
    part.ModelingViews.WorkView = view

    result = executor.execute("nx_get_bounding_box", {"body_id": ids[0]})

    assert result["coordinate_system"] == "work_part_absolute"
    assert result["units"] == "mm"
    assert result["exact"] is False
    assert result["bounding_box"] == {
        "minimum": {"x": 0.0, "y": 0.0, "z": 0.0},
        "maximum": {"x": 20.0, "y": 10.0, "z": 12.5},
        "dimensions": {"x": 20.0, "y": 10.0, "z": 12.5},
    }
    assert result["body"]["kind"] == "body"
    assert session.marks == {}


def test_bounding_box_reports_native_inch_units(tmp_path):
    executor, _, _, ids = make_executor(tmp_path, units="inch")
    assert executor.execute("nx_get_bounding_box", {"body_id": ids[0]})["units"] == "inch"


def test_bounding_box_rejects_unrecognized_units(tmp_path):
    executor, _, _, ids = make_executor(tmp_path, units="furlongs")
    with pytest.raises(NXToolError) as caught:
        executor.execute("nx_get_bounding_box", {"body_id": ids[0]})
    assert caught.value.code == "NX_UNSUPPORTED_UNITS"


def test_volume_uses_exact_mass_properties(tmp_path):
    executor, session, _, ids = make_executor(tmp_path)

    result = executor.execute("nx_measure_volume", {"body_id": ids[0]})

    assert result["volume"] == 2500.0
    assert result["units"] == "mm^3"
    assert result["exact"] is True
    assert result["body"]["id"] == ids[0]
    assert session.marks == {}


def test_volume_in_inch_part_uses_cubic_inch_units(tmp_path):
    executor, _, _, ids = make_executor(tmp_path, units="inch")
    result = executor.execute("nx_measure_volume", {"body_id": ids[0]})
    assert result["units"] == "inch^3"


def test_volume_rejects_sheet_body(tmp_path):
    executor, _, part, ids = make_executor(tmp_path)
    body = part.Bodies.values[0]
    body.IsSolidBody = False
    body.IsSheetBody = True

    with pytest.raises(NXToolError) as caught:
        executor.execute("nx_measure_volume", {"body_id": ids[0]})

    assert caught.value.code == "NX_NOT_SOLID"
    assert caught.value.details == {"is_sheet": True}
    assert caught.value.suggestion


def test_volume_preserves_native_error_code(tmp_path):
    class NativeError(Exception):
        ErrorCode = 12345

    executor, _, part, ids = make_executor(tmp_path)
    def fail(*args, **kwargs):
        raise NativeError("boom")

    part.MeasureManager.NewMassProperties = fail

    with pytest.raises(NXToolError) as caught:
        executor.execute("nx_measure_volume", {"body_id": ids[0]})

    assert caught.value.code == "NX_API_ERROR"
    assert caught.value.nx_code == 12345


def test_distance_uses_native_units_and_returns_measurement(tmp_path):
    executor, _, part, ids = make_executor(tmp_path, distance=7.5)

    result = executor.execute(
        "nx_measure_distance", {"body_id_a": ids[0], "body_id_b": ids[1]}
    )

    assert result["distance"] == 7.5
    assert result["units"] == "mm"
    assert result["body_a"]["id"] == ids[0]
    assert result["body_b"]["id"] == ids[1]
    unit, measure_type, first, second = part.MeasureManager.calls[0]
    assert unit == "MilliMeter"
    assert measure_type == "minimum"
    assert first is part.Bodies.values[0]
    assert second is part.Bodies.values[1]


def test_self_distance_is_zero_without_calling_nx(tmp_path):
    executor, _, part, ids = make_executor(tmp_path)

    result = executor.execute(
        "nx_measure_distance", {"body_id_a": ids[0], "body_id_b": ids[0]}
    )

    assert result["distance"] == 0.0
    assert part.MeasureManager.calls == []


def test_invalid_ids_are_rejected_before_measurement(tmp_path):
    executor, _, part, ids = make_executor(tmp_path)

    for params, code in (
        ({"body_id": "obj_unknown"}, "NX_OBJECT_NOT_FOUND"),
        ({"body_id": ""}, "NX_INVALID_ARGUMENT"),
    ):
        with pytest.raises(NXToolError) as caught:
            executor.execute("nx_get_bounding_box", params)
        assert caught.value.code == code

    sketch_ids = executor.execute("nx_list_sketches", {})["objects"]
    with pytest.raises(NXToolError) as caught:
        executor.execute("nx_measure_volume", {"body_id": sketch_ids[0]["id"]})
    assert caught.value.code == "NX_OBJECT_TYPE_MISMATCH"

    with pytest.raises(NXToolError) as caught:
        executor.execute(
            "nx_measure_distance", {"body_id_a": ids[0], "body_id_b": "obj_unknown"}
        )
    assert caught.value.code == "NX_OBJECT_NOT_FOUND"

    with pytest.raises(NXToolError) as caught:
        executor.execute("nx_measure_distance", {"body_id_a": ids[0]})
    assert caught.value.code == "NX_INVALID_ARGUMENT"
    assert part.MeasureManager.calls == []


def test_ids_from_a_closed_part_require_a_work_part(tmp_path):
    executor, session, _, ids = make_executor(tmp_path)
    executor.execute("nx_close_part", {"save": False})

    with pytest.raises(NXToolError) as caught:
        executor.execute("nx_measure_volume", {"body_id": ids[0]})
    assert caught.value.code == "NX_NO_WORK_PART"


def test_ids_from_another_part_are_stale(tmp_path):
    executor, session, _, ids = make_executor(tmp_path)
    session.Parts._set_active(FakePart("other_part", 99))

    with pytest.raises(NXToolError) as caught:
        executor.execute("nx_get_bounding_box", {"body_id": ids[0]})
    assert caught.value.code == "NX_OBJECT_STALE"


def test_measurements_stay_readable_during_rollback_recovery(tmp_path):
    executor, session, _, ids = make_executor(tmp_path)
    part_id = executor._part_id(session.Parts.Work)
    executor._unsafe_parts.add(part_id)

    assert executor.execute("nx_get_bounding_box", {"body_id": ids[0]})["exact"] is False
    assert executor.execute("nx_measure_volume", {"body_id": ids[0]})["volume"] == 2500.0
    assert (
        executor.execute(
            "nx_measure_distance", {"body_id_a": ids[0], "body_id_b": ids[1]}
        )["distance"]
        == 7.5
    )
    with pytest.raises(NXToolError) as caught:
        executor.execute("nx_extrude", {"sketch_id": "unused", "distance": 1.0})
    assert caught.value.code == "NX_ROLLBACK_FAILED"


def test_no_work_part_is_explicit(tmp_path):
    session = FakeSession()
    session.Parts.Work = None
    executor = NXOpenExecutor(session, NXOPEN, "NX fake", Workspace(tmp_path))

    with pytest.raises(NXToolError) as caught:
        executor.execute("nx_get_bounding_box", {"body_id": "obj_any"})
    assert caught.value.code == "NX_NO_WORK_PART"
