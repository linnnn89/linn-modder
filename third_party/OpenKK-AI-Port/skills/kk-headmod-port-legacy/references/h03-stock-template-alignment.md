# H03 — Official stock-head scale and landmark alignment

## Purpose

Place a user-accepted H01-H02 source head into the same Blender world-space domain as an official Koikatu head export before neck fitting or renderer replacement. This stage imports the official head as an immutable geometric template, normalizes its root scale from `0.01` to `1.0`, and transforms the complete source-head hierarchy with one uniform scale plus translation.

H03 alignment is a review candidate only. It does not export FBX, mutate Unity/SB3 assets, fit the neck, or authorize packaging.

## Inputs and authority

Pin in a versioned job:

- the accepted H02 `.blend` and SHA-256;
- the explicit H02 Blender visual-acceptance receipt and SHA-256;
- the official stock-head FBX and SHA-256;
- a user-authored mouth-calibration `.blend` and SHA-256 when manual calibration is used;
- exact source root, armature, face-carrier, and mayuge-carrier names;
- exact imported stock object names, topology counts, and Shape Key count;
- the accepted source armature signature;
- new output, report, audit, and preview paths.

The official FBX is the scale and placement template. Its face shape is not an identity target: do not reshape the source forehead, skull, cheeks, jaw, or neck to imitate it during H03.

## Scale normalization

Import the FBX with animation and image search disabled and automatic bone orientation disabled. Require one stock root armature at uniform scale approximately `0.01`. Set that imported armature scale to exactly `[1, 1, 1]`; this is the required 100× world-size normalization. Do not also multiply mesh vertices, because that would apply the gain twice.

Record both the imported and normalized scale. A fresh audit must import the same pinned FBX again, prove the fresh root still arrives at `0.01`, and prove the stored template is at `1.0` with identical local mesh and Shape Key payload.

## Mouth-only alignment

The mouth is the only H03 transform authority. Choose one uniform source scale and one translation by comparing the neutral mouth region in front and profile. Do not use the eye position, the mouth-to-eye vector, skull height, jaw outline, or neck silhouette to calculate either value.

When a user has corrected the placement in Blender, treat that saved file as a calibration input rather than as the production output:

1. pin the calibration `.blend` hash;
2. capture the calibrated face carrier's complete world matrix;
3. reopen the accepted H02 source;
4. reproduce that face world matrix by changing only the top-level source root;
5. move the armature, visible meshes, hair, and hidden face auxiliaries together through that root.

This normalization is required when a manual edit was distributed across selected child meshes. Do not preserve those child offsets directly: doing so can detach meshes from the armature or leave hidden eye/face objects behind. Preserve the visible calibrated face in world space while restoring every accepted H02 child-local transform.

If no manual calibration exists, use a mouth-only scale/translation grid or valid mouth-surface correspondences. A `0.01` world-unit gate is permitted only when the same semantic mouth landmark is measured on both models. The centroid of all Basis vertices changed by `kuti_face.f00_def_op_0` is not a shared landmark when topology or changed support differs; record it as a diagnostic only.

`eye_face.f00_def_cl_0` may be rendered and its changed-region centroid may be recorded, but eye placement is observation only. It is neither a solver input nor an H03 pass/fail condition.

## Preservation gates

Fresh-open audit must prove:

- all source face/mayuge Basis and all declared Shape Key coordinate hashes (115 for workbook v004) equal the accepted H02 source;
- material slot names are unchanged;
- the source armature remains 641 bones with the accepted bone signature;
- the stored official template equals a fresh import in local topology and Shape Keys;
- official root scale is exactly `1.0`;
- source root scale is uniform and its recorded translation is unchanged;
- a pinned manual calibration, when present, is reproduced within the job's matrix tolerance;
- all source components move through the one source root, with no manual child offsets carried into production;
- any numeric mouth residual used as a gate comes from a valid shared mouth landmark; cross-topology changed-region centroids remain informational;
- eye measurements are labeled observation-only and do not participate in pass/fail.

## Review evidence

Use:

- `scripts/inspect_h03_template_alignment_inputs_v001.py` for the read-only import inventory and scale/landmark probe;
- `scripts/build_h03_stock_template_mouth_alignment_v002.py` for a pinned user-mouth-calibration candidate;
- `scripts/audit_h03_stock_template_mouth_alignment_v002.py` after a second Blender open;
- `scripts/render_h03_stock_template_mouth_alignment_v002.py` for hair-visible full-head and hair-hidden mouth-closeup cyan-wire overlays;
- `scripts/compose_h03_stock_template_mouth_alignment_v002.py` for one review sheet.

The review sheet must show the mouth from front and profile; full-head views should remain available for context. Evaluate the mouth only for alignment. Eye placement may be observed, but a different eye height, skull cap, posterior head, jawline, or neck silhouette is not an H03 failure. Stop for explicit user acceptance before any neck fit, FBX export, SB3/Unity mutation, or game test.
