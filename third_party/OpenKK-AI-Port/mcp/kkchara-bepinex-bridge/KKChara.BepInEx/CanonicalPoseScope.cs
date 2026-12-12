using System;
using System.Collections.Generic;
using UnityEngine;

namespace KKChara.BepInEx
{
    /// <summary>
    /// Temporarily restores animation-joint rotations and then straightens both arms into a T-pose.
    /// Shape helper transforms (cf_s_*) and ABMX scale/position changes are deliberately left alone.
    /// </summary>
    internal sealed class CanonicalPoseScope : IDisposable
    {
        private readonly Transform[] _joints;
        private readonly Quaternion[] _originalRotations;
        private bool _disposed;

        private CanonicalPoseScope(
            string rendererName,
            Transform[] joints,
            Quaternion[] originalRotations,
            int bindPoseJointCount,
            int armCorrectionCount)
        {
            RendererName = rendererName;
            _joints = joints;
            _originalRotations = originalRotations;
            BindPoseJointCount = bindPoseJointCount;
            ArmCorrectionCount = armCorrectionCount;
        }

        public string RendererName { get; private set; }

        public int JointCount
        {
            get { return _joints.Length; }
        }

        public int ArmCorrectionCount { get; private set; }

        public int BindPoseJointCount { get; private set; }

        public static CanonicalPoseScope Apply(ChaControl character, string rendererName)
        {
            if (character == null)
                throw new ArgumentNullException("character");

            var renderer = MeshCapture.FindRenderer(character, rendererName);
            var bones = renderer.bones;
            var bindposes = renderer.sharedMesh.bindposes;
            if (bones == null || bindposes == null || bones.Length == 0 || bones.Length != bindposes.Length)
                throw new InvalidOperationException(
                    "Renderer bone and bindpose counts differ for canonical-pose capture: " + rendererName);

            var indices = new Dictionary<Transform, int>();
            for (var index = 0; index < bones.Length; index++)
            {
                if (bones[index] != null && !indices.ContainsKey(bones[index]))
                    indices.Add(bones[index], index);
            }

            var allTransforms = character.GetComponentsInChildren<Transform>(true);
            var joints = new List<Transform>();
            var originalRotations = new List<Quaternion>();
            for (var index = 0; index < allTransforms.Length; index++)
            {
                var transform = allTransforms[index];
                if (transform == null || !transform.name.StartsWith("cf_j_", StringComparison.Ordinal))
                    continue;
                joints.Add(transform);
                originalRotations.Add(transform.localRotation);
            }
            if (joints.Count == 0)
                throw new InvalidOperationException("No cf_j_* animation joints were found on the character.");

            var bindPoseJoints = new List<Transform>();
            var desiredRotations = new List<Quaternion>();
            var rendererWorld = renderer.transform.localToWorldMatrix;

            for (var index = 0; index < bones.Length; index++)
            {
                var bone = bones[index];
                if (bone == null || !bone.name.StartsWith("cf_j_", StringComparison.Ordinal))
                    continue;

                var desiredWorld = rendererWorld * bindposes[index].inverse;
                Matrix4x4 desiredLocal;
                int parentIndex;
                if (bone.parent != null && indices.TryGetValue(bone.parent, out parentIndex))
                {
                    var desiredParentWorld = rendererWorld * bindposes[parentIndex].inverse;
                    desiredLocal = desiredParentWorld.inverse * desiredWorld;
                }
                else if (bone.parent != null)
                {
                    desiredLocal = bone.parent.worldToLocalMatrix * desiredWorld;
                }
                else
                {
                    desiredLocal = desiredWorld;
                }

                bindPoseJoints.Add(bone);
                desiredRotations.Add(ExtractRotation(desiredLocal));
            }

            if (bindPoseJoints.Count == 0)
                throw new InvalidOperationException(
                    "No cf_j_* animation joints were found on renderer " + rendererName + ".");

            var scope = new CanonicalPoseScope(
                renderer.name,
                joints.ToArray(),
                originalRotations.ToArray(),
                bindPoseJoints.Count,
                0);
            try
            {
                for (var index = 0; index < bindPoseJoints.Count; index++)
                    bindPoseJoints[index].localRotation = desiredRotations[index];
                scope.ArmCorrectionCount = StraightenArms(character, allTransforms);
                return scope;
            }
            catch
            {
                scope.Dispose();
                throw;
            }
        }

        private static int StraightenArms(ChaControl character, Transform[] bones)
        {
            var corrections = 0;
            corrections += StraightenArm(
                character,
                FindBone(bones, "cf_j_arm00_L"),
                FindBone(bones, "cf_j_forearm01_L"),
                FindBone(bones, "cf_j_hand_L"),
                Vector3.left);
            corrections += StraightenArm(
                character,
                FindBone(bones, "cf_j_arm00_R"),
                FindBone(bones, "cf_j_forearm01_R"),
                FindBone(bones, "cf_j_hand_R"),
                Vector3.right);
            if (corrections != 4)
                throw new InvalidOperationException(
                    "T-pose capture requires both upper-arm and forearm joint chains.");
            return corrections;
        }

        private static int StraightenArm(
            ChaControl character,
            Transform upperArm,
            Transform forearm,
            Transform hand,
            Vector3 rootDirection)
        {
            if (upperArm == null || forearm == null || hand == null)
                return 0;

            var desiredDirection = character.transform.TransformDirection(rootDirection).normalized;
            var upperDirection = forearm.position - upperArm.position;
            if (upperDirection.sqrMagnitude < 0.00000001f)
                throw new InvalidOperationException("The upper-arm joint chain has zero length.");
            upperArm.rotation = Quaternion.FromToRotation(upperDirection.normalized, desiredDirection)
                * upperArm.rotation;

            var forearmDirection = hand.position - forearm.position;
            if (forearmDirection.sqrMagnitude < 0.00000001f)
                throw new InvalidOperationException("The forearm joint chain has zero length.");
            forearm.rotation = Quaternion.FromToRotation(forearmDirection.normalized, desiredDirection)
                * forearm.rotation;
            return 2;
        }

        private static Transform FindBone(Transform[] bones, string name)
        {
            for (var index = 0; index < bones.Length; index++)
            {
                if (bones[index] != null && bones[index].name == name)
                    return bones[index];
            }
            return null;
        }

        public void Dispose()
        {
            if (_disposed)
                return;

            for (var index = 0; index < _joints.Length; index++)
            {
                if (_joints[index] != null)
                    _joints[index].localRotation = _originalRotations[index];
            }
            _disposed = true;
        }

        private static Quaternion ExtractRotation(Matrix4x4 matrix)
        {
            var forward = new Vector3(matrix.m02, matrix.m12, matrix.m22);
            var up = new Vector3(matrix.m01, matrix.m11, matrix.m21);
            if (forward.sqrMagnitude < 0.00000001f || up.sqrMagnitude < 0.00000001f)
                throw new InvalidOperationException("A bind-pose matrix contains a degenerate rotation basis.");

            forward.Normalize();
            up -= Vector3.Dot(up, forward) * forward;
            if (up.sqrMagnitude < 0.00000001f)
                throw new InvalidOperationException("A bind-pose matrix contains parallel rotation axes.");
            up.Normalize();
            return Quaternion.LookRotation(forward, up);
        }
    }
}
