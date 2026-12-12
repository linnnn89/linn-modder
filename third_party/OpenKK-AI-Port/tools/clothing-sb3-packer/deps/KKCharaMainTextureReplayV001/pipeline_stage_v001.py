"""Fixed post-material stage called by the candidate fast builder.

Preparation is offline. Runtime application requires either confirmed hot reload
or an explicit materials-only continuation, plus the profile's ME authorization.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil
import time


def _module(name):
    spec = importlib.util.spec_from_file_location("maintex_" + name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


conversion = _module("conversion_v001")
replay = _module("replay_v001")
CONFIG_KEYS = {"enabled", "materialParameters", "conversionManifest", "character", "rendererPrefix",
               "applyInGame", "authorization", "ffmpeg", "disabledReason"}


def _config(profile):
    config = profile.get("postMaterial")
    if config is None:
        return None
    if not isinstance(config, dict) or set(config) - CONFIG_KEYS:
        raise ValueError("Invalid/unknown postMaterial configuration fields")
    if type(config.get("enabled")) is not bool:
        raise ValueError("postMaterial.enabled must be explicitly true or false")
    if not config["enabled"]:
        if not isinstance(config.get("disabledReason"), str) or not config["disabledReason"].strip():
            raise ValueError("Disabled postMaterial requires a reason, e.g. already KK-color textures")
        return config
    for name in ("character", "rendererPrefix"):
        if not isinstance(config.get(name), str) or not config[name].strip():
            raise ValueError("postMaterial requires a nonempty " + name)
    if type(config.get("applyInGame")) is not bool:
        raise ValueError("postMaterial.applyInGame must be explicitly true or false")
    if config["applyInGame"] and (not isinstance(config.get("authorization"), str) or not config["authorization"].strip()):
        raise ValueError("Runtime ME apply requires explicit authorization in postMaterial")
    game = Path(profile.get("deployment", {}).get("gameRoot", ""))
    if not game.is_absolute() or not game.is_dir():
        raise ValueError("postMaterial needs the configured absolute deployment.gameRoot directory")
    return config


def _pinned(descriptor):
    if not isinstance(descriptor, dict):
        raise ValueError("Expected file pin {path, sha256}")
    path = Path(descriptor.get("path", ""))
    if not path.is_absolute() or not path.is_file():
        raise ValueError("Pinned material input must be an existing absolute file: " + str(path))
    if replay.sha(path) != str(descriptor.get("sha256", "")).upper():
        raise ValueError("Pinned material input SHA256 changed: " + str(path))
    return path.resolve()


def _parameters(path):
    parameters = replay.read(path)
    selected = conversion.primary_textures(path)
    names = [m.get("sourceMaterialName") for m in parameters["materials"]]
    if any(not isinstance(n, str) or not n for n in names) or len(set(names)) != len(names):
        raise ValueError("Material names must be nonempty and unique")
    used = set()
    states = parameters.get("states")
    if not isinstance(states, dict) or not states:
        raise ValueError("Material parameters need explicit state/slot mappings")
    for state in states.values():
        if not isinstance(state, dict) or not state:
            raise ValueError("An empty/invalid material state is not supported")
        for part in state.values():
            if part.get("makerSlot") not in replay.SLOTS:
                raise ValueError("Unsupported material slot; this stage supports native clothing slots")
            order = part.get("usedMaterialOrder")
            if not isinstance(order, list) or not order:
                raise ValueError("Each state/slot needs usedMaterialOrder")
            used.update(m["sourceMaterialName"] for m in order)
    if used != set(names):
        raise ValueError("State/material mapping differs; remove stale materials and declare all used materials")
    for texture_id, row in selected.items():
        replay.vector(row["uvScale"])
        replay.vector(row["uvOffset"])
        if row.get("flipV", False):
            raise ValueError("flipV is not implemented by the ME stage: " + texture_id)
    return parameters, selected


def _cached_manifest(path, selected):
    document = replay.read(path)
    if document.get("schema") != conversion.SCHEMA or document.get("status") != "PASS_MAIN_TEXTURE_LUT_CONVERSION_V001":
        raise ValueError("Only a successful main-texture LUT conversion manifest can be reused")
    if document.get("conversionApplied") != "PS_TO_KK_LUT_ONCE":
        raise ValueError("Conversion mode is not PS_TO_KK_LUT_ONCE")
    for key in ("converter", "converterPowerShell", "cube"):
        _pinned(document[key])
    if Path(document["converter"]["path"]).resolve() != conversion.DEFAULT_CONVERTER.resolve():
        raise ValueError("Cached conversion must originate from the fixed PS_to_KK_Color.cmd")
    # The mapping may lose an old material (e.g. the old sock cuff). Reuse only
    # currently referenced images with identical original bytes, not stale targets.
    for texture_id, source in selected.items():
        image = document.get("textures", {}).get(texture_id)
        if not image or image.get("sourceSha256", "").upper() != source["sha256"]:
            raise ValueError("Conversion source SHA256 differs: " + texture_id)
        if image.get("alphaExactlyPreserved") is not True or image.get("conversionApplied") != "PS_TO_KK_LUT_ONCE":
            raise ValueError("Missing conversion/alpha proof: " + texture_id)
        if (image["width"], image["height"]) != (source["width"], source["height"]):
            raise ValueError("Cached image dimensions do not match material input: " + texture_id)
        _pinned({"path": image["convertedPath"], "sha256": image["sha256"]})
    return document


def _ffmpeg(config):
    raw = config.get("ffmpeg") or shutil.which("ffmpeg.exe") or shutil.which("ffmpeg")
    if not raw or not Path(raw).is_file():
        raise ValueError("Local FFmpeg not found; configure postMaterial.ffmpeg")
    return Path(raw).resolve()


def preflight_material_stage(profile):
    """Offline/read-only: never start converter, game, Blender, Unity or ME."""
    started = time.perf_counter()
    config = _config(profile)
    if config is None:
        return {"status": "NOT_CONFIGURED", "reason": "Legacy profile has no postMaterial stage"}
    if not config["enabled"]:
        return {"status": "DISABLED_BY_PROFILE", "reason": config["disabledReason"]}
    parameters_path = _pinned(config.get("materialParameters"))
    parameters, selected = _parameters(parameters_path)
    cached = config.get("conversionManifest")
    if cached:
        _cached_manifest(_pinned(cached), selected)
    else:
        _ffmpeg(config)
        for path in (conversion.DEFAULT_CONVERTER, conversion.DEFAULT_CONVERTER.with_suffix(".ps1"),
                     conversion.DEFAULT_CONVERTER.with_suffix(".cube")):
            if not path.is_file():
                raise FileNotFoundError(path)
    return {"status": "POST_MATERIAL_PREFLIGHT_READY", "conversionCacheHit": bool(cached),
            "textureCount": len(selected), "materialNameCount": len(parameters["materials"]),
            "runtimeRequestsSent": False, "seconds": round(time.perf_counter() - started, 3)}


def prepare_material_stage(profile, run_root):
    """Prepare once before expensive geometry work; preserve all source files."""
    started = time.perf_counter()
    preflight = preflight_material_stage(profile)
    if preflight["status"] != "POST_MATERIAL_PREFLIGHT_READY":
        return preflight
    config = profile["postMaterial"]
    output = Path(run_root).resolve() / "post-material"
    output.mkdir(parents=True, exist_ok=False)
    if config.get("conversionManifest"):
        manifest_path = _pinned(config["conversionManifest"])
        conversion_seconds = 0.0
    else:
        manifest = conversion.convert_material_parameters(_pinned(config["materialParameters"]), output / "conversion",
                                                          ffmpeg=_ffmpeg(config))
        manifest_path = Path(manifest["manifestPath"])
        conversion_seconds = manifest["seconds"]
    prepared = {"status": "POST_MATERIAL_PREPARED_NOT_APPLIED", "materialParameters": config["materialParameters"],
                "conversionManifest": conversion.pin(manifest_path), "conversionCacheHit": preflight["conversionCacheHit"],
                "conversionSeconds": conversion_seconds, "textureCount": preflight["textureCount"],
                "prepareSeconds": round(time.perf_counter() - started, 3), "runtimeApplied": False,
                "preparedPath": str(output / "prepared.json"), "cardSaved": False, "gameVisibleProven": False}
    replay.write(prepared["preparedPath"], prepared)
    return prepared


def _reload_pending_reason(deployment):
    if deployment.get("reloadReported") is not True:
        return "Hot reload is not confirmed; load the garment then continue with --materials-only"
    reload = deployment.get("reload") or {}
    if reload.get("failed") or reload.get("refreshFailures") or reload.get("restoreWarnings"):
        return "Hot reload reported loading/refresh/restoration errors; resolve these before material apply"
    if (reload.get("status") != "REGISTRY_AND_CHARACTER_REFRESH_REPORTED_AWAIT_VISUAL_CONFIRMATION"
            or reload.get("refreshedCharacters", 0) < 1):
        return "The reload report does not confirm character refresh; select the garment then use --materials-only"
    return None


def finish_material_stage(profile, prepared, deployment, run_root, *, explicit_runtime=False, defer=False):
    """Automatically apply only when reload/authorization make it appropriate."""
    if prepared["status"] in {"NOT_CONFIGURED", "DISABLED_BY_PROFILE"}:
        return prepared
    config = _config(profile)
    if not config or not config["enabled"]:
        raise ValueError("postMaterial configuration changed after preparation")
    result = dict(prepared)
    if defer:
        reason = "Requested --defer-materials; no runtime command was sent"
    elif not config["applyInGame"]:
        reason = "Profile is offline-only (applyInGame=false)"
    elif not explicit_runtime and not deployment:
        reason = "Package was not deployed; continue after authorized deployment and loading the garment"
    elif not explicit_runtime and not deployment.get("deployed", deployment.get("diskDeployed", False)):
        reason = "Deployment is not confirmed"
    elif not explicit_runtime:
        reason = _reload_pending_reason(deployment)
    else:
        reason = None
    if reason:
        result.update(status="POST_MATERIAL_PENDING_GAME_APPLY", reason=reason, runtimeApplied=False)
        return result
    # Pins are checked again after a possibly long build, immediately before ME.
    preflight_material_stage(profile)
    if prepared["materialParameters"] != config["materialParameters"]:
        raise ValueError("Prepared material configuration changed")
    parameters = replay.read(_pinned(prepared["materialParameters"]))
    selected = conversion.primary_textures(_pinned(prepared["materialParameters"]))
    manifest = _cached_manifest(_pinned(prepared["conversionManifest"]), selected)
    output = Path(run_root).resolve() / "post-material" / "apply"
    output.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    session = replay.Session(Path(profile["deployment"]["gameRoot"]) / "UserData/KKChara/me-wearable-controller-v001", output)
    inventory = session.call("inventory")
    recipe = replay.make_recipe(parameters, manifest, inventory, config["character"], config["rendererPrefix"])
    recipe.update(gameRoot=str(Path(profile["deployment"]["gameRoot"]).resolve()),
                  materialParameters=prepared["materialParameters"]["path"],
                  conversionManifest=prepared["conversionManifest"]["path"])
    replay.write(output / "recipe.json", recipe)
    receipt = replay.apply_recipe(recipe, session, inventory)
    result.update(status=receipt["status"], runtimeApplied=True, applySeconds=round(time.perf_counter() - started, 3),
                  materialTargets=len(receipt["verifiedTargets"]),
                  bindings=sum(r["bindings"] for r in receipt["verifiedTargets"]),
                  mutations=len(receipt["transactions"]), recipe=str(output / "recipe.json"),
                  receipt=str(output / "receipt.json"), gameVisibleProven=False, cardSaved=False)
    return result
