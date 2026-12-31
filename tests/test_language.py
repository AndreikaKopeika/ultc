"""Language features, one by one: compiled, checked against the game's API, and run."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ultc
from ultc.sim import Obj, Sim, check_bindings

HEAD = 'use go "Go"\nuse tf "Tf" Transform\nuse rb "" Rigidbody\nuse hud "Hud" TextMeshPro\nuse h "H" UltEventHolder\n'


class Case(unittest.TestCase):
    def compile(self, src, **overrides):
        c = ultc.Compiler()
        plan = c.compile(HEAD + src, overrides=overrides)
        self.assertEqual(check_bindings(plan), [])
        self.compiler = c
        return plan

    def run_src(self, src, times=1, setup=None, **overrides):
        """Compile and run "event h holder"."""
        sim = Sim(self.compile(src, **overrides))
        if setup:
            setup(sim)
        for _ in range(times):
            sim.fire('h', '_Event')
        self.assertEqual(sim.errors, [])
        return sim

    def rejects(self, src, *fragments):
        c = ultc.Compiler()
        with self.assertRaises(ultc.UltError):
            c.compile(HEAD + src)
        found = '\n'.join(map(str, c.errors))
        for f in fragments:
            self.assertIn(f, found)
        return c.errors

    def result(self, body, before=''):
        """Text of an expression, as print() shows it."""
        sim = self.run_src(before + 'event h holder:\n    print(%s)\n' % body)
        return sim.output[-1]


class StateTests(Case):
    def test_every_type_that_can_be_stored(self):
        s = self.run_src('''
var a = 1.5
var n: int = 3
var v: vec3 = (1, 2, 3)
var p: vec2 = (4, 5)
var q: quat = euler((0, 90, 0))
var f: bool = true
var t: string = "hi"
var o: GameObject = go
var none: Transform
event h holder:
    a += 1
    n = n * 2
    v = q * v
    p.x = p.y
    f = !f
    t += "!"
    if o != null && none == null:
        o = null
        none = tf
''')
        self.assertEqual((s.value('a'), s.value('n'), s.value('p'), s.value('f'), s.value('t')), (2.5, 6, (5, 5), False, 'hi!'))
        for got, want in zip(s.value('v'), (3, 2, -1)):
            self.assertAlmostEqual(got, want, 5)
        self.assertIsNone(s.value('o'))
        self.assertIs(s.value('none'), s.objects['tf'])

    def test_locals_survive_into_branches_and_timers(self):
        s = self.run_src('''
var out = 0
event h holder:
    x = 5
    x += out
    after 0.5:
        out = x + 1
    if x > 3:
        x = 7
    out = x
''')
        self.assertEqual(s.value('out'), 7)
        s.tick(20)
        self.assertEqual(s.value('out'), 7)
        s.tick(10)
        self.assertEqual(s.value('out'), 8)

    def test_exposed_constants_can_be_replaced(self):
        src = 'expose speed = 5\nexpose name = "a"\nexpose at = (1, 2, 3)\nexpose on = true\n' \
              'event h holder:\n    print(f"{speed} {name} {at} {on}")\n'
        self.assertEqual(self.run_src(src).output, ['5 a (1.00, 2.00, 3.00) True'])
        s = self.run_src(src, speed='7.5', name='b', at='4, 5, 6', on='false')
        self.assertEqual(s.output, ['7.5 b (4.00, 5.00, 6.00) False'])
        self.assertEqual([e['name'] for e in self.compiler.exposed], ['speed', 'name', 'at', 'on'])
        with self.assertRaises(ultc.UltError):
            self.compile(src, speed='fast')
        with self.assertRaises(ultc.UltError):
            self.compile(src, sped='5')


class ControlFlowTests(Case):
    def test_functions(self):
        s = self.run_src('''
var calls = 0
func fact(n: int) -> int:
    r: int = 1
    repeat i n:
        r *= i + 1
    return r
func bump(by = 2):
    calls += by
func sign_name(x) -> string:
    if x < 0:
        return "minus"
    if x == 0:
        return "zero"
    return "plus"
event h holder:
    print(fact(5))
    print(fact(3) + fact(4))
    bump()
    bump(5)
    print(sign_name(-2) + sign_name(0) + sign_name(3))
''')
        self.assertEqual(s.output, ['120', '30', 'minuszeroplus'])
        self.assertEqual(s.value('calls'), 7)

    def test_a_function_must_return_on_every_path(self):
        self.rejects('func f(x) -> float:\n    if x > 1:\n        return 1\nevent h holder:\n    print(f(1))\n', 'every path')
        self.rejects('func f(x):\n    f(x)\nevent h holder:\n    f(1)\n', 'recursive')

    def test_loops(self):
        s = self.run_src('''
event h holder:
    total = 0
    repeat i 100:
        if i % 2 == 0:
            continue
        if i > 9:
            break
        total += i
    print(total)
    n = 40
    while n != 1:
        n = n / 2 if n % 2 == 0 else 3 * n + 1
        total += 1
    print(total)
''')
        self.assertEqual(s.output, ['25', '33'])

    def test_return_leaves_the_event(self):
        s = self.run_src('flag stop = false\nevent h holder:\n    repeat i 3:\n        if stop && i == 1:\n            return\n'
                         '        print(i)\n    print("end")\n    stop = true\n', times=2)
        self.assertEqual(s.output, ['0', '1', '2', 'end', '0'])

    def test_conditional_expression_runs_one_side_only(self):
        s = self.run_src('var n = 0\nfunc hit() -> float:\n    n += 1\n    return 5\nflag f = true\n'
                         'event h holder:\n    x = 1 if f else hit()\n    y = hit() if f else 2\n    print(x + y)\n')
        self.assertEqual((s.output, s.value('n')), (['6'], 1))

    def test_after_with_a_computed_delay_and_early_return(self):
        s = self.run_src('var d = 0.1\nflag f = true\nevent h holder:\n    after d * 2:\n        print("a")\n        if f:\n            return\n'
                         '        print("b")\n')
        s.tick(9)
        self.assertEqual(s.output, [])
        s.tick(2)
        self.assertEqual(s.output, ['a'])

    def test_timer_restarts_itself(self):
        sim = Sim(self.compile('var n = 0\ntimer beat 0.1:\n    n += 1\n    beat.Invoke()\nevent go start:\n    beat.Invoke()\n'))
        sim.begin()
        sim.tick(52)
        self.assertEqual(sim.value('n'), 10)

    def test_when_with_else(self):
        sim = Sim(self.compile('flag f\nevent go fixed:\n    when f:\n        print("on")\n    else:\n        print("off")\n'))
        for value in (False, True, True, False, True):
            sim.set_active('flag_f', value)
            sim.fire('go', '_FixedUpdateEvent')
        self.assertEqual(sim.output, ['on', 'off', 'on'])

    def test_branches_in_a_parameter_event(self):
        src = '''
use z "Z" ZoneEvents
event z zoneEnter:
    if param0 != null:
        print(param0.name)
        after 1:
            print(param0.transform.position.y)
'''
        sim = Sim(self.compile(src))
        o = Obj('Crab')
        o.pos = [0, 4, 0]
        sim.fire('z', 'onZoneEnter', o)
        sim.flush_timers()
        sim.fire('z', 'onZoneEnter', None)
        sim.flush_timers()
        self.assertEqual((sim.output, sim.errors), (['Crab', '4'], []))


class ObjectTests(Case):
    def test_runtime_objects(self):
        s = self.run_src('''
use prefab_ "P"
event h holder:
    made = instantiate(prefab_, (1, 2, 3), Quaternion.identity)
    made.SetActive(false)
    made.name = "copy"
    body = made.GetComponent(Rigidbody)
    body.velocity = (0, 5, 0)
    body.mass = 3
    body.velocity.x = body.mass
    print(f"{made.name} {body.velocity} {made.activeSelf} {made.transform.position}")
''')
        self.assertEqual(s.output, ['copy (3.00, 5.00, 0.00) False (1.00, 2.00, 3.00)'])

    def test_arrays(self):
        s = Sim(self.compile('''
use r "R" MeshRenderer
event h holder:
    all = r.gameObject.GetComponentsInChildren(Rigidbody)
    n = all.Length
    print(n)
    if n > 1:
        second = r.gameObject.GetComponentsInChildren(Rigidbody)[1]
        second.mass = 9
        print(second.mass)
    mats = r.sharedMaterials
    mats[0] = mats[1]
    r.sharedMaterials = mats
'''))
        a, b, m, n = Obj('a'), Obj('b'), Obj('m'), Obj('n')
        s.mock('r.gameObject', 'GetComponentsInChildren', [a, b])
        s.mock('r', 'get_sharedMaterials', lambda _: [m, n])
        s.fire('h', '_Event')
        self.assertEqual((s.output, s.errors), (['2', '9'], []))
        self.assertEqual(s.objects['r'].props['sharedMaterials'], [n, n])

    def test_public_fields(self):
        s = self.run_src('''
use z "Z" Zone
use cr "C" CrateSpawner
event h holder:
    cr.manualMode = true
    print(cr.manualMode)
''')
        self.assertEqual(s.output, ['True'])

    def test_enums(self):
        plan = self.compile('event h holder:\n    rb.AddForce(up, Impulse)\n    rb.AddForce(up, ForceMode.Impulse)\n'
                            '    rb.AddForce(up, VelocityChange)\n    rb.interpolation = Extrapolate\n'
                            '    print(rb.interpolation == RigidbodyInterpolation.Extrapolate)\n    print(rb.interpolation == None)\n')
        calls = plan['events'][0]['calls']
        self.assertEqual([c['args'][-1]['i'] for c in calls[:4]], [1, 1, 2, 2])
        s = Sim(plan)
        s.fire('h', '_Event')
        self.assertEqual(s.output, ['True', 'False'])

    def test_target_siblings(self):
        s = self.run_src('event h holder:\n    rb.gameObject.SetActive(true)\n    rb.transform.localPosition = (1, 2, 3)\n'
                         '    hud.transform.localScale = one * 2\n    hud.gameObject.SetActive(false)\n')
        self.assertEqual((s.objects['rb'].pos, s.objects['hud'].active, s.objects['hud'].scale), ([1, 2, 3], False, (2, 2, 2)))

    def test_statics_and_types(self):
        self.assertEqual(self.result('Mathf.Max(3, 4) + Mathf.PI * 0'), '4')
        self.assertEqual(self.result('Vector3.Distance(Vector3.up, Vector3.zero)'), '1')
        self.assertEqual(self.result('Physics.gravity.y < 0'), 'True')
        self.assertEqual(self.result('string.IsNullOrEmpty("")'), 'True')
        self.assertEqual(self.result('go.GetComponent(typeof Rigidbody) != null'), 'True')

    def test_physics_queries_are_not_repeated_or_lost(self):
        plan = self.compile('event h holder:\n    if Physics.Raycast(tf.position, tf.forward, 5):\n        print("hit")\n')
        methods = [c['method'].rpartition('.')[2] for b in plan['events'] for c in b['calls']]
        self.assertEqual(methods.count('Raycast'), 1)

    def test_the_game_refuses_some_types(self):
        for src in ('Application.Quit()', 'x = typeof System.IO.File', 'System.IO.File.Delete("a")',
                    'x = System.Type.GetType("System.IO.File, mscorlib")', 'x = go.GetComponent(System.IO.File)'):
            self.rejects('event h holder:\n    %s\n' % src, 'refuses')
        self.rejects('static F = "System.IO.File, mscorlib"\nevent h holder:\n    F.Delete("a")\n', 'refuses')


class TextTests(Case):
    def test_formatted_strings(self):
        self.assertEqual(self.result('f"{1.25:F1}|{x:000}|{x,5}|{{}}|{y:0.0#}|{f}"', 'var x = 7\nvar y = 2.5\nflag f = true\n'),
                         '1.3|007|    7|{}|2.5|True')
        self.assertEqual(self.result('f"{n:D3} {n:X}"', 'var n: int = 26\n'), '026 1A')
        self.rejects('var x = 1\nevent h holder:\n    print(f"{x:D3}")\n', 'needs an int')

    def test_conversions(self):
        self.assertEqual(self.result('int(-1.5) + int("7") + float("0.5")'), '5.5')
        self.assertEqual(self.result('str(x) + str(true)', 'var x = 0.5\n'), '0.5True')
        self.assertEqual(self.result('float(f) + int(f)', 'flag f = true\n'), '2')

    def test_long_concatenation(self):
        self.assertEqual(self.result('"a" + x + "b" + x + "c" + x + "d" + x', 'var x = 1\n'), 'a1b1c1d1')


class DiagnosticsTests(Case):
    def test_all_mistakes_are_reported_at_once_with_positions(self):
        errors = self.rejects('event h holder:\n    rb.masss = 1\n    y = 2 +\n    rb.velocity = 5\n    foo()\n    z = nope\n    print(z)\n')
        self.assertEqual([e.line for e in errors], [7, 8, 9, 10, 11])
        self.assertIn("did you mean 'mass'", str(errors[0]))
        self.assertTrue(all(e.col > 0 for e in errors))

    def test_helpful_messages(self):
        for src, text in (
                ('rb.SetActive(true)', 'rb.gameObject.SetActive'),
                ('rb.velocty = up', "did you mean 'velocity'"), ('x = sine(1)', 'did you mean sin'),
                ('rb.AddForce(1)', 'AddForce(vec3'), ('x = hud.text + ', 'incomplete'), ('go.name', 'no effect'),
                ('hud.text = 5', 'str(x)'), ('if go:\n        pass', 'compare it with null'), ('x = 1 < 2 < 3', 'do not chain'),
                ('x: int = 1.5', 'int(x)'), ('break', 'inside a loop'), ('n += 1', "unknown name 'n'"),
                ('x = up * up', 'scale(a, b)'), ('x = 1 / 0', 'division by zero'), ('rb.mass.x = 1', 'no property'),
                ('go.SetActive()', 'does not take')):
            c = ultc.Compiler()
            try:
                c.compile(HEAD + 'event h holder:\n    %s\n' % src)
            except ultc.UltError:
                pass
            self.assertIn(text, '\n'.join(map(str, c.errors)) + '\n'.join(c.warnings), src)

    def test_unreachable_and_unused_code(self):
        self.compile('func never():\n    print(1)\nvar unused = 1\nvar only_written = 1\nevent h holder:\n    only_written = 2\n    return\n    print(2)\n')
        text = '\n'.join(self.compiler.warnings)
        for part in ("'never' is never called", "'unused' is never used", "'only_written' is written but never read", 'can never run'):
            self.assertIn(part, text)

    def test_any_input_gives_errors_not_crashes(self):
        import random
        r = random.Random(1)
        parts = ['if', 'else', ':', '(', ')', '[', ']', 'x', '=', '+=', '1', '"a"', 'f"{x}"', 'event', 'h', 'holder', 'func', '->', '.', ',',
                 'rb', 'velocity', 'as', 'typeof', 'param0', 'return', 'repeat', 'while', 'after', '\n    ', '\n', '\n        ', '-', '!', 'null',
                 'var', 'use', 'param9', '*', 'print', 'tf', 'const', 'true', '<', '&&', 'break', 'up', 'float', 'Mathf', 'int', '%']
        for _ in range(3000):
            src = HEAD + 'event h holder:\n    ' + ' '.join(r.choice(parts) for _ in range(r.randint(1, 14))) + '\n'
            try:
                ultc.Compiler().compile(src)
            except ultc.UltError:
                pass
            except Exception as e:
                self.fail('%s: %r\n%s' % (type(e).__name__, e, src))


class TextTests(unittest.TestCase):
    def test_texts_inside_the_holes_of_a_text(self):
        plan = ultc.Compiler().compile('''
use h "H" UltEventHolder
event h holder:
    n = 2
    print(f"{"a:}" if n > 1 else "b"}|{f"<{n}{"!"}>"}|{{}}|{n:F1}")
''')
        sim = Sim(plan)
        sim.fire('h', '_Event')
        self.assertEqual(sim.output, ['a:}|<2!>|{}|2.0'])

    def test_a_hole_that_is_not_closed(self):
        for text in ('f"{n"', 'f"{n + "a""', 'f"a {"'):
            with self.assertRaises(ultc.UltError):
                ultc.Compiler().compile('use h "H" UltEventHolder\nevent h holder:\n    n = 1\n    print(%s)\n' % text)


class WholeNumberTests(unittest.TestCase):
    SOURCE = """
event h holder:
    x%s = 1
    if go.activeSelf:
        x += 0.5
    print(x)
use h "H" UltEventHolder
use go "Go"
"""

    def test_a_name_without_a_type_may_get_a_fraction_later(self):
        sim = Sim(ultc.Compiler().compile(self.SOURCE % ''))
        sim.fire('h', '_Event')
        self.assertEqual(sim.output, ['1.5'])

    def test_a_written_type_is_kept(self):
        with self.assertRaisesRegex(ultc.UltError, "'x' takes a int, got float"):
            ultc.Compiler().compile(self.SOURCE % ': int')


class SemanticsTests(unittest.TestCase):
    def out(self, body, head=''):
        plan = ultc.Compiler().compile(head + 'use h "H" UltEventHolder\nevent h holder:\n' + ''.join(
            '    %s\n' % l for l in body.split('\n')))
        s = Sim(plan)
        s.fire('h', '_Event')
        self.assertEqual(s.errors, [])
        return s.output

    HIT = 'var n = 0\nfunc hit(x: bool) -> bool:\n    n += 1\n    print("hit")\n    return x\n'

    def test_logic_stops_at_the_first_answer(self):
        self.assertEqual(self.out('if n > 5 && hit(true):\n    print("a")\nif n < 5 || hit(true):\n    print("b")', self.HIT), ['b'])
        self.assertEqual(self.out('f = hit(false) && hit(true) && hit(true)\ng = hit(true) || hit(true)\nprint(f)\nprint(g)', self.HIT),
                         ['hit', 'hit', 'False', 'True'])

    def test_null_check_protects_the_rest_of_the_condition(self):
        self.assertEqual(self.out('if o != null && o.activeSelf:\n    print("on")\nelse:\n    print("none")', 'var o: GameObject\n'), ['none'])

    def test_plain_comparisons_stay_one_list(self):
        plan = ultc.Compiler().compile('use tf "" Transform\nvar a = 0\nflag f\nevent tf fixed:\n    a += 1\n    f = a > 1 && a < 5 && tf.position.y > 0\nevent tf update:\n    if f:\n        tf.position = up\n')
        self.assertEqual(len(plan['events']), 3)

    def test_name_assigned_in_every_branch_is_visible_after_it(self):
        self.assertEqual(self.out('if n > 5:\n    x = 1\nelse:\n    x = 2\nprint(x)', 'var n = 0\n'), ['2'])
        self.assertEqual(self.out('repeat i 3:\n    if i == 0:\n        s = "a"\n    else:\n        s = "b"\n    print(s + i)'), ['a0', 'b1', 'b2'])

    def test_name_without_a_value_on_some_path_is_refused(self):
        with self.assertRaisesRegex(ultc.UltError, "line 6: 'x' may have no value here"):
            self.out('if n > 5:\n    x = 1\nprint(x)', 'var n = 0\n')

    def test_auto_parameters(self):
        head = 'func twice(x: auto):\n    return x + x\n'
        self.assertEqual(self.out('print(twice(2))\nprint(twice("ab"))\nprint(twice(0.5))\nprint(twice(up).y)', head), ['4', 'abab', '1', '2'])

    def test_whole_number_division_and_remainder(self):
        self.assertEqual(self.out('print(div(-7, 2))\nprint(div(n, 2))\nprint(rem(n, 4))\nprint(rem(-7, 4))\nprint(div(7.5, 2))\nprint(trunc(x))\nprint(int(x))',
                                  'var n: int = -7\nvar x = -1.5\n'), ['-3', '-3', '-3', '-3', '3.75', '-1', '-2'])


if __name__ == '__main__':
    unittest.main()
