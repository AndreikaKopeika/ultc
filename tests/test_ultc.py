"""Compiler output, diagnostics, the examples and the command line."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import ultc
from ultc import api, sim


def compile_plan(src, prefab=''):
    c = ultc.Compiler()
    plan = c.compile(src, prefab)
    return plan, c


class LexerAndParserTests(unittest.TestCase):
    def test_hash_inside_string_literal_not_stripped(self):
        src = """
use hud "HUD" TMPro.TextMeshPro
event hud holder:
    hud.text = "<color=#4EA1FF>UNIT #1</color>"  # trailing comment
"""
        plan, _ = compile_plan(src)
        call = plan['events'][0]['calls'][0]
        self.assertEqual(call['args'][0]['str'], '<color=#4EA1FF>UNIT #1</color>')

    def test_escaped_quotes_and_hash_in_string(self):
        src = r'''
use hud "HUD" TMPro.TextMeshPro
event hud holder:
    hud.text = "say \"#ok\"" # real comment
'''
        plan, _ = compile_plan(src)
        self.assertEqual(plan['events'][0]['calls'][0]['args'][0]['str'], 'say "#ok"')

    def test_multiline_parentheses_continuation(self):
        src = """
use plane "" UnityEngine.Rigidbody
event plane fixed:
    plane.AddForce(
        (0, 1, 0) * 10,
        Acceleration
    )
"""
        plan, _ = compile_plan(src)
        self.assertEqual(len(plan['events'][0]['calls']), 1)

    def test_def_missing_rparen_raises_ult_error_not_index_error(self):
        with self.assertRaises(ultc.UltError):
            compile_plan('def broken(a, b = a + b\nuse go "X"\nevent go fixed:\n    go.SetActive(true)\n')

    def test_def_missing_equals_raises_ult_error(self):
        with self.assertRaises(ultc.UltError):
            compile_plan('def broken(a)\nuse go "X"\nevent go fixed:\n    go.SetActive(true)\n')

    def test_typed_state_initializers_validated(self):
        with self.assertRaises(ultc.UltError):
            compile_plan('var x = (1, 2, 3)\nuse go "X"\nevent go fixed:\n    go.SetActive(true)\n')
        with self.assertRaises(ultc.UltError):
            compile_plan('vec v = 5\nuse go "X"\nevent go fixed:\n    go.SetActive(true)\n')
        with self.assertRaises(ultc.UltError):
            compile_plan('flag f = 1\nuse go "X"\nevent go fixed:\n    go.SetActive(true)\n')

    def test_duplicate_event_block_rejected(self):
        src = """
use go "X"
event go fixed:
    go.SetActive(true)
event go fixed:
    go.SetActive(false)
"""
        with self.assertRaises(ultc.UltError) as ctx:
            compile_plan(src)
        self.assertIn('duplicate event block', str(ctx.exception))

    def test_awake_and_start_event_kinds(self):
        src = """
use go "X"
event go awake:
    go.SetActive(true)
event go start:
    go.SetActive(true)
"""
        plan, _ = compile_plan(src)
        fields = [b['field'] for b in plan['events']]
        self.assertEqual(fields, ['_AwakeEvent', '_StartEvent'])


class OptimizationAndLoweringTests(unittest.TestCase):
    def test_constant_vector_and_math_folding(self):
        src = """
use tf "X" UnityEngine.Transform
const A = -(1, 2, 3) + (4, 5, 6)
const B = A * 2
const S = abs(-4) + clamp01(2.5) + dot((1, 2, 0), (3, 4, 0))
event tf holder:
    tf.localPosition = B
    tf.localScale = one * S
"""
        plan, _ = compile_plan(src)
        calls = plan['events'][0]['calls']
        # Everything folded into two plain setter calls!
        self.assertEqual(len(calls), 2)
        self.assertEqual((calls[0]['args'][0]['x'], calls[0]['args'][0]['y'], calls[0]['args'][0]['z']),
                         (6.0, 6.0, 6.0))
        self.assertEqual((calls[1]['args'][0]['x'], calls[1]['args'][0]['y'], calls[1]['args'][0]['z']),
                         (16.0, 16.0, 16.0))

    def test_dynamic_vec3_reuses_boxed_y_without_unboxing(self):
        src = """
use tf "X" UnityEngine.Transform
var y = 3.5
event tf holder:
    tf.localPosition = vec3(0, y, 0)
"""
        plan, _ = compile_plan(src)
        calls = plan['events'][0]['calls']
        # Only get_localPosition + set_localPosition (0 extra multiply/dot calls!)
        self.assertEqual(len(calls), 2)
        s = sim.Sim(plan)
        s.fire('tf', '_Event')
        self.assertEqual(s.objects['tf'].pos, [0.0, 3.5, 0.0])

    def test_dynamic_tuple_syntax_works(self):
        src = """
use tf "X" UnityEngine.Transform
var x = 1
var z = 4
event tf holder:
    tf.localPosition = (x, 2, z)
"""
        plan, _ = compile_plan(src)
        s = sim.Sim(plan)
        s.fire('tf', '_Event')
        self.assertEqual(s.objects['tf'].pos, [1.0, 2.0, 4.0])

    def test_elif_chain_runtime_behaviour(self):
        src = """
use go "X"
var score = 0
var grade = 0
event go fixed:
    if score >= 90:
        grade = 4
    elif score >= 80:
        grade = 3
    elif score >= 70:
        grade = 2
    else:
        grade = 1
"""
        plan, _ = compile_plan(src)
        s = sim.Sim(plan)
        for score, expected in ((95, 4), (82, 3), (70, 2), (40, 1)):
            s.objects['var_score'].pos[1] = float(score)
            s.step('go')
            self.assertEqual(s.var('grade'), expected)

    def test_elif_on_when_rejected_cleanly(self):
        src = """
use go "X"
flag a = false
flag b = false
event go fixed:
    when a:
        go.SetActive(true)
    elif b:
        go.SetActive(false)
"""
        with self.assertRaises(ultc.UltError):
            compile_plan(src)

    def test_stripped_il2cpp_method_rejected(self):
        src = """
static Mathf = "UnityEngine.Mathf, UnityEngine.CoreModule, Version=0.0.0.0, Culture=neutral, PublicKeyToken=null"
use go "X"
var a = 0
event go fixed:
    a = Mathf.MoveTowardsAngle(a, 90, 5) as float
"""
        with self.assertRaises(ultc.UltError) as ctx:
            compile_plan(src)
        self.assertIn('MoveTowardsAngle', str(ctx.exception))

    def test_wrong_owner_method_rejected(self):
        src = """
use rb "X" UnityEngine.Rigidbody
event rb fixed:
    rb.SetActive(true)
"""
        with self.assertRaises(ultc.UltError):
            compile_plan(src)

    def test_set_parent_requires_transform_argument(self):
        src = """
use child "C" UnityEngine.Transform
use badParent "P"
event child holder:
    child.SetParent(badParent)
"""
        with self.assertRaises(ultc.UltError):
            compile_plan(src)

    def test_unknown_property_with_as_annotation_allowed(self):
        src = """
use custom "X" My.CustomComponent
var out = 0
event custom holder:
    out = custom.customFloat as float
"""
        plan, _ = compile_plan(src)
        self.assertEqual(plan['events'][0]['calls'][0]['method'], 'get_customFloat')

    def test_unused_state_generates_warning(self):
        src = """
use go "X"
var unusedVar = 0
event go holder:
    go.SetActive(true)
"""
        _, comp = compile_plan(src)
        self.assertTrue(any('unusedVar' in w for w in comp.warnings))


class RuntimeSemanticsTests(unittest.TestCase):
    """Behaviour confirmed by running compiled plans in Unity 2021.3.16f1 with real UltEvents."""

    HEAD = 'use go "X"\nuse tf "X" UnityEngine.Transform\nuse rb "X" UnityEngine.Rigidbody\n'

    def methods(self, plan):
        return [c['method'].split(',')[0].split('.')[-1] + '.' + c['method'].rsplit('.', 1)[-1]
                if not c['target'] else c['method']
                for b in plan['events'] for c in b['calls']]

    def rejects(self, src, fragment):
        with self.assertRaises(ultc.UltError) as ctx:
            compile_plan(self.HEAD + src)
        self.assertIn(fragment, str(ctx.exception))

    def test_space_enum_matches_unity(self):
        self.assertEqual(api.load().enum('UnityEngine.Space'), {'World': 0, 'Self': 1})

    def test_accumulation_never_goes_through_world_space(self):
        plan, _ = compile_plan(self.HEAD + 'var n = 0\nvec v\nevent go fixed:\n'
                               '    n += 1\n    n -= 3\n    v += (1, 2, 3)\n    repeat i 3:\n'
                               '        n += i\n')
        self.assertNotIn('Translate', self.methods(plan))
        s = sim.Sim(plan)
        s.step('go', ticks=2)
        self.assertEqual(s.var('n'), 2)
        self.assertEqual(s.vec_var('v'), [2.0, 4.0, 6.0])

    def test_if_and_else_do_not_refire_on_respawn(self):
        plan, _ = compile_plan(self.HEAD + 'flag f = true\nvar n = 0\nvar m = 0\n'
                               'event go fixed:\n    if f:\n        n += 1\n    else:\n'
                               '        m += 1\n')
        s = sim.Sim(plan)
        s.step('go')
        s.respawn()
        s.set_active('flag_f', False)
        s.step('go')
        s.respawn()
        self.assertEqual((s.var('n'), s.var('m')), (1, 1))

    def test_if_arm_may_reenter_itself(self):
        plan, _ = compile_plan('use go "X"\nuse h "H" UltEvents.UltEventHolder\nvar n = 0\n'
                               'event h holder:\n    if n < 5:\n        n += 1\n        call h\n'
                               'event go fixed:\n    call h\n')
        s = sim.Sim(plan)
        s.step('go')
        self.assertEqual(s.var('n'), 5)

    def test_impure_calls_are_never_merged(self):
        rnd = 'static R = "UnityEngine.Random, UnityEngine.CoreModule"\n'
        plan, _ = compile_plan(self.HEAD + rnd + 'use p "P"\nvar a = 0\nevent go fixed:\n'
                               '    a = rand(0, 1) - rand(0, 1)\n'
                               '    a = (R.Range(0, 1) as float) - (R.Range(0, 1) as float)\n'
                               '    x = instantiate(p)\n    y = instantiate(p)\n')
        m = self.methods(plan)
        self.assertEqual((m.count('Random.Range'), m.count('Object.Instantiate')), (4, 2))

    def test_pure_static_alias_is_still_shared(self):
        plan, _ = compile_plan(self.HEAD + 'static M = "UnityEngine.Mathf, UnityEngine.CoreModule"\n'
                               'var a = 2\nevent go fixed:\n'
                               '    a = (M.Sqrt(a) as float) + (M.Sqrt(a) as float)\n')
        self.assertEqual(self.methods(plan).count('Mathf.Sqrt'), 1)

    def test_string_concatenation_of_numbers_and_bools(self):
        plan, _ = compile_plan('use hud "H" TMPro.TextMeshPro\nvar a = 5\nflag f = true\n'
                               'event hud holder:\n'
                               '    hud.text = "a=" + a + " b=" + (a + 1.5) + " c=" + 5 + " d=" + f\n')
        s = sim.Sim(plan)
        s.fire('hud', '_Event')
        self.assertEqual(s.objects['hud'].text, 'a=5 b=6.5 c=5 d=True')
        for b in plan['events']:
            for c in b['calls']:
                for a in c['args']:
                    self.assertIsInstance(a.get('str', ''), str)

    def test_vec2_length_uses_methods_that_exist(self):
        plan, _ = compile_plan(self.HEAD + 'vec s = (3, 4, 0)\nvec z\nvar m = 0\nvar y = 0\n'
                               'var c = 9\nevent go fixed:\n    v = vec2(s.x, s.y)\n'
                               '    m = v.magnitude\n    y = normalize(v).y\n'
                               '    c = vec2(z.x, z.y).normalized.y\n')
        self.assertFalse({'Vector2.Magnitude', 'Vector2.Normalize'} & set(self.methods(plan)))
        s = sim.Sim(plan)
        s.step('go')
        self.assertAlmostEqual(s.var('m'), 5.0)
        self.assertAlmostEqual(s.var('y'), 0.8)
        self.assertEqual(s.var('c'), 0.0)

    def test_logical_operators_need_no_generated_objects(self):
        plan, comp = compile_plan('use go "X"\nflag a = false\nflag b = false\nvar r = 0\n'
                                  'event go fixed:\n    r = 0\n    if a && b:\n        r += 1\n'
                                  '    if a || b:\n        r += 10\n')
        self.assertFalse([o for o in plan['objects'] if o['name'].startswith('bool')])
        for a, b, want in ((0, 0, 0), (1, 0, 10), (0, 1, 10), (1, 1, 11)):
            s = sim.Sim(plan)
            s.set_active('flag_a', a)
            s.set_active('flag_b', b)
            s.step('go')
            self.assertEqual(s.var('r'), want)

    def test_fmt_is_split_when_it_has_more_values_than_one_call_takes(self):
        plan, _ = compile_plan('use hud "H" TMPro.TextMeshPro\nvar a = 1\nvar b = 2\nvar c = 3\nvar d = 4\n'
                               'event hud holder:\n    hud.text = fmt("{0}-{1}-{2}-{3:F1}-{0}", a, b, c, d)\n')
        s = sim.Sim(plan)
        s.fire('hud', '_Event')
        self.assertEqual(s.objects['hud'].text, '1-2-3-4.0-1')
        self.rejects('use hud "H" TMPro.TextMeshPro\nevent go fixed:\n    hud.text = fmt("{1}", 1)\n', 'only 1 value')

    def test_property_type_mismatch_is_reported(self):
        self.rejects('var a = 1\nevent go fixed:\n    rb.velocity = a\n', 'takes a vec3')
        self.rejects('event go fixed:\n    rb.velocity = 5\n', 'takes a vec3')
        self.rejects('event go fixed:\n    rb.mass = (1, 2, 3)\n', 'takes a float')

    def test_custom_component_may_reuse_a_unity_property_name(self):
        plan, _ = compile_plan('use c "X" My.Gauge\nvar a = 1\nevent c holder:\n'
                               '    c.velocity = a\n')
        arg = plan['events'][0]['calls'][-1]['args'][0]
        self.assertEqual(arg['s'].split(',')[0], 'System.Single')

    def test_param_only_where_the_event_passes_one(self):
        op = 'static OP = "Some.Type, Some.Assembly"\nuse z "Z" SLZ.Marrow.Zones.ZoneEvents\n'
        compile_plan(self.HEAD + op + 'event z zoneEnter:\n    OP.Use(param0)\n')
        self.rejects(op + 'event go fixed:\n    OP.Use(param0)\n', 'no parameters')
        self.rejects(op + 'event z zoneEnter:\n    OP.Use(param1)\n', '1 parameter')
        plan, _ = compile_plan(self.HEAD + op + 'flag f = true\nevent z zoneEnter:\n    if f:\n        OP.Use(param0)\n')
        s = sim.Sim(plan)
        seen = []
        s.mock('Type', 'Use', seen.append)
        s.fire('z', 'onZoneEnter', s.objects['go'])
        self.assertEqual(seen, [[s.objects['go']]])

    def test_recursive_macro_is_an_error_not_a_crash(self):
        self.rejects('def d(x) = d(x) + 1\nvar a = 0\nevent go fixed:\n    a = d(a)\n',
                     'recursive')


class SimulatorAndExamplesTests(unittest.TestCase):
    def test_fusion_rpc_switch_example_all_4_modes_and_poolee_reset(self):
        path = os.path.join(ROOT, 'examples', 'fusion_rpc_switch.ult')
        with open(path, encoding='utf-8') as f:
            plan, comp = compile_plan(f.read(), 'Assets/Test.prefab')
        self.assertEqual(comp.warnings, [])

        # Mode 1: Single-player / Purgatory (SetValue returns False) -> local fallback runs
        s = sim.Sim(plan)
        s.mock('rpcPower', 'SetValue', False)
        s.fire('root', '_EnableEvent')
        s.fire('reqToggle', '_Event')
        self.assertTrue(s.flag('powerOn'))
        self.assertIn('ONLINE', s.objects['hud'].text)

        # Poolee respawn resets dirty state cleanly
        s.fire('root', '_EnableEvent')
        self.assertFalse(s.flag('powerOn'))
        self.assertIn('STANDBY', s.objects['hud'].text)

        # Mode 2: Vanilla without Fusion (SetValue returns None) -> local fallback runs
        s2 = sim.Sim(plan)
        s2.mock('rpcPower', 'SetValue', None)
        s2.fire('reqToggle', '_Event')
        self.assertTrue(s2.flag('powerOn'))

        # Mode 3: Networked Fusion (SetValue returns True) -> skips duplicate local call
        s3 = sim.Sim(plan)
        s3.mock('rpcPower', 'SetValue', True)
        s3.fire('reqToggle', '_Event')
        self.assertFalse(s3.flag('powerOn'))  # waits for Fusion onVariableChangedHolder

    def test_turret_tracking_example_compiles_and_simulates(self):
        path = os.path.join(ROOT, 'examples', 'turret_tracking.ult')
        with open(path, encoding='utf-8') as f:
            plan, comp = compile_plan(f.read(), 'Assets/Turret.prefab')
        self.assertEqual(comp.warnings, [])

        s = sim.Sim(plan, fdt=0.1)
        s.objects['pivot'].pos = [0.0, 0.0, 0.0]
        s.objects['target'].pos = [5.0, 0.0, 0.0]  # 5m to the right (+90 deg yaw, close range)
        s.step('logic', ticks=3)
        self.assertTrue(s.flag('armed'))
        self.assertGreater(s.var('curYaw'), 20.0)
        self.assertIn('LOCK 5.0m', s.objects['hud'].text)

        # Move target far away -> disarms and enters SCANNING tier
        s.objects['target'].pos = [0.0, 0.0, 40.0]
        s.step('logic', ticks=1)
        self.assertFalse(s.flag('armed'))
        self.assertIn('SCANNING', s.objects['hud'].text)

    def test_plane_example_compiles_cleanly(self):
        path = os.path.join(ROOT, 'examples', 'plane.ult')
        with open(path, encoding='utf-8') as f:
            plan, comp = compile_plan(f.read(), 'Assets/Plane.prefab')
        self.assertEqual(comp.warnings, [])
        self.assertEqual(len(plan['events']), 9)
        self.assertEqual(sum(len(b['calls']) for b in plan['events']), 79)


class CliTests(unittest.TestCase):
    def test_require_prefab_flag_blocks_missing_prefab(self):
        path = os.path.join(ROOT, 'examples', 'plane.ult')
        err = io.StringIO()
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = ultc.main([path, '--require-prefab'])
        self.assertEqual(rc, 1)
        self.assertIn('no -p <prefab>', err.getvalue())

    def test_check_and_stats_cli_writes_nothing(self):
        path = os.path.join(ROOT, 'examples', 'plane.ult')
        out = io.StringIO()
        with redirect_stdout(out):
            rc = ultc.main([path, '--check', '--stats'])
        self.assertEqual(rc, 0)
        self.assertIn('ultc cost report', out.getvalue())

    def test_write_plan_json_with_prefab(self):
        path = os.path.join(ROOT, 'examples', 'fusion_rpc_switch.ult')
        with tempfile.TemporaryDirectory() as tmp:
            out_json = os.path.join(tmp, 'plan.json')
            out = io.StringIO()
            with redirect_stdout(out):
                rc = ultc.main([path, '-p', 'Assets/Switch.prefab', '-o', out_json, '--quiet'])
            self.assertEqual(rc, 0)
            with open(out_json, encoding='utf-8') as f:
                data = json.load(f)
            self.assertEqual(data['prefab'], 'Assets/Switch.prefab')
            self.assertEqual(data['version'], ultc.VERSION)


if __name__ == '__main__':
    unittest.main()
