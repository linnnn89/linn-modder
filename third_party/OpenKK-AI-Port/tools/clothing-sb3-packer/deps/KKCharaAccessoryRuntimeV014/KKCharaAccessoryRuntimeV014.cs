using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using SB3Utility;
using SlimDX;
using UnityPlugin;

namespace KKCharaAccessoryRuntimeV014
{
    public static class AccessoryRuntimeSeparated
    {
        private const float MatrixTolerance = 0.00001f;

        private static Matrix MatrixFromValues(
            double m11, double m12, double m13, double m14,
            double m21, double m22, double m23, double m24,
            double m31, double m32, double m33, double m34,
            double m41, double m42, double m43, double m44)
        {
            Matrix value = new Matrix();
            value.M11 = (float)m11; value.M12 = (float)m12; value.M13 = (float)m13; value.M14 = (float)m14;
            value.M21 = (float)m21; value.M22 = (float)m22; value.M23 = (float)m23; value.M24 = (float)m24;
            value.M31 = (float)m31; value.M32 = (float)m32; value.M33 = (float)m33; value.M34 = (float)m34;
            value.M41 = (float)m41; value.M42 = (float)m42; value.M43 = (float)m43; value.M44 = (float)m44;
            return value;
        }

        private static Matrix LocalMatrix(Transform value)
        {
            return Matrix.Scaling(value.m_LocalScale)
                * Matrix.RotationQuaternion(value.m_LocalRotation)
                * Matrix.Translation(value.m_LocalPosition);
        }

        private static float MatrixMaximumDifference(Matrix left, Matrix right)
        {
            float[] a = new float[] {
                left.M11, left.M12, left.M13, left.M14,
                left.M21, left.M22, left.M23, left.M24,
                left.M31, left.M32, left.M33, left.M34,
                left.M41, left.M42, left.M43, left.M44 };
            float[] b = new float[] {
                right.M11, right.M12, right.M13, right.M14,
                right.M21, right.M22, right.M23, right.M24,
                right.M31, right.M32, right.M33, right.M34,
                right.M41, right.M42, right.M43, right.M44 };
            float maximum = 0.0f;
            for (int index = 0; index < a.Length; index++)
                maximum = Math.Max(maximum, Math.Abs(a[index] - b[index]));
            return maximum;
        }

        private static string MatrixText(Matrix value)
        {
            float[] fields = new float[] {
                value.M11, value.M12, value.M13, value.M14,
                value.M21, value.M22, value.M23, value.M24,
                value.M31, value.M32, value.M33, value.M34,
                value.M41, value.M42, value.M43, value.M44 };
            string[] text = new string[fields.Length];
            for (int index = 0; index < fields.Length; index++)
                text[index] = fields[index].ToString("R", CultureInfo.InvariantCulture);
            return String.Join(",", text);
        }

        private static void RequireSha256(string value, string field)
        {
            if (String.IsNullOrEmpty(value) || value.Length != 64)
                throw new InvalidDataException(field + " must be a 64-character SHA256");
            foreach (char character in value)
                if (!Uri.IsHexDigit(character))
                    throw new InvalidDataException(field + " must contain only hexadecimal characters");
        }

        private static Transform Resolve(AnimatorEditor editor, string path)
        {
            int id = editor.GetFrameIdByPath(path.Trim('/'));
            if (id < 0) throw new InvalidDataException("Transform path not found: " + path);
            return editor.Frames[id];
        }

        private static Renderer RendererAtPath(AnimatorEditor editor, string path)
        {
            Transform transform = Resolve(editor, path);
            GameObject owner = transform.m_GameObject.instance;
            Renderer found = null;
            foreach (Renderer renderer in editor.Meshes)
            {
                if (renderer == null || renderer.m_GameObject.instance != owner) continue;
                if (found != null) throw new InvalidDataException("Multiple renderers at transform: " + path);
                found = renderer;
            }
            if (found == null) throw new InvalidDataException("No renderer at transform: " + path);
            return found;
        }

        private static List<string> SplitPaths(string raw)
        {
            List<string> result = new List<string>();
            if (String.IsNullOrWhiteSpace(raw)) return result;
            foreach (string value in raw.Split(';'))
            {
                string path = value.Trim().Trim('/');
                if (path.Length > 0) result.Add(path);
            }
            return result;
        }

        private static Transform RequireExactNMoveAndIdentityRoot(
            AnimatorEditor editor,
            string nMovePath,
            string expectedCategoryRootName)
        {
            if (editor == null) throw new ArgumentNullException("editor");
            if (nMovePath != "N_move")
                throw new InvalidDataException("V014 requires the exact N_move path");
            Transform nMove = Resolve(editor, nMovePath);
            if (nMove.m_GameObject.instance == null || nMove.m_GameObject.instance.m_Name != "N_move")
                throw new InvalidDataException("N_move GameObject identity mismatch");
            Transform categoryRoot = nMove.Parent as Transform;
            if (categoryRoot == null || categoryRoot.m_GameObject.instance == null
                || categoryRoot.m_GameObject.instance.m_Name != expectedCategoryRootName)
                throw new InvalidDataException("N_move is not directly below the declared accessory category root");
            float nMoveError = MatrixMaximumDifference(LocalMatrix(nMove), Matrix.Identity);
            float categoryError = MatrixMaximumDifference(LocalMatrix(categoryRoot), Matrix.Identity);
            if (nMoveError > MatrixTolerance || categoryError > MatrixTolerance)
                throw new InvalidDataException(
                    "Accessory category root/N_move authoring transforms must be identity; rootError="
                    + categoryError.ToString("R", CultureInfo.InvariantCulture)
                    + " nMoveError=" + nMoveError.ToString("R", CultureInfo.InvariantCulture));
            return nMove;
        }

        private static void RequireSeparatedAuthorities(
            string makerParentAnchor,
            string sourcePlacementAnchorName,
            string nativeMakerAnchorAuthoritySha256,
            string p3DesiredRestAuthoritySha256)
        {
            if (String.IsNullOrEmpty(makerParentAnchor) || !makerParentAnchor.StartsWith("a_n_", StringComparison.Ordinal))
                throw new InvalidDataException("Maker Parent must be a native a_n_* anchor");
            if (String.IsNullOrEmpty(sourcePlacementAnchorName))
                throw new InvalidDataException("P3 source placement anchor is missing");
            RequireSha256(nativeMakerAnchorAuthoritySha256, "Native Maker anchor authority SHA256");
            RequireSha256(p3DesiredRestAuthoritySha256, "P3 desired-rest authority SHA256");
        }

        [Plugin]
        public static void RebaseAccessoryPayloadToNativeMakerAnchorV014(
            AnimatorEditor editor,
            string expectedCategoryRootName,
            string nMovePath,
            string payloadRootName,
            string makerParentAnchor,
            string sourcePlacementAnchorName,
            string nativeMakerAnchorAuthoritySha256,
            string p3DesiredRestAuthoritySha256,
            double m11, double m12, double m13, double m14,
            double m21, double m22, double m23, double m24,
            double m31, double m32, double m33, double m34,
            double m41, double m42, double m43, double m44,
            string reportTsv)
        {
            if (String.IsNullOrEmpty(payloadRootName) || payloadRootName.Contains("/"))
                throw new InvalidDataException("Runtime-parent payload root name is invalid");
            RequireSeparatedAuthorities(
                makerParentAnchor,
                sourcePlacementAnchorName,
                nativeMakerAnchorAuthoritySha256,
                p3DesiredRestAuthoritySha256);
            Transform nMove = RequireExactNMoveAndIdentityRoot(editor, nMovePath, expectedCategoryRootName);
            if (editor.GetFrameIdByPath(nMovePath + "/" + payloadRootName) >= 0)
                throw new InvalidDataException("Runtime-parent payload root already exists");

            List<Transform> directChildren = new List<Transform>();
            List<string> directChildOriginalPaths = new List<string>();
            for (int index = 0; index < editor.Frames.Count; index++)
            {
                if ((editor.Frames[index].Parent as Transform) != nMove) continue;
                Transform child = editor.Frames[index];
                string path = editor.GetTransformPath(child).Trim('/');
                if (!path.StartsWith(nMovePath + "/", StringComparison.Ordinal))
                    throw new InvalidDataException("Direct N_move child has an unexpected full path: " + path);
                directChildren.Add(child);
                directChildOriginalPaths.Add(path);
            }
            if (directChildren.Count == 0)
                throw new InvalidDataException("Accessory has no payload below N_move to rebase");

            Matrix expected = MatrixFromValues(
                m11, m12, m13, m14, m21, m22, m23, m24,
                m31, m32, m33, m34, m41, m42, m43, m44);
            if (Math.Abs(expected.Determinant()) < 0.000001f)
                throw new InvalidDataException("Native Maker-anchor inverse matrix is singular");

            int payloadId = editor.CreateFrame(payloadRootName, editor.GetFrameIdByPath(nMovePath));
            editor.InitLists();
            payloadId = editor.GetFrameIdByPath(nMovePath + "/" + payloadRootName);
            if (payloadId < 0) throw new InvalidDataException("Runtime-parent payload root was not created");
            editor.SetFrameMatrix(payloadId,
                m11, m12, m13, m14, m21, m22, m23, m24,
                m31, m32, m33, m34, m41, m42, m43, m44);
            for (int index = 0; index < directChildren.Count; index++)
            {
                Transform child = directChildren[index];
                int childId = editor.Frames.IndexOf(child);
                payloadId = editor.GetFrameIdByPath(nMovePath + "/" + payloadRootName);
                if (childId < 0 || payloadId < 0)
                    throw new InvalidDataException("Accessory payload identity changed before reparenting");
                editor.MoveFrame(childId, payloadId, 0);
            }
            editor.InitLists();

            payloadId = editor.GetFrameIdByPath(nMovePath + "/" + payloadRootName);
            Transform payload = payloadId < 0 ? null : editor.Frames[payloadId];
            if (payload == null || (payload.Parent as Transform) != Resolve(editor, nMovePath))
                throw new InvalidDataException("Runtime-parent payload root hierarchy did not close");
            float matrixError = MatrixMaximumDifference(LocalMatrix(payload), expected);
            if (matrixError > MatrixTolerance)
                throw new InvalidDataException("Native Maker-anchor inverse changed while serializing: " + matrixError);
            for (int index = 0; index < directChildren.Count; index++)
            {
                Transform child = directChildren[index];
                if ((child.Parent as Transform) != payload)
                    throw new InvalidDataException("Accessory payload child was not moved below the runtime-parent root");
                string originalPath = directChildOriginalPaths[index];
                string expectedPath = nMovePath + "/" + payloadRootName + "/"
                    + originalPath.Substring((nMovePath + "/").Length);
                string actualPath = editor.GetTransformPath(child).Trim('/');
                if (actualPath != expectedPath)
                    throw new InvalidDataException(
                        "Accessory payload full path changed unexpectedly expected=" + expectedPath
                        + " actual=" + actualPath);
            }

            editor.Changed = true;
            File.WriteAllLines(reportTsv, new[] {
                "metric\tvalue",
                "runtimeParentMode\tNATIVE_MAKER_ANCHOR_INVERSE_BELOW_N_MOVE_V014",
                "makerParentAnchor\t" + makerParentAnchor,
                "sourcePlacementAnchorName\t" + sourcePlacementAnchorName,
                "sourceAndMakerNamesDistinct\t" + (makerParentAnchor != sourcePlacementAnchorName ? "true" : "false"),
                "nativeMakerAnchorAuthoritySha256\t" + nativeMakerAnchorAuthoritySha256,
                "p3DesiredRestAuthoritySha256\t" + p3DesiredRestAuthoritySha256,
                "payloadRootPath\t" + nMovePath + "/" + payloadRootName,
                "movedDirectChildCount\t" + directChildren.Count.ToString(CultureInfo.InvariantCulture),
                "transformIdentityAndFullPathClosure\tPASS",
                "matrixMaximumDifference\t" + matrixError.ToString("R", CultureInfo.InvariantCulture),
                "matrixMeaning\tinverse(native Maker anchor world); source placement anchor is evidence only and is never substituted",
                "#status\tPASS_ACCESSORY_NATIVE_MAKER_REBASE_PRESAVE_V014"
            }, new UTF8Encoding(false));
            Report.ReportLog(
                "ACCESSORY_NATIVE_MAKER_REBASE_V014_PASS maker=" + makerParentAnchor
                + " source=" + sourcePlacementAnchorName);
        }

        [Plugin]
        public static void AuditAccessoryPayloadNativeMakerAnchorV014(
            AnimatorEditor editor,
            string expectedCategoryRootName,
            string nMovePath,
            string payloadRootName,
            string makerParentAnchor,
            string sourcePlacementAnchorName,
            string nativeMakerAnchorAuthoritySha256,
            string p3DesiredRestAuthoritySha256,
            string rendererPaths,
            double m11, double m12, double m13, double m14,
            double m21, double m22, double m23, double m24,
            double m31, double m32, double m33, double m34,
            double m41, double m42, double m43, double m44,
            string reportTsv)
        {
            RequireSeparatedAuthorities(
                makerParentAnchor,
                sourcePlacementAnchorName,
                nativeMakerAnchorAuthoritySha256,
                p3DesiredRestAuthoritySha256);
            Transform nMove = RequireExactNMoveAndIdentityRoot(editor, nMovePath, expectedCategoryRootName);
            string payloadPath = nMovePath + "/" + payloadRootName;
            int payloadId = editor.GetFrameIdByPath(payloadPath);
            if (payloadId < 0) throw new InvalidDataException("Runtime-parent payload root is missing after fresh reopen");
            Transform payload = editor.Frames[payloadId];
            if ((payload.Parent as Transform) != nMove)
                throw new InvalidDataException("Runtime-parent payload root is not directly below N_move");

            Matrix expected = MatrixFromValues(
                m11, m12, m13, m14, m21, m22, m23, m24,
                m31, m32, m33, m34, m41, m42, m43, m44);
            float matrixError = MatrixMaximumDifference(LocalMatrix(payload), expected);
            if (matrixError > MatrixTolerance)
                throw new InvalidDataException("Native Maker-anchor inverse changed after fresh reopen: " + matrixError);

            int rendererCount = 0;
            foreach (string path in SplitPaths(rendererPaths))
            {
                if (!path.StartsWith(payloadPath + "/", StringComparison.Ordinal))
                    throw new InvalidDataException("Renderer is outside the native Maker-anchor rebase root: " + path);
                RendererAtPath(editor, path);
                rendererCount++;
            }
            if (rendererCount == 0) throw new InvalidDataException("V014 fresh audit requires renderers");

            File.WriteAllLines(reportTsv, new[] {
                "metric\tvalue",
                "runtimeParentMode\tNATIVE_MAKER_ANCHOR_INVERSE_BELOW_N_MOVE_V014",
                "makerParentAnchor\t" + makerParentAnchor,
                "sourcePlacementAnchorName\t" + sourcePlacementAnchorName,
                "sourceAndMakerNamesDistinct\t" + (makerParentAnchor != sourcePlacementAnchorName ? "true" : "false"),
                "nativeMakerAnchorAuthoritySha256\t" + nativeMakerAnchorAuthoritySha256,
                "p3DesiredRestAuthoritySha256\t" + p3DesiredRestAuthoritySha256,
                "payloadRootPath\t" + payloadPath,
                "rendererCount\t" + rendererCount.ToString(CultureInfo.InvariantCulture),
                "matrixMaximumDifference\t" + matrixError.ToString("R", CultureInfo.InvariantCulture),
                "matrixMeaning\tinverse(native Maker anchor world); source placement anchor is evidence only and is never substituted",
                "#status\tPASS_ACCESSORY_NATIVE_MAKER_REBASE_FRESH_V014"
            }, new UTF8Encoding(false));
            Report.ReportLog(
                "ACCESSORY_NATIVE_MAKER_REBASE_FRESH_V014_PASS maker=" + makerParentAnchor
                + " source=" + sourcePlacementAnchorName);
        }

        [Plugin]
        public static void AuditAccessoryRendererRuntimeRestWorldV014(
            AnimatorEditor editor,
            string rendererPath,
            string makerParentAnchor,
            string sourcePlacementAnchorName,
            string worldGeometryFingerprint,
            string positiveWeightFingerprint,
            double tolerance,
            double a11, double a12, double a13, double a14,
            double a21, double a22, double a23, double a24,
            double a31, double a32, double a33, double a34,
            double a41, double a42, double a43, double a44,
            double d11, double d12, double d13, double d14,
            double d21, double d22, double d23, double d24,
            double d31, double d32, double d33, double d34,
            double d41, double d42, double d43, double d44,
            string reportTsv)
        {
            if (editor == null) throw new ArgumentNullException("editor");
            if (String.IsNullOrEmpty(makerParentAnchor) || !makerParentAnchor.StartsWith("a_n_", StringComparison.Ordinal))
                throw new InvalidDataException("Maker Parent must be a native a_n_* anchor");
            if (String.IsNullOrEmpty(sourcePlacementAnchorName))
                throw new InvalidDataException("P3 source placement anchor is missing");
            RequireSha256(worldGeometryFingerprint, "P3 world geometry fingerprint");
            RequireSha256(positiveWeightFingerprint, "P3 positive-weight fingerprint");
            if (Double.IsNaN(tolerance) || Double.IsInfinity(tolerance) || tolerance <= 0.0 || tolerance > 0.001)
                throw new InvalidDataException("Runtime rest-world tolerance is invalid");

            Renderer renderer = RendererAtPath(editor, rendererPath);
            Transform rendererTransform = renderer.m_GameObject.instance.FindLinkedComponent(UnityClassID.Transform);
            if (rendererTransform == null)
                throw new InvalidDataException("Renderer Transform is unresolved: " + rendererPath);
            Matrix freshBundleRendererWorld = Transform.WorldTransform(rendererTransform);
            Matrix nativeAnchorWorld = MatrixFromValues(
                a11, a12, a13, a14, a21, a22, a23, a24,
                a31, a32, a33, a34, a41, a42, a43, a44);
            Matrix desiredRestWorld = MatrixFromValues(
                d11, d12, d13, d14, d21, d22, d23, d24,
                d31, d32, d33, d34, d41, d42, d43, d44);
            Matrix reconstructed = freshBundleRendererWorld * nativeAnchorWorld;
            Matrix invalidLeftMultiply = nativeAnchorWorld * freshBundleRendererWorld;
            float rightMultiplyError = MatrixMaximumDifference(reconstructed, desiredRestWorld);
            float invalidLeftMultiplyError = MatrixMaximumDifference(invalidLeftMultiply, desiredRestWorld);
            if (rightMultiplyError > (float)tolerance)
                throw new InvalidDataException(
                    "Runtime renderer rest world diverges from P3 desired rest; path=" + rendererPath
                    + " error=" + rightMultiplyError.ToString("R", CultureInfo.InvariantCulture));

            File.WriteAllLines(reportTsv, new[] {
                "metric\tvalue",
                "rendererPath\t" + rendererPath,
                "makerParentAnchor\t" + makerParentAnchor,
                "sourcePlacementAnchorName\t" + sourcePlacementAnchorName,
                "matrixConvention\tSB3_SLIMDX_ROW_MAJOR_CHILD_TO_PARENT_RIGHT_MULTIPLY",
                "acceptedEquation\tfreshBundleRendererWorld * nativeAnchorWorld == p3DesiredRestWorld",
                "rejectedEquation\tnativeAnchorWorld * freshBundleRendererWorld",
                "freshBundleRendererWorldMatrix\t" + MatrixText(freshBundleRendererWorld),
                "nativeAnchorWorldMatrix\t" + MatrixText(nativeAnchorWorld),
                "runtimeReconstructedRestWorldMatrix\t" + MatrixText(reconstructed),
                "p3DesiredRestWorldMatrix\t" + MatrixText(desiredRestWorld),
                "rightMultiplyMaxError\t" + rightMultiplyError.ToString("R", CultureInfo.InvariantCulture),
                "invalidLeftMultiplyMaxError\t" + invalidLeftMultiplyError.ToString("R", CultureInfo.InvariantCulture),
                "p3WorldGeometryFingerprintAuthorityPin\t" + worldGeometryFingerprint,
                "p3PositiveWeightFingerprintAuthorityPin\t" + positiveWeightFingerprint,
                "freshBundleGeometryRecomputed\tfalse",
                "freshBundlePositiveWeightsRecomputed\tfalse",
                "fingerprintGateMeaning\tP3 accepted-authority pin only; this SB3 audit proves the renderer rest-world matrix and does not recompute geometry or weights",
                "#status\tPASS_ACCESSORY_RENDERER_RUNTIME_REST_WORLD_FRESH_V014"
            }, new UTF8Encoding(false));
            Report.ReportLog(
                "ACCESSORY_RENDERER_RUNTIME_REST_WORLD_FRESH_V014_PASS path=" + rendererPath
                + " error=" + rightMultiplyError.ToString("R", CultureInfo.InvariantCulture));
        }

        [Plugin]
        public static void ExportAccessoryFrameInventoryV014(
            AnimatorEditor editor,
            string reportTsv)
        {
            if (editor == null) throw new ArgumentNullException("editor");
            List<string> rows = new List<string>();
            rows.Add("path\trendererCount");
            foreach (Transform frame in editor.Frames)
            {
                string path = editor.GetTransformPath(frame).Trim('/');
                int rendererCount = 0;
                GameObject owner = frame.m_GameObject.instance;
                foreach (Renderer renderer in editor.Meshes)
                    if (renderer != null && renderer.m_GameObject.instance == owner) rendererCount++;
                rows.Add(path + "\t" + rendererCount.ToString(CultureInfo.InvariantCulture));
            }
            rows.Add("#status\tPASS_ACCESSORY_FRAME_INVENTORY_V014");
            File.WriteAllLines(reportTsv, rows.ToArray(), new UTF8Encoding(false));
            Report.ReportLog("ACCESSORY_FRAME_INVENTORY_V014_PASS count=" + editor.Frames.Count);
        }
    }
}
