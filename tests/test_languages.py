"""Python, JavaScript, C# and Rust front ends: features, mistakes, and the same script in every language."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ultc
from reference import Generator
from ultc import languages, syntax
from ultc.printer import to_ult
from ultc.sim import Sim

EXAMPLES = os.path.join(ROOT, 'examples', 'languages')
TURRETS = ('turret.ult', 'turret.py', 'turret.js', 'Turret.cs', 'turret.rs')


def read(name):
    with open(os.path.join(EXAMPLES, name), encoding='utf-8') as f:
        return f.read()


def indent(body, by):
    return ''.join(' ' * by + line + '\n' for line in body.strip('\n').split('\n'))


# language -> (before the declarations, between them and the event body, after it, indentation of the body)
FRAMES = {
    'python': ('import math\nimport random\nfrom ult import *\nh = use("H", UltEventHolder)\n', '@on(h, "holder")\ndef run():\n', '', 4),
    'javascript': ('const h = use("H", UltEventHolder);\n', 'on(h, "holder", () => {\n', '});\n', 2),
    'csharp': ('class T : UltScript {\n[Use("H")] UltEventHolder h;\n', '[On(nameof(h), "holder")] void Run() {\n', '}\n}\n', 4),
    'rust': ('use ult::*;\n', '#[on(h, holder)]\nfn run(&mut self) {\n', '}\n}\n', 4),
}


class Case(unittest.TestCase):
    language = None

    def source(self, body, head=''):
        first, then, last, by = FRAMES[self.language]
        if self.language == 'rust':
            fields, _, functions = head.partition('---')
            head = 'struct T {\n#[object("H")] h: UltEventHolder,\n' + fields + '}\nimpl T {\n' + functions
        return first + head + then + indent(body, by) + last

    def printed(self, body, head='', times=1):
        source = self.source(body, head)
        try:
            plan = ultc.Compiler().compile(source, language=self.language)
        except ultc.UltError as e:
            self.fail('%s\n%s' % (e, source))
        sim = Sim(plan)
        for _ in range(times):
            sim.fire('h', '_Event')
            sim.flush_timers()
        self.assertEqual(sim.errors, [], source)
        return sim.output

    def refuses(self, message, body, head=''):
        with self.assertRaisesRegex(ultc.UltError, message):
            ultc.Compiler().compile(self.source(body, head), language=self.language)


class PythonTests(Case):
    language = 'python'

    def test_numbers(self):
        self.assertEqual(self.printed('''
print(7 // 2, -7 // 2, 7 % 3, -7 % 3, 2 ** 10)
print(math.floor(-1.5), math.ceil(1.2), int(-1.5), round(2.5), abs(-3), min(3, 1, 2), max(1, 2))
print(math.sqrt(16), math.radians(180) == math.pi, math.hypot(3, 4), 1 << 4 | 1, int("12") + 1)'''),
                         ['3 -4 1 2 1024', '-2 2 -1 2 3 1 2', '4 True 5 17 13'])

    def test_text(self):
        self.assertEqual(self.printed('x = 3.14159\nn: int = 7\nprint(f"{x:.2f}|{n:03d}|{n:>4}|{n:<4}|{{}}|{x:.0%}|{1234567:,}")\nprint("a", 1, True)'),
                         ['3.14|007|   7|7   |{}|314%|1,234,567', 'a 1 True'])

    def test_ranges(self):
        self.assertEqual(self.printed('''
for i in range(3):
    print(i)
for i in range(2, 9, 3):
    if i == 5:
        continue
    print(i)
for i in range(3, 0, -1):
    i = i * 10
    print(i)
total = 0
for a in range(int(n), int(n) + 2):
    total += a
print(total)''', 'n = 4.0\n'), ['0', '1', '2', '2', '8', '30', '20', '10', '9'])

    def test_match_chains_and_swaps(self):
        self.assertEqual(self.printed('''
for i in range(5):
    match i:
        case 0:
            print("zero")
        case 1 | 2 if i > 1:
            print("two")
        case 1:
            print("one")
        case _:
            print("many")
a, b = 1, 2
a, b = b, a
c = d = a + b
print(a, b, c, d, 0 < a < 5, 3 in (1, 2), 3 not in (1, 2), a if b > a else b)'''),
                         ['zero', 'one', 'two', 'many', 'many', '2 1 3 3 True False True 1'])

    def test_scopes_and_globals(self):
        self.assertEqual(self.printed('''
global n
n += 1
if n > 1:
    word = "more"
else:
    word = "one"
print(word, n, LIMIT)''', 'n = 0\nLIMIT = 5\n', times=2), ['one 1 5', 'more 2 5'])
        self.refuses("line 11: add \"global n\"", 'n = 1', 'n = 0\ndef touch():\n    global n\n    n = 2\n')

    def test_functions(self):
        self.assertEqual(self.printed('print(add(1), add(1, 2), add(b=5, a=1), join("a", "b"), join(1, 2))', '''
def add(a: float, b: float = 10) -> float:
    return a + b
def join(a, b):
    return a + b
'''), ['11 3 6 ab 3'])

    def test_logic_and_null(self):
        self.assertEqual(self.printed('if o is not None and o.activeSelf or not flag:\n    print("yes")\nelse:\n    print("no")',
                                      'o: GameObject = None\nflag = True\n'), ['no'])

    def test_when_after(self):
        self.assertEqual(self.printed('''
global n
n += 1
with when(n % 2 == 0):
    print("even")
with otherwise():
    print("odd")
with after(1):
    print("later", n)''', 'n = 0\n', times=3), ['later 1', 'even', 'later 2', 'odd', 'later 3'])

    def test_mistakes(self):
        self.refuses('line 7: a loop goes over range', 'for x in [1, 2]:\n    pass')
        self.refuses("module 'os' does not exist", 'pass', 'import os\n')
        self.refuses('try cannot be translated', 'try:\n    pass\nexcept:\n    pass')
        self.refuses('line 7: ', 'x = = 1')
        self.refuses("write the type of 'x'", 'pass', 'x = None\n')
        self.refuses('unknown name', 'print(nothing)')


class JavaScriptTests(Case):
    language = 'javascript'

    def test_numbers(self):
        self.assertEqual(self.printed('''
console.log(7 / 2, -7 % 3, 2 ** 3, 0x10, 1_000);
console.log(Math.floor(-1.5), Math.round(2.5), Math.round(-2.5), Math.trunc(-1.5), Math.sign(n), Math.max(1, 3, 2));
console.log(Math.PI > 3.14, Number("4") + 1, String(5) + 1, Math.hypot(3, 4));''', 'let n = 0;\n'),
                         ['3.5 -1 8 16 1000', '-2 3 -2 -1 0 3', 'True 5 51 5'])

    def test_text(self):
        self.assertEqual(self.printed('const x = 3.14159;\nconsole.log(`${x.toFixed(2)}|{}|${`in ${1 + 1}`}|\\n`.length > 3, \'it\\\'s\', "a" + 1);'),
                         ['True it\'s a1'])
        self.assertEqual(self.printed('const x = 3.14159;\nconsole.log(`${x.toFixed(2)}|{}|${x > 3 ? "big" : "small"}`)'), ['3.14|{}|big'])

    def test_loops(self):
        self.assertEqual(self.printed('''
for (let i = 0; i < 3; i++) console.log(i);
for (let i = 5; i > 0; i -= 2) { if (i === 3) continue; console.log(i); }
for (let i = 0, j = 4; i < j; i++, j--) console.log(i, j);
let n = 0;
while (true) { n++; if (n > 3) break; }
do { n--; if (n === 2) continue; console.log("do", n); } while (n > 0);
for (let i = 1; i <= 2; ++i) { console.log("le", i) }'''),
                         ['0', '1', '2', '5', '1', '0 4', '1 3', 'do 3', 'do 1', 'do 0', 'le 1', 'le 2'])

    def test_shadowing_and_missing_semicolons(self):
        self.assertEqual(self.printed('''
let x = 1
{
  let x = "inner"
  console.log(x)
}
let speed = 2
console.log(x, speed)
if (x === 1) { let y = 5; x = y }
else x = 0
console.log(x)''', 'let speed = 7;\n'), ['inner', '1 2', '5'])

    def test_switch(self):
        self.assertEqual(self.printed('''
for (let i = 0; i < 5; i++) {
  switch (i) {
    case 0: console.log("zero"); break;
    case 1:
    case 2: { console.log("few"); break; }
    case 3: continue;
    default: console.log("many");
  }
}'''), ['zero', 'few', 'few', 'many'])
        self.refuses('runs on into the next one', 'switch (1) { case 1: console.log(1); case 2: console.log(2); }')

    def test_functions_and_types(self):
        self.assertEqual(self.printed('console.log(add(1), add(1, 2), twice("ab"), twice(4), half(3));\nif (o != null && o.activeSelf) console.log("on");', '''
function add(a, b = 10) { return a + b; }
const twice = (x) => x + x;
const half = x => { return x / 2 };
/** @type {GameObject} */
let o = null;
'''), ['11 3 abab 8 1.5'])

    def test_when_after(self):
        self.assertEqual(self.printed('''
n += 1;
when(n % 2 === 0, () => { console.log("even"); }, () => console.log("odd"));
after(1, function () { if (n > 2) return; console.log("later", n); });''', 'let n = 0;\n', times=3), ['later 1', 'even', 'later 2', 'odd'])
        self.refuses('return inside when', 'when(n > 0, () => { return; });', 'let n = 0;\n')

    def test_several_mistakes_are_found_at_once(self):
        c = ultc.Compiler()
        with self.assertRaises(ultc.UltError):
            c.compile(self.source('let a = ;\nlet b = 1;\nconsole.log(b ?? 2);\nfoo(b);'), language='javascript')
        self.assertEqual([e.line for e in c.errors], [3, 5, 6])

    def test_the_object_of_unity(self):
        self.assertEqual(self.printed('console.log(o == null);', '/** @type {UnityObject} */\nlet o = null;\n'), ['True'])

    def test_mistakes(self):
        self.refuses('write the type of \'o\'', '', 'let o = null;\n')
        self.refuses('works only as a statement', 'let a = 1; let b = ++a;')
        self.refuses('only Vector2, Vector3 and Color', 'const a = new Map();')
        self.refuses('never closed', 'console.log("abc);')


class CSharpTests(Case):
    language = 'csharp'

    def test_numbers(self):
        self.assertEqual(self.printed('''
int a = 7;
float x = 7;
var y = 5f;
const int Size = 3;
Debug.Log($"{a / 2} {x / 2} {y / 2} {-a / 2} {-a % 4} {a / 2f} {Half(5)} {Size / 2} {1 / 2} {1f / 2}");
Debug.Log($"{(int)2.9f} {(int)-2.9f} {(float)a / 2} {a * 1.5f} {(a + 1) / 3}");
a /= 2; a += 4; a %= 5; a--;
Debug.Log(a);''', 'float Half(float v) => v / 2;\n'), ['3 3.5 2.5 -3 -3 3.5 2.5 1 0 0.5', '2 -2 3.5 10.5 2', '1'])

    def test_text(self):
        self.assertEqual(self.printed('''
float x = 3.14159f; int n = 7;
Debug.Log($"{x:F2}|{n:D3}|{n,4}|{{}}|{(n > 5 ? "big" : "small")}");
Debug.Log(x.ToString("F1") + n.ToString() + string.Format("<{0:000}>", n) + @"C:\\dir" + $@"\\{n}""");
Debug.Log(int.Parse("4") + 1);'''), ['3.14|007|   7|{}|big', '3.17<007>C:\\dir\\7"', '5'])

    def test_loops_and_switch(self):
        self.assertEqual(self.printed('''
for (int i = 0; i <= 2; i++) Debug.Log(i);
for (int i = 0; i < count; i++) { count--; Debug.Log("c" + i); }
int k = 0;
do { k += 3; } while (k < 7);
switch (k) { case 9: Debug.Log("nine"); break; default: Debug.Log("other"); break; }
string word = k switch { 1 => "one", 9 => "NINE", _ => "?" };
Debug.Log(word);''', 'int count = 4;\n'), ['0', '1', '2', 'c0', 'c1', 'nine', 'NINE'])

    def test_unity_names_and_generics(self):
        source = '''
using UnityEngine;
namespace Mods {
  [Prefab("Assets/A.prefab")]
  public class Door : UltScript {
    [Use("Body")] private Rigidbody rb;
    [Expose, Range(0, 10)] public float force = 2.5f;
    [SerializeField] Vector3 dir = new Vector3(0, 1, 0), other = new(1, 2);
    static readonly Vector3 Up = Vector3.up;
    #region events
    void Start() { Debug.Log(transform.childCount == 0); var t = GetComponent<Transform>(); if (t is not null) Debug.Log("t"); }
    void OnTriggerEnter(Collider hit) { rb.AddForce(dir * force + Up, ForceMode.Impulse); Debug.Log(((Component)hit).name); }
    #endregion
    [On("fixed")] void Tick() => this.dir.x += 1;
  }
}'''
        c = ultc.Compiler()
        plan = c.compile(source, language='csharp')
        self.assertEqual(plan['prefab'], 'Assets/A.prefab')
        self.assertEqual({(b['target'], b['field']) for b in plan['events'] if b['target'] == 'gameObject'},
                         {('gameObject', '_StartEvent'), ('gameObject', '_TriggerEnterEvent'), ('gameObject', '_FixedUpdateEvent')})
        self.assertEqual([e['name'] for e in c.exposed], ['force'])

    def test_logic(self):
        self.assertEqual(self.printed('if (o != null && o.activeSelf || flag) Debug.Log("a"); else Debug.Log("b");\nbool b = !(flag == true);\nDebug.Log(b);',
                                      'GameObject o;\nbool flag = false;\n'), ['b', 'True'])

    def test_when_after(self):
        self.assertEqual(self.printed('n++;\nWhen(n == 2, () => Debug.Log("two"), () => { Debug.Log("past"); });\nAfter(0.5f, () => { Debug.Log("later" + n); });',
                                      'int n;\n', times=3), ['later1', 'two', 'later2', 'past', 'later3'])

    def test_mistakes(self):
        self.refuses("line 4: 'foreach' cannot be translated", '\nforeach (var x in y) { }')
        self.refuses('properties are not supported', '', 'int A { get; set; }\n')
        self.refuses("expected ';'", 'int a = 1\nint b = 2;')
        self.refuses('coroutines are not supported', 'StartCoroutine(Run());')
        self.refuses("unknown type 'Rigidbdy'", '', '[Use("x")] Rigidbdy rb;\n')


class RustTests(Case):
    language = 'rust'

    def test_numbers(self):
        self.assertEqual(self.printed('''
let a: i32 = 7;
let x = 7.0;
println!("{} {} {} {} {}", a / 2, x / 2.0, -a % 4, (-a).rem_euclid(4), a as f32 / 2.0);
println!("{} {} {} {}", 2.5_f32.round(), (-2.5f32).round(), 2.9 as i32, 9.0_f32.sqrt().max(1.0).min(2.0));
println!("{:.3} {} {}", std::f32::consts::PI, 2.0_f32.powi(3), 5.0_f32.clamp(0.0, 1.0));'''),
                         ['3 3.5 -3 1 3.5', '3 -3 2 2', '3.142 8 1'])

    def test_text(self):
        self.assertEqual(self.printed('''
let x = 3.14159; let n = 7;
let name = String::from("Bo");
println!("{x:.2}|{:03}|{:>4}|{:<4}|{{}}|{name}|{0}", n, n, n);
println!("{}", format!("{}{}", name, 1) + "!");'''), ['3.14|007|   7|7   |{}|Bo|7', 'Bo1!'])

    def test_loops(self):
        self.assertEqual(self.printed('''
for i in 0..3 { println!("{}", i); }
for i in (1..=3).rev() { if i == 2 { continue; } println!("r{}", i); }
for i in (0..10).step_by(4) { println!("s{}", i); }
let mut n = 0;
loop { n += 1; if n > 2 { break; } }
while n > 1 { n -= 1; }
for _ in 0..2 { n += 10; }
println!("{}", n);'''), ['0', '1', '2', 'r3', 'r1', 's0', 's4', 's8', '21'])

    def test_values_of_blocks(self):
        self.assertEqual(self.printed('''
for i in 0..4 {
    let word = match i { 0 => "zero", 1 | 2 => "few", _ if self.flag => "flag", _ => "many" };
    let size = if i > 2 { let twice = i * 2; twice } else { 0 };
    println!("{} {} {}", word, size, if i % 2 == 0 { "even" } else { "odd" });
}
let x = 5.0;
let x = x + 1.0;
match x as i32 { 0..=5 => println!("low"), 6 => { println!("six"); } _ => {} }
println!("{} {}", self.sign(-2.0), self.sign(3.0));''', '''
#[init(true)] flag: bool,
---fn sign(&self, x: f32) -> f32 { if x < 0.0 { return -1.0; } let y = 1.0; y }
'''), ['zero 0 even', 'few 0 odd', 'few 0 even', 'flag 6 odd', 'six', '-1 1'])

    def test_when_after_and_null(self):
        self.assertEqual(self.printed('''
self.n += 1;
when(self.n == 2, || println!("two")).otherwise(|| { println!("past"); });
after(0.5, || { println!("later{}", self.n); });
if self.o.is_some() && self.o.activeSelf { println!("on"); }''', 'n: i32,\n#[init(None)] o: Option<GameObject>,\n', times=3),
                         ['later1', 'two', 'later2', 'past', 'later3'])

    def test_mistakes(self):
        self.refuses('write self.n', 'n += 1;', 'n: i32,\n')
        self.refuses('no field', 'self.m += 1;', 'n: i32,\n')
        self.refuses('"if let" is not supported', 'if let Some(x) = y { }')
        self.refuses('a loop goes over a range', 'for x in list { }')
        self.refuses('macro vec! is not supported', 'let a = vec!(1);')


class SameScript(unittest.TestCase):
    def test_every_language_gives_the_same_events(self):
        sims = []
        for name in TURRETS:
            c = ultc.Compiler()
            plan = c.compile(read(name), language=languages.language_of(name))
            self.assertEqual(c.notes, [], name)
            sim = Sim(plan)
            states = [s['name'] for s in plan['states']]
            sim.objects['target'].pos = [3.0, 0.0, 4.0]
            sim.objects['base' if 'base' in sim.objects else 'body'].name = 'turret'
            for n in range(300):
                if n == 10:
                    sim.fire('trigger', 'onZoneEnter', None)
                sim.tick()
            self.assertEqual(sim.errors, [], name)
            sims.append((plan, [sim.value(s) for s in states], sim.objects['label'].text, sim.calls))
        self.assertEqual(sims[0][2], 'reload 0/5 5.0 m')
        for name, found in zip(TURRETS[1:], sims[1:]):
            self.assertEqual(found[1:3], sims[0][1:3], name)
            self.assertLessEqual(abs(found[3] - sims[0][3]), sims[0][3] * 0.02, name)

    def test_printing_gives_the_same_program(self):
        def plan(text):
            made = ultc.Compiler().compile(text)
            for b in made['events']:
                for call in b['calls']:
                    call.pop('line')
            return made

        for seed in range(120):
            text = Generator(seed).program()
            self.assertEqual(plan(to_ult(syntax.parse(text)[0])), plan(text), 'seed %d' % seed)

    def test_translated_scripts_compile_as_ult(self):
        for name in TURRETS[1:]:
            c = ultc.Compiler()
            c.compile(read(name), language=languages.language_of(name))
            again = ultc.Compiler().compile(to_ult(c.source))
            self.assertEqual(sum(len(b['calls']) for b in again['events']), sum(len(b['calls']) for b in c.plan['events']), name)

    def test_the_tests_above_print_as_ult(self):
        for case in (PythonTests, JavaScriptTests, CSharpTests, RustTests):
            for name in unittest.TestLoader().getTestCaseNames(case):
                t = case(name)
                printed = t.printed

                def both(body, head='', times=1):
                    c = ultc.Compiler()
                    c.compile(t.source(body, head), language=t.language)
                    sim = Sim(ultc.Compiler().compile(to_ult(c.source)))
                    for _ in range(times):
                        sim.fire('h', '_Event')
                        sim.flush_timers()
                    out = printed(body, head, times)
                    self.assertEqual(sim.output, out, to_ult(c.source))
                    return out
                t.printed = both
                getattr(t, name)()

    def test_garbage_gives_errors_not_crashes(self):
        import random
        for name in TURRETS[1:]:
            text, language = read(name), languages.language_of(name)
            r = random.Random(1)
            for _ in range(250):
                cut = r.randrange(len(text))
                broken = text[:cut] + r.choice(['', ' ( ', '}', '{', '"', ' + ', ';', '\n', 'if', '1', '<', ')', "'"]) + text[cut + r.randrange(6):]
                try:
                    ultc.Compiler().compile(broken, language=language)
                except ultc.UltError:
                    pass


if __name__ == '__main__':
    unittest.main()
