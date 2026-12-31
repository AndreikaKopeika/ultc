"""What compiled programs do when they run, checked with the simulator."""
import unittest

import ultc
from ultc.sim import Sim


def compile_src(src):
    return ultc.Compiler().compile(src, '')


class BehaviourTests(unittest.TestCase):
    def test_branch_is_exclusive(self):
        p = compile_src('use go "X"\nflag f = false\nvar a = 0\nvar b = 0\n\n'
                        'event go fixed:\n    a = 0\n    b = 0\n'
                        '    if f:\n        a = 1\n    else:\n        b = 1\n')
        s = Sim(p)
        s.step('go')
        assert (s.var('a'), s.var('b')) == (0, 1)
        s.set_active('flag_f', True)
        s.step('go')
        assert (s.var('a'), s.var('b')) == (1, 0)

    def test_if_is_level_triggered(self):
        p = compile_src('use go "X"\nflag f = true\nvar n = 0\n\n'
                        'event go fixed:\n    if f:\n        n += 1\n')
        s = Sim(p)
        s.step('go', ticks=3)
        assert s.var('n') == 3

    def test_when_is_edge_triggered(self):
        p = compile_src('use go "X"\nflag f = true\nvar n = 0\n\n'
                        'event go fixed:\n    when f:\n        n += 1\n')
        s = Sim(p)
        s.step('go', ticks=3)
        assert s.var('n') == 1

    def test_write_then_read_sees_the_write(self):
        p = compile_src('use go "X"\nvar a = 0\nvar b = 0\n\n'
                        'event go fixed:\n    a = 5\n    b = a + 1\n')
        s = Sim(p)
        s.step('go')
        assert s.var('b') == 6

    def test_state_survives_between_ticks(self):
        p = compile_src('use go "X"\nvar n = 0\n\nevent go fixed:\n    n += 2\n')
        s = Sim(p)
        s.step('go', ticks=4)
        assert s.var('n') == 8

    def test_arithmetic_is_exact(self):
        p = compile_src('use go "X"\nvar r = 0\n\n'
                        'event go fixed:\n    r = (3 + 4) * 2 - 6 / 3\n')
        s = Sim(p)
        s.step('go')
        assert abs(s.var('r') - 12) < 1e-6

    def test_comparisons_are_right(self):
        p = compile_src('use go "X"\nvar hi = 0\nvar lo = 0\nvar eq = 0\n\n'
                        'event go fixed:\n    hi = 0\n    lo = 0\n    eq = 0\n'
                        '    if 5 >= 3:\n        hi = 1\n'
                        '    if 5 <= 3:\n        lo = 1\n'
                        '    if 3 >= 3:\n        eq = 1\n')
        s = Sim(p)
        s.step('go')
        assert (s.var('hi'), s.var('lo'), s.var('eq')) == (1, 0, 1)

    def test_nested_branches_work(self):
        p = compile_src('use go "X"\nflag a = true\nflag b = false\nvar hit = 0\n\n'
                        'event go fixed:\n    hit = 0\n'
                        '    if a:\n        if !b:\n            hit = 1\n')
        s = Sim(p)
        s.step('go')
        assert s.var('hit') == 1
        s.set_active('flag_b', True)
        s.step('go')
        assert s.var('hit') == 0

    def test_elif_chains_are_exclusive(self):
        p = compile_src("""
use go "X"
var x = 0
var tier = 0

event go fixed:
    if x < 10:
        tier = 1
    elif x < 20:
        tier = 2
    elif x < 30:
        tier = 3
    else:
        tier = 4
""")
        s = Sim(p)
        for val, want in ((5, 1), (15, 2), (25, 3), (35, 4)):
            s.objects['var_x'].pos[1] = float(val)
            s.step('go')
            assert s.var('tier') == want, 'x=%g gave tier=%g, want %g' % (val, s.var('tier'), want)

    def test_repeat_runs_exactly_n_times(self):
        p = compile_src('use go "X"\nvar n = 0\n\n'
                        'event go fixed:\n    n = 0\n    repeat i 4:\n        n += 1\n')
        s = Sim(p)
        s.step('go')
        assert s.var('n') == 4

    def test_while_terminates_on_a_false_condition(self):
        p = compile_src('use go "X"\nvar n = 0\nvar guard = 0\n\n'
                        'event go fixed:\n    guard = 0\n    while guard >= 1:\n'
                        '        n += 1\n        guard -= 1\n')
        s = Sim(p)
        s.step('go')
        assert s.var('n') == 0

    def test_flag_assignment_round_trips(self):
        p = compile_src('use go "X"\nflag f = false\nvar seen = 0\n\n'
                        'event go fixed:\n    seen = 0\n    f = true\n'
                        '    if f:\n        seen = 1\n')
        s = Sim(p)
        s.step('go')
        assert s.var('seen') == 1

    def test_and_or_are_correct(self):
        p = compile_src("""
use go "X"
flag a = false
flag b = false
var andv = 0
var orv = 0

event go fixed:
    andv = 0
    orv = 0
    if a && b:
        andv = 1
    if a || b:
        orv = 1
""")
        for av, bv, want_and, want_or in ((0, 0, 0, 0), (1, 0, 0, 1),
                                          (0, 1, 0, 1), (1, 1, 1, 1)):
            s = Sim(p)
            s.set_active('flag_a', bool(av))
            s.set_active('flag_b', bool(bv))
            s.step('go')
            assert (s.var('andv'), s.var('orv')) == (want_and, want_or)

    def test_when_else_is_edge_triggered_both_ways(self):
        p = compile_src("""
use go "X"
flag f = false
var on = 0

event go fixed:
    when f:
        on += 1
    else:
        on += 100
""")
        s = Sim(p)
        s.step('go', ticks=3)
        assert s.var('on') == 0
        s.set_active('flag_f', True)
        s.step('go', ticks=3)
        assert s.var('on') == 1

    def test_vec_variables_round_trip(self):
        p = compile_src("""
use go "X"
vec v
var out = 0

event go fixed:
    v = (1, 2, 3)
    out = dot(v, (0, 1, 0))
""")
        s = Sim(p)
        s.step('go')
        assert s.var('out') == 2

    def test_dynamic_vec3_and_vec2_construct_correctly(self):
        p = compile_src("""
use go "X"
var a = 2
var b = 5
var c = -3
vec out3
var out2y = 0

event go fixed:
    out3 = vec3(a, b, c)
    v2 = vec2(a + 1, b * 2)
    out2y = v2.y
""")
        s = Sim(p)
        s.step('go')
        assert s.vec_var('out3') == [2.0, 5.0, -3.0], 'out3=%r' % (s.vec_var('out3'),)
        assert s.var('out2y') == 10.0, 'out2y=%g' % s.var('out2y')

    def test_hash_inside_string_literal_survives(self):
        p = compile_src("""
use hud "HUD" TMPro.TextMeshPro

event hud holder:
    hud.text = "<color=#4EA1FF>ALT #1</color>"  # real comment
""")
        s = Sim(p)
        s.fire('hud', '_Event')
        assert s.objects['hud'].text == '<color=#4EA1FF>ALT #1</color>'

    def test_fusion_rpc_4mode_fallback_works(self):
        p = compile_src("""
use req "Req" UltEvents.UltEventHolder
use rpc "RPC" LabFusion.Marrow.Integration.RPCBool
var localApplied = 0

event req holder:
    if (rpc.SetValue(true) as bool) != true:
        localApplied += 1
""")
        for ret_val, want in ((True, 0), (False, 1), (None, 1)):
            s = Sim(p)
            s.mock('rpc', 'SetValue', lambda _a, rv=ret_val: rv)
            s.fire('req', '_Event')
            assert s.var('localApplied') == want, 'SetValue=%r gave %g' % (ret_val, s.var('localApplied'))

    def test_movetoangle_wraps_shortest_path(self):
        p = compile_src("""
use go "X"
var cur = 175

event go fixed:
    cur = movetoangle(cur, -175, 4)
""")
        s = Sim(p)
        s.step('go')
        assert abs(s.var('cur') - 179.0) < 1e-4, 'cur=%g' % s.var('cur')
        s.step('go')
        assert abs(s.var('cur') - 183.0) < 1e-4, 'cur=%g' % s.var('cur')

    def test_minus_equals_subtracts(self):
        p = compile_src('use go "X"\nvar n = 10\n\nevent go fixed:\n    n -= 3\n')
        s = Sim(p)
        s.step('go', ticks=2)
        assert s.var('n') == 4

    def test_state_crosses_blocks(self):
        p = compile_src('use go "X"\nuse other "Y"\nvar n = 0\n\n'
                        'event other holder:\n    n = 7\n\n'
                        'event go fixed:\n    n += 1\n')
        s = Sim(p)
        s.fire('other', '_Event')
        s.step('go')
        assert s.var('n') == 8

    def test_while_counts_down(self):
        p = compile_src('use go "X"\nvar i = 0\nvar n = 0\n\n'
                        'event go fixed:\n    i = 3\n    n = 0\n'
                        '    while i >= 1:\n        n += 1\n        i -= 1\n')
        s = Sim(p)
        s.step('go')
        assert s.var('n') == 3

    def test_modulo_wraps_positive(self):
        p = compile_src('use go "X"\nvar r = 0\n\nevent go fixed:\n    r = 370 % 360\n')
        s = Sim(p)
        s.step('go')
        assert abs(s.var('r') - 10) < 1e-4

    def test_unary_minus_and_const_vector_folding(self):
        p = compile_src("""
use go "X"
const K = -2
const V = -(1, 2, 3) + (4, 5, 6)
var r = 0
vec out

event go fixed:
    r = -K * abs(-3)
    out = V * 2
""")
        s = Sim(p)
        s.step('go')
        assert s.var('r') == 6.0
        assert s.vec_var('out') == [6.0, 6.0, 6.0]

    def test_branch_inside_branch_keeps_state(self):
        p = compile_src('use go "X"\nflag a = true\nvar n = 0\n\n'
                        'event go fixed:\n    n = 0\n    if a:\n        n += 1\n'
                        '        if a:\n            n += 10\n')
        s = Sim(p)
        s.step('go')
        assert s.var('n') == 11

    def test_not_of_a_flag(self):
        p = compile_src('use go "X"\nflag f = true\nvar n = 0\n\n'
                        'event go fixed:\n    n = 0\n    if !f:\n        n = 1\n')
        s = Sim(p)
        s.step('go')
        assert s.var('n') == 0
        s.set_active('flag_f', False)
        s.step('go')
        assert s.var('n') == 1

    def test_timer_body_runs_once_per_tick(self):
        p = compile_src("""
use go "X"
var n = 0

timer tick 0.5:
    n += 1
    call tick

event go holder:
    call tick
""")
        s = Sim(p)
        s.fire('go', '_Event')
        for _ in range(3):
            s.flush_timers()
        assert s.var('n') == 3

    def test_names_of_generated_objects_avoid_the_names_of_the_script(self):
        p = compile_src("""
use go "Go" UltEventHolder
use var_n "A" GameObject
use if_1 "B" GameObject
use timer_tick "C" GameObject
use func_f "D" GameObject
var n = 0
var x_1 = 5

timer tick 0.5:
    n += 10

func f(x):
    if x > 2:
        return
    n += x
    tick.Invoke()

event go holder:
    f(1)
    f(2)
    if n > 2:
        if_1.SetActive(false)
        var_n.SetActive(false)
        timer_tick.SetActive(false)
        func_f.SetActive(false)
""")
        names = [t['name'] for t in p['targets']]
        assert len(names) == len(set(names))
        s = Sim(p)
        s.fire('go', '_Event')
        s.flush_timers()
        assert s.value('n') == 23, s.value('n')
        assert [s.by_path[x].active for x in 'ABCD'] == [False] * 4
        assert {o['path'] for o in p['objects']}.isdisjoint('ABCD')

    def test_a_component_is_enabled_until_it_is_switched_off(self):
        s = Sim(compile_src("""
use go "Go" UltEventHolder
use sound "S" AudioSource

event go holder:
    print(f"{sound.enabled} {sound.isActiveAndEnabled}")
    sound.gameObject.SetActive(false)
    print(f"{sound.enabled} {sound.isActiveAndEnabled}")
    sound.enabled = false
    print(sound.enabled)
"""))
        s.fire('go', '_Event')
        assert s.output == ['True True', 'True False', 'False'], s.output

    def test_string_format_renders_values(self):
        p = compile_src("""
use hud "HUD" TMPro.TextMeshPro
var spd = 42.6

event hud holder:
    hud.text = fmt("SPD {0:F1} m/s", spd)
""")
        s = Sim(p)
        s.fire('hud', '_Event')
        assert s.objects['hud'].text == 'SPD 42.6 m/s', 'got %r' % s.objects['hud'].text


if __name__ == '__main__':
    unittest.main()
