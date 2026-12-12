# KKChara ExactMaterial R006R005

R006R005 is a versioned wrapper around the immutable R006R004 ExactMaterial core.
It fixes one SB3Utility 20.3.6 integration defect for `ACCESSORY_V014_R005` inputs:
fresh processes could try to load `ChaAccessoryComponent` through an incomplete
`monoScriptRefs` index before the component had been hydrated.

For an accessory job, every generated target-open SB3 stage now:

1. loads the hash-pinned `KKCharaAccessoryRuntimeV011.dll`;
2. creates the target `Unity3dEditor`;
3. calls `PrehydrateAccessoryMonoBehavioursV004(sourceEditor=unityEditor)`;
4. continues through the unchanged copy, appearance, renderer, cleanup, fingerprint,
   Cull and fresh-reopen audits.

Clothing jobs declare `{"mode":"NONE"}` and receive no script change. The input
authority receipt schema, not a user-supplied route string, decides which mode is legal.

R006R005 requires every `expectedDiagnostics` array to be empty. It does not suppress,
glob-match or downgrade `Failed`, `Warning` or `Error` output. The predecessor diagnostic
classifier and all material/texture/fingerprint/Cull/renderer checks remain unchanged.

Commands:

```powershell
python apply_material_appearance_closure_v003_r006_r005.py <job.json> --validate-only
python apply_material_appearance_closure_v003_r006_r005.py <job.json>
```

This release does not execute P5, package or deployment.
