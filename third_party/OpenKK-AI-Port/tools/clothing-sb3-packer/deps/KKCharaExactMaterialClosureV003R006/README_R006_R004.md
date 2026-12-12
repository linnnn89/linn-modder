# ExactMaterial V003 R006R004

R006R004 fixes one fail-closed Cull-authority defect in the versioned R006R003
route.  The unchanged R004 source audit accepted a two-sided material only when
every serialized Shader pass referenced the job's declared Cull property.  It
therefore rejected a stronger, unambiguous Shader closure whose every pass was
serialized as fixed `Cull Off`.

The new R007 audit plugin accepts exactly one of two complete modes:

1. every relevant pass references the declared material property and that
   property exists with value `0`; or
2. every relevant pass has no property reference and a fixed serialized Cull
   value of `0`.

Property-driven/fixed-pass mixtures, missing Cull state, unknown property
references, fixed non-Off values, and nonzero expected Cull remain failures.
Source and target are audited independently.  Material and texture
fingerprints, shader-closure copying/deduplication, renderer bindings, cleanup,
and fresh-reopen gates remain unchanged.

The real Hair qualification preserves the project job and replays it into a
fresh tool-owned output.  Its eleven source and target materials pass the new
all-fixed-pass mode with three of three passes fixed Off and exact fingerprints.
The run then stops at the next independent boundary: the unchanged project job
declares no target-audit diagnostics while the bundle emits one PathID 6 opaque
MonoBehaviour diagnostic.  R006R004 does not classify that diagnostic, does not
write a terminal ExactMaterial result, and does not make the partial regression
output reusable.

Entry:

```powershell
python apply_material_appearance_closure_v003_r006_r004.py <job.json>
```

The release remains non-production.  P5, packaging, deployment, project jobs,
models, source artifacts, and prior releases are outside this change.
