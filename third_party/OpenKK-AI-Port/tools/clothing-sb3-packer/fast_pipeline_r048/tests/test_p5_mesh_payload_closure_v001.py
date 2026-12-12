from __future__ import annotations

import unittest
from pathlib import Path


EDITOR = Path(__file__).resolve().parents[1] / "unity-project/Assets/FastPipeline/Editor"


class P5MeshPayloadClosureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bridge = (EDITOR / "KKCharaSb3P4UnityPrefabBridgeV008.cs").read_text(encoding="utf-8")
        cls.p5 = (EDITOR / "KKCharaUnityP5ComponentsBuilderV002.cs").read_text(encoding="utf-8")

    def test_p5_reuses_full_geometry_fingerprint_without_material_appearance(self):
        signature = "internal static string MeshCorePayloadFingerprint(GameObject root)"
        self.assertIn(signature, self.bridge)
        mesh = self.bridge[self.bridge.index(signature):self.bridge.index("private static Mesh RendererMesh")]
        for payload in (
            "mesh.vertices", "mesh.normals", "mesh.tangents", "mesh.uv", "mesh.uv2",
            "mesh.uv3", "mesh.uv4", "mesh.colors", "mesh.boneWeights", "mesh.bindposes",
            "mesh.GetIndices(submesh)", "mesh.GetBlendShapeFrameVertices",
        ):
            self.assertIn(payload, mesh)
        self.assertNotIn("sharedMaterials", mesh)
        self.assertNotIn("MaterialIdentity", mesh)
        self.assertNotIn("localBounds", mesh)

    def test_shared_p4_identity_includes_mesh_and_keeps_native_transforms(self):
        start = self.p5.index("private static string P4PayloadIdentity(")
        end = self.p5.index("private static Dictionary<string, Bounds> CaptureSkinnedRendererBoundsBeforeMeshRead", start)
        identity = self.p5[start:end]
        self.assertEqual(identity.count("KKCharaSb3P4UnityPrefabBridgeV008.MeshCorePayloadFingerprint(root)"), 1)
        for payload in ("transform.localPosition", "transform.localRotation", "transform.localScale",
                        "skinned.rootBone", "skinned.bones", "PublicFieldIdentity(root, component)"):
            self.assertIn(payload, identity)
        self.assertIn("return Sha256Text(P4PayloadIdentity(root, canonicalSkinnedRendererBounds));", self.p5)

    def test_existing_p5_and_post_exact_reopen_compare_the_shared_identity(self):
        self.assertIn("if (P4PayloadFingerprint(working, acceptedSkinnedRendererBounds) != p4Fingerprint)", self.p5)
        self.assertIn("string freshP4Identity = P4PayloadIdentity(reopened, acceptedSkinnedRendererBounds);", self.p5)
        fresh = self.p5[self.p5.index("private static string ValidateBuiltBundle("):self.p5.index("private static string P4PayloadFingerprint(")]
        self.assertIn("string fresh = P4PayloadFingerprint(root, canonicalSkinnedRendererBounds);", fresh)
        self.assertIn("if (fresh != p4 || RuntimeFingerprint(root) != runtime)", fresh)
        post = self.p5[self.p5.index("public static void AuditPostExactJob("):self.p5.index("private static string ValidateBuiltBundle(")]
        self.assertIn("string p4 = P4PayloadFingerprint(root, canonicalBounds);", post)
        self.assertIn("if (p4 != raw.p4PayloadFingerprintFreshBundle)", post)


if __name__ == "__main__":
    unittest.main()
