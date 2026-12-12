using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using SB3Utility;
using SlimDX;
using UnityPlugin;

namespace KKCharaAccessorySkinClosureV029
{
    public static class Plugins
    {
        private static void Require(bool value, string message)
        { if (!value) throw new InvalidDataException(message); }

        [Plugin]
        public static void AddAccessoryRigPreserveAncestryV029(AnimatorEditor editor,
            IImported imported, string rootName, string destinationParentPath, string reportTsv)
        {
            Require(destinationParentPath == "N_move", "Local accessory rig must be imported below N_move");
            int parentId = editor.GetFrameIdByPath(destinationParentPath);
            Require(parentId >= 0, "Missing accessory destination: " + destinationParentPath);
            // Reuse the qualified full-FBX-world importer. It resolves the named
            // root uniquely, folds omitted ancestors into its local matrix,
            // rejects shear and audits every descendant's original world basis.
            // Source FBX, mesh payload, weights and bindposes remain unchanged.
            KKCharaCandidateSkinV002.Plugins.AddCandidateRigPreserveWorldV002(
                editor, imported, rootName, parentId, 0.00001, reportTsv);
            editor.InitLists();
        }

        [Plugin]
        public static void AuditAccessoryRestSkinClosureV029(AnimatorEditor editor,
            string rendererName, string reportTsv)
        {
            SkinnedMeshRenderer renderer = null;
            foreach (Renderer value in editor.Meshes)
                if (value.m_GameObject.instance != null && value.m_GameObject.instance.m_Name == rendererName)
                {
                    Require(renderer == null, "Ambiguous accessory renderer: " + rendererName);
                    renderer = value as SkinnedMeshRenderer;
                    Require(renderer != null, "Accessory renderer is not skinned: " + rendererName);
                }
            Require(renderer != null && renderer.m_Mesh.instance != null, "Missing accessory renderer/mesh: " + rendererName);
            UnityPlugin.Mesh mesh = renderer.m_Mesh.instance;
            Transform host = renderer.m_GameObject.instance.FindLinkedComponent(UnityClassID.Transform);
            Require(host != null, "Accessory renderer host missing");
            Require(renderer.m_Bones.Count > 0 && mesh.m_BindPose.Count == renderer.m_Bones.Count,
                "Accessory palette/bindpose count mismatch: " + rendererName);
            Matrix hostWorld = Transform.WorldTransform(host);
            Require(Math.Abs(hostWorld.Determinant()) > 1e-12, "Singular accessory renderer world matrix");
            Matrix hostInverse = Matrix.Invert(hostWorld);
            double worst = 0;
            List<string> rows = new List<string> { "boneIndex\tpath\trestSkinIdentityMaxDelta" };
            for (int i = 0; i < renderer.m_Bones.Count; i++)
            {
                Transform bone = renderer.m_Bones[i].instance;
                Require(bone != null, "Accessory bone PPtr is null: " + rendererName + " index=" + i);
                // SB3 stores Unity bindposes transposed to SlimDX's row-vector ABI.
                Matrix skin = Matrix.Transpose(mesh.m_BindPose[i]) * Transform.WorldTransform(bone) * hostInverse;
                double delta = 0;
                for (int r = 0; r < 4; r++) for (int c = 0; c < 4; c++)
                {
                    Require(!Single.IsNaN(skin[r,c]) && !Single.IsInfinity(skin[r,c]), "Nonfinite accessory skin matrix");
                    delta = Math.Max(delta, Math.Abs(skin[r,c] - (r == c ? 1 : 0)));
                }
                Require(delta <= 0.00001, "ACCESSORY_REST_SKIN_NOT_IDENTITY: " + rendererName +
                    " bone=" + bone.GetTransformPath() + " delta=" + delta.ToString("R", CultureInfo.InvariantCulture) +
                    "; check complete FBX ancestor basis, not a card rotation compensation");
                worst = Math.Max(worst, delta);
                rows.Add(i + "\t" + bone.GetTransformPath() + "\t" + delta.ToString("R", CultureInfo.InvariantCulture));
            }
            rows.Add("#maximumDelta\t" + worst.ToString("R", CultureInfo.InvariantCulture));
            rows.Add("#status\tPASS_ACCESSORY_REST_SKIN_CLOSURE_V029");
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(reportTsv)));
            File.WriteAllLines(reportTsv, rows.ToArray(), new UTF8Encoding(false));
        }
    }
}
