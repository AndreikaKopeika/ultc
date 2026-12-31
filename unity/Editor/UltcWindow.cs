// Tools > UltEvents > Compiler: compile a script, see its problems and its cost, write it into a prefab.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using UnityEditor;
using UnityEditorInternal;
using UnityEngine;

public class UltcWindow : EditorWindow
{
    enum View { Source, Calls, Cost }

    [SerializeField] string source = "";
    [SerializeField] View view;
    [SerializeField] bool toolsOpen;
    UltcSettings settings = new UltcSettings();
    static readonly GUIContent[] LevelNames =
    {
        new GUIContent("0: calls as written"), new GUIContent("1: no needless calls"),
        new GUIContent("2: fewest calls"), new GUIContent("3: bigger prefab for speed"),
    };
    UltcBuild.Report report;
    UltEventCompiler.ApplyResult applied;
    Task<UltcBuild.Report> running;
    bool applyWhenDone;

    Highlighter code;
    DateTime stamp;
    readonly Dictionary<int, int> lineCosts = new Dictionary<int, int>();
    readonly Dictionary<int, UltcBuild.Problem> lineProblems = new Dictionary<int, UltcBuild.Problem>();
    readonly List<(int block, int call)> rows = new List<(int, int)>();     // of the Calls view; call -1 is a heading
    Vector2 scrollSource, scrollCalls, scrollCost, scrollProblems;
    static GUIStyle mono, gutter, cost;

    [MenuItem("Tools/UltEvents/Compiler")]
    public static void Open()
    {
        var w = GetWindow<UltcWindow>("ultc");
        w.minSize = new Vector2(420, 300);
    }

    [MenuItem("Assets/Open in ultc", true)]
    static bool CanOpenSelected()
    {
        return Selection.activeObject != null && UltcBuild.Extensions.Contains(Path.GetExtension(AssetDatabase.GetAssetPath(Selection.activeObject)));
    }

    [MenuItem("Assets/Open in ultc")]
    static void OpenSelected()
    {
        Open();
        GetWindow<UltcWindow>().Use(Path.GetFullPath(AssetDatabase.GetAssetPath(Selection.activeObject)));
    }

    void OnEnable()
    {
        if (source == "") source = EditorPrefs.GetString("ultc.source", "");
        Use(source);
        EditorApplication.update += Poll;
    }

    void OnDisable()
    {
        EditorApplication.update -= Poll;
    }

    void OnFocus()
    {
        Reload();
    }

    void Use(string path)
    {
        source = path;
        EditorPrefs.SetString("ultc.source", path);
        UltcSettings.TryLoad(path, out settings);
        report = null;
        applied = null;
        code = null;
        Reload();
        Index();
        Repaint();
    }

    void Reload()
    {
        if (!File.Exists(source)) { code = null; return; }
        var saved = File.GetLastWriteTimeUtc(source);
        if (code != null && saved == stamp) return;
        stamp = saved;
        code = new Highlighter(File.ReadAllText(source), Path.GetExtension(source));
    }

    // -- compiling

    void Compile(bool apply)
    {
        Reload();
        settings.Save(source);
        applyWhenDone = apply;
        running = UltcBuild.Compile(source, settings);
    }

    void Poll()
    {
        if (running == null || !running.IsCompleted) return;
        report = running.Result;
        running = null;
        applied = report.ok && applyWhenDone ? UltcBuild.Apply(source, report) : null;
        Index();
        Repaint();
    }

    void Index()
    {
        lineCosts.Clear();
        lineProblems.Clear();
        rows.Clear();
        if (report == null) return;
        foreach (var l in report.lines) lineCosts[l.line] = l.calls;
        foreach (var p in report.diagnostics)
            if (!lineProblems.TryGetValue(p.line, out var other) || other.severity != "error") lineProblems[p.line] = p;
        if (!report.ok) return;
        for (int b = 0; b < report.plan.events.Count; b++)
        {
            rows.Add((b, -1));
            for (int c = 0; c < report.plan.events[b].calls.Count; c++) rows.Add((b, c));
        }
    }

    // -- drawing

    void OnGUI()
    {
        if (mono == null) MakeStyles();
        DrawSettings();
        DrawProblems();
        using (new EditorGUILayout.HorizontalScope(EditorStyles.toolbar))
        {
            foreach (View v in Enum.GetValues(typeof(View)))
                if (GUILayout.Toggle(view == v, v.ToString(), EditorStyles.toolbarButton, GUILayout.Width(60))) view = v;
            GUILayout.FlexibleSpace();
            GUILayout.Label(Status(), EditorStyles.miniLabel);
        }
        if (view == View.Source) DrawSource();
        else if (view == View.Calls) DrawCalls();
        else DrawCost();
        DropFile();
    }

    static void MakeStyles()
    {
        var font = Font.CreateDynamicFontFromOSFont(new[] { "Consolas", "Menlo", "DejaVu Sans Mono", "Courier New" }, 12);
        mono = new GUIStyle(EditorStyles.label) { font = font, fontSize = 12, richText = true, wordWrap = false, padding = new RectOffset(4, 4, 0, 0), alignment = TextAnchor.MiddleLeft };
        gutter = new GUIStyle(mono) { alignment = TextAnchor.MiddleRight, richText = false };
        gutter.normal.textColor = Color.gray;
        cost = new GUIStyle(gutter);
    }

    void DrawSettings()
    {
        using (new EditorGUILayout.HorizontalScope())
        {
            EditorGUILayout.PrefixLabel("Script");
            string typed = EditorGUILayout.DelayedTextField(source);
            if (typed != source) Use(typed);
            if (GUILayout.Button("Browse", GUILayout.Width(60)))
            {
                string picked = EditorUtility.OpenFilePanelWithFilters("Script", source == "" ? Application.dataPath : Path.GetDirectoryName(source),
                                                                       new[] { "Scripts", "ult,py,js,cs,rs" });
                if (picked != "") Use(picked);
            }
            if (GUILayout.Button("New", GUILayout.Width(40))) New();
        }

        EditorGUI.BeginChangeCheck();
        var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(settings.prefab);
        var chosen = (GameObject)EditorGUILayout.ObjectField(
            new GUIContent("Prefab", "Empty: the prefab named in the script, or else the selected object"), prefab, typeof(GameObject), false);
        settings.onSave = EditorGUILayout.Toggle(new GUIContent("Compile on save", "Only for scripts inside Assets"), settings.onSave);
        settings.level = EditorGUILayout.IntPopup(new GUIContent("Optimization", "Every level does the same, with a different number of calls"),
                                                  settings.level, LevelNames, new[] { 0, 1, 2, 3 });
        if (EditorGUI.EndChangeCheck())
        {
            settings.prefab = chosen == null ? "" : AssetDatabase.GetAssetPath(chosen);
            settings.Save(source);
        }
        if (report != null)
            foreach (var e in report.exposed) DrawExposed(e);

        toolsOpen = EditorGUILayout.Foldout(toolsOpen, "Tools", true);
        if (toolsOpen)
        {
            string python = EditorGUILayout.DelayedTextField("Python", UltcBuild.Python), script = EditorGUILayout.DelayedTextField("ultc.py", UltcBuild.Script);
            if (python != UltcBuild.Python) UltcBuild.Python = python;
            if (script != UltcBuild.Script) UltcBuild.Script = script;
        }

        using (new EditorGUILayout.HorizontalScope())
        using (new EditorGUI.DisabledScope(code == null || running != null))
        {
            if (GUILayout.Button("Compile and apply")) Compile(true);
            if (GUILayout.Button("Compile", GUILayout.Width(80))) Compile(false);
            if (GUILayout.Button("Edit", GUILayout.Width(60))) Edit(1);
        }
    }

    void DrawExposed(UltcBuild.Exposed e)
    {
        var changed = settings.values.Find(v => v.name == e.name);
        EditorGUI.BeginChangeCheck();
        string text = changed == null ? e.text : changed.text;
        text = e.type == "bool" ? (EditorGUILayout.Toggle(e.name, text.ToLowerInvariant() == "true") ? "true" : "false")
                                : EditorGUILayout.DelayedTextField(e.name, text);
        if (!EditorGUI.EndChangeCheck()) return;
        settings.values.Remove(changed);
        if (text != e.text) settings.values.Add(new UltcSettings.Value { name = e.name, text = text });
        settings.Save(source);
    }

    void DrawProblems()
    {
        if (applied != null && !applied.Success) EditorGUILayout.HelpBox(applied.Error, MessageType.Error);
        if (applied != null && applied.BrokenBindings.Count > 0)
            EditorGUILayout.HelpBox("Calls that do not bind in this project:\n" + string.Join("\n", applied.BrokenBindings.Take(10)), MessageType.Error);
        if (report == null || report.diagnostics.Count == 0) return;
        scrollProblems = EditorGUILayout.BeginScrollView(scrollProblems, GUILayout.Height(Mathf.Min(120, 20 * report.diagnostics.Count + 4)));
        foreach (var p in report.diagnostics)
        {
            var icon = EditorGUIUtility.IconContent(p.severity == "error" ? "console.erroricon.sml" : "console.warnicon.sml").image;
            if (GUILayout.Button(new GUIContent((p.line > 0 ? p.line + ": " : "") + p.message, icon), EditorStyles.label, GUILayout.Height(18)) && p.line > 0) Edit(p.line);
        }
        EditorGUILayout.EndScrollView();
    }

    string Status()
    {
        if (running != null) return "compiling...";
        if (report == null) return "";
        if (!report.ok) return "not compiled";
        return report.costs.Count + (report.costs.Count == 1 ? " event, " : " events, ") + report.plan.events.Sum(b => b.calls.Count) + " calls" + (applied != null && applied.Success ? ", applied" : "");
    }

    /// <summary>Draws only the rows that can be seen.</summary>
    void Rows(ref Vector2 scroll, int count, float width, Action<int, Rect> draw)
    {
        float height = mono.lineHeight + 2;
        var area = GUILayoutUtility.GetRect(0, 100000, 0, 100000);
        scroll = GUI.BeginScrollView(area, scroll, new Rect(0, 0, width, count * height));
        int first = Mathf.Max(0, (int)(scroll.y / height)), last = Mathf.Min(count, first + (int)(area.height / height) + 2);
        for (int n = first; n < last; n++) draw(n, new Rect(0, n * height, Mathf.Max(width, area.width), height));
        GUI.EndScrollView();
    }

    void DrawSource()
    {
        if (code == null) { EditorGUILayout.HelpBox("Choose a script, or drop one here.", MessageType.Info); return; }
        int most = lineCosts.Count == 0 ? 1 : lineCosts.Values.Max();
        Rows(ref scrollSource, code.Count, 100 + code.Widest * 8f, (n, r) =>
        {
            if (lineProblems.TryGetValue(n + 1, out var p))
                EditorGUI.DrawRect(r, p.severity == "error" ? new Color(1, 0.2f, 0.2f, 0.2f) : new Color(1, 0.8f, 0.2f, 0.15f));
            GUI.Label(new Rect(0, r.y, 40, r.height), (n + 1).ToString(), gutter);
            if (lineCosts.TryGetValue(n + 1, out int calls))
            {
                cost.normal.textColor = Color.Lerp(Color.gray, new Color(0.95f, 0.5f, 0.2f), (float)calls / most);
                GUI.Label(new Rect(40, r.y, 44, r.height), new GUIContent(calls.ToString(), "calls made by this line"), cost);
            }
            GUI.Label(new Rect(90, r.y, r.width - 90, r.height), new GUIContent(code[n], p?.message), mono);
            if (Event.current.type == EventType.MouseDown && Event.current.clickCount == 2 && r.Contains(Event.current.mousePosition))
            {
                Edit(n + 1);
                Event.current.Use();
            }
        });
    }

    void DrawCalls()
    {
        Rows(ref scrollCalls, rows.Count, 1200, (n, r) =>
        {
            var (block, call) = rows[n];
            var b = report.plan.events[block];
            if (call < 0) { GUI.Label(r, "<b>" + b.target + "  " + Short(b.component) + "." + b.field + "</b>", mono); return; }
            var c = b.calls[call];
            GUI.Label(new Rect(0, r.y, 40, r.height), c.line.ToString(), gutter);
            GUI.Label(new Rect(40, r.y, 44, r.height), "$" + call, gutter);
            GUI.Label(new Rect(90, r.y, r.width - 90, r.height), Highlighter.Plain(Describe(c)), mono);
        });
    }

    static string Short(string type)
    {
        type = type.Split(',')[0];
        return type.Substring(type.LastIndexOf('.') + 1);
    }

    static string Describe(UltEventCompiler.Call c)
    {
        int dot = c.method.LastIndexOf('.');
        string owner = string.IsNullOrEmpty(c.target) ? Short(c.method.Substring(0, Mathf.Max(0, dot))) : c.target;
        return owner + "." + c.method.Substring(dot + 1) + "(" + string.Join(", ", c.args.Select(Describe)) + ")";
    }

    static string Describe(UltEventCompiler.Arg a)
    {
        switch (a.t)
        {
            case 0: return "null";
            case 1: return a.i != 0 ? "true" : "false";
            case 2: return "\"" + a.str + "\"";
            case 3: case 4: return a.i.ToString();
            case 5: return a.x.ToString("G");
            case 6: return "(" + a.x + ", " + a.y + ")";
            case 7: return "(" + a.x + ", " + a.y + ", " + a.z + ")";
            case 13: return string.IsNullOrEmpty(a.target) ? "null" : a.target;
            case 14: return "param" + a.i;
            case 15: return "$" + a.i;
            default: return "(" + a.x + ", " + a.y + ", " + a.z + ", " + a.w + ")";
        }
    }

    void DrawCost()
    {
        if (report == null || !report.ok) return;
        EditorGUILayout.LabelField("Every call costs about the same. \"At most\" takes every branch once; + marks a loop.", EditorStyles.miniLabel);
        Rows(ref scrollCost, report.costs.Count, 400, (n, r) =>
        {
            var c = report.costs[n];
            GUI.Label(new Rect(0, r.y, 60, r.height), c.always.ToString(), gutter);
            GUI.Label(new Rect(60, r.y, 70, r.height), c.most + (c.loops ? "+" : " "), gutter);
            GUI.Label(new Rect(140, r.y, r.width - 140, r.height), c.target + "  " + c.@event, mono);
        });
    }

    // -- files

    void DropFile()
    {
        var e = Event.current;
        if (e.type != EventType.DragUpdated && e.type != EventType.DragPerform) return;
        string path = DragAndDrop.paths.FirstOrDefault(p => UltcBuild.Extensions.Contains(Path.GetExtension(p)));
        if (path == null) return;
        DragAndDrop.visualMode = DragAndDropVisualMode.Link;
        if (e.type == EventType.DragPerform)
        {
            DragAndDrop.AcceptDrag();
            Use(Path.GetFullPath(path));
        }
        e.Use();
    }

    void Edit(int line)
    {
        InternalEditorUtility.OpenFileAtLineExternal(source, line);
    }

    void New()
    {
        string path = EditorUtility.SaveFilePanel("New script", Application.dataPath, "script", "ult");
        if (path == "") return;
        File.WriteAllText(path, "use body \"\" Rigidbody\n\nvar speed\n\nevent body fixed:\n    speed = body.velocity.magnitude\n    when speed >= 5:\n        print(\"fast\")\n");
        AssetDatabase.Refresh();
        Use(path);
    }

    // -- colours

    /// <summary>The lines of a script; a line is coloured when it is drawn for the first time.</summary>
    class Highlighter
    {
        static readonly Dictionary<string, string> words = new Dictionary<string, string>
        {
            [".ult"] = "use prefab static const expose var vec flag def func event timer if elif else when while repeat after return break continue pass call as typeof true false null",
            [".py"] = "and as break case continue def elif else False for from global if import in is lambda match None not or pass return True while with",
            [".js"] = "break case const continue default do else false for function if import let new null of return switch true undefined var while",
            [".cs"] = "as bool break case class const continue default do else false float for if int is namespace new null private public readonly return static string struct switch true typeof using var void while",
            [".rs"] = "as bool break const continue else f32 false fn for i32 if impl in let loop match mut pub return self struct true use while None Some",
        };

        static readonly Regex tag = new Regex("<(?=/?(b|i|color|size|material|quad)\\b)");
        const string Rest = "(?<number>\\b\\d[\\w.]*)|(?<name>[A-Za-z_]\\w*)(?<call>\\s*\\()?";
        readonly string[] lines, coloured;
        readonly bool[] inComment;
        readonly HashSet<string> keywords;
        readonly Regex token;
        readonly bool curly;
        public readonly int Widest;

        public Highlighter(string text, string extension)
        {
            lines = text.Replace("\r", "").Replace("\t", "    ").Split('\n');
            coloured = new string[lines.Length];
            inComment = new bool[lines.Length];
            Widest = Mathf.Min(1000, lines.Max(l => l.Length));
            if (!words.ContainsKey(extension)) extension = ".ult";
            keywords = new HashSet<string>(words[extension].Split(' '));
            curly = extension != ".ult" && extension != ".py";
            token = new Regex((curly ? "(?<comment>//.*|/\\*.*?(\\*/|$))|(?<text>\"(?:[^\"\\\\]|\\\\.)*\"?|'(?:[^'\\\\]|\\\\.)+'|`[^`]*`?)|"
                                     : "(?<comment>#.*)|(?<text>\"\"\".*?(\"\"\"|$)|\"(?:[^\"\\\\]|\\\\.)*\"?|'(?:[^'\\\\]|\\\\.)*'?)|") + Rest);
            string open = curly ? "/*" : extension == ".py" ? "\"\"\"" : null, close = curly ? "*/" : open;
            if (open == null) return;
            bool inside = false;
            for (int n = 0; n < lines.Length; n++)
            {
                inComment[n] = inside;
                for (int at = 0; (at = lines[n].IndexOf(inside ? close : open, at, StringComparison.Ordinal)) >= 0; at += 2) inside = !inside;
            }
        }

        public int Count { get { return lines.Length; } }

        public string this[int n] { get { return coloured[n] ?? (coloured[n] = inComment[n] ? Colour(lines[n], "comment") : Line(lines[n])); } }

        string Line(string line)
        {
            var made = new StringBuilder();
            int at = 0;
            foreach (Match m in token.Matches(line))
            {
                made.Append(Plain(line.Substring(at, m.Index - at)));
                at = m.Index + m.Length;
                string kind = m.Groups["comment"].Success ? "comment" : m.Groups["text"].Success ? "text" : m.Groups["number"].Success ? "number" : null;
                if (kind != null) { made.Append(Colour(m.Value, kind)); continue; }
                string name = m.Groups["name"].Value;
                kind = keywords.Contains(name) ? "keyword" : char.IsUpper(name[0]) && !m.Groups["call"].Success ? "type" : m.Groups["call"].Success ? "call" : null;
                made.Append(kind == null ? name : Colour(name, kind)).Append(m.Groups["call"].Value);
            }
            return made.Append(Plain(line.Substring(at))).ToString();
        }

        static string Colour(string s, string kind)
        {
            bool dark = EditorGUIUtility.isProSkin;
            string hex;
            switch (kind)
            {
                case "comment": hex = dark ? "6A9955" : "3B7A2A"; break;
                case "text": hex = dark ? "CE9178" : "A31515"; break;
                case "number": hex = dark ? "B5CEA8" : "09704D"; break;
                case "keyword": hex = dark ? "569CD6" : "0000C8"; break;
                case "type": hex = dark ? "4EC9B0" : "267F99"; break;
                default: hex = dark ? "DCDCAA" : "795E26"; break;
            }
            return "<color=#" + hex + ">" + Plain(s) + "</color>";
        }

        /// <summary>Text that contains tags would be taken for formatting.</summary>
        public static string Plain(string s)
        {
            return s.IndexOf('<') < 0 ? s : tag.Replace(s, "<\u200b");
        }
    }
}
