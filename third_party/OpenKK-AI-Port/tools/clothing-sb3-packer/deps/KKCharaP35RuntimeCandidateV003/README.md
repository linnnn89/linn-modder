# P3.5 runtime candidate V002

New public candidate producer; V001 files and pinned historical receipts remain
unchanged. This is technical export, not P3/game visual acceptance. No source
Blend is saved. The immutable geometry, skin and evaluation primitives still
own the single `globalScale=0.01` output boundary and two fresh FBX imports.

## Explicit slot policies

Intake accepts `kkchara.p35-runtime-candidate-intake.v2` or legacy `.v1`.
Both pinned `sources.normal` and `sources.half` retain the existing source ABI.
The shared half source pins can be validated even when no half geometry is used.

```json
{
  "id": "garment", "makerCategory": 107, "makerSlot": "co_bra",
  "normalObjects": ["CurrentNormalObject"],
  "halfObjects": ["ExistingHalfObject"],
  "relation": "TOPOLOGY_CHANGED",
  "halfWeightPolicy": "REUSE_NORMAL_VERTEX_MAP",
  "statePolicy": "NORMAL_AND_HALF",
  "slotAssignmentPreservesSourceGarmentIdentity": true
}
```

- `REUSE_NORMAL_VERTEX_MAP`: both real source states remain unmodified and each
  fresh export validates its own skin. Different source renderer counts and a
  half source palette not contained in the normal exported palette are allowed.
  Actual complete source rig paths, parents and rest matrices must still agree
  within `0.001`. P4 **must** later map normal weights through UV/control-point
  evidence; this producer neither fabricates that mapping nor claims final
  runtime bindpose compatibility.
- Omitted policy, or `EXPLICIT_INDEPENDENT_HALF`: preserve V001 strict source
  renderer count, half palette subset, rest and bindpose checks. No automatic
  relaxation based on a failed export.
- `relation=IDENTICAL_GEOMETRY_WEIGHTS_TRANSFORMS` for dual-state slots still
  checks geometry, transform, topology, weights, palette, bindposes, material
  slots and material-source fingerprint before any normal-FBX reuse.
- `statePolicy=ON_OFF_ONLY`: export the normal source selection once, including
  multiple source objects joined into the same slot. Do not open/evaluate/export
  the half source for that slot. `halfObjects` may remain a legacy placeholder
  and is not selected. Preserve downstream `normal` and `half` fields, with
  `half` an explicit normal-source alias, `reusedNormal=true`, `onOffOnly=true`.
  This creates no second equipped item or half-off runtime state. In a mixed
  intake, only real dual-state slots evaluate the shared half source.

## Output ABI

- Receipt: `kkchara.p35-runtime-candidate-receipt.v2`.
- Terminal: `PASS_P35_RUNTIME_CANDIDATE_TECHNICAL_NOT_VISUALLY_ACCEPTED_V002`.
- Each slot records `statePolicy`, `halfWeightPolicy`, `onOffOnly`, actual normal
  and half export/alias pins, and a pinned state map.
- Source inventory: `kkchara.p35-candidate-source-inventory.v2`; its
  `states.half` omits ON_OFF_ONLY slots, rather than inventing half snapshots.
- Normal-weight map: `kkchara.p35-candidate-state-map.v2`, `runtimeRig=normal`,
  `requiredP4Policy=REUSE_NORMAL_VERTEX_MAP`, real normal/half topology and weight
  fingerprints, `runtimeBindposeValidated=false`. It deliberately omits
  `halfToNormalPaletteIndices`; half source skin is only geometry fresh-import
  validation authority, not the final runtime skin.
- ON_OFF_ONLY map: `.v2`, `requiredP4Policy=ON_OFF_ONLY`, real normal-to-normal
  identity palette indices, `halfSourceRead=false`, `halfSourceExported=false`.
- Legacy independent half keeps the strict `.v1` state map and its proved subset
  indices. The V002 envelope does not weaken that path.
- `tool` remains six pins: runner, contract, blenderEntry in V002, plus unchanged
  geometryPrimitive, skinPrimitive and evaluationPrimitive.

`productionAuthority=false`, `p3FinalVisualAccepted=false`, `deployed=false`
remain mandatory. Downstream consumers must explicitly understand V002 and
honor `requiredP4Policy`; do not rename the receipt to V001 or pretend a source
half skin passed P4 runtime mapping.

## Run and tests

```text
python run_candidate.py --intake <absolute intake> --output <new directory> --blender <Blender.exe> --authorize-runtime-test --slots garment
python -m unittest discover -s . -p "test_*.py" -v
```

The public runner uses `--background --factory-startup --disable-autoexec` and
`--python-exit-code 1`. `--root-closure` retains the explicit output-only ancestor
contract. Source and output restrictions remain unchanged. Unit tests exercise
policy/planning only; a real Blender/export qualification must be recorded
separately and does not confer game acceptance.
# Normal-only garment attachments

For independent half-state weights, a dual-state `TOPOLOGY_CHANGED` slot may declare `normalOnlyObjects`. These must be distinct selected normal object names absent from half; all retained object names and order must agree across states. Their half omission is recorded in the receipt. Full-source rig/rest, retained half palettes and fresh export checks remain mandatory. Without this explicit declaration, different source object counts still fail.
