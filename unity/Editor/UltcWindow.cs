// The ultc compiler window: edit-compile-validate-apply without leaving Unity.
//
//   Tools / UltEvents / Compiler          (Ctrl+Shift+U re-applies the last plan)
//
// Runs ultc.py on a .ult source, shows the compiled graph & cost stats, hands the plan
// to UltEventCompiler.ApplyPlan, and surfaces any broken PersistentCall bindings right
// inside the window.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using UnityEditor;
using UnityEngine;
using Debug = UnityEngine.Debug;

public class UltcWindow : EditorWindow
{
    // ---- persisted settings ---------------------------------------------------------

    const string KeySource = "ultc.source";
    const string KeyPrefab = "ultc.prefab";
    const string KeyPython = "ultc.python";
    const string KeyScript = "ultc.script";

    string sourcePath = "";
    string prefabPath = "";
    string pythonPath = "";
    string scriptPath = "";

    // ---- transient state ------------------------------------------------------------

    enum Tab { Source, Graph, Stats, Log }
    Tab tab = Tab.Graph;

    string graphText = "";
    string statsText = "";
    string logText = "";
    string sourceText = "";
    string summary = "";
    string errorText = "";
    int errorLine = -1;
    bool settingsOpen;
    bool busy;
    int blocks, calls, objects, bindingsChecked, brokenBindings;

    Vector2 scrollGraph, scrollSource, scrollStats, scrollLog;
    DateTime sourceStamp;

    [MenuItem("Tools/UltEvents/Compiler")]
    public static void Open()
    {
        var w = GetWindow<UltcWindow>(false, "ultc", true);
        w.minSize = new Vector2(580, 440);
        w.Show();
    }

    void OnEnable()
    {
        sourcePath = EditorPrefs.GetString(KeySource, "");
        prefabPath = EditorPrefs.GetString(KeyPrefab, "");
        pythonPath = EditorPrefs.GetString(KeyPython, "");
        scriptPath = EditorPrefs.GetString(KeyScript, "");
        if (string.IsNullOrEmpty(pythonPath)) pythonPath = DetectPython();
        if (string.IsNullOrEmpty(scriptPath)) scriptPath = DetectScript();
        ReloadSource();
    }

    void Persist()
    {
        EditorPrefs.SetString(KeySource, sourcePath ?? "");
        EditorPrefs.SetString(KeyPrefab, prefabPath ?? "");
        EditorPrefs.SetString(KeyPython, pythonPath ?? "");
        EditorPrefs.SetString(KeyScript, scriptPath ?? "");
    }

    // =================================================================================
    //  Look
    // =================================================================================

    class Skin
    {
        public GUIStyle Header, Title, Subtitle, Pill, Card, CardTitle, Mono, MonoSmall,
                        Primary, Secondary, Path, Stat, StatLabel, TabOn, TabOff, Error;
        public Texture2D HeaderBg, CardBg, PillOk, PillErr, PillIdle, PillBusy, Line, TabBg;

        public static Color Accent { get { return Hex("4EA1FF"); } }
        public static Color Ok { get { return Hex("57C97A"); } }
        public static Color Err { get { return Hex("F0655A"); } }
        public static Color Warn { get { return Hex("E6B450"); } }
        public static bool Pro { get { return EditorGUIUtility.isProSkin; } }

        public static Color Hex(string h)
        {
            Color c;
            ColorUtility.TryParseHtmlString("#" + h, out c);
            return c;
        }

        static Texture2D Tex(Color c)
        {
            var t = new Texture2D(1, 1);
            t.SetPixel(0, 0, c);
            t.hideFlags = HideFlags.HideAndDontSave;
            t.Apply();
            return t;
        }

        static Texture2D Gradient(Color a, Color b)
        {
            var t = new Texture2D(1, 48);
            for (int y = 0; y < 48; y++) t.SetPixel(0, y, Color.Lerp(a, b, y / 47f));
            t.wrapMode = TextureWrapMode.Clamp;
            t.hideFlags = HideFlags.HideAndDontSave;
            t.Apply();
            return t;
        }

        public Skin()
        {
            Color deep = Pro ? Hex("15181D") : Hex("2B3038");
            Color deep2 = Pro ? Hex("1E2A3A") : Hex("3A4658");
            HeaderBg = Gradient(deep2, deep);
            CardBg = Tex(Pro ? Hex("2A2E35") : Hex("D9DCE1"));
            TabBg = Tex(Pro ? Hex("22262C") : Hex("C8CCD2"));
            PillOk = Tex(Ok * 0.85f);
            PillErr = Tex(Err * 0.85f);
            PillIdle = Tex(Pro ? Hex("4A5058") : Hex("8B9199"));
            PillBusy = Tex(Warn * 0.85f);
            Line = Tex(Pro ? new Color(1, 1, 1, 0.07f) : new Color(0, 0, 0, 0.10f));

            Header = new GUIStyle { normal = { background = HeaderBg } };
            Title = new GUIStyle(EditorStyles.boldLabel)
            {
                fontSize = 20, alignment = TextAnchor.MiddleLeft, richText = true,
                normal = { textColor = Color.white }
            };
            Subtitle = new GUIStyle(EditorStyles.label)
            {
                fontSize = 11, richText = true, wordWrap = false,
                normal = { textColor = new Color(1, 1, 1, 0.62f) }
            };
            Pill = new GUIStyle(EditorStyles.miniLabel)
            {
                alignment = TextAnchor.MiddleCenter, fontStyle = FontStyle.Bold,
                padding = new RectOffset(10, 10, 3, 3), fixedHeight = 20,
                normal = { textColor = Color.white }
            };
            Card = new GUIStyle
            {
                normal = { background = CardBg }, padding = new RectOffset(10, 10, 8, 8),
                margin = new RectOffset(0, 0, 4, 4)
            };
            CardTitle = new GUIStyle(EditorStyles.miniBoldLabel)
            {
                normal = { textColor = Pro ? Hex("9AA3AE") : Hex("4A525C") }
            };
            Mono = new GUIStyle(EditorStyles.label)
            {
                font = MonoFont(), fontSize = 12, richText = true, wordWrap = false,
                padding = new RectOffset(8, 8, 6, 6), alignment = TextAnchor.UpperLeft
            };
            MonoSmall = new GUIStyle(Mono) { fontSize = 11 };
            Primary = new GUIStyle(GUI.skin.button)
            {
                fontStyle = FontStyle.Bold, fixedHeight = 30, fontSize = 12
            };
            Secondary = new GUIStyle(GUI.skin.button) { fixedHeight = 30 };
            Path = new GUIStyle(EditorStyles.textField) { fontSize = 11 };
            Stat = new GUIStyle(EditorStyles.boldLabel)
            {
                fontSize = 17, alignment = TextAnchor.MiddleCenter
            };
            StatLabel = new GUIStyle(EditorStyles.miniLabel)
            {
                alignment = TextAnchor.MiddleCenter,
                normal = { textColor = Pro ? Hex("8A929C") : Hex("5A626C") }
            };
            TabOn = new GUIStyle(EditorStyles.toolbarButton) { fontStyle = FontStyle.Bold };
            TabOff = new GUIStyle(EditorStyles.toolbarButton);
            Error = new GUIStyle(EditorStyles.label)
            {
                richText = true, wordWrap = true, font = MonoFont(), fontSize = 11,
                padding = new RectOffset(10, 10, 8, 8)
            };
        }

        static Font MonoFont()
        {
            Font f = Font.CreateDynamicFontFromOSFont("Consolas", 12);
            if (f == null) f = Font.CreateDynamicFontFromOSFont("Menlo", 12);
            if (f == null) f = Font.CreateDynamicFontFromOSFont("Courier New", 12);
            return f;
        }
    }

    static Skin skin;

    // =================================================================================
    //  GUI
    // =================================================================================

    void OnGUI()
    {
        if (skin == null) skin = new Skin();

        DrawHeader();
        DrawConfig();
        DrawActions();
        if (!string.IsNullOrEmpty(errorText)) DrawError();
        DrawTabs();
        DrawBody();
        DrawFooter();
        HandleDragAndDrop();
    }

    void DrawHeader()
    {
        Rect r = GUILayoutUtility.GetRect(0, 54, GUILayout.ExpandWidth(true));
        if (Event.current.type == EventType.Repaint)
            GUI.DrawTexture(r, skin.HeaderBg, ScaleMode.StretchToFill);

        var pad = new Rect(r.x + 14, r.y, r.width - 28, r.height);
        GUI.Label(new Rect(pad.x, pad.y + 5, 260, 26),
                  "ultc  <color=#4EA1FF>/</color>  UltEvents", skin.Title);
        GUI.Label(new Rect(pad.x, pad.y + 29, pad.width - 140, 18),
                  Path.GetFileName(sourcePath ?? "") == ""
                      ? "no source selected"
                      : Path.GetFileName(sourcePath) + "  ->  " +
                        (string.IsNullOrEmpty(prefabPath) ? "scene selection"
                                                          : Path.GetFileName(prefabPath)),
                  skin.Subtitle);

        string label;
        Texture2D bg;
        if (busy) { label = "COMPILING"; bg = skin.PillBusy; }
        else if (!string.IsNullOrEmpty(errorText) || brokenBindings > 0) { label = "ERROR"; bg = skin.PillErr; }
        else if (blocks > 0) { label = "READY"; bg = skin.PillOk; }
        else { label = "IDLE"; bg = skin.PillIdle; }

        var pill = new Rect(pad.x + pad.width - 96, pad.y + 17, 96, 20);
        if (Event.current.type == EventType.Repaint)
            GUI.DrawTexture(pill, bg, ScaleMode.StretchToFill);
        GUI.Label(pill, label, skin.Pill);
    }

    void DrawConfig()
    {
        EditorGUILayout.BeginVertical(skin.Card);

        EditorGUILayout.BeginHorizontal();
        GUILayout.Label("Source", skin.CardTitle, GUILayout.Width(52));
        string newSource = EditorGUILayout.TextField(sourcePath, skin.Path);
        if (newSource != sourcePath) { sourcePath = newSource; ReloadSource(); Persist(); }
        if (GUILayout.Button("Browse", EditorStyles.miniButton, GUILayout.Width(58)))
        {
            string p = EditorUtility.OpenFilePanel("ultc source", ProjectRoot(), "ult");
            if (!string.IsNullOrEmpty(p)) { sourcePath = p; ReloadSource(); Persist(); }
        }
        if (GUILayout.Button("New", EditorStyles.miniButton, GUILayout.Width(42)))
            NewFromTemplate();
        EditorGUILayout.EndHorizontal();

        EditorGUILayout.BeginHorizontal();
        GUILayout.Label("Prefab", skin.CardTitle, GUILayout.Width(52));
        GameObject prefab = string.IsNullOrEmpty(prefabPath)
            ? null : AssetDatabase.LoadAssetAtPath<GameObject>(prefabPath);
        GameObject picked = (GameObject)EditorGUILayout.ObjectField(
            prefab, typeof(GameObject), false);
        if (picked != prefab)
        {
            prefabPath = picked == null ? "" : AssetDatabase.GetAssetPath(picked);
            Persist();
        }
        GUILayout.Label(string.IsNullOrEmpty(prefabPath)
                            ? "applies to the selected scene object"
                            : "applies to the prefab asset",
                        EditorStyles.miniLabel, GUILayout.Width(200));
        EditorGUILayout.EndHorizontal();

        settingsOpen = EditorGUILayout.Foldout(settingsOpen, "Tooling", true);
        if (settingsOpen)
        {
            EditorGUI.indentLevel++;
            string np = EditorGUILayout.TextField("Python", pythonPath);
            string sp = EditorGUILayout.TextField("ultc.py", scriptPath);
            if (np != pythonPath || sp != scriptPath)
            {
                pythonPath = np; scriptPath = sp; Persist();
            }
            EditorGUILayout.LabelField(" ", "Ctrl+Shift+U re-applies the last plan",
                                       EditorStyles.miniLabel);
            EditorGUI.indentLevel--;
        }
        EditorGUILayout.EndVertical();
    }

    void DrawActions()
    {
        EditorGUILayout.BeginHorizontal();
        bool can = File.Exists(sourcePath ?? "") && File.Exists(scriptPath ?? "");

        GUI.backgroundColor = can ? Skin.Accent : Color.gray;
        EditorGUI.BeginDisabledGroup(!can || busy);
        if (GUILayout.Button("Compile & Apply", skin.Primary)) Run(true);
        EditorGUI.EndDisabledGroup();
        GUI.backgroundColor = Color.white;

        EditorGUI.BeginDisabledGroup(!can || busy);
        if (GUILayout.Button("Compile", skin.Secondary, GUILayout.Width(84))) Run(false);
        EditorGUI.EndDisabledGroup();

        EditorGUI.BeginDisabledGroup(!File.Exists(PlanPath()));
        if (GUILayout.Button("Apply plan", skin.Secondary, GUILayout.Width(84)))
            ApplyAndReport(PlanPath());
        EditorGUI.EndDisabledGroup();

        EditorGUI.BeginDisabledGroup(!File.Exists(sourcePath ?? ""));
        if (GUILayout.Button("Edit", skin.Secondary, GUILayout.Width(52)))
            OpenSource(-1);
        EditorGUI.EndDisabledGroup();
        EditorGUILayout.EndHorizontal();
    }

    void DrawError()
    {
        Rect r = GUILayoutUtility.GetRect(0, 0, GUILayout.ExpandWidth(true));
        EditorGUILayout.BeginVertical();
        Color old = GUI.backgroundColor;
        GUI.backgroundColor = Skin.Err;
        EditorGUILayout.BeginVertical(skin.Card);
        GUI.backgroundColor = old;
        GUILayout.Label("<b>error</b>\n" + Escape(errorText), skin.Error);
        if (errorLine > 0 && GUILayout.Button("Open at line " + errorLine,
                                              EditorStyles.miniButton, GUILayout.Width(140)))
            OpenSource(errorLine);
        EditorGUILayout.EndVertical();
        EditorGUILayout.EndVertical();
        GUI.enabled = true;
        if (r.height > 0) { }
    }

    void DrawTabs()
    {
        EditorGUILayout.BeginHorizontal(EditorStyles.toolbar);
        foreach (Tab t in new[] { Tab.Graph, Tab.Source, Tab.Stats, Tab.Log })
        {
            bool on = tab == t;
            if (on) GUI.backgroundColor = Skin.Accent * 0.8f;
            if (GUILayout.Toggle(on, t.ToString(), on ? skin.TabOn : skin.TabOff,
                                 GUILayout.Width(76)) != on)
                tab = t;
            GUI.backgroundColor = Color.white;
        }
        GUILayout.FlexibleSpace();
        if (tab == Tab.Graph && !string.IsNullOrEmpty(graphText)
            && GUILayout.Button("Copy", EditorStyles.toolbarButton, GUILayout.Width(50)))
            EditorGUIUtility.systemCopyBuffer = graphText;
        EditorGUILayout.EndHorizontal();
    }

    void DrawBody()
    {
        switch (tab)
        {
            case Tab.Graph:
                scrollGraph = Body(scrollGraph, ColorGraph(graphText),
                                   "Compile to see the generated call graph.");
                break;
            case Tab.Source:
                scrollSource = Body(scrollSource, ColorSource(sourceText),
                                    "Pick a .ult file above.");
                break;
            case Tab.Stats:
                scrollStats = Body(scrollStats, ColorGraph(statsText),
                                   "Compile to see per-block call counts and hotspots.");
                break;
            default:
                scrollLog = Body(scrollLog, Escape(logText), "Nothing logged yet.");
                break;
        }
    }

    Vector2 Body(Vector2 scroll, string text, string empty)
    {
        scroll = EditorGUILayout.BeginScrollView(scroll, GUILayout.ExpandHeight(true));
        if (string.IsNullOrEmpty(text))
        {
            GUILayout.Space(24);
            var s = new GUIStyle(EditorStyles.centeredGreyMiniLabel) { fontSize = 12 };
            GUILayout.Label(empty, s);
        }
        else
        {
            EditorGUILayout.SelectableLabel(text, skin.Mono,
                GUILayout.ExpandWidth(true), GUILayout.ExpandHeight(true),
                GUILayout.MinHeight(skin.Mono.CalcHeight(new GUIContent(text), position.width - 30)));
        }
        EditorGUILayout.EndScrollView();
        return scroll;
    }

    void DrawFooter()
    {
        Rect line = GUILayoutUtility.GetRect(0, 1, GUILayout.ExpandWidth(true));
        if (Event.current.type == EventType.Repaint)
            GUI.DrawTexture(line, skin.Line, ScaleMode.StretchToFill);

        EditorGUILayout.BeginHorizontal(GUILayout.Height(38));
        StatCell(blocks.ToString(), "blocks");
        StatCell(calls.ToString(), "calls");
        StatCell(objects.ToString(), "generated");
        if (bindingsChecked > 0)
            StatCell(brokenBindings == 0 ? "OK" : brokenBindings.ToString(),
                     brokenBindings == 0 ? "bindings" : "broken");
        GUILayout.FlexibleSpace();
        var s = new GUIStyle(EditorStyles.miniLabel)
        {
            alignment = TextAnchor.MiddleRight, richText = true
        };
        GUILayout.Label(string.IsNullOrEmpty(summary) ? "" : Escape(summary), s,
                        GUILayout.Height(38));
        GUILayout.Space(8);
        EditorGUILayout.EndHorizontal();
    }

    void StatCell(string value, string label)
    {
        EditorGUILayout.BeginVertical(GUILayout.Width(72), GUILayout.Height(38));
        GUILayout.Space(2);
        GUILayout.Label(value, skin.Stat);
        GUILayout.Label(label, skin.StatLabel);
        EditorGUILayout.EndVertical();
    }

    void HandleDragAndDrop()
    {
        Event e = Event.current;
        if (e.type != EventType.DragUpdated && e.type != EventType.DragPerform) return;
        bool ult = DragAndDrop.paths != null && DragAndDrop.paths.Length > 0
                   && DragAndDrop.paths[0].EndsWith(".ult");
        DragAndDrop.visualMode = ult ? DragAndDropVisualMode.Copy
                                     : DragAndDropVisualMode.Rejected;
        if (e.type == EventType.DragPerform && ult)
        {
            DragAndDrop.AcceptDrag();
            sourcePath = Path.GetFullPath(DragAndDrop.paths[0]);
            ReloadSource();
            Persist();
            e.Use();
        }
    }

    // =================================================================================
    //  Running the compiler
    // =================================================================================

    string PlanPath()
    {
        if (string.IsNullOrEmpty(sourcePath)) return "";
        return Path.ChangeExtension(sourcePath, ".json");
    }

    void Run(bool apply)
    {
        ReloadSource();
        errorText = ""; errorLine = -1; summary = ""; graphText = ""; statsText = "";
        blocks = calls = objects = bindingsChecked = brokenBindings = 0;
        busy = true;
        Repaint();

        string stdout, stderr;
        int code;
        try
        {
            var args = new StringBuilder();
            args.Append('"').Append(scriptPath).Append('"');
            args.Append(" \"").Append(sourcePath).Append('"');
            args.Append(" -o \"").Append(PlanPath()).Append('"');
            args.Append(" --warnings");
            if (!string.IsNullOrEmpty(prefabPath))
                args.Append(" -p \"").Append(prefabPath).Append('"');
            code = Exec(pythonPath, args.ToString(), out stdout, out stderr);
        }
        catch (Exception e)
        {
            busy = false;
            errorText = "could not start python (" + pythonPath + "): " + e.Message;
            logText = errorText;
            tab = Tab.Log;
            return;
        }
        busy = false;
        logText = (stdout ?? "") + (string.IsNullOrEmpty(stderr) ? "" : "\n" + stderr);

        if (code != 0)
        {
            errorText = string.IsNullOrEmpty(stderr) ? stdout : stderr;
            var m = Regex.Match(errorText ?? "", @"line (\d+)");
            if (m.Success) int.TryParse(m.Groups[1].Value, out errorLine);
            tab = Tab.Log;
            Repaint();
            return;
        }

        graphText = stdout ?? "";
        ParseSummary(graphText);

        // Fetch cost breakdown for the Stats tab (fast, write-nothing --check --stats)
        try
        {
            string sOut, sErr;
            var sArgs = string.Format("\"{0}\" \"{1}\" --check --stats", scriptPath, sourcePath);
            if (Exec(pythonPath, sArgs, out sOut, out sErr) == 0)
                statsText = sOut ?? "";
        }
        catch { }

        tab = Tab.Graph;

        if (apply)
        {
            if (File.Exists(PlanPath()))
            {
                AssetDatabase.Refresh();
                ApplyAndReport(PlanPath());
            }
            else
            {
                errorText = "the compiler reported success but wrote no plan at " + PlanPath();
            }
        }
        else if (File.Exists(PlanPath()))
        {
            UltEventCompiler.SetLastPlan(PlanPath());
        }
        Repaint();
    }

    void ApplyAndReport(string planPath)
    {
        var res = UltEventCompiler.ApplyPlan(planPath, throwOnError: false, validateBindings: true);
        bindingsChecked = res.BindingsChecked;
        brokenBindings = res.BrokenBindings.Count;
        if (!res.Success)
        {
            errorText = res.Error;
            tab = Tab.Log;
            logText += "\n[apply error] " + res.Error;
        }
        else if (res.BrokenBindings.Count > 0)
        {
            errorText = string.Format("{0} broken PersistentCall binding(s):\n  - {1}",
                                      res.BrokenBindings.Count,
                                      string.Join("\n  - ", res.BrokenBindings.ToArray()));
            logText += "\n[binding check] " + errorText;
        }
    }

    void ParseSummary(string text)
    {
        var m = Regex.Match(text ?? "",
            @"ultc [\d.]+: (\d+) block\(s\), (\d+) call\(s\), (\d+) generated");
        if (!m.Success) return;
        int.TryParse(m.Groups[1].Value, out blocks);
        int.TryParse(m.Groups[2].Value, out calls);
        int.TryParse(m.Groups[3].Value, out objects);
        summary = m.Value;
    }

    static int Exec(string exe, string args, out string stdout, out string stderr)
    {
        var psi = new ProcessStartInfo(exe, args)
        {
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        using (var p = Process.Start(psi))
        {
            stdout = p.StandardOutput.ReadToEnd();
            stderr = p.StandardError.ReadToEnd();
            p.WaitForExit(30000);
            return p.HasExited ? p.ExitCode : -1;
        }
    }

    // =================================================================================
    //  Files
    // =================================================================================

    void ReloadSource()
    {
        if (!File.Exists(sourcePath ?? "")) { sourceText = ""; return; }
        try
        {
            var stamp = File.GetLastWriteTimeUtc(sourcePath);
            if (stamp != sourceStamp || string.IsNullOrEmpty(sourceText))
            {
                sourceText = File.ReadAllText(sourcePath);
                sourceStamp = stamp;
            }
        }
        catch (Exception e) { sourceText = "cannot read: " + e.Message; }
    }

    void OpenSource(int line)
    {
        if (!File.Exists(sourcePath ?? "")) return;
        string rel = ToProjectRelative(sourcePath);
        if (rel != null)
        {
            var asset = AssetDatabase.LoadAssetAtPath<UnityEngine.Object>(rel);
            if (asset != null)
            {
                AssetDatabase.OpenAsset(asset, Mathf.Max(1, line));
                return;
            }
        }
        Process.Start(new ProcessStartInfo(sourcePath) { UseShellExecute = true });
    }

    void NewFromTemplate()
    {
        string p = EditorUtility.SaveFilePanel("New ultc source", ProjectRoot(),
                                               "logic.ult", "ult");
        if (string.IsNullOrEmpty(p)) return;
        File.WriteAllText(p,
            "# ultc logic file — see docs/language.md\n\n" +
            "use body \"\"          UnityEngine.Rigidbody\n" +
            "use tf   \"\"          UnityEngine.Transform\n\n" +
            "var speed = 0\n\n" +
            "event body fixed:\n" +
            "    speed = body.velocity.magnitude\n" +
            "    when speed >= 5:\n" +
            "        tf.localScale = one * 1.2\n" +
            "    else:\n" +
            "        tf.localScale = one\n");
        sourcePath = p;
        ReloadSource();
        Persist();
    }

    static string ProjectRoot()
    {
        return Directory.GetParent(Application.dataPath).FullName;
    }

    static string ToProjectRelative(string full)
    {
        string root = ProjectRoot().Replace('\\', '/');
        string f = Path.GetFullPath(full).Replace('\\', '/');
        return f.StartsWith(root + "/") ? f.Substring(root.Length + 1) : null;
    }

    static string DetectScript()
    {
        foreach (string guess in new[] { "ultc.py", "Assets/Editor/ultc/ultc.py",
                                         "Assets/ultc/ultc.py", "Tools/ultc.py" })
        {
            string p = Path.Combine(ProjectRoot(), guess);
            if (File.Exists(p)) return p;
        }
        string[] hits = Directory.GetFiles(ProjectRoot(), "ultc.py",
                                           SearchOption.AllDirectories);
        return hits.Length > 0 ? hits[0] : "";
    }

    static string DetectPython()
    {
        foreach (string exe in new[] { "python", "python3", "py" })
        {
            try
            {
                string o, e;
                if (Exec(exe, "--version", out o, out e) == 0) return exe;
            }
            catch { }
        }
        return "python";
    }

    // =================================================================================
    //  Syntax colouring
    // =================================================================================

    static string Escape(string s)
    {
        return string.IsNullOrEmpty(s) ? "" : s.Replace("<", "<\u200b");
    }

    static readonly string[] Keywords =
    {
        "use", "const", "var", "vec", "flag", "def", "static", "event", "timer",
        "if", "elif", "when", "else", "while", "repeat", "call", "as", "true", "false",
        "param0", "param1", "param2", "param3", "vec3", "vec2"
    };

    static string ColorSource(string src)
    {
        if (string.IsNullOrEmpty(src)) return "";
        var sb = new StringBuilder();
        foreach (string raw in src.Replace("\r", "").Split('\n'))
        {
            string line = Escape(raw);
            int hash = FindCommentIndex(line);
            string code = hash >= 0 ? line.Substring(0, hash) : line;
            string comment = hash >= 0 ? line.Substring(hash) : "";

            code = Regex.Replace(code, "\"(?:[^\"\\\\]|\\\\.)*\"", m => Wrap(m.Value, "CE9178"));
            code = Regex.Replace(code, @"(?<![\w.])\d+(\.\d+)?", m => Wrap(m.Value, "B5CEA8"));
            foreach (string k in Keywords)
                code = Regex.Replace(code, @"(?<![\w.])" + k + @"(?![\w])",
                                     Wrap(k, "569CD6"));
            sb.Append(code);
            if (comment.Length > 0) sb.Append(Wrap(comment, "6A9955"));
            sb.Append('\n');
        }
        return sb.ToString();
    }

    static int FindCommentIndex(string line)
    {
        bool inStr = false, esc = false;
        for (int i = 0; i < line.Length; i++)
        {
            char c = line[i];
            if (esc) { esc = false; continue; }
            if (c == '\\' && inStr) { esc = true; continue; }
            if (c == '"') { inStr = !inStr; continue; }
            if (c == '#' && !inStr) return i;
        }
        return -1;
    }

    static string ColorGraph(string graph)
    {
        if (string.IsNullOrEmpty(graph)) return "";
        var sb = new StringBuilder();
        foreach (string raw in graph.Replace("\r", "").Split('\n'))
        {
            string line = Escape(raw);
            if (line.StartsWith("==="))
                sb.Append(Wrap(line, "4EA1FF", true));
            else if (line.StartsWith("---") || line.StartsWith("    "))
                sb.Append(Wrap(line, "C08CE0"));
            else if (line.StartsWith("ultc "))
                sb.Append(Wrap(line, "57C97A", true));
            else
            {
                string s = Regex.Replace(line, @"\$\d+", m => Wrap(m.Value, "E6B450"));
                s = Regex.Replace(s, "'[^']*'", m => Wrap(m.Value, "CE9178"));
                sb.Append(s);
            }
            sb.Append('\n');
        }
        return sb.ToString();
    }

    static string Wrap(string s, string hex) { return Wrap(s, hex, false); }

    static string Wrap(string s, string hex, bool bold)
    {
        string body = bold ? "<b>" + s + "</b>" : s;
        return "<color=#" + hex + ">" + body + "</color>";
    }
}
