from __future__ import annotations

import unittest

from fast_pipeline_v001.p3_batch_v001 import _record_summary, _require_route_compatibility


class P3CacheRouteClosureTests(unittest.TestCase):
    def test_local_root_route_rejects_non_local_seed(self) -> None:
        with self.assertRaisesRegex(ValueError, "must consume a LOCAL_ROOT"):
            _require_route_compatibility("LOCAL_ROOT_ACCESSORY", "CLOTHES", "CF_J_ROOT", "slot-local")

    def test_accessory_clothes_route_rejects_clothing_seed(self) -> None:
        with self.assertRaisesRegex(ValueError, "must consume an ACCESSORY_CLOTHES"):
            _require_route_compatibility("ACCESSORY_CLOTHES", "CLOTHES", "CF_J_ROOT", "slot-acc-clothes")

    def test_clothing_route_rejects_local_root_seed(self) -> None:
        with self.assertRaisesRegex(ValueError, "cannot consume LOCAL_ROOT"):
            _require_route_compatibility(
                "CLOTHING", "ACCESSORY_SKINNED_DYNAMIC", "LOCAL_ROOT", "slot-clothing-local"
            )

    def test_clothing_route_rejects_accessory_clothes_seed(self) -> None:
        with self.assertRaisesRegex(ValueError, "cannot consume LOCAL_ROOT or ACCESSORY_CLOTHES"):
            _require_route_compatibility(
                "CLOTHING", "ACCESSORY_CLOTHES", "CF_J_ROOT", "slot-clothing-acc-clothes"
            )

    def test_cache_summary_preserves_public_and_authority_slot_identities(self) -> None:
        record = {
            "cacheKey": "A" * 64,
            "entry": "E:/cache/entry.json",
            "entrySha256": "B" * 64,
            "closure": {"status": "PASS"},
            "rows": {
                "public-slot-b": {
                    "fastSlot": "public-slot-b",
                    "authoritySlot": "shared-authority-slot",
                    "slot": "shared-authority-slot",
                    "fbx": "E:/cache/output.fbx",
                    "fbxSha256": "C" * 64,
                }
            },
        }
        summary = _record_summary(record, "public-slot-b")
        self.assertEqual(summary["fastSlot"], "public-slot-b")
        self.assertEqual(summary["authoritySlot"], "shared-authority-slot")


if __name__ == "__main__":
    unittest.main()
