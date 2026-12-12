from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Callable
from unittest.mock import patch


TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001.contracts import PipelineContractError, load_job
from fast_pipeline_v001.util import sha256_file


class ContractRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(dir=TOOL_ROOT / "tests")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.case_ordinal = 0

        receipt = self.pin("p3-receipt.json", b"{}\n")
        normal_fbx = self.file("normal.fbx", b"normal-fbx")
        half_fbx = self.file("half.fbx", b"half-fbx")
        p4_seed = self.pin("p4-seed.json", b"{}\n")
        p5_seed = self.pin(
            "p5-seed.json",
            json.dumps(
                {
                    "schema": "kkchara.unity.p5-components-job.v2",
                    "rootPolicy": "SOLE_RUNTIME_RIG",
                    "expectedImplantCount": 0,
                    "expectedDynamicBoneCount": 0,
                }
            ).encode("utf-8") + b"\n",
        )
        source_bundle = self.file("exact-source.unity3d", b"source-bundle")
        self.fixture_pin = self.pin("qualification-fixture.json", b"{}\n")
        self.profile_pin = self.pin("qualification-profile.json", b"{}\n")

        self.document: dict[str, Any] = {
            "schema": "kkchara.p3-to-zipmod-fast-pipeline-job.v1",
            "execution": {"operation": "PREFLIGHT", "deploy": False},
            "paths": {
                "modsRoot": str(self.root / "game" / "mods"),
                "outputDirectory": str(self.root / "output"),
                "cacheRoot": str(self.root / "cache"),
                "indexPath": str(self.root / "index.sqlite3"),
            },
            "tools": {
                "blenderExe": r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe",
                "sb3UtilityScriptExe": (
                    r"<OPENKK_ROOT>/tools\portable-tools\SB3UGS\SB3UtilityScript.exe"
                ),
                "unityExe": r"<UNITY56_DIR>",
                "unityProject": str(TOOL_ROOT / "unity-project"),
            },
            "identity": {
                "author": "openkk",
                "character": "Contract Fixture",
                "version": "1.0.0",
            },
            "slots": [
                {
                    "id": "slot_safe",
                    "route": "CLOTHING",
                    "p3Authority": {
                        "status": "ACCEPTED_P3_5",
                        "receipt": receipt,
                    },
                    "states": {
                        "normal": {
                            "rootName": "normal_root",
                            "rigAuthority": "sole_rig",
                            "fbx": str(normal_fbx),
                        },
                        "half": {
                            "rootName": "half_root",
                            "rigAuthority": "sole_rig",
                            "fbx": str(half_fbx),
                        },
                    },
                    "runtime": {
                        "parent": "a_n_body",
                        "rootPolicy": "SOLE_RUNTIME_RIG",
                        "implantCount": 0,
                        "dynamicBoneCount": 0,
                    },
                    "exactMaterial": {
                        "mode": "FULL_EXACT_V003_R006_R007",
                        "mappings": [
                            {
                                "rendererPath": "root/renderer",
                                "submesh": 0,
                                "semanticMaterialId": "fixture.material",
                                "sourceBundle": str(source_bundle),
                                "sourceBundleSha256": sha256_file(source_bundle),
                                "sourceMaterialName": "SourceMaterial",
                                "sourceMaterialPathId": 1,
                                "targetMaterialName": "TargetMaterial",
                                "shader": "Shader Forge/fixture",
                                "textures": [],
                                "textureST": {},
                                "colors": {},
                                "floats": {},
                                "keywords": [],
                                "renderQueue": 2000,
                                "cull": 2,
                                "doubleSided": False,
                            }
                        ],
                    },
                    "maker": {
                        "category": 57,
                        "kind": 0,
                        "name": "Contract Fixture",
                        "mainAB": "chara/clothes/contract_fixture.unity3d",
                        "mainData": "contract_fixture",
                        "listZipPath": "abdata/list/characustom/57_contract_fixture.csv",
                    },
                    "p4JobSeed": p4_seed,
                    "p5JobSeed": p5_seed,
                }
            ],
        }

    def file(self, name: str, payload: bytes) -> Path:
        path = self.root / name
        path.write_bytes(payload)
        return path

    def pin(self, name: str, payload: bytes) -> dict[str, str]:
        path = self.file(name, payload)
        return {"path": str(path), "sha256": sha256_file(path)}

    def write_job(self, document: dict[str, Any]) -> Path:
        self.case_ordinal += 1
        path = self.root / f"job-{self.case_ordinal:03d}.json"
        path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path

    def reject(
        self,
        mutate: Callable[[dict[str, Any]], None],
        pattern: str,
        *,
        document: dict[str, Any] | None = None,
    ) -> None:
        candidate = copy.deepcopy(self.document if document is None else document)
        mutate(candidate)
        with self.assertRaisesRegex((PipelineContractError, ValueError), pattern):
            load_job(self.write_job(candidate))

    def qualify_document(self) -> dict[str, Any]:
        document = copy.deepcopy(self.document)
        document["execution"] = {
            "operation": "QUALIFY",
            "deploy": False,
            "releaseQualification": True,
        }
        document["qualification"] = {
            "fixtureSet": copy.deepcopy(self.fixture_pin),
            "realBuildProfile": copy.deepcopy(self.profile_pin),
            "requiredRealBuilds": 2,
            "maxSecondsPerBuild": 120,
            "requireAccessoryClothesFixture": True,
            "requireR005SubstitutionNegative": True,
        }
        return document

    def test_relative_filesystem_paths_are_rejected(self) -> None:
        cases: tuple[tuple[str, Callable[[dict[str, Any]], None]], ...] = (
            ("modsRoot", lambda job: job["paths"].__setitem__("modsRoot", "relative/mods")),
            (
                "outputDirectory",
                lambda job: job["paths"].__setitem__("outputDirectory", "relative/output"),
            ),
            (
                "blenderExe",
                lambda job: job["tools"].__setitem__("blenderExe", "tools/blender.exe"),
            ),
            (
                "P3 receipt pin",
                lambda job: job["slots"][0]["p3Authority"]["receipt"].__setitem__(
                    "path", "receipt.json"
                ),
            ),
            (
                "state FBX",
                lambda job: job["slots"][0]["states"]["normal"].__setitem__(
                    "fbx", "normal.fbx"
                ),
            ),
            (
                "Exact source bundle",
                lambda job: job["slots"][0]["exactMaterial"]["mappings"][0].__setitem__(
                    "sourceBundle", "source.unity3d"
                ),
            ),
        )
        for label, mutate in cases:
            with self.subTest(field=label):
                self.reject(mutate, "must be an absolute path")

    def test_unsafe_slot_ids_are_rejected(self) -> None:
        for unsafe in ("../slot", "slot/name", "slot name", ".hidden", "配饰"):
            with self.subTest(slot_id=unsafe):
                self.reject(
                    lambda job, value=unsafe: job["slots"][0].__setitem__("id", value),
                    "must be a safe ASCII token",
                )

    def test_public_schema_rejects_unknown_top_level_and_nested_properties(self) -> None:
        self.reject(
            lambda job: job.__setitem__("unexpectedTopLevel", True),
            r"Public schema forbids unknown properties at job:.*unexpectedTopLevel",
        )
        self.reject(
            lambda job: job["slots"][0]["maker"].__setitem__("unexpectedMakerField", 1),
            r"Public schema forbids unknown properties at job\.slots\[0\]\.maker:.*unexpectedMakerField",
        )
        self.reject(
            lambda job: job["slots"][0]["p3Authority"]["receipt"].__setitem__("bytes", 3),
            r"Public schema forbids unknown properties at job\.slots\[0\]\.p3Authority\.receipt:.*bytes",
        )

    def test_non_index_load_forces_full_dependency_rehash(self) -> None:
        with patch(
            "fast_pipeline_v001.contracts.validate_dependency_manifest",
            return_value={"status": "PASS_FAST_PIPELINE_DEPENDENCY_CLOSURE_V001"},
        ) as verifier:
            load_job(self.write_job(copy.deepcopy(self.document)))
        verifier.assert_called_once()
        self.assertIs(verifier.call_args.kwargs.get("force"), True)

    def test_main_ab_rejects_traversal_drive_and_abdata_prefix(self) -> None:
        cases = (
            ("chara/../escape.unity3d", "is unsafe"),
            ("C:/escape.unity3d", "must be a relative zip path"),
            (
                "abdata/chara/clothes/duplicate-prefix.unity3d",
                "without the abdata/ prefix",
            ),
        )
        for value, pattern in cases:
            with self.subTest(main_ab=value):
                self.reject(
                    lambda job, candidate=value: job["slots"][0]["maker"].__setitem__(
                        "mainAB", candidate
                    ),
                    pattern,
                )

    def test_list_zip_path_must_be_beneath_abdata_list(self) -> None:
        for value in (
            "list/characustom/fixture.csv",
            "abdata/chara/fixture.csv",
            "abdata/lists/fixture.csv",
        ):
            with self.subTest(list_zip_path=value):
                self.reject(
                    lambda job, candidate=value: job["slots"][0]["maker"].__setitem__(
                        "listZipPath", candidate
                    ),
                    "must be beneath abdata/list/",
                )

    def test_direct_exact_mapping_requires_and_verifies_source_bundle_sha256(self) -> None:
        accepted = load_job(self.write_job(copy.deepcopy(self.document)))
        mapping = accepted["slots"][0]["exactMaterial"]["mappings"][0]
        self.assertEqual(sha256_file(Path(mapping["sourceBundle"])), mapping["sourceBundleSha256"])

        self.reject(
            lambda job: job["slots"][0]["exactMaterial"]["mappings"][0].pop(
                "sourceBundleSha256"
            ),
            "lacks full exact fields",
        )
        self.reject(
            lambda job: job["slots"][0]["exactMaterial"]["mappings"][0].__setitem__(
                "sourceBundleSha256", "0" * 64
            ),
            "Pinned exact source bundle is missing or changed",
        )

    def test_qualify_fixture_set_is_one_pin_object_not_an_array(self) -> None:
        qualify = self.qualify_document()
        accepted = load_job(self.write_job(copy.deepcopy(qualify)))
        self.assertIsInstance(accepted["qualification"]["fixtureSet"], dict)
        self.assertEqual(self.fixture_pin["sha256"], accepted["qualification"]["fixtureSet"]["sha256"])

        self.reject(
            lambda job: job["qualification"].__setitem__(
                "fixtureSet", [copy.deepcopy(self.fixture_pin)]
            ),
            "qualification.fixtureSet must be an object",
            document=qualify,
        )


if __name__ == "__main__":
    unittest.main()
