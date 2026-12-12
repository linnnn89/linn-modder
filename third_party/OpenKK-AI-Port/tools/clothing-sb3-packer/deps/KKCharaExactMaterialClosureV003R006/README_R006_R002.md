# ExactMaterial R006 receipt compatibility R002

This versioned compatibility entry adds native support for both authority receipt encodings without changing the material algorithm, plugin, schema, project data, or existing R006 release:

- legacy scalar fields: `finalBundle: <path>` plus `finalBundleSha256: <sha256>`;
- V014 structured identity: `finalBundle: {path, bytes, sha256}`.

The structured form requires an exact path, SHA-256, and—when present—byte count match. A simultaneous top-level hash is allowed only when it exactly equals the nested hash; conflicting identities fail closed. Both forms still have to identify the job's exact `inputBundle`, whose bytes are independently hashed by the runner.

Supported entry:

```text
tools/clothing-sb3-packer/deps/KKCharaExactMaterialClosureV003R006\apply_material_appearance_closure_v003_r006_r002.py
```

The entry pins and delegates the unchanged R006 material implementation, exposes the resolved receipt format in preflight/result evidence, and retains all R006 semantic, Cull, shader-closure, renderer-slot, diagnostic, fresh-open, and output-isolation gates.

This release is `READY_FOR_VERSIONED_PROJECT_REGRESSION` only. It does not run the referenced project job, authorize P5, package, deploy, modify a model or weights, or promote production authority.
