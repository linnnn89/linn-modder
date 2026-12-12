using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using SB3Utility;
using SlimDX;
using UnityPlugin;

namespace KKCharaCandidateSkinV002
{
    public static partial class Plugins
    {
        private static readonly Matrix MirrorX = Matrix.Scaling(-1f, 1f, 1f);
        private const string AuxAffinePrefix = "__kk_aux_affine__";
        private const string AuxAffinePolicy = "AUXILIARY_AFFINE_POLICY\tFIXED_NATIVE_AUXILIARY_TWO_TRS_V005";
        private static string F(float value) { return value.ToString("R", CultureInfo.InvariantCulture); }
        private static string D(double value) { return value.ToString("R", CultureInfo.InvariantCulture); }
        private static void Require(bool condition, string message) { if (!condition) throw new InvalidDataException(message); }
        private static bool Finite(float value) { return !Single.IsNaN(value) && !Single.IsInfinity(value); }

        private static Matrix Inverse(Matrix value)
        {
            Require(Math.Abs(value.Determinant()) > 1e-12, "Singular candidate coordinate matrix");
            value.Invert();
            return value;
        }

        private static float Delta(Matrix first, Matrix second)
        {
            float result = 0f;
            for (int r = 0; r < 4; r++) for (int c = 0; c < 4; c++)
            {
                Require(Finite(first[r, c]) && Finite(second[r, c]), "Nonfinite candidate coordinate matrix");
                result = Math.Max(result, Math.Abs(first[r, c] - second[r, c]));
            }
            return result;
        }

        private static string MatrixText(Matrix matrix)
        {
            List<string> cells = new List<string>();
            for (int r = 0; r < 4; r++) for (int c = 0; c < 4; c++) cells.Add(F(matrix[r, c]));
            return String.Join(",", cells.ToArray());
        }

        private static void WriteReport(string path, List<string> rows)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(path)));
            File.WriteAllLines(path, rows.ToArray(), new UTF8Encoding(false));
        }

        private static string Rooted(string path, string rootName)
        {
            string[] parts = path.Trim('/').Split('/');
            int found = -1;
            for (int i = 0; i < parts.Length; i++) if (parts[i] == rootName)
            {
                Require(found < 0, "Ambiguous root segment in imported bone path: " + path);
                found = i;
            }
            Require(found >= 0, "Imported bone is outside declared rig root: " + path);
            return String.Join("/", parts, found, parts.Length - found);
        }

        private static void VisitImported(ImportedFrame frame, string parentPath, Matrix parentWorld,
                                          Dictionary<string, ImportedFrame> frames, Dictionary<string, Matrix> worlds)
        {
            string path = parentPath.Length == 0 ? frame.Name : parentPath + "/" + frame.Name;
            Require(!frames.ContainsKey(path), "Duplicate full imported frame path: " + path);
            frames.Add(path, frame);
            Matrix world = frame.Matrix * parentWorld;
            worlds.Add(path, world);
            foreach (ImportedFrame child in frame) VisitImported(child, path, world, frames, worlds);
        }

        private static Dictionary<string, ImportedFrame> ImportedFrames(IImported imported, out Dictionary<string, Matrix> worlds)
        {
            Require(imported != null && imported.FrameList != null, "Imported frames are missing");
            Dictionary<string, ImportedFrame> result = new Dictionary<string, ImportedFrame>(StringComparer.Ordinal);
            worlds = new Dictionary<string, Matrix>(StringComparer.Ordinal);
            foreach (ImportedFrame frame in imported.FrameList) VisitImported(frame, "", Matrix.Identity, result, worlds);
            return result;
        }

        private static string FindImportedFrame(Dictionary<string, ImportedFrame> frames, string path)
        {
            string found = null;
            foreach (string candidate in frames.Keys)
                if (candidate == path || candidate.EndsWith("/" + path, StringComparison.Ordinal))
                {
                    Require(found == null, "Imported frame is ambiguous: " + path);
                    found = candidate;
                }
            Require(found != null, "Imported frame is missing: " + path);
            return found;
        }

        private static Matrix ImportedBoneOmittedAncestor(Dictionary<string, ImportedFrame> frames,
            Dictionary<string, Matrix> worlds, string bonePath)
        {
            string complete = FindImportedFrame(frames, bonePath);
            if (complete == bonePath) return Matrix.Identity;
            string omitted = complete.Substring(0, complete.Length - bonePath.Length - 1);
            Require(worlds.ContainsKey(omitted), "Imported bone omitted ancestor is not an authored frame: " + bonePath);
            return worlds[omitted];
        }

        private static void RequireBakedMeshProfile(Dictionary<string, ImportedFrame> frames, ImportedMesh mesh)
        {
            // SB3's FBX importer bakes each mesh node transform into its vertex
            // positions and removes that mesh frame. WorldCoords still remains
            // false; it is a ReplaceMeshRenderer option, not import provenance.
            // The independently qualified FBX control-point -> imported-vertex
            // correspondence is the source-world geometry authority. Never
            // apply the FBX mesh-node matrix a second time.
            foreach (string path in frames.Keys)
                Require(path != mesh.Name && !path.EndsWith("/" + mesh.Name, StringComparison.Ordinal),
                    "Candidate mesh retains a frame; unqualified non-baked FBX geometry basis: " + mesh.Name);
        }

        private static string LogicalBonePath(string path, bool affineAuxiliary)
        {
            if (!affineAuxiliary) return path;
            List<string> parts = new List<string>();
            foreach (string part in path.Split('/')) if (!part.StartsWith(AuxAffinePrefix, StringComparison.Ordinal)) parts.Add(part);
            return String.Join("/", parts.ToArray());
        }

        private static Dictionary<string, Transform> RuntimeBones(AnimatorEditor editor, string rootName, bool affineAuxiliary = false)
        {
            Dictionary<string, Transform> result = new Dictionary<string, Transform>(StringComparer.Ordinal);
            foreach (Transform frame in editor.Frames)
            {
                string path = frame.GetTransformPath();
                if (path == rootName || path.EndsWith("/" + rootName, StringComparison.Ordinal) || path.StartsWith(rootName + "/", StringComparison.Ordinal) || path.IndexOf("/" + rootName + "/", StringComparison.Ordinal) >= 0)
                {
                    string rooted = Rooted(path, rootName);
                    if (affineAuxiliary && rooted.Substring(rooted.LastIndexOf('/') + 1).StartsWith(AuxAffinePrefix, StringComparison.Ordinal)) continue;
                    rooted = LogicalBonePath(rooted, affineAuxiliary);
                    Require(!result.ContainsKey(rooted), "Duplicate runtime bone full path: " + rooted);
                    result.Add(rooted, frame);
                }
            }
            Require(result.ContainsKey(rootName), "Runtime root is missing: " + rootName);
            return result;
        }

        [Plugin]
        public static void AddCandidateRigPreserveWorldV002(AnimatorEditor editor, IImported imported,
            string rootName, int destParentId, double tolerance, string reportTsv)
        {
            Require(tolerance > 0 && tolerance <= 0.001, "Candidate rig tolerance must be in (0,0.001]");
            Dictionary<string, Matrix> worlds;
            Dictionary<string, ImportedFrame> frames = ImportedFrames(imported, out worlds);
            string rootPath = FindImportedFrame(frames, rootName);
            ImportedFrame source = frames[rootPath];
            Transform destination = destParentId >= 0 ? editor.Frames[destParentId] : editor.Parser.RootTransform;
            Matrix destinationWorld = Transform.WorldTransform(destination);
            Matrix expectedWorld = MirrorX * worlds[rootPath] * MirrorX;
            Matrix targetLocalUnity = expectedWorld * Inverse(destinationWorld);
            Matrix targetLocalImported = MirrorX * targetLocalUnity * MirrorX;
            Vector3 scale, translation;
            Quaternion rotation;
            targetLocalImported.Decompose(out scale, out rotation, out translation);
            Matrix recomposed = Matrix.Scaling(scale) * Matrix.RotationQuaternion(rotation) * Matrix.Translation(translation);
            Require(Delta(targetLocalImported, recomposed) <= tolerance, "FBX ancestor matrix produces shear unsupported by Unity Transform");
            Matrix originalLocal = source.Matrix;
            try
            {
                // Fold exactly the omitted authored ancestors into the selected
                // root. Only the importer object is temporary; source files and
                // each authored descendant local matrix remain unchanged.
                source.Matrix = targetLocalImported;
                editor.AddFrame(source, destParentId);
            }
            finally { source.Matrix = originalLocal; }
            Dictionary<string, Transform> bones = RuntimeBones(editor, rootName);
            List<string> rows = new List<string>();
            rows.Add("path\tworldMatrixMaxDelta");
            float worst = 0f;
            int count = 0;
            foreach (KeyValuePair<string, Matrix> pair in worlds)
            {
                if (pair.Key != rootPath && !pair.Key.StartsWith(rootPath + "/", StringComparison.Ordinal)) continue;
                string path = Rooted(pair.Key, rootName);
                Require(bones.ContainsKey(path), "Runtime rig omitted imported bone: " + path);
                float delta = Delta(Transform.WorldTransform(bones[path]), MirrorX * pair.Value * MirrorX);
                Require(delta <= tolerance, "Runtime rig world transform differs from complete FBX ancestry: " + path + " delta=" + F(delta));
                worst = Math.Max(worst, delta);
                rows.Add(path + "\t" + F(delta));
                count++;
            }
            rows.Add("#importedRootPath\t" + rootPath);
            rows.Add("#rootWorldMatrixRowMajor\t" + MatrixText(expectedWorld));
            rows.Add("#boneCount\t" + count);
            rows.Add("#worldMatrixMaxDelta\t" + F(worst));
            rows.Add("#extraScaleApplied\tfalse");
            rows.Add("#sourceFileMutated\tfalse");
            rows.Add("#status\tPASS_CANDIDATE_IMPORTED_RIG_WORLD_CLOSURE_V002");
            editor.Changed = true;
            WriteReport(reportTsv, rows);
        }

        private static Dictionary<string, Matrix> ReadNativeRigAuthority(string path, string rootName)
        {
            Require(!String.IsNullOrWhiteSpace(path) && File.Exists(path), "Native rig basis requires a pinned authority TSV");
            string[] lines = File.ReadAllLines(path, Encoding.UTF8);
            Require(lines.Length > 1 && lines[0].TrimStart('\uFEFF') == "path\tworldMatrixRowMajor", "Native rig TSV requires path/worldMatrixRowMajor columns");
            Dictionary<string, Matrix> result = new Dictionary<string, Matrix>(StringComparer.Ordinal);
            for (int line = 1; line < lines.Length; line++)
            {
                if (String.IsNullOrWhiteSpace(lines[line]) || lines[line].StartsWith("#", StringComparison.Ordinal)) continue;
                string[] row = lines[line].Split('\t');
                Require(row.Length == 2 && row[0] == Rooted(row[0], rootName), "Native authority path must be rooted exactly at " + rootName);
                Require(!result.ContainsKey(row[0]), "Duplicate native authority path: " + row[0]);
                Matrix world = ParseMatrix(row[1]);
                Delta(world, world);
                Inverse(world);
                result.Add(row[0], world);
            }
            Require(result.ContainsKey(rootName), "Native authority must explicitly cover the runtime root, not retain an FBX root basis");
            return result;
        }

        private static Dictionary<string, Matrix> NativeTargetWorlds(Dictionary<string, ImportedFrame> frames,
            Dictionary<string, Matrix> worlds, string rootName, Dictionary<string, Matrix> native, bool semanticWorld, double tolerance)
        {
            if (semanticWorld) RequireNativeSourceOrigins(frames, worlds, native, tolerance);
            string rootPath = FindImportedFrame(frames, rootName);
            Dictionary<string, Matrix> targets = new Dictionary<string, Matrix>(StringComparer.Ordinal);
            foreach (KeyValuePair<string, Matrix> pair in worlds)
            {
                if (pair.Key != rootPath && !pair.Key.StartsWith(rootPath + "/", StringComparison.Ordinal)) continue;
                string path = Rooted(pair.Key, rootName);
                targets.Add(path, native.ContainsKey(path) ? native[path] :
                    semanticWorld ? pair.Value : MirrorX * pair.Value * MirrorX);
            }
            foreach (string path in native.Keys) Require(targets.ContainsKey(path), "Native authority names a bone absent from the source rig: " + path);
            string heightPath = rootName + "/cf_n_height";
            Require(!targets.ContainsKey(heightPath) || native.ContainsKey(heightPath), "Native authority must explicitly cover cf_n_height");
            return targets;
        }

        private static float RequireNativeSourceOrigins(Dictionary<string, ImportedFrame> frames,
            Dictionary<string, Matrix> worlds, Dictionary<string, Matrix> native, double tolerance)
        {
            float worst = 0f;
            foreach (KeyValuePair<string, Matrix> pair in native)
            {
                Matrix sourceWorld = worlds[FindImportedFrame(frames, pair.Key)];
                float delta = (Vector3.TransformCoordinate(Vector3.Zero, sourceWorld) -
                    Vector3.TransformCoordinate(Vector3.Zero, pair.Value)).Length();
                Require(Finite(delta) && delta <= tolerance,
                    "Native semantic source/authority bone origins differ (no axis or side guessing): " + pair.Key + " delta=" + F(delta));
                worst = Math.Max(worst, delta);
            }
            return worst;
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

        private sealed class AuxAffinePlan
        {
            public string Path, HelperPath;
            public Matrix ChildLocal, HelperLocal, Composite;
        }

        private static string AffinePhysicalPath(string logical, Dictionary<string, AuxAffinePlan> plans)
        {
            List<string> result = new List<string>(); string prefix = "";
            foreach (string part in logical.Split('/'))
            {
                prefix = prefix.Length == 0 ? part : prefix + "/" + part;
                if (plans.ContainsKey(prefix)) result.Add(AuxAffinePrefix + part);
                result.Add(part);
            }
            return String.Join("/", result.ToArray());
        }

        private static Dictionary<string, AuxAffinePlan> NativeAffinePlans(Dictionary<string, Matrix> targets,
            Dictionary<string, Matrix> native, double tolerance)
        {
            Dictionary<string, AuxAffinePlan> plans = new Dictionary<string, AuxAffinePlan>(StringComparer.Ordinal);
            foreach (string path in targets.Keys)
            {
                string name = path.Substring(path.LastIndexOf('/') + 1);
                Require(!name.StartsWith(AuxAffinePrefix, StringComparison.Ordinal), "Source rig collides with reserved affine helper names");
                int separator = path.LastIndexOf('/');
                if (separator < 0 || native.ContainsKey(path)) continue;
                string parent = path.Substring(0, separator);
                if (!native.ContainsKey(parent)) continue;
                Matrix composite = targets[path] * Inverse(targets[parent]);
                Matrix[] factor = FactorAffineTrs(composite, tolerance);
                plans.Add(path, new AuxAffinePlan { Path = path, Composite = composite, ChildLocal = factor[0], HelperLocal = factor[1] });
            }
            foreach (AuxAffinePlan plan in plans.Values)
            {
                string actual = AffinePhysicalPath(plan.Path, plans);
                plan.HelperPath = actual.Substring(0, actual.LastIndexOf('/'));
            }
            return plans;
        }

        private static ImportedFrame NativeAffineTree(string path, Dictionary<string, ImportedFrame> frames,
            Dictionary<string, Matrix> targets, Dictionary<string, AuxAffinePlan> plans, Matrix destinationWorld, double tolerance)
        {
            ImportedFrame source = frames[FindImportedFrame(frames, path)];
            string parent = path.LastIndexOf('/') < 0 ? "" : path.Substring(0, path.LastIndexOf('/'));
            Matrix local = plans.ContainsKey(path) ? plans[path].ChildLocal : targets[path] * Inverse(parent.Length == 0 ? destinationWorld : targets[parent]);
            RequireTransformTrs(local, tolerance, path);
            ImportedFrame copy = new ImportedFrame { Name = source.Name, Matrix = MirrorX * local * MirrorX };
            copy.InitChildren(source.Count);
            foreach (ImportedFrame child in source) copy.AddChild(NativeAffineTree(path + "/" + child.Name, frames, targets, plans, destinationWorld, tolerance));
            if (!plans.ContainsKey(path)) return copy;
            ImportedFrame helper = new ImportedFrame { Name = AuxAffinePrefix + source.Name, Matrix = MirrorX * plans[path].HelperLocal * MirrorX };
            helper.InitChildren(1); helper.AddChild(copy);
            return helper;
        }

        private static List<string> NativeRigWitness(AnimatorEditor editor, Dictionary<string, ImportedFrame> frames,
            Dictionary<string, Matrix> sourceWorlds, string rootName, Dictionary<string, Matrix> native,
            Dictionary<string, Matrix> targets, double tolerance, bool semanticWorld, bool affineAuxiliary = false)
        {
            Dictionary<string, Transform> actual = RuntimeBones(editor, rootName, affineAuxiliary);
            Require(actual.Count == targets.Count, "Native target rig inventory differs from the source full-path inventory");
            List<string> rows = new List<string> { "NATIVE_BASIS_POLICY\t" + (semanticWorld ?
                "NATIVE_AUTHORITY_SOURCE_SEMANTIC_WORLD_V004" : "NATIVE_AUTHORITY_STANDARD_KEEP_SOURCE_AUX_V003") };
            Matrix sourceBasis = semanticWorld ? Matrix.Identity : MirrorX;
            if (semanticWorld) rows.Add("#nativeSourceOriginMaxDelta\t" + F(RequireNativeSourceOrigins(frames, sourceWorlds, native, tolerance)));
            Dictionary<string, AuxAffinePlan> affinePlans = affineAuxiliary ? NativeAffinePlans(targets, native, tolerance) : new Dictionary<string, AuxAffinePlan>();
            if (affineAuxiliary)
            {
                rows.Add(AuxAffinePolicy);
                foreach (AuxAffinePlan plan in affinePlans.Values)
                    rows.Add("AUX_AFFINE_HELPER\t" + plan.Path + "\t" + plan.HelperPath + "\t" + MatrixText(plan.ChildLocal) +
                        "\t" + MatrixText(plan.HelperLocal) + "\t" + MatrixText(plan.Composite));
            }
            List<string> paths = new List<string>(targets.Keys);
            paths.Sort(StringComparer.Ordinal);
            foreach (string path in paths)
            {
                Require(actual.ContainsKey(path), "Native target bone is missing: " + path);
                Require(Delta(Transform.WorldTransform(actual[path]), targets[path]) <= tolerance, "Native target world matrix differs: " + path);
                Matrix sourceWorld = sourceBasis * sourceWorlds[FindImportedFrame(frames, path)] * sourceBasis;
                string parent = path == rootName ? "" : path.Substring(0, path.LastIndexOf('/'));
                Matrix local = parent.Length == 0 ? targets[path] : targets[path] * Inverse(targets[parent]);
                if (!affinePlans.ContainsKey(path)) RequireTransformTrs(local, tolerance, path);
                rows.Add("RIG_TARGET\t" + path + "\t" + (native.ContainsKey(path) ? "NATIVE_AUTHORITY" : "SOURCE_WORLD_AUX") +
                    "\t" + MatrixText(sourceWorld) + "\t" + MatrixText(targets[path]) + "\t" + parent + "\t" + MatrixText(local));
            }
            if (affineAuxiliary) AuditNativeRigWitness(actual, rootName, rows.ToArray(), tolerance, RuntimeBones(editor, rootName));
            return rows;
        }

        [Plugin]
        public static void AddCandidateRigNativeWorldV003(AnimatorEditor editor, IImported imported,
            string rootName, int destParentId, string nativeRigAuthorityTsv, double tolerance, string reportTsv)
        {
            AddCandidateRigNativeWorld(editor, imported, rootName, destParentId, nativeRigAuthorityTsv, tolerance, reportTsv, false, false);
        }

        [Plugin]
        public static void AddCandidateRigNativeSemanticWorldV004(AnimatorEditor editor, IImported imported,
            string rootName, int destParentId, string nativeRigAuthorityTsv, double tolerance, string reportTsv)
        {
            AddCandidateRigNativeWorld(editor, imported, rootName, destParentId, nativeRigAuthorityTsv, tolerance, reportTsv, true, false);
        }

        [Plugin]
        public static void AddCandidateRigNativeAffineWorldV005(AnimatorEditor editor, IImported imported,
            string rootName, int destParentId, string nativeRigAuthorityTsv, double tolerance, string reportTsv)
        {
            AddCandidateRigNativeWorld(editor, imported, rootName, destParentId, nativeRigAuthorityTsv, tolerance, reportTsv, true, true);
        }

        private static void AddCandidateRigNativeWorld(AnimatorEditor editor, IImported imported,
            string rootName, int destParentId, string nativeRigAuthorityTsv, double tolerance, string reportTsv, bool semanticWorld, bool affineAuxiliary)
        {
            Require(tolerance > 0 && tolerance <= 0.001, "Native candidate rig tolerance must be in (0,0.001]");
            Dictionary<string, Matrix> worlds;
            Dictionary<string, ImportedFrame> frames = ImportedFrames(imported, out worlds);
            string rootPath = FindImportedFrame(frames, rootName);
            Dictionary<string, Matrix> native = ReadNativeRigAuthority(nativeRigAuthorityTsv, rootName);
            Dictionary<string, Matrix> targets = NativeTargetWorlds(frames, worlds, rootName, native, semanticWorld, tolerance);
            Transform destination = destParentId >= 0 ? editor.Frames[destParentId] : editor.Parser.RootTransform;
            Matrix destinationWorld = Transform.WorldTransform(destination);
            if (affineAuxiliary)
            {
                // Build a disjoint importer tree. The retained IImported frames
                // and source files are never modified, even if AddFrame fails.
                Dictionary<string, AuxAffinePlan> plans = NativeAffinePlans(targets, native, tolerance);
                ImportedFrame tree = NativeAffineTree(rootName, frames, targets, plans, destinationWorld, tolerance);
                editor.AddFrame(tree, destParentId);
                List<string> affineRows = NativeRigWitness(editor, frames, worlds, rootName, native, targets, tolerance, semanticWorld, true);
                affineRows.Add("#nativeRigAuthorityTsv\t" + Path.GetFullPath(nativeRigAuthorityTsv));
                affineRows.Add("#nativeAuthorityBoneCount\t" + native.Count);
                affineRows.Add("#sourceWorldPreservedAuxCount\t" + (targets.Count - native.Count));
                affineRows.Add("#nativeAuxiliaryAffineHelperCount\t" + plans.Count);
                affineRows.Add("#sourceFileMutated\tfalse");
                affineRows.Add("#status\tPASS_CANDIDATE_IMPORTED_RIG_WORLD_CLOSURE_V002");
                editor.Changed = true; WriteReport(reportTsv, affineRows); return;
            }
            Dictionary<ImportedFrame, Matrix> originalLocals = new Dictionary<ImportedFrame, Matrix>();
            Dictionary<ImportedFrame, Matrix> replacementLocals = new Dictionary<ImportedFrame, Matrix>();
            foreach (KeyValuePair<string, Matrix> pair in targets)
            {
                string path = pair.Key;
                string parent = path == rootName ? "" : path.Substring(0, path.LastIndexOf('/'));
                Matrix localUnity = pair.Value * Inverse(parent.Length == 0 ? destinationWorld : targets[parent]);
                Matrix localImported = MirrorX * localUnity * MirrorX;
                RequireTransformTrs(localImported, tolerance, path);
                ImportedFrame frame = frames[FindImportedFrame(frames, path)];
                originalLocals.Add(frame, frame.Matrix);
                replacementLocals.Add(frame, localImported);
            }
            try
            {
                foreach (KeyValuePair<ImportedFrame, Matrix> pair in replacementLocals) pair.Key.Matrix = pair.Value;
                editor.AddFrame(frames[rootPath], destParentId);
            }
            finally { foreach (KeyValuePair<ImportedFrame, Matrix> pair in originalLocals) pair.Key.Matrix = pair.Value; }
            List<string> rows = NativeRigWitness(editor, frames, worlds, rootName, native, targets, tolerance, semanticWorld);
            rows.Add("#nativeRigAuthorityTsv\t" + Path.GetFullPath(nativeRigAuthorityTsv));
            rows.Add("#nativeAuthorityBoneCount\t" + native.Count);
            rows.Add("#sourceWorldPreservedAuxCount\t" + (targets.Count - native.Count));
            rows.Add("#sourceFileMutated\tfalse");
            rows.Add("#status\tPASS_CANDIDATE_IMPORTED_RIG_WORLD_CLOSURE_V002");
            editor.Changed = true;
            WriteReport(reportTsv, rows);
        }

        [Plugin]
        public static void WriteCandidateImportedMeshInventoryV002(IImported imported, int meshIndex, string reportTsv)
        {
            ImportedMesh mesh = imported.MeshList[meshIndex];
            List<string> rows = new List<string>();
            rows.Add("submesh\tvertex\tx\ty\tz\tuv\tindices\tweights\tmaterial");
            for (int submesh = 0; submesh < mesh.SubmeshList.Count; submesh++)
            {
                ImportedSubmesh part = mesh.SubmeshList[submesh];
                for (int vertex = 0; vertex < part.VertexList.Count; vertex++)
                {
                    ImportedVertex value = part.VertexList[vertex];
                    List<string> uv = new List<string>(), indices = new List<string>(), weights = new List<string>();
                    foreach (float cell in value.UV) uv.Add(F(cell));
                    foreach (byte cell in value.BoneIndices) indices.Add(cell.ToString(CultureInfo.InvariantCulture));
                    foreach (float cell in value.Weights) weights.Add(F(cell));
                    rows.Add(submesh + "\t" + vertex + "\t" + F(value.Position.X) + "\t" + F(value.Position.Y) + "\t" + F(value.Position.Z) +
                             "\t" + String.Join(",", uv.ToArray()) + "\t" + String.Join(",", indices.ToArray()) + "\t" + String.Join(",", weights.ToArray()) + "\t" + part.Material);
                }
            }
            WriteReport(reportTsv, rows);
            Dictionary<string, Matrix> worlds;
            Dictionary<string, ImportedFrame> frames = ImportedFrames(imported, out worlds);
            List<string> basis = new List<string> { "#meshName\t" + mesh.Name };
            foreach (KeyValuePair<string, Matrix> frame in worlds)
                if (frame.Key == mesh.Name || frame.Key.EndsWith("/" + mesh.Name, StringComparison.Ordinal))
                    basis.Add("#meshFrameWorld\t" + MatrixText(frame.Value));
            for (int part = 0; part < mesh.SubmeshList.Count; part++)
                basis.Add("#submeshWorldCoords\t" + part + "\t" + mesh.SubmeshList[part].WorldCoords);
            foreach (ImportedBone bone in mesh.BoneList)
            {
                Matrix world = worlds[FindImportedFrame(frames, bone.Name)];
                basis.Add("BONE\t" + bone.Name + "\t" + MatrixText(bone.Matrix) + "\t" + MatrixText(world) + "\t" + MatrixText(bone.Matrix * world));
            }
            WriteReport(reportTsv + ".basis.tsv", basis);
        }

        private static SkinnedMeshRenderer Renderer(AnimatorEditor editor, string name)
        {
            SkinnedMeshRenderer found = null;
            foreach (Renderer value in editor.Meshes)
                if (value.m_GameObject.instance != null && value.m_GameObject.instance.m_Name == name)
                {
                    Require(found == null, "Candidate renderer name is ambiguous: " + name);
                    found = value as SkinnedMeshRenderer;
                    Require(found != null, "Candidate renderer is not skinned: " + name);
                }
            Require(found != null && found.m_Mesh.instance != null, "Candidate renderer/mesh is missing: " + name);
            return found;
        }

        private static Transform RendererTransform(SkinnedMeshRenderer renderer)
        {
            Transform result = renderer.m_GameObject.instance.FindLinkedComponent(UnityClassID.Transform);
            Require(result != null, "Candidate renderer has no Transform");
            return result;
        }

        private static long VertexKey(int submesh, int vertex) { return ((long)submesh << 32) | (uint)vertex; }

        private static Dictionary<long, int[]> ReadVertexMap(string path, ImportedMesh half, ImportedMesh normal)
        {
            Require(!String.IsNullOrWhiteSpace(path) && File.Exists(path), "REUSE_NORMAL_VERTEX_MAP requires the explicit imported-vertex map TSV");
            Dictionary<long, int[]> result = new Dictionary<long, int[]>();
            string[] lines = File.ReadAllLines(path, Encoding.UTF8);
            Require(lines.Length > 0, "Empty half-to-normal vertex map");
            string[] header = lines[0].TrimStart('\uFEFF').Split('\t');
            string[] fields = { "halfSubmesh", "halfVertex", "normalSubmesh", "normalVertex" };
            int[] offsets = new int[4];
            int unused;
            bool hasHeader = !Int32.TryParse(header[0], NumberStyles.None, CultureInfo.InvariantCulture, out unused);
            for (int i = 0; i < 4; i++)
            {
                offsets[i] = hasHeader ? Array.IndexOf(header, fields[i]) : i;
                Require(offsets[i] >= 0, "Vertex map column missing: " + fields[i]);
            }
            for (int line = hasHeader ? 1 : 0; line < lines.Length; line++)
            {
                if (String.IsNullOrWhiteSpace(lines[line]) || lines[line].StartsWith("#", StringComparison.Ordinal)) continue;
                string[] cells = lines[line].Split('\t');
                int[] values = new int[4];
                for (int i = 0; i < 4; i++)
                    Require(offsets[i] < cells.Length && Int32.TryParse(cells[offsets[i]], NumberStyles.None, CultureInfo.InvariantCulture, out values[i]), "Invalid vertex-map row " + line);
                Require(values[0] >= 0 && values[0] < half.SubmeshList.Count && values[1] >= 0 && values[1] < half.SubmeshList[values[0]].VertexList.Count,
                        "Half vertex-map index is out of range at row " + line);
                Require(values[2] >= 0 && values[2] < normal.SubmeshList.Count && values[3] >= 0 && values[3] < normal.SubmeshList[values[2]].VertexList.Count,
                        "Normal vertex-map index is out of range at row " + line);
                long key = VertexKey(values[0], values[1]);
                Require(!result.ContainsKey(key), "Duplicate half vertex-map row " + line);
                result.Add(key, new int[] { values[2], values[3] });
            }
            int count = 0;
            for (int s = 0; s < half.SubmeshList.Count; s++)
                for (int v = 0; v < half.SubmeshList[s].VertexList.Count; v++)
                {
                    Require(result.ContainsKey(VertexKey(s, v)), "Half vertex is not mapped: " + s + "/" + v);
                    count++;
                }
            Require(result.Count == count, "Vertex map contains unexpected rows");
            return result;
        }

        private static string WeightText(ImportedVertex value, int paletteCount)
        {
            Require(value.Weights != null && value.Weights.Length == 4 && value.BoneIndices != null && value.BoneIndices.Length == 4,
                    "Imported candidate vertex requires an explicit four-influence skin payload");
            float sum = 0f;
            List<string> cells = new List<string>();
            for (int i = 0; i < 4; i++)
            {
                float weight = value.Weights[i];
                Require(Finite(weight) && weight >= 0f, "Imported candidate has negative/nonfinite weight");
                Require(weight == 0f || value.BoneIndices[i] < paletteCount, "Imported positive influence exceeds its actual bone palette");
                sum += weight;
                cells.Add((weight == 0f ? 0 : value.BoneIndices[i]).ToString(CultureInfo.InvariantCulture));
                cells.Add(F(weight));
            }
            Require(Math.Abs(sum - 1f) <= 0.001f, "Imported skin weights do not sum to one; no implicit normalization permitted");
            return String.Join(",", cells.ToArray());
        }

        private static void RequireDuplicateWeightsAgree(ImportedMesh mesh)
        {
            // Seam/material duplicates of an identical geometric+UV source point
            // must not hide differing normal skin authority behind a chosen map.
            Dictionary<string, string> signatures = new Dictionary<string, string>(StringComparer.Ordinal);
            foreach (ImportedSubmesh part in mesh.SubmeshList) foreach (ImportedVertex vertex in part.VertexList)
            {
                List<string> key = new List<string> { F(vertex.Position.X), F(vertex.Position.Y), F(vertex.Position.Z) };
                foreach (float uv in vertex.UV) key.Add(F(uv));
                string signature = String.Join(",", key.ToArray());
                string weights = WeightText(vertex, mesh.BoneList.Count);
                if (signatures.ContainsKey(signature)) Require(signatures[signature] == weights, "Normal source duplicate vertices have conflicting weights");
                else signatures.Add(signature, weights);
            }
        }

        private static string VectorText(Vector3 value) { return F(value.X) + "," + F(value.Y) + "," + F(value.Z); }
        private static string TangentText(Vector4 value) { return F(value.X) + "," + F(value.Y) + "," + F(value.Z) + "," + F(value.W); }
        private static bool FiniteTangent(Vector4 value) { return Finite(value.X) && Finite(value.Y) && Finite(value.Z) && Finite(value.W); }
        private static Vector4 ParseTangent(string text)
        {
            string[] cells = text.Split(',');
            Require(cells.Length == 4, "Invalid source tangent witness");
            Vector4 value = new Vector4(Single.Parse(cells[0], CultureInfo.InvariantCulture), Single.Parse(cells[1], CultureInfo.InvariantCulture),
                Single.Parse(cells[2], CultureInfo.InvariantCulture), Single.Parse(cells[3], CultureInfo.InvariantCulture));
            Require(FiniteTangent(value), "Source tangent witness is nonfinite");
            return value;
        }
        private static Vector3 ParseVector(string text)
        {
            string[] cells = text.Split(',');
            Require(cells.Length == 3, "Invalid candidate witness vector");
            return new Vector3(Single.Parse(cells[0], CultureInfo.InvariantCulture), Single.Parse(cells[1], CultureInfo.InvariantCulture), Single.Parse(cells[2], CultureInfo.InvariantCulture));
        }

        private static Matrix ParseMatrix(string text)
        {
            string[] cells = text.Split(',');
            Require(cells.Length == 16, "Invalid candidate witness matrix");
            Matrix result = Matrix.Identity;
            for (int r = 0; r < 4; r++) for (int c = 0; c < 4; c++) result[r, c] = Single.Parse(cells[r * 4 + c], CultureInfo.InvariantCulture);
            return result;
        }

        private static Vector3 UnitOrZero(Vector3 value)
        {
            Require(Finite(value.X) && Finite(value.Y) && Finite(value.Z), "Nonfinite candidate normal/tangent");
            float length = value.Length();
            return length > 1e-10f ? value / length : Vector3.Zero;
        }

        private static void SetCandidateRendererBounds(SkinnedMeshRenderer renderer, Operations.vMesh geometry, Matrix hostWorld)
        {
            Matrix toRoot = hostWorld * Inverse(Transform.WorldTransform(renderer.m_RootBone.instance));
            Vector3 minimum = new Vector3(Single.MaxValue), maximum = new Vector3(Single.MinValue);
            foreach (Operations.vSubmesh part in geometry.submeshes) foreach (Operations.vVertex vertex in part.vertexList)
            {
                Vector3 point = Vector3.TransformCoordinate(vertex.position, toRoot);
                minimum = Vector3.Minimize(minimum, point);
                maximum = Vector3.Maximize(maximum, point);
            }
            // SB3 SetBoundingBox transforms only two corners and omits the
            // renderer host. A rotated root needs a real root-local envelope.
            renderer.m_AABB.m_Center = (minimum + maximum) * 0.5f;
            renderer.m_AABB.m_Extent = (maximum - minimum) * 0.5f;
        }

        [Plugin]
        public static void RefreshCandidateRendererBoundsV002(AnimatorEditor editor, string rendererName, string reportTsv)
        {
            SkinnedMeshRenderer renderer = Renderer(editor, rendererName);
            Require(renderer.m_RootBone.instance != null, "Candidate bounds require the actual runtime root bone");
            Operations.vMesh geometry = new Operations.vMesh(renderer, true, false);
            Matrix hostWorld = Transform.WorldTransform(RendererTransform(renderer));
            SetCandidateRendererBounds(renderer, geometry, hostWorld);
            editor.Changed = true;
            WriteReport(reportTsv, new List<string> { "#renderer\t" + rendererName,
                "#rootLocalBoundsCenter\t" + VectorText(renderer.m_AABB.m_Center),
                "#rootLocalBoundsExtent\t" + VectorText(renderer.m_AABB.m_Extent),
                "#geometryOrWeightsMutated\tfalse", "#status\tPASS_CANDIDATE_RENDERER_BOUNDS_V002" });
        }

        [Plugin]
        public static void RepairCandidateTangentsFromSourceWitnessV002(AnimatorEditor editor, string rendererName,
            string expectedReportTsv, string reportTsv)
        {
            string[] witness = File.ReadAllLines(expectedReportTsv, Encoding.UTF8);
            Require(Array.IndexOf(witness, "#status\tPASS_CANDIDATE_RENDERER_SKIN_WORLD_CLOSURE_V002") >= 0,
                "Tangent repair requires successful source-derived skin witness");
            Require(Array.IndexOf(witness, "RENDERER\t" + rendererName) >= 0, "Tangent source witness belongs to another renderer");
            Dictionary<long, string[]> sourceRows = new Dictionary<long, string[]>();
            double tolerance = 0;
            foreach (string line in witness)
            {
                string[] row = Columns(line, "TOLERANCE");
                if (row != null) tolerance = Double.Parse(row[1], CultureInfo.InvariantCulture);
                row = Columns(line, "VERTEX");
                if (row == null) continue;
                int part = Int32.Parse(row[1], CultureInfo.InvariantCulture), vertex = Int32.Parse(row[2], CultureInfo.InvariantCulture);
                Require(row.Length >= 6 && !sourceRows.ContainsKey(VertexKey(part, vertex)), "Source tangent witness is missing or duplicated");
                sourceRows.Add(VertexKey(part, vertex), row);
            }
            Require(tolerance > 0 && tolerance <= 0.001, "Source tangent tolerance invalid");
            SkinnedMeshRenderer renderer = Renderer(editor, rendererName);
            Operations.vMesh geometry = new Operations.vMesh(renderer, true, false);
            Matrix hostWorld = Transform.WorldTransform(RendererTransform(renderer));
            int count = 0, repaired = 0, sourceZero = 0, projectedZero = 0;
            List<string> rows = new List<string> { "submesh\tvertex\tpolicy\tsourceTangent\trestoredTangent" };
            for (int part = 0; part < geometry.submeshes.Count; part++)
                for (int vertex = 0; vertex < geometry.submeshes[part].vertexList.Count; vertex++)
                {
                    long key = VertexKey(part, vertex);
                    Require(sourceRows.ContainsKey(key), "Source tangent witness omitted a current vertex");
                    count++;
                    Operations.vVertex value = geometry.submeshes[part].vertexList[vertex];
                    if (FiniteTangent(value.tangent)) continue;
                    string[] sourceRow = sourceRows[key];
                    Require((Vector3.TransformCoordinate(value.position, hostWorld) - ParseVector(sourceRow[3])).Length() <= tolerance,
                        "Tangent repair source/current vertex identity mismatch");
                    Vector4 source = ParseTangent(sourceRow[5]);
                    Vector3 normal = UnitOrZero(value.normal);
                    Vector3 tangent = new Vector3(source.X, source.Y, source.Z);
                    bool wasSourceZero = tangent.LengthSquared() <= 1e-20f;
                    tangent -= normal * Vector3.Dot(normal, tangent);
                    bool isProjectedZero = tangent.LengthSquared() <= 1e-20f;
                    tangent = UnitOrZero(tangent);
                    value.tangent = new Vector4(tangent, source.W);
                    Require(FiniteTangent(value.tangent), "Restored source tangent is nonfinite");
                    string policy = "FINITE_SOURCE_TANGENT_PROJECTED_TO_CURRENT_NORMAL";
                    if (wasSourceZero) { sourceZero++; policy = "UV_DEGENERATE_SOURCE_ZERO_TANGENT"; }
                    else if (isProjectedZero) { projectedZero++; policy = "SOURCE_TANGENT_PARALLEL_CURRENT_NORMAL_ZERO"; }
                    else Require(Math.Abs(tangent.Length() - 1f) <= tolerance && Math.Abs(Vector3.Dot(normal, tangent)) <= tolerance,
                        "Restored source tangent is not an orthonormal direction");
                    rows.Add(part + "\t" + vertex + "\t" + policy + "\t" + TangentText(source) + "\t" + TangentText(value.tangent));
                    repaired++;
                }
            Require(sourceRows.Count == count, "Source tangent witness contains unexpected vertices");
            if (repaired > 0)
            {
                geometry.Flush();
                SetCandidateRendererBounds(renderer, geometry, hostWorld);
                editor.Changed = true;
            }
            rows.Add("#renderer\t" + rendererName);
            rows.Add("#repairedNonfiniteTangents\t" + repaired);
            rows.Add("#uvDegenerateSourceZeroTangents\t" + sourceZero);
            rows.Add("#sourceTangentParallelCurrentNormalZero\t" + projectedZero);
            rows.Add("#positionsNormalsWeightsMutated\tfalse");
            rows.Add("#status\tPASS_CANDIDATE_SOURCE_TANGENT_REPAIR_V002");
            WriteReport(reportTsv, rows);
        }

        private static string[] Columns(string line, string prefix) { return line.StartsWith(prefix + "\t", StringComparison.Ordinal) ? line.Split('\t') : null; }

        private static string FaceText(int[] indices)
        {
            Require(indices != null && indices.Length == 3, "Native semantic source face is not a triangle");
            return indices[0] + "," + indices[1] + "," + indices[2];
        }

        private static int[] ParseFace(string text)
        {
            string[] cells = text.Split(',');
            Require(cells.Length == 3, "Native semantic face witness is not a triangle");
            int[] result = new int[3];
            for (int i = 0; i < 3; i++) result[i] = Int32.Parse(cells[i], CultureInfo.InvariantCulture);
            return result;
        }

        private static int[] SemanticFace(int[] source, bool reverse, int vertexCount)
        {
            Require(source != null && source.Length == 3, "Native semantic source face is not a triangle");
            for (int i = 0; i < 3; i++)
                Require(source[i] >= 0 && source[i] < vertexCount && source[i] <= UInt16.MaxValue,
                    "Native semantic source triangle index is outside its unchanged submesh");
            return reverse ? new int[] { source[0], source[2], source[1] } : (int[])source.Clone();
        }

        private static Matrix ActualLocal(Transform frame)
        {
            return Matrix.Scaling(frame.m_LocalScale) * Matrix.RotationQuaternion(frame.m_LocalRotation) * Matrix.Translation(frame.m_LocalPosition);
        }

        private static Dictionary<string, Matrix> AuditNativeRigWitness(Dictionary<string, Transform> actual,
            string rootName, string[] witness, double tolerance, Dictionary<string, Transform> physical)
        {
            bool legacyNativePolicy = Array.IndexOf(witness, "NATIVE_BASIS_POLICY\tNATIVE_AUTHORITY_STANDARD_KEEP_SOURCE_AUX_V003") >= 0;
            bool semanticWorld = Array.IndexOf(witness, "NATIVE_BASIS_POLICY\tNATIVE_AUTHORITY_SOURCE_SEMANTIC_WORLD_V004") >= 0;
            bool nativePolicy = legacyNativePolicy || semanticWorld;
            bool affineAuxiliary = Array.IndexOf(witness, AuxAffinePolicy) >= 0;
            Require(!affineAuxiliary || semanticWorld, "Auxiliary affine helpers require the source semantic world policy");
            Require(!(legacyNativePolicy && semanticWorld), "Conflicting native source coordinate policies");
            Dictionary<string, string[]> targetRows = new Dictionary<string, string[]>(StringComparer.Ordinal);
            foreach (string line in witness)
            {
                if (Columns(line, "NATIVE_BASIS_POLICY") != null)
                    Require(nativePolicy, "Unrecognized native source coordinate policy");
                string[] row = Columns(line, "RIG_TARGET");
                if (row == null) continue;
                Require(nativePolicy && row.Length == 7 && !targetRows.ContainsKey(row[1]), "Native rig witness is malformed or duplicated");
                Require(row[2] == "NATIVE_AUTHORITY" || row[2] == "SOURCE_WORLD_AUX", "Unknown native rig witness classification");
                targetRows.Add(row[1], row);
            }
            if (!nativePolicy) return null;
            Require(targetRows.Count == actual.Count && targetRows.ContainsKey(rootName) && targetRows[rootName][2] == "NATIVE_AUTHORITY",
                "Native rig witness must cover every runtime transform and explicitly authorize its root");
            Dictionary<string, AuxAffinePlan> affinePlans = new Dictionary<string, AuxAffinePlan>(StringComparer.Ordinal);
            foreach (string line in witness)
            {
                if (Columns(line, "AUXILIARY_AFFINE_POLICY") != null) Require(affineAuxiliary, "Unknown auxiliary affine policy");
                string[] row = Columns(line, "AUX_AFFINE_HELPER");
                if (row == null) continue;
                Require(affineAuxiliary && row.Length == 6 && !affinePlans.ContainsKey(row[1]), "Malformed or duplicate auxiliary affine helper witness");
                affinePlans.Add(row[1], new AuxAffinePlan { Path = row[1], HelperPath = row[2], ChildLocal = ParseMatrix(row[3]),
                    HelperLocal = ParseMatrix(row[4]), Composite = ParseMatrix(row[5]) });
            }
            if (affineAuxiliary)
            {
                HashSet<string> expected = new HashSet<string>();
                foreach (string path in targetRows.Keys)
                {
                    string parent = path == rootName ? "" : path.Substring(0, path.LastIndexOf('/'));
                    if (parent.Length > 0 && targetRows[path][2] == "SOURCE_WORLD_AUX" && targetRows[parent][2] == "NATIVE_AUTHORITY") expected.Add(path);
                }
                Require(expected.SetEquals(affinePlans.Keys), "Auxiliary affine helpers must cover exactly the native-to-auxiliary boundaries");
                Require(physical.Count == actual.Count + affinePlans.Count, "Unexpected/missing physical affine helper transforms");
                foreach (AuxAffinePlan plan in affinePlans.Values)
                {
                    string childPath = AffinePhysicalPath(plan.Path, affinePlans);
                    string helperPath = childPath.Substring(0, childPath.LastIndexOf('/'));
                    string parent = plan.Path.Substring(0, plan.Path.LastIndexOf('/'));
                    Require(plan.HelperPath == helperPath && physical.ContainsKey(helperPath) && physical.ContainsKey(childPath) &&
                        physical[childPath] == actual[plan.Path], "Auxiliary affine helper physical/logical path changed");
                    Transform helper = physical[helperPath], child = actual[plan.Path];
                    Require((object)child.Parent == helper && (object)helper.Parent == actual[parent], "Auxiliary affine helper parent/child topology changed");
                    RequireTransformTrs(plan.ChildLocal, Math.Min(tolerance, 0.00001), childPath);
                    RequireTransformTrs(plan.HelperLocal, Math.Min(tolerance, 0.00001), helperPath);
                    Require(Delta(ActualLocal(child), plan.ChildLocal) <= tolerance && Delta(ActualLocal(helper), plan.HelperLocal) <= tolerance,
                        "Auxiliary affine serialized TRS factor changed");
                    Require(Delta(plan.ChildLocal * plan.HelperLocal, plan.Composite) <= Math.Min(tolerance, 0.00001) &&
                        Delta(plan.Composite, ParseMatrix(targetRows[plan.Path][6])) <= tolerance,
                        "Auxiliary affine factors no longer reconstruct the exact source local matrix");
                }
            }
            List<string> paths = new List<string>(targetRows.Keys);
            paths.Sort(StringComparer.Ordinal);
            Dictionary<string, Matrix> simulated = new Dictionary<string, Matrix>(StringComparer.Ordinal);
            foreach (string path in paths)
            {
                string[] row = targetRows[path];
                Require(actual.ContainsKey(path), "Native witnessed transform disappeared: " + path);
                Matrix sourceWorld = ParseMatrix(row[3]), targetWorld = ParseMatrix(row[4]), local = ParseMatrix(row[6]);
                if (!affinePlans.ContainsKey(path)) RequireTransformTrs(local, tolerance, path);
                string parent = path == rootName ? "" : path.Substring(0, path.LastIndexOf('/'));
                Require(parent == row[5], "Native witnessed parent path changed: " + path);
                Matrix gameWorld;
                if (row[2] == "NATIVE_AUTHORITY")
                {
                    if (semanticWorld)
                        Require((Vector3.TransformCoordinate(Vector3.Zero, sourceWorld) - Vector3.TransformCoordinate(Vector3.Zero, targetWorld)).Length() <= tolerance,
                            "Native semantic fresh source/authority bone origins differ: " + path);
                    gameWorld = targetWorld;
                }
                else
                {
                    Require(parent.Length > 0 && simulated.ContainsKey(parent), "Auxiliary reparent simulation has no authorized ancestor: " + path);
                    gameWorld = local * simulated[parent];
                    Require(Delta(sourceWorld, targetWorld) <= tolerance, "Unclassified/auxiliary source world was not preserved: " + path);
                }
                if (parent.Length > 0)
                    Require(simulated.ContainsKey(parent) && Delta(local * simulated[parent], targetWorld) <= tolerance,
                        "Native parent-local reconstruction differs from its authority: " + path);
                Require(Delta(Transform.WorldTransform(actual[path]), targetWorld) <= tolerance && Delta(gameWorld, targetWorld) <= tolerance,
                    "Native replacement/auxiliary-local simulation differs from target world: " + path);
                simulated.Add(path, gameWorld);
            }
            return simulated;
        }

        private static List<string> AuditSkin(AnimatorEditor editor, string rootName, string rendererName, string[] witness)
        {
            SkinnedMeshRenderer renderer = Renderer(editor, rendererName);
            NativeBindData nativeBind = ValidateNativeBindWitness(renderer, witness);
            UnityPlugin.Mesh mesh = renderer.m_Mesh.instance;
            Operations.vMesh vertices = new Operations.vMesh(renderer, true, false);
            Matrix hostWorld = Transform.WorldTransform(RendererTransform(renderer));
            bool affineAuxiliary = Array.IndexOf(witness, AuxAffinePolicy) >= 0;
            Dictionary<string, Transform> bones = RuntimeBones(editor, rootName, affineAuxiliary);
            Require(renderer.m_RootBone.instance == bones[rootName], "Renderer root bone is not the sole declared runtime root");
            Require(mesh.m_BindPose.Count == renderer.m_Bones.Count && mesh.m_BoneNameHashes.Count == renderer.m_Bones.Count, "Candidate palette/bindpose/hash lengths disagree");
            Vector3 boundsCenter = renderer.m_AABB.m_Center, boundsExtent = renderer.m_AABB.m_Extent;
            Require(Finite(boundsCenter.X) && Finite(boundsCenter.Y) && Finite(boundsCenter.Z) &&
                Finite(boundsExtent.X) && Finite(boundsExtent.Y) && Finite(boundsExtent.Z) &&
                boundsExtent.X >= 0 && boundsExtent.Y >= 0 && boundsExtent.Z >= 0, "Candidate renderer root-local bounds are invalid");
            Matrix hostToRoot = hostWorld * Inverse(Transform.WorldTransform(bones[rootName]));
            double tolerance = 0;
            foreach (string line in witness)
            {
                string[] row = Columns(line, "TOLERANCE");
                if (row != null) tolerance = Double.Parse(row[1], CultureInfo.InvariantCulture);
            }
            Require(tolerance > 0 && tolerance <= 0.001, "Candidate skin witness tolerance invalid");
            bool semanticWorld = Array.IndexOf(witness, "NATIVE_BASIS_POLICY\tNATIVE_AUTHORITY_SOURCE_SEMANTIC_WORLD_V004") >= 0;
            if (semanticWorld)
                Require(Array.IndexOf(witness, "GEOMETRY_WORLD_BASIS\tSOURCE_FBX_WORLD_NATIVE_SEMANTICS_V004") >= 0 &&
                    Array.IndexOf(witness, "FACE_POLICY\tSOURCE_ORDER_WITH_SOURCE_TO_HOST_DETERMINANT_V004") >= 0,
                    "Native semantic witness lacks its unmirrored geometry/face authority");
            Matrix sourceBasis = semanticWorld ? Matrix.Identity : MirrorX;
            Dictionary<string, Matrix> nativeSimulation = AuditNativeRigWitness(bones, rootName, witness, tolerance, RuntimeBones(editor, rootName));
            float worstWorld = 0, worstSkin = 0, worstBind = 0, worstRest = 0, worstBone = 0;
            float worstNativeSkin = 0;
            HashSet<long> witnessedVertices = new HashSet<long>();
            HashSet<int> witnessedBones = new HashSet<int>();
            HashSet<long> witnessedFaces = new HashSet<long>();
            foreach (string line in witness)
            {
                string[] row = Columns(line, "BONE");
                if (row != null)
                {
                    int index = Int32.Parse(row[1], CultureInfo.InvariantCulture);
                    Require(index >= 0 && index < renderer.m_Bones.Count && witnessedBones.Add(index), "Candidate witness bone index invalid/duplicate");
                    string path = row[2];
                    Require(bones.ContainsKey(path) && renderer.m_Bones[index].instance == bones[path], "Actual candidate palette does not match imported full path at " + index + ": " + path);
                    Matrix boneWorld = Transform.WorldTransform(bones[path]);
                    float boneDelta = Delta(boneWorld, ParseMatrix(row[3]));
                    float bindDelta = Delta(mesh.m_BindPose[index], nativeBind == null ? ParseMatrix(row[4]) : nativeBind.target[index]);
                    // Retain the original FBX/fitted-rest provenance checks. The
                    // explicit native encoding has separate per-vertex closure.
                    Matrix bindRow = Matrix.Transpose(nativeBind == null ? mesh.m_BindPose[index] : nativeBind.original[index]);
                    float restDelta = Delta(bindRow * boneWorld * Inverse(hostWorld), Matrix.Identity);
                    if (nativeSimulation != null)
                    {
                        Require(row.Length == 10, "Native skin witness must retain original FBX and pre-retarget bind matrices");
                        Matrix original = ParseMatrix(row[5]), omitted = ParseMatrix(row[6]);
                        Matrix oldBoneWorld = ParseMatrix(row[7]), oldBindRow = ParseMatrix(row[8]);
                        Require(Delta(original * sourceBasis * oldBoneWorld * sourceBasis * Inverse(omitted), Matrix.Identity) <= tolerance,
                            "Native skin witness original FBX closure is invalid: " + path);
                        Require(Delta(oldBindRow, hostWorld * sourceBasis * Inverse(omitted) * original * sourceBasis) <= tolerance,
                            "Native skin witness old bind does not derive from original FBX: " + path);
                        Require(Delta(bindRow, oldBindRow * oldBoneWorld * Inverse(nativeSimulation[path])) <= tolerance,
                            "Native skin bind was not obtained by the witnessed invertible basis change: " + path);
                    }
                    Require(boneDelta <= tolerance && bindDelta <= tolerance && restDelta <= tolerance,
                        "Candidate source/target skin matrix closure failed at bone " + path + " world=" + F(boneDelta) + " bind=" + F(bindDelta) + " rest=" + F(restDelta));
                    worstBone = Math.Max(worstBone, boneDelta);
                    worstBind = Math.Max(worstBind, bindDelta);
                    worstRest = Math.Max(worstRest, restDelta);
                }
                row = Columns(line, "FACE");
                if (row != null)
                {
                    Require(semanticWorld && row.Length == 5, "Unexpected/malformed source face witness");
                    int part = Int32.Parse(row[1], CultureInfo.InvariantCulture), face = Int32.Parse(row[2], CultureInfo.InvariantCulture);
                    Require(part >= 0 && part < vertices.submeshes.Count && face >= 0 && face < vertices.submeshes[part].faceList.Count &&
                        witnessedFaces.Add(VertexKey(part, face)), "Source face witness index invalid/duplicate");
                    int[] sourceFace = ParseFace(row[3]);
                    int[] expectedFace = SemanticFace(sourceFace, Inverse(hostWorld).Determinant() < 0f, vertices.submeshes[part].vertexList.Count);
                    Require(FaceText(expectedFace) == row[4], "Native semantic face witness differs from source winding/basis");
                    ushort[] actualFace = vertices.submeshes[part].faceList[face].index;
                    Require(actualFace.Length == 3 && actualFace[0] == expectedFace[0] && actualFace[1] == expectedFace[1] && actualFace[2] == expectedFace[2],
                        "Native semantic triangle winding changed after serialization");
                }
                row = Columns(line, "VERTEX");
                if (row == null) continue;
                int submesh = Int32.Parse(row[1], CultureInfo.InvariantCulture), vertex = Int32.Parse(row[2], CultureInfo.InvariantCulture);
                Require(submesh >= 0 && submesh < vertices.submeshes.Count && vertex >= 0 && vertex < vertices.submeshes[submesh].vertexList.Count,
                    "Candidate witness vertex index invalid");
                Require(witnessedVertices.Add(VertexKey(submesh, vertex)), "Candidate witness vertex is duplicated");
                Operations.vVertex actual = vertices.submeshes[submesh].vertexList[vertex];
                Vector3 expectedWorld = ParseVector(row[3]);
                if (semanticWorld)
                    Require(row.Length == 7 && (expectedWorld - ParseVector(row[6])).Length() <= tolerance,
                        "Native semantic vertex witness applied an extra source-world mirror");
                Vector3 actualWorld = Vector3.TransformCoordinate(actual.position, hostWorld);
                Vector3 rootPoint = Vector3.TransformCoordinate(actual.position, hostToRoot) - boundsCenter;
                Require(Math.Abs(rootPoint.X) <= boundsExtent.X + tolerance && Math.Abs(rootPoint.Y) <= boundsExtent.Y + tolerance &&
                    Math.Abs(rootPoint.Z) <= boundsExtent.Z + tolerance, "Candidate renderer bounds omit a transformed source vertex");
                Vector3 expectedStoredWorld = expectedWorld;
                if (nativeBind != null)
                    expectedStoredWorld = Vector3.TransformCoordinate(AuditNativeBindVertex(nativeBind, actual, submesh, vertex,
                        Vector3.TransformCoordinate(expectedWorld, Inverse(hostWorld))), hostWorld);
                float worldDelta = (actualWorld - expectedStoredWorld).Length();
                Require(worldDelta <= tolerance, "Candidate world vertex changed: " + submesh + "/" + vertex + " delta=" + F(worldDelta));
                string[] weightCells = row[4].Split(',');
                Require(weightCells.Length == 8 && actual.boneIndices != null && actual.weights != null, "Candidate skin witness is malformed");
                Vector3 skinnedWorld = Vector3.Zero;
                Vector3 nativeSkinnedWorld = Vector3.Zero;
                for (int influence = 0; influence < 4; influence++)
                {
                    int expectedIndex = Int32.Parse(weightCells[influence * 2], CultureInfo.InvariantCulture);
                    float expectedWeight = Single.Parse(weightCells[influence * 2 + 1], CultureInfo.InvariantCulture);
                    Require(actual.boneIndices[influence] == expectedIndex && actual.weights[influence] == expectedWeight,
                        "Candidate weights changed from their explicit source authority at " + submesh + "/" + vertex);
                    if (expectedWeight == 0f) continue;
                    Require(expectedIndex < renderer.m_Bones.Count, "Candidate positive weight index out of range");
                    Matrix skin = Matrix.Transpose(mesh.m_BindPose[expectedIndex]) * Transform.WorldTransform(renderer.m_Bones[expectedIndex].instance);
                    skinnedWorld += Vector3.TransformCoordinate(actual.position, skin) * expectedWeight;
                    if (nativeSimulation != null)
                    {
                        string bonePath = LogicalBonePath(Rooted(renderer.m_Bones[expectedIndex].instance.GetTransformPath(), rootName), affineAuxiliary);
                        Matrix nativeSkin = Matrix.Transpose(mesh.m_BindPose[expectedIndex]) * nativeSimulation[bonePath];
                        nativeSkinnedWorld += Vector3.TransformCoordinate(actual.position, nativeSkin) * expectedWeight;
                    }
                }
                float skinDelta = (skinnedWorld - expectedWorld).Length();
                Require(skinDelta <= tolerance, "Candidate actual rest-skinned vertex differs from source world geometry at " + submesh + "/" + vertex + " delta=" + F(skinDelta));
                if (nativeSimulation != null)
                {
                    float nativeDelta = (nativeSkinnedWorld - expectedWorld).Length();
                    Require(nativeDelta <= tolerance, "Native bone replacement/auxiliary-local simulation moved source geometry: " + submesh + "/" + vertex);
                    worstNativeSkin = Math.Max(worstNativeSkin, nativeDelta);
                }
                Require(Finite(actual.normal.X) && Finite(actual.normal.Y) && Finite(actual.normal.Z) &&
                        Finite(actual.tangent.X) && Finite(actual.tangent.Y) && Finite(actual.tangent.Z) && Finite(actual.tangent.W), "Candidate directions are nonfinite");
                worstWorld = Math.Max(worstWorld, worldDelta);
                worstSkin = Math.Max(worstSkin, skinDelta);
            }
            int vertexCount = 0;
            foreach (Operations.vSubmesh part in vertices.submeshes) vertexCount += part.vertexList.Count;
            int faceCount = 0;
            foreach (Operations.vSubmesh part in vertices.submeshes) faceCount += part.faceList.Count;
            Require(!semanticWorld || witnessedFaces.Count == faceCount, "Native semantic witness does not cover every triangle");
            Require(witnessedVertices.Count == vertexCount && witnessedBones.Count == renderer.m_Bones.Count, "Candidate witness does not cover every vertex and bone");
            return new List<string> {
                "#renderer\t" + rendererName, "#vertexCount\t" + vertexCount, "#boneCount\t" + renderer.m_Bones.Count,
                "#nativeBindEncoding\t" + (nativeBind == null ? "none" : "P0_NATIVE_BIND_REFERENCE_PRESERVING_V001"),
                "#worldVertexMaxDelta\t" + F(worstWorld), "#restSkinnedWorldVertexMaxDelta\t" + F(worstSkin),
                "#boneWorldMatrixMaxDelta\t" + F(worstBone), "#bindposeMaxDelta\t" + F(worstBind), "#restMatrixClosureMaxDelta\t" + F(worstRest),
                "#nativeReplacementSimulatedBoneCount\t" + (nativeSimulation == null ? 0 : nativeSimulation.Count),
                "#nativeReplacementRestVertexMaxDelta\t" + F(worstNativeSkin),
                "#sourceSemanticFaceCount\t" + witnessedFaces.Count,
                "#nativeAuxiliaryAffineHelperCount\t" + (affineAuxiliary ? RuntimeBones(editor, rootName).Count - bones.Count : 0),
                "#rendererWorldMatrixRowMajor\t" + MatrixText(hostWorld), "#weightsNormalized\tfalse", "#extraScaleApplied\tfalse"
            };
        }

        [Plugin]
        public static void FinalizeCandidateRendererSkinV002(AnimatorEditor editor, IImported imported, int meshIndex,
            string rendererName, string rigRootName, string weightPolicy, IImported normalImported, int normalMeshIndex,
            string halfVertexMapTsv, double tolerance, string reportTsv)
        {
            FinalizeCandidateRendererSkin(editor, imported, meshIndex, rendererName, rigRootName, weightPolicy,
                normalImported, normalMeshIndex, halfVertexMapTsv, null, tolerance, reportTsv, false, false);
        }

        [Plugin]
        public static void FinalizeCandidateRendererNativeSkinV003(AnimatorEditor editor, IImported imported, int meshIndex,
            string rendererName, string rigRootName, string weightPolicy, IImported normalImported, int normalMeshIndex,
            string halfVertexMapTsv, string nativeRigAuthorityTsv, double tolerance, string reportTsv)
        {
            Require(!String.IsNullOrWhiteSpace(nativeRigAuthorityTsv), "Native skin entry requires explicit native rig authority");
            FinalizeCandidateRendererSkin(editor, imported, meshIndex, rendererName, rigRootName, weightPolicy,
                normalImported, normalMeshIndex, halfVertexMapTsv, nativeRigAuthorityTsv, tolerance, reportTsv, false, false);
        }

        [Plugin]
        public static void FinalizeCandidateRendererNativeSemanticSkinV004(AnimatorEditor editor, IImported imported, int meshIndex,
            string rendererName, string rigRootName, string weightPolicy, IImported normalImported, int normalMeshIndex,
            string halfVertexMapTsv, string nativeRigAuthorityTsv, double tolerance, string reportTsv)
        {
            Require(!String.IsNullOrWhiteSpace(nativeRigAuthorityTsv), "Native semantic skin entry requires explicit native rig authority");
            FinalizeCandidateRendererSkin(editor, imported, meshIndex, rendererName, rigRootName, weightPolicy,
                normalImported, normalMeshIndex, halfVertexMapTsv, nativeRigAuthorityTsv, tolerance, reportTsv, true, false);
        }

        [Plugin]
        public static void FinalizeCandidateRendererNativeAffineSkinV005(AnimatorEditor editor, IImported imported, int meshIndex,
            string rendererName, string rigRootName, string weightPolicy, IImported normalImported, int normalMeshIndex,
            string halfVertexMapTsv, string nativeRigAuthorityTsv, double tolerance, string reportTsv)
        {
            Require(!String.IsNullOrWhiteSpace(nativeRigAuthorityTsv), "Native affine skin entry requires explicit native rig authority");
            FinalizeCandidateRendererSkin(editor, imported, meshIndex, rendererName, rigRootName, weightPolicy,
                normalImported, normalMeshIndex, halfVertexMapTsv, nativeRigAuthorityTsv, tolerance, reportTsv, true, true);
        }

        [Plugin]
        public static void CreateCandidateStateRendererHostV006(AnimatorEditor editor, string sourcePath, string newName)
        {
            Require(!String.IsNullOrWhiteSpace(newName) && newName.IndexOf('/') < 0, "Invalid partition host name");
            int id = editor.GetFrameIdByPath(sourcePath);
            Require(id >= 0, "Partition host template missing");
            Transform source = editor.Frames[id];
            Transform parent = source.Parent as Transform;
            Require(parent != null, "Partition host needs an existing state parent");
            foreach (Transform child in parent) Require(child.m_GameObject.instance.m_Name != newName, "Partition host collision");
            Matrix world = Transform.WorldTransform(source);
            Matrix local = world * Inverse(Transform.WorldTransform(parent));
            ImportedFrame frame = new ImportedFrame { Name = newName, Matrix = MirrorX * local * MirrorX };
            frame.InitChildren(0);
            editor.AddFrame(frame, editor.Frames.IndexOf(parent));
            int added = editor.GetFrameIdByPath(sourcePath.Substring(0, sourcePath.LastIndexOf('/') + 1) + newName);
            Require(added >= 0 && Delta(Transform.WorldTransform(editor.Frames[added]), world) < 0.00001f, "Partition host changed template world space");
        }

        [Plugin]
        public static void FinalizeCandidateRendererPartitionSkinV006(AnimatorEditor editor, IImported imported, int meshIndex,
            string rendererName, string rigRootName, string weightPolicy, IImported normalImported, int normalMeshIndex,
            string halfVertexMapTsv, string nativeRigAuthorityTsv, IImported runtimeRigImported, bool affineAuxiliary, double tolerance, string reportTsv)
        {
            Require(runtimeRigImported != null && !String.IsNullOrWhiteSpace(nativeRigAuthorityTsv), "Partition requires one explicit normal native rig");
            Require(weightPolicy == "SOURCE_NORMAL" || weightPolicy == "EXPLICIT_INDEPENDENT_HALF", "Partition V1 supports source-authored weights only");
            FinalizeCandidateRendererSkin(editor, imported, meshIndex, rendererName, rigRootName, weightPolicy,
                normalImported, normalMeshIndex, halfVertexMapTsv, nativeRigAuthorityTsv, tolerance, reportTsv, true, affineAuxiliary, runtimeRigImported);
        }

        private static void FinalizeCandidateRendererSkin(AnimatorEditor editor, IImported imported, int meshIndex,
            string rendererName, string rigRootName, string weightPolicy, IImported normalImported, int normalMeshIndex,
            string halfVertexMapTsv, string nativeRigAuthorityTsv, double tolerance, string reportTsv, bool semanticWorld, bool affineAuxiliary, IImported runtimeRigImported = null)
        {
            Require(tolerance > 0 && tolerance <= 0.001, "Candidate skin tolerance must be in (0,0.001]");
            Require(weightPolicy == "SOURCE_NORMAL" || weightPolicy == "REUSE_NORMAL_VERTEX_MAP" || weightPolicy == "EXPLICIT_INDEPENDENT_HALF",
                "Candidate skin requires an explicit SOURCE_NORMAL, REUSE_NORMAL_VERTEX_MAP, or EXPLICIT_INDEPENDENT_HALF policy");
            ImportedMesh sourceMesh = imported.MeshList[meshIndex];
            bool reuse = weightPolicy == "REUSE_NORMAL_VERTEX_MAP";
            IImported bindImported = reuse ? normalImported : imported;
            ImportedMesh bindMesh = reuse ? normalImported.MeshList[normalMeshIndex] : sourceMesh;
            Require(bindMesh.BoneList.Count > 0 && bindMesh.BoneList.Count < 256, "Candidate actual imported palette is empty or exceeds four-influence byte indices");
            Dictionary<long, int[]> vertexMap = reuse ? ReadVertexMap(halfVertexMapTsv, sourceMesh, bindMesh) : null;
            if (reuse) RequireDuplicateWeightsAgree(bindMesh);
            Dictionary<string, Matrix> sourceWorlds, bindWorlds;
            Dictionary<string, ImportedFrame> sourceFrames = ImportedFrames(imported, out sourceWorlds);
            Dictionary<string, ImportedFrame> bindFrames = ImportedFrames(bindImported, out bindWorlds);
            Dictionary<string, Matrix> native = nativeRigAuthorityTsv == null ? null : ReadNativeRigAuthority(nativeRigAuthorityTsv, rigRootName);
            // One runtime rig is owned by normal, even when an independently
            // authored half mesh exports only its smaller positive-bone closure.
            // Keep half bindposes and weights; prove each referenced source bone
            // has the same complete-path rest in the normal rig before rebinding.
            Dictionary<string, Matrix> runtimeSourceWorlds = bindWorlds;
            Dictionary<string, ImportedFrame> runtimeSourceFrames = bindFrames;
            if (native != null && (weightPolicy == "EXPLICIT_INDEPENDENT_HALF" || runtimeRigImported != null))
            {
                Require(normalImported != null, "Independent half requires the normal runtime rig");
                runtimeSourceFrames = ImportedFrames(runtimeRigImported ?? normalImported, out runtimeSourceWorlds);
                foreach (ImportedBone bone in bindMesh.BoneList)
                {
                    string path = Rooted(bone.Name, rigRootName);
                    Matrix halfRest = bindWorlds[FindImportedFrame(bindFrames, path)];
                    Matrix normalRest = runtimeSourceWorlds[FindImportedFrame(runtimeSourceFrames, path)];
                    Require(Delta(halfRest, normalRest) <= tolerance,
                        "Independent half referenced rest differs from normal: " + path);
                }
            }
            Dictionary<string, Matrix> nativeTargets = native == null ? null : NativeTargetWorlds(runtimeSourceFrames, runtimeSourceWorlds, rigRootName, native, semanticWorld, tolerance);
            RequireBakedMeshProfile(sourceFrames, sourceMesh);
            RequireBakedMeshProfile(bindFrames, bindMesh);
            Matrix sourceMeshWorld = Matrix.Identity; // imported positions are already FBX world
            SkinnedMeshRenderer renderer = Renderer(editor, rendererName);
            Matrix hostWorld = Transform.WorldTransform(RendererTransform(renderer));
            Matrix sourceBasis = semanticWorld ? Matrix.Identity : MirrorX;
            Matrix importedToHost = sourceMeshWorld * sourceBasis * Inverse(hostWorld);
            Matrix directionTransform = Matrix.Transpose(Inverse(importedToHost));
            Dictionary<string, Transform> targetBones = RuntimeBones(editor, rigRootName, affineAuxiliary);
            UnityPlugin.Mesh mesh = renderer.m_Mesh.instance;
            Operations.vMesh geometry = new Operations.vMesh(renderer, true, false);
            Require(geometry.submeshes.Count == sourceMesh.SubmeshList.Count, "Replaced candidate submesh count differs from actual imported mesh");
            List<PPtr<Transform>> palette = new List<PPtr<Transform>>();
            List<Matrix> bindposes = new List<Matrix>();
            List<uint> hashes = new List<uint>();
            List<string> rows = new List<string> { "CANDIDATE_SKIN_SOURCE_WITNESS_V002", "TOLERANCE\t" + D(tolerance),
                "WEIGHT_POLICY\t" + weightPolicy, "SOURCE_MESH_WORLD\t" + MatrixText(sourceMeshWorld), "IMPORTED_GEOMETRY_BASIS\tSB3_BAKED_FBX_WORLD",
                "NORMAL_POLICY\tGEOMETRY_STAGE_MAY_RECALCULATE", "ROOT\t" + rigRootName, "RENDERER\t" + rendererName };
            if (native != null)
            {
                rows.Add("NATIVE_RIG_AUTHORITY_TSV\t" + Path.GetFullPath(nativeRigAuthorityTsv));
                rows.AddRange(NativeRigWitness(editor, runtimeSourceFrames, runtimeSourceWorlds, rigRootName, native, nativeTargets, tolerance, semanticWorld, affineAuxiliary));
            }
            if (semanticWorld)
            {
                rows.Add("GEOMETRY_WORLD_BASIS\tSOURCE_FBX_WORLD_NATIVE_SEMANTICS_V004");
                rows.Add("FACE_POLICY\tSOURCE_ORDER_WITH_SOURCE_TO_HOST_DETERMINANT_V004");
            }
            float sourceClosureWorst = 0, changedBasisWorst = 0;
            for (int index = 0; index < bindMesh.BoneList.Count; index++)
            {
                ImportedBone original = bindMesh.BoneList[index];
                string path = Rooted(original.Name, rigRootName);
                Require(targetBones.ContainsKey(path), "Imported full bone path is missing in runtime rig: " + path);
                Transform target = targetBones[path];
                Matrix sourceBoneWorld = bindWorlds[FindImportedFrame(bindFrames, original.Name)];
                Matrix omittedAncestor = ImportedBoneOmittedAncestor(bindFrames, bindWorlds, original.Name);
                float originalClosure = Delta(original.Matrix * sourceBoneWorld * Inverse(omittedAncestor), Matrix.Identity);
                Require(originalClosure <= tolerance, "Original FBX bindpose/rest/mesh world closure failed: " + path + " delta=" + F(originalClosure));
                Matrix actualBoneWorld = Transform.WorldTransform(target);
                Matrix oldBoneWorld = sourceBasis * sourceBoneWorld * sourceBasis;
                Matrix expectedBoneWorld = nativeTargets == null ? oldBoneWorld : nativeTargets[path];
                float rigDelta = Delta(actualBoneWorld, expectedBoneWorld);
                Require(rigDelta <= tolerance, "Runtime rig differs from its explicit source/native world authority: " + path + " delta=" + F(rigDelta));
                // Apply an invertible coordinate-basis change to the original
                // authored bindpose; never replace a bad source bindpose with a
                // recomputed matrix merely to make the audit pass.
                Matrix oldBindRow = hostWorld * sourceBasis * Inverse(omittedAncestor) * original.Matrix * sourceBasis;
                // Keep the proven old skin product while changing only the bone
                // basis. The source closure above must pass before this step.
                Matrix bindRow = nativeTargets == null ? oldBindRow : oldBindRow * oldBoneWorld * Inverse(actualBoneWorld);
                Matrix derived = hostWorld * Inverse(actualBoneWorld);
                float basisDelta = Delta(bindRow, derived);
                Require(basisDelta <= tolerance, "Transformed source bindpose does not close on renderer host/runtime bone: " + path + " delta=" + F(basisDelta));
                Matrix stored = Matrix.Transpose(bindRow);
                palette.Add(new PPtr<Transform>(target));
                bindposes.Add(stored);
                hashes.Add(editor.Parser.m_Avatar.instance.BoneHash(target.GetTransformPath()));
                string boneRow = "BONE\t" + index + "\t" + path + "\t" + MatrixText(actualBoneWorld) + "\t" + MatrixText(stored) + "\t" + MatrixText(original.Matrix) + "\t" + MatrixText(omittedAncestor);
                if (nativeTargets != null) boneRow += "\t" + MatrixText(oldBoneWorld) + "\t" + MatrixText(oldBindRow) + "\t" + (native.ContainsKey(path) ? "NATIVE_AUTHORITY" : "SOURCE_WORLD_AUX");
                rows.Add(boneRow);
                sourceClosureWorst = Math.Max(sourceClosureWorst, originalClosure);
                changedBasisWorst = Math.Max(changedBasisWorst, basisDelta);
            }
            for (int submesh = 0; submesh < sourceMesh.SubmeshList.Count; submesh++)
            {
                ImportedSubmesh original = sourceMesh.SubmeshList[submesh];
                Operations.vSubmesh target = geometry.submeshes[submesh];
                Require(target.vertexList.Count == original.VertexList.Count, "Candidate imported/replaced vertex order/count differs in submesh " + submesh);
                for (int vertex = 0; vertex < original.VertexList.Count; vertex++)
                {
                    ImportedVertex source = original.VertexList[vertex];
                    ImportedVertex weightSource = source;
                    if (reuse)
                    {
                        int[] mapped = vertexMap[VertexKey(submesh, vertex)];
                        weightSource = bindMesh.SubmeshList[mapped[0]].VertexList[mapped[1]];
                    }
                    string weights = WeightText(weightSource, bindMesh.BoneList.Count);
                    Operations.vVertex value = target.vertexList[vertex];
                    value.position = Vector3.TransformCoordinate(source.Position, importedToHost);
                    value.normal = UnitOrZero(Vector3.TransformNormal(source.Normal, directionTransform));
                    Vector3 tangent = Vector3.TransformNormal(new Vector3(source.Tangent.X, source.Tangent.Y, source.Tangent.Z), importedToHost);
                    tangent -= value.normal * Vector3.Dot(value.normal, tangent);
                    tangent = UnitOrZero(tangent);
                    value.tangent = new Vector4(tangent, source.Tangent.W * (importedToHost.Determinant() < 0 ? -1f : 1f));
                    value.boneIndices = new int[4];
                    value.weights = (float[])weightSource.Weights.Clone();
                    for (int i = 0; i < 4; i++) value.boneIndices[i] = value.weights[i] == 0 ? 0 : weightSource.BoneIndices[i];
                    Vector3 expectedWorld = Vector3.TransformCoordinate(source.Position, sourceMeshWorld * sourceBasis);
                    string vertexRow = "VERTEX\t" + submesh + "\t" + vertex + "\t" + VectorText(expectedWorld) + "\t" + weights + "\t" + TangentText(value.tangent);
                    if (semanticWorld) vertexRow += "\t" + VectorText(source.Position);
                    rows.Add(vertexRow);
                }
                if (semanticWorld)
                {
                    // ReplaceMeshRenderer writes mirrored positions and swaps
                    // imported triangle corners 1/2. V004 overwrites positions
                    // without that mirror, so derive winding from ImportedFace
                    // as well instead of retaining the stale reflected faces.
                    Require(target.faceList.Count == original.FaceList.Count, "Native semantic source/target triangle count differs");
                    for (int face = 0; face < original.FaceList.Count; face++)
                    {
                        int[] sourceFace = original.FaceList[face].VertexIndices;
                        int[] finalFace = SemanticFace(sourceFace, importedToHost.Determinant() < 0f, target.vertexList.Count);
                        target.faceList[face].index = new ushort[] { (ushort)finalFace[0], (ushort)finalFace[1], (ushort)finalFace[2] };
                        rows.Add("FACE\t" + submesh + "\t" + face + "\t" + FaceText(sourceFace) + "\t" + FaceText(finalFace));
                    }
                }
            }
            renderer.m_Bones = palette;
            renderer.m_RootBone = new PPtr<Transform>(targetBones[rigRootName]);
            mesh.m_BindPose = bindposes;
            mesh.m_BoneNameHashes = hashes;
            mesh.m_RootBoneNameHash = editor.Parser.m_Avatar.instance.BoneHash(targetBones[rigRootName].GetTransformPath());
            geometry.Flush();
            SetCandidateRendererBounds(renderer, geometry, hostWorld);
            editor.Changed = true;
            rows.Add("#sourceOriginalBindposeClosureMaxDelta\t" + F(sourceClosureWorst));
            rows.Add("#sourceBindposeBasisChangeMaxDelta\t" + F(changedBasisWorst));
            rows.AddRange(AuditSkin(editor, rigRootName, rendererName, rows.ToArray()));
            rows.Add("#status\tPASS_CANDIDATE_RENDERER_SKIN_WORLD_CLOSURE_V002");
            WriteReport(reportTsv, rows);
        }

        private static AnimatorEditor OpenByRoot(UnityParser parser, string rootName)
        {
            Unity3dEditor editor = new Unity3dEditor(parser);
            for (int index = 0; index < parser.Cabinet.Components.Count; index++)
            {
                Component component = parser.Cabinet.Components[index];
                if (component.classID1 != UnityClassID.GameObject) continue;
                NotLoaded placeholder = component as NotLoaded;
                if (placeholder != null) component = placeholder.replacement ?? placeholder.file.LoadComponent(placeholder.pathID);
                GameObject gameObject = component as GameObject;
                if (gameObject != null && gameObject.m_Name == rootName)
                    return new AnimatorEditor(editor.OpenVirtualAnimator(index));
            }
            throw new InvalidDataException("Fresh candidate root not found: " + rootName);
        }

        [Plugin]
        public static void AuditCandidateRendererSkinV002(UnityParser parser, string rootName, string rendererName,
            string expectedReportTsv, string reportTsv)
        {
            string[] witness = File.ReadAllLines(expectedReportTsv, Encoding.UTF8);
            Require(Array.IndexOf(witness, "#status\tPASS_CANDIDATE_RENDERER_SKIN_WORLD_CLOSURE_V002") >= 0,
                "Fresh candidate skin audit requires successful source-derived witness");
            string rigRoot = null;
            foreach (string line in witness)
            {
                string[] row = Columns(line, "ROOT");
                if (row != null) rigRoot = row[1];
                row = Columns(line, "RENDERER");
                if (row != null) Require(row[1] == rendererName, "Fresh candidate witness belongs to another renderer");
            }
            Require(rigRoot != null, "Fresh candidate witness lacks runtime root");
            List<string> rows = AuditSkin(OpenByRoot(parser, rootName), rigRoot, rendererName, witness);
            rows.Add("#expectedSourceWitness\t" + Path.GetFullPath(expectedReportTsv));
            rows.Add("#status\tPASS_CANDIDATE_RENDERER_SKIN_FRESH_CLOSURE_V002");
            WriteReport(reportTsv, rows);
        }
    }
}
