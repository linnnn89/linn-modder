# Clothing P0-P5 Reproduction Contract

## 1. Scope and precedence

This is the project-specific clothing stage contract. It makes the tutorial-derived P0-P5 process reproducible without copying the Afu case payload.

## V012 / V006 P3.5-to-release authority and execution modes

This section supersedes conflicting wording in V009/V008/V007/V006 and sections 6–10 below.

- Read `docs/clothing-p0-p5/P3_后置部署模型FBX通用构建与P4交接合同_V006.md` before any P3 deployment export or P4 preflight.
- Read `docs/clothing-p0-p5/P4_P5_Zipmod统一教程经验与通用构建合同_V006.md` before P4, P5, packaging, deployment, or an explicitly authorized builder repair.
- Use only the READY R005 entry `tools/clothing-sb3-packer/deps/KKCharaP3FbxExporterV004\run_p3_fbx_export_r005.py` with the backward-compatible R003 job schema, release manifest SHA-256 `392ECE4960918DB71055AD12DA19347FABC0FFB65D48FE5F3EFFE7AF13D2170A`, release attestation SHA-256 `D3BCD078B9D5689501C9CB0F3BACDD44162AFC0D5ECF2C8603C84DE32B4DB42C`, an exact project job, and a new absent output root. Do not write or revive a project-local exporter. Require per-slot `PASS_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V004` and batch `PASS_P3_TO_P4_DEPLOYMENT_FBX_BATCH_V004` before P4. R005 supports clothing, clothes-like accessories, ordinary/hair local-root accessory routes, and independent accepted half-off topology through a normal-only runtime rig plus full-path compact-palette mapping. When a real R005 run already has every complete V004 slot/state input and lacks only its batch/delivery envelope, call `KKCharaP3ExistingEvidenceFinalizerV001/finalize_existing_p3_evidence_v001.py` with the immutable source job and a fresh disjoint authority output root; it creates no FBX and never starts Blender. V003-only evidence cannot be migrated and must rerun R005 from the frozen Blend and declared collections.
- Never scale, Apply Scale, resave, or overwrite the frozen P3 source. The builder normalizes each renderer host by applying `targetWorld^-1 * sourceWorld` to copied mesh data while preserving source world vertices, then executes one `0.01` conversion only at new-version FBX output. Full bounds min/max/center/size, renderer/armature matrices, topology, materials, palettes, bindposes, and weights must pass fresh import. No later 100/0.01/±90-degree or inverse compensation is allowed.
- Normal and half-off states are one Maker entry with one rig authority and two declared Renderers. The normal FBX supplies the only `cf_j_root`; the default half-off route reuses accepted normal-state bone indices, weight vectors, ordered palette, and bindposes unchanged. A topology-incompatible half-off state must return to a separately user-accepted P3 plan.
- The normal/half-off job uses the exact V004 fields: `slot.rigFbxInput=<normal-fbx-id>`, `slot.stateRigContract.mode=ONE_RIG_FROM_REND_NORMAL01`, `slot.stateRigContract.normalRigFbxInput=<normal-fbx-id>`, `slot.stateRigContract.halfOffRigImportAllowed=false`, and default `slot.stateRigContract.halfOffWeightPolicy=DEFAULT_REUSE_FULL_STATE_UNMODIFIED`. Independent accepted P3 weights use only `EXPLICIT_INDEPENDENT_ACCEPTED_P3`.
- For accessories, read [accessory-fbx-and-sb3-gates.md](accessory-fbx-and-sb3-gates.md). Derive a renderer-specific positive-weight/parent/terminal closure; do not export a full shared Armature by default. Ordinary `N_move`/hair accessories require hash-pinned P3 R005 source-placement plus desired-rest authority and the separate P4 V014 native Maker-anchor inverse rebase; only `ACCESSORY_CLOTHES` retains `cf_j_root`/Implant semantics.
- Every submesh carries a stable `semanticMaterialId` and one exact appearance authority. Produce real source fingerprints first with `KKCharaMaterialSourceAuthorityV003/generate_material_source_authority_v003.py`: one immutable bundle per job, any number of named nonzero signed-Int64 Material PathIDs, two independent fresh opens, and exact bundle path/SHA/name/PathID joins. Placeholder hashes and V2 PathID-only records are invalid. New V015 integration uses clothing V010 R002 or accessory V014 R005 atomic `build --job`, then `KKCharaTemplateAppearanceProfilesV002` when a class template supplies shader/nontexture appearance, then ExactMaterial R006R002. Exact shader/keyword/TexEnv/ST/float/color/queue/Cull/material-slot closure is program-owned serialization, not a manual per-outfit re-audit. Completion R005 joins the atomic sidecar, immutable child receipt, final bundle and exact material closure: runtime completion may continue through bridge/P5/Zipmod while remaining `p4Accepted=false`; strict completion requires the external user-review receipt. V015 remains `productionAuthority=false` pending one versioned real project plus clean-game/user acceptance.
- An accepted or runtime-test-completed SB3-only P4.2 enters Unity P5 only through bridge V003, manifest SHA-256 `8037AE7D059E0A964C2CB219A20021D813EF283A1AD5476A56E12179207AC9E9`; its probe bundle is not the P5 input, and the bridge never repairs appearance. Current P5 uses `KKCharaUnityP5ComponentsV005/complete_p5_material_appearance_v005.py`, manifest SHA-256 `A6DEE76F808B2276165675F3A4A58505AF831D267555B71CE5698AEFC3AA68C5`, with terminal `PASS_P5_GENERIC_COMPONENTS_MATERIAL_APPEARANCE_CONTROLLER_V005`. It fixes the component→ExactMaterial R006R002→post-audit sequence and rejects arbitrary runner substitution. Read that marker together with Completion mode, `runtimeTestCandidate`, `p4Accepted`, and completion-root provenance; it does not itself claim P5/package acceptance, production, or deployment.
- P4 must declare a tutorial/template-derived Animator policy. `OpenVirtualAnimator`, a GUI Animator tab, and `Avatar computed` do not prove serialized Animator/Avatar assets. Never remove Animator unconditionally. When the user requires SB3-visible bones, deliver a real-Animator review candidate and audit actual SMR bone/root/bindpose PPtrs.
- General-tool release qualification is separate from project execution. Run full unit/negative/real-bundle/fresh-open/SB3/clean-game qualification only when a builder version, route, slot semantic, algorithm, or schema changes.
- After accepted P3/P3.5, both strict and rapid project runs use parameter-only execution: supply model/FBX, slot/state, material/texture, runtime parent or Implant, DynamicBone, Maker/package/deployment metadata and call the released orchestrator. Do not repeat manual per-file hashes, geometry/normal/UV/weight/bindpose audits, temporary wrappers, tool edits, or guessed PathIDs/Parent values.
- The orchestrator automatically checks only construction/provenance closure: fixed manifest/self entry, job/schema, direct inputs/outputs, declared mappings, output isolation, serialized references, child/immediate-predecessor/completion-root receipts, process success, and the exact stage marker. It does not recompute accepted P3 geometry/normal/UV/weight/bindpose evidence. Strict versus rapid changes acceptance status, not the amount of manual validation.
- Clothing and accessory runner call sites must match the current `_run_script` signature and explicitly provide each exact `expected_marker`. A real SB3 smoke is required; mock log classification alone is insufficient.
- Any source scale mutation, missing/double scale boundary, unrelated accessory bones, runtime-parent mismatch, semantic-material ambiguity, virtual-only Animator evidence, runner `TypeError`, lost/missing bone, unclassified warning, or unresolved PPtr fails closed and keeps P5/package/deploy closed.

## Historical V007 authority (superseded by V010; do not execute)

This section is retained only to explain earlier evidence. V012 and the V006 contracts above replace its routes and requirements.

- Historical only: V007 routed to `P4_P5_Zipmod统一教程经验与通用构建合同_V001.md`. Do not use that route; V012 requires the V006 contract.
- Production uses an official native same-category template selected from `<WORK_DIR>\koikatu-native-template-library`. Tutorial-author and Afu assets explain method only and cannot provide a non-Afu payload.
- A P3 FBX outside the accepted builder contract is blocked at P3→P4. Do not silently rebuild, join, rename, or substitute it. A single-renderer job that receives multiple ImportedMeshes returns `BLOCKED_UNSUPPORTED_CONTRACT` unless a separately accepted contract supports them.
- General builders, schemas, SB3 plugins, and packaging/deployment scripts are immutable in an ordinary project run. Edit or replace them only when the user explicitly requests a builder modification. A builder failure never authorizes a fallback builder or one-off plugin.
- `tools/p0-kklive-blender-addon\tutorial_clothing.py` is `REPAIRED_MACHINE_VALIDATED_FOR_CONTROLLED_P4_REGRESSION` at the exact hash pinned in the unified contract. Its V2 runner rejects false/extra PASS markers, fatal output, unclassified warnings, and unknown/missing scripts. It may produce only a new versioned P4 regression candidate; accepted P4.2 still requires real fresh-reopen/tutorial-structure checks and user SB3 review. P5 remains closed without that accepted P4.2.
- Stages 7-8 use only `tools/clothing-sb3-packer/deps/KKCharaTutorialP42LifecycleV002\KKCharaTutorialP42LifecycleV002.dll` at the hash pinned in the unified contract. It provides the exact `BindTutorialP42LifecycleByRootNameV002` and `AuditTutorialP42LifecycleByRootNameV002` exports. Jobs must not reference the retired C-drive path or treat a load-only probe as lifecycle acceptance.
- The Zipmod tool authority is `tools/clothing-sb3-packer/deps/KKCharaZipmodAuthoringV001`. Ordinary package tasks may add project configs and new versioned outputs but may not edit its source.
- PASS is a conjunction: accepted dependency, exact input/tool hashes, exit code `0`, exact terminal marker, no fatal or unclassified warning, new output, actual fresh-reopen audit, all hierarchy/renderer/mesh/bone/material/texture/component/PPtr/count assertions, and donor contamination `0`.
- `Failed to load MonoBehaviour`, `No Clone method`, `Missing template component`, `Wrong path`, lost/missing bones, invocation exceptions, unresolved references, required zero PPtrs, and count mismatches are fatal. Every unclassified `Warning!` is fatal; broad suppression is forbidden.
- Any error immediately yields `FAILED_<STAGE>`, `BLOCKED_UNSUPPORTED_CONTRACT`, or `BLOCKED_BUILDER_QUARANTINED`, closes downstream stages, and prevents partial output from becoming canonical, packaged, deployed, or PASS.

## Historical V006 authority (superseded by V010; do not execute)

This section is retained only to explain earlier evidence. V010 and the V004 contracts above replace it.

- After P3 user acceptance, create a separate versioned export-preparation copy; never resave the accepted P3 file. The P4 FBX must fresh-import as `ImportedFrame/Armature/p_cf_body_00/cf_j_root`, `ImportedMesh/M_Body`, and the declared `ImportedTexture` set. Apply the tutorial axis/scale operation once at this boundary; no later 100/0.01/±90-degree or inverse compensation is allowed.
- P4.1 starts by cloning the complete same-category donor Object Tree into a fresh empty template. Fresh reopen, delete donor `cf_j_root`, add the current FBX `cf_j_root`, delete donor Renderer payload, and import `M_Body` with tutorial `Merge`, normals/bones `Replace`, and `targetFullMesh=False`.
- Add ImportedTextures, save, and fresh reopen before material work. Copy/configure current materials, save, fresh reopen/preload, bind every submesh Material PathID, then fresh reopen and run `CalculateNormals(-1)` plus `CalculateTangents()`.
- P4.2 binds only Cha lifecycle arrays to current Renderers. For hair accessories, `ChaAccessoryComponent.rendNormal` owns lifecycle/anti-fall; `ChaCustomHairComponent.rendHair` is optional appearance. P4.2 never creates Implant or Dynamic components.
- P5 creates one BoneImplantProcess per independent P2/P3/P4-derived auxiliary root and implants only the root. Dynamic owners are a source-derived subset of Implant sources; static Implant roots are valid. Reject builders that require every Implant to own a DynamicBone.
- Packaging, deployment, card binding, Sideloader provenance, clean-session runtime, and user visual acceptance remain separate gates. Package jobs declare metadata/GUID/list/bundle/CV/preview assets; deploy only after collision and process gates by same-volume staging, hash check, and atomic rename to a new filename. Never overwrite a zipmod or source card.

Use the exact local source documents in [local-document-map.md](local-document-map.md). The main stage document governs; tutorial notes explain the demonstrated operation; the Afu analysis explains one successful application; supplementary cases are diagnostic examples only.

Precedence for a conflict:

1. explicit user-approved project authority and current accepted evidence;
2. the current P0-P5 main document;
3. specialist skill gates;
4. tutorial notes;
5. Afu and supplementary cases.

Lower layers cannot replace a higher authority with a convenient donor value.

## 2. Global invariants

- Freeze every input/output path, byte size, SHA-256, tool version, units, axes, and scale boundary.
- Preserve the frozen source at its accepted matrices. Use one explicit FBX-output `0.01` boundary exactly once; do not implement it by scaling the frozen Mesh/Armature object.
- Each stage consumes only accepted outputs of its dependencies.
- Geometry, topology, UV, materials, skeleton, weights, bindposes, and runtime components have separate ownership stages.
- A stage must not silently repair data owned by another stage.
- Every output is versioned and fail-if-exists. Failed outputs remain isolated evidence.
- `fresh-open` means closing the producing state and independently reopening the serialized output.
- Donors and cases provide schema/method only. Current-project provenance must be machine-auditable.
- Every stage-to-stage production handoff is a separate frozen canonical T-pose asset. Animated/MMD, pose-regression, presentation, and human-review files are evidence only and are forbidden as downstream build inputs.

### Canonical T-pose handoff contract

Before P0, P1, P2, P3, P4, or P5 hands an asset to its consumer:

1. Clear the Armature action and every effective animation/NLA evaluation, select the declared neutral frame, and make every pose-bone `matrix_basis` identity.
2. Preserve the accepted rest skeleton, armature/object matrices, mesh placement, geometry, materials, weights, and stage-owned fingerprints. T-pose restoration must not bake an evaluated pose into geometry or recalculate bindposes.
3. Save a separate versioned handoff; do not hand off the MMD/VMD scene, posed review Blend, presentation duplicate, or a selected validation frame.
4. Write `poseContract.mode=CANONICAL_T_POSE`, the frame, `action=null`, effective NLA track count `0`, non-identity pose-bone count `0`, T-arm evidence, armature/object matrix fingerprints, review-source path/hash, and consumer stage.
5. The consumer rejects a missing/ambiguous contract or any non-T serialized state. A project-declared shoe-only rest-pose helper remains separate and cannot replace the whole-character T-pose handoff.

### Body-render visibility contract

The selected P0 authority body is mandatory visual evidence at every P0-P5 Blender stage, including clean production assets, canonical T-pose handoffs, human-review derivatives, still renders, and MMD/VMD renders.

1. Keep exactly the declared OptimalBody or standard KK body object present, with `hide_viewport=false`, `hide_render=false`, `hide_get()=false`, `visible_get()=true`, and every owning collection enabled for viewport and render.
2. Include that body in the actual render layer and declared renderer set. Merely retaining a hidden body datablock does not pass.
3. Preserve its accepted original material slots and packed image references. Require object alpha `1`, normal depth testing, mesh `show_in_front=false`, and no X-Ray/transparency substitute. Preserve intentional source-material alpha semantics rather than replacing the material.
4. Render body and clothing together. Ordinary clothing depth occlusion should hide covered body surfaces; visible body pixels are the clipping signal.
5. A clothing-only FBX or runtime Unity/SB3/zipmod payload may exclude the body because Koikatu supplies the character body. This export-only exclusion does not relax the Blender-stage or visual-evidence contract.
6. Record the body object name, data name, material fingerprint, visibility flags, render-layer membership, and body-render participation in the stage report and fresh-open audit.

When the user explicitly orders an already reviewed stage process to be replayed without another transitional validation, record the prior report/hash and that authorization. Run no replacement validation, mark the new artifact `READY_FOR_MANUAL_REVIEW_UNVALIDATED_REPLAY`, and keep acceptance/package/deploy false until the user reviews it.

## 3. P0 - body authority decision

Choose exactly one route.

### `OPTIMAL_BODY_EXCLUSIVE`

Accept only when one target card and one versioned read-only KKLive/PMX-equivalent capture jointly provide:

- body mesh, topology, normals, UV, matrices, and source identity;
- complete bone names, full paths, hierarchy, local/world/rest matrices, and terminal bones;
- skinIndex-to-full-path mapping and body weight/index binaries;
- ordered runtime palette, bindposes, rootBone, renderer/local matrices, and bind-space evidence;
- independent fresh-open fingerprints and all file hashes.

The geometry and native weights must originate from the same accepted export. A body mesh with standard-body weights is not the dedicated route.

### `STANDARD_KK_BODY`

Use this when the user chooses it or any required OptimalBody field is missing. Cancel the P0 branch and run P1-P5 entirely in standard KK authority.

### P0 gate

Output an authority manifest with route, card/capture identities, bone/weight mapping, scale/axis contract, and `packageAllowed=false`, `deployAllowed=false`. Mixing routes is a hard failure.

## 4. P1 - sculpt, fit, and static penetration

P1 changes geometry only. It must not establish the final rig, weights, bindposes, or runtime dynamics.

Required work:

1. Import the selected P0 body, garment, textures, and front/side/back references in the accepted working-unit contract without scaling or Apply Scale on the frozen source. Reserve the sole `0.01` conversion for the later P3.5 FBX-output boundary.
2. Classify each part: body-contact cloth, loose cloth, skirt, sleeve, rigid ornament, tube/trim, hosiery/overlay, shoe, glove, or narrow ring.
3. Fit with semantic methods; do not apply a global Shrinkwrap to all parts.
4. Inspect chest, shoulder, armpit, back, waist, crotch, fingers, leg ring, shoes, and loose hems from appropriate closeups.
5. Preserve source topology/UV/material identity unless a versioned repair explicitly changes it.
6. Fresh-open the accepted Blend and repeat the three-view/static checks.

The leg ring must fit the accepted thigh in the static/T state at P1. Alpha masks and dynamics cannot be used to hide a wrong static fit.

Output status: `P1_FRESH_BLEND_VALIDATED`. This does not claim rig or runtime acceptance.

## 5. P2 - rig-only cleanup and garment auxiliary retention

P2 changes skeleton ownership only. It must preserve P1 geometry, UV, materials, and object world placement.

Build a machine-readable bone plan that classifies every relevant bone:

- target-native body bone;
- source human/body bone to remove;
- current garment auxiliary bone to keep;
- irrelevant control/IK/proxy bone to remove;
- metadata/non-runtime item.

Rules:

1. Start from the selected P0 target-native skeleton, not a donor skeleton.
2. Remove the source model's human skeleton after mapping it to target-native paths.
3. Retain every current-garment auxiliary bone with positive weight, its parent closure, and real terminal bones.
4. Remove donor/reference bones and unused controls only after proving zero mesh/constraint/component references.
5. Parent each retained independent garment root to one exact target-native parent with Keep Offset and unchanged world/rest matrices.
6. Resolve by complete path; reject fuzzy names, guessed aliases, `.001`, duplicate names, or imported case naming.
7. Prove donor-only names, objects, references, and positive-weight bones are zero.
8. Pose-test propagation and independently reopen the P2 Blend.

P2 does not create BoneImplantProcess or DynamicBone. It hands the accepted original garment auxiliary roots to P5.

Output status: `PASS_P2_RIG_ONLY_NATIVE_SKELETON_AND_GARMENT_AUX_PRESERVED`.

## 6. P3 - semantic weights and extreme multi-view acceptance

P3 consumes the same P0 body surface/native weights and the P2 skeleton. It does not borrow donor weights.

Read `docs/clothing-p0-p5/P3_衣物分层权重修复与极限多视角验收_V009.md` through `assets/stage-document-map.v26.json`. This is the complete replacement for archived P3 weight V001–V003, including their universal full-MMD requirement. The map updates P1/P3 review delivery and adds optional final long-hair optimization while inheriting the remaining routes. Keep weight-only invariants; user-authorized seam, wrong-layer, smooth-collar and lining geometry repairs are separate, explicitly recorded derivatives.

### Weight domains

- target-native body weights from P0;
- retained current-garment auxiliary weights;
- legacy source-human weights, used only as transfer provenance and then removed;
- rigid-part anchor vectors and other declared metadata.

### Construction

1. Transfer native weights from the accepted P0 body using an explicit spatial method and a versioned source-to-target mapping.
2. Preserve valid original auxiliary weights first; allocate remaining influence slots to native weights.
3. Handle tight cloth, loose cloth, skirts, sleeves, fingers/gloves, shoes, leg rings, rigid islands, and detached accessories separately.
4. For a rigid connected piece, copying one complete multi-bone anchor vector is valid; forcing one bone at weight 1 is not a universal rule.
5. Enforce one to four nonzero influences, finite normalized weights, zero unweighted vertices, zero illegal indices, and zero donor-only positive references.
6. Freeze ordered paths, per-vertex semantic weights, geometry, material, and auxiliary-weight fingerprints.

### Targeted stress and view gate

- Use one canonical accepted P2 rig for body and clothing, with physics OFF. Record exact bone paths, axes/spaces, operation order, angles and reset for each fixture.
- Test both left and right 60/75/90-degree bending conditions, plus forward/back bend, twist, arm/elbow, leg/sit/squat/curl and applicable native corrective influences. Case angles describe a declared multi-joint drive, not a universal single-bone rotation.
- Render front, back, left and right for every extreme pose (24 base images for the six bilateral bend poses); add underside/oblique or isolated diagnostic views when sleeves conceal the target. Final review restores body, all clothing, original materials and normal depth.
- Compare fixed semantic regions with finite-triangle contacts, body regression, seam gaps, lining and rigid-part shape. Do not optimize garment contact at the expense of body penetration; plane sign and pair counts alone are not visual acceptance.
- Keep synthetic correction pressures distinct from runtime captures. The source rig's axis, bone names, millimetre offsets and case counts are not universal defaults.
- Preserve exact normal/half vertex and face lineage across cuts, welds and generated lining. UV/position similarity and repeated source labels cannot establish identity. Blender, staging, FBX and Unity indices remain separate domains.
- Fresh-open clean sources and the never-export review file. User acceptance applies to the actual frozen files, covered scope and recorded residuals, not a blanket zero-contact claim.
- MMD/VMD is optional supplementary motion coverage. If selected, keep exact motion mapping, physics OFF, declared frame coverage and honest camera provenance; do not present sampled stills as a completed requested video.

Before user acceptance use `READY_FOR_MANUAL_REVIEW`. Afterwards record the actual external acceptance evidence using the consumer's supported contract; do not synthesize `PASS_P3_MMD_VISUAL_ACCEPTED` for non-MMD testing or alter builder schemas in a documentation task. Accepted files and historical reports remain immutable; a later documentation revision does not restart model repair.

## 7. P4.1 - FBX and current-payload SB3 construction

Freeze P3 first. Group renderers by the current project's runtime ownership/state, not by donor counts or Blender collections.

Required work:

1. Consume only the frozen P3 canonical T-pose handoff and its complete `poseContract`; reject P3 MMD/review/posed files. Then create an input authority and exact-once renderer-owner plan.
2. Emit a complete `kkchara.material-handoff.v1` including a stable `semanticMaterialId` for every ordered submesh slot, used polygons, shader/surface/cull intent, every texture role/path/hash, required/intentional-empty TexEnv, colors, keywords, queue, ST, exact appearance source, allowed texture overrides, and any explicit appearance-equivalence group.
3. Export one declared runtime owner per no-leaf FBX through the READY R005 entry of `KKCharaP3FbxExporterV004`. Exclude cameras, references, body mesh, tests, animations, donor objects, and unused data. The accepted orchestrator fixes the axis contract and applies the sole `0.01` at output after matrix-safe copied-mesh normalization; never scale the source or apply a second axis/scale conversion in SB3, Unity, bridge, the mesh, bindposes, P5, or deployment.
4. Independently import each FBX twice with `ignore_leaf_bones=false` and compare the full fingerprint.
5. Preserve ordered `bones[]`, ordered `bindposes[]`, vertex indices, and vertex weights as one inseparable payload. Never HashSet-compress, reorder, delete zero-weight ABI slots casually, or recompute bindposes.
6. Use a same-category working donor only for hierarchy/component schema. Replace every current renderer payload completely.
7. Preserve game-required category/state container names, but rename every payload-owned GameObject, renderer/mesh host, new helper node, and prefab root to an unambiguous target-model semantic name before serialization. Donor names are audit-only mapping fields and must not appear in the final object tree.
8. Resolve source-to-target bones by exact relative path under the route authority. Clothing and `ACCESSORY_CLOTHES` use the current prefab-local `cf_j_root`; ordinary `N_move`/hair accessories use only their accepted self-contained local closure and must have `cf_j_root=0`.
9. For normal/half-off clothing, import one normal-state rig authority, bind the normal Renderer to `rendNormal01`, bind the half-off Renderer to `rendNormal02`, and prove the declared V004 weight policy without a second skeleton, second Maker item, generated weights, palette compression, or bindpose recomputation.
10. For each ordinary `N_move`/hair accessory, consume the hash-pinned P3 R005 source-placement and desired-rest authority plus the independent native Maker-anchor authority. Create one `N_move/__kk_runtime_parent_rebase` whose local matrix is exactly `inverse(native Maker anchor world)`. The list `Parent` and job `makerParentAnchor` must match; `sourcePlacementAnchorName` remains separate and must never supply the P4 rebase. The released builder owns the serialized closure assertion `freshBundleRendererWorld * nativeMakerAnchorWorld == P3 desiredRestRendererWorld`; the project dialogue does not recompute it manually.
11. Validate full mesh/SMR semantics, bind-space compatibility, bounds, target GameObject names, current-project provenance, and semantic-material source-map completeness.

For an accepted `SB3_ONLY` route, P4 `unity3d` production must call `SB3UtilityScript.exe` directly. The current tutorial job must clone a complete same-category template into an empty container before replacing rig and payload, and must use tutorial `Merge`, `bones="Replace"`, and `targetFullMesh=False`. Unity may be a read-only reference but is not an allowed P4 payload producer.

`SB3UtilityGUI.exe` may remain open during this script build and the read-only Renderer/frame/bone probe. Its process state is not a P4 preflight blocker. Output isolation still applies: build into a new versioned target and never overwrite accepted or previously reviewed bundles. Packaging and deployment retain their own independent process gates.

The generic runtime hierarchy has sibling `cf_j_root` and `cf_o_root`; renderer hosts live below `cf_o_root`. State/container names come from the current category authority, not a universal Afu count/template.

V010 emits `READY_KKLIVE_P4_V3_CLOSED_STRUCTURE_AUTHORITY_V010` for `DEFAULT_REUSE` or `READY_KKLIVE_P4_V4_CLOSED_STRUCTURE_AUTHORITY_V010` for `EXPLICIT_INDEPENDENT`. These are file-backed closed structure authorities, but neither is P4 acceptance by itself. Before bridge or P5, apply any required V002 material-class profile and then ExactMaterial R006R002; Completion R005 first proves the R002/R005 atomic adapter sidecar and immutable child receipt, then joins the exact structure/material output. Runtime completion is candidate-only and keeps `p4Accepted=false`; final strict completion requires the external user-review receipt. Unclassified template support textures/colors and MainTex-only copying are never final authority.

## 8. P4.2 - lifecycle references and SB3 structural gate

Construct current-file ChaClothes/ChaAccessory arrays and locally resolvable MonoScript dependencies. Resolve canonical object identity before build; use actual fresh-open PathID/PPtr only as current-file evidence.

Machine gate:

- exact prefab roots and hierarchy;
- renderer exact-once count/paths;
- target-model GameObject/renderer names, with serialized donor-name and ambiguous/auto-suffixed-name counts equal to zero;
- rootBone, ordered palette/bindpose/weights, full mesh/SMR, and material fingerprints;
- Cha owner/state arrays and lifecycle fields;
- nonzero local MonoScript references with exact class/assembly/namespace;
- `localUnresolved=0`, `external=0` unless explicitly allowed;
- donor-only bones/renderers/materials/components/references equal zero.
- serialized Animator count/policy, Avatar PPtrs, SMR rootBone/bone PPtrs and `virtualAnimatorUsedForEvidence=false`.
- normal/half-off `rendNormal01`/`rendNormal02` exact PPtrs, one-rig/weight-policy evidence, and absent-state arrays explicitly clear;
- applicable accessory runtime-parent root uniqueness, source-authority matrix tolerance, Renderer descendants, and list/job/source Parent equality;
- exact semantic-material appearance fingerprints and ordered Renderer material slots after fresh reopen.

Manual SB3 renderer quick gate for every renderer:

- current-project renderer name;
- Root Bone follows the declared route: current prefab `cf_j_root` for clothing/`ACCESSORY_CLOTHES`, or the accepted self-contained local root for ordinary `N_move`/hair accessories;
- displayed bones belong to the accepted P2 skeleton;
- no donor/Afu private bones;
- Rest Pose shape is natural, without cones, spikes, collapse, distant displacement, or mirrored limbs;
- sleeve/skirt/leg-ring/rigid-part preview and submesh/material count are plausible;
- small shoulder/arm/wrist/spine/thigh/knee/foot/auxiliary rotations return cleanly to Rest Pose.
- renderer-host local rotation is approximately the identity quaternion and local scale is approximately `(1,1,1)` with deviation `<=0.01`; a roughly 90-degree host rotation is a horizontal-placement failure and must return to FBX export rather than weight painting.
- when the job/user requires visible bones, the bundle contains a valid real Animator/Avatar and SB3 displays the selected renderer's current-project skeleton without relying on a virtual Animator.

SB3 visual inspection supplements, but never replaces, the machine palette/bindpose/index/PPtr audit.

If SB3 writes shaders, use different immutable pre and new post paths, an actual KMT-generated `output.txt`, a mutation whitelist, and post fresh-open semantic equality. Raw Mesh serialization bytes may change; full non-shader semantics must not.

Only after exact appearance closure, final fresh reopen, and user SB3 review may the output status be `PASS_P41_P42_EXACT_APPEARANCE_READY_FOR_BRIDGE_OR_P5_NOT_PACKAGED_NOT_DEPLOYED`.

## 9. P5 - current-garment runtime dynamics

P5 consumes only the P2 accepted original garment auxiliary roots and a Completion R005 runtime/strict P4.2 ABI, or its Unity prefab from structural bridge V003. A bridge probe bundle is evidence, never a P5 prefab input.

1. Classify every independent auxiliary root as `native-no-implant`, `implanted-static`, `implanted-dynamic`, or `removed`.
2. Assign one owner per root. Create one BoneImplantProcess per implanted independent root, not per child bone or renderer. Ordinary self-contained `N_move`/hair accessories use `SELF_CONTAINED_NO_IMPLANTS`; only `ACCESSORY_CLOTHES` may implant.
3. Resolve `trfSrc` to the current garment root and `trfDst` to one accepted native parent.
4. Create DynamicBone only for declared current-garment dynamic roots. Record every public serialized parameter, curve, collider, exclusion, reference, owner, component order, and MonoScript identity.
5. Rehydrate donor-format components as local CLR components when needed; copy schema fields only, replace every object reference, and reject zero GUID/unknown Mono classes.
6. Preserve P4 renderer/palette/bindpose/weight fingerprints unchanged.
7. After native P5 component construction, restore the exact material appearance through the accepted orchestrator, then fresh-reload local prefab, pre-material bundle, post-material bundle, and final output; verify component/material semantic fingerprints, P4 invariants, PPtr closure, and 1x scale.
8. Game-test clean-session lifecycle: equip, unequip, state switch, repeated changes, card change, static poses, motion, rapid turns/stops, jump/landing, and return to rest.

MMD cannot prove Unity DynamicBone. Tune only after excluding root, owner, duplication, weight, and bind-space defects. Do not copy Afu root names, counts, parameters, PathIDs, or components.

The current terminal is `PASS_P5_GENERIC_COMPONENTS_MATERIAL_APPEARANCE_CONTROLLER_V005`, produced only by the fixed component→ExactMaterial R006R002→post-audit sequence. Read it together with Completion mode, `runtimeTestCandidate`, `p4Accepted`, completion-root provenance, and `productionAuthority`; a runtime route remains only a P5/Zipmod test candidate. The unified controller terminal is `PASS_KKCHARA_P4P5_ZIPMOD_CONTROLLER_SLICE_V005_NON_PRODUCTION` and likewise cannot promote acceptance by itself. Do not emit or accept V004/V003/V002 P5 controller results as active terminals for a new V015 task.

## 10. Packaging, deployment, card, and release

These are separate gates:

1. Package a new zip with fresh-reopen archive/list/MainData/GUID collision audit. Strict release packaging consumes accepted P5; an explicitly authorized rapid run may create only an isolated versioned test package from `RAPID_RUNTIME_CANDIDATE_NOT_ACCEPTED`.
2. With game/Unity/SB3 processes closed, deploy a new target filename and verify installed bytes/hash.
3. Create a new test card without modifying the source card; change only declared coordinates/IDs and deep-compare all other blocks.
4. Prove Sideloader resolution and runtime object provenance from a clean session.
5. Record visual/runtime acceptance separately. Do not call an offline, installed, or card-bound candidate released.

## 11. Return-stage guide

| Symptom | Return to |
|---|---|
| static body/clothing penetration, leg ring gap | P1 |
| donor bones, wrong hierarchy, guessed names | P2 |
| arm/hand distortion, spikes under pose, zero-weight pieces, skirt pulled by wrong leg | P3 |
| whole renderer offset, wrong rootBone/palette/bindpose/scale, SB3 cone/collapse | P4.1 |
| missing Maker state, unresolved script/PPtr, wrong Cha arrays | P4.2 |
| private chain falls, duplicate dynamics, excessive oscillation after structural pass | P5 |
| menu/list/install/card mismatch | packaging/deployment/card gate |

Never repair an upstream symptom in a downstream stage.

Current P1/P3 reviews use the one-time source T-pose layer file plus editable optimal-body clothing normal/color pairs; head, hair, head ornaments and earrings are excluded from the clothing pair. See `P1_P3_三份可编辑验收文件与分色校验补充_V001.md`.
