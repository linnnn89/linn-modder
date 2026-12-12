from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from . import __version__
from .blender_control import SUPPORTED_BLENDER_ACTIONS, request_blender
from .body import create_body_cross_section_target, project_body_cross_sections
from .card import (
    apply_abmx_to_card,
    apply_afu_headmod_to_card,
    apply_afu_pupil_eyeover_to_card,
    apply_face_material_preset_to_card,
    apply_fit_to_card,
    apply_hair_calibration_to_card,
    apply_hoheto_assets_to_card,
    apply_hoheto_face_assets_to_card,
    apply_hoheto_hair_to_card,
    apply_hoheto_maker_face_to_card,
    apply_maker_face_preset_to_card,
    copy_eye_overlay_layers_to_card,
    inspect_card,
    write_json,
)
from .constants import BODY_DEFAULTS, FACE_DEFAULTS
from .face import (
    create_face_semantic_target,
    create_face_surface_target,
    project_face_semantics,
    project_face_surface,
)
from .face_texture import build_eye_overlay, build_maker_face_candidate_sheets
from .fit import FitResult, compare_fit_capture, solve_response_model
from .head_asset import build_head_type_asset
from .kmt import validate_hoheto_hair_prefab, validate_hoheto_kmt
from .model import find_blender, inspect_blend, render_blend_reference, render_mesh_reference
from .model_port_project import audit_model_port_project, initialize_model_port_project
from .profile import create_mesh_profile_target, project_response_profile
from .release_pipeline import run_release_pipeline
from .response import (
    filter_response_columns,
    inspect_response,
    merge_response_models,
    merge_target_models,
    rebase_response_model,
    validate_response_data,
    validate_target_data,
)
from .runtime import create_runtime_request
from .skeleton import compare_skeletons, create_skeleton_target, project_bone_response

DEFAULT_GAME = Path(os.environ.get("KK_GAME_ROOT", "."))
DEFAULT_DNSPY = Path(os.environ.get("DNSPY_EXE", "dnSpy.exe"))
DEFAULT_ILSPY = Path(os.environ.get("ILSPYCMD_EXE", "ilspycmd.exe"))


def _doctor(_args: argparse.Namespace) -> int:
    checks: dict[str, object] = {
        "schema": "kkchara.doctor.v1",
        "kkchara_version": __version__,
        "python": sys.executable,
        "game_root": str(DEFAULT_GAME),
        "game_root_exists": DEFAULT_GAME.is_dir(),
        "bepinex_exists": (DEFAULT_GAME / "BepInEx").is_dir(),
        "dnspy": str(DEFAULT_DNSPY),
        "dnspy_exists": DEFAULT_DNSPY.is_file(),
        "ilspycmd": str(DEFAULT_ILSPY),
        "ilspycmd_exists": DEFAULT_ILSPY.is_file(),
        "git": shutil.which("git"),
    }
    try:
        checks["blender"] = str(find_blender())
    except FileNotFoundError:
        checks["blender"] = None
    write_json(checks, None)
    required = ("game_root_exists", "bepinex_exists", "dnspy_exists", "ilspycmd_exists")
    return 0 if all(checks[key] for key in required) and checks["blender"] else 1


def _release_run(args: argparse.Namespace) -> int:
    result = run_release_pipeline(
        args.config,
        stage=args.stage,
        confirm_deploy=args.confirm_deploy,
        dry_run=args.dry_run,
    )
    write_json(result, None)
    return 0


def _model_port_audit(args: argparse.Namespace) -> int:
    result = audit_model_port_project(args.manifest, verify_hashes=not args.skip_hashes)
    write_json(result, args.output)
    return 0 if result["status"] == "PASS" else 2


def _model_port_new(args: argparse.Namespace) -> int:
    result = initialize_model_port_project(
        args.destination,
        character_name=args.character,
        project_id=args.project_id,
        overwrite=args.overwrite,
    )
    write_json(result, None)
    return 0


def _card_inspect(args: argparse.Namespace) -> int:
    write_json(inspect_card(args.card), args.output)
    return 0


def _card_apply(args: argparse.Namespace) -> int:
    fit = FitResult.load(args.fit)
    result = apply_fit_to_card(
        args.template,
        fit,
        args.output,
        allow_out_of_range=args.allow_out_of_range,
        overwrite=args.overwrite,
    )
    write_json(result, None)
    return 0


def _card_apply_hoheto_assets(args: argparse.Namespace) -> int:
    result = apply_hoheto_assets_to_card(args.template, args.output, overwrite=args.overwrite)
    write_json(result, args.report)
    return 0


def _card_apply_afu_headmod(args: argparse.Namespace) -> int:
    result = apply_afu_headmod_to_card(
        args.template,
        args.output,
        strip_face_overlays=args.strip_face_overlays,
        overwrite=args.overwrite,
    )
    write_json(result, args.report)
    return 0


def _card_apply_hoheto_hair(args: argparse.Namespace) -> int:
    result = apply_hoheto_hair_to_card(args.template, args.output, overwrite=args.overwrite)
    write_json(result, args.report)
    return 0


def _card_apply_hair_calibration(args: argparse.Namespace) -> int:
    result = apply_hair_calibration_to_card(
        args.template,
        args.calibration,
        args.output,
        overwrite=args.overwrite,
    )
    write_json(result, args.report)
    return 0


def _card_apply_hoheto_face_assets(args: argparse.Namespace) -> int:
    result = apply_hoheto_face_assets_to_card(
        args.template,
        args.face_overlay,
        args.output,
        overwrite=args.overwrite,
    )
    write_json(result, args.report)
    return 0


def _eye_overlay_build(args: argparse.Namespace) -> int:
    result = build_eye_overlay(
        args.source,
        args.output,
        tuple(args.uv_bounds),
        output_size=args.output_size,
        content_width_ratio=args.content_width_ratio,
        content_height_ratio=args.content_height_ratio,
        center_x_ratio=args.center_x_ratio,
        center_y_ratio=args.center_y_ratio,
        overwrite=args.overwrite,
    )
    write_json(result, args.report)
    return 0


def _maker_face_candidate_sheets(args: argparse.Namespace) -> int:
    result = build_maker_face_candidate_sheets(
        args.source,
        args.output_directory,
        columns=args.columns,
        tile_size=args.tile_size,
        overwrite=args.overwrite,
    )
    write_json(result, args.report)
    return 0


def _card_apply_hoheto_maker_face(args: argparse.Namespace) -> int:
    result = apply_hoheto_maker_face_to_card(
        args.template,
        args.left_eye_overlay,
        args.right_eye_overlay,
        args.output,
        overwrite=args.overwrite,
    )
    write_json(result, args.report)
    return 0


def _card_copy_eye_overlays(args: argparse.Namespace) -> int:
    result = copy_eye_overlay_layers_to_card(
        args.template,
        args.overlay_source_card,
        args.output,
        overwrite=args.overwrite,
    )
    write_json(result, args.report)
    return 0


def _card_apply_maker_face_preset(args: argparse.Namespace) -> int:
    result = apply_maker_face_preset_to_card(
        args.template,
        args.preset,
        args.output,
        overwrite=args.overwrite,
    )
    write_json(result, args.report)
    return 0


def _card_apply_afu_pupil_eyeover(args: argparse.Namespace) -> int:
    result = apply_afu_pupil_eyeover_to_card(
        args.template,
        args.preset,
        args.left_eye_overlay,
        args.right_eye_overlay,
        args.output,
        overwrite=args.overwrite,
    )
    write_json(result, args.report)
    return 0


def _card_apply_face_material_preset(args: argparse.Namespace) -> int:
    result = apply_face_material_preset_to_card(
        args.template,
        args.preset,
        args.output,
        overwrite=args.overwrite,
    )
    write_json(result, args.report)
    return 0


def _card_apply_abmx(args: argparse.Namespace) -> int:
    result = apply_abmx_to_card(
        args.template,
        args.preset,
        args.output,
        overwrite=args.overwrite,
    )
    write_json(result, args.report)
    return 0


def _model_inspect(args: argparse.Namespace) -> int:
    result = inspect_blend(
        args.model,
        args.output,
        blender=args.blender,
        export_dir=args.export_dir,
        include_hidden=args.include_hidden,
    )
    summary = {
        "output": str(Path(args.output).resolve()),
        "object_count": result["summary"]["object_count"],
        "mesh_count": result["summary"]["mesh_count"],
        "armature_count": result["summary"]["armature_count"],
        "total_vertices": result["summary"]["total_vertices"],
        "classifications": result["summary"]["classifications"],
    }
    write_json(summary, None)
    return 0


def _model_render_reference(args: argparse.Namespace) -> int:
    write_json(
        render_blend_reference(
            args.model,
            args.output_dir,
            objects=args.objects,
            prefix=args.prefix,
            resolution=args.resolution,
            blender=args.blender,
        ),
        None,
    )
    return 0


def _mesh_render_reference(args: argparse.Namespace) -> int:
    write_json(
        render_mesh_reference(
            args.mesh,
            args.output_dir,
            prefix=args.prefix,
            up_axis=args.up_axis,
            front_axis=args.front_axis,
            front_sign=args.front_sign,
            resolution=args.resolution,
            blender=args.blender,
        ),
        None,
    )
    return 0


def _blender_request(args: argparse.Namespace) -> int:
    payload_text = args.payload
    if payload_text.startswith("@"):
        payload_text = Path(payload_text[1:]).read_text(encoding="utf-8")
    payload = json.loads(payload_text)
    if not isinstance(payload, dict):
        raise ValueError("Blender request payload must be a JSON object")
    response = request_blender(
        args.game_root,
        args.action,
        payload,
        timeout=args.timeout,
    )
    write_json(response, args.output)
    return 0 if response.get("ok") else 2


def _fit_new(args: argparse.Namespace) -> int:
    face = list(FACE_DEFAULTS)
    body = list(BODY_DEFAULTS)
    metadata: dict[str, object] = {"source": "koikatu defaults"}
    if args.capture:
        fit = FitResult.from_capture(args.capture)
        fit.save(args.output)
        write_json({"output": str(Path(args.output).resolve()), "range_violations": fit.range_violations()}, None)
        return 0
    if args.card:
        inspection = inspect_card(args.card)
        face = [entry["value"] for entry in inspection["face_sliders"]]
        body = [entry["value"] for entry in inspection["body_sliders"]]
        metadata = {"source_card": inspection["path"]}
    fit = FitResult(face=face, body=body, metadata=metadata)
    fit.save(args.output)
    write_json({"output": str(Path(args.output).resolve()), "range_violations": fit.range_violations()}, None)
    return 0


def _fit_solve(args: argparse.Namespace) -> int:
    response = json.loads(Path(args.response).read_text(encoding="utf-8"))
    target = json.loads(Path(args.target).read_text(encoding="utf-8"))
    validated_response = validate_response_data(response, enforce_contract=True)
    validated_target = validate_target_data(target)
    response_feature_names = validated_response["feature_names"]
    if response_feature_names is not None and response_feature_names != validated_target["feature_names"]:
        raise ValueError("target feature_names do not match the response feature order")
    solved, metrics = solve_response_model(
        response,
        validated_target["features"],
        lower=args.lower,
        upper=args.upper,
        regularization=args.regularization,
        active_slider_names=args.active_sliders,
    )
    domain = response["domain"]
    defaults = FitResult.load(args.base_fit)
    if domain == "face":
        defaults.face = solved
    elif domain == "body":
        defaults.body = solved
    else:
        raise ValueError(f"unsupported domain: {domain!r}")
    solver_metrics = dict(defaults.metadata.get("solver_metrics_by_domain", {}))
    solver_metrics[domain] = metrics
    responses = dict(defaults.metadata.get("responses", {}))
    responses[domain] = str(Path(args.response).resolve())
    targets = dict(defaults.metadata.get("targets", {}))
    targets[domain] = str(Path(args.target).resolve())
    defaults.metadata.update(
        {
            "solver_metrics_by_domain": solver_metrics,
            "responses": responses,
            "targets": targets,
        }
    )
    defaults.save(args.output)
    write_json({"output": str(Path(args.output).resolve()), "metrics": metrics}, None)
    return 0


def _fit_compare_capture(args: argparse.Namespace) -> int:
    result = compare_fit_capture(args.fit, args.capture, tolerance=args.tolerance)
    write_json(result, args.output)
    return 0 if result["valid"] else 1


def _response_inspect(args: argparse.Namespace) -> int:
    write_json(inspect_response(args.response), args.output)
    return 0


def _response_filter_columns(args: argparse.Namespace) -> int:
    write_json(
        filter_response_columns(
            args.response,
            args.output,
            minimum_relative_strength=args.minimum_relative_strength,
        ),
        None,
    )
    return 0


def _response_rebase(args: argparse.Namespace) -> int:
    overrides: dict[str, float] = {}
    for item in args.feature_weight:
        name, separator, raw_value = item.partition("=")
        if not separator or not name:
            raise ValueError("feature weights must use NAME=VALUE")
        overrides[name] = float(raw_value)
    write_json(
        rebase_response_model(
            args.response,
            args.fit,
            args.output,
            feature_weight_overrides=overrides,
        ),
        None,
    )
    return 0


def _runtime_request(args: argparse.Namespace) -> int:
    request = create_runtime_request(args.action, args.game_root)
    write_json({"action": args.action, "request": str(request)}, None)
    return 0


def _kmt_validate(args: argparse.Namespace) -> int:
    result = validate_hoheto_kmt(args.mod_root, args.kmt_root)
    write_json(result, args.output)
    return 0 if result["valid"] else 1


def _hair_prefab_validate(args: argparse.Namespace) -> int:
    result = validate_hoheto_hair_prefab(args.prefab)
    write_json(result, args.output)
    return 0 if result["valid"] else 1


def _head_asset_build(args: argparse.Namespace) -> int:
    result = build_head_type_asset(
        args.template_asset,
        args.runtime_mesh,
        args.surface_response,
        args.surface_target,
        args.skinning,
        args.output,
        preview_obj_path=args.preview_obj,
        report_path=args.report,
        maximum_skinning_error=args.maximum_skinning_error,
        smoothness=args.smoothness,
        transform_blend_shapes=not args.preserve_blend_shapes,
    )
    write_json(result, None)
    return 0


def _skeleton_compare(args: argparse.Namespace) -> int:
    result = compare_skeletons(args.source_inspection, args.runtime_bones)
    write_json(result, args.output)
    return 0


def _response_project_profile(args: argparse.Namespace) -> int:
    result = project_response_profile(
        args.response,
        args.output,
        up_axis=args.up_axis,
        lateral_axis=args.lateral_axis,
        depth_axis=args.depth_axis,
        front_sign=args.front_sign,
        slices=args.slices,
        bandwidth=args.bandwidth,
    )
    write_json(result, None)
    return 0


def _mesh_profile(args: argparse.Namespace) -> int:
    result = create_mesh_profile_target(
        args.mesh,
        args.output,
        up_axis=args.up_axis,
        lateral_axis=args.lateral_axis,
        depth_axis=args.depth_axis,
        front_sign=args.front_sign,
        slices=args.slices,
        bandwidth=args.bandwidth,
        scale=args.scale,
    )
    write_json(result, None)
    return 0


def _response_project_skeleton(args: argparse.Namespace) -> int:
    write_json(project_bone_response(args.response, args.output), None)
    return 0


def _skeleton_target(args: argparse.Namespace) -> int:
    write_json(create_skeleton_target(args.source_inspection, args.output, scale=args.scale), None)
    return 0


def _response_project_body_sections(args: argparse.Namespace) -> int:
    write_json(project_body_cross_sections(args.mesh_response, args.bone_response, args.output), None)
    return 0


def _body_sections_target(args: argparse.Namespace) -> int:
    write_json(
        create_body_cross_section_target(
            args.mesh,
            args.source_inspection,
            args.output,
            scale=args.scale,
        ),
        None,
    )
    return 0


def _response_project_face_semantics(args: argparse.Namespace) -> int:
    write_json(
        project_face_semantics(
            args.response,
            args.topology_mesh,
            args.eye_reference,
            args.output,
            up_axis=args.up_axis,
            lateral_axis=args.lateral_axis,
            depth_axis=args.depth_axis,
            front_sign=args.front_sign,
            maximum_reference_delta=args.maximum_reference_delta,
        ),
        None,
    )
    return 0


def _face_semantics_target(args: argparse.Namespace) -> int:
    write_json(
        create_face_semantic_target(
            args.mesh,
            args.output,
            up_axis=args.up_axis,
            lateral_axis=args.lateral_axis,
            depth_axis=args.depth_axis,
            front_sign=args.front_sign,
            scale=args.scale,
            eye_reference_path=args.eye_reference,
            mouth_reference_path=args.mouth_reference,
        ),
        None,
    )
    return 0


def _response_project_face_surface(args: argparse.Namespace) -> int:
    write_json(
        project_face_surface(
            args.response,
            args.topology_mesh,
            args.output,
            maximum_reference_delta=args.maximum_reference_delta,
        ),
        None,
    )
    return 0


def _face_surface_target(args: argparse.Namespace) -> int:
    write_json(
        create_face_surface_target(
            args.response,
            args.source_mesh,
            args.source_inspection,
            args.runtime_bones,
            args.output,
            source_armature=args.source_armature,
            source_head_bone=args.source_head_bone,
            runtime_head_bone=args.runtime_head_bone,
            source_up_axis=args.source_up_axis,
            source_lateral_axis=args.source_lateral_axis,
            source_depth_axis=args.source_depth_axis,
            runtime_up_axis=args.runtime_up_axis,
            runtime_lateral_axis=args.runtime_lateral_axis,
            runtime_depth_axis=args.runtime_depth_axis,
            lateral_sign=args.lateral_sign,
            depth_sign=args.depth_sign,
            scale=args.scale,
            maximum_p95_distance=args.maximum_p95_distance,
        ),
        None,
    )
    return 0


def _response_merge(args: argparse.Namespace) -> int:
    write_json(
        merge_response_models(args.responses, args.output, source_weights=args.source_weights),
        None,
    )
    return 0


def _target_merge(args: argparse.Namespace) -> int:
    write_json(merge_target_models(args.targets, args.output), None)
    return 0


def _add_axis_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--up-axis", choices=("x", "y", "z"), required=True)
    parser.add_argument("--lateral-axis", choices=("x", "y", "z"), required=True)
    parser.add_argument("--depth-axis", choices=("x", "y", "z"), required=True)
    parser.add_argument("--front-sign", type=int, choices=(-1, 1), default=-1)


def _add_profile_arguments(parser: argparse.ArgumentParser) -> None:
    _add_axis_arguments(parser)
    parser.add_argument("--slices", type=int, default=11)
    parser.add_argument("--bandwidth", type=float, default=0.055)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kkchara", description="Model-to-Koikatu fitting toolkit")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("rig-debug", help="KKLive live bone capture, bounded previews, restore and offline comparison")
    commands.add_parser("maker-control", help="KKLive background Maker camera, capture and native card I/O")

    doctor = commands.add_parser("doctor", help="check the local toolchain and game paths")
    doctor.set_defaults(func=_doctor)

    model_port_new = commands.add_parser(
        "model-port-new",
        help="create the standard head/clothing/rendering model-port project layout",
    )
    model_port_new.add_argument("destination", type=Path)
    model_port_new.add_argument("--character", required=True)
    model_port_new.add_argument("--project-id", required=True)
    model_port_new.add_argument("--overwrite", action="store_true")
    model_port_new.set_defaults(func=_model_port_new)

    model_port_audit = commands.add_parser(
        "model-port-audit",
        help="audit a model-port project manifest, accepted artifacts, tools, and compatibility links",
    )
    model_port_audit.add_argument("manifest", type=Path)
    model_port_audit.add_argument("--output", type=Path)
    model_port_audit.add_argument("--skip-hashes", action="store_true")
    model_port_audit.set_defaults(func=_model_port_audit)

    release_run = commands.add_parser(
        "release-run",
        help="audit, build, and safely deploy a manifest-driven head or hair zipmod release",
    )
    release_run.add_argument("config", type=Path)
    release_run.add_argument("--stage", choices=("audit", "build", "deploy", "all"), default="audit")
    release_run.add_argument("--confirm-deploy", action="store_true")
    release_run.add_argument("--dry-run", action="store_true")
    release_run.set_defaults(func=_release_run)

    hair_prefab_validate = commands.add_parser(
        "hair-prefab-validate",
        help="validate the generated Hoheto Accessory Hair prefab structure",
    )
    hair_prefab_validate.add_argument("prefab")
    hair_prefab_validate.add_argument("--output")
    hair_prefab_validate.set_defaults(func=_hair_prefab_validate)

    card_inspect = commands.add_parser("card-inspect", help="inspect sliders and extension blocks in a card")
    card_inspect.add_argument("card")
    card_inspect.add_argument("--output")
    card_inspect.set_defaults(func=_card_inspect)

    card_apply = commands.add_parser("card-apply", help="apply a fit result to a template card")
    card_apply.add_argument("template")
    card_apply.add_argument("fit")
    card_apply.add_argument("output")
    card_apply.add_argument("--allow-out-of-range", action="store_true")
    card_apply.add_argument("--overwrite", action="store_true")
    card_apply.set_defaults(func=_card_apply)

    card_apply_hoheto = commands.add_parser(
        "card-apply-hoheto-assets",
        help="derive a card that selects every packaged Hoheto head, clothing, and accessory asset",
    )
    card_apply_hoheto.add_argument("template")
    card_apply_hoheto.add_argument("output")
    card_apply_hoheto.add_argument("--report")
    card_apply_hoheto.add_argument("--overwrite", action="store_true")
    card_apply_hoheto.set_defaults(func=_card_apply_hoheto_assets)

    card_apply_afu_headmod = commands.add_parser(
        "card-apply-afu-headmod",
        help="derive a geometry-only validation card selecting the experimental Afu Head Type",
    )
    card_apply_afu_headmod.add_argument("template")
    card_apply_afu_headmod.add_argument("output")
    card_apply_afu_headmod.add_argument("--strip-face-overlays", action="store_true")
    card_apply_afu_headmod.add_argument("--report")
    card_apply_afu_headmod.add_argument("--overwrite", action="store_true")
    card_apply_afu_headmod.set_defaults(func=_card_apply_afu_headmod)

    card_apply_hoheto_hair = commands.add_parser(
        "card-apply-hoheto-hair",
        help="derive a hair-only card using native No Hair plus the Hoheto Accessory Hair",
    )
    card_apply_hoheto_hair.add_argument("template")
    card_apply_hoheto_hair.add_argument("output")
    card_apply_hoheto_hair.add_argument("--report")
    card_apply_hoheto_hair.add_argument("--overwrite", action="store_true")
    card_apply_hoheto_hair.set_defaults(func=_card_apply_hoheto_hair)

    card_apply_hair_calibration = commands.add_parser(
        "card-apply-hair-calibration",
        help="derive a card by applying a Maker-read-back Blender hair calibration",
    )
    card_apply_hair_calibration.add_argument("template")
    card_apply_hair_calibration.add_argument("calibration")
    card_apply_hair_calibration.add_argument("output")
    card_apply_hair_calibration.add_argument("--report")
    card_apply_hair_calibration.add_argument("--overwrite", action="store_true")
    card_apply_hair_calibration.set_defaults(func=_card_apply_hair_calibration)

    card_apply_hoheto_face = commands.add_parser(
        "card-apply-hoheto-face-assets",
        help="legacy experiment: derive a Head ID 0 card with custom face textures and a KSOX FaceOver",
    )
    card_apply_hoheto_face.add_argument("template")
    card_apply_hoheto_face.add_argument("face_overlay")
    card_apply_hoheto_face.add_argument("output")
    card_apply_hoheto_face.add_argument("--report")
    card_apply_hoheto_face.add_argument("--overwrite", action="store_true")
    card_apply_hoheto_face.set_defaults(func=_card_apply_hoheto_face_assets)

    eye_overlay_build = commands.add_parser(
        "eye-overlay-build",
        help="build a transparent KSOX eye overlay from a source atlas UV rectangle",
    )
    eye_overlay_build.add_argument("source")
    eye_overlay_build.add_argument("output")
    eye_overlay_build.add_argument(
        "--uv-bounds",
        type=float,
        nargs=4,
        required=True,
        metavar=("UMIN", "VMIN", "UMAX", "VMAX"),
    )
    eye_overlay_build.add_argument("--output-size", type=int, default=1024)
    eye_overlay_build.add_argument("--content-width-ratio", type=float, default=0.3759765625)
    eye_overlay_build.add_argument("--content-height-ratio", type=float, default=0.38671875)
    eye_overlay_build.add_argument("--center-x-ratio", type=float, default=0.5)
    eye_overlay_build.add_argument("--center-y-ratio", type=float, default=0.5302734375)
    eye_overlay_build.add_argument("--report")
    eye_overlay_build.add_argument("--overwrite", action="store_true")
    eye_overlay_build.set_defaults(func=_eye_overlay_build)

    candidate_sheets = commands.add_parser(
        "maker-face-candidate-sheets",
        help="render labeled contact sheets from exported native Maker face thumbnails",
    )
    candidate_sheets.add_argument("source")
    candidate_sheets.add_argument("output_directory")
    candidate_sheets.add_argument("--columns", type=int, default=6)
    candidate_sheets.add_argument("--tile-size", type=int, default=160)
    candidate_sheets.add_argument("--report")
    candidate_sheets.add_argument("--overwrite", action="store_true")
    candidate_sheets.set_defaults(func=_maker_face_candidate_sheets)

    card_apply_hoheto_maker_face = commands.add_parser(
        "card-apply-hoheto-maker-face",
        help="derive a Head ID 0 card that preserves Maker face settings and adds only KSOX iris overlays",
    )
    card_apply_hoheto_maker_face.add_argument("template")
    card_apply_hoheto_maker_face.add_argument("left_eye_overlay")
    card_apply_hoheto_maker_face.add_argument("right_eye_overlay")
    card_apply_hoheto_maker_face.add_argument("output")
    card_apply_hoheto_maker_face.add_argument("--report")
    card_apply_hoheto_maker_face.add_argument("--overwrite", action="store_true")
    card_apply_hoheto_maker_face.set_defaults(func=_card_apply_hoheto_maker_face)

    card_copy_eye_overlays = commands.add_parser(
        "card-copy-eye-overlays",
        help="copy only exact left/right KSOX EyeOver layers from a reference card",
    )
    card_copy_eye_overlays.add_argument("template")
    card_copy_eye_overlays.add_argument("overlay_source_card")
    card_copy_eye_overlays.add_argument("output")
    card_copy_eye_overlays.add_argument("--report")
    card_copy_eye_overlays.add_argument("--overwrite", action="store_true")
    card_copy_eye_overlays.set_defaults(func=_card_copy_eye_overlays)

    card_apply_face_preset = commands.add_parser(
        "card-apply-maker-face-preset",
        help="derive a card that changes only allowlisted native Maker face-material fields",
    )
    card_apply_face_preset.add_argument("template")
    card_apply_face_preset.add_argument("preset")
    card_apply_face_preset.add_argument("output")
    card_apply_face_preset.add_argument("--report")
    card_apply_face_preset.add_argument("--overwrite", action="store_true")
    card_apply_face_preset.set_defaults(func=_card_apply_maker_face_preset)

    card_apply_afu_pupil_eyeover = commands.add_parser(
        "card-apply-afu-pupil-eyeover",
        help="derive an Afu Head card with only custom Pupil IDs and sparse EyeOver detail layers",
    )
    card_apply_afu_pupil_eyeover.add_argument("template")
    card_apply_afu_pupil_eyeover.add_argument("preset")
    card_apply_afu_pupil_eyeover.add_argument("left_eye_overlay")
    card_apply_afu_pupil_eyeover.add_argument("right_eye_overlay")
    card_apply_afu_pupil_eyeover.add_argument("output")
    card_apply_afu_pupil_eyeover.add_argument("--report")
    card_apply_afu_pupil_eyeover.add_argument("--overwrite", action="store_true")
    card_apply_afu_pupil_eyeover.set_defaults(func=_card_apply_afu_pupil_eyeover)

    card_apply_face_material_preset = commands.add_parser(
        "card-apply-face-material-preset",
        help="derive a Head ID 0 card with allowlisted Material Editor face texture replacements",
    )
    card_apply_face_material_preset.add_argument("template")
    card_apply_face_material_preset.add_argument("preset")
    card_apply_face_material_preset.add_argument("output")
    card_apply_face_material_preset.add_argument("--report")
    card_apply_face_material_preset.add_argument("--overwrite", action="store_true")
    card_apply_face_material_preset.set_defaults(func=_card_apply_face_material_preset)

    card_apply_abmx = commands.add_parser(
        "card-apply-abmx",
        help="derive a card with a validated ABMX bone-modifier preset",
    )
    card_apply_abmx.add_argument("template")
    card_apply_abmx.add_argument("preset")
    card_apply_abmx.add_argument("output")
    card_apply_abmx.add_argument("--report")
    card_apply_abmx.add_argument("--overwrite", action="store_true")
    card_apply_abmx.set_defaults(func=_card_apply_abmx)

    model_inspect = commands.add_parser("model-inspect", help="inspect a .blend scene in isolated background mode")
    model_inspect.add_argument("model")
    model_inspect.add_argument("--output", required=True)
    model_inspect.add_argument("--blender")
    model_inspect.add_argument("--export-dir")
    model_inspect.add_argument("--include-hidden", action="store_true")
    model_inspect.set_defaults(func=_model_inspect)

    model_render = commands.add_parser(
        "model-render-reference",
        help="render isolated source meshes from standard anatomical views",
    )
    model_render.add_argument("model")
    model_render.add_argument("output_dir")
    model_render.add_argument("--objects", nargs="+", required=True)
    model_render.add_argument("--prefix", required=True)
    model_render.add_argument("--resolution", type=int, default=768)
    model_render.add_argument("--blender")
    model_render.set_defaults(func=_model_render_reference)

    mesh_render = commands.add_parser(
        "mesh-render-reference",
        help="render an OBJ mesh from standard coordinate-aware views",
    )
    mesh_render.add_argument("mesh")
    mesh_render.add_argument("output_dir")
    mesh_render.add_argument("--prefix", required=True)
    mesh_render.add_argument("--up-axis", choices=("x", "y", "z"), required=True)
    mesh_render.add_argument("--front-axis", choices=("x", "y", "z"), required=True)
    mesh_render.add_argument("--front-sign", type=int, choices=(-1, 1), required=True)
    mesh_render.add_argument("--resolution", type=int, default=768)
    mesh_render.add_argument("--blender")
    mesh_render.set_defaults(func=_mesh_render_reference)

    blender_request = commands.add_parser(
        "blender-request",
        help="send a scriptable JSON command to a running KKChara Blender add-on",
    )
    blender_request.add_argument(
        "action",
        choices=SUPPORTED_BLENDER_ACTIONS,
    )
    blender_request.add_argument("--payload", default="{}")
    blender_request.add_argument("--game-root", default=str(DEFAULT_GAME))
    blender_request.add_argument("--timeout", type=float, default=30.0)
    blender_request.add_argument("--output")
    blender_request.set_defaults(func=_blender_request)

    fit_new = commands.add_parser("fit-new", help="create a fit document from defaults, a card, or a capture")
    fit_new.add_argument("output")
    fit_source = fit_new.add_mutually_exclusive_group()
    fit_source.add_argument("--card")
    fit_source.add_argument("--capture")
    fit_new.set_defaults(func=_fit_new)

    fit_solve = commands.add_parser("fit-solve", help="solve one linearized face or body response model")
    fit_solve.add_argument("response")
    fit_solve.add_argument("target")
    fit_solve.add_argument("base_fit")
    fit_solve.add_argument("output")
    fit_solve.add_argument("--lower", type=float, default=0.0)
    fit_solve.add_argument("--upper", type=float, default=1.0)
    fit_solve.add_argument("--regularization", type=float, default=1e-4)
    fit_solve.add_argument("--active-sliders", nargs="+")
    fit_solve.set_defaults(func=_fit_solve)

    fit_compare_capture = commands.add_parser(
        "fit-compare-capture",
        help="compare all 96 fit values with a real runtime capture",
    )
    fit_compare_capture.add_argument("fit", type=Path)
    fit_compare_capture.add_argument("capture", type=Path)
    fit_compare_capture.add_argument("--tolerance", type=float, default=1e-7)
    fit_compare_capture.add_argument("--output", type=Path)
    fit_compare_capture.set_defaults(func=_fit_compare_capture)

    response_inspect = commands.add_parser("response-inspect", help="validate and summarize a sampled response model")
    response_inspect.add_argument("response")
    response_inspect.add_argument("--output")
    response_inspect.set_defaults(func=_response_inspect)

    response_filter = commands.add_parser(
        "response-filter-columns",
        help="zero weak response columns relative to the strongest observed derivative",
    )
    response_filter.add_argument("response")
    response_filter.add_argument("output")
    response_filter.add_argument("--minimum-relative-strength", type=float, required=True)
    response_filter.set_defaults(func=_response_filter_columns)

    response_rebase = commands.add_parser(
        "response-rebase",
        help="rebase a linear response on an accepted fit and optionally override feature weights",
    )
    response_rebase.add_argument("response")
    response_rebase.add_argument("fit")
    response_rebase.add_argument("output")
    response_rebase.add_argument("--feature-weight", action="append", default=[])
    response_rebase.set_defaults(func=_response_rebase)

    runtime_request = commands.add_parser("runtime-request", help="request an action from the in-game bridge plugin")
    runtime_request.add_argument(
        "action",
        choices=("apply", "capture", "capture-tpose", "capture-head-hair", "sample", "sample-abmx", "maker"),
    )
    runtime_request.add_argument("--game-root", default=str(DEFAULT_GAME))
    runtime_request.set_defaults(func=_runtime_request)

    kmt_validate = commands.add_parser("kmt-validate", help="validate the prepared Hoheto KMT mod tree")
    kmt_validate.add_argument("mod_root", type=Path)
    kmt_validate.add_argument("--kmt-root", type=Path)
    kmt_validate.add_argument("--output", type=Path)
    kmt_validate.set_defaults(func=_kmt_validate)

    skeleton_compare = commands.add_parser(
        "skeleton-compare", help="compare source humanoid proportions with a runtime Koikatu bone manifest"
    )
    skeleton_compare.add_argument("source_inspection")
    skeleton_compare.add_argument("runtime_bones")
    skeleton_compare.add_argument("--output")
    skeleton_compare.set_defaults(func=_skeleton_compare)

    response_profile = commands.add_parser(
        "response-project-profile", help="project a raw vertex response into topology-independent axis profiles"
    )
    response_profile.add_argument("response")
    response_profile.add_argument("output")
    _add_profile_arguments(response_profile)
    response_profile.set_defaults(func=_response_project_profile)

    mesh_profile = commands.add_parser("mesh-profile", help="create target axis-profile features from PLY or OBJ")
    mesh_profile.add_argument("mesh")
    mesh_profile.add_argument("output")
    _add_profile_arguments(mesh_profile)
    mesh_profile.add_argument("--scale", type=float, default=1.0)
    mesh_profile.set_defaults(func=_mesh_profile)

    response_skeleton = commands.add_parser(
        "response-project-skeleton", help="project a raw bone response into pose-invariant segment lengths"
    )
    response_skeleton.add_argument("response")
    response_skeleton.add_argument("output")
    response_skeleton.set_defaults(func=_response_project_skeleton)

    skeleton_target = commands.add_parser(
        "skeleton-target", help="create target segment-length features from a Blender inspection"
    )
    skeleton_target.add_argument("source_inspection")
    skeleton_target.add_argument("output")
    skeleton_target.add_argument("--scale", type=float, default=1.0)
    skeleton_target.set_defaults(func=_skeleton_target)

    response_body_sections = commands.add_parser(
        "response-project-body-sections",
        help="project synchronized body mesh and bone responses into bone-local cross-sections",
    )
    response_body_sections.add_argument("mesh_response")
    response_body_sections.add_argument("bone_response")
    response_body_sections.add_argument("output")
    response_body_sections.set_defaults(func=_response_project_body_sections)

    body_sections_target = commands.add_parser(
        "body-sections-target",
        help="create bone-local body cross-section targets from a source mesh and Blender inspection",
    )
    body_sections_target.add_argument("mesh")
    body_sections_target.add_argument("source_inspection")
    body_sections_target.add_argument("output")
    body_sections_target.add_argument("--scale", type=float, default=1.0)
    body_sections_target.set_defaults(func=_body_sections_target)

    response_face_semantics = commands.add_parser(
        "response-project-face-semantics",
        help="project a face response into fixed eye, nose, mouth, and chin measurements",
    )
    response_face_semantics.add_argument("response")
    response_face_semantics.add_argument("topology_mesh")
    response_face_semantics.add_argument("eye_reference")
    response_face_semantics.add_argument("output")
    _add_axis_arguments(response_face_semantics)
    response_face_semantics.add_argument("--maximum-reference-delta", type=float, default=0.005)
    response_face_semantics.set_defaults(func=_response_project_face_semantics)

    face_semantics_target = commands.add_parser(
        "face-semantics-target",
        help="create eye, nose, mouth, and chin target measurements from a source face mesh",
    )
    face_semantics_target.add_argument("mesh")
    face_semantics_target.add_argument("output")
    _add_axis_arguments(face_semantics_target)
    face_semantics_target.add_argument("--scale", type=float, default=1.0)
    face_semantics_target.add_argument("--eye-reference")
    face_semantics_target.add_argument("--mouth-reference")
    face_semantics_target.set_defaults(func=_face_semantics_target)

    response_face_surface = commands.add_parser(
        "response-project-face-surface",
        help="project a raw face response into fixed skin-surface XYZ features",
    )
    response_face_surface.add_argument("response")
    response_face_surface.add_argument("topology_mesh")
    response_face_surface.add_argument("output")
    response_face_surface.add_argument("--maximum-reference-delta", type=float, default=0.005)
    response_face_surface.set_defaults(func=_response_project_face_surface)

    face_surface_target = commands.add_parser(
        "face-surface-target",
        help="align a source head by its bone and create nearest fixed-surface targets",
    )
    face_surface_target.add_argument("response")
    face_surface_target.add_argument("source_mesh")
    face_surface_target.add_argument("source_inspection")
    face_surface_target.add_argument("runtime_bones")
    face_surface_target.add_argument("output")
    face_surface_target.add_argument("--source-armature", default="Armature")
    face_surface_target.add_argument("--source-head-bone", default="Head")
    face_surface_target.add_argument("--runtime-head-bone", default="cf_j_head")
    for prefix, defaults in (("source", ("z", "x", "y")), ("runtime", ("y", "x", "z"))):
        face_surface_target.add_argument(f"--{prefix}-up-axis", choices=("x", "y", "z"), default=defaults[0])
        face_surface_target.add_argument(f"--{prefix}-lateral-axis", choices=("x", "y", "z"), default=defaults[1])
        face_surface_target.add_argument(f"--{prefix}-depth-axis", choices=("x", "y", "z"), default=defaults[2])
    face_surface_target.add_argument("--lateral-sign", type=int, choices=(-1, 1), default=-1)
    face_surface_target.add_argument("--depth-sign", type=int, choices=(-1, 1), default=-1)
    face_surface_target.add_argument("--scale", type=float, default=1.0)
    face_surface_target.add_argument("--maximum-p95-distance", type=float, default=0.12)
    face_surface_target.set_defaults(func=_face_surface_target)

    head_asset_build = commands.add_parser(
        "head-asset-build",
        help="deform a KMT cf_O_face Mesh asset from a captured runtime skinning contract",
    )
    head_asset_build.add_argument("template_asset")
    head_asset_build.add_argument("runtime_mesh")
    head_asset_build.add_argument("surface_response")
    head_asset_build.add_argument("surface_target")
    head_asset_build.add_argument("skinning")
    head_asset_build.add_argument("output")
    head_asset_build.add_argument("--preview-obj")
    head_asset_build.add_argument("--report")
    head_asset_build.add_argument("--maximum-skinning-error", type=float, default=0.001)
    head_asset_build.add_argument("--smoothness", type=float, default=10.0)
    head_asset_build.add_argument(
        "--preserve-blend-shapes",
        action="store_true",
        help="retain the template's native expression deltas byte-for-byte instead of gradient-transforming them",
    )
    head_asset_build.set_defaults(func=_head_asset_build)

    response_merge = commands.add_parser("response-merge", help="merge response models sharing one slider contract")
    response_merge.add_argument("output")
    response_merge.add_argument("responses", nargs="+")
    response_merge.add_argument("--source-weights", nargs="+", type=float)
    response_merge.set_defaults(func=_response_merge)

    target_merge = commands.add_parser("target-merge", help="merge target vectors in response feature order")
    target_merge.add_argument("output")
    target_merge.add_argument("targets", nargs="+")
    target_merge.set_defaults(func=_target_merge)
    return parser


def main(argv: list[str] | None = None) -> int:
    # Keep the diagnostic client's subcommands/options intact; it also supports
    # python -m kkchara.rig_debug without importing the rest of the toolkit.
    effective_argv = list(sys.argv[1:] if argv is None else argv)
    if effective_argv and effective_argv[0] == "maker-control":
        from .maker_control import main as maker_main
        return maker_main(effective_argv[1:])
    if effective_argv and effective_argv[0] == "rig-debug":
        from .rig_debug import main as rig_main
        return rig_main(effective_argv[1:])
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (FileNotFoundError, FileExistsError, RuntimeError, ValueError, KeyError) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
