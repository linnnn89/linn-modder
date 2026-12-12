# P3.5 runtime candidate V001

Experimental clothing export lane. A successful receipt means the frozen normal/half
meshes have passed technical FBX checks, **not** final game or MMD visual acceptance.
It does not create zipmods or deploy by itself. The production V004 R005/R006 exporter
and the existing fast-pipeline runtime-test V001 entry remain unchanged.

## Supported compatibility differences

- Separate normal and half `.blend` files. Actual bone paths, parents and rest
  matrices are compared; file-byte equality is not required.
- Topology-changing half meshes with a compact palette contained in normal.
- Identical half states reuse normal FBX only after actual geometry, transform,
  topology/UV, skin palette, weights, bindposes and material-source comparison.
- Explicit Maker categories independent of the physical garment's source identity.
  For example, a skirt may occupy `co_top` without being relabelled as a top.
- Pure flat-color materials receive a one-pixel export texture from their own
  source color. Unresolved procedural appearance is rejected, not guessed.
- Missing unweighted export ancestors can be completed through a separate pinned
  output-root-closure configuration. Names/parents/positions come from the project's
  native hierarchy evidence. Existing bone rest matrices must remain within 1e-6
  through Blender Edit Mode serialization; no source file is saved.
- Explicit `--slots` allows a single changed slot to be exported without processing
  unrelated meshes. Both sources are still immutable and their full rigs must match.

## Run

```powershell
python tools/clothing-sb3-packer/deps/KKCharaP35RuntimeCandidateV001\run_candidate.py `
  --intake <absolute-pinned-intake.json> `
  --output <new-absent-output-directory> `
  --blender "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" `
  --authorize-runtime-test `
  --root-closure <optional-output-root-closure.json> `
  --slots top
```

Omit `--slots` for all intake slots. Omit `--root-closure` when the source already
contains `cf_j_root` and its export wrapper. Never reuse a failed output directory.

The Blender process uses immutable V001 geometry/export and V004 R002 technical
evidence helpers, below their production-acceptance runners. It does not patch any
acceptance validator or fabricate a V004 READY receipt. The primitive's historical
`declaredAcceptedSha256` field is a byte pin only here, not a claim of visual acceptance.

Output ABI: `kkchara.p35-runtime-candidate-receipt.v1`.
Exact terminal: `PASS_P35_RUNTIME_CANDIDATE_TECHNICAL_NOT_VISUALLY_ACCEPTED_V001`.
`productionAuthority=false`, `p3FinalVisualAccepted=false`, `deployed=false`.

Each exported FBX uses the existing sole `globalScale=0.01` boundary, saves an
independent export-preparation Blend, and passes two fresh FBX imports with geometry,
weight/palette, topology/UV/material-slot and physical rest×bindpose checks.
Source appearance inventory preserves all packed source images, including MatCap;
it is deliberately not labelled a canonical Unity material authority.

## Qualification case

Sakuraba Ema frozen full P3 v003 + half P3 v001; six Maker categories
105/106/108/109/111/112. Successful full candidate evidence:
`runtime/ema-six-v005/result.json` (68.6315 seconds, 9 FBXs, 3 identical half reuses).
Earlier `ema-six-v001` through `v004` directories are retained failure diagnostics
and must not be used as a base delivery.

## Downstream boundary

The old `run_runtime_test_v001.py` accepts only production V004 P3.5 receipts.
Do not relabel this candidate receipt to feed that entry. The candidate consumer
must use a distinct ABI and candidate-only result all the way to packaging.
The Ema input currently lacks canonical Unity appearance and a configured P5
implant/dynamics job; those are separate one-time project configuration, not
reasons to alter or re-export its successful frozen P3.5 geometry.
