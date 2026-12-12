# Head binding inspection and narrow patch V001

Compile independently with `build_plugin.ps1`. Read-only inspection:

```powershell
.\inspect.ps1 -Bundle E:\work\head.unity3d -Report E:\work\inspection.json
```

The inspection exports the complete actual field trees of `ChaForegroundComponent`, `FaceBlendShape`, and `SetRenderQueue_Custom`, actual pointer targets, every GameObject's component IDs, and all Mesh channel names with global indices. `lstSrqcEyes` contains pointers to `SetRenderQueue_Custom` components, while `FBSTarget.ObjTarget` contains GameObject pointers.

## Patch recipe contract

- `schema`: `kkchara.head-bindings-patch.v1`.
- `sourceBundle`: absolute baseline bundle path.
- `mainRoot`: host GameObject name (`p_cf_head_00` for these inputs).
- `foregroundEyes`: a nonempty ordered list of GameObject names. Each resolves to its existing unique `SetRenderQueue_Custom` component. Repeated entries are preserved; nine is the Exusiai recipe, not a universal count.
- `controllers`: exactly one declaration each for `EyebrowCtrl`, `EyesCtrl`, `MouthCtrl`.
- Each controller has `name`, positive `patternCount`, and nonempty `targets` in the required target order. Counts come from the recipe; all target tables must match its declared pattern count.
- Each target has `gameObject` and `mode`: `preserve`, `mapped`, or `disabled`.
- `preserve` retains the original target and its complete original table. Do not supply `patterns`.
- `mapped` retains the original target and replaces its table with `patterns`, whose length equals controller `patternCount`. Each row is `{ "close": "exact.channel.name", "open": "exact.channel.name" }`. JSON `null` explicitly writes `-1`. Non-null names must resolve uniquely to that GameObject's Mesh global channel index.
- `disabled` explicitly names an existing controller target with a valid GameObject/SMR/Mesh to use as a no-op placeholder. Its table has exactly `patternCount` rows, all signed `Close=-1`, `Open=-1`; do not supply `patterns`. No target or fallback is guessed.
- Every original target must appear exactly once as `preserve` or `mapped`; disabled placeholders do not replace the original noseline target.

For an existing GameObject/SMR/Mesh that is not yet a controller target, use `mode: "mapped"` with `templateTarget: "<existing target in this controller>"` and the complete named `patterns` table. This explicitly clones only the serialized target record structure, replaces its GameObject reference, and resolves all channels against the new target's own Mesh. It does not copy the template's numeric indices. The new target must not already exist; the template must resolve uniquely in the original controller. Empty templates, preserve/disabled additions, duplicates, missing channels and removal of any original target are rejected. Existing recipes without templateTarget retain their previous behavior.

All references and mappings are resolved before the two arrays are committed. No GameObject, component, mesh or channel is created. The plugin compares all other component records and rejects changes outside the two authorized MonoBehaviours.

Plugin entry points:

```text
PatchHeadBindingsV001(parser, recipePath, reportPath)
AuditHeadBindingsV001(parser, baseline, recipePath, reportPath)
InspectHeadBindingsV001(parser, reportPath)
InspectMizukiEyeDeltasV001(parser, reportPath)
```

The patch is in-memory only. A separate caller may use the accepted V001 `SaveHeadV001` after an approved recipe; reopen the saved file in a new process and call the audit with the original baseline. The audit constructs the expected recipe-only changes in its baseline parser and compares every serialized component against the reopened result. Successful statuses are `PATCHED_HEAD_BINDINGS_V001` and `PASS_HEAD_BINDINGS_V001`.

No final recipe is supplied by this tool. The exported Mizuki numerical report confirms that its `f33`–`f38` position deltas differ from `f21_special`; its Eyes controller has 28 rows, not 35. Those observations do not decide the character's final mapping.

Use `../KKCharaHeadSb3BuilderV002/Head_SB3.cmd plan/build --stage bindings --job <JSON>`. Supply `outputDirectory`, `outputBundleName` and optionally `sb3Root` for the CLI. The fresh reopen also checks every mesh frame for invalid normal deltas. Any anomalous frame fails the stage. The JSON report records mesh and channel names, frame and sparse vertex index under `blendShapeDeltaNormals.failures`. [Shared thresholds and writer](../KKCharaHeadSb3BuilderV002/README.md)
