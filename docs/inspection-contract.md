# M2 inspection contract

Updated: 2026-12-18 (Asia/Shanghai).
Tracking: [Roadmap #10, M2](https://github.com/3IMiner/UGMCP/issues/10).

The status/units section and the three measurement tools below are implemented
in both bridges and on the certified MCP surface. Real-NX numeric acceptance
for a clean release candidate is still pending; see [real-NX validation]
(real-nx-validation.md) and [M2 status](m2-status.md).

## Status and units (implemented)

`nx_status` adds `units: "mm" | "inch" | null`. Read the active work part's
`BasePart.PartUnits` on every call. Unit display preferences, the display part
and a previous `nx_create_part` request do not determine this value.

- No work part: `active_part: null`, `units: null`.
- Older protocol-v1 bridge without the field: the sidecar returns `units: null`.
  A caller must confirm units before interpreting dimensions on an existing part.
- Unknown native unit: fail with `NX_UNSUPPORTED_UNITS`; never guess.
- NXOpen failures retain `NX_API_ERROR` and the native `nx_code` when available.

Sketch coordinates and extrusion distances already use these native length
units. This change reports them without converting existing inputs or changing
protocol v1. Count bodies, features and sketches through the existing list
tools; status does not introduce separate cached counts.

## Measurement units and coordinates (accepted)

Every result returns native part units explicitly: lengths as `mm` or `inch`,
volumes as `mm^3` or `inch^3`. Numeric values must be finite and non-negative;
errors never carry placeholder measurements.

Bounding-box coordinates use the work part's absolute Cartesian frame, named
`work_part_absolute`, independent of the current WCS or view orientation.
Distance is the scalar minimum separation between two bodies in that part.
Inspection is read-only: no temporary persistent geometry, undo mark or WCS
change. Both bridges implement the same input and output contracts.

## Certified inspection tools

| Tool | Input | Result | NX API |
| :--- | :--- | :--- | :--- |
| `nx_get_bounding_box` | required `body_id` | `body`, `coordinate_system`, `units`, `exact`, `bounding_box` with `minimum`, `maximum`, `dimensions` | UF `ModlGeneral.AskBoundingBox` in both bridges |
| `nx_measure_volume` | required `body_id` | `body`, `volume`, cubic `units`, `exact` | `MeasureManager.NewMassProperties(mm units, accuracy, [body])`, scaled from mm3 to part units |
| `nx_measure_distance` | required `body_id_a`, `body_id_b` | `body_a`, `body_b`, `distance`, length `units` | `MeasureManager.NewDistance(part unit, MeasureType.Minimum, first, second)` |

Use opaque IDs returned by `nx_list_bodies` or `nx_extrude`. Names, native tags,
part/feature IDs and inferred selections are not accepted. Both distance bodies
must belong to the current work part; the registry rejects unknown, stale,
wrong-kind and cross-part IDs before any NXOpen measurement. Measuring one body
against itself yields zero without calling NX.

Sheet bodies may have a bounding box and distance, but volume requires a solid.
`exact` describes the API, not arithmetic without floating point error. The UF
box is axis-aligned in the absolute frame and independent of the WCS, but
conservative for curved bodies, so `nx_get_bounding_box.exact` is `false`.
`AskBoundingBoxExact` is tight but aligned to the work CSYS; using it would
break the absolute-frame guarantee. Mass properties and distance are geometry
measurements, so volume reports `exact: true`. Neither bridge silently falls
back to a facet approximation: an unavailable API reports `NX_API_ERROR` with
the native `nx_code`. Mass properties are requested in millimetres and scaled
to the work part units (inch parts divide by 25.4^3), so the result does not
depend on the displayed part.

## Errors

Reads reuse `NX_NO_WORK_PART`, `NX_OBJECT_NOT_FOUND`, `NX_OBJECT_STALE`,
`NX_OBJECT_TYPE_MISMATCH`, `NX_INVALID_ARGUMENT`, `NX_UNSUPPORTED_UNITS` and
`NX_API_ERROR`. `NX_NOT_SOLID` is returned when volume is requested on a sheet
or convergent body. Native failures retain `nx_code`. Reads stay available
during `NX_ROLLBACK_FAILED` recovery.

## Numeric acceptance

Create a metric `20 x 10` XY rectangle, extrude `12.5`, then verify through MCP:
one solid body; minimum `(0, 0, 0)`, maximum/dimensions `(20, 10, 12.5)`;
volume `2500 mm^3`. Negative extrusion direction must move the z minimum to
`-12.5`. Repeat with equivalent inch geometry and scaled bounds, then save,
close and reopen before checking the same results again.

Canonical-test bounds are `1e-6 mm` absolute tolerance per bounding-box
coordinate and `1e-3 mm^3` absolute tolerance for volume. These are test bounds
for this fixture, not universal NX accuracy guarantees. The gated real-NX tests
in `tests/test_real_nx_measurement.py` implement these checks and passed on
NX2312 (2312.3001) on 2026-12-19, including metric and inch save/reopen and
negative extrusion. STEP B-rep metrology remains an independent CI check on
exported fixtures; mesh bounds alone never prove volume.

## Release gate

These tools are certified defaults, but promotion to a release requires local
MCP/bridge tests, both-bridge parity and real-NX numeric acceptance on the
supported builds at the same clean candidate revision. Until that evidence
exists, `0.2.0.dev0` remains a development preview.
