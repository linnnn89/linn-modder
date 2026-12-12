# KKCharaTutorialClothingBuilderV010

V010 is a new, non-production P4.1/P4.2 release. V009 remains immutable.

The command entry verifies an exact release manifest before importing the
builder. Manifest schema, release, status, authority root, top-level entry,
entry hash and byte count, every required role/path/hash/byte tuple, and the
two canonical P3 R005 upstream pins are closed. Reduced manifests, additional
or duplicate roles, path aliases, lowercase hashes, and byte changes fail.

Both result variants are file-backed:

- V3 (`DEFAULT_REUSE_FULL_STATE_UNMODIFIED`) reopens P3 R005 authority. A
  normal/half pair requires the R005 batch, state, and both skin authorities;
  their rig rest, ordered palette, positive weights, topology, bindposes, and
  detailed rows must be exactly equal. A one-Renderer slot uses the explicit
  `R005_NORMAL_SKIN_AUTHORITY_EXACT` closure.
- V4 (`EXPLICIT_INDEPENDENT_ACCEPTED_P3`) retains the R005 accepted-state and
  full-path compact-palette mapping proof from V009.

The result receipt is a closed field set. Validation reopens the exact P4 job,
re-runs its input validation, compares every recorded preflight field, reopens
the P3 authority, verifies the V010 manifest and command entry, recomputes the
complete source-input closure, and verifies the final bundle path, hash, and
byte count.

Entry:

```powershell
<OPENKK_ROOT>\.venv\Scripts\python.exe `
  tools/clothing-sb3-packer/deps/KKCharaTutorialClothingBuilderV010\run_p4_tutorial_v010.py `
  validate --job <new-versioned-v010-job.json>
```

This release does not run or authorize P5, packaging, or deployment.
`productionAuthority` remains false.
