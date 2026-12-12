from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any


TOOL_ROOT = Path(__file__).resolve().parent
KKCHARA_ROOT = TOOL_ROOT.parents[1]
if str(KKCHARA_ROOT) not in sys.path:
    sys.path.insert(0, str(KKCHARA_ROOT))

from blender.kkchara_live import tutorial_accessory as legacy  # noqa: E402


JOB_SCHEMA = "kkchara.kklive.p4-accessory-job.v5"
RESULT_SCHEMA = "kkchara.accessory.runtime-parent-result.v014"
P3_AUTHORITY_SCHEMA = "kkchara.p3-runtime-parent-source-placement-authority.v2"
P3_AUTHORITY_STATUS = "PASS_P3_RUNTIME_PARENT_SOURCE_PLACEMENT_AUTHORITY_V004_R003"
P3_RELEASE_STATUS = "READY_P3_FBX_EXPORTER_V004_R003"
P3_RECEIPT_STATUS = "READY_P3_TO_P4_DELIVERY_RECEIPT_V004"
NATIVE_SCHEMA = "kkchara.accessory.native-maker-anchor-authority.v013"
NATIVE_STATUS = "PASS_OFFLINE_NATIVE_MAKER_ANCHOR_AUTHORITY_V013"
PAYLOAD_ROOT = "__kk_runtime_parent_rebase"
RUNTIME_MODE = "NATIVE_MAKER_ANCHOR_INVERSE_BELOW_N_MOVE_V014"
COORDINATE_AUTHORITY = "KK_NATIVE_RUNTIME_MAKER_ANCHOR_WORLD_INVERSE_V013"
MATRIX_CONVENTION = "SB3_SLIMDX_ROW_MAJOR_CHILD_TO_PARENT_RIGHT_MULTIPLY"
TOLERANCE = 1.0e-5


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def load_json(path: Path) -> dict[str, Any]:
    require(path.is_file(), f"JSON is missing: {path}")
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(value, dict), f"JSON root must be an object: {path}")
    return value


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def pin(path: Path) -> dict[str, Any]:
    require(path.is_file(), f"Pinned file is missing: {path}")
    return {"path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path)}


def require_sha(value: Any, field: str) -> str:
    text = str(value or "").upper()
    require(bool(re.fullmatch(r"[0-9A-F]{64}", text)), f"{field} must be SHA256")
    return text


def finite_matrix(value: Any, field: str) -> list[float]:
    require(isinstance(value, list) and len(value) == 16, f"{field} must contain 16 numbers")
    result: list[float] = []
    for item in value:
        require(not isinstance(item, bool) and isinstance(item, (int, float)), f"{field} contains a non-number")
        number = float(item)
        require(math.isfinite(number), f"{field} contains a non-finite number")
        result.append(number)
    return result


def identity() -> list[float]:
    return [1.0 if row == column else 0.0 for row in range(4) for column in range(4)]


def multiply(left: list[float], right: list[float]) -> list[float]:
    return [
        sum(left[row * 4 + inner] * right[inner * 4 + column] for inner in range(4))
        for row in range(4)
        for column in range(4)
    ]


def maximum_difference(left: list[float], right: list[float]) -> float:
    return max(abs(a - b) for a, b in zip(left, right))


def matrix_arguments(matrix: list[float], prefix: str = "m") -> str:
    labels = [f"{prefix}{row}{column}" for row in range(1, 5) for column in range(1, 5)]

    def decimal(value: float) -> str:
        text = format(value, ".17f").rstrip("0").rstrip(".")
        if text in {"", "-0"}:
            return "0"
        return text

    return ", ".join(f"{name}={decimal(value)}" for name, value in zip(labels, matrix))


def quote(value: str | Path) -> str:
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def renderer_result_path(renderer: dict[str, Any]) -> str:
    explicit = str(renderer.get("resultRendererPath", "")).replace("\\", "/").strip("/")
    require(bool(explicit), "V014 requires an explicit resultRendererPath")
    return explicit


def tsv_metrics(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line or line == "metric\tvalue" or line.startswith("#"):
            continue
        key, separator, value = line.partition("\t")
        require(bool(separator) and key not in result, f"Malformed or duplicate TSV metric: {path}:{line}")
        result[key] = value
    return result


def base_v1(document: dict[str, Any]) -> dict[str, Any]:
    """Build only the unchanged tutorial structure; never synthesize a V2/V3 compatibility job."""
    base = copy.deepcopy(document)
    base["schema"] = legacy.P4_ACCESSORY_JOB_SCHEMA_V1
    for field in (
        "runtimeDefaults",
        "runtimeParentPluginDll",
        "runtimeParentPluginSha256",
        "nativeMakerAnchorAuthority",
        "nativeMakerAnchorAuthoritySha256",
        "p3ReleaseManifest",
        "p3ReleaseManifestSha256",
        "p3DeliveryReceipt",
        "p3DeliveryReceiptSha256",
    ):
        base.pop(field, None)
    for item in base.get("items", []):
        item.pop("runtimeParent", None)
        item.pop("makerListContract", None)
        for renderer in item.get("renderers", []):
            renderer.pop("p3RendererId", None)
            renderer.pop("p3ImportedMeshName", None)
            for row in renderer.get("submeshMaterials", []):
                row.pop("semanticMaterialId", None)
        for material in item.get("materials", []):
            material.pop("semanticMaterialId", None)
    base.pop("materialContract", None)
    return base


def validate_material_contract(document: dict[str, Any], *, verify_files: bool) -> dict[str, Any]:
    target_semantics: dict[str, str] = {}
    texture_names: set[str] = set()
    for item in document["items"]:
        texture_names.update(str(row["assetName"]) for row in item["textures"])
        material_semantics = {str(row["materialName"]): str(row.get("semanticMaterialId", "")) for row in item["materials"]}
        require(all(material_semantics.values()), "Every V014 material requires semanticMaterialId")
        require(len(set(material_semantics.values())) == len(material_semantics), "V014 semantic material ids must be unique")
        for renderer in item["renderers"]:
            for row in renderer["submeshMaterials"]:
                name = str(row["materialName"])
                semantic = str(row.get("semanticMaterialId", ""))
                require(material_semantics.get(name) == semantic and bool(semantic), "Submesh/material semantic identity mismatch")
        target_semantics.update(material_semantics)

    contract = document.get("materialContract")
    require(isinstance(contract, dict), "V014 requires materialContract")
    require(contract.get("mode") == "STRUCTURE_PLACEHOLDERS_THEN_EXACT_APPEARANCE_CLOSURE_V003", "V014 requires ExactMaterialClosureV003")
    require(contract.get("templateMaterialAppearanceIsFinal") is False, "Template appearance cannot be final")
    require(contract.get("appearanceClosureRequiredBeforeP4Acceptance") is True, "Exact appearance closure must remain mandatory")
    handoff_path = Path(str(contract.get("p3MaterialHandoff", ""))).resolve()
    handoff_hash = require_sha(contract.get("p3MaterialHandoffSha256"), "p3MaterialHandoffSha256")
    if verify_files:
        require(handoff_path.is_file() and sha256(handoff_path) == handoff_hash, "P3 material handoff changed")
    handoff = load_json(handoff_path) if handoff_path.is_file() else {}
    require(handoff.get("status") == "PASS_P3_MATERIAL_HANDOFF", "P3 material handoff did not pass")
    authorities = handoff.get("appearanceAuthorities")
    require(isinstance(authorities, list) and authorities, "P3 material handoff lacks appearanceAuthorities")
    authority_by_target = {str(row.get("targetMaterialName", "")): row for row in authorities}
    require(set(authority_by_target) == set(target_semantics), "P3 material authority does not exactly cover target materials")

    source_map = contract.get("sourceMap")
    require(isinstance(source_map, list) and len(source_map) == len(target_semantics), "materialContract.sourceMap must exactly cover targets")
    seen: set[str] = set()
    for row in source_map:
        target = str(row.get("targetMaterialName", ""))
        require(target in target_semantics and target not in seen, "Duplicate or unknown material source target")
        seen.add(target)
        authority = authority_by_target[target]
        for field in (
            "semanticMaterialId", "sourceBundle", "sourceBundleSha256", "sourceMaterialName",
            "sourceMaterialPathId", "nonTextureAppearanceFingerprint", "fullAppearanceFingerprint",
            "surfaceIntent", "cullAuthority", "textureMode",
        ):
            require(row.get(field) == authority.get(field), f"Material authority field diverged: {target}.{field}")
        require(str(row.get("semanticMaterialId")) == target_semantics[target], "Material semantic source mapping diverged")
        require(row.get("cullProperty") == "_Cull", "V014 two-sided material requires explicit _Cull")
        require(float(row.get("cullExpectedValue", 1.0)) == 0.0, "V014 two-sided material requires Cull=0")
        overrides = row.get("textureOverrides")
        require(overrides == authority.get("textureOverrides"), "Texture override authority diverged")
        require(all(str(entry.get("targetTextureName")) in texture_names for entry in overrides), "Texture override targets are undeclared")
        source = Path(str(row["sourceBundle"])).resolve()
        expected_hash = require_sha(row["sourceBundleSha256"], f"{target}.sourceBundleSha256")
        require_sha(row["nonTextureAppearanceFingerprint"], f"{target}.nonTextureAppearanceFingerprint")
        require_sha(row["fullAppearanceFingerprint"], f"{target}.fullAppearanceFingerprint")
        if verify_files:
            require(source.is_file() and sha256(source) == expected_hash, f"Material source changed: {target}")
    return {"materialCount": len(target_semantics), "sourceAuthorityCount": len(source_map), "p3MaterialHandoff": pin(handoff_path)}


def validate_job(document: dict[str, Any], *, verify_files: bool, require_output_absent: bool) -> dict[str, Any]:
    require(document.get("schema") == JOB_SCHEMA, "Unsupported V014 P4 accessory job")
    require(document.get("packageAllowed") is False and document.get("deployAllowed") is False, "V014 cannot package or deploy")
    require("compatibilityJobPath" not in document, "V014 forbids compatibility jobs")
    defaults = document.get("runtimeDefaults")
    require(isinstance(defaults, dict), "V014 lacks runtimeDefaults")
    require(defaults.get("categoryRootAuthoringLocalTRS") == "IDENTITY", "Category root authoring TRS must be identity")
    require(defaults.get("nMoveAuthoringLocalTRS") == "IDENTITY", "N_move authoring TRS must be identity")
    require(defaults.get("runtimeNMoveMayBeModifiedByGame") is True, "N_move runtime mutability must be explicit")

    plugin = Path(str(document.get("runtimeParentPluginDll", ""))).resolve()
    plugin_hash = require_sha(document.get("runtimeParentPluginSha256"), "runtimeParentPluginSha256")
    native_path = Path(str(document.get("nativeMakerAnchorAuthority", ""))).resolve()
    native_hash = require_sha(document.get("nativeMakerAnchorAuthoritySha256"), "nativeMakerAnchorAuthoritySha256")
    release_path = Path(str(document.get("p3ReleaseManifest", ""))).resolve()
    release_hash = require_sha(document.get("p3ReleaseManifestSha256"), "p3ReleaseManifestSha256")
    receipt_path = Path(str(document.get("p3DeliveryReceipt", ""))).resolve()
    receipt_hash = require_sha(document.get("p3DeliveryReceiptSha256"), "p3DeliveryReceiptSha256")
    if verify_files:
        for path, expected, label in (
            (plugin, plugin_hash, "V014 runtime plugin"),
            (native_path, native_hash, "native Maker anchor authority"),
            (release_path, release_hash, "P3 R003 release manifest"),
            (receipt_path, receipt_hash, "P3 R003 delivery receipt"),
        ):
            require(path.is_file() and sha256(path) == expected, f"{label} changed")
    native = load_json(native_path)
    release = load_json(release_path)
    receipt = load_json(receipt_path)
    require(native.get("schema") == NATIVE_SCHEMA and native.get("status") == NATIVE_STATUS, "Native Maker authority is unsupported")
    require(release.get("status") == P3_RELEASE_STATUS and release.get("release") == "R003", "P3 release is not final R003")
    require(receipt.get("status") == P3_RECEIPT_STATUS and receipt.get("tool", {}).get("release") == "R003", "P3 delivery receipt is not production R003")
    require(receipt.get("tool", {}).get("releaseRegression") is False, "V014 requires post-release production P3 evidence")
    require(str(receipt.get("tool", {}).get("releaseManifestSha256", "")).upper() == release_hash, "P3 receipt/release manifest join failed")
    receipt_slots = {str(row["slot"]): row for row in receipt.get("slots", [])}
    native_anchors = {str(row["makerParentAnchor"]): row for row in native.get("anchors", [])}

    base = legacy.validate_p4_accessory_job(base_v1(document), verify_files=verify_files, require_output_absent=require_output_absent)
    item_audits: list[dict[str, Any]] = []
    for item in document.get("items", []):
        runtime = item.get("runtimeParent")
        require(isinstance(runtime, dict), "V014 item lacks runtimeParent")
        require(runtime.get("mode") == RUNTIME_MODE, "V014 runtime mode mismatch")
        require(runtime.get("coordinateAuthority") == COORDINATE_AUTHORITY, "V014 coordinate authority mismatch")
        maker = str(runtime.get("makerParentAnchor", ""))
        source = str(runtime.get("sourcePlacementAnchorName", ""))
        require(maker.startswith("a_n_") and maker == str(item.get("parentAnchor")), "Maker Parent must be the native a_n_* list Parent")
        require(bool(source) and source != maker, "Source placement and Maker Parent identities must stay separated")
        require(runtime.get("payloadRootName") == PAYLOAD_ROOT, "V014 payload root name mismatch")
        require(maker in native_anchors, f"Native Maker authority lacks {maker}")
        native_row = native_anchors[maker]
        declared_inverse = finite_matrix(runtime.get("payloadRootLocalMatrix"), "payloadRootLocalMatrix")
        native_inverse = finite_matrix(native_row.get("payloadRootLocalMatrix"), "native.payloadRootLocalMatrix")
        native_world = finite_matrix(native_row.get("runtimeAnchorWorldMatrix"), "native.runtimeAnchorWorldMatrix")
        require(maximum_difference(declared_inverse, native_inverse) <= TOLERANCE, "Job did not use the exact native Maker-anchor inverse")
        require(maximum_difference(multiply(declared_inverse, native_world), identity()) <= TOLERANCE, "Native inverse * anchor closure failed")

        p3_path = Path(str(runtime.get("p3RuntimeParentAuthority", ""))).resolve()
        p3_hash = require_sha(runtime.get("p3RuntimeParentAuthoritySha256"), "p3RuntimeParentAuthoritySha256")
        if verify_files:
            require(p3_path.is_file() and sha256(p3_path) == p3_hash, "P3 runtime-parent authority changed")
        p3 = load_json(p3_path)
        require(p3.get("schema") == P3_AUTHORITY_SCHEMA and p3.get("status") == P3_AUTHORITY_STATUS, "P3 runtime-parent authority is unsupported")
        require(p3.get("p4RebaseAuthority") == "NATIVE_MAKER_ANCHOR_INVERSE_OWNED_BY_P4_V014", "P3 did not delegate rebase to V014")
        require(p3.get("sourceAnchorInverseMayBeUsedAsP4Rebase") is False and p3.get("p4PayloadRootLocalMatrix") is None, "P3 source inverse leaked into P4")
        require(p3.get("makerParentAnchor") == maker and p3.get("sourcePlacementAnchorName") == source, "P3 source/Maker identity join failed")
        slot = str(p3.get("slot", ""))
        require(slot in receipt_slots, "P3 delivery receipt lacks runtime-parent slot")
        slot_row = receipt_slots[slot]
        require(str(slot_row.get("runtimeParentAuthoritySha256", "")).upper() == p3_hash, "P3 delivery receipt authority hash mismatch")
        require(Path(str(slot_row.get("fbx", ""))).resolve() == Path(str(item["fbx"])).resolve(), "P3 delivery receipt FBX path mismatch")
        require(str(slot_row.get("fbxSha256", "")).upper() == sha256(Path(str(item["fbx"])).resolve()), "P3 delivery receipt FBX hash mismatch")

        p3_renderers = {str(row["rendererId"]): row for row in p3.get("renderers", [])}
        declared_ids = {str(row.get("p3RendererId", "")) for row in item["renderers"]}
        require(declared_ids == set(p3_renderers) and len(declared_ids) == len(item["renderers"]), "V014 renderer/P3 authority closure mismatch")
        post_paths: set[str] = set()
        renderer_audits: list[dict[str, Any]] = []
        for renderer in item["renderers"]:
            renderer_id = str(renderer["p3RendererId"])
            authority_row = p3_renderers[renderer_id]
            require(str(renderer.get("p3ImportedMeshName", "")) == str(authority_row["importedMeshName"]), "Imported mesh/P3 authority mismatch")
            target_path = str(renderer["targetFramePath"]).replace("\\", "/").strip("/")
            result_path = renderer_result_path(renderer)
            require(target_path.startswith("N_move/") and not target_path.startswith(f"N_move/{PAYLOAD_ROOT}/"), "Pre-rebase renderer target path is invalid")
            require(result_path.startswith(f"N_move/{PAYLOAD_ROOT}/"), "Post-rebase renderer path is outside V014 payload root")
            require(result_path == f"N_move/{PAYLOAD_ROOT}/" + target_path[len("N_move/"):], "Pre/post rebase renderer path mapping is not exact")
            require(result_path not in post_paths, "Duplicate V014 renderer result path")
            post_paths.add(result_path)
            desired = finite_matrix(authority_row.get("desiredRestWorldMatrixSb3RowVector"), f"{renderer_id}.desiredRestWorld")
            geometry = require_sha(authority_row.get("worldGeometryFingerprint"), f"{renderer_id}.worldGeometryFingerprint")
            weights = require_sha(authority_row.get("positiveWeightFingerprint"), f"{renderer_id}.positiveWeightFingerprint")
            renderer_audits.append({
                "rendererId": renderer_id,
                "resultRendererPath": result_path,
                "desiredRestWorldMatrix": desired,
                "p3WorldGeometryFingerprintPin": geometry,
                "p3PositiveWeightFingerprintPin": weights,
                "freshBundleGeometryRecomputed": False,
                "freshBundlePositiveWeightsRecomputed": False,
            })
        lifecycle = item["lifecycle"]
        lifecycle_paths = set(lifecycle["normalRendererPaths"]) | set(lifecycle["alphaRendererPaths"]) | set(lifecycle["hairRendererPaths"])
        require(lifecycle_paths.issubset(post_paths), "Lifecycle points outside V014 post-rebase renderers")
        if item["route"] == "ACCESSORY_HAIR":
            require(bool(lifecycle["hairRendererPaths"]), "ACCESSORY_HAIR requires rendHair lifecycle coverage")
        maker_list = item.get("makerListContract")
        require(isinstance(maker_list, dict), "V014 item lacks makerListContract")
        require(int(maker_list.get("category", -1)) == int(item["categoryNo"]), "Maker list category mismatch")
        require(str(maker_list.get("MainAB", "")) == str(legacy._main_ab(document)).replace("\\", "/"), "Maker list MainAB mismatch")
        require(str(maker_list.get("MainData", "")) == str(item["targetRootName"]), "Maker list MainData mismatch")
        require(str(maker_list.get("Parent", "")) == maker, "Maker list Parent is not the native Maker anchor")
        item_audits.append({
            "id": item["id"],
            "makerParentAnchor": maker,
            "sourcePlacementAnchorName": source,
            "sourceAndMakerSeparated": True,
            "nativeMakerInverseClosureMaxError": maximum_difference(multiply(declared_inverse, native_world), identity()),
            "crossBundleMountRequired": bool(native_row.get("crossBundleMountRequired", False)),
            "p3RuntimeParentAuthority": pin(p3_path),
            "renderers": renderer_audits,
            "makerListContract": maker_list,
        })
    material = validate_material_contract(document, verify_files=verify_files)
    return {
        **base,
        "status": "PASS_P4_ACCESSORY_RUNTIME_PARENT_V014_PREFLIGHT",
        "schema": JOB_SCHEMA,
        "runtimeParentRebaseRequired": True,
        "sb3StaticPositionAloneCanPass": False,
        "materialSemanticBindingCount": material["materialCount"],
        "materialSourceAuthorityCount": material["sourceAuthorityCount"],
        "exactAppearanceClosureRequired": True,
        "templateMaterialAppearanceAcceptedAsFinal": False,
        "runtimeParentEquation": "freshBundleRendererWorld * nativeAnchorWorld == p3DesiredRestWorld",
        "rejectedEquation": "nativeAnchorWorld * freshBundleRendererWorld",
        "p3FingerprintTreatment": "AUTHORITY_PIN_ONLY_NOT_FRESH_BUNDLE_RECOMPUTATION",
        "cleanGameRuntimeAccepted": False,
        "p3ReleaseManifest": pin(release_path),
        "p3DeliveryReceipt": pin(receipt_path),
        "nativeMakerAnchorAuthority": pin(native_path),
        "itemsV014": item_audits,
        "materialV014": material,
    }


def insert_before(lines: list[str], exact_prefix: str, additions: list[str]) -> None:
    indices = [index for index, line in enumerate(lines) if line.startswith(exact_prefix)]
    require(len(indices) == 1, f"Expected one script insertion point: {exact_prefix}")
    lines[indices[0]:indices[0]] = additions


def make_scripts(document: dict[str, Any]) -> dict[str, str]:
    base = base_v1(document)
    scripts = legacy.make_p4_accessory_scripts(base)
    plugin = quote(document["runtimeParentPluginDll"])
    native = load_json(Path(document["nativeMakerAnchorAuthority"]).resolve())
    anchors = {str(row["makerParentAnchor"]): row for row in native["anchors"]}

    structure = scripts["02_structure_mesh_textures.sb3.txt"].splitlines()
    structure.insert(1, f"LoadPlugin({plugin})")
    additions: list[str] = []
    for index, item in enumerate(document["items"]):
        runtime = item["runtimeParent"]
        additions.append(
            f"RebaseAccessoryPayloadToNativeMakerAnchorV014(editor=accessoryEditor{index}, "
            f"expectedCategoryRootName={quote(item['targetRootName'])}, nMovePath=\"N_move\", "
            f"payloadRootName={quote(PAYLOAD_ROOT)}, makerParentAnchor={quote(runtime['makerParentAnchor'])}, "
            f"sourcePlacementAnchorName={quote(runtime['sourcePlacementAnchorName'])}, "
            f"nativeMakerAnchorAuthoritySha256={quote(document['nativeMakerAnchorAuthoritySha256'])}, "
            f"p3DesiredRestAuthoritySha256={quote(runtime['p3RuntimeParentAuthoritySha256'])}, "
            f"{matrix_arguments(runtime['payloadRootLocalMatrix'])}, "
            f"reportTsv={quote(legacy._p4_paths(base)['reports'] / ('runtime_parent_' + item['id'] + '_presave_v014.tsv'))})"
        )
    insert_before(structure, "unityEditor.SaveUnity3d", additions)
    scripts["02_structure_mesh_textures.sb3.txt"] = "\n".join(structure) + "\n"

    audit = scripts["08_one_fresh_reopen_audit.sb3.txt"].splitlines()
    audit.insert(1, f"LoadPlugin({plugin})")
    additions = []
    for index, item in enumerate(document["items"]):
        runtime = item["runtimeParent"]
        p3 = load_json(Path(runtime["p3RuntimeParentAuthority"]).resolve())
        p3_rows = {str(row["rendererId"]): row for row in p3["renderers"]}
        anchor = anchors[runtime["makerParentAnchor"]]
        renderer_paths = [renderer_result_path(row) for row in item["renderers"]]
        additions.append(
            f"AuditAccessoryPayloadNativeMakerAnchorV014(editor=accessoryEditor{index}, "
            f"expectedCategoryRootName={quote(item['targetRootName'])}, nMovePath=\"N_move\", "
            f"payloadRootName={quote(PAYLOAD_ROOT)}, makerParentAnchor={quote(runtime['makerParentAnchor'])}, "
            f"sourcePlacementAnchorName={quote(runtime['sourcePlacementAnchorName'])}, "
            f"nativeMakerAnchorAuthoritySha256={quote(document['nativeMakerAnchorAuthoritySha256'])}, "
            f"p3DesiredRestAuthoritySha256={quote(runtime['p3RuntimeParentAuthoritySha256'])}, "
            f"rendererPaths={quote(';'.join(renderer_paths))}, {matrix_arguments(runtime['payloadRootLocalMatrix'])}, "
            f"reportTsv={quote(legacy._p4_paths(base)['reports'] / ('runtime_parent_' + item['id'] + '_fresh_v014.tsv'))})"
        )
        for renderer in item["renderers"]:
            row = p3_rows[str(renderer["p3RendererId"])]
            additions.append(
                f"AuditAccessoryRendererRuntimeRestWorldV014(editor=accessoryEditor{index}, "
                f"rendererPath={quote(renderer_result_path(renderer))}, makerParentAnchor={quote(runtime['makerParentAnchor'])}, "
                f"sourcePlacementAnchorName={quote(runtime['sourcePlacementAnchorName'])}, "
                f"worldGeometryFingerprint={quote(row['worldGeometryFingerprint'])}, "
                f"positiveWeightFingerprint={quote(row['positiveWeightFingerprint'])}, tolerance=0.00001, "
                f"{matrix_arguments(anchor['runtimeAnchorWorldMatrix'], 'a')}, "
                f"{matrix_arguments(row['desiredRestWorldMatrixSb3RowVector'], 'd')}, "
                f"reportTsv={quote(legacy._p4_paths(base)['reports'] / ('runtime_rest_' + item['id'] + '_' + str(renderer['p3RendererId']) + '_fresh_v014.tsv'))})"
            )
    insert_before(audit, 'Log("PASS_P4_ACCESSORY_ONE_FRESH_REOPEN_AUDIT")', additions)
    scripts["08_one_fresh_reopen_audit.sb3.txt"] = "\n".join(audit) + "\n"
    return scripts


def prepare_job(job_path: Path) -> dict[str, Any]:
    document = load_json(job_path)
    audit = validate_job(document, verify_files=True, require_output_absent=True)
    paths = legacy._p4_paths(base_v1(document))
    for directory in (paths["scripts"], paths["reports"], paths["logs"], paths["bundle"]):
        directory.mkdir(parents=True, exist_ok=False)
    scripts = make_scripts(document)
    for name, content in scripts.items():
        (paths["scripts"] / name).write_text(content, encoding="utf-8")
    prepared = paths["root"] / "prepared-p4-accessory-v014.json"
    prepared.write_text(json.dumps({"job": pin(job_path), "audit": audit}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {**audit, "status": "PASS_P4_ACCESSORY_RUNTIME_PARENT_V014_PREPARED", "scriptCount": len(scripts), "prepared": pin(prepared)}


def run_job(job_path: Path) -> dict[str, Any]:
    document = load_json(job_path)
    audit = validate_job(document, verify_files=True, require_output_absent=False)
    base = base_v1(document)
    paths = legacy._p4_paths(base)
    require((paths["root"] / "prepared-p4-accessory-v014.json").is_file(), "Prepare V014 before running it")
    require(not any(paths[key].exists() for key in ("stage01", "stage02", "stage03", "stage04", "stage05", "final")), "V014 output exists; use a new version")
    executable = Path(document["sb3UtilityScriptExe"]).resolve()
    allowed = legacy._validated_allowed_warnings(document, legacy.P4_ACCESSORY_STAGE_MARKERS, stage_label="P4 accessory V014")
    stages: list[dict[str, Any]] = []
    probe_output = ""
    for name in (
        "01_clone_native_accessory_templates.sb3.txt",
        "02_structure_mesh_textures.sb3.txt",
        "03_fresh_reopen_texture_probe.sb3.txt",
    ):
        record, output = legacy._run_script(executable, paths["scripts"] / name, paths["logs"], legacy.P4_ACCESSORY_STAGE_MARKERS[name], allowed.get(name))
        stages.append(record)
        if name.startswith("03_"):
            probe_output = output
    template = (paths["scripts"] / "04_fresh_reopen_materials.sb3.template.txt").read_text(encoding="utf-8")
    texture_count = sum(len(item["textures"]) for item in document["items"])
    for index in range(texture_count):
        component_index = int(legacy._logged_value(probe_output, f"ACCESSORY_TEXTURE_COMPONENT_{index}"))
        require(component_index >= 0, f"Fresh reopen did not expose Texture2D {index}")
        template = template.replace(f"__ACCESSORY_TEXTURE_EDITOR_INDEX_{index}__", str(-component_index - 1))
    require("__ACCESSORY_TEXTURE_EDITOR_INDEX_" not in template, "Unresolved texture editor index")
    material_script = paths["scripts"] / "04_fresh_reopen_materials.sb3.txt"
    require(not material_script.exists(), "Resolved material script already exists")
    material_script.write_text(template, encoding="utf-8")
    for name in (
        "04_fresh_reopen_materials.sb3.txt",
        "05_fresh_reopen_bind_submeshes.sb3.txt",
        "06_fresh_reopen_normals.sb3.txt",
        "07_fresh_reopen_accessory_lifecycle.sb3.txt",
        "08_one_fresh_reopen_audit.sb3.txt",
    ):
        record, _ = legacy._run_script(executable, paths["scripts"] / name, paths["logs"], legacy.P4_ACCESSORY_STAGE_MARKERS[name], allowed.get(name))
        stages.append(record)
    require(paths["final"].is_file(), "V014 final P4 bundle was not created")

    report_pins: list[dict[str, Any]] = []
    lifecycle_audits: list[dict[str, Any]] = []
    for item in document["items"]:
        for name, marker in (
            (f"runtime_parent_{item['id']}_presave_v014.tsv", "PASS_ACCESSORY_NATIVE_MAKER_REBASE_PRESAVE_V014"),
            (f"runtime_parent_{item['id']}_fresh_v014.tsv", "PASS_ACCESSORY_NATIVE_MAKER_REBASE_FRESH_V014"),
        ):
            report = paths["reports"] / name
            require(report.is_file() and f"#status\t{marker}" in report.read_text(encoding="utf-8-sig"), f"V014 report did not pass: {name}")
            report_pins.append(pin(report))
        for renderer in item["renderers"]:
            report = paths["reports"] / f"runtime_rest_{item['id']}_{renderer['p3RendererId']}_fresh_v014.tsv"
            require(report.is_file() and "#status\tPASS_ACCESSORY_RENDERER_RUNTIME_REST_WORLD_FRESH_V014" in report.read_text(encoding="utf-8-sig"), f"V014 rest-world report did not pass: {report.name}")
            report_pins.append(pin(report))
        lifecycle_report = paths["reports"] / f"p42_{item['id']}_fresh.tsv"
        require(
            lifecycle_report.is_file()
            and "#status\tPASS_ACCESSORY_P4_FRESH_V002" in lifecycle_report.read_text(encoding="utf-8-sig"),
            f"V014 lifecycle fresh audit did not pass: {lifecycle_report.name}",
        )
        lifecycle_values = tsv_metrics(lifecycle_report)
        lifecycle = item["lifecycle"]
        require(int(lifecycle_values["rendNormalCount"]) == len(lifecycle["normalRendererPaths"]), "ChaAccessory rendNormal count changed")
        require(int(lifecycle_values["rendAlphaCount"]) == len(lifecycle["alphaRendererPaths"]), "ChaAccessory rendAlpha count changed")
        require(int(lifecycle_values["rendHairCount"]) == len(lifecycle["hairRendererPaths"]), "Accessory hair lifecycle count changed")
        lifecycle_mode = "CHA_CUSTOM_HAIR_REND_HAIR" if lifecycle["requireChaCustomHair"] else (
            "CHA_ACCESSORY_REND_HAIR" if item["route"] == "ACCESSORY_HAIR" else "CHA_ACCESSORY_NORMAL_ALPHA_ONLY"
        )
        lifecycle_audits.append({
            "id": item["id"],
            "mode": lifecycle_mode,
            "rendNormalCount": int(lifecycle_values["rendNormalCount"]),
            "rendAlphaCount": int(lifecycle_values["rendAlphaCount"]),
            "rendHairCount": int(lifecycle_values["rendHairCount"]),
            "report": pin(lifecycle_report),
        })
        report_pins.append(pin(lifecycle_report))
    receipt_path = paths["root"] / "p4-accessory-runtime-parent-result-v014.json"
    require(not receipt_path.exists(), "Refusing to overwrite V014 receipt")
    receipt = {
        "schema": RESULT_SCHEMA,
        "status": "PASS_OFFLINE_P4_ACCESSORY_RUNTIME_PARENT_AND_LIFECYCLE_V014_PENDING_CLEAN_GAME",
        "productionAuthority": False,
        "cleanGameRuntimeAccepted": False,
        "job": pin(job_path),
        "runner": pin(Path(__file__).resolve()),
        "runtimePlugin": pin(Path(document["runtimeParentPluginDll"]).resolve()),
        "p3ReleaseManifest": audit["p3ReleaseManifest"],
        "p3DeliveryReceipt": audit["p3DeliveryReceipt"],
        "nativeMakerAnchorAuthority": audit["nativeMakerAnchorAuthority"],
        "finalBundle": pin(paths["final"]),
        "runtimeEquation": audit["runtimeParentEquation"],
        "rejectedEquation": audit["rejectedEquation"],
        "items": audit["itemsV014"],
        "lifecycleAudits": lifecycle_audits,
        "reports": report_pins,
        "p3FingerprintTreatment": "PINNED_FROM_ACCEPTED_P3_AUTHORITY_NOT_RECOMPUTED_FROM_FRESH_SB3_BUNDLE",
        "finalMaterialClosureVerified": False,
        "makerListContractValidated": True,
        "makerListWritten": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
        "scope": "P4 runtime-parent matrix and lifecycle controlled regression only; clean-game runtime and exact appearance remain pending.",
    }
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {**audit, "status": receipt["status"], "finalBundle": str(paths["final"]), "stages": stages, "receipt": pin(receipt_path)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the separated-authority V014 Koikatu accessory runtime-parent P4 path.")
    parser.add_argument("command", choices=("validate", "prepare", "run"))
    parser.add_argument("--job", required=True, type=Path)
    args = parser.parse_args()
    document = load_json(args.job.resolve())
    if args.command == "validate":
        result = validate_job(document, verify_files=True, require_output_absent=True)
    elif args.command == "prepare":
        result = prepare_job(args.job.resolve())
    else:
        result = run_job(args.job.resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
