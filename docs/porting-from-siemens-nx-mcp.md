# Porting tools from siemens-nx-mcp

Updated: 2026-12-19. This is a working guide for the local reference
implementation at `D:\tools\siemens-nx-mcp` (remote
`skyf0l/siemens-nx-mcp`, 269 tools in 12 domains). It is a sibling project,
not a fork of UGMCP: its `core/` kernel, `kit/` helpers and tool catalogue
cannot be copied wholesale. What ports well is the NXOpen call sequence and
the build/verify lessons its acceptance runs recorded.

## How the reference is organised

| Part | What it is |
| --- | --- |
| `core/` | NX-free kernel: tool catalogue, validation, transaction, errors, references |
| `kit/` | Shared NX know-how: `builders.py`, `measure.py`, `expr.py`, `select.py`, `readback.py`, ... |
| `domains/<domain>/` | One `@tool` function per public tool (modeling, sketch, assembly, drawing, inspection, sheet_metal, freeform, ...) |
| `acceptance/` | JSON scenarios with numeric `expect` checks plus `evidence/<version>/` results |
| `host/`, `sidecar/` | The NX-side host and the MCP sidecar |

## Mapping to UGMCP

| Reference | UGMCP equivalent |
| --- | --- |
| `domains/<domain>/X.py` function + `tx` | `NXOpenExecutor._handlers["nx_..."]` in `src/nx_mcp/nx_bridge.py` |
| `core/types` annotations | Pydantic models in `src/nx_mcp/contracts.py` + `Field` validation in `certified.py` |
| `@tool` registration | `mcp.tool(...)` functions and `CERTIFIED_TOOL_NAMES` in `certified.py` |
| `host` bridge | `nx_bridge.py` (Python batch) and `nx_gui_bridge/NxMcpGuiBridge.cs` (C#, mirrored) |
| `tx.warn`, `errors.fail` | `NXToolError(code, message, suggestion=..., nx_code=..., details=...)` |
| acceptance JSON `expect` | `tests/test_real_nx_*.py` with `_call` and numeric assertions |

## Ported in this increment: block and boolean

Adapted from `domains/modeling/primitives.py` (block branch) and
`domains/modeling/bodies.py` + `common.boolean_feature` (boolean):

| UGMCP tool | Input | Result | Reference source |
| --- | --- | --- | --- |
| `nx_create_block` | `length`, `width`, `height`, optional `origin {x,y,z}` | `feature`, `body` | `primitives.py`: `CreateBlockFeatureBuilder`, `Types.OriginAndEdgeLengths`, `SetOrientation`, `SetOriginAndLengths` |
| `nx_boolean` | `operation` (`unite`/`subtract`/`intersect`), `target_id`, `tool_ids` | `feature`, `bodies` | `bodies.py` / `common.py`: `CreateBooleanBuilder`, `Operation`, `Target`, `Tools.Add`, `CommitFeature` |

Both are model mutations: UGMCP creates a visible undo mark and rolls back on
failure because they are listed in `_MODEL_MUTATIONS` and C# `Mutations`.
`nx_boolean` is marked `destructiveHint` (tools are consumed).

Validation before the builder: positive finite sizes, origin exactly `x/y/z`,
known operation, non-empty tool ids, target not also a tool, and opaque body
ids resolved through the object registry (wrong-kind/stale/cross-part ids fail
before NX is called).

## Recipe for the next port

1. Read the reference module and its `acceptance/<domain>/<name>.json`; note the
   NXOpen calls and the numeric expectations.
2. Translate the call sequence into a handler in `nx_bridge.py` with plain JSON
   parameters. Use `self._number`, `self.objects.resolve(..., expected_kind="body",
   part_id=...)`, `_reference(...)` and `NXToolError`. Copy the call sequence,
   not the reference module (`tx`, `kit`, `catalogue` do not exist here).
3. Add a pydantic result model in `contracts.py` and export it in `__all__`.
4. Add an `mcp.tool` function in `certified.py` with `Field` constraints and add
   the name to `CERTIFIED_TOOL_NAMES`.
5. Mirror the command in the C# bridge: `Add("name", Handler, ...required,
   Opt(...))` with the **same parameter names/defaults**, a handler returning the
   same keys, and add the name to `Mutations` if it mutates the model.
6. For mutations add the command to `_MODEL_MUTATIONS`. The undo mark and
   rollback are automatic then; raising after a partial commit triggers rollback.
7. Update tests: `tests/test_bridge_parity.py` checks commands/parameters and
   mutations automatically; add fake-NX cases (e.g. `tests/test_modeling_tools.py`),
   update the hint sets in `tests/test_certified_server.py`, and add a real-NX
   numeric test (e.g. `tests/test_real_nx_modeling.py`).
8. Build the C# bridge against the target NX release and run the real-NX test on
   a started bridge. Finish with the README tool table and CHANGELOG.

## API notes verified on NX2312 and NX 2312 assemblies

- Python exposes the boolean enum as `NXOpen.Features.FeatureBooleanType`
  (`Unite`/`Subtract`/`Intersect`); in C# the same enum is
  `NXOpen.Features.Feature.BooleanType`.
- C# `Features.CreateBlockFeatureBuilder` takes `null` (there is no
  `Feature.Null` in the .NET assembly); pass `null` like the existing
  `CreateExtrudeBuilder`. Python uses `Features.Feature.Null`.
- `BooleanBuilder.Tools` is marked deprecated in NX2312 but still works;
  `Tools.Add(Body[])` resolves to `SelectDisplayableObjectList.Add`.
  `Builder.Target` is a `Body`; `CommitFeature()` returns a `Feature` whose
  `GetBodies()` lists the result bodies.
- Block builder calls: `Type = Types.OriginAndEdgeLengths`, then
  `SetOrientation(Vector3d(1,0,0), Vector3d(0,1,0))`, then
  `SetOriginAndLengths(Point3d, str, str, str)`. Always `Destroy()` the builder
  in `finally`.
- NX2312 boolean results: subtract 5x5x5 from a 20x10x5 block gave 875; unite
  two overlapping blocks gave one 1000 body; intersect gave 125. These are the
  numeric assertions in `tests/test_real_nx_modeling.py`.
- `Body.GetMassProperties()` does not exist on NX2312; use
  `MeasureManager.NewMassProperties` and set `InformationUnit` explicitly (see
  `docs/inspection-contract.md` and `docs/real-nx-validation.md`).

## Candidate next ports (ranked by value / effort)

| Reference module | Suggested UGMCP tool | Notes |
| --- | --- | --- |
| `domains/modeling/features.py` (revolve) | `nx_revolve` | needs a sketch axis selection |
| `domains/modeling/holes.py` | `nx_create_hole` | large module: face point, depth, counterbore; port the simple case first |
| `domains/modeling/face_blend.py` | `nx_face_blend` | face-set selection via object ids; keep refinement simple |
| `domains/modeling/patterns.py` | `nx_pattern_linear` | linear/circular patterns |
| `domains/modeling/tree.py`, `expr.py` | `nx_set_expression` | parameter-driven modeling |
| `domains/inspection/health.py` | `nx_check_model` | read-only, low risk |
| `domains/assembly/*` | component placement | many prerequisites; port later |

Start with one shape per increment so both bridges, the parity check and the
real-NX numeric test stay small enough to review.
