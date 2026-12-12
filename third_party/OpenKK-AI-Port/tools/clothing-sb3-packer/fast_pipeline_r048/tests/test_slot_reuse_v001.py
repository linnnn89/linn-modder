from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path

from fast_pipeline_v001.slot_reuse_v001 import prepare_slot_construction_slice
from fast_pipeline_v001.util import sha256_file
from fast_pipeline_v001.contracts import _validate_removed_slots


class SlotReuseRegressionTests(unittest.TestCase):
    def test_explicit_retirement_preserves_unchanged_slot_reuse(self):
        self.assertEqual(['ring'], _validate_removed_slots({'top','socks','ring'}, {'top','socks'}, ['ring']))
        for base, current, removed in [({'top','ring'},{'top'},[]), ({'top'},{'top','new'},[]),
                ({'top','ring'},{'top'},['ring','ring']), ({'top','ring'},{'top','ring'},['ring'])]:
            with self.assertRaises(ValueError): _validate_removed_slots(base,current,removed)

    def _document(self, package: Path, bundle_sha: str, bundle_bytes: int) -> dict:
        return {
            "_slotSelection": {
                "mode": "CHANGED_ONLY_REUSE_RECEIPT_V001",
                "changedSlots": ["top"],
                "reusedSlots": ["bot"],
                "baseReceipt": {"path": "E:/base.receipt.json", "sha256": "A" * 64},
                "baseJob": {"path": "E:/base.job.json", "sha256": "B" * 64},
                "basePackage": {"path": str(package), "sha256": sha256_file(package)},
                "baseReceiptDocument": {
                    "sb3": {
                        "finalBundles": {
                            "bot": {
                                "zipEntry": "abdata/chara/co_bot/bot.unity3d",
                                "sha256": bundle_sha,
                                "bytes": bundle_bytes,
                                "sidecars": [],
                            }
                        }
                    }
                },
            }
        }

    def test_changed_only_extracts_and_rehashes_unchanged_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "base.zipmod"
            payload = b"verified reusable bot bundle"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("abdata/chara/co_bot/bot.unity3d", payload)
            source = root / "source.bin"
            source.write_bytes(payload)
            document = self._document(package, sha256_file(source), len(payload))

            result = prepare_slot_construction_slice(
                document=document, temp_root=root / "work",
            )

            self.assertEqual(["top"], result["changedSlots"])
            self.assertEqual(["bot"], result["reusedSlots"])
            self.assertEqual(payload, result["bundles"]["bot"].read_bytes())
            self.assertEqual(sha256_file(source), result["authority"]["extracted"]["bot"]["sha256"])

    def test_reuse_rejects_zip_member_hash_drift(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "base.zipmod"
            payload = b"changed bytes"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("abdata/chara/co_bot/bot.unity3d", payload)
            document = self._document(package, "0" * 64, len(payload))

            with self.assertRaisesRegex(RuntimeError, "hash/size authority changed"):
                prepare_slot_construction_slice(document=document, temp_root=root / "work")


if __name__ == "__main__":
    unittest.main()
