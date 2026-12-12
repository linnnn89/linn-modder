"""Run a registered P3 candidate, including the configured post-build ME material stage."""
import argparse
import json
import sys
from pathlib import Path

from fast_pipeline_v001.candidate_iteration_v001 import run_iteration, compact_result, register_profile
from fast_pipeline_v001.util import read_json


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--slots", nargs="+")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--fresh-export", action="store_true")
    parser.add_argument("--no-deploy", action="store_true")
    parser.add_argument("--base-result", type=Path)
    continuations = parser.add_mutually_exclusive_group()
    continuations.add_argument("--resume", type=Path, help="Reuse a successful build for deployment and its configured material stage")
    continuations.add_argument("--materials-only", type=Path,
                               help="Reuse an earlier successful build for ME materials only; no export, build or deployment")
    parser.add_argument("--defer-materials", action="store_true",
                        help="Prepare converted textures offline but send no runtime ME commands")
    parser.add_argument("--requested-at", help="Actual request timestamp with UTC offset, when available")
    parser.add_argument("--register-from-result", type=Path)
    parser.add_argument("--deployment-config", type=Path)
    parser.add_argument("--post-material-config", type=Path,
                        help="JSON postMaterial configuration to attach when registering a new profile")
    args = parser.parse_args()
    if args.register_from_result:
        if not args.deployment_config:
            parser.error("--register-from-result requires --deployment-config")
        if (args.slots is not None or args.preflight or args.fresh_export or args.no_deploy
                or args.base_result or args.resume or args.materials_only or args.defer_materials):
            parser.error("Profile registration cannot be combined with execution options")
        register_profile(args.register_from_result, args.profile, read_json(args.deployment_config),
                         post_material=read_json(args.post_material_config) if args.post_material_config else None)
        print(json.dumps({"status": "PROFILE_REGISTERED", "profile": str(args.profile)}, ensure_ascii=False))
        return
    if args.deployment_config or args.post_material_config:
        parser.error("--deployment-config and --post-material-config require --register-from-result")
    if args.materials_only and (args.slots is not None or args.preflight or args.fresh_export
                               or args.no_deploy or args.base_result):
        parser.error("--materials-only cannot combine with slots, preflight, fresh-export, no-deploy or base-result")
    result = run_iteration(args.profile, selected=args.slots, fresh_export=args.fresh_export,
                           preflight_only=args.preflight, deploy=not args.no_deploy,
                           base_result=args.base_result, requested_at=args.requested_at, resume=args.resume,
                           defer_materials=args.defer_materials, materials_only=args.materials_only)
    print(json.dumps(compact_result(result), ensure_ascii=False, indent=2))
    if result.get("issues") or result["status"].startswith("FAILED"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
