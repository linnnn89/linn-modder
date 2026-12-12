using System;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using UnityEngine;

namespace KKChara.BepInEx
{
    [Serializable] public sealed class MakerDynamicValues
    {
        public float damping, elasticity, stiffness, inertia, radius, weight;
        public int freezeAxis;
    }
    [Serializable] public sealed class MakerDynamicChange { public string name; public float value; }
    [Serializable] public sealed class MakerDynamicEdit
    {
        public int componentInstanceId;
        public string componentPath;
        public MakerDynamicChange[] changes;
    }
    [Serializable] public sealed class MakerDynamicPatch
    {
        public string schema;
        public MakerDynamicEdit[] edits;
    }
    [Serializable] public sealed class MakerDynamicCurve
    {
        public string name;
        public int preWrapMode, postWrapMode;
        // time, value, in tangent, out tangent. Null retains a null source curve.
        public float[][] keys;
    }
    [Serializable] public sealed class MakerDynamicCollider
    {
        public int instanceId, direction, bound;
        public string path;
        public bool enabled, active;
        public float radius, height;
        public float[] center, localToWorld;
    }
    [Serializable] public sealed class MakerDynamicInfo
    {
        public int componentInstanceId, componentIndex, rootInstanceId, accessorySlot = -1;
        public string componentPath, rootPath, rootName;
        public bool enabled, active, legacyCardSupported;
        public bool weightNeedsRuntimeOverride;
        public MakerDynamicValues values;
        public float updateRate, endLength, distanceToObject;
        public bool distantDisable;
        public string referenceObject;
        public float[] endOffset, gravity, force;
        public string[] exclusions, notRolls;
        public MakerDynamicCurve[] curves;
        public MakerDynamicCollider[] colliders;
    }
    [Serializable] public sealed class MakerDynamicParticle
    {
        public string path;
        public int parentIndex;
        public float[] position, transformPosition;
        public float damping, elasticity, stiffness, inertia, radius;
    }
    [Serializable] public sealed class MakerDynamicSample
    {
        public int componentInstanceId;
        public bool enabled, active;
        public MakerDynamicValues values;
        public float[] ownerLocalToWorld, rootLocalToWorld;
        public MakerDynamicParticle[] particles;
        public MakerDynamicCollider[] colliders;
    }

    // The seven edits deliberately match installed DynamicBoneEditor 1.0.5.1.
    // This adapter calls the game's component, never a replacement physics solver.
    public static class LiveDynamicBoneRuntime
    {
        private const BindingFlags Members = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
        public static string PathOf(Transform t)
        {
            if (t == null) return null;
            var parts = new Stack<string>();
            for (; t != null; t = t.parent) parts.Push(Uri.EscapeDataString(t.name) + "[" + t.GetSiblingIndex() + "]");
            return string.Join("/", parts.ToArray());
        }
        public static float[] Vec(Vector3 v) { return new[] { v.x, v.y, v.z }; }
        public static float[] Matrix(Matrix4x4 m)
        {
            var a = new float[16];
            for (int i = 0; i < 16; i++) a[i] = m[i];
            return a; // Unity column-major indexing.
        }
        public static MakerDynamicValues Read(DynamicBone b)
        {
            return new MakerDynamicValues { damping = b.m_Damping, elasticity = b.m_Elasticity,
                stiffness = b.m_Stiffness, inertia = b.m_Inert, radius = b.m_Radius,
                weight = b.GetWeight(), freezeAxis = (int)b.m_FreezeAxis };
        }
        public static bool Equal(MakerDynamicValues a, MakerDynamicValues b)
        {
            return a.damping == b.damping && a.elasticity == b.elasticity && a.stiffness == b.stiffness
                && a.inertia == b.inertia && a.radius == b.radius && a.weight == b.weight && a.freezeAxis == b.freezeAxis;
        }
        public static MakerDynamicValues Changed(MakerDynamicValues before, MakerDynamicChange[] changes)
        {
            var result = new MakerDynamicValues { damping = before.damping, elasticity = before.elasticity,
                stiffness = before.stiffness, inertia = before.inertia, radius = before.radius,
                weight = before.weight, freezeAxis = before.freezeAxis };
            if (changes == null || changes.Length == 0 || changes.Length > 7) throw new ArgumentException("One to seven changes required.");
            var seen = new HashSet<string>();
            foreach (var c in changes)
            {
                if (c == null || string.IsNullOrEmpty(c.name) || !seen.Add(c.name)
                    || float.IsNaN(c.value) || float.IsInfinity(c.value)) throw new ArgumentException("Duplicate/invalid change.");
                float maximum = c.name == "freezeAxis" ? 3 : c.name == "radius" ? 10 : 1;
                if (c.value < 0 || c.value > maximum) throw new ArgumentException("Parameter outside supported range: " + c.name);
                switch (c.name)
                {
                    case "damping": result.damping = c.value; break;
                    case "elasticity": result.elasticity = c.value; break;
                    case "stiffness": result.stiffness = c.value; break;
                    case "inertia": result.inertia = c.value; break;
                    case "radius": result.radius = c.value; break;
                    case "weight": result.weight = c.value; break;
                    case "freezeAxis":
                        if (c.value != (int)c.value) throw new ArgumentException("Freeze axis must be integer 0..3.");
                        result.freezeAxis = (int)c.value; break;
                    default: throw new ArgumentException("Unsupported legacy parameter: " + c.name);
                }
            }
            return result;
        }
        public static void Write(DynamicBone b, MakerDynamicValues v)
        {
            // Restore the known animation/rest inputs BEFORE SetupParticles records them.
            // Rebuilding directly from the simulated pose would drift the chain's baseline.
            ResetInput(b);
            b.m_Damping = v.damping; b.m_Elasticity = v.elasticity; b.m_Stiffness = v.stiffness;
            b.m_Inert = v.inertia; b.m_Radius = v.radius; b.m_FreezeAxis = (DynamicBone.FreezeAxis)v.freezeAxis;
            b.SetWeight(v.weight);
            typeof(DynamicBone).GetMethod("SetupParticles", Members).Invoke(b, null);
        }
        public static void ResetInput(DynamicBone b)
        {
            typeof(DynamicBone).GetMethod("InitTransforms", Members).Invoke(b, null);
        }
        private static object Field(object obj, string name)
        {
            var f = obj.GetType().GetField(name, Members);
            if (f == null) throw new MissingFieldException(obj.GetType().FullName, name);
            return f.GetValue(obj);
        }
        public static MakerDynamicSample Sample(DynamicBone b)
        {
            var particles = new List<MakerDynamicParticle>();
            foreach (var p in (IEnumerable)Field(b, "m_Particles"))
            {
                var t = (Transform)Field(p, "m_Transform");
                particles.Add(new MakerDynamicParticle { path = PathOf(t), parentIndex = (int)Field(p, "m_ParentIndex"),
                    position = Vec((Vector3)Field(p, "m_Position")), transformPosition = t == null ? null : Vec(t.position),
                    damping = (float)Field(p, "m_Damping"), elasticity = (float)Field(p, "m_Elasticity"),
                    stiffness = (float)Field(p, "m_Stiffness"), inertia = (float)Field(p, "m_Inert"), radius = (float)Field(p, "m_Radius") });
            }
            return new MakerDynamicSample { componentInstanceId = b.GetInstanceID(), enabled = b.enabled,
                active = b.gameObject.activeInHierarchy, values = Read(b), particles = particles.ToArray(), colliders = Colliders(b),
                ownerLocalToWorld = Matrix(b.transform.localToWorldMatrix),
                rootLocalToWorld = b.m_Root == null ? null : Matrix(b.m_Root.localToWorldMatrix) };
        }
        private static string[] Paths(List<Transform> values)
        {
            if (values == null) return null;
            return values.ConvertAll<string>(PathOf).ToArray();
        }
        private static MakerDynamicCurve Curve(string name, AnimationCurve curve)
        {
            var r = new MakerDynamicCurve { name = name };
            if (curve == null) return r;
            r.preWrapMode = (int)curve.preWrapMode; r.postWrapMode = (int)curve.postWrapMode;
            r.keys = Array.ConvertAll<Keyframe, float[]>(curve.keys,
                delegate(Keyframe k) { return new[] { k.time, k.value, k.inTangent, k.outTangent }; });
            return r;
        }
        private static MakerDynamicCollider[] Colliders(DynamicBone b)
        {
            var colliders = new List<MakerDynamicCollider>();
            if (b.m_Colliders != null) foreach (var c in b.m_Colliders)
                colliders.Add(c == null ? null : new MakerDynamicCollider { instanceId = c.GetInstanceID(),
                    path = PathOf(c.transform), enabled = c.enabled, active = c.gameObject.activeInHierarchy,
                    direction = (int)c.m_Direction, bound = (int)c.m_Bound, radius = c.m_Radius, height = c.m_Height,
                    center = Vec(c.m_Center), localToWorld = Matrix(c.transform.localToWorldMatrix) });
            return colliders.ToArray();
        }
        public static MakerDynamicInfo Describe(DynamicBone b)
        {
            return new MakerDynamicInfo { componentInstanceId = b.GetInstanceID(),
                componentIndex = Array.IndexOf(b.GetComponents<DynamicBone>(), b), componentPath = PathOf(b.transform),
                rootInstanceId = b.m_Root == null ? 0 : b.m_Root.GetInstanceID(), rootPath = PathOf(b.m_Root),
                rootName = b.m_Root == null ? null : b.m_Root.name, enabled = b.enabled, active = b.gameObject.activeInHierarchy,
                values = Read(b), weightNeedsRuntimeOverride = b.GetWeight() != 1f,
                updateRate = b.m_UpdateRate, endLength = b.m_EndLength, endOffset = Vec(b.m_EndOffset),
                gravity = Vec(b.m_Gravity), force = Vec(b.m_Force), distantDisable = b.m_DistantDisable,
                distanceToObject = b.m_DistanceToObject, referenceObject = PathOf(b.m_ReferenceObject),
                exclusions = Paths(b.m_Exclusions), notRolls = Paths(b.m_notRolls), colliders = Colliders(b),
                curves = new[] { Curve("damping", b.m_DampingDistrib), Curve("elasticity", b.m_ElasticityDistrib),
                    Curve("stiffness", b.m_StiffnessDistrib), Curve("inertia", b.m_InertDistrib), Curve("radius", b.m_RadiusDistrib) } };
        }
    }
}
