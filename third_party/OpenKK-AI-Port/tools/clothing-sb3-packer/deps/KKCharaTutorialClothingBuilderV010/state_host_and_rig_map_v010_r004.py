from __future__ import annotations

"""R004 state-host completion and explicit sole-runtime-rig binding.

The immutable V010 core assumes every template already contains every declared
state host.  Some valid native category templates contain only the normal
branch.  R004 inserts a fixed SB3 helper call which creates only missing
Transform/GameObject hosts from the normal branch's local attributes, then
explicitly rebinds an independently accepted compact half palette to the sole
normal-state runtime rig using the already validated P3 map.
"""

import hashlib
from pathlib import Path
from typing import Any, Mapping


TOOL_ROOT = Path(__file__).resolve().parent
PLUGIN_PATH = TOOL_ROOT / "KKCharaP4StateHostAndRigMapV001.dll"


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _parts(value: Any, label: str) -> list[str]:
    text = str(value or "").strip().strip("/")
    parts = text.split("/") if text else []
    _require(all(parts) and all(part not in {".", ".."} for part in parts), f"{label} is not a canonical relative path")
    return parts


def _renderer_by_state(document: Mapping[str, Any], state: str) -> Mapping[str, Any]:
    rows = document.get("slot", {}).get("rendererMappings", [])
    matches = [row for row in rows if isinstance(row, dict) and row.get("stateField") == state]
    _require(len(matches) == 1, f"R004 requires exactly one {state} renderer")
    return matches[0]


def state_host_and_rig_plan(document: Mapping[str, Any], preflight: Mapping[str, Any]) -> dict[str, Any] | None:
    rows = document.get("slot", {}).get("rendererMappings", [])
    half_rows = [row for row in rows if isinstance(row, dict) and row.get("stateField") == "rendNormal02"]
    if not half_rows:
        return None
    normal = _renderer_by_state(document, "rendNormal01")
    half = _renderer_by_state(document, "rendNormal02")
    normal_index = next(index for index, row in enumerate(rows) if row is normal)
    half_index = next(index for index, row in enumerate(rows) if row is half)
    normal_host = _parts(normal.get("targetFramePath"), "normal targetFramePath")
    half_host = _parts(half.get("targetFramePath"), "half targetFramePath")
    _require(len(normal_host) >= 2 and len(half_host) == len(normal_host), "Normal/half state host path depth differs")
    normal_state = normal_host[:-1]
    half_state = half_host[:-1]
    _require(normal_state[:-1] == half_state[:-1], "Normal/half state containers are not siblings")
    _require(normal_host[-1] == half_host[-1], "R004 transform-only clone requires the same normal/half host leaf")
    _require(normal_state[-1] != half_state[-1], "Normal/half state container names must differ")

    independent = preflight.get("independentStateAuthorityAudit")
    palette_map: list[int] | None = None
    if independent is not None:
        _require(isinstance(independent, dict), "Independent state authority audit is invalid")
        raw = independent.get("halfToNormalPaletteIndexMap")
        _require(isinstance(raw, list) and raw, "Independent state authority lacks a half-to-normal palette map")
        palette_map = [int(value) for value in raw]
        _require(all(value >= 0 for value in palette_map) and len(set(palette_map)) == len(palette_map), "Independent palette map is invalid")

    return {
        "normalStatePath": "/".join(normal_state),
        "normalHostPath": "/".join(normal_host),
        "halfStatePath": "/".join(half_state),
        "halfHostPath": "/".join(half_host),
        "normalRendererName": str(normal["targetRendererName"]),
        "halfRendererName": str(half["targetRendererName"]),
        "normalRendererIndex": normal_index,
        "halfRendererIndex": half_index,
        "halfToNormalPaletteIndexMap": palette_map,
        "stateHostPolicy": "CLONE_NORMAL_TRANSFORM_GAMEOBJECT_ATTRIBUTES_ONLY_IF_MISSING",
        "rendererPayloadCloned": False,
        "meshPayloadCloned": False,
        "materialPayloadCloned": False,
        "monoBehaviourPayloadCloned": False,
        "bindposesRecomputed": False,
        "weightsRewritten": False,
    }


def closure(document: Mapping[str, Any], core: Any) -> dict[str, Any] | None:
    preflight = core.validate_p4_job(document, verify_files=False, require_output_absent=False)
    plan = state_host_and_rig_plan(document, preflight)
    if plan is None:
        return None
    result = dict(plan)
    palette_map = result.get("halfToNormalPaletteIndexMap")
    result["explicitRigRebind"] = palette_map is not None
    if palette_map is not None:
        encoded = ",".join(str(value) for value in palette_map).encode("ascii")
        result["paletteMapSha256"] = hashlib.sha256(encoded).hexdigest().upper()
    return result


def patch_scripts(document: Mapping[str, Any], scripts: Mapping[str, str], core: Any) -> dict[str, str]:
    result = dict(scripts)
    script_name = "02_structure_mesh_textures.sb3.txt"
    _require(script_name in result, "R004 could not find the structure/mesh/texture script")
    preflight = core.validate_p4_job(document, verify_files=False, require_output_absent=False)
    plan = state_host_and_rig_plan(document, preflight)
    if plan is None:
        return result

    text = result[script_name]
    _require("EnsureTutorialHalfStateHostByNormalCloneV001" not in text, "R004 state-host call is already present")
    _require("RebindTutorialHalfRendererToNormalRigV001" not in text, "R004 rig-rebind call is already present")
    lines = text.splitlines()
    load = f"LoadPlugin({_quote(str(PLUGIN_PATH))})"
    load_candidates = [index for index, line in enumerate(lines) if line.startswith("LoadPlugin(")]
    _require(load_candidates, "R004 structure script has no plugin load section")
    lines.insert(load_candidates[-1] + 1, load)

    ensure = (
        "EnsureTutorialHalfStateHostByNormalCloneV001("
        "editor=animatorEditor, "
        f"normalStatePath={_quote(plan['normalStatePath'])}, "
        f"normalHostPath={_quote(plan['normalHostPath'])}, "
        f"halfStatePath={_quote(plan['halfStatePath'])}, "
        f"halfHostPath={_quote(plan['halfHostPath'])})"
    )
    first_target_prefix = f"targetFrame{int(plan['normalRendererIndex'])}=animatorEditor.GetFrameIdByPath("
    first_target = next((index for index, line in enumerate(lines) if line.startswith(first_target_prefix)), -1)
    _require(first_target >= 0, "R004 could not locate the first renderer target lookup")
    lines.insert(first_target, ensure)

    palette_map = plan.get("halfToNormalPaletteIndexMap")
    if palette_map is not None:
        half_name = plan["halfRendererName"]
        half_index = int(plan["halfRendererIndex"])
        expected_set_name = f"animatorEditor.SetFrameName(id=targetFrame{half_index}, name={_quote(half_name)})"
        matches = [index for index, line in enumerate(lines) if line == expected_set_name]
        _require(len(matches) == 1, "R004 could not locate the exact half renderer rename statement")
        csv = ",".join(str(value) for value in palette_map)
        rebind = (
            "RebindTutorialHalfRendererToNormalRigV001("
            "editor=animatorEditor, "
            f"normalRendererName={_quote(plan['normalRendererName'])}, "
            f"halfRendererName={_quote(half_name)}, "
            f"halfToNormalMapCsv={_quote(csv)})"
        )
        lines.insert(matches[0] + 1, rebind)

    result[script_name] = "\n".join(lines) + ("\n" if text.endswith(("\n", "\r")) else "")
    return result
