using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using SB3Utility;
using UnityPlugin;
using KKCharaTutorialP4P5SourceV001;

namespace KKLiveP5DynamicSubsetV012
{
    public static class DynamicSubsetBuilder
    {
        private static readonly Type SourceType = typeof(TutorialSourcePipeline);

        private static MethodInfo SourceMethod(string name)
        {
            MethodInfo method = SourceType.GetMethod(
                name,
                BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public);
            if (method == null)
                throw new MissingMethodException(SourceType.FullName, name);
            return method;
        }

        private static object Call(string name, params object[] arguments)
        {
            try
            {
                return SourceMethod(name).Invoke(null, arguments);
            }
            catch (TargetInvocationException exception)
            {
                if (exception.InnerException != null) throw exception.InnerException;
                throw;
            }
        }

        private static string TextField(object instance, string name)
        {
            FieldInfo field = instance.GetType().GetField(
                name,
                BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
            if (field == null) throw new MissingFieldException(instance.GetType().FullName, name);
            return (string)field.GetValue(instance);
        }

        [Plugin]
        public static void BuildTutorialDynamicBonesFromSchemaV012(
            AnimatorEditor editor,
            Unity3dEditor schemaEditor,
            int schemaTypeIndex,
            string implantMappingTsv,
            string dynamicPlanTsv,
            string reportTsv)
        {
            object implants = Call("ReadMappings", implantMappingTsv);
            Call("VerifiedImplants", editor, implants, true);
            object dynamics = Call("ReadDynamicMappings", dynamicPlanTsv);

            HashSet<string> implantSources = new HashSet<string>(StringComparer.Ordinal);
            foreach (object implant in (IEnumerable)implants)
                implantSources.Add(TextField(implant, "SourcePath"));

            HashSet<string> roots = new HashSet<string>(StringComparer.Ordinal);
            foreach (object dynamicItem in (IEnumerable)dynamics)
            {
                string root = TextField(dynamicItem, "RootPath");
                string owner = TextField(dynamicItem, "ImplantSourcePath");
                if (!implantSources.Contains(owner))
                    throw new InvalidDataException("DynamicBone references unknown Implant source: " + owner);
                if (!roots.Add(root))
                    throw new InvalidDataException("Duplicate DynamicBone root: " + root);
            }

            if (schemaTypeIndex < 0 || schemaTypeIndex >= schemaEditor.Parser.Cabinet.Types.Count)
                throw new InvalidDataException("Dynamic schema TypeDefinition index is out of range: " + schemaTypeIndex);
            TypeDefinition schemaDefinition = schemaEditor.Parser.Cabinet.Types[schemaTypeIndex];
            if (schemaDefinition.typeId != (int)UnityClassID.MonoBehaviour)
                throw new InvalidDataException("Dynamic schema is not a MonoBehaviour type");

            MonoScript schemaScript = (MonoScript)Call("FindSchemaScript", schemaEditor, "DynamicBone");
            if (schemaScript == null || schemaScript.m_Namespace != "" || schemaScript.m_AssemblyName != "Assembly-CSharp.dll")
                throw new InvalidDataException("DynamicBone schema identity mismatch");

            AssetCabinet targetCabinet = editor.Parser.file;
            MonoScript targetScript = (MonoScript)Call("CreateLocalMonoScriptFromSchema", targetCabinet, schemaScript);
            if (targetScript.m_ClassName != "DynamicBone" || targetScript.m_Namespace != "" || targetScript.m_AssemblyName != "Assembly-CSharp.dll")
                throw new InvalidDataException("Cloned DynamicBone MonoScript identity mismatch");

            object[] prepareArguments = new object[] { schemaDefinition, targetCabinet, 4, 0 };
            TypeDefinition targetDefinition = (TypeDefinition)SourceMethod("PrepareTargetDefinition").Invoke(null, prepareArguments);
            int targetClassID1 = (int)prepareArguments[3];
            Call("BindTypeDefinitionToScript", targetCabinet, targetDefinition, targetScript);
            GameObject ownerObject = (GameObject)Call("RootObject", editor);

            List<MonoBehaviour> created = new List<MonoBehaviour>();
            foreach (object dynamicItem in (IEnumerable)dynamics)
            {
                MonoBehaviour behaviour = (MonoBehaviour)Call(
                    "CreateFromSchema", targetDefinition, targetClassID1, targetScript, ownerObject);
                Call("ConfigureDynamicBone", editor, behaviour, dynamicItem);
                created.Add(behaviour);
            }

            int implantCount = 0;
            int dynamicCount = 0;
            foreach (MonoBehaviour behaviour in (IEnumerable)Call("RootBehaviours", editor))
            {
                string className = (string)Call("BehaviourClass", behaviour);
                if (className == "BoneImplantProcess") implantCount++;
                if (className == "DynamicBone") dynamicCount++;
            }
            int expectedImplants = ((ICollection)implants).Count;
            int expectedDynamics = ((ICollection)dynamics).Count;
            if (implantCount != expectedImplants || dynamicCount != expectedDynamics)
                throw new InvalidDataException(
                    "P5 Dynamic subset build count mismatch implants=" + implantCount +
                    " dynamics=" + dynamicCount);
            editor.Changed = true;

            List<string> report = new List<string>();
            report.Add("dynamicRootPath\timplantSourcePath\tpreSaveComponentPathID\ttargetClassID1\tparameterAuthority");
            int index = 0;
            foreach (object dynamicItem in (IEnumerable)dynamics)
            {
                report.Add(
                    TextField(dynamicItem, "RootPath") + "\t" +
                    TextField(dynamicItem, "ImplantSourcePath") + "\t" +
                    created[index].pathID + "\t" +
                    ((int)created[index].classID1).ToString(CultureInfo.InvariantCulture) + "\t" +
                    TextField(dynamicItem, "ParameterAuthority"));
                index++;
            }
            report.Add("#schemaUse\tTYPE_DEFINITION_AND_MONOSCRIPT_ONLY_NO_DONOR_INSTANCE_VALUES");
            report.Add("#dynamicOwnerRule\tDYNAMIC_OWNERS_ARE_SUBSET_OF_IMPLANT_SOURCES");
            report.Add("#implantCount\t" + implantCount);
            report.Add("#dynamicBoneCount\t" + dynamicCount);
            report.Add("#implantWithoutDynamicCount\t" + (implantCount - new HashSet<string>(GetDynamicOwners(dynamics), StringComparer.Ordinal).Count));
            report.Add("#status\tPASS_P5_DYNAMIC_SUBSET_SCHEMA_BUILD_PRESAVE");
            File.WriteAllLines(reportTsv, report.ToArray(), new UTF8Encoding(false));
        }

        private static IEnumerable<string> GetDynamicOwners(object dynamics)
        {
            HashSet<string> owners = new HashSet<string>(StringComparer.Ordinal);
            foreach (object dynamicItem in (IEnumerable)dynamics)
                owners.Add(TextField(dynamicItem, "ImplantSourcePath"));
            return owners;
        }
    }
}
