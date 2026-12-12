# KKChara Headmod Zipmod Controller V002

Current directory revision: `release-manifest-v002-openkk-r001.json`. Final installation is confined to `<gameRoot>/mods/openkk/` or a character subdirectory. Omitted `deployment.targetDirectory` defaults to that root; authorization must name the resolved target. Existing jobs pointing elsewhere must be copied to a new deployment job/config before use. Package staging and identity remain unchanged.

V002 is a thin Head Type adapter over the same immutable
`KKCharaZipmodAuthoringV001` public build and deployment entries used by the
validated clothing route.  It does not implement zip writing, installed-mod
collision scanning, Unity thumbnail building, SB3 fresh-open probing, process
gates, or atomic deployment itself.

The V001 adapter proved that a category-100 package could be built and loaded,
but it hard-coded the Head Type runtime row.  That allowed a native-ABI-only
H09/H10 candidate to be packaged even when its visible renderer, FBS and eye
composition policy had not been proved.  V002 closes that semantic gap.

## Required handoff

Every V002 job must pin a `kkchara.headmod-runtime-packaging-handoff.v1`
document produced by a qualified Headmod builder.  The handoff must pin:

- the exact candidate Unity3D;
- a complete renderer-plan audit;
- an expression/FBS audit;
- an eye-layer audit;
- the exact category-100 list fields and the SB3 probes that prove those assets
  exist in the candidate;
- `packageAllowed=true`, while deployment/runtime/visual acceptance remain
  false.

The adapter derives `ShapeAnime`, material and texture fields only from that
handoff.  It refuses a missing or partial handoff; it cannot promote the old
native-ABI-only receipt.

## Public entries

```powershell
& '<OPENKK_ROOT>\.venv\Scripts\python.exe' `
  'tools/headmod-sb3-packer/KKCharaHeadmodZipmodControllerV002\build_headmod_zipmod_v002.py' `
  '<versioned-v002-job.json>'

& '<OPENKK_ROOT>\.venv\Scripts\python.exe' `
  'tools/headmod-sb3-packer/KKCharaHeadmodZipmodControllerV002\deploy_headmod_zipmod_v002.py' `
  '<same-job.json>' '<exact-hash-v002-authorization.json>'
```

Building never deploys.  Deployment delegates directly to the pinned
`KKCharaZipmodAuthoringV001/deploy_zipmod.py` process-gated atomic installer.
It does not launch Koikatu, change a card, or claim runtime or visual success.

