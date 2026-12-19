"""Local tests for the ported block primitive and boolean tools."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from nx_mcp.contracts import NXToolError
from nx_mcp.nx_bridge import NXOpenExecutor
from nx_mcp.workspace import Workspace
from tests.test_nx_executor import FAKE_NXOPEN, FakeSession

pytestmark = [pytest.mark.integration, pytest.mark.fake_nx]

NXOPEN = SimpleNamespace(
    **{
        **vars(FAKE_NXOPEN),
        "Features": SimpleNamespace(
            Feature=SimpleNamespace(Null=None),
            BlockFeatureBuilder=SimpleNamespace(
                Types=SimpleNamespace(OriginAndEdgeLengths="origin-and-edge-lengths")
            ),
            FeatureBooleanType=SimpleNamespace(
                Unite="Unite", Subtract="Subtract", Intersect="Intersect"
            ),
        ),
    }
)


class FakeBody:
    def __init__(self, tag: int, name: str):
        self.Tag = tag
        self.Name = name
        self.IsSolidBody = True
        self.IsSheetBody = False
        self.IsConvergentBody = False


class FakeBlockBuilder:
    def __init__(self, part):
        self.part = part
        self.Type = None
        self.destroyed = False
        self.orientation = None
        self.origin_args = None

    def SetOrientation(self, x, y):
        self.orientation = (x, y)

    def SetOriginAndLengths(self, origin, length, width, height):
        self.origin_args = (origin, length, width, height)

    def CommitFeature(self):
        tag = 700 + len(self.part.Bodies.values)
        body = FakeBody(tag, f"BLOCK({len(self.part.Bodies.values) + 1})")
        feature = SimpleNamespace(Tag=tag + 1, Name="BLOCK(1)", GetBodies=lambda: [body])
        self.part.Bodies.values.append(body)
        self.part.Features.values.append(feature)
        return feature

    def Destroy(self):
        self.destroyed = True


class FakeToolList:
    def __init__(self):
        self.added = None

    def Add(self, tools):
        self.added = list(tools)


class FakeBooleanBuilder:
    def __init__(self, part):
        self.part = part
        self.Operation = None
        self.Target = None
        self.Tools = FakeToolList()
        self.destroyed = False

    def CommitFeature(self):
        bodies = [self.Target] if self.Target is not None else []
        feature = SimpleNamespace(Tag=999, Name="BOOLEAN(1)", GetBodies=lambda: bodies)
        self.part.Features.values.append(feature)
        return feature

    def Destroy(self):
        self.destroyed = True


def make_executor(tmp_path):
    session = FakeSession()
    part = session.Parts.Work
    part.Bodies.values = []
    part.last_block_builder = None
    part.last_boolean_builder = None

    def create_block_builder(_null):
        part.last_block_builder = FakeBlockBuilder(part)
        return part.last_block_builder

    def create_boolean_builder(_null):
        part.last_boolean_builder = FakeBooleanBuilder(part)
        return part.last_boolean_builder

    part.Features.CreateBlockFeatureBuilder = create_block_builder
    part.Features.CreateBooleanBuilder = create_boolean_builder
    executor = NXOpenExecutor(session, NXOPEN, "NX fake", Workspace(tmp_path))
    return executor, session, part


def test_create_block_uses_size_and_origin(tmp_path):
    executor, session, part = make_executor(tmp_path)

    result = executor.execute(
        "nx_create_block",
        {"length": 20, "width": 10, "height": 5, "origin": {"x": 1, "y": 2, "z": 3}},
    )

    builder = part.last_block_builder
    assert builder.destroyed is True
    assert builder.Type == "origin-and-edge-lengths"
    assert builder.orientation == ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    origin, length, width, height = builder.origin_args
    assert tuple(origin) == (1.0, 2.0, 3.0)
    assert (length, width, height) == ("20.0", "10.0", "5.0")
    assert result["feature"]["kind"] == "feature"
    assert result["body"]["kind"] == "body"
    assert len(part.Bodies.values) == 1
    assert "NX MCP: nx_create_block" in session.marks.values()


def test_create_block_defaults_origin_to_zero(tmp_path):
    executor, _, part = make_executor(tmp_path)
    executor.execute("nx_create_block", {"length": 1, "width": 1, "height": 1})
    origin, *_ = part.last_block_builder.origin_args
    assert tuple(origin) == (0.0, 0.0, 0.0)


@pytest.mark.parametrize(
    "params",
    [
        {"length": 0, "width": 1, "height": 1},
        {"length": 1, "width": -1, "height": 1},
        {"length": 1, "width": 1, "height": float("nan")},
        {"length": 1, "width": 1, "height": 1, "origin": {"x": 0, "y": 0}},
    ],
)
def test_create_block_validates_inputs(tmp_path, params):
    executor, _, part = make_executor(tmp_path)
    with pytest.raises(NXToolError) as caught:
        executor.execute("nx_create_block", params)
    assert caught.value.code == "NX_INVALID_ARGUMENT"
    assert part.last_block_builder is None


def test_boolean_unite_uses_target_and_tools(tmp_path):
    executor, session, part = make_executor(tmp_path)
    first = executor.execute("nx_create_block", {"length": 20, "width": 10, "height": 5})
    second = executor.execute("nx_create_block", {"length": 5, "width": 5, "height": 5})
    target_id = first["body"]["id"]
    tool_id = second["body"]["id"]

    result = executor.execute(
        "nx_boolean",
        {"operation": "subtract", "target_id": target_id, "tool_ids": [tool_id]},
    )

    builder = part.last_boolean_builder
    assert builder.destroyed is True
    assert builder.Operation == "Subtract"
    assert builder.Target is part.Bodies.values[0]
    assert builder.Tools.added == [part.Bodies.values[1]]
    assert result["feature"]["kind"] == "feature"
    assert result["bodies"][0]["id"] == target_id
    assert "NX MCP: nx_boolean" in session.marks.values()


def test_boolean_rejects_target_also_used_as_tool(tmp_path):
    executor, _, _ = make_executor(tmp_path)
    block = executor.execute("nx_create_block", {"length": 1, "width": 1, "height": 1})
    body_id = block["body"]["id"]
    with pytest.raises(NXToolError) as caught:
        executor.execute(
            "nx_boolean",
            {"operation": "unite", "target_id": body_id, "tool_ids": [body_id]},
        )
    assert caught.value.code == "NX_INVALID_ARGUMENT"


@pytest.mark.parametrize(
    "params, code",
    [
        ({"operation": "unite", "target_id": "obj_x", "tool_ids": []}, "NX_INVALID_ARGUMENT"),
        ({"operation": "fuse", "target_id": "obj_x", "tool_ids": ["obj_y"]}, "NX_INVALID_ARGUMENT"),
        ({"operation": "unite", "target_id": "obj_x", "tool_ids": ["obj_y"]}, "NX_OBJECT_NOT_FOUND"),
        ({"operation": "unite", "target_id": "", "tool_ids": ["obj_y"]}, "NX_INVALID_ARGUMENT"),
    ],
)
def test_boolean_validates_before_nx(tmp_path, params, code):
    executor, _, part = make_executor(tmp_path)
    with pytest.raises(NXToolError) as caught:
        executor.execute("nx_boolean", params)
    assert caught.value.code == code
    assert part.last_boolean_builder is None


def test_boolean_rejects_wrong_kind_id(tmp_path):
    executor, _, part = make_executor(tmp_path)
    block = executor.execute("nx_create_block", {"length": 1, "width": 1, "height": 1})
    sketch = executor.execute("nx_list_sketches", {})["objects"][0]["id"]
    with pytest.raises(NXToolError) as caught:
        executor.execute(
            "nx_boolean",
            {"operation": "unite", "target_id": block["body"]["id"], "tool_ids": [sketch]},
        )
    assert caught.value.code == "NX_OBJECT_TYPE_MISMATCH"
