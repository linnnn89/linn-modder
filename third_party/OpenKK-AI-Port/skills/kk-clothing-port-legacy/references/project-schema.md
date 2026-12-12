# Project Manifest Contract

## Core manifest

The canonical manifest schema remains `kkchara.model-port-project.v1`.

Required top-level fields:

- `projectId`: lower-case dotted/dashed identity;
- `character` and `projectRoot`;
- `sourceThreads`: task IDs containing approval and history;
- `toolchainLock`: project-relative or absolute path;
- `lanes`: `source`, `head`, `clothing`, `rendering`, and `integration`;
- `legacyCompatibilityLinks`: old-to-canonical paths that must still resolve.

Each lane requires `status`, `evidenceState`, `dependsOn`, and `artifacts`. Head and clothing declare the same `parallelGroup`. An accepted lane may depend only on accepted lanes.

Each artifact declares `role`, `path`, `kind` (`file`, `directory`, or `any`), optional `required`, and an SHA-256 for frozen files. Use a directory only for a collection with its own internal manifest.

## Clothing P0-P5 extension

New projects created by this skill add `lanes.clothing.workflow` without changing the core schema:

```json
{
  "schema": "kkchara.clothing-p0-p5-workflow.v1",
  "authorityRoute": "UNDECIDED",
  "executionMode": "STRICT_PRODUCTION",
  "rapidRuntimeIteration": {
    "builderStableDeclaredByUser": false,
    "acceptedOrchestrator": null
  },
  "stageDocumentMap": {
    "path": "<OPENKK_ROOT>/backup/工艺文档_20260923/moved/skills/build-koikatu-model-port-pipeline/assets/stage-document-map.v22.json",
    "sha256": "SHA256"
  },
  "stages": {
    "P0": {"status": "pending", "acceptedEvidenceRoles": []},
    "P1": {"status": "pending", "acceptedEvidenceRoles": []},
    "P2": {"status": "pending", "acceptedEvidenceRoles": []},
    "P3": {"status": "pending", "acceptedEvidenceRoles": []},
    "P4.1": {"status": "pending", "acceptedEvidenceRoles": []},
    "P4.2": {"status": "pending", "acceptedEvidenceRoles": []},
    "P5": {"status": "pending", "acceptedEvidenceRoles": []}
  }
}
```

`authorityRoute` must be `UNDECIDED`, `OPTIMAL_BODY_EXCLUSIVE`, or `STANDARD_KK_BODY`. It must no longer be `UNDECIDED` when P0 is accepted.

`executionMode` remains a legacy acceptance-status field (`STRICT_PRODUCTION` or `RAPID_RUNTIME_ITERATION`); it is not the work policy. The work policy is `TOOL_RELEASE_QUALIFICATION` only when a general builder/route/schema/manifest changes, and `PARAMETER_ONLY_PROJECT_EXECUTION` for every ordinary project slice after accepted P3/P3.5. In the latter, the dialogue supplies supported inputs, selects a dependency slice, and invokes the fixed controller; repeated manual geometry/normal/UV/weight/bindpose/fresh-import/release-hash audits, temporary wrappers/builders, tool edits, guessed PathIDs/Parent values, and dialogue-authored PASS verdicts are forbidden. Rapid additionally requires `builderStableDeclaredByUser=true` and an `acceptedOrchestrator` pin. A candidate release with `productionAuthority=false` is a one-time real-project tool-integration qualification boundary, not a reason to repeat the same investigation per outfit.

The orchestrator remains responsible for construction-required checks: its released identity, immutable accepted input receipt, exactly one P3.5 output `0.01`, declared mapping resolution, fail-if-exists output isolation, process success, required serialized-reference closure, and the terminal stage marker. It reuses existing accepted evidence rather than recomputing P3 geometry, normals, weights, bindposes, or release qualification. Content-addressed cache slices invalidate only along affected dependencies and never contain failed, partial, or manually modified output. A rapid run may record only `RAPID_RUNTIME_CANDIDATE_NOT_ACCEPTED`; the unchanged final user-selected candidate receives the requested `STRICT_PRODUCTION` runtime/user acceptance. Neither mode may scale, Apply Scale to, resave, or overwrite the frozen source model.

Record `RAPID_P35_CANDIDATE_READY_FOR_P4_NOT_ACCEPTED` or `RAPID_RUNTIME_CANDIDATE_NOT_ACCEPTED` in the versioned rapid artifact/verdict receipt. They are not allowed values of `workflow.stages.*.status`, do not satisfy `acceptedEvidenceRoles`, and do not advance a lane's `evidenceState` to an accepted state.

New manifests pin `skills/kk-clothing-port-legacy/assets/stage-document-map.current.json`. V022 requires P0 V005: existing KKLive native optimal-body solve plus ABMX residual only. The user removed the post-ABMX experiments and their V020/V021 routes. P0 retains native + ABMX solve/send/recapture for new optimal-body computation, with the unchanged v18 JSON format. It inherits V018 routes P1 V006, P3 V007 and heel V003 with early heel triggers, pose-apply/native handoff, actual ABMX baseline calibration and cold-start/card/config/lifecycle evidence. The existing review and other stage requirements are retained. Full MMD playback is supplementary unless explicitly required. Legacy manifests/maps remain immutable historical evidence; archived weight documents can be located through the document-root backup manifest. New work uses a new manifest before claiming the revised P3 authority; never rewrite old receipts or fabricate MMD acceptance. This document change does not modify runtime builder schemas or stage terminals.

Dependencies are fixed:

```text
P0 -> P1 -> P2 -> P3 -> P3.5 deployment-FBX evidence -> P4.1 -> P4.2 -> P5
```

P3.5 is a mandatory evidence boundary inside the P3-to-P4 dependency edge, not a new workflow-status key in schema v1. Before `P4.1` can become `in_progress`, the clothing artifact list must contain the exact-hash project job, exported FBX payloads, applicable runtime-parent/material-semantic authority files, per-slot `PASS_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V004` verdicts, and batch `PASS_P3_TO_P4_DEPLOYMENT_FBX_BATCH_V004` verdict produced by the READY `KKCharaP3FbxExporterV004` production entry.

An accepted stage lists one or more `acceptedEvidenceRoles`. Each role must exist in `lanes.clothing.artifacts`, and frozen file artifacts require SHA-256. A stage record does not replace the artifact record; it joins evidence roles to the stage gate.

The current core library ignores unknown extension fields for backward compatibility. Use the skill wrapper with `--require-clothing-p0-p5` to enforce this extension:

```powershell
python scripts/audit_project.py <project.json> --require-clothing-p0-p5
```

Legacy projects may remain core-valid, but must add and audit the extension before claiming reproducible P0-P5 clothing acceptance.

## Rendering extension

An accepted rendering lane additionally records:

```json
{
  "acceptance": {
    "authority": "user-or-runtime-gate",
    "visual": "accepted"
  },
  "persistence": {
    "mode": "card-serialization-or-one-click-restore",
    "cardSerialization": "proven-or-not-claimed"
  }
}
```

## Audit schedule

Run `kkchara model-port-audit <project.json>` or the skill wrapper only:

- after project initialization or authority migration;
- after an authority/tool-manifest change or when the pinned receipt is absent/invalid;
- before the one requested final strict acceptance, handoff, or release integration.

Do not repeat the full audit at every task entry, parameter change, package iteration, or unchanged-tool strict/rapid loop. Both execution modes reuse the pinned accepted P3/P3.5 and released-orchestrator receipts; the builder performs only construction-required input/mapping/process/output/serialized-reference assertions. Run `scripts/audit_stage_documents.py` only when the local tutorial/document set may have changed, during migration, or before the final strict acceptance.

Current P1/P3 reviews use the one-time source T-pose layer file plus editable optimal-body clothing normal/color pairs; head, hair, head ornaments and earrings are excluded from the clothing pair. See `P1_P3_三份可编辑验收文件与分色校验补充_V001.md`.
