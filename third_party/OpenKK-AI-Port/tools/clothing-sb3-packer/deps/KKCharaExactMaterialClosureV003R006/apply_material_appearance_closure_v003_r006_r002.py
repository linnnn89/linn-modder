from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

BASE_RUNNER_NAME = "apply_material_appearance_closure_v003_r006.py"
BASE_RUNNER_SHA256 = "3C43FE81C0E6CA4D009B5AFABC8ACFF5DEC84BE4394B1CE763836CFBE8ADE7E2"
COMPATIBILITY_RELEASE = "KKCharaExactMaterialClosureV003R006R002"
IDENTITY_SCALAR = "LEGACY_SCALAR_PATH_AND_SHA256_FIELDS"
IDENTITY_NESTED = "NESTED_PATH_SHA256_OBJECT"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _load_base_runner():
    path = Path(__file__).resolve().with_name(BASE_RUNNER_NAME)
    if not path.is_file() or _sha256(path) != BASE_RUNNER_SHA256:
        raise RuntimeError("Pinned ExactMaterial R006 base runner is missing or changed")
    spec = importlib.util.spec_from_file_location("kkchara_exact_material_r006_base_r002", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load pinned ExactMaterial R006 base runner")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_base = _load_base_runner()
_original_validate_job = _base.validate_job


def _authority_bundle_identity(
    result: dict[str, Any], path_field: str, hash_field: str
) -> tuple[Path, str, str]:
    raw_path = result.get(path_field)
    if isinstance(raw_path, dict):
        nested_path = _base._path(
            raw_path.get("path"), f"inputAuthorityResult.{path_field}.path"
        )
        nested_hash = str(raw_path.get("sha256", "")).strip().upper()
        if not re.fullmatch(r"[0-9A-F]{64}", nested_hash):
            raise ValueError(
                f"inputAuthorityResult.{path_field}.sha256 must be an uppercase SHA256"
            )
        if "bytes" in raw_path:
            nested_bytes = raw_path["bytes"]
            if (
                not isinstance(nested_bytes, int)
                or isinstance(nested_bytes, bool)
                or nested_bytes < 0
                or not nested_path.is_file()
                or nested_path.stat().st_size != nested_bytes
            ):
                raise ValueError(
                    f"inputAuthorityResult.{path_field}.bytes does not match the pinned bundle"
                )
        legacy_hash = result.get(hash_field)
        if legacy_hash is not None:
            normalized_legacy_hash = str(legacy_hash).strip().upper()
            if (
                not re.fullmatch(r"[0-9A-F]{64}", normalized_legacy_hash)
                or normalized_legacy_hash != nested_hash
            ):
                raise ValueError(
                    "Input authority contains conflicting nested and top-level bundle hashes"
                )
        return nested_path, nested_hash, IDENTITY_NESTED

    legacy_path = _base._path(raw_path, f"inputAuthorityResult.{path_field}")
    legacy_hash = str(result.get(hash_field, "")).strip().upper()
    if not re.fullmatch(r"[0-9A-F]{64}", legacy_hash):
        raise ValueError(
            f"inputAuthorityResult.{hash_field} must be an uppercase SHA256"
        )
    return legacy_path, legacy_hash, IDENTITY_SCALAR


def _validate_authority_result(
    document: dict[str, Any], input_bundle: Path
) -> tuple[Path, dict[str, Any]]:
    result_path = _base._require_hash(
        document, "inputAuthorityResult", "inputAuthorityResultSha256"
    )
    result = _base._read_json(result_path)
    expected_status = _base._atom(
        document.get("expectedInputAuthorityStatus"), "expectedInputAuthorityStatus"
    )
    if result.get("status") != expected_status:
        raise ValueError("Input authority result status does not match the exact expected status")
    path_field = _base._atom(
        document.get("inputAuthorityBundlePathField"), "inputAuthorityBundlePathField"
    )
    hash_field = _base._atom(
        document.get("inputAuthorityBundleSha256Field"),
        "inputAuthorityBundleSha256Field",
    )
    closure_field = _base._atom(
        document.get("inputAuthorityMaterialClosureField"),
        "inputAuthorityMaterialClosureField",
    )
    authority_path, authority_hash, identity_format = _authority_bundle_identity(
        result, path_field, hash_field
    )
    if authority_path != input_bundle:
        raise ValueError("Input authority result does not pin the exact input bundle path")
    if authority_hash != _base._sha256(input_bundle):
        raise ValueError("Input authority result does not pin the exact input bundle hash")
    if result.get(closure_field) is not False:
        raise ValueError("Input authority must prove that exact material closure is still pending")
    result["_exactMaterialAuthorityBundleIdentityFormat"] = identity_format
    return result_path, result


_base._validate_authority_result = _validate_authority_result
_base.COMPATIBILITY_RELEASE = COMPATIBILITY_RELEASE


def validate_job(path: Path, *, require_outputs_absent: bool = True) -> dict[str, Any]:
    audit = _original_validate_job(path, require_outputs_absent=require_outputs_absent)
    document = _base._read_json(Path(path).resolve())
    authority = _base._read_json(Path(document["inputAuthorityResult"]).resolve())
    path_field = _base._atom(
        document.get("inputAuthorityBundlePathField"), "inputAuthorityBundlePathField"
    )
    hash_field = _base._atom(
        document.get("inputAuthorityBundleSha256Field"),
        "inputAuthorityBundleSha256Field",
    )
    _, _, identity_format = _authority_bundle_identity(authority, path_field, hash_field)
    audit["compatibilityRelease"] = COMPATIBILITY_RELEASE
    audit["inputAuthorityBundleIdentityFormat"] = identity_format
    audit["legacyScalarAuthorityReceiptSupported"] = True
    audit["nestedPathSha256AuthorityReceiptSupported"] = True
    return audit


_base.validate_job = validate_job


def run_job(path: Path) -> dict[str, Any]:
    return _base.run_job(path)


def __getattr__(name: str):
    return getattr(_base, name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Apply ExactMaterial R006 with backward-compatible scalar or nested "
            "authority bundle receipts."
        )
    )
    parser.add_argument("job", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)
    result = validate_job(args.job) if args.validate_only else run_job(args.job)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
