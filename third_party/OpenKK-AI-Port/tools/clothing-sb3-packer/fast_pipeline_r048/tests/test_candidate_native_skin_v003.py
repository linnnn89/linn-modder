from __future__ import annotations

import math
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "sb3_plugin/KKCharaCandidateSkinV002.cs"


def identity():
    return [[float(r == c) for c in range(4)] for r in range(4)]


def multiply(*matrices):
    result = identity()
    for matrix in matrices:
        result = [[sum(result[r][k] * matrix[k][c] for k in range(4)) for c in range(4)] for r in range(4)]
    return result


def translation(x, y, z):
    result = identity()
    result[3][:3] = x, y, z
    return result


def rotation_x(angle):
    result = identity()
    c, s = math.cos(angle), math.sin(angle)
    result[1][1:3], result[2][1:3] = [c, s], [-s, c]
    return result


def scaling(value):
    result = identity()
    for i in range(3):
        result[i][i] = value
    return result


def delta(left, right):
    return max(abs(left[r][c] - right[r][c]) for r in range(4) for c in range(4))


class CandidateNativeSkinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")

    def test_native_entry_is_explicit_and_legacy_entry_passes_no_native_authority(self):
        legacy = self.source[self.source.index("public static void FinalizeCandidateRendererSkinV002("):
                             self.source.index("public static void FinalizeCandidateRendererNativeSkinV003(")]
        self.assertIn("halfVertexMapTsv, null, tolerance, reportTsv", legacy)
        self.assertIn("public static void AddCandidateRigPreserveWorldV002(", self.source)
        self.assertIn("public static void AddCandidateRigNativeWorldV003(", self.source)
        self.assertIn("Native skin entry requires explicit native rig authority", self.source)
        self.assertIn("nativeTargets == null ? oldBindRow : oldBindRow * oldBoneWorld * Inverse(actualBoneWorld)", self.source)
        self.assertLess(self.source.index("Original FBX bindpose/rest/mesh world closure failed"),
                        self.source.index("Matrix bindRow = nativeTargets == null"))

    def test_proved_basis_change_keeps_skin_product_with_native_scale_and_axis(self):
        angle = math.pi / 2
        host = translation(0.2, -0.1, 0.3)
        old_world = multiply(rotation_x(-angle), translation(0.0, 1.015, 0.03))
        inverse_old = multiply(translation(0.0, -1.015, -0.03), rotation_x(angle))
        native_world = multiply(scaling(0.888), translation(0.0, 0.901, 0.02))
        inverse_native = multiply(translation(0.0, -0.901, -0.02), scaling(1 / 0.888))
        old_bind = multiply(host, inverse_old)
        self.assertLess(delta(multiply(old_bind, old_world), host), 1e-12)
        native_bind = multiply(old_bind, old_world, inverse_native)
        self.assertLess(delta(multiply(native_bind, native_world), host), 1e-12)
        self.assertGreater(delta(multiply(old_bind, native_world), host), 0.5)

    def test_auxiliary_world_survives_native_parent_replacement_using_new_local(self):
        native_parent = multiply(scaling(0.888), translation(0.0, 0.901, 0.02))
        inverse_parent = multiply(translation(0.0, -0.901, -0.02), scaling(1 / 0.888))
        source_aux_world = multiply(rotation_x(-0.4), translation(0.08, 1.12, -0.05))
        new_local = multiply(source_aux_world, inverse_parent)
        self.assertLess(delta(multiply(new_local, native_parent), source_aux_world), 1e-12)
        self.assertIn("native.ContainsKey(path) ? native[path] :", self.source)
        self.assertIn("semanticWorld ? pair.Value : MirrorX * pair.Value * MirrorX", self.source)
        self.assertIn("gameWorld = local * simulated[parent]", self.source)

    def test_fresh_witness_covers_native_targets_source_proof_and_simulated_vertices(self):
        for contract in (
            "result.ContainsKey(rootName)",
            "Native authority must explicitly cover cf_n_height",
            "Native target local matrix contains unsupported shear",
            "targetRows.Count == actual.Count",
            "Unclassified/auxiliary source world was not preserved",
            "Native skin witness original FBX closure is invalid",
            "Native skin witness old bind does not derive from original FBX",
            "oldBindRow * oldBoneWorld * Inverse(nativeSimulation[path])",
            "Native bone replacement/auxiliary-local simulation moved source geometry",
            "#nativeReplacementRestVertexMaxDelta",
        ):
            self.assertIn(contract, self.source)
        self.assertIn("local.Decompose(out scale, out rotation, out translation)", self.source)
        self.assertIn("Delta(local, rebuilt) <= tolerance", self.source)
        self.assertIn("value.position = Vector3.TransformCoordinate(source.Position, importedToHost)", self.source)
        self.assertIn("value.weights = (float[])weightSource.Weights.Clone()", self.source)


if __name__ == "__main__":
    unittest.main()
