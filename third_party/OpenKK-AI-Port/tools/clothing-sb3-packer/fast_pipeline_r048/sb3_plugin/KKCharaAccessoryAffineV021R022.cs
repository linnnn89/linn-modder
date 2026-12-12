using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using SB3Utility;
using SlimDX;
using UnityPlugin;

namespace KKCharaAccessoryRuntimeV021R022
{
    public static class AccessoryRuntimeSeparated
    {
        private const float MatrixTolerance = 0.00001f;

        private static void Require(bool value, string message)
        { if (!value) throw new InvalidDataException(message); }
        private static Matrix Inverse(Matrix value)
        { Require(Math.Abs(value.Determinant()) > 1e-12, "Singular accessory anchor matrix"); return Matrix.Invert(value); }
        private static double Delta(Matrix a, Matrix b) { return MatrixMaximumDifference(a,b); }
        private static void SetMatrix(AnimatorEditor editor, int id, Matrix m)
        { editor.SetFrameMatrix(id, m.M11,m.M12,m.M13,m.M14,m.M21,m.M22,m.M23,m.M24,
            m.M31,m.M32,m.M33,m.M34,m.M41,m.M42,m.M43,m.M44); }
        private const string InnerName = "__kk_native_affine_inner";

        [Plugin]
        public static void QualifyAccessoryAffineFactorsV021(string reportTsv)
        {
            Matrix shear=Matrix.Identity; shear.M12=.23f; shear.M23=-.11f; shear.M41=.25f;
            Matrix reflected=Matrix.Scaling(-.9f,1.12f,.98f)*Matrix.RotationYawPitchRoll(.4f,.2f,-.15f);
            Matrix[] cases={ Matrix.Identity, shear, reflected,
                Matrix.Invert(Matrix.Scaling(.91f,1.14f,.97f)*Matrix.RotationYawPitchRoll(.03f,.1f,.2f)*Matrix.Translation(.1f,.9f,.01f)) };
            double worst=0;
            foreach(Matrix source in cases) {
                Matrix[] parts=FactorAffineTrs(source,MatrixTolerance);
                Vector3 s,t;Quaternion q;parts[0].Decompose(out s,out q,out t);
                Matrix inner=Matrix.Scaling(s)*Matrix.RotationQuaternion(q)*Matrix.Translation(t);
                parts[1].Decompose(out s,out q,out t);
                Matrix outer=Matrix.Scaling(s)*Matrix.RotationQuaternion(q)*Matrix.Translation(t);
                worst=Math.Max(worst,Delta(inner*outer,source));
            }
            Require(worst<=MatrixTolerance,"Two-TRS serialization qualification failed");
            bool rejected=false;try { FactorAffineTrs(Matrix.Scaling(0,1,1),MatrixTolerance); }
            catch(InvalidDataException){rejected=true;}
            Require(rejected,"Singular anchor was not rejected");
            File.WriteAllLines(reportTsv,new[]{"metric\tvalue","caseCount\t4","singularRejected\ttrue",
                "maximumDelta\t"+worst.ToString("R",CultureInfo.InvariantCulture),"#status\tPASS_ACCESSORY_AFFINE_FACTORS_V021"});
            Report.ReportLog("PASS_ACCESSORY_AFFINE_FACTORS_V021");
        }
        private static void RequireTransformTrs(Matrix local, double tolerance, string path)
        {
            Vector3 scale, translation;
            Quaternion rotation;
            local.Decompose(out scale, out rotation, out translation);
            Matrix rebuilt = Matrix.Scaling(scale) * Matrix.RotationQuaternion(rotation) * Matrix.Translation(translation);
            Require(Delta(local, rebuilt) <= tolerance, "Native target local matrix contains unsupported shear: " + path);
        }

        private static double Det3(double[,] a)
        {
            return a[0, 0] * (a[1, 1] * a[2, 2] - a[1, 2] * a[2, 1]) -
                a[0, 1] * (a[1, 0] * a[2, 2] - a[1, 2] * a[2, 0]) +
                a[0, 2] * (a[1, 0] * a[2, 1] - a[1, 1] * a[2, 0]);
        }

        private static Matrix[] FactorAffineTrs(Matrix local, double tolerance)
        {
            Inverse(local);
            Vector3 scale, position; Quaternion rotation;
            local.Decompose(out scale, out rotation, out position);
            Matrix rebuilt = Matrix.Scaling(scale) * Matrix.RotationQuaternion(rotation) * Matrix.Translation(position);
            if (Delta(local, rebuilt) <= Math.Min(tolerance, 0.000001)) return new Matrix[] { local, Matrix.Identity };
            // Row-vector SVD A=U*Sigma*Vt. Jacobi diagonalizes A^T*A in
            // double precision; no matrix normalization or shear tolerance
            // relaxation is used. Child=U; helper=Sigma*Vt*Translation.
            double[,] a = new double[3, 3], gram = new double[3, 3], v = new double[3, 3];
            for (int r = 0; r < 3; r++) for (int c = 0; c < 3; c++) { a[r, c] = local[r, c]; v[r, c] = r == c ? 1 : 0; }
            for (int r = 0; r < 3; r++) for (int c = 0; c < 3; c++)
                for (int k = 0; k < 3; k++) gram[r, c] += a[k, r] * a[k, c];
            for (int iteration = 0; iteration < 64; iteration++)
            {
                int p = 0, q = 1;
                for (int r = 0; r < 3; r++) for (int c = r + 1; c < 3; c++)
                    if (Math.Abs(gram[r, c]) > Math.Abs(gram[p, q])) { p = r; q = c; }
                if (Math.Abs(gram[p, q]) <= 1e-15 * Math.Max(1, Math.Max(gram[0, 0], Math.Max(gram[1, 1], gram[2, 2])))) break;
                double tau = (gram[q, q] - gram[p, p]) / (2 * gram[p, q]);
                double t = (tau >= 0 ? 1 : -1) / (Math.Abs(tau) + Math.Sqrt(1 + tau * tau));
                double cos = 1 / Math.Sqrt(1 + t * t), sin = t * cos, off = gram[p, q];
                gram[p, p] -= t * off; gram[q, q] += t * off; gram[p, q] = gram[q, p] = 0;
                for (int k = 0; k < 3; k++)
                {
                    if (k != p && k != q)
                    {
                        double kp = gram[k, p], kq = gram[k, q];
                        gram[k, p] = gram[p, k] = cos * kp - sin * kq;
                        gram[k, q] = gram[q, k] = sin * kp + cos * kq;
                    }
                    double vp = v[k, p], vq = v[k, q];
                    v[k, p] = cos * vp - sin * vq; v[k, q] = sin * vp + cos * vq;
                }
            }
            double[] singular = new double[3]; double[,] u = new double[3, 3];
            for (int c = 0; c < 3; c++)
            {
                Require(gram[c, c] > 1e-16, "Native auxiliary affine factor is rank deficient");
                singular[c] = Math.Sqrt(gram[c, c]);
                for (int r = 0; r < 3; r++) for (int k = 0; k < 3; k++) u[r, c] += a[r, k] * v[k, c] / singular[c];
            }
            if (Det3(u) < 0) { for (int r = 0; r < 3; r++) u[r, 2] *= -1; singular[2] *= -1; }
            if (Det3(v) < 0) { for (int r = 0; r < 3; r++) v[r, 2] *= -1; singular[2] *= -1; }
            Matrix child = Matrix.Identity, helper = Matrix.Identity;
            for (int r = 0; r < 3; r++) for (int c = 0; c < 3; c++)
            { child[r, c] = (float)u[r, c]; helper[r, c] = (float)(singular[r] * v[c, r]); }
            for (int c = 0; c < 3; c++) helper[3, c] = local[3, c];
            RequireTransformTrs(child, Math.Min(tolerance, 0.00001), "affine child factor");
            RequireTransformTrs(helper, Math.Min(tolerance, 0.00001), "affine helper factor");
            Require(Delta(child * helper, local) <= Math.Min(tolerance, 0.00001), "Native auxiliary affine two-TRS reconstruction failed");
            return new Matrix[] { child, helper };
        }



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
                throw new InvalidDataException("V021 requires the exact N_move path");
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
        public static void RebaseAccessoryPayloadToNativeMakerAnchorV021(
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
            Matrix[] factors = FactorAffineTrs(expected, MatrixTolerance);
            SetMatrix(editor,payloadId,factors[1]);
            editor.CreateFrame(InnerName,payloadId);
            editor.InitLists();
            string innerPath=nMovePath+"/"+payloadRootName+"/"+InnerName;
            SetMatrix(editor,editor.GetFrameIdByPath(innerPath),factors[0]);
            for (int index = 0; index < directChildren.Count; index++)
            {
                Transform child = directChildren[index];
                int childId = editor.Frames.IndexOf(child);
                payloadId = editor.GetFrameIdByPath(nMovePath + "/" + payloadRootName);
                if (childId < 0 || payloadId < 0)
                    throw new InvalidDataException("Accessory payload identity changed before reparenting");
                editor.MoveFrame(childId, editor.GetFrameIdByPath(innerPath), 0);
            }
            editor.InitLists();

            payloadId = editor.GetFrameIdByPath(nMovePath + "/" + payloadRootName);
            Transform payload = payloadId < 0 ? null : editor.Frames[payloadId];
            if (payload == null || (payload.Parent as Transform) != Resolve(editor, nMovePath))
                throw new InvalidDataException("Runtime-parent payload root hierarchy did not close");
            float matrixError = MatrixMaximumDifference(LocalMatrix(Resolve(editor, nMovePath+"/"+payloadRootName+"/"+InnerName))*LocalMatrix(payload), expected);
            if (matrixError > MatrixTolerance)
                throw new InvalidDataException("Native Maker-anchor inverse changed while serializing: " + matrixError);
            for (int index = 0; index < directChildren.Count; index++)
            {
                Transform child = directChildren[index];
                if ((child.Parent as Transform) != Resolve(editor,innerPath))
                    throw new InvalidDataException("Accessory payload child was not moved below the runtime-parent root");
                string originalPath = directChildOriginalPaths[index];
                string expectedPath = innerPath + "/"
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
                "runtimeParentMode\tNATIVE_MAKER_ANCHOR_INVERSE_BELOW_N_MOVE_V021",
                "makerParentAnchor\t" + makerParentAnchor,
                "sourcePlacementAnchorName\t" + sourcePlacementAnchorName,
                "sourceAndMakerNamesDistinct\t" + (makerParentAnchor != sourcePlacementAnchorName ? "true" : "false"),
                "nativeMakerAnchorAuthoritySha256\t" + nativeMakerAnchorAuthoritySha256,
                "p3DesiredRestAuthoritySha256\t" + p3DesiredRestAuthoritySha256,
                "payloadRootPath\t" + nMovePath + "/" + payloadRootName,
                "movedDirectChildCount\t" + directChildren.Count.ToString(CultureInfo.InvariantCulture),
                "transformIdentityAndFullPathClosure\tPASS",
                "matrixMaximumDifference\t" + matrixError.ToString("R", CultureInfo.InvariantCulture),
                "factorCount\t2",
                "matrixMeaning\ttwo TRS helpers compose inverse(native Maker anchor world); source geometry, bones and bindposes are unchanged",
                "#status\tPASS_ACCESSORY_NATIVE_MAKER_REBASE_PRESAVE_V021"
            }, new UTF8Encoding(false));
            Report.ReportLog(
                "ACCESSORY_NATIVE_MAKER_REBASE_V021_PASS maker=" + makerParentAnchor
                + " source=" + sourcePlacementAnchorName);
        }

        [Plugin]
        public static void AuditAccessoryPayloadNativeMakerAnchorV021(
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
            float matrixError = MatrixMaximumDifference(LocalMatrix(Resolve(editor, nMovePath+"/"+payloadRootName+"/"+InnerName))*LocalMatrix(payload), expected);
            if (matrixError > MatrixTolerance)
                throw new InvalidDataException("Native Maker-anchor inverse changed after fresh reopen: " + matrixError);

            int rendererCount = 0;
            foreach (string path in SplitPaths(rendererPaths))
            {
                if (!path.StartsWith(payloadPath + "/" + InnerName + "/", StringComparison.Ordinal))
                    throw new InvalidDataException("Renderer is outside the native Maker-anchor rebase root: " + path);
                RendererAtPath(editor, path);
                rendererCount++;
            }
            if (rendererCount == 0) throw new InvalidDataException("V021 fresh audit requires renderers");

            File.WriteAllLines(reportTsv, new[] {
                "metric\tvalue",
                "runtimeParentMode\tNATIVE_MAKER_ANCHOR_INVERSE_BELOW_N_MOVE_V021",
                "makerParentAnchor\t" + makerParentAnchor,
                "sourcePlacementAnchorName\t" + sourcePlacementAnchorName,
                "sourceAndMakerNamesDistinct\t" + (makerParentAnchor != sourcePlacementAnchorName ? "true" : "false"),
                "nativeMakerAnchorAuthoritySha256\t" + nativeMakerAnchorAuthoritySha256,
                "p3DesiredRestAuthoritySha256\t" + p3DesiredRestAuthoritySha256,
                "payloadRootPath\t" + payloadPath,
                "rendererCount\t" + rendererCount.ToString(CultureInfo.InvariantCulture),
                "matrixMaximumDifference\t" + matrixError.ToString("R", CultureInfo.InvariantCulture),
                "factorCount\t2",
                "matrixMeaning\ttwo TRS helpers compose inverse(native Maker anchor world); source geometry, bones and bindposes are unchanged",
                "#status\tPASS_ACCESSORY_NATIVE_MAKER_REBASE_FRESH_V021"
            }, new UTF8Encoding(false));
            Report.ReportLog(
                "ACCESSORY_NATIVE_MAKER_REBASE_FRESH_V021_PASS maker=" + makerParentAnchor
                + " source=" + sourcePlacementAnchorName);
        }

        [Plugin]
        public static void AuditAccessoryRendererRuntimeRestWorldV021(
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
                    + " maxDelta=" + rightMultiplyError.ToString("R", CultureInfo.InvariantCulture));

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
                "#status\tPASS_ACCESSORY_RENDERER_RUNTIME_REST_WORLD_FRESH_V021"
            }, new UTF8Encoding(false));
            Report.ReportLog(
                "ACCESSORY_RENDERER_RUNTIME_REST_WORLD_FRESH_V021_PASS path=" + rendererPath
                + " maxDelta=" + rightMultiplyError.ToString("R", CultureInfo.InvariantCulture));
        }

        [Plugin]
        public static void ExportAccessoryFrameInventoryV021(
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
            rows.Add("#status\tPASS_ACCESSORY_FRAME_INVENTORY_V021");
            File.WriteAllLines(reportTsv, rows.ToArray(), new UTF8Encoding(false));
            Report.ReportLog("ACCESSORY_FRAME_INVENTORY_V021_PASS count=" + editor.Frames.Count);
        }
    }
}
