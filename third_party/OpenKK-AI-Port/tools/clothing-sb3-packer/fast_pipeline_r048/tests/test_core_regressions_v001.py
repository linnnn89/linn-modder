from __future__ import annotations

import copy
import csv
import io
import json
import sys
import tempfile
import unittest
from unittest import mock
import zipfile
from pathlib import Path


TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001.identity_v001 import reserve_identity
from fast_pipeline_v001.orchestrator import _durable_sb3_result
from fast_pipeline_v001.p3_batch_v001 import _clone_seed, _producer_mode
from fast_pipeline_v001.p3_legacy_compat_v001 import (
    COMPAT_MODE,
    normalize_legacy_v2_cf_j_root_job,
)
from fast_pipeline_v001.package_v001 import (
    DEFAULT_ACCESSORY_COLUMNS,
    build_zipmod,
    discover_bundle_sidecars,
    maker_csv_payload,
)
from fast_pipeline_v001.r006_gate_v001 import validate_accepted_r006
from fast_pipeline_v001.sb3_plan_v001 import (
    _consolidate_p4,
    _p4_scripts,
    _patch_p4_inputs,
    _renderer_rows,
    _validate_stage_report,
)
from fast_pipeline_v001.util import sha256_file
from zipmod_index import ZipmodIndex


EXUSIAI_PROJECT = Path(
    r"<OPENKK_ROOT>\projects\exusiai-new-covenant-koikatu-port\20-clothing"
)
EXUSIAI_ARTIFACT = Path(
    r"<OPENKK_ROOT>\artifacts\exusiai-new-covenant-koikatu-port\20-clothing"
)
V010_TOP_SEED = (
    EXUSIAI_PROJECT
    / "p4-normal-half-v050-v010-r004-v001"
    / "top"
    / "p4-tutorial-job-v050-v010-r004.json"
)
LEGACY_V1_SEED = (
    EXUSIAI_PROJECT
    / "p4top-p3v006-template-exact-v003"
    / "p4-tutorial-job-v003.json"
)
R006_BASE = EXUSIAI_ARTIFACT / "p4-accessories-r006-v052-v014-r006-v001"
R006_SLOTS = ("hair", "halo", "wing_white", "wing_red_cloak")
ACCESSORY_CLOTHES_FIXTURE_SEED = (
    TOOL_ROOT / "qualification" / "jobs" / "exusiai-accessory-clothes-p3-seed-v012-hash-closed-v001.json"
)
REPAIR_V1_SEED = (
    EXUSIAI_PROJECT / "p3-p4-export-contract-v013" / "p3-four-slot-repair-export-job-v013.json"
)


def _accessory_slot(slot_id: str, list_zip_path: str, main_ab: str) -> dict[str, object]:
    return {
        "id": slot_id,
        "route": "LOCAL_ROOT_ACCESSORY",
        "runtime": {"parent": "a_n_headtop"},
        "maker": {
            "category": 121,
            "kind": 0,
            "name": slot_id,
            "mainAB": main_ab,
            "mainData": slot_id + "_asset",
            "listZipPath": list_zip_path,
        },
    }


class LegacyP3CompatibilityRegressionTests(unittest.TestCase):
    def test_fixture_v2_accessory_clothes_routes_to_the_accepted_v001_cf_j_root_contract(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            cloned = _clone_seed(
                ACCESSORY_CLOTHES_FIXTURE_SEED,
                Path(directory) / "output",
                {"22_ACC_WING_RED_CLOAK"},
            )
            self.assertEqual("kkchara.blender.p3-fbx-export-job.v2", cloned["schema"])
            self.assertEqual("ACCESSORY_CLOTHES", cloned["slots"][0]["route"])
            normalized = normalize_legacy_v2_cf_j_root_job(cloned)
            self.assertEqual("ACCEPTED_V001_CF_J_ROOT_COMPAT", _producer_mode(cloned))

        self.assertEqual("kkchara.p3-fbx-export-job.v1", normalized["schema"])
        self.assertEqual("22_ACC_WING_RED_CLOAK", normalized["slots"][0]["id"])
        self.assertEqual("ACCESSORY_CLOTHES", normalized["slots"][0]["route"])
        self.assertEqual("CF_J_ROOT", normalized["slots"][0]["rootMode"])
        self.assertEqual("MATCH_ARMATURE_WORLD", normalized["slots"][0]["rendererHostMatrixMode"])
        self.assertEqual("p_cf_body_00", normalized["slots"][0]["frameHierarchyRoot"])
        self.assertNotIn("exporterCompatibilityFix", normalized)
        self.assertEqual("ACCEPTED_V001_CF_J_ROOT_COMPAT_V001", COMPAT_MODE)

    def test_legacy_compatibility_cannot_bypass_r006_for_local_root(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            cloned = _clone_seed(
                ACCESSORY_CLOTHES_FIXTURE_SEED,
                Path(directory) / "output",
                {"25_ACC_HALO"},
            )
            with self.assertRaisesRegex(ValueError, "not clothes-scoped|cannot consume LOCAL_ROOT"):
                normalize_legacy_v2_cf_j_root_job(cloned)
            with self.assertRaisesRegex(ValueError, "not clothes-scoped|cannot consume LOCAL_ROOT"):
                _producer_mode(cloned)

    def test_nine_slot_repair_v1_seed_uses_the_same_closed_compatibility_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            cloned = _clone_seed(
                REPAIR_V1_SEED,
                Path(directory) / "output",
                {"13_SLOT_PANTYHOSE", "14_SLOT_SHOES", "15_SLOT_GLOVES"},
            )
            normalized = normalize_legacy_v2_cf_j_root_job(cloned)
        self.assertEqual("kkchara.p3-fbx-export-job.v1", normalized["schema"])
        self.assertEqual(
            {"13_SLOT_PANTYHOSE", "14_SLOT_SHOES", "15_SLOT_GLOVES"},
            {row["id"] for row in normalized["slots"]},
        )
        self.assertTrue(all(row["rendererHostMatrixMode"] == "MATCH_ARMATURE_WORLD" for row in normalized["slots"]))

    def test_v4_uses_unified_r006_and_unknown_schema_fails_before_blender(self) -> None:
        self.assertEqual(
            "UNIFIED_R006_V4",
            _producer_mode({"schema": "kkchara.p3-fbx-export-job.v4"}),
        )
        with self.assertRaisesRegex(ValueError, "unsupported P3 seed schema"):
            _producer_mode({"schema": "kkchara.p3-fbx-export-job.v999"})


class PackageGroupingRegressionTests(unittest.TestCase):
    def setUp(self):
        # These fixtures exercise ZIP grouping/sidecars with synthetic bundle
        # bytes. Asset resolution itself has separate negative/real-bundle tests.
        patcher = mock.patch('fast_pipeline_v001.maker_asset_reference_v001._prefab_entries', return_value=[
            {'assetPath': 'assets/' + name + '_asset.prefab', 'type': 'GameObject', 'pathId': i}
            for i, name in enumerate(('streamed', 'hair', 'halo'), 1)])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_streamed_bundle_sidecars_use_their_two_canonical_zip_paths(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / "abdata" / "chara" / "accessory" / "streamed.unity3d"
            bundle.parent.mkdir(parents=True)
            bundle.write_bytes(b"bundle")
            ress = Path(str(bundle) + ".resS")
            resource = bundle.with_suffix(".resource")
            ress.write_bytes(b"texture-stream")
            resource.write_bytes(b"audio-stream")
            slot = _accessory_slot(
                "streamed",
                "abdata/list/characustom/121_openkk_streamed.csv",
                "chara/accessory/streamed.unity3d",
            )
            output = root / "streamed.zipmod"

            result = build_zipmod(
                output=output,
                identity={
                    "guid": "com.openkk.test.streamed",
                    "modName": "streamed",
                    "version": "1.0.0",
                    "author": "openkk",
                    "assetStem": "streamed_000001",
                },
                slots=[slot],
                bundles={"streamed": bundle},
                bundle_sidecars={"streamed": discover_bundle_sidecars(bundle)},
                list_ids={"streamed": 910020},
            )

            with zipfile.ZipFile(output, "r") as archive:
                self.assertEqual(
                    b"texture-stream",
                    archive.read("abdata/chara/accessory/streamed.unity3d.resS"),
                )
                self.assertEqual(
                    b"audio-stream",
                    archive.read("abdata/chara/accessory/streamed.resource"),
                )
            self.assertEqual(
                {"resS", "resource"},
                {row["kind"] for row in result["bundleSidecars"]},
            )
            durable = _durable_sb3_result(
                result={
                    "finalBundles": {
                        "streamed": {
                            "path": str(bundle),
                            "sha256": sha256_file(bundle),
                            "bytes": bundle.stat().st_size,
                        }
                    },
                    "finalBundleSidecars": {
                        "streamed": {
                            "resS": {
                                "path": str(ress),
                                "sha256": sha256_file(ress),
                                "bytes": ress.stat().st_size,
                            },
                            "resource": {
                                "path": str(resource),
                                "sha256": sha256_file(resource),
                                "bytes": resource.stat().st_size,
                            },
                        }
                    },
                },
                mapping={},
                document={"slots": [slot]},
                package=result,
            )
            self.assertEqual(2, len(durable["finalBundles"]["streamed"]["sidecars"]))
            self.assertNotIn("finalBundleSidecars", durable)

            Path(str(bundle) + ".resource").write_bytes(b"ambiguous")
            with self.assertRaisesRegex(RuntimeError, "Unexpected or ambiguous"):
                discover_bundle_sidecars(bundle)

    def test_maker_extra_allows_declared_extension_column(self) -> None:
        slot = _accessory_slot(
            "extended",
            "abdata/list/characustom/121_openkk_extended.csv",
            "chara/accessory/extended.unity3d",
        )
        slot["maker"]["columns"] = [*DEFAULT_ACCESSORY_COLUMNS, "CustomExtension"]
        slot["maker"]["extra"] = {"CustomExtension": "allowed"}

        text = maker_csv_payload(slot, 910010, thumbnail=None).decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO("\n".join(text.splitlines()[3:]))))

        self.assertEqual(1, len(rows))
        self.assertEqual("allowed", rows[0]["CustomExtension"])
        self.assertEqual("910010", rows[0]["ID"])

    def test_maker_extra_rejects_generated_authority_field_collisions(self) -> None:
        reserved = (
            "ID",
            "Kind",
            "Possess",
            "Name",
            "MainManifest",
            "MainAB",
            "MainData",
            "Parent",
            "Sex",
            "ThumbAB",
            "ThumbTex",
        )
        for field in reserved:
            with self.subTest(field=field):
                slot = _accessory_slot(
                    "collision",
                    "abdata/list/characustom/121_openkk_collision.csv",
                    "chara/accessory/collision.unity3d",
                )
                slot["maker"]["extra"] = {field: "forbidden-override"}

                with self.assertRaises(ValueError) as raised:
                    maker_csv_payload(slot, 910011, thumbnail=None)
                self.assertIn("collides with generated authority fields", str(raised.exception))
                self.assertIn(field, str(raised.exception))

    def test_two_maker_rows_share_one_category_list_csv(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first_bundle = root / "first.unity3d"
            second_bundle = root / "second.unity3d"
            first_bundle.write_bytes(b"first-bundle")
            second_bundle.write_bytes(b"second-bundle")
            list_path = "abdata/list/characustom/121_openkk_shared.csv"
            slots = [
                _accessory_slot("hair", list_path, "chara/accessory/hair.unity3d"),
                _accessory_slot("halo", list_path, "chara/accessory/halo.unity3d"),
            ]
            output = root / "grouped.zipmod"

            result = build_zipmod(
                output=output,
                identity={
                    "guid": "com.openkk.test.grouped",
                    "modName": "【openkk】Grouped1",
                    "version": "1.0.0",
                    "author": "openkk",
                    "assetStem": "grouped_000001",
                },
                slots=slots,
                bundles={"hair": first_bundle, "halo": second_bundle},
                list_ids={"hair": 910001, "halo": 910002},
            )

            self.assertEqual("PASS_FAST_PIPELINE_ZIPMOD_FRESH_REOPEN_V001", result["status"])
            with zipfile.ZipFile(output, "r") as archive:
                self.assertEqual(1, archive.namelist().count(list_path))
                text = archive.read(list_path).decode("utf-8-sig")
            lines = text.splitlines()
            self.assertEqual(["121", "0", "0"], lines[:3])
            rows = list(csv.DictReader(io.StringIO("\n".join(lines[3:]))))
            self.assertEqual(["910001", "910002"], [row["ID"] for row in rows])
            self.assertEqual(["hair", "halo"], [row["Name"] for row in rows])
            self.assertEqual(["3", "3"], [row["Sex"] for row in rows])


class StableIdentityRegressionTests(unittest.TestCase):
    def test_successive_identity_reservations_reuse_stable_guid(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            index = ZipmodIndex(root / "index.sqlite3")
            document = {
                "identity": {
                    "character": "Exusiai",
                    "author": "openkk",
                    "version": "1.0.0",
                },
                "paths": {"outputDirectory": str(root / "out")},
                "slots": [
                    {
                        "id": "hair",
                        "maker": {"category": 121},
                    }
                ],
            }

            first_reservation, first = reserve_identity(index, copy.deepcopy(document))
            index.commit(first_reservation.token)
            second_reservation, second = reserve_identity(index, copy.deepcopy(document))

            self.assertEqual((1, 2), (first["increment"], second["increment"]))
            self.assertEqual(first["guid"], second["guid"])
            self.assertEqual(first["stableGuidOwner"], second["stableGuidOwner"])
            self.assertNotEqual(first["modName"], second["modName"])
            self.assertEqual("\u3010openkk\u3011Exusiai1", first["modName"])
            self.assertEqual("\u3010openkk\u3011Exusiai2", second["modName"])
            index.abort(second_reservation.token)


class R006AuthorityRegressionTests(unittest.TestCase):
    def test_real_four_r006_fixtures_reject_top_level_r005_substitution(self) -> None:
        for slot_id in R006_SLOTS:
            with self.subTest(slot=slot_id):
                r006_path = R006_BASE / slot_id / "p4-accessory-runtime-parent-atomic-result-v014-r006.json"
                self.assertTrue(r006_path.is_file(), r006_path)
                r006 = json.loads(r006_path.read_text(encoding="utf-8-sig"))
                r005_pin = r006["predecessorAtomicResult"]
                self.assertTrue(Path(r005_pin["path"]).is_file(), r005_pin["path"])
                slot = {
                    "id": slot_id,
                    "p4JobSeed": r006["job"],
                    "acceptedP4": {
                        "r006AtomicSidecar": r005_pin,
                        "bundle": r006["finalBundle"],
                    },
                }

                with self.assertRaisesRegex(
                    ValueError,
                    "R005 sidecar/receipt substitution is forbidden; an R006 wrapper is required",
                ):
                    validate_accepted_r006(slot)


class P4PlanningRegressionTests(unittest.TestCase):
    def test_v010_top_level_fbx_inputs_patch_without_changing_textures(self) -> None:
        self.assertTrue(V010_TOP_SEED.is_file(), V010_TOP_SEED)
        seed = json.loads(V010_TOP_SEED.read_text(encoding="utf-8-sig"))
        self.assertEqual("kkchara.kklive.p4-tutorial-job.v4.v010", seed["schema"])
        self.assertIsInstance(seed.get("fbxInputs"), list)
        self.assertIsInstance(seed.get("textures"), list)
        original_textures = copy.deepcopy(seed["textures"])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            normal = root / "normal.fbx"
            half = root / "half.fbx"
            normal.write_bytes(b"normal-state")
            half.write_bytes(b"half-state")
            normal_sha256 = sha256_file(normal)
            half_sha256 = sha256_file(half)
            slot = {
                "id": "top",
                "states": {
                    "normal": {"fbx": str(normal)},
                    "half": {"fbx": str(half)},
                },
            }

            _patch_p4_inputs(seed, slot)

        by_id = {row["id"]: row for row in seed["fbxInputs"]}
        self.assertEqual(str(normal), by_id["normal"]["path"])
        self.assertEqual(str(half), by_id["half"]["path"])
        self.assertEqual(normal_sha256, by_id["normal"]["sha256"])
        self.assertEqual(half_sha256, by_id["half"]["sha256"])
        self.assertEqual(original_textures, seed["textures"])

    def test_legacy_v1_seed_script_consolidation_smoke(self) -> None:
        self.assertTrue(LEGACY_V1_SEED.is_file(), LEGACY_V1_SEED)
        seed = json.loads(LEGACY_V1_SEED.read_text(encoding="utf-8-sig"))
        self.assertEqual("kkchara.kklive.p4-tutorial-job.v1", seed["schema"])

        scripts = _p4_scripts(seed)
        lines, final_bundle, reports = _consolidate_p4(
            scripts=scripts,
            output_root=Path(seed["outputRoot"]),
            slot_ordinal=7,
        )

        self.assertEqual('Log("PASS_FAST_P4_IN_MEMORY_SLOT_007")', lines[-1])
        self.assertTrue(str(final_bundle).casefold().endswith(".unity3d"))
        self.assertGreaterEqual(len(reports), 1)
        self.assertTrue(all(Path(report).is_absolute() for report in reports))

    def test_legacy_v1_renderer_authority_is_closed_by_slot_expected_and_submeshes(self) -> None:
        seed = json.loads(LEGACY_V1_SEED.read_text(encoding="utf-8-sig"))
        rows = _renderer_rows(seed)
        self.assertEqual(1, len(rows))
        self.assertEqual(seed["slot"]["targetRendererName"], rows[0]["rendererName"])
        self.assertEqual(seed["expected"]["submeshCount"], len(rows[0]["materials"]))
        self.assertEqual(
            [row["materialName"] for row in sorted(seed["submeshMaterials"], key=lambda row: row["submesh"])],
            rows[0]["materials"],
        )

        malformed = copy.deepcopy(seed)
        malformed["expected"]["finalRendererName"] = "wrong"
        with self.assertRaisesRegex(ValueError, "final renderer authority is inconsistent"):
            _renderer_rows(malformed)


class StageTerminalRegressionTests(unittest.TestCase):
    def test_p4_and_exact_reports_require_one_final_terminal_pass(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cases = (
                ("P4/P4.2", "status=PASS_P4_CLOSED"),
                ("ExactMaterial", "#status\tPASS_EXACT_MATERIAL_CLOSED"),
            )
            for ordinal, (stage, marker) in enumerate(cases):
                with self.subTest(stage=stage, verdict="positive"):
                    report = root / f"positive-{ordinal}.tsv"
                    report.write_text("field=value\n" + marker + "\n", encoding="utf-8")
                    result = _validate_stage_report(report, stage)
                    self.assertEqual(marker.split("\t", 1)[-1].removeprefix("status="), result["terminal"])

                with self.subTest(stage=stage, verdict="terminal-not-last"):
                    report = root / f"negative-trailing-{ordinal}.tsv"
                    report.write_text(marker + "\ntrailing=value\n", encoding="utf-8")
                    with self.assertRaisesRegex(RuntimeError, "not a closed terminal PASS"):
                        _validate_stage_report(report, stage)

                with self.subTest(stage=stage, verdict="failure-field"):
                    report = root / f"negative-failure-{ordinal}.tsv"
                    report.write_text("failureStage=BUILD\n" + marker + "\n", encoding="utf-8")
                    with self.assertRaisesRegex(RuntimeError, "not a closed terminal PASS"):
                        _validate_stage_report(report, stage)


if __name__ == "__main__":
    unittest.main()
