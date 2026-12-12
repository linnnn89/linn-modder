# P3 proven-null weight repair V001

Candidate, offline only. Remove explicitly evidenced runtime-null bone weights
and renormalize each affected vertex's **existing resolvable** influences. No
nearest-point transfer, new recipient bone, model-specific bone names, skeleton
changes, FBX/export/deployment, or source overwrite.

The job schema is `kkchara.p3-null-weight-repair.v1`:

```json
{
  "schema": "kkchara.p3-null-weight-repair.v1",
  "strategy": "REMOVE_PROVEN_NULL_RENORMALIZE_EXISTING",
  "sourceBlend": {"path": "E:/source/frozen.blend", "sha256": "REAL_SHA256"},
  "outputBlend": "E:/new-absent-output/repaired.blend",
  "targets": [{
    "objectName": "ExplicitGarmentObject", "armatureObject": "ExplicitRigObject",
    "invalidGroups": [{
      "name": "ProvenMissingBone", "renderer": "ExplicitRuntimeRenderer",
      "paletteIndex": 7, "bonePath": "prefab/root/ProvenMissingBone",
      "evidence": {"path": "E:/evidence/null-bones.json", "sha256": "REAL_SHA256"}
    }]
  }]
}
```

Evidence must have a unique matching `reports[].renderer` and exact
`nullBones[].{index,name,path}` with `positiveVertices > 0`. No inference from a
bone-name prefix; object-to-runtime-renderer mapping is explicitly job-owned.
Invalid group definitions remain, empty of removed memberships, to preserve
unrelated group indices. Remaining influences must resolve to deform bones in
the explicitly named armature, stay at most four, and have positive total weight.
Any vertex without a valid existing recipient stops the entire plan before the
first membership write. Shared/linked target meshes or locked groups are refused.

```text
python repair_null_weights_v001.py --job job.json --validate-only
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python repair_null_weights_v001.py -- --job job.json
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python repair_null_weights_v001.py -- --job job.json --verify E:/new-absent-output/repaired.repair-receipt.json
python -m unittest discover -s tests -v
```

The output directory must not exist and must be disjoint from the source's
directory. The repair first plans **all** targets, protects mesh/UV/material,
shape, transform, skeleton and non-target weights, and saves only a new Blend.
Relative external image/library paths are remapped on save to preserve their
resolved file identity; textures themselves are never rewritten.
Fresh verification opens source and output independently and recomputes the
expected plan, rather than trusting the saved receipt alone. The terminal is
`P3_NULL_WEIGHT_REPAIR_VERIFIED_HANDOFF_REQUIRED`: user P3 review and a new P3.5
FBX handoff are still required. It is never runtime or production acceptance.
Require both command success and the expected file-backed terminal; a Blender
process exit code alone is not acceptance.

Tests use pure-Python synthetic weights and evidence; real Blender qualification
and real-project repair must be recorded separately. Do not execute against the
currently accepted model merely to test this tool.
