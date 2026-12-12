# Runtime skin binding / P3 null-weight repair

## Explicit runtime weight-edit workflow (KKLive Maker 0.15.0 r002)

When the user explicitly requests editing/test weights in the running game and writing them directly back to the original unity3d/zipmod, use `<OPENKK_ROOT>/docs/KKLIVE_WEIGHT_EDITING.md`. The reusable clients are `src/kkchara/weight_control.py`, `weight_bundle.py`, `weight_deploy.py`, and `weight_verify.py`. This user-selected workflow does not require a Blender/P3 writeback or nearest-vertex transfer. It creates a separate weight-only derivative; retain the P3 source without claiming its weights were updated or a new P3 pose gate passed.

The workflow operates on a cloned rest Mesh, supports internal/occluded vertex selection, guards card/renderer/session/revision, and exports only changed weights. The writer requires the original vertex/index order, rest bindposes and weights, plus serialized SMR `m_Bones` palette identity. Imported `m_BoneNameHashes` alone is not runtime bone-name evidence. It refuses nonmatching, compressed or unsupported layouts. Fresh-open preserves geometry, UVs, blendshapes, bindings and all unrelated serialized objects. Export and restore before background zipmod reload; then use actual runtime weight readback. Registry updated counts do not prove new live Mesh weights or clipping acceptance.

Current qualification evidence: `<WORK_DIR>/kklive-weights-v001/qualified-r003`, `zipmod-qualification-r003`, and `lifecycle-r002`. The normal/half garment weight review remains a separate visual task. The older P3 repair route below still applies when the user selected source-side P3 repair rather than this explicit runtime derivative workflow.

Read for runtime-only stretching/drooping, missing bone binding, or builder revisions; skip for ordinary parameter-only/material-only runs.

Authority supplement: `docs/clothing-p0-p5/极速构建器_运行时空骨权重检查与P3受限修复_V001.md`.

Fast builder checks all positively weighted auxiliary paths at candidate recipe time, not only newly weighted paths. Native identity requires exact pinned path evidence, not `cf_` prefixes. Legacy `NOT_CHECKED` is not PASS; local self-contained routes remain distinct.

Captured rest-matrix authority is not proof that the game's clothing bone-assignment dictionary contains that bone. For a runtime-proven unavailable captured branch, declare `candidateAuthority.runtimeUnavailableNativeBranches`: each entry has an exact root-relative `rootPath` and `witnesses` containing SHA-pinned KKLive `capture` and P4 `skinReport`. The R034 gate checks same-frame identity, vertex/palette counts, populated palette names, and positive null influences before removing that branch from native **binding** coverage. Its original native matrices remain authoritative. Supply the explicit P5 implant mapping to the recorded, valid native parent; missing mapping must fail. Never delete weights to hide a missing intended implant. This is evidence-specific, not a bone-name blacklist or a global body-plugin assumption.

When a normal garment contains an attachment omitted in half state, P3.5 V002 accepts explicit `normalOnlyObjects` with `TOPOLOGY_CHANGED` and `EXPLICIT_INDEPENDENT_HALF`. Those names must belong only to normal; remaining object names/order and half palette containment are still checked. This does not create a placeholder mesh or copy normal weights over authored half weights.

For the current CLI, resume a partial build with the same explicit `--slots` selection, for example `--slots top bot gloves --resume <successful-iteration-result.json>`. Omitting `--slots` defaults to all template outputs and can incorrectly request source entries absent from a deliberately partial P3.5 receipt. Keep the original profile pin; deployment resume reuses the completed package instead of rebuilding it.

Configure `profile.postSkinAudit` for readonly KKLive checking after reload and before ME. Use `KKCharaP3ToZipmodFastPipelineV001/run_runtime_skin_audit_v001.py --profile ... --output ...` to inspect an already loaded model without rebuild/deployment. Exact current Renderer/Mesh IDs guard each same-frame capture; validate positive null/outside-character/invalid-index influences independently of CPU skinning/BlendShape support. Binding PASS is not pose/visual/package-identity proof. Material-only runs do not trigger the check automatically.

When runtime evidence proves specific P3 groups invalid and removal is appropriate, use `KKCharaP3NullWeightRepairV001/repair_null_weights_v001.py` with explicit pinned job/evidence. Preserve existing valid per-vertex recipients and original sources. New derivative + fresh verify ends at `HANDOFF_REQUIRED`, requiring P3 review/new P3.5; never silently repair in P4/P5. Missing intended auxiliary binding requires correct implant policy instead of weight deletion. Do not hardcode Ema bone names.

Case distinctions: pants positive-null skin weights are not automatically a DynamicBone failure; body contains same-name bone does not prove garment binding; socks can contain multiple models and their later invisibility was material-related; shoes corrected after restart do not prove a Blender source-transform defect.
