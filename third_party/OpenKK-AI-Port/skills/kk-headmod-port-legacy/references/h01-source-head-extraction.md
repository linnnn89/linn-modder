# H01 — Source Head Extraction Acceptance Contract

## Purpose

Produce a clean Blender acceptance file for subsequent facial Shape Key work. It contains only the source character's face, hair, required hidden facial/eye auxiliaries, source hierarchy root, and the complete original rig.

## Required retained data

- Complete original armature, with unchanged bone names, parent graph, rest transforms, and bone count.
- Source face surfaces and their original UVs, vertex groups, materials, and image data.
- Iris and pupil geometry, visible by default.
- Eye highlight geometry and material, retained but hidden by default.
- Mouth interior needed by later facial work: teeth and tongue.
- Hair front, hair back, and hair-attached pieces explicitly classified as hair.
- Tears, emotion marks, and special-eye geometry required by the source, retained but hidden by default.
- Minimal source root object when needed to preserve hierarchy.

## Required exclusions

- Torso, limbs, hands, feet, and other body surfaces.
- Clothes, shoes, handheld items, halo, earrings, and unrelated accessories.
- Cameras, lights, tutorial references, donor Koikatu geometry, and other scene debris.
- Unused material slots and orphaned data not referenced by the retained head.

## Deterministic partition rule

When face and body share one mesh, classify polygons by an explicit material mapping from the job JSON. Do not use bounding-box guesses. Fail if:

- a declared retained material is absent;
- undeclared used materials remain;
- a body-only material survives;
- the input contains Shape Keys and the selected partition route has not proved their preservation;
- a retained partition has no polygons.

The legacy BMesh partitioner only accepts meshes without Shape Keys. For existing native keys, use the verified native-material separation route in [H02 V002 section 3](docs/headmod-h01-h17/Headmod_02_形态键制作与批量验收方法_V002.md): persistent source indices, exact all-key coordinates, UV, material and weight comparison, unchanged full rig, and an independent fresh-open check. Do not remove source keys to make the legacy input gate pass. The YYB default case scripts and receipts are in `<WORK_DIR>/yyb-hatsune-miku-headmod-20260912-v002/`; this is a verified case, not blanket qualification for arbitrary meshes.

## Visibility contract

Visible by default:

- face surfaces;
- hair;
- iris and pupil;
- teeth and tongue, subject to natural occlusion by the face.

Hidden by default but retained:

- eye highlights;
- tears;
- special-eye/emotion helpers;
- complete armature, so the clean head is unobstructed in the viewport.

## Acceptance evidence

The stage directory must contain:

- the versioned H01 `.blend`;
- immutable job JSON;
- build report recording source hash and original rig signature;
- fresh-open audit report;
- front, profile, and back PNG previews.

The final audit must verify exact object inventory, material exclusions, default visibility, packed retained image data, full rig signature, and a successful reopen from the output path. The legacy builder status is:

`PASS_H01_SOURCE_HEAD_ACCEPTED_FOR_SHAPEKEY_PREPARATION`

The new native-key preservation case records `H01_FRESH_OPEN_PASS` with exact source-coordinate, UV, material, weight and rig evidence. Consume the owning report; neither token alone proves visual acceptance.

## Explicit non-goals

H01 does not create or edit Shape Keys, fit a Koikatu neck, normalize expressions, export FBX, touch Unity/SB3Utility, package a zipmod, deploy files, or perform in-game testing.
