using System;
using System.Collections.Generic;
using UnityEngine;

namespace KKChara.BepInEx
{
    internal static class BoneCapture
    {
        public static float[] SamplePositions(ChaControl character, string[] names, out string[] paths)
        {
            var discovered = character.GetComponentsInChildren<Transform>(true);
            var result = new float[names.Length * 3];
            paths = new string[names.Length];
            for (var nameIndex = 0; nameIndex < names.Length; nameIndex++)
            {
                Transform best = null;
                string bestPath = null;
                for (var index = 0; index < discovered.Length; index++)
                {
                    var candidate = discovered[index];
                    if (candidate == null || candidate.name != names[nameIndex])
                        continue;
                    var candidatePath = TransformPath(candidate);
                    if (best == null || candidatePath.Length < bestPath.Length)
                    {
                        best = candidate;
                        bestPath = candidatePath;
                    }
                }
                if (best == null)
                    throw new InvalidOperationException("Required bone was not found: " + names[nameIndex]);

                var position = character.transform.worldToLocalMatrix.MultiplyPoint3x4(best.position);
                var offset = nameIndex * 3;
                result[offset] = position.x;
                result[offset + 1] = position.y;
                result[offset + 2] = position.z;
                paths[nameIndex] = bestPath;
            }
            return result;
        }

        public static BoneDocument[] Export(ChaControl character)
        {
            var discovered = character.GetComponentsInChildren<Transform>(true);
            var bones = new List<BoneDocument>();
            for (var index = 0; index < discovered.Length; index++)
            {
                var transform = discovered[index];
                if (!IsStructuralBone(transform.name))
                    continue;

                var position = character.transform.worldToLocalMatrix.MultiplyPoint3x4(transform.position);
                bones.Add(new BoneDocument
                {
                    name = transform.name,
                    path = TransformPath(transform),
                    parent = transform.parent == null ? string.Empty : transform.parent.name,
                    position = new[] { position.x, position.y, position.z },
                });
            }
            bones.Sort(new BoneDocumentComparer());
            return bones.ToArray();
        }

        private static bool IsStructuralBone(string name)
        {
            return name.StartsWith("cf_j_", StringComparison.Ordinal)
                || name.StartsWith("cf_s_", StringComparison.Ordinal)
                || name.StartsWith("cf_n_", StringComparison.Ordinal);
        }

        private static string TransformPath(Transform transform)
        {
            var parts = new Stack<string>();
            for (var current = transform; current != null; current = current.parent)
                parts.Push(current.name);
            return string.Join("/", parts.ToArray());
        }

        private sealed class BoneDocumentComparer : IComparer<BoneDocument>
        {
            public int Compare(BoneDocument left, BoneDocument right)
            {
                return string.CompareOrdinal(left.path, right.path);
            }
        }
    }
}
