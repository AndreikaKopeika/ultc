// Runs ultc on a script without blocking the editor, remembers which prefab a script belongs to,
// and compiles scripts again when they are saved.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using UnityEditor;
using UnityEditor.AssetImporters;
using UnityEngine;
using Debug = UnityEngine.Debug;

/// <summary>Lets Unity show .ult files as text.</summary>
[ScriptedImporter(1, "ult")]
public class UltImporter : ScriptedImporter
{
    public override void OnImportAsset(AssetImportContext ctx)
    {
        var text = new TextAsset(File.ReadAllText(ctx.assetPath));
        ctx.AddObjectToAsset("text", text);
        ctx.SetMainObject(text);
    }
}

/// <summary>What is remembered about a script: in its .meta file inside the project, in EditorPrefs outside.</summary>
[Serializable]
public class UltcSettings
{
    [Serializable]
    public class Value
    {
        public string name, text;
    }

    public string prefab = "";
    public bool onSave;                             // compile and apply when the file changes
    public int level = 2;                           // -O of the command line
    public List<Value> values = new List<Value>();  // constants declared with "expose" that were changed here

    const string Prefix = "{\"ultcSource\":";

    public static bool TryLoad(string path, out UltcSettings settings)
    {
        string asset = UltcBuild.AssetPath(path);
        string data = asset == null ? EditorPrefs.GetString("ultc.settings." + path, "") : AssetImporter.GetAtPath(asset)?.userData ?? "";
        bool found = data.StartsWith(Prefix);
        settings = found ? JsonUtility.FromJson<UltcSettings>(data.Substring(Prefix.Length, data.Length - Prefix.Length - 1)) : new UltcSettings();
        return found;
    }

    public void Save(string path)
    {
        string data = Prefix + JsonUtility.ToJson(this) + "}", asset = UltcBuild.AssetPath(path);
        if (asset == null) { EditorPrefs.SetString("ultc.settings." + path, data); return; }
        var importer = AssetImporter.GetAtPath(asset);
        if (importer == null || importer.userData == data) return;
        importer.userData = data;
        EditorUtility.SetDirty(importer);
        AssetDatabase.WriteImportSettingsIfDirty(asset);
    }
}

public static class UltcBuild
{
    public static readonly string[] Extensions = { ".ult", ".py", ".js", ".cs", ".rs" };

#pragma warning disable 0649    // assigned by JsonUtility
    [Serializable]
    public class Report
    {
        public string version;
        public bool ok;
        public List<Problem> diagnostics = new List<Problem>();
        public List<Exposed> exposed = new List<Exposed>();
        public List<Cost> costs = new List<Cost>();
        public List<LineCost> lines = new List<LineCost>();
        public UltEventCompiler.Plan plan;
    }

    [Serializable]
    public class Problem
    {
        public string severity, message;
        public int line, col, length;
    }

    [Serializable]
    public class Exposed
    {
        public string name, type, text;             // text: the value in the script
        public int line;
    }

    [Serializable]
    public class Cost
    {
        public string target, @event, field;
        public int always, most;
        public bool loops;
    }

    [Serializable]
    public class LineCost
    {
        public int line, calls;
    }
#pragma warning restore 0649

    // -- where things are

    public static string Python
    {
        get
        {
            string path = EditorPrefs.GetString("ultc.python", "");
            return path != "" ? path : FindPython();
        }
        set { EditorPrefs.SetString("ultc.python", value); }
    }

    public static string Script
    {
        get
        {
            string path = EditorPrefs.GetString("ultc.script", "");
            if (path != "" && File.Exists(path)) return path;
            path = FindScript();
            if (path != "") EditorPrefs.SetString("ultc.script", path);
            return path;
        }
        set { EditorPrefs.SetString("ultc.script", value); }
    }

    static string FindPython()
    {
        bool windows = Application.platform == RuntimePlatform.WindowsEditor;
        foreach (string name in windows ? new[] { "python.exe", "py.exe" } : new[] { "python3", "python" })
            foreach (string folder in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator))
            {
                if (folder.Trim() == "" || folder.Contains("WindowsApps")) continue;    // opens the store
                string path = Path.Combine(folder.Trim(), name);
                if (File.Exists(path)) return path;
            }
        return windows ? "python" : "python3";
    }

    static string FindScript()
    {
        foreach (string guid in AssetDatabase.FindAssets("UltcBuild t:MonoScript"))
        {
            var folder = Directory.GetParent(Path.GetFullPath(AssetDatabase.GUIDToAssetPath(guid)));
            for (int up = 0; up < 3 && folder != null; up++, folder = folder.Parent)
            {
                string path = Path.Combine(folder.FullName, "ultc.py");
                if (File.Exists(path)) return path;
            }
        }
        return "";
    }

    /// <summary>Path from the project folder, or null for a file outside of Assets.</summary>
    public static string AssetPath(string path)
    {
        if (string.IsNullOrEmpty(path)) return null;
        string root = Path.GetFullPath(Application.dataPath).Replace('\\', '/');
        string full = Path.GetFullPath(path).Replace('\\', '/');
        return full.StartsWith(root + "/", StringComparison.OrdinalIgnoreCase) ? "Assets" + full.Substring(root.Length) : null;
    }

    // -- running

    /// <summary>Compiles in the background. The task never throws: a failure to run is a problem in the report.</summary>
    public static Task<Report> Compile(string source, UltcSettings settings)
    {
        string script = Script;
        if (script == "") return Task.FromResult(Failed("ultc.py was not found; set its path under Tools"));
        var arguments = new List<string> { script, source, "--json", "-O", settings.level.ToString() };
        if (settings.prefab != "") arguments.AddRange(new[] { "-p", settings.prefab });
        foreach (var v in settings.values) arguments.AddRange(new[] { "--set", v.name + "=" + v.text });
        var info = new ProcessStartInfo(Python, string.Join(" ", arguments.Select(Quote)))
        {
            RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false, CreateNoWindow = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8,
        };
        info.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        return Task.Run(() => Run(info));
    }

    static Report Run(ProcessStartInfo info)
    {
        try
        {
            using (var process = Process.Start(info))
            {
                var errors = process.StandardError.ReadToEndAsync();
                string output = process.StandardOutput.ReadToEnd();
                process.WaitForExit();
                if (output.StartsWith("{")) return JsonUtility.FromJson<Report>(output);
                return Failed(errors.Result.Trim() == "" ? "ultc printed nothing" : errors.Result.Trim());
            }
        }
        catch (Exception e)
        {
            return Failed("cannot run " + info.FileName + ": " + e.Message);
        }
    }

    static Report Failed(string message)
    {
        return new Report { diagnostics = { new Problem { severity = "error", message = message } } };
    }

    static string Quote(string s)
    {
        int slashes = s.Length - s.TrimEnd('\\').Length;
        return "\"" + s.Replace("\"", "\\\"") + new string('\\', slashes) + "\"";
    }

    /// <summary>Writes the plan of a report into its prefab and keeps it for "Re-apply Last Plan".</summary>
    public static UltEventCompiler.ApplyResult Apply(string source, Report report)
    {
        Directory.CreateDirectory("Library/ultc");
        string path = Path.GetFullPath("Library/ultc/" + Path.GetFileName(source) + ".json");
        File.WriteAllText(path, JsonUtility.ToJson(report.plan));
        UltEventCompiler.SetLastPlan(path);
        return UltEventCompiler.ApplyPlan(report.plan);
    }

    /// <summary>Compiles and applies a script the way it was set up in the window.</summary>
    public static async void CompileAndApply(string source, UltcSettings settings)
    {
        var report = await Compile(source, settings);
        var context = AssetDatabase.LoadAssetAtPath<UnityEngine.Object>(AssetPath(source) ?? "");
        foreach (var p in report.diagnostics)
        {
            string message = source + ":" + p.line + ": " + p.message;
            if (p.severity == "error") Debug.LogError("[ultc] " + message, context);
            else Debug.LogWarning("[ultc] " + message, context);
        }
        if (report.ok) Apply(source, report);
    }

    class OnSave : AssetPostprocessor
    {
        static readonly Dictionary<string, DateTime> compiled = new Dictionary<string, DateTime>();

        static void OnPostprocessAllAssets(string[] imported, string[] deleted, string[] moved, string[] movedFrom)
        {
            foreach (string path in imported)
            {
                if (!Extensions.Contains(Path.GetExtension(path)) || !UltcSettings.TryLoad(path, out var settings) || !settings.onSave) continue;
                var saved = File.GetLastWriteTimeUtc(path);
                if (compiled.TryGetValue(path, out var last) && last == saved) continue;    // only its settings changed
                compiled[path] = saved;
                EditorApplication.delayCall += () => CompileAndApply(path, settings);
            }
        }
    }
}
