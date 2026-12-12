from __future__ import annotations

import json
import hashlib
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path

from fast_pipeline_v001.p3_batch_v001 import _clone_seed
from fast_pipeline_v001.sb3_plan_v001 import _exact_lines, _exact_material_batches
from fast_pipeline_v001.util import sha256_file
from benchmark_p3_to_zipmod_v001 import resolve_exported_states
from fast_pipeline_v001.p3_evidence_reuse_v001 import reuse_complete_slot_evidence
from fast_pipeline_v001.native_sha256_v001 import native_sha256_file
from zipmod_index.usn import WindowsUsnJournal


class ExactBatchTests(unittest.TestCase):
    def plan(self, names):
        return {
            "sources": [{"sourceBundle": "E:/source.unity3d", "materials": [
                {"sourceMaterialName": source, "targetMaterialName": target,
                 "stagingMaterialName": "__stage_" + str(i), "sourceMaterialPathId": i + 1,
                 "textureOverrides": []} for i, (source, target) in enumerate(names)
            ]}],
            "renderers": [],
            "monoBehaviourLoadWarningContract": {
                "uniquePathCount": 0, "occurrencesPerPath": 0,
                "residentPhases": [{"name": phase, "uniquePathCount": 0, "occurrencesPerPath": 0}
                                   for phase in ("SOURCE_OPEN", "BIND", "FRESH_AUDIT")],
            },
        }

    def test_independent_names_share_copy_and_apply_commits(self):
        exact = self.plan([(f"source{i}", f"target{i}") for i in range(13)])
        self.assertEqual([13], [len(batch) for batch in _exact_material_batches(exact)])
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            lines, reports = _exact_lines(slot={"route": "CLOTHING"}, exact=exact,
                raw_bundle=root / "raw.unity3d", final_bundle=root / "final.unity3d",
                evidence=root / "evidence", slot_ordinal=1, p4={})
        self.assertEqual(4, sum(line.startswith("unityEditor.SaveUnity3d(") for line in lines))
        copies = [i for i, line in enumerate(lines) if line.startswith("CopyExactMaterial")]
        first_save = next(i for i, line in enumerate(lines) if line.startswith("unityEditor.SaveUnity3d("))
        self.assertLess(max(copies), first_save)
        rehydrates = [i for i, line in enumerate(lines) if line.startswith("RehydrateOrReuse")]
        for first, second in zip(rehydrates, rehydrates[1:]):
            self.assertTrue(any(line.startswith("unityEditor=CommitPendingExactShaderV001(") for line in lines[first:second]))
        self.assertEqual(12, sum(line.startswith("unityEditor=CommitPendingExactShaderV001(") for line in lines))
        self.assertEqual(13, sum(path.name.endswith("fresh-source-exact.tsv") for path in reports))

    def test_repeated_source_and_cross_target_aliases_split_batches(self):
        self.assertEqual([1, 1], [len(x) for x in _exact_material_batches(self.plan([("same", "a"), ("same", "b")]))])
        self.assertEqual([1, 1], [len(x) for x in _exact_material_batches(self.plan([("a", "b"), ("b", "c")]))])

    def test_identity_source_target_is_safe_within_one_row(self):
        self.assertEqual([2], [len(x) for x in _exact_material_batches(self.plan([("a", "a"), ("b", "b")]))])

    def test_source_fanout_and_cross_alias_restore_other_declared_targets(self):
        for pairs, expected in [
            ([("gloves", "gloves"), ("gloves", "left"), ("gloves", "right")],
             ["gloves=gloves"] * 3),
            ([("a", "b"), ("b", "c")], ["", "b=b"]),
            ([("stockings", "left"), ("stockings", "right")], ["", ""]),
        ]:
            with self.subTest(pairs=pairs), tempfile.TemporaryDirectory() as raw:
                root = Path(raw)
                lines, reports = _exact_lines(slot={"route": "CLOTHING"}, exact=self.plan(pairs),
                    raw_bundle=root / "raw.unity3d", final_bundle=root / "final.unity3d",
                    evidence=root / "evidence", slot_ordinal=1, p4={})
                stage = [line for line in lines if line.startswith("PrepareCopiedAppearanceStaging")]
                for line, binding in zip(stage, expected):
                    self.assertIn('identitySourceToTargetCsv="' + binding + '"', line)
                self.assertEqual(len(expected), len(stage))
                self.assertEqual(len(pairs), sum(p.name.endswith("fresh-source-exact.tsv") for p in reports))


class ExplicitStateGroupTests(unittest.TestCase):
    def test_reexport_maps_distinct_normal_half_fbx_and_new_authorities(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            p4 = root / "seed-p4.json"
            p4.write_text(json.dumps({"slot": {"stateRigContract": {"stateGroupId": "top"}}, "materialContract": {},
                                     "fbxInputs": [{"id": "normal"}, {"id": "half"}]}))
            group = root / "group.json"
            group.write_text(json.dumps({"stateGroupId": "top"}))
            rows = []
            for name in ("normal", "half"):
                fbx = root / (name + ".fbx")
                fbx.write_bytes(name.encode())
                rows.append({"slot": name, "fbx": str(fbx), "fbxSha256": sha256_file(fbx),
                             "skinAuthority": str(root / (name + "-skin.json")), "skinAuthoritySha256": "A" * 64,
                             "materialHandoff": str(root / (name + "-material.json")), "materialHandoffSha256": "C" * 64})
            receipt = root / "receipt.json"
            receipt.write_text(json.dumps({"status": "READY_P3_TO_P4_DELIVERY_RECEIPT_V004", "slots": rows,
                "batchAuthority": "batch.json", "batchAuthoritySha256": "B" * 64,
                "stateRigAuthorities": [{"path": str(group), "sha256": sha256_file(group)}]}))
            slot = {"id": "top", "states": {"normal": {}, "half": {}},
                    "p4JobSeed": {"path": str(p4), "sha256": sha256_file(p4)}}
            resolve_exported_states(slot, {"normal": "normal", "half": "half"}, receipt, root)
            self.assertNotEqual(slot["states"]["normal"]["fbx"], slot["states"]["half"]["fbx"])
            patched = json.loads(Path(slot["p4JobSeed"]["path"]).read_text())
            self.assertEqual(str(group), patched["slot"]["stateRigContract"]["p3StateRigAuthority"]["path"])
            self.assertEqual(rows[0]["materialHandoff"], patched["materialContract"]["p3MaterialHandoff"])
            self.assertEqual(str(receipt), slot["p3Authority"]["receipt"]["path"])

    def test_actual_r005_state_group_field_names(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            seed = root / "seed.json"
            seed.write_text(json.dumps({"slots": [{"id": "normal", "stateGroupId": "top"},
                {"id": "half", "stateGroupId": "top"}, {"id": "other"}],
                "stateGroups": [{"id": "top", "normalSlotId": "normal", "halfOffSlotId": "half"}]}))
            selected = _clone_seed(seed, root / "output", {"normal", "half"})
            self.assertEqual(2, len(selected["slots"]))
            self.assertEqual(1, len(selected["stateGroups"]))
            with self.assertRaisesRegex(ValueError, "split state-group"):
                _clone_seed(seed, root / "bad", {"normal"})


class EvidenceReuseTests(unittest.TestCase):
    def test_success_reuse_rehashes_and_invalidates_on_byte_change(self):
        with tempfile.TemporaryDirectory() as raw:
            source = Path(raw) / "source.blend"
            evidence = Path(raw) / "evidence.json"
            source.write_bytes(b"source")
            evidence.write_bytes(b"valid")
            calls = []
            def original(job, slot):
                calls.append(1)
                if evidence.read_bytes() != b"valid":
                    raise ValueError("evidence changed")
                return ("verified",)
            contract = SimpleNamespace(_load_complete_slot_evidence=original,
                _expected_slot_paths=lambda job, slot: {"candidate": evidence})
            job = {"sourceAuthorities": [{"id": "source", "sourceBlend": str(source)}]}
            slot = {"id": "normal", "sourceAuthorityId": "source"}
            with reuse_complete_slot_evidence(contract) as stats:
                self.assertEqual(("verified",), contract._load_complete_slot_evidence(job, slot))
                self.assertEqual(("verified",), contract._load_complete_slot_evidence(job, slot))
                self.assertEqual(1, len(calls))
                evidence.write_bytes(b"wrong")
                with self.assertRaisesRegex(ValueError, "evidence changed"):
                    contract._load_complete_slot_evidence(job, slot)
                with self.assertRaisesRegex(ValueError, "evidence changed"):
                    contract._load_complete_slot_evidence(job, slot)
                self.assertEqual(3, len(calls))
                self.assertEqual(1, stats["reusedCalculations"])
            self.assertIs(original, contract._load_complete_slot_evidence)


class NativeHashAndIndexFilterTests(unittest.TestCase):
    def test_native_hash_matches_hashlib_for_binary_and_multiblock_files(self):
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "bytes.bin"
            for payload in (b"", b"abc", b"a\0b\xff", bytes(range(256)) * 9001):
                path.write_bytes(payload)
                self.assertEqual(hashlib.sha256(payload).hexdigest().upper(), native_sha256_file(path))

    def test_usn_prefilter_keeps_archives_and_directory_invalidation(self):
        cls = WindowsUsnJournal
        for name in ("a.ZIPMOD", "x.zip"):
            self.assertTrue(cls._needs_parent_resolution(name, 0, 0))
        for name in ("report.json", "texture.png", "bundle.unity3d", "x.zipmod.tmp"):
            self.assertFalse(cls._needs_parent_resolution(name, 0, 0))
        self.assertTrue(cls._needs_parent_resolution("directory", cls.USN_REASON_RENAME_OLD_NAME, cls.FILE_ATTRIBUTE_DIRECTORY))
        self.assertTrue(cls._needs_parent_resolution("directory", cls.USN_REASON_FILE_DELETE, cls.FILE_ATTRIBUTE_DIRECTORY))
        self.assertFalse(cls._needs_parent_resolution("directory", 0, cls.FILE_ATTRIBUTE_DIRECTORY))


if __name__ == "__main__":
    unittest.main()
