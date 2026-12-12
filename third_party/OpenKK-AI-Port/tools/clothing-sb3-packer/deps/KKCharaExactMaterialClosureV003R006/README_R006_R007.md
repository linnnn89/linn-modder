# ExactMaterial R006R007

R006R007 removes the last pre-component PathID prediction from the P5 clothing route.

For `CLOTHING_V008`, the appearance job must carry a closed pin named
`postComponentDiagnosticsAuthority`. That authority is produced only after the native Unity P5
component bundle exists. R006R007 verifies its producer release, input bundle identity,
MonoScript identities and counts against the P5 component report, two-fresh-process evidence,
and exact native SB3 diagnostic lines. It then requires `expectedDiagnostics` to equal the fixed
ExactMaterial schedule derived from those current lines: copy/stage zero, bind once, cleanup
twice, audit once.

For `ACCESSORY_V014`, the R006R006 material behavior is reused unchanged: V011 prehydration is
required and every expected diagnostic array remains empty. The returned audit is explicitly
upgraded to the R006R007 compatibility identity and records
`diagnosticsDerivedAfterNativeComponents=false` and `oldPathIdsReused=false`; no diagnostic seed
is accepted for this route.

No historical PathID is accepted as an input, no diagnostic category is downgraded, and any
unclassified warning/error remains fatal.
