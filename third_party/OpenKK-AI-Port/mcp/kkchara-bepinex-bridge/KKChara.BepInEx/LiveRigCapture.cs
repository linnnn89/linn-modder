using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Reflection;
using System.Text;
using UnityEngine;

namespace KKChara.BepInEx
{
    // Called synchronously on Unity's main thread by the existing live bridge.
    // This module returns JSON only; the dispatcher owns request/output paths.
    internal static class LiveRigCapture
    {
        public const string InventorySchema = "kkchara.live-rig-inventory.v1";
        public const string CaptureSchema = "kkchara.live-rig-capture.v1";
        private const string PathFormat = "kkchara.full-sibling-index-path.v1";
        private const BindingFlags FieldFlags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;

        // Every scene-root/child segment contains the actual sibling index, not
        // just a same-name ordinal. Paths are session snapshots; IDs are guards.
        public static string PathOf(Transform transform)
        {
            if (transform == null) return null;
            var parts = new Stack<string>();
            for (var node = transform; node != null; node = node.parent)
                parts.Push(EscapeSegment(node.name) + "[" + node.GetSiblingIndex().ToString(CultureInfo.InvariantCulture) + "]");
            return string.Join("/", parts.ToArray());
        }

        public static string InventoryJson(ChaControl cha)
        {
            if (cha == null) throw new ArgumentNullException("cha");
            var frame = Time.frameCount;
            var rootInverse = cha.transform.worldToLocalMatrix;
            var document = Header(cha, InventorySchema, null, frame, rootInverse);
            var renderers = cha.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            var rows = new List<object>();
            foreach (var renderer in renderers)
            {
                if (renderer == null) continue;
                var row = RendererRow(renderer, rootInverse);
                row["mesh"] = MeshRow(renderer.sharedMesh);
                var bones = renderer.bones;
                var missing = new List<object>();
                for (var index = 0; index < bones.Length; index++)
                    if (bones[index] == null) missing.Add(index);
                row["boneCount"] = bones.Length;
                row["nullBoneIndices"] = missing;
                rows.Add(row);
            }
            document["renderers"] = rows;
            document["rendererCount"] = rows.Count;
            document["physicalComponents"] = PhysicalComponents(cha);
            FinishFrame(document, frame);
            return Encode(document);
        }

        public static string CaptureJson(ChaControl cha, SkinnedMeshRenderer renderer, string requestId, bool includeGeometry)
        {
            if (cha == null) throw new ArgumentNullException("cha");
            if (renderer == null) throw new ArgumentNullException("renderer");
            if (string.IsNullOrEmpty(requestId)) throw new ArgumentException("requestId is required", "requestId");
            if (!IsUnder(renderer.transform, cha.transform))
                throw new ArgumentException("Renderer is not owned by the selected character", "renderer");
            var mesh = renderer.sharedMesh;
            if (mesh == null) throw new InvalidOperationException("Selected renderer has no sharedMesh");

            var frame = Time.frameCount;
            var rootInverse = cha.transform.worldToLocalMatrix;
            var hostRoot = rootInverse * renderer.transform.localToWorldMatrix;
            var bones = renderer.bones;
            var bindposes = mesh.bindposes;
            var weights = mesh.boneWeights;
            var issues = new List<object>();
            var positiveCounts = new int[bones.Length];
            var weightSums = new double[bones.Length];
            var invalidPositiveIndices = 0;
            var negativeWeightEntries = 0;
            var zeroWeightVertices = 0;
            var maxWeightSumError = 0.0;
            for (var vertex = 0; vertex < weights.Length; vertex++)
            {
                var weight = weights[vertex];
                var sum = 0.0;
                for (var lane = 0; lane < 4; lane++)
                {
                    var value = WeightAt(weight, lane);
                    RequireFinite(value);
                    sum += value;
                    if (value < 0) negativeWeightEntries++;
                    if (value <= 0) continue;
                    var index = IndexAt(weight, lane);
                    if (index < 0 || index >= bones.Length) { invalidPositiveIndices++; continue; }
                    weightSums[index] += value;
                    var alreadyCounted = false;
                    for (var previous = 0; previous < lane; previous++)
                        if (WeightAt(weight, previous) > 0 && IndexAt(weight, previous) == index) alreadyCounted = true;
                    if (!alreadyCounted) positiveCounts[index]++;
                }
                if (sum <= 0) zeroWeightVertices++;
                maxWeightSumError = Math.Max(maxWeightSumError, Math.Abs(sum - 1.0));
            }
            if (weights.Length != mesh.vertexCount) issues.Add("boneWeights count differs from vertexCount");
            if (bindposes.Length != bones.Length) issues.Add("bindposes count differs from bones count");
            if (invalidPositiveIndices > 0) issues.Add("Positive weights reference palette indices outside bones[]");
            if (negativeWeightEntries > 0) issues.Add("Negative weight entries exist");
            if (zeroWeightVertices > 0) issues.Add("Vertices with non-positive total weight exist");

            var document = Header(cha, CaptureSchema, requestId, frame, rootInverse);
            document["geometryIncluded"] = includeGeometry;
            document["renderer"] = RendererRow(renderer, rootInverse);
            document["mesh"] = MeshRow(mesh);
            var boneRows = new List<object>();
            for (var index = 0; index < bones.Length; index++)
            {
                var row = TransformRow(bones[index], rootInverse);
                row["index"] = index;
                row["positiveVertexCount"] = positiveCounts[index];
                row["weightSum"] = weightSums[index];
                row["insideCharacter"] = bones[index] != null && IsUnder(bones[index], cha.transform);
                boneRows.Add(row);
                if (bones[index] == null && positiveCounts[index] > 0)
                    issues.Add("Positive-weight null bone at palette index " + index.ToString(CultureInfo.InvariantCulture));
            }
            document["bones"] = boneRows;
            var bindRows = new object[bindposes.Length];
            for (var index = 0; index < bindposes.Length; index++) bindRows[index] = MatrixValues(bindposes[index]);
            document["bindposes"] = bindRows;
            document["weightStats"] = new Dictionary<string, object>
            {
                { "vertexWeightCount", weights.Length }, { "invalidPositiveIndexCount", invalidPositiveIndices },
                { "negativeWeightEntryCount", negativeWeightEntries }, { "zeroWeightVertexCount", zeroWeightVertices },
                { "maxAbsoluteWeightSumError", maxWeightSumError },
                { "positiveVertexCountPolicy", "Unique vertex count per palette entry; repeated positive lanes sum weights but count once" }
            };
            document["vertices"] = null;
            document["boneIndices"] = null;
            document["boneWeights"] = null;
            document["bakedVerticesLocal"] = null;
            document["bakedVerticesRoot"] = null;
            document["bakeMeshPerformed"] = false;
            if (includeGeometry)
            {
                var vertices = mesh.vertices;
                Vector3[] baked;
                var temporary = new Mesh();
                try
                {
                    renderer.BakeMesh(temporary);
                    baked = temporary.vertices;
                }
                finally
                {
                    UnityEngine.Object.Destroy(temporary);
                }
                if (baked.Length != vertices.Length) issues.Add("BakeMesh vertex count differs from sharedMesh vertices");
                document["vertices"] = VectorRows(vertices);
                var indices = new object[weights.Length];
                var values = new object[weights.Length];
                for (var index = 0; index < weights.Length; index++)
                {
                    var weight = weights[index];
                    indices[index] = new int[] { weight.boneIndex0, weight.boneIndex1, weight.boneIndex2, weight.boneIndex3 };
                    values[index] = new float[] { weight.weight0, weight.weight1, weight.weight2, weight.weight3 };
                }
                document["boneIndices"] = indices;
                document["boneWeights"] = values;
                document["bakedVerticesLocal"] = VectorRows(baked);
                var rootVertices = new Vector3[baked.Length];
                for (var index = 0; index < baked.Length; index++) rootVertices[index] = hostRoot.MultiplyPoint3x4(baked[index]);
                document["bakedVerticesRoot"] = VectorRows(rootVertices);
                document["bakeMeshPerformed"] = true;
            }
            document["physicalComponents"] = PhysicalComponents(cha);
            document["issues"] = issues;
            FinishFrame(document, frame);
            return Encode(document);
        }

        private static Dictionary<string, object> Header(ChaControl cha, string schema, string requestId, int frame, Matrix4x4 rootInverse)
        {
            return new Dictionary<string, object>
            {
                { "schema", schema }, { "requestId", requestId }, { "pluginGuid", Plugin.Guid }, { "pluginVersion", Plugin.Version },
                { "capturedAtUtc", DateTime.UtcNow.ToString("O", CultureInfo.InvariantCulture) }, { "frameStart", frame },
                { "captureMode", "READ_ONLY" }, { "canonicalPathFormat", PathFormat },
                { "matrixConvention", "Column vectors; 16 values flattened row-major; no transpose" },
                { "coordinateSpace", "ChaControlRoot" },
                { "currentRootMatrixFormula", "character.worldToLocalMatrix * transform.localToWorldMatrix" },
                { "vertexSpace", "sharedMesh local" }, { "bakedVertexSpace", "BakeMesh renderer local" },
                { "bakedRootFormula", "renderer.host.currentRootMatrix * bakedVerticesLocal" },
                { "sourceSerializedPathIds", "unavailable-in-player; runtime IDs are session-local guards" },
                { "nonFiniteNumberPolicy", "Capture fails; NaN/Infinity are never emitted or silently normalized" },
                { "character", new Dictionary<string, object>
                    {
                        { "name", cha.name }, { "instanceId", cha.GetInstanceID() }, { "path", PathOf(cha.transform) },
                        { "legacyPath", LegacyPath(cha.transform) }, { "coordinateType", Convert.ToInt32(cha.fileStatus.coordinateType) },
                        { "transform", TransformRow(cha.transform, rootInverse) }
                    }
                }
            };
        }

        private static Dictionary<string, object> RendererRow(SkinnedMeshRenderer renderer, Matrix4x4 rootInverse)
        {
            var shapes = new float[renderer.sharedMesh == null ? 0 : renderer.sharedMesh.blendShapeCount];
            for (var index = 0; index < shapes.Length; index++) shapes[index] = renderer.GetBlendShapeWeight(index);
            return new Dictionary<string, object>
            {
                { "name", renderer.name }, { "instanceId", renderer.GetInstanceID() }, { "path", PathOf(renderer.transform) },
                { "legacyPath", LegacyPath(renderer.transform) }, { "sameTypeComponentIndex", SameTypeIndex(renderer) },
                { "host", TransformRow(renderer.transform, rootInverse) }, { "rootBone", TransformRow(renderer.rootBone, rootInverse) },
                { "enabled", renderer.enabled }, { "activeSelf", renderer.gameObject.activeSelf },
                { "activeInHierarchy", renderer.gameObject.activeInHierarchy }, { "quality", (int)renderer.quality },
                { "qualityBlendWeights", (int)QualitySettings.blendWeights }, { "updateWhenOffscreen", renderer.updateWhenOffscreen },
                { "blendShapeWeights", shapes }, { "localBoundsCenter", VectorValues(renderer.localBounds.center) },
                { "localBoundsExtents", VectorValues(renderer.localBounds.extents) }
            };
        }

        private static Dictionary<string, object> MeshRow(Mesh mesh)
        {
            if (mesh == null) return null;
            return new Dictionary<string, object>
            {
                { "name", mesh.name }, { "instanceId", mesh.GetInstanceID() }, { "vertexCount", mesh.vertexCount },
                { "subMeshCount", mesh.subMeshCount }, { "blendShapeCount", mesh.blendShapeCount }, { "isReadable", mesh.isReadable }
            };
        }

        private static Dictionary<string, object> TransformRow(Transform transform, Matrix4x4 rootInverse)
        {
            var row = new Dictionary<string, object> { { "isNull", transform == null } };
            if (transform == null)
            {
                row["name"] = null; row["instanceId"] = 0; row["path"] = null; row["legacyPath"] = null;
                row["parentPath"] = null; row["localPosition"] = null; row["localRotation"] = null; row["localScale"] = null;
                row["localMatrix"] = null; row["worldMatrix"] = null; row["currentRootMatrix"] = null;
                return row;
            }
            var position = transform.localPosition;
            var rotation = transform.localRotation;
            var scale = transform.localScale;
            var world = transform.localToWorldMatrix;
            row["name"] = transform.name; row["instanceId"] = transform.GetInstanceID();
            row["path"] = PathOf(transform); row["legacyPath"] = LegacyPath(transform);
            row["parentPath"] = PathOf(transform.parent); row["siblingIndex"] = transform.GetSiblingIndex();
            row["localPosition"] = VectorValues(position);
            row["localRotation"] = new float[] { rotation.x, rotation.y, rotation.z, rotation.w };
            row["localScale"] = VectorValues(scale);
            row["localMatrix"] = MatrixValues(Matrix4x4.TRS(position, rotation, scale));
            row["worldMatrix"] = MatrixValues(world);
            row["currentRootMatrix"] = MatrixValues(rootInverse * world);
            return row;
        }

        // Mirrors RuntimeStructureCapture's physical-component type/field contracts.
        // Its only public Export API writes a second file and uses JsonUtility; do
        // not call that full exporter or MeshCapture.ExportSkinning (Jacobians).
        private static Dictionary<string, object> PhysicalComponents(ChaControl cha)
        {
            var rows = new List<object>();
            var missingScripts = 0;
            foreach (var component in cha.GetComponentsInChildren<MonoBehaviour>(true))
            {
                if (component == null) { missingScripts++; continue; }
                var type = component.GetType();
                var name = type.FullName;
                if (name != "ModBoneImplantor.BoneImplantProcess" && type.Name != "ChaClothesComponent" &&
                    type.Name != "DynamicBone" && type.Name != "DynamicBoneCollider") continue;
                var row = new Dictionary<string, object>
                {
                    { "type", name }, { "instanceId", component.GetInstanceID() }, { "ownerPath", PathOf(component.transform) },
                    { "ownerLegacyPath", LegacyPath(component.transform) }, { "sameTypeComponentIndex", SameTypeIndex(component) },
                    { "enabled", component.enabled }, { "activeInHierarchy", component.gameObject.activeInHierarchy }
                };
                var fields = new Dictionary<string, object>();
                string[] selected;
                if (name == "ModBoneImplantor.BoneImplantProcess") selected = new string[] { "trfSrc", "trfDst" };
                else if (type.Name == "ChaClothesComponent") selected = new string[] { "rendNormal01", "rendNormal02", "rendNormal03", "rendAlpha01", "rendAlpha02" };
                else if (type.Name == "DynamicBone") selected = new string[] { "m_Root", "m_UpdateRate", "m_Damping", "m_Elasticity", "m_Stiffness", "m_Inert", "m_Radius", "m_Colliders", "m_Exclusions" };
                else selected = new string[] { "m_Center", "m_Radius", "m_Height", "m_Direction", "m_Bound" };
                var unavailable = new List<object>();
                foreach (var fieldName in selected)
                {
                    var field = FindField(type, fieldName);
                    if (field == null) { unavailable.Add(fieldName); continue; }
                    fields[fieldName] = ComponentFieldValue(field.GetValue(component));
                }
                row["fields"] = fields;
                row["unavailableFields"] = unavailable;
                rows.Add(row);
            }
            return new Dictionary<string, object>
            {
                { "scope", "Same-character BoneImplantProcess, ChaClothesComponent, DynamicBone and DynamicBoneCollider summary; not full serialized replay" },
                { "referenceSource", "RuntimeStructureCapture physical-component contracts" },
                { "missingMonoBehaviourCount", missingScripts }, { "components", rows }
            };
        }

        private static object ComponentFieldValue(object value)
        {
            if (value == null) return null;
            var unityObject = value as UnityEngine.Object;
            if (!ReferenceEquals(unityObject, null))
            {
                if (unityObject == null) return null;
                var component = value as Component;
                var gameObject = value as GameObject;
                var transform = component == null ? (gameObject == null ? null : gameObject.transform) : component.transform;
                return new Dictionary<string, object>
                {
                    { "name", unityObject.name }, { "instanceId", unityObject.GetInstanceID() },
                    { "type", value.GetType().FullName }, { "path", PathOf(transform) }, { "legacyPath", LegacyPath(transform) }
                };
            }
            if (value is Vector3) return VectorValues((Vector3)value);
            if (value.GetType().IsEnum) return Convert.ToInt32(value);
            if (value is float || value is double || value is int || value is bool || value is string) return value;
            var list = value as IList;
            if (list != null)
            {
                var rows = new object[list.Count];
                for (var index = 0; index < list.Count; index++) rows[index] = ComponentFieldValue(list[index]);
                return rows;
            }
            return new Dictionary<string, object> { { "unavailableValueType", value.GetType().FullName } };
        }

        private static FieldInfo FindField(Type type, string name)
        {
            for (var current = type; current != null; current = current.BaseType)
            {
                var field = current.GetField(name, FieldFlags | BindingFlags.DeclaredOnly);
                if (field != null) return field;
            }
            return null;
        }

        private static int SameTypeIndex(Component component)
        {
            var sameType = component.gameObject.GetComponents(component.GetType());
            for (var index = 0; index < sameType.Length; index++) if (sameType[index] == component) return index;
            throw new InvalidOperationException("Component no longer belongs to its host");
        }

        private static bool IsUnder(Transform child, Transform root)
        {
            for (var current = child; current != null; current = current.parent) if (current == root) return true;
            return false;
        }

        private static string LegacyPath(Transform transform)
        {
            if (transform == null) return null;
            var parts = new Stack<string>();
            for (var current = transform; current != null; current = current.parent) parts.Push(current.name);
            return string.Join("/", parts.ToArray());
        }

        private static string EscapeSegment(string value)
        {
            return (value ?? "").Replace("%", "%25").Replace("/", "%2F").Replace("\\", "%5C").Replace("[", "%5B").Replace("]", "%5D");
        }

        private static float[] VectorValues(Vector3 value) { return new float[] { value.x, value.y, value.z }; }
        private static object[] VectorRows(Vector3[] values)
        {
            var rows = new object[values.Length];
            for (var index = 0; index < values.Length; index++) rows[index] = VectorValues(values[index]);
            return rows;
        }
        private static float[] MatrixValues(Matrix4x4 matrix)
        {
            var result = new float[16];
            for (var index = 0; index < 16; index++) result[index] = matrix[index / 4, index % 4];
            return result;
        }
        private static int IndexAt(BoneWeight weight, int lane)
        {
            switch (lane) { case 0: return weight.boneIndex0; case 1: return weight.boneIndex1; case 2: return weight.boneIndex2; default: return weight.boneIndex3; }
        }
        private static float WeightAt(BoneWeight weight, int lane)
        {
            switch (lane) { case 0: return weight.weight0; case 1: return weight.weight1; case 2: return weight.weight2; default: return weight.weight3; }
        }
        private static void FinishFrame(Dictionary<string, object> document, int frame)
        {
            var end = Time.frameCount;
            if (end != frame) throw new InvalidOperationException("Frame changed during live rig snapshot");
            document["frameEnd"] = end;
            document["sameFrame"] = true;
        }

        // Strict, dependency-free writer for the finite primitive/plain-array
        // graph above. Never pass Unity objects or JsonUtility into this writer.
        private static string Encode(object value)
        {
            var builder = new StringBuilder(32768);
            AppendJson(builder, value);
            return builder.ToString();
        }
        private static void AppendJson(StringBuilder builder, object value)
        {
            if (value == null) { builder.Append("null"); return; }
            if (value is string) { AppendString(builder, (string)value); return; }
            if (value is bool) { builder.Append((bool)value ? "true" : "false"); return; }
            if (value is float)
            {
                RequireFinite((float)value);
                builder.Append(((float)value).ToString("R", CultureInfo.InvariantCulture)); return;
            }
            if (value is double)
            {
                var number = (double)value;
                if (double.IsNaN(number) || double.IsInfinity(number)) throw new InvalidOperationException("Non-finite live rig number");
                builder.Append(number.ToString("R", CultureInfo.InvariantCulture)); return;
            }
            if (value is int) { builder.Append(((int)value).ToString(CultureInfo.InvariantCulture)); return; }
            var dictionary = value as IDictionary;
            if (dictionary != null)
            {
                builder.Append('{');
                var first = true;
                foreach (DictionaryEntry entry in dictionary)
                {
                    if (!first) builder.Append(','); first = false;
                    if (!(entry.Key is string)) throw new InvalidOperationException("JSON property is not a string");
                    AppendString(builder, (string)entry.Key); builder.Append(':'); AppendJson(builder, entry.Value);
                }
                builder.Append('}'); return;
            }
            var list = value as IList;
            if (list != null)
            {
                builder.Append('[');
                for (var index = 0; index < list.Count; index++) { if (index > 0) builder.Append(','); AppendJson(builder, list[index]); }
                builder.Append(']'); return;
            }
            throw new InvalidOperationException("Unsupported live rig JSON value type: " + value.GetType().FullName);
        }
        private static void RequireFinite(float number)
        {
            if (float.IsNaN(number) || float.IsInfinity(number)) throw new InvalidOperationException("Non-finite live rig number");
        }
        private static void AppendString(StringBuilder builder, string value)
        {
            builder.Append('"');
            foreach (var character in value)
            {
                if (character == '"') builder.Append("\\\"");
                else if (character == '\\') builder.Append("\\\\");
                else if (character < 32 || char.IsSurrogate(character))
                {
                    builder.Append("\\u");
                    builder.Append(((int)character).ToString("x4", CultureInfo.InvariantCulture));
                }
                else builder.Append(character);
            }
            builder.Append('"');
        }
    }
}
