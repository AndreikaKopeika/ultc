// Writes a plan compiled by ultc into a prefab or a scene object.
//
// From a build script:
//     UltEventCompiler.ApplyPlan("Assets/Plane.json", throwOnError: true);
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using UnityEditor;
using UnityEditor.Callbacks;
using UnityEngine;

public static class UltEventCompiler
{
    /// <summary>Child of the prefab root that holds everything ultc generates. Rebuilt on every apply.</summary>
    public const string GenRoot = "__ultc";
    const string LastPlanKey = "UltEventCompiler.LastPlan";

    public sealed class ApplyResult
    {
        public bool Success;
        public string Error = "";
        public int Blocks, Calls, GeneratedObjects, BindingsChecked;
        public readonly List<string> BrokenBindings = new List<string>();
    }

#pragma warning disable 0649    // assigned by JsonUtility
    [Serializable]
    public class Plan
    {
        public string version, prefab;
        public List<Target> targets = new List<Target>();
        public List<GenObject> objects = new List<GenObject>();
        public List<State> states = new List<State>();
        public List<EventBlock> events = new List<EventBlock>();
    }

    [Serializable]
    public class Target
    {
        public string name;
        public string path;         // "" is the root
        public string component;    // "" is the GameObject
    }

    [Serializable]
    public class GenObject
    {
        public string name, path, component;
        public bool active;
        public float x, y, z;       // localPosition
        public float rx, ry, rz;    // localEulerAngles
        public float delay;
        public bool named;          // the object's name is a text variable; label is its value
        public string label;
        public string value;        // target stored in an object variable
    }

    [Serializable]
    public class State
    {
        public string name, type, target;
    }

    [Serializable]
    public class EventBlock
    {
        public string target, component, field;
        public List<Call> calls = new List<Call>();
    }

    [Serializable]
    public class Call
    {
        public string target;       // empty for a static method
        public string method;       // "Name", or "<assembly-qualified type>.Name"
        public int line;
        public List<Arg> args = new List<Arg>();
    }

    [Serializable]
    public class Arg
    {
        public int t;               // PersistentArgumentType
        public int i;
        public float x, y, z, w;
        public string s;            // type name
        public string str;
        public string target;
    }

    [Serializable]
    class Written
    {
        public List<string> ultc = new List<string>();
    }
#pragma warning restore 0649

    // -- menu

    [MenuItem("Tools/UltEvents/Apply Plan...")]
    public static void ApplyPlanDialog()
    {
        string last = EditorPrefs.GetString(LastPlanKey, Application.dataPath);
        string path = EditorUtility.OpenFilePanel("ultc plan", Path.GetDirectoryName(last), "json");
        if (!string.IsNullOrEmpty(path)) ApplyPlan(path);
    }

    [MenuItem("Tools/UltEvents/Re-apply Last Plan %#u")]
    public static void ReapplyLast()
    {
        string path = EditorPrefs.GetString(LastPlanKey, "");
        if (File.Exists(path)) ApplyPlan(path);
        else Debug.LogError("[ultc] no plan has been applied yet");
    }

    [MenuItem("Tools/UltEvents/Validate Selected Bindings")]
    public static void ValidateSelected()
    {
        var go = Selection.activeGameObject;
        if (go == null) { Debug.LogError("[ultc] select a prefab or an object first"); return; }
        var broken = ValidateBindings(go, out int total);
        if (broken.Count == 0) Debug.Log("[ultc] " + go.name + ": all " + total + " calls bind", go);
        else Debug.LogError("[ultc] " + go.name + ": " + broken.Count + " of " + total + " calls do not bind\n" + string.Join("\n", broken), go);
    }

    // -- applying

    public static void SetLastPlan(string planPath)
    {
        if (!string.IsNullOrEmpty(planPath)) EditorPrefs.SetString(LastPlanKey, planPath);
    }

    public static void Apply(string planPath)
    {
        ApplyPlan(planPath);
    }

    public static ApplyResult ApplyPlan(string planPath, bool throwOnError = false, bool validateBindings = true)
    {
        try
        {
            var plan = JsonUtility.FromJson<Plan>(File.ReadAllText(planPath));
            SetLastPlan(planPath);
            return ApplyPlan(plan, throwOnError, validateBindings);
        }
        catch (Exception e) when (e is IOException || e is ArgumentException)
        {
            return Fail(new ApplyResult(), "cannot read " + planPath + ": " + e.Message, throwOnError);
        }
    }

    /// <summary>Applies to the prefab the plan names, or to the selected scene object when it names none.</summary>
    public static ApplyResult ApplyPlan(Plan plan, bool throwOnError = false, bool validateBindings = true)
    {
        var result = new ApplyResult();
        if (plan == null || plan.events.Count == 0) return Fail(result, "the plan has no events", throwOnError);

        if (string.IsNullOrEmpty(plan.prefab))
        {
            var selected = Selection.activeGameObject;
            if (selected == null) return Fail(result, "the plan names no prefab, and nothing is selected", throwOnError);
            if (PrefabUtility.IsPartOfPrefabAsset(selected)) plan.prefab = AssetDatabase.GetAssetPath(selected);
            else
            {
                if (!Application.isPlaying) Undo.RegisterFullObjectHierarchyUndo(selected, "Apply ultc plan");
                try { Write(selected, plan, null, result, validateBindings); }
                catch (Exception e) { return Fail(result, e.Message, throwOnError); }
                return Done(result, selected.name, selected);
            }
        }

        if (AssetDatabase.LoadAssetAtPath<GameObject>(plan.prefab) == null)
            return Fail(result, "there is no prefab at " + plan.prefab, throwOnError);
        var importer = AssetImporter.GetAtPath(plan.prefab);
        var written = ReadWritten(importer);
        var root = PrefabUtility.LoadPrefabContents(plan.prefab);
        try
        {
            Write(root, plan, written, result, validateBindings);
            PrefabUtility.SaveAsPrefabAsset(root, plan.prefab);
        }
        catch (Exception e)
        {
            return Fail(result, e.Message, throwOnError);
        }
        finally
        {
            PrefabUtility.UnloadPrefabContents(root);
        }
        string data = JsonUtility.ToJson(written);
        if (importer.userData != data)
        {
            importer.userData = data;
            importer.SaveAndReimport();
        }
        return Done(result, plan.prefab, AssetDatabase.LoadAssetAtPath<GameObject>(plan.prefab));
    }

    static ApplyResult Done(ApplyResult result, string where, UnityEngine.Object context)
    {
        result.Success = true;
        if (result.BrokenBindings.Count > 0)
            Debug.LogError("[ultc] " + result.BrokenBindings.Count + " calls in " + where + " do not bind:\n" + string.Join("\n", result.BrokenBindings), context);
        else
            Debug.Log("[ultc] " + where + ": " + result.Calls + " calls in " + result.Blocks + " lists", context);
        return result;
    }

    static ApplyResult Fail(ApplyResult result, string message, bool throwOnError)
    {
        result.Error = message;
        if (throwOnError) throw new InvalidOperationException("[ultc] " + message);
        Debug.LogError("[ultc] " + message);
        return result;
    }

    /// <summary>
    /// The importer of the prefab remembers which events ultc filled, so that an event removed from the
    /// source is emptied as well. Data that something else keeps there is left alone.
    /// </summary>
    static Written ReadWritten(AssetImporter importer)
    {
        if (importer.userData.StartsWith("{\"ultc\":")) return JsonUtility.FromJson<Written>(importer.userData);
        if (string.IsNullOrEmpty(importer.userData)) return new Written();
        return null;
    }

    static void Write(GameObject root, Plan plan, Written written, ApplyResult result, bool validate)
    {
        var problems = new List<string>();
        var objects = new Dictionary<string, GameObject>();
        foreach (var t in plan.targets)
        {
            if (t.path.StartsWith(GenRoot + "/")) continue;
            var go = Resolve(root, t.path, problems, "use " + t.name + " \"" + t.path + "\"");
            if (go != null) objects[t.name] = go;
        }
        foreach (var name in plan.objects.Select(o => o.component).Concat(plan.events.Select(b => b.component)).Distinct())
            if (!string.IsNullOrEmpty(name) && FindType(name) == null) problems.Add("this project has no type " + name);
        Throw(problems);

        var made = Generate(root, plan);
        foreach (var t in plan.targets)
            if (made.TryGetValue(t.path, out var go)) objects[t.name] = go;

        foreach (var b in plan.events)
        {
            var type = FindType(b.component);
            if (objects[b.target].GetComponent(type) != null) continue;
            if (type.Namespace == "UltEvents") objects[b.target].AddComponent(type);
            else problems.Add("\"" + b.target + "\" has no " + type.Name + ", which event " + b.field + " needs");
        }
        var refs = new Dictionary<string, UnityEngine.Object>();
        foreach (var t in plan.targets)
        {
            var go = objects[t.name];
            if (string.IsNullOrEmpty(t.component)) { refs[t.name] = go; continue; }
            var type = FindType(t.component);
            var component = type == null ? null : go.GetComponent(type);
            if (component != null) refs[t.name] = component;
            else problems.Add("use " + t.name + " \"" + t.path + "\": " + (type == null ? "this project has no type " : "the object has no ") + t.component);
        }
        Throw(problems);

        foreach (var o in plan.objects)
            if (!string.IsNullOrEmpty(o.value)) SetField(made[o.path].GetComponent(FindType(o.component)), "m_InteractorSource", refs[o.value]);

        if (written != null)
        {
            foreach (string id in written.ultc) Clear(root, id);
            written.ultc.Clear();
        }
        foreach (var b in plan.events)
        {
            var component = objects[b.target].GetComponent(FindType(b.component));
            var calls = CallsOf(component, b.field);
            calls.Clear();
            foreach (var c in b.calls) calls.Add(MakeCall(c, refs));
            EditorUtility.SetDirty(component);
            if (PrefabUtility.IsPartOfPrefabInstance(component)) PrefabUtility.RecordPrefabInstancePropertyModifications(component);
            string path = plan.targets.First(t => t.name == b.target).path;
            if (written != null && !path.StartsWith(GenRoot + "/")) written.ultc.Add(path + "|" + b.component + "|" + b.field);
            result.Calls += b.calls.Count;
        }
        result.Blocks = plan.events.Count;
        result.GeneratedObjects = plan.objects.Count;
        if (validate)
        {
            result.BrokenBindings.AddRange(ValidateBindings(root, out int total));
            result.BindingsChecked = total;
        }
    }

    static void Throw(List<string> problems)
    {
        if (problems.Count > 0) throw new Exception(string.Join("\n", problems.Distinct()));
    }

    /// <summary>The generated objects by path. A timer is called by another name than its object has.</summary>
    static Dictionary<string, GameObject> Generate(GameObject root, Plan plan)
    {
        var made = new Dictionary<string, GameObject>();
        var old = root.transform.Find(GenRoot);
        if (old != null) UnityEngine.Object.DestroyImmediate(old.gameObject);
        if (plan.objects.Count == 0) return made;
        var holder = new GameObject(GenRoot);
        holder.transform.SetParent(root.transform, false);
        foreach (var o in plan.objects)
        {
            var go = new GameObject(o.named ? o.label ?? "" : o.name);
            go.SetActive(false);        // LifeCycleEvents would run as soon as it is added
            go.transform.SetParent(holder.transform, false);
            go.transform.localPosition = new Vector3(o.x, o.y, o.z);
            go.transform.localRotation = Quaternion.Euler(o.rx, o.ry, o.rz);
            if (!string.IsNullOrEmpty(o.component))
            {
                var component = go.AddComponent(FindType(o.component));
                if (o.component == "UltEvents.DelayedUltEventHolder") SetField(component, "_Delay", o.delay);
            }
            go.SetActive(o.active);
            made[o.path] = go;
        }
        return made;
    }

    static GameObject Resolve(GameObject root, string path, List<string> problems, string where)
    {
        var t = root.transform;
        if (string.IsNullOrEmpty(path)) return root;
        foreach (string part in path.Split('/'))
        {
            var found = t.Cast<Transform>().Where(c => c.name == part).ToList();
            if (found.Count == 0)
            {
                var names = t.Cast<Transform>().Select(c => c.name).Take(8);
                problems.Add(where + ": \"" + t.name + "\" has no child \"" + part + "\"" + (t.childCount > 0 ? "; it has " + string.Join(", ", names) : ""));
                return null;
            }
            if (found.Count > 1)
            {
                problems.Add(where + ": \"" + t.name + "\" has " + found.Count + " children named \"" + part + "\"; rename them so that the path is unique");
                return null;
            }
            t = found[0];
        }
        return t.gameObject;
    }

    static void Clear(GameObject root, string id)
    {
        var parts = id.Split('|');
        var t = parts[0] == "" ? root.transform : root.transform.Find(parts[0]);
        var type = FindType(parts[1]);
        var component = t == null || type == null ? null : t.GetComponent(type);
        if (component == null) return;
        CallsOf(component, parts[2]).Clear();
        EditorUtility.SetDirty(component);
    }

    // -- UltEvents, reached by reflection so that this file needs no assembly reference

    const BindingFlags Instance = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance;
    static readonly Dictionary<string, Type> types = new Dictionary<string, Type>();
    static readonly Dictionary<(Type, string), FieldInfo> fields = new Dictionary<(Type, string), FieldInfo>();

    public static Type FindType(string name)
    {
        if (types.TryGetValue(name, out var type)) return type;
        type = Type.GetType(name);
        if (type == null)
            foreach (var assembly in AppDomain.CurrentDomain.GetAssemblies())
                if ((type = assembly.GetType(name)) != null) break;
        return types[name] = type;
    }

    static FieldInfo Field(Type type, string name)
    {
        if (fields.TryGetValue((type, name), out var field)) return field;
        for (var t = type; t != null && field == null; t = t.BaseType) field = t.GetField(name, Instance | BindingFlags.DeclaredOnly);
        return fields[(type, name)] = field;
    }

    static void SetField(object on, string name, object value)
    {
        var field = Field(on.GetType(), name);
        if (field == null) throw new Exception(on.GetType().Name + " has no field " + name);
        field.SetValue(on, value);
    }

    static IList CallsOf(Component component, string eventField)
    {
        var field = Field(component.GetType(), eventField);
        if (field == null) throw new Exception(component.GetType().Name + " has no field " + eventField);
        object e = field.GetValue(component);
        if (e == null) field.SetValue(component, e = Activator.CreateInstance(field.FieldType));
        var list = Field(field.FieldType, "_PersistentCalls");
        if (list == null) throw new Exception(component.GetType().Name + "." + eventField + " is not an UltEvent");
        var calls = (IList)list.GetValue(e);
        if (calls == null) list.SetValue(e, calls = (IList)Activator.CreateInstance(list.FieldType));
        return calls;
    }

    static object MakeCall(Call call, Dictionary<string, UnityEngine.Object> refs)
    {
        var argType = FindType("UltEvents.PersistentArgument");
        var kind = FindType("UltEvents.PersistentArgumentType");
        var args = Array.CreateInstance(argType, call.args.Count);
        for (int n = 0; n < args.Length; n++)
        {
            var a = call.args[n];
            object made = Activator.CreateInstance(argType, true);
            SetField(made, "_Type", Enum.ToObject(kind, a.t));
            SetField(made, "_Int", a.i);
            SetField(made, "_X", a.x);
            SetField(made, "_Y", a.y);
            SetField(made, "_Z", a.z);
            SetField(made, "_W", a.w);
            SetField(made, "_String", (a.t == 2 ? a.str : a.s) ?? "");
            if (!string.IsNullOrEmpty(a.target)) SetField(made, "_Object", refs[a.target]);
            args.SetValue(made, n);
        }
        object result = Activator.CreateInstance(FindType("UltEvents.PersistentCall"), true);
        SetField(result, "_Target", string.IsNullOrEmpty(call.target) ? null : refs[call.target]);
        SetField(result, "_MethodName", call.method);
        SetField(result, "_PersistentArguments", args);
        return result;
    }

    // -- checking

    /// <summary>Asks UltEvents to find the method of every call below root; returns the ones it cannot find.</summary>
    public static List<string> ValidateBindings(GameObject root, out int totalChecked)
    {
        var broken = new List<string>();
        int total = 0;
        ForEachCall(root, (component, field, call) =>
        {
            total++;
            string method = (string)Field(call.GetType(), "_MethodName").GetValue(call);
            if (method == InGameSetter && FindType(SetterType)?.GetMethod("ArrayItemSetter1", Instance | BindingFlags.Static) == null) return;
            if (call.GetType().GetMethod("GetMethodSafe", Instance).Invoke(call, null) != null) return;
            var target = Field(call.GetType(), "_Target").GetValue(call) as UnityEngine.Object;
            broken.Add(PathOf(root.transform, component.transform) + " " + component.GetType().Name + "." + field + ": "
                       + (target != null ? target.GetType().Name + "." : "") + method);
        });
        totalChecked = total;
        return broken;
    }

    static void ForEachCall(GameObject root, Action<Component, string, object> visit)
    {
        var eventBase = FindType("UltEvents.UltEventBase");
        if (eventBase == null) return;
        foreach (var component in root.GetComponentsInChildren<MonoBehaviour>(true))
        {
            if (component == null) continue;
            for (var type = component.GetType(); type != typeof(MonoBehaviour); type = type.BaseType)
                foreach (var field in type.GetFields(Instance | BindingFlags.DeclaredOnly))
                {
                    if (!eventBase.IsAssignableFrom(field.FieldType)) continue;
                    object e = field.GetValue(component);
                    if (e == null || !(Field(field.FieldType, "_PersistentCalls").GetValue(e) is IList calls)) continue;
                    foreach (object call in calls)
                        if (call != null) visit(component, field.Name, call);
                }
        }
    }

    static string PathOf(Transform root, Transform t)
    {
        string path = t.name;
        while (t != root && (t = t.parent) != null) path = t.name + "/" + path;
        return path;
    }

    // -- Play Mode

    // Filling an argument array uses a method that the game's System.Core has and the editor's lacks.
    // The objects of a scene get a stand-in when Play Mode starts; assets keep the real one.
    const string SetterType = "System.Linq.Expressions.Interpreter.CallInstruction";
    const string InGameSetter = SetterType + ", System.Core, Version=4.0.0.0, Culture=neutral, PublicKeyToken=7cec85d7bea7798e.ArrayItemSetter1";

    [PostProcessScene]
    static void OnPostProcessScene()
    {
        if (!EditorApplication.isPlayingOrWillChangePlaymode || BuildPipeline.isBuildingPlayer) return;
        for (int n = 0; n < UnityEngine.SceneManagement.SceneManager.sceneCount; n++)
            foreach (var root in UnityEngine.SceneManagement.SceneManager.GetSceneAt(n).GetRootGameObjects()) UseEditorSetter(root);
    }

    /// <summary>Makes calls on runtime objects work in Play Mode below an object that was spawned there.</summary>
    public static void UseEditorSetter(GameObject root)
    {
        if (FindType(SetterType)?.GetMethod("ArrayItemSetter1", Instance | BindingFlags.Static) != null) return;
        string standIn = typeof(UltEventCompiler).AssemblyQualifiedName + "." + nameof(SetArrayItem);
        ForEachCall(root, (component, field, call) =>
        {
            var name = Field(call.GetType(), "_MethodName");
            if ((string)name.GetValue(call) != InGameSetter) return;
            name.SetValue(call, standIn);
            SetField(call, "_Method", null);
        });
    }

    static void SetArrayItem(Array array, int index, object value)
    {
        array.SetValue(value, index);
    }
}
