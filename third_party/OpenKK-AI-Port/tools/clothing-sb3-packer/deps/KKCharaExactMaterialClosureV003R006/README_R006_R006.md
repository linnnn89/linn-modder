# KKChara ExactMaterial R006R006

R006R006 is a versioned wrapper around immutable R006R005. It preserves direct
P4 clothing/accessory behavior and adds one closed P5 handoff:
`kkchara.unity.p5-native-component-output-authority.v5`.

For a P5 authority, the runner independently reopens and verifies the pinned
P4 completion receipt, its bridge job, the bridge report, the original P4
structure authority, the P5 component job/report and the P5 component bundle.
The route is taken only from that closed chain and checked against lifecycle
counts:

- `CLOTHING_V008` requires `monoBehaviourHydrationAuthority={"mode":"NONE"}`;
- `ACCESSORY_V014` requires the hash-pinned V011
  `PrehydrateAccessoryMonoBehavioursV004` authority.

The runner rejects the older information-poor P5 authority v4. It does not
accept a free-form route from the Exact job. R006R005 material, shader, texture,
fingerprint, Cull, renderer, cleanup and fresh-process behavior remains
unchanged, and every SB3 `Failed`, `Warning` or `Error` diagnostic remains
fatal.

Commands remain compatible:

```powershell
python apply_material_appearance_closure_v003_r006_r006.py <job.json> --validate-only
python apply_material_appearance_closure_v003_r006_r006.py <job.json>
```

This release does not run P5, package or deploy by itself.
