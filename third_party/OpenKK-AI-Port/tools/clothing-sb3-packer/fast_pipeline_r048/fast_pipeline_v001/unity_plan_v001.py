from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .util import atomic_json_new, atomic_write_new, read_json, sha256_file
from .contracts import _validate_p5_authority


UNITY_PROJECT = Path(__file__).resolve().parents[1] / "unity-project"
BRIDGE_SOURCE = UNITY_PROJECT / "Assets/FastPipeline/Editor/KKCharaSb3P4UnityPrefabBridgeV008.cs"
P5_SOURCE = UNITY_PROJECT / "Assets/FastPipeline/Editor/KKCharaUnityP5ComponentsBuilderV002.cs"
IMPLANT_ASSET = UNITY_PROJECT / "Assets/Runtime/ModBoneImplantor.dll"
DYNAMIC_ASSET = UNITY_PROJECT / "Assets/Scripts/DynamicBone.cs"
COLLIDER_ASSET = UNITY_PROJECT / "Assets/Scripts/DynamicBoneCollider.cs"


def _safe_asset(value: str) -> str:
    result = re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_")
    return result[:64] or "slot"


def _unity_asset_tokens(run_token: str, slot_id: str, ordinal: int) -> tuple[str, str]:
    """Bound generated Unity asset paths below legacy Mono/.NET MAX_PATH."""
    run_digest = hashlib.sha256(run_token.encode("utf-8")).hexdigest()[:12]
    slot_digest = hashlib.sha256(
        (run_token + "\0" + slot_id + "\0" + str(ordinal)).encode("utf-8")
    ).hexdigest()[:8]
    readable = _safe_asset(slot_id)[:20]
    return "r_" + run_digest, f"s{ordinal:03d}_{readable}_{slot_digest}"


def _root_and_counts(slot: dict[str, Any], p4_document: dict[str, Any], p5_seed: dict[str, Any]) -> dict[str, Any]:
    if p4_document.get("schema", "").startswith("kkchara.kklive.p4-accessory-job"):
        items = p4_document["items"]
        if len(items) != 1:
            raise ValueError("Fast V001 requires one accessory root per Maker slot")
        item = items[0]
        return {
            "expectedRootName": item["targetRootName"],
            "expectedRendererCount": len(item["renderers"]),
            # Bridge V008 consumes this freshly completed SB3 P4 bundle, not a
            # historical P5 review prefab. Count its serialized object graph;
            # the current accepted Bridge/P5 ABI contains zero Animators.
            "expectedAnimatorCount": 0,
            "expectedChaClothesCount": 0,
            "expectedChaAccessoryCount": 1,
            "expectedChaCustomHairCount": 1 if item["lifecycle"].get("requireChaCustomHair") else 0,
            "expectedRendNormal01Count": 0,
            "expectedRendNormal02Count": 0,
        }
    contract = p4_document.get("contract", {})
    renderers = contract.get("renderers", [])
    if not isinstance(renderers, list) or not renderers:
        renderers = p4_document.get("slot", {}).get("rendererMappings", [])
    if not isinstance(renderers, list):
        renderers = []
    normal = sum(1 for row in renderers if row.get("stateField") == "rendNormal01")
    half = sum(1 for row in renderers if row.get("stateField") == "rendNormal02")
    root = p4_document.get("slot", {}).get("templateRootName") or p5_seed.get("expectedRootName")
    return {
        "expectedRootName": root,
        "expectedRendererCount": len(renderers) or int(p5_seed["expectedRendererCount"]),
        "expectedAnimatorCount": 0,
        "expectedChaClothesCount": 1,
        "expectedChaAccessoryCount": 0,
        "expectedChaCustomHairCount": 0,
        "expectedRendNormal01Count": normal if renderers else int(p5_seed.get("expectedRendNormal01Count", 1)),
        "expectedRendNormal02Count": half if renderers else int(p5_seed.get("expectedRendNormal02Count", 0)),
    }


def prepare_unity_batch(
    *, document: dict[str, Any], p4_documents: dict[str, dict[str, Any]], p4_bundles: dict[str, Path],
    final_bundles: dict[str, Path], temp_root: Path, run_token: str,
    package_identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    for required in (BRIDGE_SOURCE, P5_SOURCE, IMPLANT_ASSET, DYNAMIC_ASSET, COLLIDER_ASSET):
        if not required.is_file():
            raise FileNotFoundError(required)
    jobs_root = temp_root / "unity-jobs"
    jobs_root.mkdir(parents=True, exist_ok=True)
    empty_implants = jobs_root / "self-contained-no-implants-v001.tsv"
    empty_dynamics = jobs_root / "self-contained-no-dynamics-v001.json"
    atomic_write_new(empty_implants, b"")
    atomic_json_new(empty_dynamics, {"schema": "kkchara.p5-dynamic-plan.v2", "dynamicBones": []})
    reports_root = temp_root / "reports" / "unity"
    reports_root.mkdir(parents=True, exist_ok=True)
    slots_manifest: list[dict[str, Any]] = []
    patch_lines = ["# template\truntime\tinput\ttoken"]
    post_patch_lines = ["# template\truntime\tcomponentJob\tcomponentToken\tbundle\tbundleToken"]
    raw_bundles: dict[str, Path] = {}
    bridge_jobs: dict[str, Path] = {}
    p5_jobs: dict[str, Path] = {}
    p5_normalizations: dict[str, dict[str, Any]] = {}
    post_exact_jobs: dict[str, Path] = {}
    post_exact_reports: dict[str, Path] = {}
    exact_material_mode = document["execution"].get(
        "exactMaterialMode", "FULL_EXACT_V003_R006_R007"
    )
    skip_exact = exact_material_mode == "SKIP_USE_RAW_P5_V001"
    run_asset_token: str | None = None
    for ordinal, slot in enumerate(document["slots"], 1):
        slot_id = slot["id"]
        # Planner entry is also used directly by qualification/candidate paths.
        # Apply the same authority gate before any legacy seed conversion.
        _validate_p5_authority(slot, ordinal - 1)
        current_run_asset_token, token = _unity_asset_tokens(run_token, slot_id, ordinal)
        if run_asset_token is None:
            run_asset_token = current_run_asset_token
        elif run_asset_token != current_run_asset_token:
            raise RuntimeError("Unity run asset token changed within one batch")
        p5_seed = read_json(Path(slot["p5JobSeed"]["path"]))
        if p5_seed.get("schema") != "kkchara.unity.p5-components-job.v2":
            raise ValueError(f"Unsupported P5 seed schema for {slot_id}")
        source_runtime = (
            str(p5_seed.get("rootPolicy", "")),
            int(p5_seed.get("expectedImplantCount", -1)),
            int(p5_seed.get("expectedDynamicBoneCount", -1)),
        )
        declared_runtime = (
            slot["runtime"]["rootPolicy"], slot["runtime"]["implantCount"],
            slot["runtime"]["dynamicBoneCount"],
        )
        if slot["route"] == "LOCAL_ROOT_ACCESSORY" and source_runtime != declared_runtime:
            normalization = slot.get("p5Normalization")
            if not isinstance(normalization, dict) or normalization.get("authorized") is not True:
                raise ValueError(f"LOCAL_ROOT P5 semantic normalization lacks public authority: {slot_id}")
            p5_seed.update(
                {
                    "rootPolicy": "SELF_CONTAINED_NO_IMPLANTS",
                    "implantMappingTsv": str(empty_implants),
                    "implantMappingSha256": sha256_file(empty_implants),
                    "dynamicPlanJson": str(empty_dynamics),
                    "dynamicPlanSha256": sha256_file(empty_dynamics),
                    "expectedImplantCount": 0,
                    "expectedDynamicBoneCount": 0,
                }
            )
            p5_normalizations[slot_id] = {
                "source": source_runtime,
                "target": declared_runtime,
                "authority": normalization,
            }
        runtime = slot["runtime"]
        expected_runtime = (
            str(p5_seed.get("rootPolicy", "")),
            int(p5_seed.get("expectedImplantCount", -1)),
            int(p5_seed.get("expectedDynamicBoneCount", -1)),
        )
        declared_runtime = (runtime["rootPolicy"], runtime["implantCount"], runtime["dynamicBoneCount"])
        if declared_runtime != expected_runtime:
            raise ValueError(
                f"P5 seed/runtime authority mismatch for {slot_id}: "
                f"declared={declared_runtime!r} seed={expected_runtime!r}"
            )
        counts = _root_and_counts(slot, p4_documents[slot_id], p5_seed)
        if slot["route"] == "LOCAL_ROOT_ACCESSORY":
            if p5_seed.get("rootPolicy") != "SELF_CONTAINED_NO_IMPLANTS" or int(p5_seed.get("expectedImplantCount", -1)) != 0:
                raise ValueError(f"LOCAL_ROOT slot {slot_id} must use SELF_CONTAINED_NO_IMPLANTS")
            # No BoneImplantProcess does not mean no DynamicBone. The pinned
            # N_move-local plan is passed intact into P5 and its fresh audits.
        generated_base = f"Assets/FastPipelineGenerated/{run_asset_token}/{token}"
        bridge_folder = generated_base + "/Bridge"
        bridge_prefab = bridge_folder + "/" + _safe_asset(counts["expectedRootName"]) + ".prefab"
        bridge_output = temp_root / "unity" / "bridge" / slot_id
        p4_hash_token = "__FAST_P4_SHA256_" + str(ordinal) + "__"
        bridge_template = jobs_root / f"{ordinal:03d}-{token}-bridge.template.json"
        bridge_runtime = jobs_root / f"{ordinal:03d}-{token}-bridge.runtime.json"
        bridge_job = {
            "schema": "kkchara.sb3-p4-unity-prefab-bridge-job.v2",
            "stage": "P4.2_TO_P5_PREFAB_BRIDGE",
            "status": "PREPARED_FAST_PIPELINE_V001",
            "unityExe": document["tools"]["unityExe"],
            "unityProject": str(UNITY_PROJECT),
            "builderSource": str(BRIDGE_SOURCE),
            "builderSourceSha256": sha256_file(BRIDGE_SOURCE),
            "inputBundle": str(p4_bundles[slot_id]),
            "inputBundleSha256": p4_hash_token,
            **counts,
            "generatedAssetFolder": bridge_folder,
            "outputPrefabAsset": bridge_prefab,
            "outputRoot": str(bridge_output),
            "probeBundleFileName": token + "_bridge_probe.unity3d",
            "reportPath": str(reports_root / f"{ordinal:03d}-{token}-bridge.json"),
            "unityLogPath": str(reports_root / f"{ordinal:03d}-{token}-bridge-unused.log"),
            "packageAllowed": False,
            "deployAllowed": False,
        }
        atomic_json_new(bridge_template, bridge_job)
        patch_lines.append("\t".join((str(bridge_template), str(bridge_runtime), str(p4_bundles[slot_id]), p4_hash_token)))
        bridge_jobs[slot_id] = bridge_runtime

        p5_template = jobs_root / f"{ordinal:03d}-{token}-p5.template.json"
        p5_runtime = jobs_root / f"{ordinal:03d}-{token}-p5.runtime.json"
        p5_hash_token = "__FAST_P5_PREFAB_SHA256_" + str(ordinal) + "__"
        p5 = copy.deepcopy(p5_seed)
        if p4_documents[slot_id].get("candidateAuthority", {}).get("skinV002", {}).get("affineAuxiliaryHelpers"):
            from .native_aux_affine_v005 import apply_implant_override
            p5 = apply_implant_override(p5, p4_documents[slot_id])
        p5_folder = generated_base + "/P5"
        p5_output = temp_root / "unity" / "p5" / slot_id
        bundle_relative = "abdata/" + slot["maker"]["mainAB"].replace("\\", "/").strip("/")
        p5.update(
            {
                "unityExe": document["tools"]["unityExe"],
                "unityProject": str(UNITY_PROJECT),
                "builderSource": str(P5_SOURCE),
                "builderSourceSha256": sha256_file(P5_SOURCE),
                "inputPrefabAsset": bridge_prefab,
                "inputPrefabSha256": p5_hash_token,
                "implantSchemaAssemblyAsset": "Assets/Runtime/ModBoneImplantor.dll",
                "implantSchemaAssemblySha256": sha256_file(IMPLANT_ASSET),
                "dynamicBoneSchemaAsset": "Assets/Scripts/DynamicBone.cs",
                "dynamicBoneSchemaSha256": sha256_file(DYNAMIC_ASSET),
                "dynamicBoneColliderSchemaAsset": "Assets/Scripts/DynamicBoneCollider.cs",
                "dynamicBoneColliderSchemaSha256": sha256_file(COLLIDER_ASSET),
                "expectedRootName": counts["expectedRootName"],
                "expectedRendererCount": counts["expectedRendererCount"],
                "expectedAnimatorCount": counts["expectedAnimatorCount"],
                "expectedChaClothesCount": counts["expectedChaClothesCount"],
                "expectedChaAccessoryCount": counts["expectedChaAccessoryCount"],
                "expectedChaCustomHairCount": counts["expectedChaCustomHairCount"],
                "generatedAssetFolder": p5_folder,
                "outputPrefabAsset": p5_folder + "/" + _safe_asset(counts["expectedRootName"]) + ".prefab",
                "outputRoot": str(p5_output),
                "bundleRelativePath": bundle_relative,
                "reportPath": str(reports_root / f"{ordinal:03d}-{token}-p5.json"),
                "unityLogPath": str(reports_root / f"{ordinal:03d}-{token}-p5-unused.log"),
                "packageAllowed": False,
                "deployAllowed": False,
            }
        )
        atomic_json_new(p5_template, p5)
        p5_jobs[slot_id] = p5_runtime
        raw_bundles[slot_id] = p5_output / bundle_relative

        post_runtime: Path | None = None
        if not skip_exact:
            post_template = jobs_root / f"{ordinal:03d}-{token}-post-exact.template.json"
            post_runtime = jobs_root / f"{ordinal:03d}-{token}-post-exact.runtime.json"
            post_report = reports_root / f"{ordinal:03d}-{token}-post-exact.json"
            component_hash_token = "__FAST_COMPONENT_JOB_SHA256_" + str(ordinal) + "__"
            final_hash_token = "__FAST_FINAL_BUNDLE_SHA256_" + str(ordinal) + "__"
            post_job = {
                "schema": "kkchara.unity.p5-post-exact-components-job.v4",
                "componentJobPath": str(p5_runtime),
                "componentJobSha256": component_hash_token,
                "bundlePath": str(final_bundles[slot_id]),
                "bundleSha256": final_hash_token,
                "reportPath": str(post_report),
            }
            atomic_json_new(post_template, post_job)
            post_patch_lines.append(
                "\t".join(
                    (
                        str(post_template), str(post_runtime), str(p5_runtime), component_hash_token,
                        str(final_bundles[slot_id]), final_hash_token,
                    )
                )
            )
            post_exact_jobs[slot_id] = post_runtime
            post_exact_reports[slot_id] = post_report
        slots_manifest.append(
            {
                "id": slot_id,
                "bridgeJob": str(bridge_runtime),
                "p5JobTemplate": str(p5_template),
                "p5JobRuntime": str(p5_runtime),
                "p5InputPrefabAsset": bridge_prefab,
                "p5InputHashToken": p5_hash_token,
                "postExactJob": "" if post_runtime is None else str(post_runtime),
                "cleanupAssetFolders": [generated_base],
            }
        )
    patch_path = jobs_root / "bridge-runtime-hash-patches.tsv"
    atomic_write_new(patch_path, ("\n".join(patch_lines) + "\n").encode("utf-8"))
    post_patch_path = jobs_root / "post-exact-runtime-hash-patches.tsv"
    atomic_write_new(post_patch_path, ("\n".join(post_patch_lines) + "\n").encode("utf-8"))
    manifest_path = jobs_root / "unity-batch-manifest-v001.json"
    batch_report = reports_root / "unity-batch-report-v001.json"
    ready_path = jobs_root / "unity-raw-p5-ready-v001.txt"
    finalize_request_path = jobs_root / "unity-finalize-request-v001.txt"
    thumbnail_bundle: Path | None = None
    thumbnail_manifest: dict[str, Any] = {
        "thumbnailSource": "",
        "thumbnailAssetName": "",
        "thumbnailAssetPath": "",
        "thumbnailBundleName": "",
        "thumbnailOutputDirectory": "",
    }
    preview = document.get("identity", {}).get("preview")
    if preview is not None:
        if package_identity is None:
            raise ValueError("Resolved package identity is required to build the Maker thumbnail")
        asset_stem = str(package_identity["assetStem"])
        if _safe_asset(asset_stem) != asset_stem:
            raise ValueError(f"Resolved assetStem is unsafe for a Unity thumbnail: {asset_stem!r}")
        source = Path(preview["path"])
        extension = source.suffix.casefold()
        if extension not in {".png", ".jpg", ".jpeg", ".tga"}:
            raise ValueError(f"Unsupported Maker thumbnail source extension: {extension}")
        asset_name = asset_stem + "_thumb"
        bundle_name = asset_name + ".unity3d"
        thumbnail_output = temp_root / "unity" / "thumbnail"
        thumbnail_bundle = thumbnail_output / bundle_name
        thumbnail_manifest = {
            "thumbnailSource": str(source),
            "thumbnailAssetName": asset_name,
            "thumbnailAssetPath": (
                f"Assets/FastPipelineGenerated/{run_asset_token}/Thumbnail/{asset_name}{extension}"
            ),
            "thumbnailBundleName": bundle_name,
            "thumbnailOutputDirectory": str(thumbnail_output),
        }
    atomic_json_new(
        manifest_path,
        {
            "schema": "kkchara.fast-pipeline.unity-batch.v1",
            "slots": slots_manifest,
            "reportPath": str(batch_report),
            "readyPath": str(ready_path),
            "finalizeRequestPath": str(finalize_request_path),
            "waitTimeoutSeconds": int(document["execution"].get("unityTimeoutSeconds", 900)),
            "exactMaterialMode": exact_material_mode,
            **thumbnail_manifest,
        },
    )
    return {
        "manifest": manifest_path,
        "hashPatchTsv": patch_path,
        "postExactHashPatchTsv": post_patch_path,
        "batchReport": batch_report,
        "readyPath": ready_path,
        "finalizeRequestPath": finalize_request_path,
        "rawBundles": raw_bundles,
        "bridgeJobs": bridge_jobs,
        "p5Jobs": p5_jobs,
        "p5Normalizations": p5_normalizations,
        "postExactJobs": post_exact_jobs,
        "postExactReports": post_exact_reports,
        "exactMaterialMode": exact_material_mode,
        "thumbnailBundle": thumbnail_bundle,
        "processCount": 1,
    }
