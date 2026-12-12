using SB3Utility;
using SlimDX;
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using UnityPlugin;

namespace KKCharaCandidateMeshCompatibilityV001
{
    public static class Plugins
    {
        private const float EpsilonSquared = 0.000000000001f;

        private static bool IsUsable(Vector3 value)
        {
            float lengthSquared = value.LengthSquared();
            return !Single.IsNaN(lengthSquared) && !Single.IsInfinity(lengthSquared) &&
                lengthSquared > EpsilonSquared;
        }

        private static Vector3 Unit(Vector3 value)
        {
            float length = value.Length();
            return value / length;
        }

        private static Vector3 FaceFallback(Operations.vSubmesh submesh, int vertexIndex)
        {
            Vector3 sum = Vector3.Zero;
            foreach (Operations.vFace face in submesh.faceList)
            {
                if (face.index[0] != vertexIndex && face.index[1] != vertexIndex && face.index[2] != vertexIndex)
                    continue;
                Vector3 a = submesh.vertexList[face.index[0]].position;
                Vector3 b = submesh.vertexList[face.index[1]].position;
                Vector3 c = submesh.vertexList[face.index[2]].position;
                Vector3 faceNormal = Vector3.Cross(a - c, b - c);
                if (IsUsable(faceNormal)) sum += Unit(faceNormal);
                for (int corner = 0; corner < 3; corner++)
                {
                    int adjacent = face.index[corner];
                    Vector3 adjacentNormal = submesh.vertexList[adjacent].normal;
                    if (adjacent != vertexIndex && IsUsable(adjacentNormal)) sum += Unit(adjacentNormal);
                }
            }
            return sum;
        }

        private static Vector3 NearestFallback(Operations.vSubmesh submesh, int vertexIndex)
        {
            Vector3 position = submesh.vertexList[vertexIndex].position;
            float bestDistance = Single.MaxValue;
            Vector3 best = Vector3.Zero;
            for (int index = 0; index < submesh.vertexList.Count; index++)
            {
                Vector3 candidate = submesh.vertexList[index].normal;
                if (!IsUsable(candidate)) continue;
                float distance = (submesh.vertexList[index].position - position).LengthSquared();
                if (distance < bestDistance)
                {
                    bestDistance = distance;
                    best = candidate;
                }
            }
            return best;
        }

        [Plugin]
        public static void RepairZeroLengthNormalsV001(AnimatorEditor editor, int meshId, string reportTsv)
        {
            if (meshId < 0 || meshId >= editor.Meshes.Count)
                throw new InvalidDataException("Invalid candidate mesh id: " + meshId.ToString(CultureInfo.InvariantCulture));

            var mesh = new Operations.vMesh(editor.Meshes[meshId], true, false);
            var rows = new List<string> { "KKCHARA CANDIDATE ZERO NORMAL REPAIR V001" };
            int globalOffset = 0;
            int repaired = 0;
            int faceFallbacks = 0;
            int nearestFallbacks = 0;
            int axisFallbacks = 0;

            for (int submeshIndex = 0; submeshIndex < mesh.submeshes.Count; submeshIndex++)
            {
                Operations.vSubmesh submesh = mesh.submeshes[submeshIndex];
                var bad = new List<int>();
                for (int index = 0; index < submesh.vertexList.Count; index++)
                {
                    if (!IsUsable(submesh.vertexList[index].normal)) bad.Add(index);
                }
                foreach (int index in bad)
                {
                    Vector3 replacement = FaceFallback(submesh, index);
                    string method = "FACE_ADJACENCY";
                    if (!IsUsable(replacement))
                    {
                        replacement = NearestFallback(submesh, index);
                        method = "NEAREST_VALID_VERTEX";
                    }
                    if (!IsUsable(replacement))
                    {
                        replacement = new Vector3(0f, 1f, 0f);
                        method = "POSITIVE_Y_AXIS";
                    }
                    replacement = Unit(replacement);
                    submesh.vertexList[index].normal = replacement;
                    if (method == "FACE_ADJACENCY") faceFallbacks++;
                    else if (method == "NEAREST_VALID_VERTEX") nearestFallbacks++;
                    else axisFallbacks++;
                    repaired++;
                    rows.Add("REPAIR submesh=" + submeshIndex.ToString(CultureInfo.InvariantCulture) +
                        " localVertex=" + index.ToString(CultureInfo.InvariantCulture) +
                        " globalVertex=" + (globalOffset + index).ToString(CultureInfo.InvariantCulture) +
                        " method=" + method + " status=PASS");
                }
                globalOffset += submesh.vertexList.Count;
            }

            mesh.Flush();
            editor.Changed = true;

            var fresh = new Operations.vMesh(editor.Meshes[meshId], false, false);
            int remaining = 0;
            foreach (Operations.vSubmesh submesh in fresh.submeshes)
            {
                foreach (Operations.vVertex vertex in submesh.vertexList)
                {
                    if (!IsUsable(vertex.normal)) remaining++;
                }
            }
            if (remaining != 0)
                throw new InvalidDataException("Candidate zero-normal repair did not persist. remaining=" +
                    remaining.ToString(CultureInfo.InvariantCulture));

            rows.Add("repaired=" + repaired.ToString(CultureInfo.InvariantCulture));
            rows.Add("faceAdjacency=" + faceFallbacks.ToString(CultureInfo.InvariantCulture));
            rows.Add("nearestValidVertex=" + nearestFallbacks.ToString(CultureInfo.InvariantCulture));
            rows.Add("positiveYAxis=" + axisFallbacks.ToString(CultureInfo.InvariantCulture));
            rows.Add("remaining=0");
            rows.Add("status=PASS_KKCHARA_CANDIDATE_ZERO_NORMAL_REPAIR_V001");
            Directory.CreateDirectory(Path.GetDirectoryName(reportTsv));
            File.WriteAllLines(reportTsv, rows.ToArray(), new UTF8Encoding(false));
        }
    }
}
