# ExactMaterial V003 R006R003

This versioned compatibility adapter fixes one bounded defect in the supported
R006R002 path.  When several copied materials in one source group share one
shader closure, R004 creates the marker shader for the first material before
the stage's `SaveUnity3d`.  Its PathID is therefore legitimately zero until the
save.  R004 then mistakes the second material's reuse of that same in-memory
marker for a failed fresh reopen.

R006R003 loads the unchanged R004 plugin plus the versioned R006R002
batch-dedup patch DLL built from the R006 namespace source.  The
patch accepts a zero PathID only when the exact Shader object was created in the
current method invocation and remains a member of the current target Cabinet.
A marker that existed before the call must still have a nonzero PathID.  The
unchanged R004 marker finalizer runs only after the intervening save/fresh reopen
and still requires every referenced marker shader to be committed and local.

The project job, model, weights, P3 handoff, V014 receipt, source appearance
bundle, R006R002 runner, R004 plugin, schema, and old outputs are not modified.
The real Hair qualification proves 11 materials deduplicate to one shader and
that the unchanged finalizer reopens it with PathID 124.  That same run then
correctly stops at a separate source-profile Cull-authority mismatch; R006R003
does not weaken or bypass that gate.

Entry:

```powershell
python apply_material_appearance_closure_v003_r006_r003.py <job.json>
```

The release remains non-production.  P5, packaging, and deployment are outside
this adapter.
