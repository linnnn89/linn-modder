# Pipeline SOP

## Dependency graph

```text
source accepted
  +-> head lane -----------------------+
  +-> clothing P0->P1->P2->P3->P4->P5 +-> rendering -> package/deploy/card -> final integration
```

Head and clothing may advance in parallel after source acceptance. Clothing stages are sequential. Rendering is scoped to one frozen structural/material handoff. Final integration depends on every required accepted lane.

## Mandatory boundaries

- Source, tutorials, donors, accepted baselines, cards, and installed assets are immutable inputs.
- General P4/P5/package builders, schemas, plugins, and deployment scripts are also immutable during an ordinary project run. Only an explicit user request to modify a general builder authorizes source changes. A project-run failure does not authorize a fallback builder, wrapper, or one-off plugin.
- Clothing body authority is selected once at P0:
  - use `OPTIMAL_BODY_EXCLUSIVE` only with a complete same-export KKLive/PMX-equivalent geometry, skeleton, matrix, and weight authority;
  - otherwise use `STANDARD_KK_BODY` from P1 onward;
  - never combine OptimalBody geometry with another body export’s weights/bind matrices or switch authority later. The same optimal-body P0 snapshot’s original `bindPose` and current reference matrices are complementary data, not competing body authorities.
- A Headmod is a complete expression/runtime ABI, not a static mesh.
- Clothing uses semantic geometry and weight routing; loose or rigid parts do not receive a global Shrinkwrap or diffuse body weights.
- P2 is rig-only; P3 owns weights; P3.5 uses the production R005 entry of `KKCharaP3FbxExporterV004` and the V006 document while preserving the V004 handoff ABI, or the separate-output finalizer for already complete real R005 evidence; P4.1 uses clothing V010 R002 or accessory V014 R005 atomic `build --job`, then class-profile and ExactMaterial R006R002; P4 Completion R005 proves atomic sidecar plus immutable child before joining exact structure/material output to either a runtime-test candidate or an externally reviewed strict receipt; P4.2 owns Cha lifecycle arrays; bridge V003 translates that exact completed SB3 payload to a Unity prefab without repairing appearance; P5 V005 owns current-garment Implant, optional Dynamic components, and post-component exact-appearance restoration.
- The frozen P3 source is never scaled or resaved. Existing centimetre-source P3.5 routes use copied-mesh matrix correction and one FBX-output `0.01` conversion. The separate metre `ao_hair/121` technical candidate entry `KKCharaP35AccessoryCandidateV001` uses its declared metre/native-head placement contract; see `accessory-fbx-and-sb3-gates.md`. Source scaling, undeclared world-origin rotation, and later 100/0.01/±90-degree compensation remain failures.
- Accessories use renderer-specific positive-weight/parent/terminal bone closure. Ordinary `N_move` accessories may be skinned with self-contained local chains; a shared full character armature does not force `ACCESSORY_CLOTHES`.
- V014 exception: ordinary and hair `LOCAL_ROOT` accessories use P3 R006 axis-neutral staging and P4 Accessory R006. The imported renderer host must be identity and SB3 may not suppress `non-Identity transformation`. Do not reuse a pre-R006 ordinary-accessory FBX or add a second ±90-degree/runtime-parent compensation. Clothing and `ACCESSORY_CLOTHES` stay on their existing routes.
- V014 exception: ordinary and hair `LOCAL_ROOT` accessories use P3 R006 axis-neutral staging and P4 Accessory R006. The imported renderer host must be identity and SB3 may not suppress `non-Identity transformation`. Do not reuse a pre-R006 ordinary-accessory FBX or add a second ±90-degree/runtime-parent compensation. Clothing and `ACCESSORY_CLOTHES` stay on their existing routes.
- P4 must distinguish serialized Animator/Avatar evidence from `OpenVirtualAnimator`. Never remove Animator unconditionally; when the user requires SB3-visible bones, a real-Animator review candidate is mandatory.
- Donors provide serialized hierarchy, component fields, lifecycle, and shader schema. They do not provide the current character's bones, names, renderer payload, weights, bindposes, dynamics, PathIDs, or appearance.
- Every FBX produces a complete source-material handoff. Unity/SB3 must preserve its semantic fingerprint.
- P3 follows the weight V006 document, including pre-weight heel working-rest application and explicit native handoff: semantic-layer diagnosis, targeted native-rig stress poses, bilateral 60/75/90-degree bends with front/back/left/right views, contact/body regression, fresh-open evidence and user acceptance. MMD/VMD is optional supplementary coverage unless explicitly requested. P4 requires both machine audit and per-renderer SB3 quick inspection.
- Material tuning is single-variable, accepted-step based, and reproducible. Record replay and card serialization separately.
- Package, deployment, card binding, Sideloader resolution, runtime provenance, and visual acceptance are separate states.
- Final integration pins package hashes, GUID/list IDs, bundle/asset identities, card binding, runtime objects, and all visual/pose/reload matrices.
- PASS is fail-closed and conjunctive. Exit `0`, a `PASS_` log token, a created file, or an SB3 preview never suffices alone. Any fatal or unclassified warning, missing fresh-reopen assertion, count/PPtr mismatch, or donor contamination produces `FAILED_<STAGE>` and closes every downstream stage.

## Tool qualification and project execution boundary

- Qualify a general builder once when its version, algorithm, route, slot semantic, or schema changes. Unit, negative, real-bundle, fresh-open, SB3, clean-game, and release-hash work belongs to that release qualification, never to every outfit using the unchanged release.
- After P3/P3.5 acceptance, an ordinary execution dialogue only fills supported model/FBX, slot/state, material/texture, runtime-parent or Implant, DynamicBone, Maker-list, package, and deployment parameters and calls the released orchestrator. It does not manually repeat geometry, normal, UV, weight, bindpose, fresh-import, or release-hash audits and does not create a temporary builder/wrapper.
- The program may still fail closed on facts needed to construct a valid payload: required inputs, resolvable declared mappings, one output-scale boundary, output isolation, process success, required serialized references, and the terminal stage marker. These are internal build assertions, not a second P3 or release qualification.
- `STRICT_PRODUCTION` and `RAPID_RUNTIME_ITERATION` describe acceptance status. Both use the same parameter-only executor behavior after the route is released; strict additionally receives the one requested final clean-game/user acceptance, while rapid remains a versioned runtime candidate.
- If a module is still `productionAuthority=false`, the next run is a one-time tool-integration qualification. Fix and version that generic module once. Do not force every later outfit to repeat the same investigation.
- Cache keys are content-addressed and dependency-sliced. Failed, partial, or manually edited outputs are never cached or resumed. A changed P3 payload invalidates its dependent runtime slices but not unrelated tool qualification.
- No mode permits scaling, Apply Scale, resaving, or overwriting the frozen source model. P3.5 owns the source-unit boundary: `0.01` on existing centimetre routes; the explicitly qualified metre accessory candidate must not receive that conversion again.

## Clothing stage evidence

| Stage | Owned change | Minimum acceptance evidence | Must remain false |
|---|---|---|---|
| P0 | body authority route | card/capture/PMX-equivalent manifest, full matrices, weights, palette/bindpose, fresh-open hashes | package, deploy |
| P1 | geometry/static fit | versioned fresh-open Blend, three views, semantic-part checks, static contact/clearance | rig/weight/runtime accepted |
| P2 | skeleton ownership | bone plan, kept/removed/ref closure, zero donor contamination, pose propagation, fresh-open | runtime components |
| P3 | semantic weights; explicitly authorized geometry repairs in separate derivatives | per-vertex gates, extreme multi-view/body-contact regression, source lineage for state mapping, fresh-open/user acceptance, immutable canonical source | deployment FBX, Unity/runtime accepted |
| P3.5 | deployment FBX | exact-hash R005 entry using the backward-compatible V004 job/handoff contract, new output root, one `0.01` boundary, route-correct clothing/accessory closure, separate source-placement/Maker-parent plus desired-rest and semantic-material authorities where applicable, normal-only state rig plus full-path half-off palette mapping, per-slot and batch V004 verdicts; if complete real R005 evidence already exists and only its envelope is absent, use `KKCharaP3ExistingEvidenceFinalizerV001` with a fresh disjoint authority root and no Blender/FBX work; V003-only evidence reruns R005 | P4/runtime accepted |
| P4.1 | tutorial template and renderer payload | complete same-category Object Tree clone; V010 `DEFAULT_REUSE` or `EXPLICIT_INDEPENDENT` closed structure authority, or route-correct V014 accessory structure; current rig/mesh, semantic source map, texture/material/submesh closure, normals/tangents, native Maker-anchor inverse plus per-Renderer desired-rest closure where applicable, actual Animator/Avatar policy audit | P4 accepted, production |
| P4.2 | lifecycle/serialization and exact appearance | current Renderer Cha arrays, local MonoScript/PPtr closure, exhaustive material-class texture/color policy, ExactMaterial R006R002 shader/TexEnv/ST/float/color/queue/material-slot closure, V010 file-backed structure receipt, atomic adapter sidecar, immutable child receipt, and Completion R005; runtime-test completion is candidate-only, while strict completion requires the external user SB3 receipt | package accepted, deploy |
| P5 | current auxiliary runtime and restored appearance | one Implant per independent clothing root; ordinary/hair accessories use `SELF_CONTAINED_NO_IMPLANTS` with optional N_move-local DynamicBone plans (no implants does not prohibit dynamics); fixed component→ExactMaterial→post-audit sequence, frozen-P4 equality, clean-session lifecycle, and P5 V005 terminal interpreted with Completion R005 context | release/production without separate gates |

Neither `READY_KKLIVE_P4_V3_CLOSED_STRUCTURE_AUTHORITY_V010` nor `READY_KKLIVE_P4_V4_CLOSED_STRUCTURE_AUTHORITY_V010` is P4 acceptance by itself. Completion R005 may join one of them with ExactMaterial R006R002 as `READY_FOR_BRIDGE_RUNTIME_TEST_CANDIDATE_NOT_P4_ACCEPTED` only after proving the current atomic adapter sidecar and immutable child receipt; that runtime candidate may continue through bridge V003, P5 V005, and a Zipmod test candidate while remaining `p4Accepted=false`. Strict completion requires the external user-review receipt and emits `PASS_P41_P42_EXACT_APPEARANCE_READY_FOR_BRIDGE_OR_P5_NOT_PACKAGED_NOT_DEPLOYED`. The V015 R002 overlay is `<OPENKK_ROOT>/tools\KKCharaP4P5ExecutionOverlayV015\release-manifest-v002.json`, SHA-256 `E82FFBB0273D61FADCB70B185B513070DB240682C0CAA1E6301D85D830BC6B69`; its unified controller entry is `run_p4_p5_zipmod_controller_v005.py`, manifest SHA-256 `BD728986C438C44F24D699D0FCBBC48649C59195D1A66E6D8F5A018367064349`. Controller resume reruns adapter `audit-existing` and proves atomic sidecar, child receipt, fixed manifest, immediate predecessor, completion root, mode, and structure variant. V015 remains `productionAuthority=false` pending clean-game/user acceptance; deployment remains closed, and this qualification is done once rather than per outfit.

The authoritative documents and hashes are listed in [local-document-map.md](local-document-map.md). The condensed execution contract is [clothing-p0-p5-reproduction.md](clothing-p0-p5-reproduction.md).

## Afu and supplementary case policy

Read the Afu P2/P3/P4/P5 analyses only to understand how one case used the tutorial. For a different character, all Afu-only bones, renderer names, auxiliary roots, component instances, and references must audit to zero.

Use supplementary cases as a fault library: zero-weight drop, missing implant, cross-file PathID, rigid-part weight vectors, heel rest-pose pollution, glove/finger fitting, skirt weighting, Alpha Mask boundaries, and same-UV hosiery. A case method becomes valid only after it passes the current project's P0-P5 gates.

## Current head workflow

Use [the current headmod skill](../build-koikatu-headmod-video-standard/SKILL.md) for extraction, expressions, assembly, FBX/SB3, companion assets, packaging and KKLive restoration. It provides the maintained documents and background camera/card workflow. Final mod deployment uses `<gameRoot>/mods/<author_tag>/`.

## Required evidence per lane

| Lane | Minimum acceptance evidence |
|---|---|
| source | immutable path, size/hash, license/provenance, three-view/T-pose reference |
| head | fresh FBX, expression mapping, reopened bundle, Sideloader provenance, expression/hair/reload matrix |
| clothing | accepted P0 route and P1-P5 chain, package/install/card/runtime states recorded separately |
| rendering | handoff, versioned parameters/textures, visual matrix, immutable restore or card-persistence proof |
| integration | one final card and installed set jointly identifying every accepted lane |

## Circuit breakers

Stop after the same failure twice, any authority mixing, donor contamination, source-model scaling, zero/double FBX scale boundary, oversized unrelated accessory bone export, virtual-only Animator evidence where visible bones are required, runner ABI drift, neutral bind jump, more than four weights, unweighted vertices, foreign/zero serialized references, final-bundle material loss, incomplete declared P3 stress/view coverage (or an incomplete MMD video explicitly required by the job), SB3 spikes/collapse, duplicate auxiliary implantation/dynamics, or accepted-evidence overwrite.

Return to the stage that owns the defect. Do not use a later stage to conceal it.

## Native bind encoding for fitted clothing

See [P2–P4 native bind-space supplement](docs/clothing-p0-p5/P2_P4_最优素体贴合与原生绑定空间交接补充_V001.md). R042 explicitly converts stored vertices/bind poses while preserving source weights, UV and reference appearance. Keep editable P3 inputs frozen. Validate normal/half package equivalence before replacing an accepted runtime experiment; preserve current ME and heel settings. Shared rig size is independent of the compact per-renderer SB3 import palette.
