from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
REGRESSION = ROOT / "real-sb3-positive-regression-v001"
ATTEMPT_TAG = "v001"
TWO_SIDED_ROOT = (
    ROOT.parent
    / "KKCharaTwoSidedAppearanceSourceV001R004"
    / "real-regression-v002"
)
SOURCE_AUTHORITY_TOOL = ROOT.parent / "KKCharaMaterialSourceAuthorityV003"
SOURCE_AUTHORITY_RUNNER = (
    SOURCE_AUTHORITY_TOOL / "generate_material_source_authority_v003.py"
)
SOURCE_AUTHORITY_MANIFEST = SOURCE_AUTHORITY_TOOL / "release-manifest-v001.json"
R006_PLUGIN = ROOT / "KKLiveMaterialAppearanceClosureV003R006R004.dll"
NEGATIVE_ROOT = ROOT / "real-sb3-negative-regression-v001" / "jobs"
CATEGORIES = ("co_top", "co_gloves", "co_shorts", "co_bot")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return value


def write_json(path: Path, value: dict[str, Any]) -> None:
    if path.exists():
        raise FileExistsError(f"Versioned preparation output exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def manifest_record(
    manifest: dict[str, Any], collection: str, role: str
) -> dict[str, str]:
    rows = manifest.get(collection)
    matches = [
        row for row in rows or [] if isinstance(row, dict) and row.get("role") == role
    ]
    if len(matches) != 1:
        raise ValueError(f"Source-authority manifest lacks one {collection} role={role}")
    record = matches[0]
    path = Path(record["path"]).resolve()
    expected = str(record["sha256"]).upper()
    if not path.is_file() or sha256(path) != expected:
        raise ValueError(f"Source-authority manifest record changed: {role} {path}")
    return {"path": str(path), "sha256": expected}


def two_sided_result(category: str) -> dict[str, Any]:
    path = (
        TWO_SIDED_ROOT
        / "evidence"
        / category
        / "two-sided-appearance-source-result-v001-r004.json"
    )
    result = read_json(path)
    output = Path(result["outputBundle"]).resolve()
    materials = result.get("materials")
    if (
        result.get("status")
        != "PASS_KKCHARA_TWO_SIDED_APPEARANCE_SOURCE_V001R004"
        or result.get("allSelectedShaderPassesFixedCullOff") is not True
        or result.get("cullProperty") != ""
        or result.get("cullExpectedValue") != 0
        or not isinstance(materials, list)
        or not materials
        or not output.is_file()
        or sha256(output) != str(result.get("outputBundleSha256", "")).upper()
    ):
        raise ValueError(f"Two-sided R004 source evidence is not authoritative: {category}")
    return result


def prepare_source_authority_jobs() -> int:
    if REGRESSION.exists():
        raise FileExistsError(f"Versioned positive regression root exists: {REGRESSION}")
    manifest = read_json(SOURCE_AUTHORITY_MANIFEST)
    if (
        manifest.get("status") != "READY"
        or manifest.get("productionAuthority") is not True
        or Path(manifest.get("entry", "")).resolve() != SOURCE_AUTHORITY_RUNNER.resolve()
    ):
        raise ValueError("MaterialSourceAuthority V003 manifest is not READY")
    plugin = manifest_record(manifest, "files", "releasedPlugin")
    executable = manifest_record(manifest, "dependencies", "sb3UtilityScript")
    jobs = REGRESSION / "jobs" / "source-authority"
    jobs.mkdir(parents=True)
    for category in CATEGORIES:
        source_result = two_sided_result(category)
        source_bundle = Path(source_result["outputBundle"]).resolve()
        document = {
            "schema": "kkchara.material-source-authority-job.v1",
            "stage": "P4_MATERIAL_SOURCE_AUTHORITY",
            "sb3UtilityScriptExe": executable["path"],
            "sb3UtilityScriptExeSha256": executable["sha256"],
            "pluginDll": plugin["path"],
            "pluginDllSha256": plugin["sha256"],
            "sourceBundle": str(source_bundle),
            "sourceBundleSha256": sha256(source_bundle),
            "materials": [
                {
                    "authorityId": f"r006_positive_{category}_{index:03d}",
                    "sourceMaterialName": row["materialName"],
                    "sourceMaterialPathId": row["materialPathID"],
                }
                for index, row in enumerate(source_result["materials"])
            ],
            "outputAuthority": str(
                REGRESSION
                / "source-authority"
                / category
                / "material-source-authority-v003.json"
            ),
            "evidenceRoot": str(
                REGRESSION / "source-authority" / category / "evidence"
            ),
            "expectedDiagnostics": {"freshOpen1": [], "freshOpen2": []},
            "packageAllowed": False,
            "deployAllowed": False,
        }
        path = jobs / f"{category}-material-source-authority-job-{ATTEMPT_TAG}.json"
        write_json(path, document)
        print(path)
    return 0


def source_authority_lookup() -> tuple[
    dict[str, str], dict[tuple[str, str, int], dict[str, Any]]
]:
    old_to_category: dict[str, str] = {}
    rows: dict[tuple[str, str, int], dict[str, Any]] = {}
    for category in CATEGORIES:
        source_result = two_sided_result(category)
        new_bundle = Path(source_result["outputBundle"]).resolve()
        old_to_category[str(Path(source_result["inputBundle"]).resolve()).casefold()] = category
        authority = read_json(
            REGRESSION
            / "source-authority"
            / category
            / "material-source-authority-v003.json"
        )
        if (
            authority.get("status") != "PASS_KKCHARA_MATERIAL_SOURCE_AUTHORITY_V003"
            or authority.get("freshOpenFingerprintsIdentical") is not True
            or Path(authority.get("sourceBundle", "")).resolve() != new_bundle
            or str(authority.get("sourceBundleSha256", "")).upper()
            != sha256(new_bundle)
        ):
            raise ValueError(f"Material source authority is not accepted: {category}")
        for row in authority["materials"]:
            key = (
                category,
                row["sourceMaterialName"],
                row["sourceMaterialPathId"],
            )
            if key in rows:
                raise ValueError(f"Duplicate material source authority: {key}")
            rows[key] = row
    return old_to_category, rows


def prepare_exact_jobs() -> int:
    jobs = REGRESSION / "jobs" / "exact-material"
    if jobs.exists():
        raise FileExistsError(f"Versioned exact-material jobs exist: {jobs}")
    if not R006_PLUGIN.is_file():
        raise FileNotFoundError(R006_PLUGIN)
    old_to_category, authority_rows = source_authority_lookup()
    jobs.mkdir(parents=True)
    for slot, game_category in (("top", "co_top"), ("bot", "co_bot")):
        base_path = (
            NEGATIVE_ROOT / f"{slot}-real-sb3-negative-regression-job-v001.json"
        )
        document = read_json(base_path)
        document["appearancePluginDll"] = str(R006_PLUGIN)
        document["appearancePluginDllSha256"] = sha256(R006_PLUGIN)
        for source in document["sources"]:
            old_bundle = str(Path(source["sourceBundle"]).resolve()).casefold()
            category = old_to_category.get(old_bundle)
            if category is None:
                raise ValueError(f"No Cull-Off replacement source for {source['sourceBundle']}")
            source_result = two_sided_result(category)
            new_bundle = Path(source_result["outputBundle"]).resolve()
            source["sourceBundle"] = str(new_bundle)
            source["sourceBundleSha256"] = sha256(new_bundle)
            for row in source["materials"]:
                key = (
                    category,
                    row["sourceMaterialName"],
                    row["sourceMaterialPathId"],
                )
                authority = authority_rows.get(key)
                if authority is None:
                    raise ValueError(f"No exact fingerprint authority for {key}")
                row["nonTextureAppearanceFingerprint"] = authority[
                    "nonTextureAppearanceFingerprint"
                ]
                row["fullAppearanceFingerprint"] = authority[
                    "fullAppearanceFingerprint"
                ]
                row["cullProperty"] = ""
                row["cullExpectedValue"] = 0
        document["outputBundle"] = str(
            REGRESSION
            / slot
            / "abdata"
            / "chara"
            / game_category
            / f"exusiai_ncv_{slot}_r006_positive_regression_{ATTEMPT_TAG}.unity3d"
        )
        document["evidenceRoot"] = str(REGRESSION / slot / "evidence")
        path = jobs / f"{slot}-real-sb3-positive-regression-job-{ATTEMPT_TAG}.json"
        write_json(path, document)
        print(path)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("source-authority", "exact-material"))
    args = parser.parse_args()
    if args.mode == "source-authority":
        return prepare_source_authority_jobs()
    return prepare_exact_jobs()


if __name__ == "__main__":
    raise SystemExit(main())
