# Unity 5.6.2f1 Editor Scripts for OpenKK-AI-Port

These five C# Unity Editor scripts are original OpenKK-AI-Port authoring helpers used by `tools/clothing-sb3-packer/fast_pipeline_r048/` and `tools/clothing-sb3-packer/deps/KKCharaZipmodAuthoringV001/`.

Because **OpenKK-AI-Port** does not bundle Unity 5.6.2f1, `KoikatsuModdingTools (KMT)`, `ModBoneImplantor.dll`, `kk_shaders.unity3d`, or `ramp.unity3d`, drop these scripts into your local KMT Unity 5.6.2f1 workspace:

## Installation into Your Local KMT Unity 5.6.2f1 Project

1. Create or open your local **Unity 5.6.2f1** Koikatsu modding project (with `KoikatsuModdingTools` and `ModBoneImplantor` installed per `ASSETS_CHECKLIST.md`).
2. Copy the four pipeline bridge scripts into `<UNITY56_PROJECT_DIR>/Assets/FastPipeline/Editor/`:
   - `KKCharaFastUnityBatchV001.cs`
   - `KKCharaQuaternionRoundtripR044.cs`
   - `KKCharaSb3P4UnityPrefabBridgeV008.cs`
   - `KKCharaUnityP5ComponentsBuilderV002.cs`
3. Copy the thumbnail builder script into `<UNITY56_PROJECT_DIR>/Assets/Editor/`:
   - `KKCharaZipmodThumbnailBuilderV001.cs`
4. Set `unity56Exe` and `unity56ProjectDir` in `kkport.config.json` (or `UNITY56_EXE` / `UNITY56_PROJECT_DIR` environment variables).
