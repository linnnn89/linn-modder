import copy
import unittest
from pathlib import Path
from unittest.mock import patch

from fast_pipeline_v001.half_weight_reuse_v001 import (
    build_control_point_correspondence, expand_imported_vertex_map, vertex_map_tsv, build_imported_reuse_artifacts,
)


def mesh(vertices, polygons):
    coords = [[index / 16, (index + 1) / 16] for polygon in polygons for index in polygon]
    return {"vertexCount": vertices, "materialSlots": ["cloth"],
            "submeshPolygonMembership": [{"polygon": i, "materialSlot": 0, "vertices": p} for i, p in enumerate(polygons)],
            "uvLayers": [{"name": "UVMap", "coordinates": coords}]}


class HalfWeightReuseTests(unittest.TestCase):
    def setUp(self):
        self.normal = mesh(6, [[0, 1, 2], [3, 4, 5]])
        self.half = mesh(3, [[0, 1, 2]])
        self.half["uvLayers"][0]["coordinates"] = copy.deepcopy(self.normal["uvLayers"][0]["coordinates"][3:])

    def test_subset_is_derived_and_not_copied_by_ordinal(self):
        result = build_control_point_correspondence(self.normal, self.half)
        self.assertEqual([3, 4, 5], result["halfToNormalControlPoints"])

    def test_ambiguous_uv_never_falls_back_to_position_or_ordinal(self):
        self.normal["uvLayers"][0]["coordinates"][:3] = copy.deepcopy(self.normal["uvLayers"][0]["coordinates"][3:])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            build_control_point_correspondence(self.normal, self.half)

    def test_reversed_topology_with_same_uv_fails(self):
        self.half["submeshPolygonMembership"][0]["vertices"] = [0, 2, 1]
        self.half["uvLayers"][0]["coordinates"][1:] = reversed(self.half["uvLayers"][0]["coordinates"][1:])
        with self.assertRaisesRegex(ValueError, "oriented"):
            build_control_point_correspondence(self.normal, self.half)

    def test_explicit_reversed_winding_is_counted_and_not_modified(self):
        self.half["submeshPolygonMembership"][0]["vertices"] = [0, 2, 1]
        self.half["uvLayers"][0]["coordinates"][1:] = reversed(self.half["uvLayers"][0]["coordinates"][1:])
        before = copy.deepcopy(self.half)
        result = build_control_point_correspondence(self.normal, self.half, allow_reversed_faces=True)
        self.assertEqual(1, result["reversedFaceCount"])
        self.assertIn("REVERSED_FACES", result["status"])
        self.assertFalse(result["windingModified"])
        self.assertEqual(before, self.half)

    def ambiguous_positions_fixture(self):
        self.normal["uvLayers"][0]["coordinates"][:3] = copy.deepcopy(self.normal["uvLayers"][0]["coordinates"][3:])
        normal_positions = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (5, 0, 0), (6, 0, 0), (5, 1, 0)]
        return dict(normal_positions=normal_positions, half_positions=normal_positions[3:])

    def test_exact_positions_disambiguate_repeated_uv_only(self):
        options = self.ambiguous_positions_fixture()
        result = build_control_point_correspondence(self.normal, self.half, **options)
        self.assertEqual([3, 4, 5], result["halfToNormalControlPoints"])
        self.assertEqual(3, result["positionDisambiguatedControlPointCount"])
        options["half_positions"][0] = (5.0000000001, 0, 0)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            build_control_point_correspondence(self.normal, self.half, **options)

    def test_same_uv_and_position_still_ambiguous_never_chooses_ordinal(self):
        options = self.ambiguous_positions_fixture()
        options["normal_positions"][:3] = options["normal_positions"][3:]
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            build_control_point_correspondence(self.normal, self.half, **options)

    def test_unique_uv_allows_source_half_shape_changes(self):
        options = dict(normal_positions=[(0, 0, 0)] * 6, half_positions=[(10, 20, 30)] * 3)
        result = build_control_point_correspondence(self.normal, self.half, **options)
        self.assertEqual([3, 4, 5], result["halfToNormalControlPoints"])
        self.assertEqual(0, result["positionDisambiguatedControlPointCount"])

    def native_position_fixture(self):
        options = self.ambiguous_positions_fixture()
        uv = self.normal["uvLayers"][0]["coordinates"]
        normal = [{"submesh": 0, "vertex": index, "uv": [uv[cp]], "position": options["normal_positions"][cp],
                   "indices": [0, 0, 0, 0], "weights": [1, 0, 0, 0]} for index, cp in enumerate([5, 4, 3, 2, 1, 0, 3])]
        half = [{"submesh": 0, "vertex": index, "uv": [uv[cp]], "position": options["normal_positions"][cp],
                 "indices": [0, 0, 0, 0], "weights": [1, 0, 0, 0]} for index, cp in enumerate([4, 5, 3])]
        return options, normal, half

    def test_actual_native_positions_resolve_repeated_uv_without_guessing_cp_label(self):
        options, normal, half = self.native_position_fixture()
        result = expand_imported_vertex_map(self.normal, self.half, normal, half, **options)
        self.assertEqual([1, 0, 2], [row["normalVertex"] for row in result["rows"]])
        self.assertEqual(3, result["nativePositionResolvedVertexCount"])
        self.assertEqual(2, len(result["normalEquivalentNativeVertexGroups"][-1]["vertices"]))
        half[0]["position"] = (6.0000000001, 0, 0)
        with self.assertRaisesRegex(ValueError, "no normal counterpart"):
            expand_imported_vertex_map(self.normal, self.half, normal, half, **options)

    def test_native_import_can_merge_source_points_without_inventing_missing_labels(self):
        options, normal, _ = self.native_position_fixture()
        self.half = copy.deepcopy(self.normal)
        half = copy.deepcopy(normal[:5])
        options["half_positions"] = options["normal_positions"]
        result = expand_imported_vertex_map(self.normal, self.half, normal, half, **options)
        self.assertEqual(5, result["halfImportedVertexCount"])
        self.assertEqual(6, result["controlPointProof"]["halfControlPointCount"])
        self.assertEqual(5, len(result["rows"]))
        self.assertTrue(result["actualImportedVertexCoverageComplete"])
        self.assertGreater(len(result["preparedControlPointLabelsNotRecovered"]), 0)

    def test_equivalent_native_candidates_with_different_weights_fail_before_write(self):
        options, normal, half = self.native_position_fixture()
        normal[6]["indices"] = [1, 0, 0, 0]
        module = "fast_pipeline_v001.half_weight_reuse_v001."
        with patch(module + "_pinned_renderer", side_effect=[self.normal, self.half]), \
             patch(module + "require_file", side_effect=lambda path, **kwargs: path), \
             patch(module + "read_imported_vertex_dump", side_effect=[normal, half]), \
             patch(module + "_position_options", return_value=options), \
             patch(module + "atomic_json_new") as write:
            with self.assertRaisesRegex(ValueError, "inconsistent positive weights"):
                build_imported_reuse_artifacts({}, {}, {"path": "normal", "sha256": "x"}, {"path": "half", "sha256": "x"},
                    Path("never-write.json"), Path("never-write.tsv"), uv_transform="IDENTITY")
            write.assert_not_called()

    def test_changed_material_identity_cannot_reuse_topology_by_uv_alone(self):
        self.half["materialSlots"] = ["different-garment"]
        with self.assertRaisesRegex(ValueError, "material-aware"):
            build_control_point_correspondence(self.normal, self.half)

    def test_actual_imported_order_and_split_vertices_are_explicit(self):
        uvs = self.normal["uvLayers"][0]["coordinates"]
        normal_rows = [{"submesh": 0, "vertex": index, "uv": [uvs[cp]]} for index, cp in enumerate([5, 4, 3, 2, 1, 0, 3])]
        half_rows = [{"submesh": 0, "vertex": index, "uv": [uvs[cp]]} for index, cp in enumerate([4, 5, 3, 3])]
        result = expand_imported_vertex_map(self.normal, self.half, normal_rows, half_rows)
        self.assertEqual("0\t0\t0\t1\n0\t1\t0\t0\n0\t2\t0\t2\n0\t3\t0\t2\n", vertex_map_tsv(result))
        self.assertEqual(1, len(result["normalDuplicateControlPointGroups"]))
        self.assertTrue(result["consumerMustAuditDuplicateWeights"])

    def test_incomplete_dump_fails(self):
        uvs = self.normal["uvLayers"][0]["coordinates"]
        normal_rows = [{"submesh": 0, "vertex": index, "uv": [uvs[index]]} for index in range(6)]
        half_rows = [{"submesh": 0, "vertex": index, "uv": [uvs[index + 3]]} for index in range(2)]
        with self.assertRaisesRegex(ValueError, "omits prepared"):
            expand_imported_vertex_map(self.normal, self.half, normal_rows, half_rows)

    def test_explicit_sb3_negative_v_convention_is_exact_and_required(self):
        uvs = self.normal["uvLayers"][0]["coordinates"]
        normal_rows = [{"submesh": 0, "vertex": index, "uv": [[uvs[index][0], -uvs[index][1]]]} for index in range(6)]
        half_rows = [{"submesh": 0, "vertex": index, "uv": [[uvs[index + 3][0], -uvs[index + 3][1]]]} for index in range(3)]
        with self.assertRaisesRegex(ValueError, "not from prepared"):
            expand_imported_vertex_map(self.normal, self.half, normal_rows, half_rows)
        result = expand_imported_vertex_map(self.normal, self.half, normal_rows, half_rows, uv_transform="NEGATE_V")
        self.assertEqual([3, 4, 5], [row["normalVertex"] for row in result["rows"]])
        half_rows[0]["uv"][0][0] += 0.000001
        with self.assertRaisesRegex(ValueError, "cannot uniquely resolve"):
            expand_imported_vertex_map(self.normal, self.half, normal_rows, half_rows, uv_transform="NEGATE_V")


if __name__ == "__main__":
    unittest.main()
