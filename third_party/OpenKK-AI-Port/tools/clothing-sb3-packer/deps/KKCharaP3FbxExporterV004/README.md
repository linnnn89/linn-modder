# KKChara P3 FBX Exporter V004

This is the generic, fail-closed P3.5 producer for a frozen, accepted Blender
source entering the tutorial P4 builders.  Project conversations provide a job;
they do not rewrite this tool or hand-author PASS evidence.

## Production entry

```powershell
& '<OPENKK_ROOT>\.venv\Scripts\python.exe' `
  'tools/clothing-sb3-packer/deps/KKCharaP3FbxExporterV004\run_p3_fbx_export_r003.py' `
  --job '<new-v004-job.json>' `
  --blender 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe'
```

Production mode verifies the adjacent READY release manifest and pins the exact
runner, Blender exporter, contract module, JSON schema, Blender binary, and
immutable V001 plus V004 R001 evidence cores across every Blender subprocess.
The production manifest is `release-manifest-v003.json`; R001/R002 remain historical
and are not the default for new work. `--release-regression` is reserved for new
tool-version regressions below this tool's own `regression` directory.

Release evidence has two non-circular layers. The READY manifest pins the
pre-signing `R003_RELEASE_REGRESSION` batch. A later ordinary production receipt
then pins the exact READY manifest hash and reports `release=R003`; the manifest
must not point back to that receipt because doing so would create a mutable hash
cycle. R003 was checked with all three V004 suites (base/R001 core, R002 hidden
source, and R003 LOCAL_ROOT): `43 passed`.

## Generic inputs

One job may declare multiple immutable `sourceAuthorities`, slots, renderers,
materials, and normal/half-off state groups.  Nothing is hard-coded to Exusiai,
an object name, a collection name, or a material.  Each source must provide:

- exact `.blend` path and SHA-256;
- an existing P3 acceptance JSON, its exact original status, and a JSON pointer
  resolving to the declared source SHA-256;
- a body-reference collection used only for scale diagnostics.

Each renderer declares the exact source objects it owns.  If an accepted P3
review collection contains several slots, V004 links only those declared objects
into a transient in-memory collection.  The frozen source is never resaved.

The READY R003 production scope adds audited `ACCESSORY_STATIC`,
`ACCESSORY_RIGID_DYNAMIC`, `ACCESSORY_SKINNED_DYNAMIC`, and `ACCESSORY_HAIR`
LOCAL_ROOT routes to `CLOTHES` and `ACCESSORY_CLOTHES`. A LOCAL_ROOT job must
declare the P3 `sourcePlacementAnchorName` separately from the native Maker
`makerParentAnchor` (`a_n_*`). The P3 source-anchor inverse is never a P4
payload-root rebase; P4 V014 owns the native Maker-anchor inverse.
`ACCESSORY_STATIC` means the contract's minimal local SMR form; a true unskinned
MeshRenderer is not silently converted.

Each LOCAL_ROOT runtime-parent authority embeds one desired-rest row per
Renderer: the SB3 row-vector world matrix, accepted-world geometry fingerprint,
rig/palette/positive-weight/topology fingerprints, and its exact R003 producer
hash. P4 must prove reconstructed runtime world against those rows; an SB3
static preview alone is not acceptance.

## Saved-hidden source evaluation

R002 establishes a visible, evaluated in-memory dependency-graph state before
capturing any source matrix, world vertex, bounds, body-reference, rig-rest, or
runtime-parent authority. It includes the declared meshes, their one rig, body
reference and parent closure, never saves those visibility changes, and requires
preflight and export in separate Blender processes to produce the same signed
authority snapshot. Hidden state saved in a Blend is therefore not allowed to
become a stale source baseline.

## Scale and orientation

- Source model/object scale is not mutated.
- A private export-preparation copy receives the matrix basis conversion.
- The only size boundary is FBX `globalScale=0.01`.
- There is no post-FBX x100/x0.01 compensation.
- FBX fresh import already returns bone rest/bind matrices in the preparation
  coordinate domain; V004 must not multiply those matrices by 100 again.

## State contract

`FULL_UPPER_OUTFIT` is always `co_top`; `TIGHT_PANTS` and skirts/bottoms are
`co_bot`; only actual underwear is `co_shorts`.

Normal/half-off defaults to one normal rig and unchanged reused weights.  The
default gate requires equal rig-rest, ordered palette, topology, and positive
weight fingerprints.  Different topology/weights require a separate,
user-accepted `EXPLICIT_INDEPENDENT_ACCEPTED_P3` receipt that pins the observed
normal and half-off facts.  V004 never invents that acceptance.

## Material source authority

Every submesh needs an explicit semantic material binding and a real
`KKLIVE_MATERIAL_CANONICAL_V003_SHA256` source authority.  Generate those values
with the generic read-only producer:

```text
<OPENKK_ROOT>/tools\KKCharaMaterialSourceAuthorityV003
```

Its production unit is one immutable Unity3D source bundle plus any number of
materials; use separate versioned jobs for different source bundles.  Placeholder
hashes and PathID-only V2 records are invalid.

`materialBindings` describe effective submeshes, not every Blender material
slot. A material slot used by zero polygons is removed by export preparation;
omit it from the job and renumber all remaining bindings contiguously in their
post-removal order. The exporter still fails closed on any name/order mismatch.

## FBX bone representation

R002 keeps the global matrix gate at `0.0005`. Complex thin auxiliary bones may
be re-expressed by FBX as a different local orthonormal basis with the inverse
change in bindpose. Fresh-import validation therefore requires exact path,
parent, palette, weights, topology and material order; the established FBX
linear/translation serialization limits; and an `absoluteRest × bindpose`
physical closure below `0.0005`. Both fresh imports must still have exactly the
same raw renderer authority. No axis, scale, rest-pose, bindpose or post-FBX
compensation is applied.

## Outputs and unique gates

For each slot the only closed PASS is:

```text
PASS_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V004
```

For the batch the only closed PASS is:

```text
PASS_P3_TO_P4_DEPLOYMENT_FBX_BATCH_V004
```

Rich paths and hashes are written to a non-PASS delivery receipt.  The slot and
batch PASS JSON files remain exactly re-readable by the V004 validator.  Any
failure leaves its versioned partial output quarantined; the next run uses a new
job/output version.

V004 authorizes only the recorded FBX and handoff authorities to enter P4.  It
does not authorize P5, packaging, deployment, card edits, or Headmod edits.
