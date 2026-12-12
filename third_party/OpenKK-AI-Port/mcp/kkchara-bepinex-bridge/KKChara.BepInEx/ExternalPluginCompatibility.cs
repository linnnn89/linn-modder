using System;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using BepInEx.Logging;
using HarmonyLib;
using UnityEngine;

namespace KKChara.BepInEx
{
    internal static class ExternalPluginCompatibility
    {
        private static readonly string[] PushupPropertyNames =
        {
            "Size",
            "VerticalPosition",
            "HorizontalAngle",
            "HorizontalPosition",
            "VerticalAngle",
            "Depth",
            "Roundness",
            "AreolaDepth",
            "NippleWidth",
            "NippleDepth",
        };

        private static readonly int[] PushupBodyIndices = { 4, 5, 6, 7, 8, 9, 10, 11, 12, 13 };

        private static float[] _expectedPushupBodyValues;
        private static ManualLogSource _logger;
        private static bool _precisionGuardInstalled;
        private static bool _precisionGuardLogged;

        public static void ConfigurePushupExpectedBody(float[] bodyValues)
        {
            if (bodyValues == null || bodyValues.Length <= 13)
                throw new ArgumentException("Expected at least 14 body values.", "bodyValues");
            _expectedPushupBodyValues = (float[])bodyValues.Clone();
            _precisionGuardLogged = false;
        }

        public static bool TryInstallPushupPrecisionGuard(ManualLogSource logger)
        {
            if (_precisionGuardInstalled)
                return true;

            var plusPackType = Type.GetType("PlusPack.Pushup, KK_PlusPack");
            var bodyDataType = Type.GetType("KK_Plugins.Pushup+BodyData, KK_Pushup");
            if (plusPackType == null || bodyDataType == null)
                return false;

            var rounder = plusPackType.GetMethod(
                "AllRounder",
                BindingFlags.Static | BindingFlags.NonPublic,
                null,
                new[] { bodyDataType },
                null);
            var prefix = typeof(ExternalPluginCompatibility).GetMethod(
                "PreserveExpectedPushupBodyData",
                BindingFlags.Static | BindingFlags.NonPublic);
            if (rounder == null || prefix == null)
                throw new MissingMethodException("Could not locate the PlusPack Pushup BodyData rounding hook.");

            var harmony = new Harmony(Plugin.Guid + ".pushup-precision");
            harmony.Patch(rounder, new HarmonyMethod(prefix), null);
            _logger = logger;
            _precisionGuardInstalled = true;
            return true;
        }

        public static bool SyncPushupBaseData(ChaControl character, float[] bodyValues)
        {
            if (character == null || bodyValues == null || bodyValues.Length <= 13)
                return false;

            var controllerType = Type.GetType("KK_Plugins.Pushup+PushupController, KK_Pushup");
            if (controllerType == null)
                return false;

            var controller = character.gameObject.GetComponent(controllerType);
            if (controller == null)
                return false;

            SyncBodyDataField(controllerType, controller, "BaseData", bodyValues);
            SyncBodyDataField(controllerType, controller, "LoadedBaseData", bodyValues);
            return true;
        }

        public static LiveAbmxModifierDocument[] ReadAbmxModifiers(ChaControl character, out bool available)
        {
            available = false;
            if (character == null)
                return new LiveAbmxModifierDocument[0];

            var controller = FindAbmxController(character);
            if (controller == null)
                return new LiveAbmxModifierDocument[0];
            available = true;

            var controllerType = controller.GetType();
            var method = controllerType.GetMethod(
                "GetAllModifiers",
                BindingFlags.Instance | BindingFlags.Public,
                null,
                Type.EmptyTypes,
                null);
            IEnumerable modifiers;
            if (method != null)
            {
                modifiers = method.Invoke(controller, null) as IEnumerable;
            }
            else
            {
                // ABMX 4.4.6.3 and older expose a read-only Modifiers property instead.
                var property = controllerType.GetProperty(
                    "Modifiers",
                    BindingFlags.Instance | BindingFlags.Public);
                if (property == null || !property.CanRead)
                    throw new MissingMethodException(controllerType.FullName, "GetAllModifiers or Modifiers");
                modifiers = property.GetValue(controller, null) as IEnumerable;
            }
            if (modifiers == null)
                return new LiveAbmxModifierDocument[0];

            var documents = new List<LiveAbmxModifierDocument>();
            foreach (var modifier in modifiers)
            {
                if (modifier == null || documents.Count >= 512)
                    continue;
                var modifierType = modifier.GetType();
                var locationProperty = modifierType.GetProperty("BoneLocation", BindingFlags.Instance | BindingFlags.Public);
                var boneProperty = modifierType.GetProperty("BoneName", BindingFlags.Instance | BindingFlags.Public);
                if (locationProperty == null || boneProperty == null)
                    continue;
                var location = Convert.ToInt32(locationProperty.GetValue(modifier, null));
                if (location != 1)
                    continue;
                var bone = boneProperty.GetValue(modifier, null) as string;
                if (string.IsNullOrEmpty(bone))
                    continue;
                var data = GetAbmxModifierData(character, modifier);
                if (data == null)
                    continue;
                var document = ReadAbmxData(bone, data);
                if (!IsDefaultAbmx(document))
                    documents.Add(document);
            }
            return documents.ToArray();
        }

        public static void ApplyAbmxModifiers(
            ChaControl character,
            LiveAbmxModifierDocument[] documents,
            bool allowExtended)
        {
            if (character == null)
                throw new ArgumentNullException("character");
            if (documents == null)
                throw new ArgumentNullException("documents");
            ValidateAbmxModifiers(documents, allowExtended);
            var controller = FindAbmxController(character);
            if (controller == null)
                throw new InvalidOperationException("ABMX BoneController is not available on the active character.");

            var controllerType = controller.GetType();
            var getOrAddMethod = FindMethod(controllerType, "GetOrAddModifier", 2);
            var getMethod = FindMethod(controllerType, "GetModifier", 1);
            var addMethod = FindMethod(controllerType, "AddModifier", 1);
            var modifierType = getOrAddMethod == null
                ? (getMethod == null ? null : getMethod.ReturnType)
                : getOrAddMethod.ReturnType;
            if (modifierType == null)
                throw new MissingMethodException(controllerType.FullName, "GetOrAddModifier or GetModifier");
            var locationType = getOrAddMethod == null
                ? modifierType.GetProperty("BoneLocation", BindingFlags.Instance | BindingFlags.Public).PropertyType
                : getOrAddMethod.GetParameters()[1].ParameterType;
            var bodyTop = Enum.ToObject(locationType, 1);
            for (var index = 0; index < documents.Length; index++)
            {
                var document = documents[index];
                ValidateAbmxBoneName(document == null ? null : document.bone);
                object modifier;
                if (getOrAddMethod != null)
                {
                    modifier = getOrAddMethod.Invoke(controller, new object[] { document.bone, bodyTop });
                }
                else
                {
                    if (getMethod == null || addMethod == null)
                        throw new MissingMethodException(controllerType.FullName, "GetModifier or AddModifier");
                    modifier = getMethod.Invoke(controller, new object[] { document.bone });
                    if (modifier == null)
                    {
                        modifier = CreateLegacyAbmxModifier(modifierType, document.bone, bodyTop);
                        addMethod.Invoke(controller, new[] { modifier });
                    }
                }
                if (modifier == null)
                    throw new InvalidOperationException("ABMX did not create modifier " + document.bone + ".");
                var data = GetAbmxModifierData(character, modifier);
                if (data == null)
                    throw new InvalidOperationException("ABMX did not expose data for " + document.bone + ".");
                WriteAbmxData(data, document, allowExtended);
            }

            var baselineProperty = controllerType.GetProperty(
                "NeedsBaselineUpdate",
                BindingFlags.Instance | BindingFlags.Public);
            if (baselineProperty == null || !baselineProperty.CanWrite)
                throw new MissingMemberException(controllerType.FullName, "NeedsBaselineUpdate");
            baselineProperty.SetValue(controller, true, null);
        }

        private static object CreateLegacyAbmxModifier(Type modifierType, string bone, object bodyTop)
        {
            var locationType = bodyTop.GetType();
            var constructors = modifierType.GetConstructors(BindingFlags.Instance | BindingFlags.Public);
            for (var index = 0; index < constructors.Length; index++)
            {
                var parameters = constructors[index].GetParameters();
                if (parameters.Length == 2
                    && parameters[0].ParameterType == typeof(string)
                    && parameters[1].ParameterType == locationType)
                    return constructors[index].Invoke(new[] { (object)bone, bodyTop });
            }

            for (var index = 0; index < constructors.Length; index++)
            {
                var parameters = constructors[index].GetParameters();
                if (parameters.Length != 3
                    || parameters[0].ParameterType != typeof(string)
                    || parameters[1].ParameterType != locationType
                    || !parameters[2].ParameterType.IsArray)
                    continue;
                var dataType = parameters[2].ParameterType.GetElementType();
                var getModifier = FindMethod(modifierType, "GetModifier", 1);
                var coordinateCount = getModifier == null
                    ? 1
                    : Enum.GetValues(getModifier.GetParameters()[0].ParameterType).Length;
                var dataArray = Array.CreateInstance(dataType, Math.Max(1, coordinateCount));
                for (var dataIndex = 0; dataIndex < dataArray.Length; dataIndex++)
                    dataArray.SetValue(Activator.CreateInstance(dataType), dataIndex);
                return constructors[index].Invoke(new object[] { bone, bodyTop, dataArray });
            }

            var fallback = modifierType.GetConstructor(new[] { typeof(string) });
            if (fallback == null)
                throw new MissingMethodException(modifierType.FullName, ".ctor");
            return fallback.Invoke(new object[] { bone });
        }

        public static void ValidateAbmxModifiers(LiveAbmxModifierDocument[] documents, bool allowExtended)
        {
            if (documents == null)
                throw new ArgumentNullException("documents");
            var bones = new List<string>();
            for (var index = 0; index < documents.Length; index++)
            {
                var document = documents[index];
                ValidateAbmxBoneName(document == null ? null : document.bone);
                if (bones.Contains(document.bone))
                    throw new InvalidOperationException("ABMX command contains duplicate bone " + document.bone + ".");
                bones.Add(document.bone);
                ValidateAbmxData(document, allowExtended);
            }
        }

        private static Component FindAbmxController(ChaControl character)
        {
            var controllerType = Type.GetType("KKABMX.Core.BoneController, KKABMX");
            return controllerType == null ? null : character.gameObject.GetComponent(controllerType);
        }

        private static MethodInfo FindMethod(Type type, string name, int parameterCount)
        {
            var methods = type.GetMethods(BindingFlags.Instance | BindingFlags.Public);
            for (var index = 0; index < methods.Length; index++)
            {
                if (methods[index].Name == name && methods[index].GetParameters().Length == parameterCount)
                    return methods[index];
            }
            return null;
        }

        private static object GetAbmxModifierData(ChaControl character, object modifier)
        {
            var method = FindMethod(modifier.GetType(), "GetModifier", 1);
            if (method == null)
                throw new MissingMethodException(modifier.GetType().FullName, "GetModifier");
            var coordinateType = method.GetParameters()[0].ParameterType;
            var coordinate = Enum.ToObject(coordinateType, Convert.ToInt32(character.fileStatus.coordinateType));
            return method.Invoke(modifier, new[] { coordinate });
        }

        private static LiveAbmxModifierDocument ReadAbmxData(string bone, object data)
        {
            var type = data.GetType();
            var scale = (Vector3)ReadPublicField(type, data, "ScaleModifier");
            var length = (float)ReadPublicField(type, data, "LengthModifier");
            var position = (Vector3)ReadPublicField(type, data, "PositionModifier");
            var rotation = (Vector3)ReadPublicField(type, data, "RotationModifier");
            return new LiveAbmxModifierDocument
            {
                bone = bone,
                scale = ToDocument(scale),
                length = length,
                position = ToDocument(position),
                rotation = ToDocument(rotation),
            };
        }

        private static void WriteAbmxData(object data, LiveAbmxModifierDocument document, bool allowExtended)
        {
            ValidateAbmxData(document, allowExtended);
            var type = data.GetType();
            WritePublicField(type, data, "ScaleModifier", ToVector3(document.scale));
            WritePublicField(type, data, "LengthModifier", document.length);
            WritePublicField(type, data, "PositionModifier", ToVector3(document.position));
            WritePublicField(type, data, "RotationModifier", ToVector3(document.rotation));
        }

        private static void ValidateAbmxData(LiveAbmxModifierDocument document, bool allowExtended)
        {
            var scaleMinimum = allowExtended ? 0.25f : 0.5f;
            var scaleMaximum = allowExtended ? 2f : 1.5f;
            ValidateAbmxVector(document.scale, document.bone + ".scale", scaleMinimum, scaleMaximum);
            ValidateAbmxFinite(document.length, document.bone + ".length", scaleMinimum, scaleMaximum);
            ValidateAbmxVector(document.position, document.bone + ".position", -0.25f, 0.25f);
            ValidateAbmxVector(document.rotation, document.bone + ".rotation", -45f, 45f);
        }

        private static object ReadPublicField(Type type, object instance, string name)
        {
            var field = type.GetField(name, BindingFlags.Instance | BindingFlags.Public);
            if (field == null)
                throw new MissingFieldException(type.FullName, name);
            return field.GetValue(instance);
        }

        private static void WritePublicField(Type type, object instance, string name, object value)
        {
            var field = type.GetField(name, BindingFlags.Instance | BindingFlags.Public);
            if (field == null)
                throw new MissingFieldException(type.FullName, name);
            field.SetValue(instance, value);
        }

        private static LiveVector3Document ToDocument(Vector3 value)
        {
            return new LiveVector3Document { x = value.x, y = value.y, z = value.z };
        }

        private static Vector3 ToVector3(LiveVector3Document value)
        {
            return new Vector3(value.x, value.y, value.z);
        }

        private static bool IsDefaultAbmx(LiveAbmxModifierDocument document)
        {
            return document.scale.x == 1f && document.scale.y == 1f && document.scale.z == 1f
                && document.length == 1f
                && document.position.x == 0f && document.position.y == 0f && document.position.z == 0f
                && document.rotation.x == 0f && document.rotation.y == 0f && document.rotation.z == 0f;
        }

        private static void ValidateAbmxBoneName(string bone)
        {
            if (string.IsNullOrEmpty(bone) || bone.Length > 128 || !bone.StartsWith("cf_", StringComparison.Ordinal))
                throw new InvalidOperationException("ABMX body bone names must start with cf_ and stay below 129 characters.");
            for (var index = 0; index < bone.Length; index++)
            {
                var character = bone[index];
                if (!char.IsLetterOrDigit(character) && character != '_' && character != '-')
                    throw new InvalidOperationException("ABMX bone name contains an unsupported character: " + bone);
            }
        }

        private static void ValidateAbmxVector(
            LiveVector3Document value,
            string label,
            float minimum,
            float maximum)
        {
            if (value == null)
                throw new InvalidOperationException(label + " is required.");
            ValidateAbmxFinite(value.x, label + ".x", minimum, maximum);
            ValidateAbmxFinite(value.y, label + ".y", minimum, maximum);
            ValidateAbmxFinite(value.z, label + ".z", minimum, maximum);
        }

        private static void ValidateAbmxFinite(float value, string label, float minimum, float maximum)
        {
            if (float.IsNaN(value) || float.IsInfinity(value) || value < minimum || value > maximum)
            {
                throw new InvalidOperationException(
                    label + " must be finite and inside " + minimum + ".." + maximum + ".");
            }
        }

        private static void SyncBodyDataField(Type controllerType, Component controller, string fieldName, float[] values)
        {
            var field = controllerType.GetField(fieldName, BindingFlags.Instance | BindingFlags.Public);
            if (field == null)
                throw new MissingFieldException(controllerType.FullName, fieldName);

            var bodyData = field.GetValue(controller);
            if (bodyData == null)
                return;

            var bodyDataType = bodyData.GetType();
            for (var index = 0; index < PushupPropertyNames.Length; index++)
            {
                var property = bodyDataType.GetProperty(
                    PushupPropertyNames[index],
                    BindingFlags.Instance | BindingFlags.Public);
                if (property == null || !property.CanWrite)
                    throw new MissingMemberException(bodyDataType.FullName, PushupPropertyNames[index]);
                property.SetValue(bodyData, values[PushupBodyIndices[index]], null);
            }
        }

        private static bool PreserveExpectedPushupBodyData(object __0, ref bool __result)
        {
            if (__0 == null || _expectedPushupBodyValues == null)
                return true;

            var bodyDataType = __0.GetType();
            for (var index = 0; index < PushupPropertyNames.Length; index++)
            {
                var property = bodyDataType.GetProperty(
                    PushupPropertyNames[index],
                    BindingFlags.Instance | BindingFlags.Public);
                if (property == null || !property.CanRead)
                    return true;

                var actual = (float)property.GetValue(__0, null);
                var expected = _expectedPushupBodyValues[PushupBodyIndices[index]];
                if (Math.Abs(actual - expected) > 0.00001f)
                    return true;
            }

            __result = false;
            if (!_precisionGuardLogged && _logger != null)
            {
                _logger.LogInfo("Preserved exact fitted Pushup BodyData values from PlusPack rounding.");
                _precisionGuardLogged = true;
            }
            return false;
        }
    }
}
