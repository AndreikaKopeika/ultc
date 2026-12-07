// Applies a build plan produced by ultc.py to a prefab's UltEvents and validates bindings.
//
// Put this in Assets/Editor/. Then:
//     python ultc.py flight.ult -p Assets/Plane.prefab
//     Unity  ->  Tools / UltEvents / Apply Plan...
//
// Automated builders should call:
//     var res = UltEventCompiler.ApplyPlan(planPath, throwOnError: true, validateBindings: true);
//
// The plan carries GameObject paths and component type names, never file GUIDs, so a
// recompile after moving objects around is just a re-run. Every event field named by the
// plan is CLEARED before writing - appending is what leaves four identical SetActive
// calls in a shipped prefab.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using UnityEditor;
using UnityEngine;

public static class UltEventCompiler
{
    const string PrefKey = "UltEventCompiler.LastPlan";
    public const string GenRoot = "__ultc";

    public sealed class ApplyResult
    {
        public bool Success;
        public string Error = "";
        public int Blocks;
        public int Calls;
        public int GeneratedObjects;
        public int BindingsChecked;
        public readonly List<string> BrokenBindings = new List<string>();
    }

    // ---- plan schema, mirroring ultc.py's JSON -------------------------------------
    // JsonUtility assigns these by reflection, so the compiler cannot see the writes.
#pragma warning disable 0649

    [Serializable] class Plan
    {
        public string version;
        public string prefab;
        public List<Target> targets = new List<Target>();
        public List<GenObject> objects = new List<GenObject>();
        public List<EventBlock> events = new List<EventBlock>();
    }

    // A GameObject the compiler needs for state, a branch latch or a loop holder.
    [Serializable] class GenObject
    {
        public string name;
        public string path;         // always "__ultc/<name>"
        public string component;    // component to add, or ""
        public bool active;
        public float x, y, z;       // initial localPosition (float and vec variables)
        public float delay;         // DelayedUltEventHolder._Delay
    }

    [Serializable] class Target
    {
        public string name;
        public string path;         // "" = the prefab root
        public string component;    // "" = the GameObject itself
    }

    [Serializable] class EventBlock
    {
        public string target;       // target name that owns the event component
        public string component;    // e.g. UltEvents.UpdateEvents
        public string field;        // e.g. _FixedUpdateEvent
        public List<Call> calls = new List<Call>();
    }

    [Serializable] class Call
    {
        public string target;       // target name, or empty for a static call
        public string method;       // plain name, or "<AssemblyQualifiedType>.Method"
        public List<Arg> args = new List<Arg>();
    }

    [Serializable] class Arg
    {
        public int t;               // PersistentArgumentType
        public int i;               // bool/int/enum value, or the referenced call index
        public float x, y, z, w;
        public string s;            // assembly-qualified type for enum / return-value
        public string str;          // string literal
        public string target;       // target name for an object argument
    }

#pragma warning restore 0649

    // ---- menu ----------------------------------------------------------------------

    public static void SetLastPlan(string planPath)
    {
        if (!string.IsNullOrEmpty(planPath))
            EditorPrefs.SetString(PrefKey, planPath);
    }

    [MenuItem("Tools/UltEvents/Apply Plan...")]
    public static void ApplyPlanDialog()
    {
        string start = EditorPrefs.GetString(PrefKey, Application.dataPath);
        string path = EditorUtility.OpenFilePanel("UltEvents build plan",
            Directory.Exists(start) ? start : Path.GetDirectoryName(start), "json");
        if (string.IsNullOrEmpty(path)) return;
        SetLastPlan(path);
        ApplyPlan(path, throwOnError: false, validateBindings: true);
    }

    [MenuItem("Tools/UltEvents/Re-apply Last Plan %#u")]
    public static void ReapplyLast()
    {
        string path = EditorPrefs.GetString(PrefKey, "");
        if (string.IsNullOrEmpty(path) || !File.Exists(path))
        {
            Debug.LogError("[ultc] no remembered plan - use Apply Plan... first");
            return;
        }
        ApplyPlan(path, throwOnError: false, validateBindings: true);
    }

    [MenuItem("Tools/UltEvents/Validate Selected Bindings")]
    public static void ValidateSelectedMenu()
    {
        var go = Selection.activeGameObject;
        if (go == null)
        {
            Debug.LogError("[ultc] select a prefab asset or scene GameObject first");
            return;
        }
        int total;
        var broken = ValidateBindings(go, out total);
        if (broken.Count == 0)
        {
            Debug.Log(string.Format("[ultc] '{0}': {1} persistent call(s) validated, 0 broken",
                                    go.name, total));
        }
        else
        {
            Debug.LogError(string.Format("[ultc] '{0}': {1}/{2} broken persistent call(s):\n  - {3}",
                                         go.name, broken.Count, total,
                                         string.Join("\n  - ", broken.ToArray())));
        }
    }

    // ---- applying ------------------------------------------------------------------

    /// <summary>Backwards-compatible entry point (logs errors instead of throwing).</summary>
    public static void Apply(string planPath)
    {
        ApplyPlan(planPath, throwOnError: false, validateBindings: true);
    }

    /// <summary>
    /// Apply a compiled ultc JSON plan and optionally verify every PersistentCall binding.
    /// Pass throwOnError: true from automated builders so missing -p or broken paths fail loudly.
    /// </summary>
    public static ApplyResult ApplyPlan(string planPath, bool throwOnError = false,
                                        bool validateBindings = true)
    {
        var result = new ApplyResult();

        Plan plan;
        try
        {
            plan = JsonUtility.FromJson<Plan>(File.ReadAllText(planPath));
        }
        catch (Exception e)
        {
            return Fail(result, "cannot read plan: " + e.Message, throwOnError);
        }
        if (plan == null || plan.events.Count == 0)
            return Fail(result, "plan has no event blocks", throwOnError);

        SetLastPlan(planPath);

        GameObject root;
        string prefabPath = plan.prefab;
        bool editingAsset = !string.IsNullOrEmpty(prefabPath);
        if (editingAsset)
        {
            root = PrefabUtility.LoadPrefabContents(prefabPath);
            if (root == null)
                return Fail(result, "prefab not found: " + prefabPath, throwOnError);
        }
        else
        {
            root = Selection.activeGameObject;
            if (root == null)
                return Fail(result,
                    "plan has no prefab path (pass -p Assets/.../My.prefab to ultc.py, "
                    + "or select the root GameObject in the scene first)",
                    throwOnError);
        }

        try
        {
            var objects = new Dictionary<string, GameObject>();
            var refs = new Dictionary<string, UnityEngine.Object>();

            // The generated container is rebuilt from scratch every time. Names carry a
            // counter, so keeping stale ones would silently accumulate orphans; nothing
            // hand-authored should ever reference anything inside it.
            Transform old = root.transform.Find(GenRoot);
            if (old != null) UnityEngine.Object.DestroyImmediate(old.gameObject);

            if (plan.objects.Count > 0)
            {
                var container = new GameObject(GenRoot);
                container.transform.SetParent(root.transform, false);
                foreach (var o in plan.objects)
                {
                    var go = new GameObject(o.name);
                    // Deactivate before anything is added: LifeCycleEvents can run in the
                    // editor, and a component added to a live object would fire its
                    // _EnableEvent during the build.
                    go.SetActive(false);
                    go.transform.SetParent(container.transform, false);
                    go.transform.localPosition = new Vector3(o.x, o.y, o.z);

                    if (!string.IsNullOrEmpty(o.component))
                    {
                        Type ot = FindType(o.component);
                        if (ot == null)
                            throw new Exception(string.Format(
                                "generated object '{0}': unknown component '{1}'",
                                o.name, o.component));
                        var added = go.AddComponent(ot);
                        if (o.delay > 0f)
                        {
                            var dso = new SerializedObject(added);
                            var dp = dso.FindProperty("_Delay");
                            if (dp != null)
                            {
                                dp.floatValue = o.delay;
                                dso.ApplyModifiedPropertiesWithoutUndo();
                            }
                        }
                    }
                    if (o.active) go.SetActive(true);
                    objects[o.name] = go;
                }
                result.GeneratedObjects = plan.objects.Count;
                Debug.Log(string.Format("[ultc] rebuilt {0}/ with {1} generated object(s)",
                                        GenRoot, plan.objects.Count));
            }

            foreach (var t in plan.targets)
            {
                GameObject go = Resolve(root, t.path);
                if (go == null)
                    throw new Exception(string.Format(
                        "target '{0}': no GameObject at path '{1}'", t.name, t.path));
                objects[t.name] = go;

                if (string.IsNullOrEmpty(t.component))
                {
                    refs[t.name] = go;
                }
                else
                {
                    Type ct = FindType(t.component);
                    if (ct == null)
                        throw new Exception(string.Format(
                            "target '{0}': unknown component type '{1}'", t.name, t.component));
                    var c = go.GetComponent(ct);
                    if (c == null)
                        throw new Exception(string.Format(
                            "target '{0}': '{1}' has no {2}", t.name, t.path, t.component));
                    refs[t.name] = c;
                }
            }

            int totalCalls = 0;
            foreach (var block in plan.events)
            {
                GameObject owner;
                if (!objects.TryGetValue(block.target, out owner))
                    throw new Exception("event block targets undeclared '" + block.target + "'");

                Type et = FindType(block.component);
                if (et == null)
                    throw new Exception("unknown event component '" + block.component + "'");

                var comp = owner.GetComponent(et);
                if (comp == null)
                {
                    comp = owner.AddComponent(et);
                    Debug.Log(string.Format("[ultc] added {0} to '{1}'",
                                            block.component, block.target));
                }

                var so = new SerializedObject(comp);
                var ev = so.FindProperty(block.field);
                if (ev == null)
                    throw new Exception(string.Format("{0} has no field '{1}'",
                                                      block.component, block.field));
                var calls = ev.FindPropertyRelative("_PersistentCalls");
                if (calls == null)
                    throw new Exception(block.field + " is not an UltEvent");

                calls.ClearArray();
                for (int n = 0; n < block.calls.Count; n++)
                    WriteCall(calls, n, block.calls[n], refs);

                so.ApplyModifiedPropertiesWithoutUndo();
                EditorUtility.SetDirty(comp);
                totalCalls += block.calls.Count;
            }

            result.Blocks = plan.events.Count;
            result.Calls = totalCalls;

            if (validateBindings)
            {
                int checkedCount;
                var broken = ValidateBindings(root, out checkedCount);
                result.BindingsChecked = checkedCount;
                result.BrokenBindings.AddRange(broken);
                if (broken.Count > 0)
                {
                    Debug.LogError(string.Format(
                        "[ultc] WARNING: {0}/{1} broken UltEvent binding(s) detected:\n  - {2}",
                        broken.Count, checkedCount,
                        string.Join("\n  - ", broken.ToArray())));
                }
                else if (checkedCount > 0)
                {
                    Debug.Log(string.Format("[ultc] validated {0} persistent call binding(s): 0 broken",
                                            checkedCount));
                }
            }

            if (editingAsset)
            {
                PrefabUtility.SaveAsPrefabAsset(root, prefabPath);
                Debug.Log(string.Format("[ultc] saved {0} - {1} block(s), {2} call(s)",
                                        prefabPath, plan.events.Count, totalCalls));
            }
            else
            {
                Debug.Log(string.Format("[ultc] applied to '{0}' in scene - {1} block(s), "
                                        + "{2} call(s)", root.name, plan.events.Count, totalCalls));
            }

            result.Success = true;
            return result;
        }
        catch (Exception e)
        {
            return Fail(result, e.Message, throwOnError);
        }
        finally
        {
            if (editingAsset) PrefabUtility.UnloadPrefabContents(root);
        }
    }

    // ---- post-apply binding validation ---------------------------------------------

    /// <summary>
    /// Walks every UltEventBase field on every MonoBehaviour under `root` (including
    /// inherited BaseType fields) and verifies PersistentCall.GetMethodSafe() != null.
    /// </summary>
    public static List<string> ValidateBindings(GameObject root, out int totalChecked)
    {
        totalChecked = 0;
        var broken = new List<string>();
        if (root == null) return broken;

        Type ultEventBaseType = FindType("UltEvents.UltEventBase");
        if (ultEventBaseType == null) return broken;

        const BindingFlags AnyInstance = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance;
        FieldInfo pcField = ultEventBaseType.GetField("_PersistentCalls", AnyInstance);
        if (pcField == null) return broken;

        foreach (MonoBehaviour mb in root.GetComponentsInChildren<MonoBehaviour>(true))
        {
            if (mb == null) continue;
            for (Type cur = mb.GetType(); cur != null && cur != typeof(MonoBehaviour); cur = cur.BaseType)
            {
                foreach (FieldInfo fi in cur.GetFields(AnyInstance | BindingFlags.DeclaredOnly))
                {
                    if (!ultEventBaseType.IsAssignableFrom(fi.FieldType)) continue;
                    object evObj = fi.GetValue(mb);
                    if (evObj == null) continue;
                    var pcList = pcField.GetValue(evObj) as IList;
                    if (pcList == null) continue;

                    foreach (object pc in pcList)
                    {
                        if (pc == null) continue;
                        totalChecked++;
                        Type pcType = pc.GetType();
                        MethodInfo getSafe = pcType.GetMethod("GetMethodSafe", AnyInstance);
                        object resolved = getSafe != null ? getSafe.Invoke(pc, null) : null;
                        if (resolved == null)
                        {
                            PropertyInfo mProp = pcType.GetProperty("MethodName", AnyInstance);
                            PropertyInfo tProp = pcType.GetProperty("Target", AnyInstance);
                            object tgt = tProp != null ? tProp.GetValue(pc, null) : null;
                            object meth = mProp != null ? mProp.GetValue(pc, null) : null;
                            broken.Add(string.Format("{0} ({1}.{2}) -> {3}.{4}",
                                                     GetRelPath(root.transform, mb.transform),
                                                     mb.GetType().Name, fi.Name,
                                                     tgt != null ? tgt.GetType().Name : "static",
                                                     meth ?? "<empty>"));
                        }
                    }
                }
            }
        }
        return broken;
    }

    static string GetRelPath(Transform root, Transform t)
    {
        if (t == root) return root.name;
        var parts = new List<string>();
        while (t != null && t != root)
        {
            parts.Add(t.name);
            t = t.parent;
        }
        parts.Reverse();
        return string.Join("/", parts.ToArray());
    }

    static ApplyResult Fail(ApplyResult result, string msg, bool throwOnError)
    {
        result.Success = false;
        result.Error = msg;
        Debug.LogError("[ultc] " + msg);
        if (throwOnError) throw new InvalidOperationException("[ultc] " + msg);
        return result;
    }

    static void WriteCall(SerializedProperty calls, int index, Call call,
                          Dictionary<string, UnityEngine.Object> refs)
    {
        calls.InsertArrayElementAtIndex(index);
        var c = calls.GetArrayElementAtIndex(index);

        UnityEngine.Object target = null;
        if (!string.IsNullOrEmpty(call.target) && !refs.TryGetValue(call.target, out target))
            throw new Exception("call targets undeclared '" + call.target + "'");
        c.FindPropertyRelative("_Target").objectReferenceValue = target;
        c.FindPropertyRelative("_MethodName").stringValue = call.method;

        // InsertArrayElementAtIndex copies the previous element, so every field of every
        // argument must be written explicitly - a stale _Object or _String from a copied
        // neighbour is a silent, very confusing bug.
        var args = c.FindPropertyRelative("_PersistentArguments");
        args.ClearArray();
        for (int i = 0; i < call.args.Count; i++)
        {
            Arg a = call.args[i];
            args.InsertArrayElementAtIndex(i);
            var p = args.GetArrayElementAtIndex(i);
            p.FindPropertyRelative("_Type").intValue = a.t;
            p.FindPropertyRelative("_Int").intValue = a.i;
            p.FindPropertyRelative("_X").floatValue = a.x;
            p.FindPropertyRelative("_Y").floatValue = a.y;
            p.FindPropertyRelative("_Z").floatValue = a.z;
            p.FindPropertyRelative("_W").floatValue = a.w;
            p.FindPropertyRelative("_String").stringValue =
                a.t == 2 ? (a.str ?? "") : (a.s ?? "");

            UnityEngine.Object argObj = null;
            if (a.t == 13 && !string.IsNullOrEmpty(a.target)
                && !refs.TryGetValue(a.target, out argObj))
                throw new Exception("object argument references undeclared '" + a.target + "'");
            p.FindPropertyRelative("_Object").objectReferenceValue = argObj;
        }
    }

    static GameObject Resolve(GameObject root, string path)
    {
        if (string.IsNullOrEmpty(path)) return root;
        Transform t = root.transform.Find(path);
        return t == null ? null : t.gameObject;
    }

    static Type FindType(string name)
    {
        Type t = Type.GetType(name);
        if (t != null) return t;
        foreach (Assembly asm in AppDomain.CurrentDomain.GetAssemblies())
        {
            t = asm.GetType(name);
            if (t != null) return t;
        }
        return null;
    }
}
