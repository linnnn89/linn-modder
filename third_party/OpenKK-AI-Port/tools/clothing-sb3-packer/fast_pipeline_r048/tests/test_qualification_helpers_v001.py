from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001 import qualification_v001 as qualification
from fast_pipeline_v001.util import sha256_file


class QualificationProfileRegressionTests(unittest.TestCase):
    @staticmethod
    def _document(profile_path: Path) -> dict[str, object]:
        slots = [{"id": slot_id} for slot_id in qualification.EXPECTED_SLOT_IDS]
        return {
            "identity": {"character": "Exusiai New Covenant"},
            "slots": slots,
            "qualification": {
                "realBuildProfile": {
                    "path": str(profile_path),
                    "sha256": sha256_file(profile_path),
                }
            },
        }

    def test_profile_requires_exact_nine_slot_set_and_pin(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            profile_path = qualification.REAL_PROFILE_PATH
            document = self._document(profile_path)

            accepted = qualification._validate_real_profile(document)
            self.assertEqual(9, accepted["outputCount"])

            wrong_slots = copy.deepcopy(document)
            wrong_slots["slots"][-1]["id"] = "substituted_slot"
            with self.assertRaisesRegex(RuntimeError, "differs from its pinned nine-slot profile"):
                qualification._validate_real_profile(wrong_slots)

            alternate = Path(directory) / profile_path.name
            alternate.write_bytes(profile_path.read_bytes())
            alternate_document = self._document(alternate)
            with self.assertRaisesRegex(RuntimeError, "tool-owned Exusiai nine-output profile"):
                qualification._validate_real_profile(alternate_document)

            changed_pin = copy.deepcopy(document)
            changed_pin["qualification"]["realBuildProfile"]["sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "Pinned real qualification profile"):
                qualification._validate_real_profile(changed_pin)

    def test_profile_rehashes_nested_package_and_enforces_execution_fields(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "package-authority.json"
            package.write_text('{"package":"authority"}\n', encoding="utf-8")
            package_sha = sha256_file(package)
            profile = root / "profile.json"
            profile_document = {
                "schema": "kkchara.fast-pipeline.release-qualification-real-build-profile.v1",
                "status": "PINNED_REAL_EXUSIAI_NINE_OUTPUT_PROFILE_V001",
                "character": "Exusiai New Covenant",
                "deploy": False,
                "makerPackageAuthority": {"path": str(package), "sha256": package_sha},
                "maxSecondsPerBuild": 120,
                "outputCount": 9,
                "requiredBuildCount": 2,
                "slotIds": list(qualification.EXPECTED_SLOT_IDS),
            }
            profile.write_text(json.dumps(profile_document), encoding="utf-8")
            document = self._document(profile)
            with (
                patch.object(qualification, "REAL_PROFILE_PATH", profile.resolve()),
                patch.object(qualification, "EXPECTED_PACKAGE_AUTHORITY_SHA256", package_sha),
            ):
                qualification._validate_real_profile(document)
                package.write_text('{"package":"changed"}\n', encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Pinned real qualification Maker package authority"):
                    qualification._validate_real_profile(document)

                package.write_text('{"package":"authority"}\n', encoding="utf-8")
                profile_document["deploy"] = True
                profile.write_text(json.dumps(profile_document), encoding="utf-8")
                changed_document = self._document(profile)
                with self.assertRaisesRegex(RuntimeError, "not the pinned Exusiai nine-output authority"):
                    qualification._validate_real_profile(changed_document)


class QualificationR005NegativeRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.predecessor = self.root / "r005.json"
        self.predecessor.write_text('{"status":"R005"}\n', encoding="utf-8")
        predecessor_pin = {
            "path": str(self.predecessor),
            "sha256": sha256_file(self.predecessor),
            "bytes": self.predecessor.stat().st_size,
        }
        self.sidecar = self.root / "r006.json"
        self.sidecar.write_text(
            json.dumps({"predecessorAtomicResult": predecessor_pin}, indent=2) + "\n",
            encoding="utf-8",
        )
        self.document = {
            "slots": [
                {
                    "id": "halo",
                    "acceptedP4": {
                        "r006AtomicSidecar": {
                            "path": str(self.sidecar),
                            "sha256": sha256_file(self.sidecar),
                        }
                    },
                }
            ]
        }

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_only_the_exact_r005_wrapper_rejection_qualifies(self) -> None:
        expected = "R005 sidecar/receipt substitution is forbidden; an R006 wrapper is required"
        with patch.object(qualification, "validate_accepted_r006", side_effect=ValueError(expected)):
            result = qualification._negative_r005_substitution(self.document)
        self.assertEqual(
            "PASS_QUALIFICATION_R005_TOP_LEVEL_SUBSTITUTION_REJECTED_V001",
            result["status"],
        )

        with patch.object(
            qualification,
            "validate_accepted_r006",
            side_effect=ValueError("unrelated validation failure"),
        ):
            with self.assertRaisesRegex(ValueError, "unrelated validation failure"):
                qualification._negative_r005_substitution(self.document)

        with patch.object(qualification, "validate_accepted_r006", side_effect=KeyError("bug")):
            with self.assertRaises(KeyError):
                qualification._negative_r005_substitution(self.document)

    def test_missing_or_changed_predecessor_never_counts_as_the_negative(self) -> None:
        self.predecessor.write_text('{"status":"changed"}\n', encoding="utf-8")
        with patch.object(
            qualification,
            "validate_accepted_r006",
            side_effect=ValueError(
                "R005 sidecar/receipt substitution is forbidden; an R006 wrapper is required"
            ),
        ) as validator:
            with self.assertRaisesRegex(ValueError, "Pinned R005 negative predecessor"):
                qualification._negative_r005_substitution(self.document)
        validator.assert_not_called()

    def test_changed_r006_wrapper_never_selects_a_different_negative_authority(self) -> None:
        self.sidecar.write_text(
            json.dumps(
                {
                    "predecessorAtomicResult": {
                        "path": str(self.predecessor),
                        "sha256": sha256_file(self.predecessor),
                    },
                    "changedAfterQualificationLoad": True,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        with patch.object(
            qualification,
            "validate_accepted_r006",
            side_effect=ValueError(
                "R005 sidecar/receipt substitution is forbidden; an R006 wrapper is required"
            ),
        ) as validator:
            with self.assertRaisesRegex(ValueError, "Pinned accepted R006 negative wrapper"):
                qualification._negative_r005_substitution(self.document)
        validator.assert_not_called()


class QualificationCategoryScopedListIdRegressionTests(unittest.TestCase):
    @staticmethod
    def _slots() -> list[dict[str, object]]:
        categories = [105, 106, 109, 110, 112, 121, 122, 125, 125]
        return [
            {
                "id": f"slot_{index:02d}",
                "route": "LOCAL_ROOT_ACCESSORY",
                "maker": {"category": category},
            }
            for index, category in enumerate(categories)
        ]

    def test_late_failure_is_retry_safe_with_category_scoped_list_ids(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tool_root = root / "tool"
            output = root / "output"
            (tool_root / "schema").mkdir(parents=True)
            (tool_root / "kkchara_p3_to_zipmod_fast_v001.py").write_text("# test\n", encoding="utf-8")
            (tool_root / "dependency-manifest-v001.json").write_text("{}\n", encoding="utf-8")
            (tool_root / "schema" / "kkchara-p3-to-zipmod-fast-pipeline-job.v1.schema.json").write_text(
                "{}\n", encoding="utf-8"
            )
            fixture_path = root / "fixture.json"
            fixture_path.write_text("{}\n", encoding="utf-8")
            fixture_sha = sha256_file(fixture_path)
            slots = self._slots()
            document = {
                "_jobPath": str(root / "qualification-job.json"),
                "_jobSha256": "A" * 64,
                "paths": {"outputDirectory": str(output)},
                "execution": {"deploy": False},
                "identity": {
                    "author": "openkk",
                    "character": "Exusiai New Covenant",
                    "version": "1.0.0",
                    "increment": None,
                    "modName": None,
                    "guid": None,
                },
                "slots": slots,
                "qualification": {
                    "fixtureSet": {"path": str(fixture_path), "sha256": fixture_sha},
                    "realBuildProfile": {"path": str(root / "profile.json"), "sha256": "B" * 64},
                    "requiredRealBuilds": 2,
                    "maxSecondsPerBuild": 120,
                },
            }
            fixture_document = {
                "_jobSha256": fixture_sha,
                "execution": {"operation": "BUILD", "deploy": False},
                "slots": [{"route": "ACCESSORY_CLOTHES"}],
            }
            first_values = [900000, 900000, 900000, 900000, 900000, 900000, 900000, 900000, 900001]
            second_values = [900001, 900001, 900001, 900001, 900001, 900001, 900001, 900002, 900003]
            # 900001 occurs in both raw sets, but never in the same Maker category.
            self.assertIn(900001, set(first_values) & set(second_values))

            def identity(increment: int, values: list[int]) -> dict[str, object]:
                return {
                    "guid": "com.openkk.exusiai.stable",
                    "increment": increment,
                    "modName": f"【openkk】Exusiai New Covenant{increment}",
                    "listIds": {slot["id"]: value for slot, value in zip(slots, values)},
                }

            receipt_triplet = [
                {"deployment": None},
                {"identity": identity(10, first_values)},
                {"identity": identity(11, second_values)},
            ]
            receipts = iter(copy.deepcopy(receipt_triplet + receipt_triplet))
            build_counter = iter(range(6))

            def build_runner(_job: dict[str, object]) -> dict[str, object]:
                ordinal = next(build_counter)
                return {
                    "ordinal": ordinal,
                    "zipmod": {"path": str(root / f"build-{ordinal}.zipmod")},
                }

            def assert_build(**kwargs: object) -> dict[str, object]:
                result = kwargs["result"]
                return {
                    "signatureSha256": "C" * 64,
                    "zipmod": result["zipmod"],
                }

            def run_tests(attempt: Path) -> dict[str, object]:
                log = attempt / "release-qualification-tests-v001.log"
                log.write_text("mock qualification tests: OK\n", encoding="utf-8")
                return {"status": "PASS_TESTS", "returnCode": 0, "log": qualification._pin(log)}

            fixed_paths = (
                output / "release-qualification-tests-v001.log",
                output / "release-benchmark-v001.json",
                output / "release-qualification-v001.json",
                tool_root / "release-manifest-v001.json",
            )
            fixed_resolved = {path.resolve() for path in fixed_paths}
            real_pin = qualification._pin

            def reject_post_commit_final_pin(path: Path) -> dict[str, object]:
                resolved = Path(path).resolve()
                if resolved in fixed_resolved and resolved.exists():
                    raise AssertionError(f"post-commit final authority read: {resolved}")
                return real_pin(path)

            real_publish = qualification._publish_qualification_files
            publication_attempts: list[Path] = []

            def fail_first_publication(
                rows: list[tuple[Path, Path, str]],
                *,
                before_ready: object = None,
            ) -> None:
                self.assertEqual([path.resolve() for path in fixed_paths], [public.resolve() for _, public, _ in rows])
                self.assertTrue(all(staged.is_file() for staged, _, _ in rows))
                staged_parents = {staged.resolve().parent for staged, _, _ in rows}
                self.assertEqual(1, len(staged_parents))
                publication_attempts.append(next(iter(staged_parents)))
                if len(publication_attempts) == 1:
                    raise RuntimeError("injected late qualification publication failure")
                real_publish(rows, before_ready=before_ready)

            with (
                patch.object(qualification, "TOOL_ROOT", tool_root),
                patch.object(qualification, "_pin", side_effect=reject_post_commit_final_pin),
                patch.object(qualification, "_run_tests", side_effect=run_tests),
                patch.object(qualification, "_validate_real_profile", return_value={"outputCount": 9}),
                patch.object(qualification, "_negative_r005_substitution", return_value={"status": "PASS_R005"}),
                patch.object(qualification, "_read_build_receipt", side_effect=lambda _result: next(receipts)),
                patch.object(qualification, "_assert_build", side_effect=assert_build),
                patch.object(qualification, "_semantic_signature", return_value={"semantic": "same"}),
                patch.object(qualification, "_release_files", return_value=[]) as release_files,
                patch.object(qualification, "build_ready_manifest", return_value={"schema": "mock-release"}),
                patch.object(qualification, "_publish_qualification_files", side_effect=fail_first_publication),
            ):
                with self.assertRaisesRegex(RuntimeError, "injected late qualification publication failure"):
                    qualification.run_qualification(
                        document=document,
                        load_job=lambda _path: copy.deepcopy(fixture_document),
                        build_runner=build_runner,
                    )

                for fixed in fixed_paths:
                    self.assertFalse(fixed.exists(), str(fixed))
                self.assertFalse((output / ".qualification-attempts-v001").exists())

                result = qualification.run_qualification(
                    document=document,
                    load_job=lambda _path: copy.deepcopy(fixture_document),
                    build_runner=build_runner,
                )
                with self.assertRaisesRegex(FileExistsError, "Refusing to overwrite"):
                    qualification.run_qualification(
                        document=document,
                        load_job=lambda _path: copy.deepcopy(fixture_document),
                        build_runner=build_runner,
                    )

                # Both attempts freeze before work and compare after work; the
                # successful retry also compares immediately before READY.
                self.assertGreaterEqual(release_files.call_count, 5)

            self.assertEqual(qualification.TERMINAL, result["status"])
            self.assertEqual(2, len(publication_attempts))
            self.assertNotEqual(publication_attempts[0], publication_attempts[1])
            self.assertTrue(all(path.is_file() for path in fixed_paths))
            self.assertFalse((output / ".qualification-attempts-v001").exists())
            self.assertEqual(str(fixed_paths[2].resolve()), result["qualification"]["path"])
            self.assertEqual(str(fixed_paths[1].resolve()), result["benchmark"]["path"])
            self.assertEqual(str(fixed_paths[3].resolve()), result["releaseManifest"]["path"])


class QualificationPublicationRegressionTests(unittest.TestCase):
    def test_pre_ready_freeze_callback_rolls_back_prior_authorities(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            staged_one = root / "stage-one"
            staged_ready = root / "stage-ready"
            staged_one.write_bytes(b"one")
            staged_ready.write_bytes(b"ready")
            final_one = root / "final-one.json"
            final_ready = root / "release-manifest-v001.json"

            def changed_release_closure() -> None:
                raise RuntimeError("release freeze changed immediately before READY")

            with self.assertRaisesRegex(RuntimeError, "immediately before READY"):
                qualification._publish_qualification_files(
                    [
                        (staged_one, final_one, sha256_file(staged_one)),
                        (staged_ready, final_ready, sha256_file(staged_ready)),
                    ],
                    before_ready=changed_release_closure,
                )

            self.assertFalse(final_one.exists())
            self.assertFalse(final_ready.exists())
            self.assertEqual(b"ready", staged_ready.read_bytes())

    def test_preexisting_final_is_preserved_before_any_staged_file_moves(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            staged_one = root / "stage-one"
            staged_two = root / "stage-two"
            staged_one.write_bytes(b"one")
            staged_two.write_bytes(b"two")
            final_one = root / "final-one.json"
            final_two = root / "final-two.json"
            final_two.write_bytes(b"foreign")

            with self.assertRaisesRegex(FileExistsError, "Refusing to overwrite"):
                qualification._publish_qualification_files(
                    [
                        (staged_one, final_one, sha256_file(staged_one)),
                        (staged_two, final_two, sha256_file(staged_two)),
                    ]
                )

            self.assertFalse(final_one.exists())
            self.assertEqual(b"foreign", final_two.read_bytes())
            self.assertEqual(b"one", staged_one.read_bytes())
            self.assertEqual(b"two", staged_two.read_bytes())

    def test_late_target_race_rolls_back_only_the_owned_first_authority(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            staged_one = root / "stage-one"
            staged_two = root / "stage-two"
            staged_one.write_bytes(b"one")
            staged_two.write_bytes(b"two")
            final_one = root / "final-one.json"
            final_two = root / "final-two.json"
            real_rename = os.rename
            calls = 0

            def race_on_second(source: Path, target: Path) -> None:
                nonlocal calls
                calls += 1
                if calls == 2:
                    final_two.write_bytes(b"foreign-race")
                    raise FileExistsError("injected publication target race")
                real_rename(source, target)

            with patch.object(qualification.os, "rename", side_effect=race_on_second):
                with self.assertRaisesRegex(FileExistsError, "injected publication target race"):
                    qualification._publish_qualification_files(
                        [
                            (staged_one, final_one, sha256_file(staged_one)),
                            (staged_two, final_two, sha256_file(staged_two)),
                        ]
                    )

            self.assertFalse(final_one.exists())
            self.assertEqual(b"foreign-race", final_two.read_bytes())
            self.assertEqual(b"two", staged_two.read_bytes())


if __name__ == "__main__":
    unittest.main()
