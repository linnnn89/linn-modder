using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using SB3Utility;
using UnityPlugin;

namespace KKCharaTutorialTemplateCloneV002
{
    public static class TutorialTemplateClone
    {
        private static Component Load(Component value)
        {
            if (value == null) return null;
            NotLoaded pending = value as NotLoaded;
            if (pending == null) return value;
            if (pending.replacement != null) return pending.replacement;
            if (pending.classID2 == UnityClassID.MonoBehaviour)
            {
                int index = pending.file.Components.IndexOf(pending);
                if (index < 0)
                    throw new InvalidDataException(
                        "MonoBehaviour placeholder is not present in its source cabinet PathID=" + pending.pathID);
                Report.ReportLog(
                    "TEMPLATE_CLONE_V002_MONO_MANUAL_BEGIN PathID=" + pending.pathID +
                    " classID1=" + (int)pending.classID1 + " componentIndex=" + index);
                MonoBehaviour behaviour = new MonoBehaviour(
                    pending.file, pending.pathID, pending.classID1, pending.classID2);
                Report.ReportLog("TEMPLATE_CLONE_V002_MONO_CONSTRUCTED PathID=" + pending.pathID);
                Stream stream = pending.file.Parser.SourceStream;
                bool ownsStream = false;
                if (stream == null)
                {
                    stream = File.OpenRead(pending.file.Parser.FilePath);
                    ownsStream = true;
                }
                try
                {
                    stream.Position = pending.offset;
                    Report.ReportLog("TEMPLATE_CLONE_V002_MONO_LOADFROM_BEGIN PathID=" + pending.pathID);
                    try
                    {
                        behaviour.LoadFrom(stream);
                    }
                    catch (Exception exception)
                    {
                        Report.ReportLog(
                            "TEMPLATE_CLONE_V002_MONO_LOADFROM_EXCEPTION PathID=" + pending.pathID +
                            Environment.NewLine + exception.ToString());
                        throw;
                    }
                    Report.ReportLog("TEMPLATE_CLONE_V002_MONO_LOADFROM_COMPLETED PathID=" + pending.pathID);
                }
                finally
                {
                    if (ownsStream) stream.Dispose();
                }
                pending.file.ReplaceSubfile(index, behaviour, pending);
                Report.ReportLog("TEMPLATE_CLONE_V002_MONO_REPLACED PathID=" + pending.pathID);
                return behaviour;
            }
            Component loaded = pending.file.LoadComponent(pending.pathID);
            if (loaded == null || loaded is NotLoaded)
                throw new InvalidDataException(
                    "Unable to hydrate " + pending.classID2 + " PathID=" + pending.pathID);
            return loaded;
        }

        private static void HydrateType(UType value, HashSet<string> visiting)
        {
            if (value == null) return;
            UPPtr pointer = value as UPPtr;
            if (pointer != null)
            {
                if (pointer.Value != null && pointer.Value.asset != null)
                {
                    Component raw = pointer.Value.asset;
                    string key = raw.file.Parser.FilePath + "|" + raw.pathID.ToString(CultureInfo.InvariantCulture);
                    if (!visiting.Contains(key))
                    {
                        visiting.Add(key);
                        Component loaded = Load(raw);
                        pointer.Value = new PPtr<UnityPlugin.Object>(loaded);
                        MonoBehaviour behaviour = loaded as MonoBehaviour;
                        if (behaviour != null) HydrateType(behaviour.Parser.type, visiting);
                        visiting.Remove(key);
                    }
                    else
                    {
                        Component loaded = Load(raw);
                        pointer.Value = new PPtr<UnityPlugin.Object>(loaded);
                    }
                }
                return;
            }

            Uarray array = value as Uarray;
            if (array != null && array.Value != null)
            {
                foreach (UType item in array.Value) HydrateType(item, visiting);
            }
            foreach (UType member in value.Members) HydrateType(member, visiting);
        }

        private static void HydrateMonoBehaviour(MonoBehaviour behaviour, GameObject owner)
        {
            if (behaviour == null || behaviour.Parser == null || behaviour.Parser.type == null)
                throw new InvalidDataException("MonoBehaviour type tree is unresolved");
            behaviour.m_GameObject = new PPtr<GameObject>(owner);
            if (behaviour.Parser.type.Members.Count < 3)
                throw new InvalidDataException("MonoBehaviour base type tree is incomplete");
            UPPtr scriptPointer = behaviour.Parser.type.Members[2] as UPPtr;
            if (scriptPointer == null || scriptPointer.Value == null || scriptPointer.Value.asset == null)
                throw new InvalidDataException("MonoBehaviour MonoScript pointer is unresolved");
            Component loadedScript = Load(scriptPointer.Value.asset);
            if (!(loadedScript is MonoScript))
                throw new InvalidDataException("MonoBehaviour script pointer does not resolve to MonoScript");
            scriptPointer.Value = new PPtr<UnityPlugin.Object>(loadedScript);
            MonoScript monoScript = AssetCabinet.LoadMonoScript(behaviour);
            if (monoScript == null)
                throw new InvalidDataException("MonoScript unresolved for MonoBehaviour PathID=" + behaviour.pathID);

            // SB3's tutorial Mark/Paste path operates on a fully materialized object
            // closure.  Loading only m_Script leaves typed PPtr members backed by
            // NotLoaded placeholders; TypeParser.CopyTo can then serialize an
            // incomplete pointer payload into the destination cabinet.  Resolve the
            // complete typed closure before MonoBehaviour.Clone/CopyTo runs.
            HydrateType(behaviour.Parser.type, new HashSet<string>());
        }

        private static Transform HydrateGameObject(
            GameObject gameObject,
            HashSet<long> visitedGameObjects,
            HashSet<long> visitedTransforms,
            ref int monoBehaviourCount,
            List<MonoBehaviour> monoBehaviours)
        {
            if (gameObject == null) throw new InvalidDataException("Null GameObject in template closure");
            if (!visitedGameObjects.Add(gameObject.pathID))
                return gameObject.FindLinkedComponent(UnityClassID.Transform) as Transform;

            Transform transform = null;
            for (int index = 0; index < gameObject.m_Component.Count; index++)
            {
                KeyValuePair<UnityClassID, PPtr<Component>> entry = gameObject.m_Component[index];
                Component raw = entry.Value == null ? null : entry.Value.asset;
                if (raw == null)
                    throw new InvalidDataException(
                        "Null linked component on GameObject " + gameObject.m_Name + " at index " + index);
                Component loaded = Load(raw);
                gameObject.m_Component[index] = new KeyValuePair<UnityClassID, PPtr<Component>>(
                    entry.Key, new PPtr<Component>(loaded));

                Transform candidate = loaded as Transform;
                if (candidate != null) transform = candidate;
                MonoBehaviour behaviour = loaded as MonoBehaviour;
                if (behaviour != null)
                {
                    HydrateMonoBehaviour(behaviour, gameObject);
                    monoBehaviourCount++;
                    monoBehaviours.Add(behaviour);
                }
            }
            if (transform == null)
                throw new InvalidDataException("GameObject has no Transform: " + gameObject.m_Name);
            HydrateTransform(
                transform, visitedGameObjects, visitedTransforms, ref monoBehaviourCount, monoBehaviours);
            return transform;
        }

        private static void HydrateTransform(
            Transform transform,
            HashSet<long> visitedGameObjects,
            HashSet<long> visitedTransforms,
            ref int monoBehaviourCount,
            List<MonoBehaviour> monoBehaviours)
        {
            if (transform == null || !visitedTransforms.Add(transform.pathID)) return;
            GameObject owner = Load(transform.m_GameObject == null ? null : transform.m_GameObject.asset) as GameObject;
            if (owner == null)
                throw new InvalidDataException("Transform owner unresolved PathID=" + transform.pathID);
            transform.m_GameObject = new PPtr<GameObject>(owner);

            if (!visitedGameObjects.Contains(owner.pathID))
                HydrateGameObject(
                    owner, visitedGameObjects, visitedTransforms, ref monoBehaviourCount, monoBehaviours);

            for (int index = 0; index < transform.Count; index++)
            {
                Transform child = transform[index];
                GameObject childOwner = Load(child.m_GameObject == null ? null : child.m_GameObject.asset) as GameObject;
                if (childOwner == null)
                    throw new InvalidDataException("Child Transform owner unresolved under " + owner.m_Name);
                child.m_GameObject = new PPtr<GameObject>(childOwner);
                HydrateGameObject(
                    childOwner, visitedGameObjects, visitedTransforms, ref monoBehaviourCount, monoBehaviours);
            }
        }

        private static int RemoveUnusedMatchingTargetMonoBehaviourTypes(
            AssetCabinet sourceCabinet,
            AssetCabinet targetCabinet,
            List<MonoBehaviour> sourceBehaviours)
        {
            HashSet<int> sourceTypeIds = new HashSet<int>();
            foreach (MonoBehaviour behaviour in sourceBehaviours)
                sourceTypeIds.Add((int)behaviour.classID1);

            List<TypeDefinition> remove = new List<TypeDefinition>();
            foreach (int sourceTypeId in sourceTypeIds)
            {
                TypeDefinition sourceDefinition = sourceCabinet.Types.Find(
                    delegate(TypeDefinition definition)
                    {
                        return definition.typeId == sourceTypeId;
                    });
                if (sourceDefinition == null)
                    throw new InvalidDataException("Source MonoBehaviour type definition is missing: " + sourceTypeId);

                foreach (TypeDefinition targetDefinition in targetCabinet.Types)
                {
                    if (!AssetCabinet.CompareTypes(sourceDefinition, targetDefinition)) continue;
                    bool used = false;
                    foreach (Component component in targetCabinet.Components)
                    {
                        if ((int)component.classID1 != targetDefinition.typeId) continue;
                        used = true;
                        break;
                    }
                    if (used)
                        throw new InvalidDataException(
                            "Matching target MonoBehaviour type is already in use and cannot be replaced: " +
                            targetDefinition.typeId);
                    if (!remove.Contains(targetDefinition)) remove.Add(targetDefinition);
                }
            }
            foreach (TypeDefinition definition in remove)
                targetCabinet.Types.Remove(definition);
            return remove.Count;
        }

        private static GameObject LoadRoot(Unity3dEditor editor, int componentIndex, string expectedRootName)
        {
            if (componentIndex == -1)
            {
                GameObject match = null;
                int matches = 0;
                int componentCount = editor.Parser.Cabinet.Components.Count;
                for (int index = 0; index < componentCount; index++)
                {
                    Component component = editor.Parser.Cabinet.Components[index];
                    if (component.classID1 != UnityClassID.GameObject) continue;
                    GameObject candidate = Load(component) as GameObject;
                    if (candidate == null || candidate.m_Name != expectedRootName) continue;
                    match = candidate;
                    matches++;
                }
                if (matches != 1 || match == null)
                    throw new InvalidDataException(
                        "Expected exactly one source root named " + expectedRootName + ", found " + matches);
                return match;
            }
            if (componentIndex < 0 || componentIndex >= editor.Parser.Cabinet.Components.Count)
                throw new ArgumentOutOfRangeException("componentIndex");
            Component selected = editor.Parser.Cabinet.Components[componentIndex];
            GameObject root = Load(selected) as GameObject;
            if (root == null || root.m_Name != expectedRootName)
                throw new InvalidDataException(
                    "Selected component is not root " + expectedRootName + " at index " + componentIndex);
            return root;
        }

        private static void CompleteClonesExact()
        {
            int guard = 0;
            while (AssetCabinet.IncompleteClones.Count > 0)
            {
                if (++guard > 100000)
                    throw new InvalidDataException("Incomplete clone loop did not converge");
                HashSet<Tuple<Component, Component>> pending =
                    new HashSet<Tuple<Component, Component>>(AssetCabinet.IncompleteClones);
                AssetCabinet.IncompleteClones.Clear();
                foreach (Tuple<Component, Component> pair in pending)
                {
                    Component source = pair.Item1;
                    Component destination = pair.Item2;
                    Type type = source.GetType();
                    MethodInfo copy = type.GetMethod("CopyTo", new Type[] { type });
                    if (copy == null)
                        throw new InvalidDataException("No CopyTo method for hydrated " + source.classID2);
                    copy.Invoke(source, new object[] { destination });
                }
            }
        }

        [Plugin]
        public static void PreloadTutorialGameObjectClosureV002(
            Unity3dEditor sourceEditor,
            int sourceComponentIndex,
            string expectedRootName)
        {
            if (sourceEditor == null) throw new ArgumentNullException("sourceEditor");
            AssetCabinet sourceCabinet = sourceEditor.Parser.Cabinet;
            sourceCabinet.BeginLoadingSkippedComponents();
            try
            {
                GameObject sourceRoot = LoadRoot(sourceEditor, sourceComponentIndex, expectedRootName);
                int monoBehaviourCount = 0;
                List<MonoBehaviour> monoBehaviours = new List<MonoBehaviour>();
                Transform sourceTransform = HydrateGameObject(
                    sourceRoot,
                    new HashSet<long>(),
                    new HashSet<long>(),
                    ref monoBehaviourCount,
                    monoBehaviours);
                if (sourceTransform == null)
                    throw new InvalidDataException("Hydrated root Transform is missing");
                if (monoBehaviourCount == 0)
                    throw new InvalidDataException("Hydrated template closure contains no MonoBehaviour");
                Report.ReportLog("TEMPLATE_CLONE_V002_PRELOAD_PASS monoBehaviours=" + monoBehaviourCount);
            }
            finally
            {
                sourceCabinet.EndLoadingSkippedComponents();
            }
        }

        [Plugin]
        public static void CloneTutorialGameObjectClosureV002(
            Unity3dEditor sourceEditor,
            int sourceComponentIndex,
            Unity3dEditor targetEditor,
            string expectedRootName)
        {
            if (sourceEditor == null || targetEditor == null) throw new ArgumentNullException("editor");
            if (targetEditor.Parser.Cabinet.Components.Count != 1)
                throw new InvalidDataException("Target is not the untouched one-component empty template");
            if (AssetCabinet.IncompleteClones.Count != 0)
                throw new InvalidDataException("IncompleteClones was not empty before template clone");

            AssetCabinet sourceCabinet = sourceEditor.Parser.Cabinet;
            AssetCabinet targetCabinet = targetEditor.Parser.Cabinet;
            Report.ReportLog(
                "TEMPLATE_CLONE_V002_CABINET sourceVersion=" + sourceCabinet.Version +
                " sourceFormat=" + sourceCabinet.Format +
                " targetVersion=" + targetCabinet.Version +
                " targetFormat=" + targetCabinet.Format);
            // Match Unity3dEditor's stock PasteAllMarked lifecycle.  BeginTransfer
            // installs an additional cross-editor mapping layer which is useful for
            // FBX transfer, but it is not part of tutorial asset marking/pasting and
            // can turn local MonoBehaviour PPtrs into invalid external FileIDs.
            sourceCabinet.BeginLoadingSkippedComponents();
            targetCabinet.BeginLoadingSkippedComponents();
            try
            {
                GameObject sourceRoot = LoadRoot(sourceEditor, sourceComponentIndex, expectedRootName);
                int monoBehaviourCount = 0;
                List<MonoBehaviour> monoBehaviours = new List<MonoBehaviour>();
                Transform sourceTransform = HydrateGameObject(
                    sourceRoot,
                    new HashSet<long>(),
                    new HashSet<long>(),
                    ref monoBehaviourCount,
                    monoBehaviours);
                if (sourceTransform == null)
                    throw new InvalidDataException("Hydrated root Transform is missing");
                if (monoBehaviourCount == 0)
                    throw new InvalidDataException("Hydrated template closure contains no MonoBehaviour");
                Report.ReportLog("TEMPLATE_CLONE_V002_HYDRATED monoBehaviours=" + monoBehaviourCount);

                targetCabinet.MergeTypeDefinition(sourceCabinet, UnityClassID.GameObject);
                targetCabinet.MergeTypeDefinition(sourceCabinet, UnityClassID.Transform);
                GameObject clone = sourceRoot.Clone(targetCabinet);
                if (clone == null) throw new InvalidDataException("GameObject.Clone returned null");
                Report.ReportLog("TEMPLATE_CLONE_V002_ROOT_CLONED");
                CompleteClonesExact();
                Report.ReportLog("TEMPLATE_CLONE_V002_INCOMPLETE_CLONES_COMPLETED");

                if (targetCabinet.Bundle == null)
                    throw new InvalidDataException("Target empty template has no AssetBundle");
                Report.ReportLog("TEMPLATE_CLONE_V002_BUNDLE_ADD_BEGIN");
                targetCabinet.Bundle.AddComponent(clone.m_Name, clone);
                Report.ReportLog("TEMPLATE_CLONE_V002_BUNDLE_ADD_COMPLETED");
                Report.ReportLog("TEMPLATE_CLONE_V002_VIRTUAL_ANIMATOR_BEGIN");
                if (!targetEditor.CreateVirtualAnimator(clone))
                    throw new InvalidDataException("Could not create virtual Animator for cloned root");
                Report.ReportLog("TEMPLATE_CLONE_V002_VIRTUAL_ANIMATOR_COMPLETED");
                targetEditor.Changed = true;
                Report.ReportLog("TEMPLATE_CLONE_V002_TRANSFER_READY");
            }
            finally
            {
                targetCabinet.EndLoadingSkippedComponents();
                sourceCabinet.EndLoadingSkippedComponents();
                if (AssetCabinet.IncompleteClones.Count != 0) AssetCabinet.IncompleteClones.Clear();
            }
            if (targetCabinet.Components.Count <= 1)
                throw new InvalidDataException("Template clone produced no serialized component closure");
        }

        private static string BehaviourClass(MonoBehaviour behaviour)
        {
            MonoScript script = AssetCabinet.LoadMonoScript(behaviour);
            if (script == null)
                throw new InvalidDataException("MonoScript unresolved PathID=" + behaviour.pathID);
            return script.m_ClassName;
        }

        [Plugin]
        public static void AuditTutorialTemplateCloneByRootNameV002(
            UnityParser parser,
            string rootName,
            string requiredRootBehaviourClass,
            string reportTsv)
        {
            if (parser == null) throw new ArgumentNullException("parser");
            if (File.Exists(reportTsv)) throw new InvalidOperationException("Report already exists: " + reportTsv);
            parser.Cabinet.BeginLoadingSkippedComponents();
            try
            {
                GameObject root = null;
                int rootMatches = 0;
                List<Component> componentSnapshot = new List<Component>(parser.Cabinet.Components);
                foreach (Component raw in componentSnapshot)
                {
                    if (raw.classID1 != UnityClassID.GameObject) continue;
                    GameObject candidate = Load(raw) as GameObject;
                    if (candidate == null || candidate.m_Name != rootName) continue;
                    root = candidate;
                    rootMatches++;
                }
                if (rootMatches != 1 || root == null)
                    throw new InvalidDataException("Expected exactly one root named " + rootName + ", found " + rootMatches);

                int linkedCount = 0;
                int monoBehaviourCount = 0;
                int requiredCount = 0;
                long requiredPathId = 0;
                long requiredScriptPathId = 0;
                foreach (KeyValuePair<UnityClassID, PPtr<Component>> entry in root.m_Component)
                {
                    Component loaded = Load(entry.Value == null ? null : entry.Value.asset);
                    if (loaded == null || loaded.pathID == 0)
                        throw new InvalidDataException("Root linked component is unresolved or has zero PathID");
                    linkedCount++;
                    MonoBehaviour behaviour = loaded as MonoBehaviour;
                    if (behaviour == null) continue;
                    monoBehaviourCount++;
                    string className = BehaviourClass(behaviour);
                    if (className != requiredRootBehaviourClass) continue;
                    MonoScript script = AssetCabinet.LoadMonoScript(behaviour);
                    if (behaviour.m_GameObject.instance != root)
                        throw new InvalidDataException(requiredRootBehaviourClass + " owner is not the cloned root");
                    if (behaviour.m_MonoScript.m_FileID != 0 || script == null || script.pathID == 0)
                        throw new InvalidDataException(requiredRootBehaviourClass + " MonoScript closure is not local");
                    requiredCount++;
                    requiredPathId = behaviour.pathID;
                    requiredScriptPathId = script.pathID;
                }
                if (linkedCount == 0 || monoBehaviourCount == 0 || requiredCount != 1)
                    throw new InvalidDataException(
                        "Fresh clone audit failed linked=" + linkedCount +
                        " mono=" + monoBehaviourCount + " required=" + requiredCount);

                List<string> rows = new List<string>();
                rows.Add("metric\tvalue");
                rows.Add("rootName\t" + rootName);
                rows.Add("rootPathID\t" + root.pathID.ToString(CultureInfo.InvariantCulture));
                rows.Add("rootLinkedComponentCount\t" + linkedCount.ToString(CultureInfo.InvariantCulture));
                rows.Add("rootMonoBehaviourCount\t" + monoBehaviourCount.ToString(CultureInfo.InvariantCulture));
                rows.Add("requiredBehaviourClass\t" + requiredRootBehaviourClass);
                rows.Add("requiredBehaviourPathID\t" + requiredPathId.ToString(CultureInfo.InvariantCulture));
                rows.Add("requiredMonoScriptPathID\t" + requiredScriptPathId.ToString(CultureInfo.InvariantCulture));
                rows.Add("#status\tPASS_TUTORIAL_TEMPLATE_CLONE_FRESH_REOPEN_V002");
                Directory.CreateDirectory(Path.GetDirectoryName(reportTsv));
                File.WriteAllLines(reportTsv, rows.ToArray(), new UTF8Encoding(false));
                Report.ReportLog("TEMPLATE_CLONE_V002_FRESH_REOPEN_AUDIT_OK");
            }
            finally
            {
                parser.Cabinet.EndLoadingSkippedComponents();
            }
        }
    }
}
