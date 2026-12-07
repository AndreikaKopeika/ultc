"""Comprehensive unit & integration test suite for ultc and ultsim."""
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
import ultsim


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
        s = ultsim.Sim(plan)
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
        s = ultsim.Sim(plan)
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
        s = ultsim.Sim(plan)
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


class SimulatorAndExamplesTests(unittest.TestCase):
    def test_builtin_ultsim_selftest_passes(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = ultsim.selftest()
        self.assertEqual(rc, 0, buf.getvalue())

    def test_fusion_rpc_switch_example_all_4_modes_and_poolee_reset(self):
        path = os.path.join(ROOT, 'examples', 'fusion_rpc_switch.ult')
        with open(path, encoding='utf-8') as f:
            plan, comp = compile_plan(f.read(), 'Assets/Test.prefab')
        self.assertEqual(comp.warnings, [])

        # Mode 1: Single-player / Purgatory (SetValue returns False) -> local fallback runs
        s = ultsim.Sim(plan)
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
        s2 = ultsim.Sim(plan)
        s2.mock('rpcPower', 'SetValue', None)
        s2.fire('reqToggle', '_Event')
        self.assertTrue(s2.flag('powerOn'))

        # Mode 3: Networked Fusion (SetValue returns True) -> skips duplicate local call
        s3 = ultsim.Sim(plan)
        s3.mock('rpcPower', 'SetValue', True)
        s3.fire('reqToggle', '_Event')
        self.assertFalse(s3.flag('powerOn'))  # waits for Fusion onVariableChangedHolder

    def test_turret_tracking_example_compiles_and_simulates(self):
        path = os.path.join(ROOT, 'examples', 'turret_tracking.ult')
        with open(path, encoding='utf-8') as f:
            plan, comp = compile_plan(f.read(), 'Assets/Turret.prefab')
        self.assertEqual(comp.warnings, [])

        s = ultsim.Sim(plan, fdt=0.1)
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
        self.assertEqual(sum(len(b['calls']) for b in plan['events']), 101)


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
