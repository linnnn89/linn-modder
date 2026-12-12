from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

from .util import is_within, normalized_zip_path, read_json, require_file, sha256_file, unique
from .dependency_v001 import validate_dependency_manifest
from .schema_shape_v001 import SchemaShapeError, enforce_no_unknown_properties


JOB_SCHEMA = "kkchara.p3-to-zipmod-fast-pipeline-job.v1"
TOOL_ROOT = Path(__file__).resolve().parents[1]
JOB_SCHEMA_PATH = TOOL_ROOT / "schema" / "kkchara-p3-to-zipmod-fast-pipeline-job.v1.schema.json"
AUTHORITY_ROOT = Path(r"<OPENKK_ROOT>").resolve()
ROUTES = {"CLOTHING", "LOCAL_ROOT_ACCESSORY", "ACCESSORY_CLOTHES"}
OPERATIONS = {"BUILD", "INDEX_INITIALIZE", "PREFLIGHT", "QUALIFY"}
EXACT_MATERIAL_MODES = {"FULL_EXACT_V003_R006_R007", "SKIP_USE_RAW_P5_V001"}
SLOT_SELECTION_MODES = {"ALL_SLOTS_FRESH", "CHANGED_ONLY_REUSE_RECEIPT_V001"}
GUID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{2,127}")
REVERSE_DOMAIN_PATTERN = re.compile(r"[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)+")
SAFE_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}")


class PipelineContractError(ValueError):
    pass


def _fail(message: str) -> None:
    raise PipelineContractError(message)


def _object(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail(f"{field} must be an object")
    return value


def _nonempty(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(f"{field} must be a non-empty string")
    return value.strip()


def _path(value: Any, field: str, *, must_exist: bool = False, file: bool = False) -> Path:
    raw = Path(_nonempty(value, field)).expanduser()
    if not raw.is_absolute():
        _fail(f"{field} must be an absolute path")
    path = raw.resolve()
    if must_exist and not path.exists():
        raise FileNotFoundError(f"Missing {field}: {path}")
    if file and not path.is_file():
        raise FileNotFoundError(f"Missing {field}: {path}")
    return path


def _zip_path(value: Any, field: str) -> str:
    raw = _nonempty(value, field).replace("\\", "/")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw) or "://" in raw:
        _fail(f"{field} must be a relative zip path")
    try:
        return normalized_zip_path(raw)
    except ValueError as exc:
        raise PipelineContractError(f"{field} is unsafe: {raw!r}") from exc


def _pin(value: Any, field: str) -> dict[str, Any]:
    row = _object(value, field)
    path = _path(row.get("path"), field + ".path", file=True)
    expected = _nonempty(row.get("sha256"), field + ".sha256").upper()
    require_file(path, sha256=expected, label=field)
    return {"path": str(path), "sha256": expected}


def _validate_tools(document: dict[str, Any]) -> None:
    tools = _object(document.get("tools"), "tools")
    for name, basename in (
        ("blenderExe", "blender.exe"),
        ("sb3UtilityScriptExe", "sb3utilityscript.exe"),
        ("unityExe", "unity.exe"),
    ):
        path = _path(tools.get(name), "tools." + name, file=True)
        if path.name.casefold() != basename:
            _fail(f"tools.{name} must point to {basename}")
        tools[name] = str(path)
    if tools["sb3UtilityScriptExe"].casefold() != str(
        AUTHORITY_ROOT / "toolchain" / "portable-tools" / "SB3UGS" / "SB3UtilityScript.exe"
    ).casefold():
        _fail("The authoritative toolchain SB3UtilityScript.exe is required")
    tools["unityProject"] = str(_path(tools.get("unityProject"), "tools.unityProject", must_exist=True))
    if Path(tools["unityProject"]).resolve() != (TOOL_ROOT / "unity-project").resolve():
        _fail("tools.unityProject must be this pipeline's tool-owned Unity 5.6.2f1 project")
    version = Path(tools["unityProject"]) / "ProjectSettings" / "ProjectVersion.txt"
    if not version.is_file() or "m_EditorVersion: 5.6.2f1" not in version.read_text(encoding="utf-8-sig"):
        _fail("Unity project must be pinned to 5.6.2f1")
    # Every ordinary load is a fresh release-identity boundary. Do not let a
    # prior in-process stat-key cache replace rehashing all 48 dependencies.
    document["_dependencyClosure"] = validate_dependency_manifest(tools, force=True)


def _validate_receipt(slot: dict[str, Any], index: int, *, candidate_mode: bool = False) -> None:
    authority = _object(slot.get("p3Authority"), f"slots[{index}].p3Authority")
    status = authority.get("status")
    if status == "ACCEPTED_P3_5" or (candidate_mode and status == "RUNTIME_TEST_P3_5_CANDIDATE"):
        authority["receipt"] = _pin(authority.get("receipt"), f"slots[{index}].p3Authority.receipt")
    elif status == "REQUIRES_BATCH_EXPORT":
        source = _pin(authority.get("sourceBlend"), f"slots[{index}].p3Authority.sourceBlend")
        source_authority = _pin(
            authority.get("sourceAuthority"), f"slots[{index}].p3Authority.sourceAuthority"
        )
        authority["sourceBlend"] = source
        authority["sourceAuthority"] = source_authority
        authority["jobSeed"] = _pin(authority.get("jobSeed"), f"slots[{index}].p3Authority.jobSeed")
        authority["slotId"] = _nonempty(authority.get("slotId"), f"slots[{index}].p3Authority.slotId")
        objects = authority.get("objects")
        if not isinstance(objects, list) or not objects or any(not isinstance(value, str) or not value for value in objects):
            _fail(f"slots[{index}].p3Authority.objects must be a non-empty string array")
        unique(objects, f"slots[{index}].p3Authority.objects")
    else:
        _fail(f"slots[{index}].p3Authority.status must be ACCEPTED_P3_5 or REQUIRES_BATCH_EXPORT")


def _validate_states(slot: dict[str, Any], index: int) -> None:
    states = _object(slot.get("states"), f"slots[{index}].states")
    if set(states) != {"normal", "half"}:
        _fail(f"slots[{index}] must define exactly normal and half states")
    roots: list[str] = []
    rigs: list[str] = []
    for name in ("normal", "half"):
        state = _object(states[name], f"slots[{index}].states.{name}")
        state["rootName"] = _nonempty(state.get("rootName"), f"slots[{index}].states.{name}.rootName")
        state["rigAuthority"] = _nonempty(
            state.get("rigAuthority"), f"slots[{index}].states.{name}.rigAuthority"
        )
        roots.append(state["rootName"])
        rigs.append(state["rigAuthority"])
        fbx = state.get("fbx")
        if fbx is not None:
            state["fbx"] = str(_path(fbx, f"slots[{index}].states.{name}.fbx", file=True))
    if len(set(rigs)) != 1:
        _fail(f"slots[{index}] normal/half must share one rigAuthority")
    if slot["route"] == "LOCAL_ROOT_ACCESSORY":
        axis = _object(slot.get("axisContract"), f"slots[{index}].axisContract")
        if axis.get("p3") != "R006_AXIS_NEUTRAL" or axis.get("p4RendererHost") != "IDENTITY":
            _fail(f"slots[{index}] LOCAL_ROOT requires P3 R006 axis-neutral and P4 Identity renderer host")
        compensation = axis.get("runtimeRotationCompensation", [0, 0, 0])
        if compensation != [0, 0, 0]:
            _fail(f"slots[{index}] LOCAL_ROOT forbids runtime rotation compensation")


def _validate_runtime(slot: dict[str, Any], index: int) -> None:
    runtime = _object(slot.get("runtime"), f"slots[{index}].runtime")
    runtime["parent"] = _nonempty(runtime.get("parent"), f"slots[{index}].runtime.parent")
    runtime["rootPolicy"] = _nonempty(runtime.get("rootPolicy"), f"slots[{index}].runtime.rootPolicy")
    for field in ("implantCount", "dynamicBoneCount"):
        value = runtime.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            _fail(f"slots[{index}].runtime.{field} must be a non-negative integer")
    if "implants" in runtime or "dynamics" in runtime:
        _fail(f"slots[{index}] runtime details come only from the SHA-pinned P5 job; use counts, not live arrays")
    required = runtime.get("dynamicBoneRequired", False)
    if not isinstance(required, bool):
        _fail(f"slots[{index}].runtime.dynamicBoneRequired must be a boolean")
    if required and runtime["dynamicBoneCount"] == 0:
        _fail(f"slots[{index}] DynamicBone was explicitly required; zero/static fallback is forbidden")
    if slot["route"] == "LOCAL_ROOT_ACCESSORY" and (
        runtime["rootPolicy"] != "SELF_CONTAINED_NO_IMPLANTS"
        or runtime["implantCount"] != 0
    ):
        _fail(f"slots[{index}] LOCAL_ROOT accessory must be self-contained without implants; local P5 dynamics are allowed")


def _validate_material(slot: dict[str, Any], index: int) -> None:
    material = _object(slot.get("exactMaterial"), f"slots[{index}].exactMaterial")
    if material.get("mode") != "FULL_EXACT_V003_R006_R007":
        _fail(f"slots[{index}] exactMaterial.mode must be FULL_EXACT_V003_R006_R007")
    seed = material.get("jobSeed")
    if seed is not None:
        material["jobSeed"] = _pin(seed, f"slots[{index}].exactMaterial.jobSeed")
    mappings = material.get("mappings", [])
    if not isinstance(mappings, list):
        _fail(f"slots[{index}].exactMaterial.mappings must be an array")
    p4_authority = material.get("authority") == "P4_MATERIAL_CONTRACT_SOURCE_MAP"
    if seed is None and not mappings and not p4_authority:
        _fail(
            f"slots[{index}] requires an exact-material jobSeed, direct mappings, "
            "or authority=P4_MATERIAL_CONTRACT_SOURCE_MAP"
        )
    required = {
        "rendererPath", "submesh", "semanticMaterialId", "sourceBundle", "sourceMaterialName",
        "sourceBundleSha256", "sourceMaterialPathId", "targetMaterialName",
    }
    for row_index, row in enumerate(mappings):
        if not isinstance(row, dict) or not required.issubset(row):
            _fail(f"slots[{index}].exactMaterial.mappings[{row_index}] lacks full exact fields")
        if "textureOverrides" in row and not isinstance(row["textureOverrides"], list):
            _fail(f"slots[{index}] exact textureOverrides must be an array")
        source = _path(row["sourceBundle"], f"slots[{index}].exactMaterial.mappings[{row_index}].sourceBundle", file=True)
        source_sha = _nonempty(
            row["sourceBundleSha256"],
            f"slots[{index}].exactMaterial.mappings[{row_index}].sourceBundleSha256",
        ).upper()
        require_file(source, sha256=source_sha, label="exact source bundle")
        row["sourceBundle"] = str(source)
        row["sourceBundleSha256"] = source_sha


def _validate_maker(slot: dict[str, Any], index: int) -> None:
    maker = _object(slot.get("maker"), f"slots[{index}].maker")
    for name in ("category", "kind"):
        value = maker.get(name)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            _fail(f"slots[{index}].maker.{name} must be a non-negative integer")
    maker["name"] = _nonempty(maker.get("name"), f"slots[{index}].maker.name")
    maker["mainAB"] = _zip_path(maker.get("mainAB"), f"slots[{index}].maker.mainAB")
    if maker["mainAB"].casefold().startswith("abdata/"):
        _fail(f"slots[{index}].maker.mainAB must be relative beneath abdata, without the abdata/ prefix")
    maker["mainData"] = _nonempty(maker.get("mainData"), f"slots[{index}].maker.mainData")
    maker["listZipPath"] = _zip_path(maker.get("listZipPath"), f"slots[{index}].maker.listZipPath")
    if not maker["listZipPath"].casefold().startswith("abdata/list/"):
        _fail(f"slots[{index}].maker.listZipPath must be beneath abdata/list/")
    if "normalRow" in maker or "halfRow" in maker:
        _fail(f"slots[{index}] normal/half must share exactly one Maker entry")
    # Validate the actual row constructor before launching Blender/SB3/Unity.
    # This placeholder ID is discarded; install-index allocation still owns
    # every ID in the published package.
    from .package_v001 import maker_csv_payload
    maker_csv_payload(slot, 0, thumbnail=None)


def _validate_local_dynamic_plan(seed: dict[str, Any], index: int) -> None:
    """P5 paths are relative to the prefab, not to the scene or character rig."""
    field = f"slots[{index}].p5JobSeed"
    count = seed["expectedDynamicBoneCount"]
    # Historical static seeds can omit the empty plan. A declared plan is
    # always checked, including count=0, so normalization cannot erase it.
    if count == 0 and not seed.get("dynamicPlanJson") and not seed.get("dynamicPlanSha256"):
        return
    path = _path(seed.get("dynamicPlanJson"), field + ".dynamicPlanJson", file=True)
    digest = _nonempty(seed.get("dynamicPlanSha256"), field + ".dynamicPlanSha256")
    require_file(path, sha256=digest, label="LOCAL_ROOT P5 dynamic plan")
    plan = read_json(path)
    rows = plan.get("dynamicBones")
    if plan.get("schema") != "kkchara.p5-dynamic-plan.v2" or not isinstance(rows, list):
        _fail(f"{field} requires a V2 dynamic plan with a dynamicBones array")
    if len(rows) != count:
        _fail(f"{field} dynamic plan count differs from expectedDynamicBoneCount; no static fallback")

    def local_path(value: Any, label: str, *, descendant: bool = False) -> str:
        if not isinstance(value, str) or value != value.strip() or "\\" in value:
            _fail(f"{label} must be a canonical path under N_move")
        parts = value.split("/")
        if parts[0] != "N_move" or any(part in ("", ".", "..") for part in parts) or (descendant and len(parts) < 2):
            _fail(f"{label} must stay under N_move; foreign/character rig references are forbidden")
        return value

    roots: set[str] = set()
    for ordinal, row in enumerate(rows):
        label = f"{field}.dynamicBones[{ordinal}]"
        _object(row, label)
        for name in ('dampingDistrib', 'elasticityDistrib', 'stiffnessDistrib', 'inertDistrib', 'radiusDistrib'):
            curve = row.get(name)
            modes = {'Default', 'Once', 'Loop', 'PingPong', 'ClampForever', 'Clamp'}
            if (not isinstance(curve, dict) or not isinstance(curve.get('keys'), list)
                    or curve.get('preWrapMode') not in modes or curve.get('postWrapMode') not in modes):
                _fail(f"{label}.{name} requires an explicit V2 curve, including empty curves")
        if row.get("ownerPath") != "N_move":
            _fail(f"{label}.ownerPath must be N_move for a self-contained accessory")
        root = local_path(row.get("rootPath"), label + ".rootPath", descendant=True)
        if root in roots:
            _fail(f"{label} duplicate DynamicBone root: {root}")
        roots.add(root)
        for name in ("colliderPaths", "exclusionPaths", "notRollPaths"):
            values = row.get(name)
            if not isinstance(values, list):
                _fail(f"{label}.{name} must be a path array")
            checked = [local_path(value, label + "." + name) for value in values]
            if len(set(checked)) != len(checked):
                _fail(f"{label}.{name} contains duplicate paths")
        if row.get("referenceObjectPath") not in (None, ""):
            local_path(row["referenceObjectPath"], label + ".referenceObjectPath")


def _validate_p5_authority(slot: dict[str, Any], index: int) -> None:
    _validate_runtime(slot, index)
    seed = read_json(Path(slot["p5JobSeed"]["path"]))
    if seed.get("schema") != "kkchara.unity.p5-components-job.v2":
        _fail(f"slots[{index}].p5JobSeed must be a P5 components V2 job")
    for name in ("expectedImplantCount", "expectedDynamicBoneCount"):
        value = seed.get(name)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            _fail(f"slots[{index}].p5JobSeed.{name} must be a non-negative integer")
    from .p3_dynamics_v047 import validate_p3_dynamics
    validate_p3_dynamics(slot, seed)
    source = (
        str(seed.get("rootPolicy", "")),
        int(seed.get("expectedImplantCount", -1)),
        int(seed.get("expectedDynamicBoneCount", -1)),
    )
    target = (
        slot["runtime"]["rootPolicy"],
        slot["runtime"]["implantCount"],
        slot["runtime"]["dynamicBoneCount"],
    )
    normalization = slot.get("p5Normalization")
    if slot["route"] == "LOCAL_ROOT_ACCESSORY":
        _validate_local_dynamic_plan(seed, index)
    if source == target:
        if normalization is not None:
            _fail(f"slots[{index}].p5Normalization is forbidden when the pinned seed already matches runtime")
        return
    if slot["route"] != "LOCAL_ROOT_ACCESSORY":
        _fail(f"slots[{index}] pinned P5 seed runtime authority differs from the public runtime")
    if source[2] != 0 or target[2] != 0:
        _fail(
            f"slots[{index}] legacy P5 normalization is static-only; cannot clear or rewrite dynamics. "
            "Provide a SHA-pinned SELF_CONTAINED_NO_IMPLANTS P5 seed with the required dynamic plan"
        )
    row = _object(normalization, f"slots[{index}].p5Normalization")
    expected = {
        "schema": "kkchara.p5-normalization-authority.v1",
        "mode": "LEGACY_IMPLANTS_TO_SELF_CONTAINED_NO_IMPLANTS_V001",
        "sourceRootPolicy": source[0],
        "sourceImplantCount": source[1],
        "sourceDynamicBoneCount": source[2],
        "targetRootPolicy": target[0],
        "targetImplantCount": target[1],
        "targetDynamicBoneCount": target[2],
        "authorized": True,
    }
    for field, value in expected.items():
        if row.get(field) != value:
            _fail(f"slots[{index}].p5Normalization.{field} must equal {value!r}")
    row["reason"] = _nonempty(row.get("reason"), f"slots[{index}].p5Normalization.reason")


def _validate_slots(document: dict[str, Any], *, candidate_mode: bool = False) -> None:
    slots = document.get("slots")
    if not isinstance(slots, list) or not slots:
        _fail("slots must be a non-empty array")
    ids: list[str] = []
    bundle_names: list[str] = []
    for index, slot in enumerate(slots):
        if not isinstance(slot, dict):
            _fail(f"slots[{index}] must be an object")
        slot["id"] = _nonempty(slot.get("id"), f"slots[{index}].id")
        if not SAFE_TOKEN_PATTERN.fullmatch(slot["id"]):
            _fail(f"slots[{index}].id must be a safe ASCII token")
        ids.append(slot["id"])
        route = slot.get("route")
        if route not in ROUTES:
            _fail(f"slots[{index}].route must be one of {sorted(ROUTES)}")
        _validate_receipt(slot, index, candidate_mode=candidate_mode)
        _validate_states(slot, index)
        _validate_runtime(slot, index)
        _validate_material(slot, index)
        _validate_maker(slot, index)
        seed = slot.get("p4JobSeed")
        if seed is None:
            _fail(f"slots[{index}] requires p4JobSeed")
        slot["p4JobSeed"] = _pin(seed, f"slots[{index}].p4JobSeed")
        accepted_p4 = slot.get("acceptedP4")
        if accepted_p4 is not None:
            if route != "LOCAL_ROOT_ACCESSORY":
                _fail(f"slots[{index}].acceptedP4 is reserved for the R006 LOCAL_ROOT qualification route")
            accepted = _object(accepted_p4, f"slots[{index}].acceptedP4")
            accepted["bundle"] = _pin(accepted.get("bundle"), f"slots[{index}].acceptedP4.bundle")
            accepted["r006AtomicSidecar"] = _pin(
                accepted.get("r006AtomicSidecar"), f"slots[{index}].acceptedP4.r006AtomicSidecar"
            )
        slot["p5JobSeed"] = _pin(slot.get("p5JobSeed"), f"slots[{index}].p5JobSeed")
        _validate_p5_authority(slot, index)
        bundle_names.append(slot["maker"]["mainAB"])
    unique(ids, "slot id")
    unique(bundle_names, "MainAB")


def _validate_slot_selection(document: dict[str, Any], *, candidate_mode: bool = False) -> None:
    execution = document["execution"]
    selection = execution.get("slotSelection")
    if selection is None:
        selection = {"mode": "ALL_SLOTS_FRESH"}
        execution["slotSelection"] = selection
    selection = _object(selection, "execution.slotSelection")
    mode = selection.get("mode", "ALL_SLOTS_FRESH")
    if mode not in SLOT_SELECTION_MODES:
        _fail(f"execution.slotSelection.mode must be one of {sorted(SLOT_SELECTION_MODES)}")
    selection["mode"] = mode
    if document["execution"]["operation"] == "QUALIFY" and mode != "ALL_SLOTS_FRESH":
        _fail("QUALIFY requires ALL_SLOTS_FRESH")
    if mode == "ALL_SLOTS_FRESH":
        if set(selection) != {"mode"}:
            _fail("ALL_SLOTS_FRESH forbids changedSlots/baseReceipt")
        document["_slotSelection"] = {
            "mode": mode,
            "changedSlots": [slot["id"] for slot in document["slots"]],
            "reusedSlots": [],
        }
        return

    changed = selection.get("changedSlots")
    if not isinstance(changed, list) or not changed or any(
        not isinstance(value, str) or not value for value in changed
    ):
        _fail("CHANGED_ONLY_REUSE_RECEIPT_V001 requires a non-empty changedSlots array")
    unique(changed, "changed slot")
    current_by_id = {slot["id"]: slot for slot in document["slots"]}
    unknown = set(changed) - set(current_by_id)
    if unknown:
        _fail(f"execution.slotSelection.changedSlots contains unknown slots: {sorted(unknown)}")
    if set(changed) == set(current_by_id):
        _fail("CHANGED_ONLY_REUSE_RECEIPT_V001 must reuse at least one unchanged slot")
    base_pin = _pin(selection.get("baseReceipt"), "execution.slotSelection.baseReceipt")
    selection["baseReceipt"] = base_pin
    base = read_json(Path(base_pin["path"]))
    if (
        base.get("schema") != "kkchara.p3-to-zipmod-fast-pipeline-receipt.v1"
        or base.get("status") != "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_V001"
    ):
        _fail("slot reuse requires a successful fast-pipeline V1 base receipt")
    base_identity = _object(base.get("identity"), "baseReceipt.identity")
    if (
        str(base_identity.get("author", "")).casefold() != document["identity"]["author"].casefold()
        or str(base_identity.get("character", "")).casefold() != document["identity"]["character"].casefold()
    ):
        _fail("slot reuse base receipt belongs to a different author/character identity")
    base_sb3 = _object(base.get("sb3"), "baseReceipt.sb3")
    base_exact_mode = base_sb3.get("exactMaterialMode")
    if base_exact_mode is None and base_sb3.get("exactReports") and base_sb3.get("postExactReports"):
        base_exact_mode = "FULL_EXACT_V003_R006_R007"
    if base_exact_mode != execution["exactMaterialMode"]:
        _fail("slot reuse cannot mix ExactMaterial execution modes")
    package = _object(base.get("package"), "baseReceipt.package")
    package_sha = _nonempty(package.get("sha256"), "baseReceipt.package.sha256").upper()
    package_override = selection.get("basePackage")
    if package_override is None:
        package_path = _path(package.get("path"), "baseReceipt.package.path", file=True)
        require_file(package_path, sha256=package_sha, label="slot reuse base zipmod")
    else:
        override_pin = _pin(package_override, "execution.slotSelection.basePackage")
        if override_pin["sha256"] != package_sha:
            _fail("slotSelection.basePackage must contain the exact package bytes recorded by baseReceipt")
        selection["basePackage"] = override_pin
        package_path = Path(override_pin["path"])
    job_pin = _object(base.get("job"), "baseReceipt.job")
    base_job_path = _path(job_pin.get("path"), "baseReceipt.job.path", file=True)
    base_job_sha = _nonempty(job_pin.get("sha256"), "baseReceipt.job.sha256").upper()
    require_file(base_job_path, sha256=base_job_sha, label="slot reuse base job")
    base_job = copy.deepcopy(read_json(base_job_path))
    base_schema = "kkchara.fast-runtime-candidate-job.v2" if candidate_mode else JOB_SCHEMA
    if base_job.get("schema") != base_schema:
        _fail("slot reuse base job has the wrong schema")
    if candidate_mode and (base.get("runtimeTestCandidate") is not True
                           or base.get("productionAuthority") is not False):
        _fail("candidate slot reuse requires an explicitly non-production candidate base")
    _validate_slots(base_job, candidate_mode=candidate_mode)
    base_by_id = {slot["id"]: slot for slot in base_job["slots"]}
    removed = _validate_removed_slots(set(base_by_id), set(current_by_id), selection.get("removedSlots", []))
    reused = sorted(set(current_by_id) - set(changed))
    final_rows = _object(base_sb3.get("finalBundles"), "baseReceipt.sb3.finalBundles")
    for slot_id in reused:
        if base_by_id[slot_id] != current_by_id[slot_id]:
            _fail(f"unchanged slot parameters differ from the base job; add it to changedSlots: {slot_id}")
        row = _object(final_rows.get(slot_id), f"baseReceipt.sb3.finalBundles.{slot_id}")
        expected_entry = "abdata/" + current_by_id[slot_id]["maker"]["mainAB"]
        if row.get("zipEntry") != expected_entry:
            _fail(f"base receipt bundle entry differs from the unchanged slot contract: {slot_id}")
        _nonempty(row.get("sha256"), f"baseReceipt.sb3.finalBundles.{slot_id}.sha256")
        if isinstance(row.get("bytes"), bool) or not isinstance(row.get("bytes"), int) or row["bytes"] < 0:
            _fail(f"base receipt bundle byte authority is invalid: {slot_id}")
        if not isinstance(row.get("sidecars", []), list):
            _fail(f"base receipt sidecars are malformed: {slot_id}")
    document["_slotSelection"] = {
        "mode": mode,
        "changedSlots": list(changed),
        "reusedSlots": reused,
        "removedSlots": removed,
        "baseReceipt": base_pin,
        "baseReceiptDocument": base,
        "basePackage": {"path": str(package_path), "sha256": package_sha},
        "baseJob": {"path": str(base_job_path), "sha256": base_job_sha},
    }


def _validate_removed_slots(base_ids, current_ids, removed):
    if (not isinstance(removed, list) or any(not isinstance(s, str) or not s for s in removed)
            or len(removed) != len(set(removed)) or set(removed) != base_ids - current_ids
            or not current_ids <= base_ids):
        _fail("slot reuse inventories differ without exact explicit removedSlots; additions are not reusable")
    return list(removed)


def _validate_identity(document: dict[str, Any]) -> None:
    identity = _object(document.get("identity"), "identity")
    for field in ("author", "character", "version"):
        identity[field] = _nonempty(identity.get(field), "identity." + field)
    preview = identity.get("preview")
    if preview is not None:
        identity["preview"] = _pin(preview, "identity.preview")
    cv = identity.get("cv")
    if cv is not None and (not isinstance(cv, str) or not cv.strip()):
        _fail("identity.cv must be omitted or non-empty")
    guid = identity.get("guid")
    if guid is not None and (not isinstance(guid, str) or not GUID_PATTERN.fullmatch(guid)):
        _fail("identity.guid override is not a legal Sideloader GUID")
    mod_name = identity.get("modName")
    if mod_name is not None and (not isinstance(mod_name, str) or not mod_name.strip()):
        _fail("identity.modName override must be non-empty")


def _validate_paths(document: dict[str, Any]) -> None:
    paths = _object(document.get("paths"), "paths")
    for field in ("modsRoot", "outputDirectory", "cacheRoot", "indexPath"):
        paths[field] = str(_path(paths.get(field), "paths." + field))
    if Path(paths["indexPath"]).suffix.casefold() not in {".sqlite", ".sqlite3", ".db"}:
        _fail("paths.indexPath must be a SQLite database path")
    for field in ("outputDirectory", "cacheRoot", "indexPath"):
        if not is_within(Path(paths[field]), TOOL_ROOT):
            _fail(f"paths.{field} must remain inside the new V001 authority root")
    deployment = paths.get("deploymentDirectory")
    if deployment is not None:
        paths["deploymentDirectory"] = str(_path(deployment, "paths.deploymentDirectory"))


def _validate_execution(document: dict[str, Any]) -> None:
    execution = _object(document.get("execution"), "execution")
    operation = execution.get("operation", "BUILD")
    if operation not in OPERATIONS:
        _fail(f"execution.operation must be one of {sorted(OPERATIONS)}")
    execution["operation"] = operation
    exact_material_mode = execution.get("exactMaterialMode", "FULL_EXACT_V003_R006_R007")
    if exact_material_mode not in EXACT_MATERIAL_MODES:
        _fail(f"execution.exactMaterialMode must be one of {sorted(EXACT_MATERIAL_MODES)}")
    execution["exactMaterialMode"] = exact_material_mode
    blocked = execution.get("blockedProcesses", [])
    if blocked is None:
        blocked = []
    if not isinstance(blocked, list) or any(not isinstance(value, str) or not value.strip() for value in blocked):
        _fail("execution.blockedProcesses must be an array of process names")
    execution["blockedProcesses"] = blocked
    unity_diagnostics = execution.get("unityAllowedDiagnostics", [])
    if not isinstance(unity_diagnostics, list):
        _fail("execution.unityAllowedDiagnostics must be an array")
    seen_unity_diagnostics: set[str] = set()
    for index, row in enumerate(unity_diagnostics):
        row = _object(row, f"execution.unityAllowedDiagnostics[{index}]")
        exact = _nonempty(row.get("exact"), f"execution.unityAllowedDiagnostics[{index}].exact")
        reason = _nonempty(row.get("reason"), f"execution.unityAllowedDiagnostics[{index}].reason")
        count = row.get("count", 1)
        if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
            _fail(f"execution.unityAllowedDiagnostics[{index}].count must be a positive integer")
        if exact in seen_unity_diagnostics:
            _fail("execution.unityAllowedDiagnostics exact lines must be unique")
        seen_unity_diagnostics.add(exact)
        row.update({"exact": exact, "reason": reason, "count": count})
    execution["unityAllowedDiagnostics"] = unity_diagnostics
    max_seconds = execution.get("maxSeconds", 120.0)
    if isinstance(max_seconds, bool) or not isinstance(max_seconds, (int, float)) or not (0 < float(max_seconds) <= 3600):
        _fail("execution.maxSeconds must be a number in (0, 3600]")
    execution["maxSeconds"] = float(max_seconds)
    if execution.get("deploy", False) is True and execution.get("explicitDeployAuthorization") is not True:
        _fail("Deployment requires explicitDeployAuthorization=true in this fresh job")
    if execution.get("deploy", False) is True and not document["paths"].get("deploymentDirectory"):
        _fail("Deployment requires paths.deploymentDirectory")
    if execution.get("releaseQualification", False) is True and operation != "QUALIFY":
        _fail("releaseQualification is only valid for operation=QUALIFY")
    if operation == "QUALIFY":
        if execution.get("releaseQualification") is not True:
            _fail("QUALIFY requires execution.releaseQualification=true")
        if execution.get("deploy", False) is True:
            _fail("QUALIFY never deploys into the game")
        qualification = _object(document.get("qualification"), "qualification")
        qualification["fixtureSet"] = _pin(
            qualification.get("fixtureSet"), "qualification.fixtureSet"
        )
        qualification["realBuildProfile"] = _pin(
            qualification.get("realBuildProfile"), "qualification.realBuildProfile"
        )
        if qualification.get("requiredRealBuilds") != 2:
            _fail("qualification.requiredRealBuilds must be exactly 2")
        limit = qualification.get("maxSecondsPerBuild")
        if isinstance(limit, bool) or not isinstance(limit, (int, float)) or float(limit) != 120.0:
            _fail("qualification.maxSecondsPerBuild must be exactly 120")
        if execution["maxSeconds"] != 120.0:
            _fail("QUALIFY execution.maxSeconds must be exactly 120")
        if execution["exactMaterialMode"] != "FULL_EXACT_V003_R006_R007":
            _fail("QUALIFY requires the full ExactMaterial route")
        if qualification.get("requireAccessoryClothesFixture") is not True:
            _fail("qualification requires an ACCESSORY_CLOTHES fixture")
        if qualification.get("requireR005SubstitutionNegative") is not True:
            _fail("qualification requires the R005 top-level substitution negative test")


def load_job(path: Path, *, candidate_mode: bool = False) -> dict[str, Any]:
    path = path.expanduser().resolve()
    document = copy.deepcopy(read_json(path))
    try:
        enforce_no_unknown_properties(
            document,
            read_json(JOB_SCHEMA_PATH if not candidate_mode else TOOL_ROOT / "schema" / "kkchara-fast-runtime-candidate-job.v2.schema.json"),
            label="job",
        )
    except SchemaShapeError as exc:
        raise PipelineContractError(str(exc)) from exc
    expected_schema = "kkchara.fast-runtime-candidate-job.v2" if candidate_mode else JOB_SCHEMA
    if document.get("schema") != expected_schema:
        _fail(f"Unsupported job schema: {document.get('schema')!r}")
    _validate_paths(document)
    _validate_execution(document)
    if candidate_mode and (document["execution"]["operation"] != "BUILD" or document["execution"].get("deploy") is not False):
        _fail("Runtime candidates require BUILD and separate deployment")
    if document["execution"]["operation"] != "INDEX_INITIALIZE":
        _validate_tools(document)
        _validate_identity(document)
        _validate_slots(document, candidate_mode=candidate_mode)
        _validate_slot_selection(document, candidate_mode=candidate_mode)
    document["_jobPath"] = str(path)
    document["_jobSha256"] = sha256_file(path)
    return document
