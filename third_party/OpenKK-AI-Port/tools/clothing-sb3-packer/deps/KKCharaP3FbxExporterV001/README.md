# KKChara P3 FBX Exporter V001

This is the canonical general builder for the post-P3, pre-P4 deployment-FBX boundary.

The normative process contract is `<OPENKK_ROOT>\Standard_process\身体或其他模型制作方法\P3_后置部署模型FBX通用构建与P4交接合同_V003.md`. Read it completely before creating a project job.

## Entrypoint

```powershell
<OPENKK_ROOT>\.venv\Scripts\python.exe `
  tools/clothing-sb3-packer/deps/KKCharaP3FbxExporterV001\run_p3_fbx_export.py `
  --job <OPENKK_ROOT>\projects\<project>\20-clothing\<version>\p3-fbx-export-job.json
```

Do not copy or modify the builder during an ordinary project run. Create only a project-specific job and a new, absent `outputRoot`.

## Supported routes

- `CLOTHES` and `ACCESSORY_CLOTHES`: `CF_J_ROOT`, joined `M_Body`, `rendererHostMatrixMode=MATCH_ARMATURE_WORLD`.
- Skinned local accessories and hair accessories: `LOCAL_ROOT`, one ImportedMesh per declared source renderer, `rendererHostMatrixMode=IDENTITY`.

The builder intentionally does not convert a body-weighted clothes-like accessory into an ordinary local accessory. That decision belongs to P3 authority.

## Fixed boundary

- The accepted source Blend is SHA-256 verified and never saved or scaled.
- The export-preparation copy uses explicit matrix-basis conversion. It does not call global object rotation or Apply Location.
- Source-to-preparation world vertices and full bounds (`min`, `max`, `center`, `size`) must remain invariant.
- FBX uses exactly one `global_scale=0.01` boundary, `-Z Forward / Y Up`, no leaf bones, and no animation.
- Two independent fresh imports must reproduce full bounds position, renderer/armature matrices, topology, materials, palette, bindposes, and weight gates.
- Any drift returns `FAILED_P3_EXPORT_SCALE_OR_AXIS`; P4 remains closed.

## Required job evidence

Use `p3-fbx-export-job.schema.v1.json`. Expected mesh, positive-bone, and closure counts are mandatory and must come from the accepted P3 inventory, not from a donor. `forbiddenNameTokens` is project-specific. Excluded scope must be declared explicitly.

Each passing slot ends with `PASS_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V003`. The batch ends with `PASS_P3_TO_P4_DEPLOYMENT_FBX_BATCH_V003`. These statuses authorize P4.1 only.
