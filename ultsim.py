"""ultsim - interpret a compiled ultc plan (or .ult source) and verify runtime behaviour.

    python ultsim.py --selftest
    python ultsim.py flight.ult --block liftGo:_FixedUpdateEvent --steps 5 --trace
    python ultsim.py plan.json --block logic:_FixedUpdateEvent --steps 10

Compiling cleanly only proves syntax; executing proves semantics. ultsim models
UltEvents and Unity closely enough to catch wrong branches, stale CSE reads,
broken pooling resets, and LabFusion offline/networked fallback logic in milliseconds:

  * a call list is evaluated in order, and call N can read call M<N's return value;
  * SetActive fires OnEnable/OnDisable synchronously, before the caller's next call;
  * Transform.localPosition and GameObject.activeSelf are the only persistent storage;
  * an unbindable call returns None without throwing.
"""
import argparse
import json
import math
import os
import re
import sys

V3 = 'UnityEngine.Vector3'
V2 = 'UnityEngine.Vector2'
QUAT = 'UnityEngine.Quaternion'
MAX_DEPTH = 64


def vec(x=0.0, y=0.0, z=0.0):
    return [float(x), float(y), float(z)]


def vec2(x=0.0, y=0.0):
    return [float(x), float(y)]


def _quat_from_euler(ex, ey, ez):
    """Unity intrinsic Z-X-Y Euler degrees -> [x, y, z, w]."""
    rx, ry, rz = math.radians(ex) * 0.5, math.radians(ey) * 0.5, math.radians(ez) * 0.5
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    return [
        cy * sx * cz + sy * cx * sz,
        sy * cx * cz - cy * sx * sz,
        cy * cx * sz - sy * sx * cz,
        cy * cx * cz + sy * sx * sz,
    ]


def _quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ]


def _quat_inv(q):
    x, y, z, w = q
    n2 = x * x + y * y + z * z + w * w
    if n2 == 0.0:
        return [0.0, 0.0, 0.0, 1.0]
    return [-x / n2, -y / n2, -z / n2, w / n2]


def _quat_rot_vec(q, v):
    qv = [v[0], v[1], v[2], 0.0]
    r = _quat_mul(_quat_mul(q, qv), _quat_inv(q))
    return [r[0], r[1], r[2]]


def _csharp_format(fmt_str, values):
    """Best-effort C# String.Format ({0}, {0:F1}, {1:000}) for HUD/telemetry tests."""
    def repl(m):
        idx = int(m.group(1))
        spec = m.group(2)
        if idx >= len(values):
            return m.group(0)
        val = values[idx]
        if not spec:
            if isinstance(val, float) and val.is_integer():
                return str(int(val))
            return str(val)
        if spec[0] in ('F', 'f'):
            prec = int(spec[1:]) if len(spec) > 1 else 2
            return ('%.' + str(prec) + 'f') % float(val)
        if set(spec) == {'0'}:
            return ('%0' + str(len(spec)) + 'd') % int(round(float(val)))
        return str(val)

    return re.sub(r'\{(\d+)(?::([^}]+))?\}', repl, fmt_str)


class Obj:
    def __init__(self, name, active=True, pos=None):
        self.name = name
        self.active = active
        self.pos = pos or vec()
        self.euler = vec()
        self.rot = [0.0, 0.0, 0.0, 1.0]
        self.scale = vec(1.0, 1.0, 1.0)
        self.velocity = vec()
        self.angular_velocity = vec()
        self.text = ''
        self.parent = None
        self.props = {}


class Sim:
    def __init__(self, plan, trace=False, dt=0.02, fdt=0.02):
        self.trace = trace
        self.log = []
        self.objects = {}
        self.blocks = {}
        self.depth = 0
        self.pending = []            # delayed timers: (target, field)
        self.dt = float(dt)
        self.fdt = float(fdt)
        self.time = 0.0
        self.gravity = vec(0.0, -9.81, 0.0)
        self.mocks = {}              # (target, method) -> callable or constant

        for o in plan.get('objects', []):
            self.objects[o['name']] = Obj(o['name'], bool(o.get('active', True)),
                                          vec(o.get('x', 0), o.get('y', 0), o.get('z', 0)))
        self.component = {}
        for t in plan.get('targets', []):
            self.objects.setdefault(t['name'], Obj(t['name']))
            self.component[t['name']] = t.get('component', '')
        for b in plan['events']:
            self.blocks.setdefault((b['target'], b['field']), []).extend(b['calls'])

    # -- mocking & state helpers -----------------------------------------------------

    def mock(self, target, method, handler):
        """Override an instance method/getter with a value or callable(args) -> result."""
        self.mocks[(target, method)] = handler
        return self

    def var(self, name):
        """A float variable's value: the Y of its Transform's localPosition."""
        key = name if name in self.objects else ('var_' + name)
        return self.objects[key].pos[1]

    def vec_var(self, name):
        key = name if name in self.objects else ('vec_' + name)
        return list(self.objects[key].pos)

    def flag(self, name):
        key = name if name in self.objects else ('flag_' + name)
        return self.objects[key].active

    # -- driving ---------------------------------------------------------------------

    def set_active(self, name, value):
        o = self.objects.setdefault(name, Obj(name))
        value = bool(value)
        if o.active == value:
            return
        o.active = value
        self.fire(name, '_EnableEvent' if value else '_DisableEvent')

    def fire(self, target, field, param=None):
        calls = self.blocks.get((target, field))
        if not calls:
            return
        if self.depth > MAX_DEPTH:
            raise RuntimeError('runaway recursion at %s.%s' % (target, field))
        if self.trace:
            print('%s-> %s.%s' % ('  ' * self.depth, target, field))
        self.depth += 1
        try:
            self.run(calls, param=param)
        finally:
            self.depth -= 1

    def run(self, calls, param=None):
        rets = []
        for idx, c in enumerate(calls):
            args = [self.decode(a, rets, param) for a in c['args']]
            res = self.call(c, args)
            rets.append(res)
            if self.trace:
                head = (c['target'] + '.' + c['method']) if c['target'] else c['method'].split(',')[0].split('.')[-1] + '.' + c['method'].rsplit('.', 1)[-1]
                print('%s$%-2d %s(%s) => %r' % ('  ' * self.depth, idx, head,
                                                ', '.join(repr(x) for x in args), res))
        return rets

    def decode(self, a, rets, param):
        t = a['t']
        if t == 1:
            return bool(a.get('i'))
        if t == 2:
            return a.get('str', '')
        if t == 3 or t == 4:
            return a.get('i', 0)
        if t == 5:
            return float(a.get('x', 0.0))
        if t == 6:
            return [float(a.get('x', 0)), float(a.get('y', 0))]
        if t == 7:
            return vec(a.get('x', 0), a.get('y', 0), a.get('z', 0))
        if t == 13:
            return self.objects.setdefault(a.get('target'), Obj(a.get('target')))
        if t == 14:
            return param
        if t == 15:
            return rets[a['i']]
        raise RuntimeError('unknown argument type %d' % t)

    # -- the two kinds of call ---------------------------------------------------------

    def call(self, c, args):
        if c['target']:
            return self.instance(c['target'], c['method'], args)
        method = c['method'].rsplit('.', 1)[1]
        type_name = c['method'].rsplit('.', 1)[0].split(',')[0]
        return self.static(type_name, method, args)

    def instance(self, target, method, args):
        if (target, method) in self.mocks:
            h = self.mocks[(target, method)]
            return h(args) if callable(h) else h

        o = self.objects.setdefault(target, Obj(target))
        if method == 'SetActive':
            self.set_active(target, args[0])
            return None
        if method in ('get_activeInHierarchy', 'get_activeSelf'):
            return o.active
        if method == 'set_localPosition':
            o.pos = list(args[0])
            return None
        if method in ('get_localPosition', 'get_position'):
            return list(o.pos)
        if method == 'set_localEulerAngles':
            o.euler = list(args[0])
            o.rot = _quat_from_euler(*o.euler)
            return None
        if method in ('get_localEulerAngles', 'get_eulerAngles'):
            return list(o.euler)
        if method in ('set_localRotation', 'set_rotation'):
            o.rot = list(args[0])
            return None
        if method in ('get_localRotation', 'get_rotation'):
            return list(o.rot)
        if method == 'set_localScale':
            o.scale = list(args[0])
            return None
        if method == 'get_localScale':
            return list(o.scale)
        if method == 'get_velocity':
            return list(o.velocity)
        if method == 'set_velocity':
            o.velocity = list(args[0])
            return None
        if method == 'get_angularVelocity':
            return list(o.angular_velocity)
        if method == 'get_up':
            return _quat_rot_vec(o.rot, [0.0, 1.0, 0.0])
        if method == 'get_forward':
            return _quat_rot_vec(o.rot, [0.0, 0.0, 1.0])
        if method == 'get_right':
            return _quat_rot_vec(o.rot, [1.0, 0.0, 0.0])
        if method == 'Translate':
            o.pos = [o.pos[i] + args[0][i] for i in range(3)]
            return None
        if method == 'set_text':
            o.text = str(args[0])
            return None
        if method == 'get_text':
            return o.text
        if method == 'Invoke':
            if 'Delayed' in self.component.get(target, ''):
                self.pending.append((target, '_Event'))
            else:
                self.fire(target, '_Event')
            return None
        if method.startswith('set_'):
            o.props[method[4:]] = args[0] if args else None
            return None
        if method.startswith('get_'):
            prop = method[4:]
            if prop in o.props:
                return o.props[prop]
            return vec()
        self.log.append((target, method, list(args)))
        return None

    def static(self, type_name, method, a):
        if type_name == V3:
            if method == 'op_Addition':
                return [a[0][i] + a[1][i] for i in range(3)]
            if method == 'op_Subtraction':
                return [a[0][i] - a[1][i] for i in range(3)]
            if method == 'op_Multiply':
                v, s = (a[0], a[1]) if isinstance(a[0], list) else (a[1], a[0])
                return [v[i] * s for i in range(3)]
            if method == 'op_Division':
                return [a[0][i] / a[1] for i in range(3)]
            if method == 'Dot':
                return sum(a[0][i] * a[1][i] for i in range(3))
            if method == 'Cross':
                p, q = a[0], a[1]
                return [p[1] * q[2] - p[2] * q[1],
                        p[2] * q[0] - p[0] * q[2],
                        p[0] * q[1] - p[1] * q[0]]
            if method == 'Scale':
                return [a[0][i] * a[1][i] for i in range(3)]
            if method == 'Magnitude':
                return math.sqrt(sum(x * x for x in a[0]))
            if method == 'SqrMagnitude':
                return sum(x * x for x in a[0])
            if method == 'Normalize':
                m = math.sqrt(sum(x * x for x in a[0]))
                return [x / m for x in a[0]] if m > 1e-9 else vec()
            if method == 'Distance':
                return math.sqrt(sum((a[0][i] - a[1][i]) ** 2 for i in range(3)))
            if method == 'Lerp':
                t = max(0.0, min(a[2], 1.0))
                return [a[0][i] + (a[1][i] - a[0][i]) * t for i in range(3)]
            if method == 'LerpUnclamped':
                return [a[0][i] + (a[1][i] - a[0][i]) * a[2] for i in range(3)]
            if method == 'ClampMagnitude':
                m = math.sqrt(sum(x * x for x in a[0]))
                return [x * (a[1] / m) for x in a[0]] if m > a[1] and m > 1e-9 else list(a[0])
            if method == 'Project':
                d = sum(x * x for x in a[1])
                if d < 1e-12:
                    return vec()
                s = sum(a[0][i] * a[1][i] for i in range(3)) / d
                return [a[1][i] * s for i in range(3)]
            if method == 'ProjectOnPlane':
                proj = self.static(V3, 'Project', [a[0], a[1]])
                return [a[0][i] - proj[i] for i in range(3)]
            if method == 'Min':
                return [min(a[0][i], a[1][i]) for i in range(3)]
            if method == 'Max':
                return [max(a[0][i], a[1][i]) for i in range(3)]
            if method == 'Angle':
                m = math.sqrt(sum(x * x for x in a[0])) * math.sqrt(sum(x * x for x in a[1]))
                if m < 1e-9:
                    return 0.0
                c = max(-1.0, min(1.0, sum(a[0][i] * a[1][i] for i in range(3)) / m))
                return math.degrees(math.acos(c))

        if type_name == V2:
            if method == 'op_Addition':
                return [a[0][0] + a[1][0], a[0][1] + a[1][1]]
            if method == 'op_Subtraction':
                return [a[0][0] - a[1][0], a[0][1] - a[1][1]]
            if method == 'op_Multiply':
                v, s = (a[0], a[1]) if isinstance(a[0], list) else (a[1], a[0])
                return [v[0] * s, v[1] * s]
            if method == 'op_Division':
                return [a[0][0] / a[1], a[0][1] / a[1]]
            if method == 'Dot':
                return a[0][0] * a[1][0] + a[0][1] * a[1][1]
            if method == 'Magnitude':
                return math.hypot(a[0][0], a[0][1])
            if method == 'Distance':
                return math.hypot(a[0][0] - a[1][0], a[0][1] - a[1][1])
            if method == 'Normalize':
                m = math.hypot(a[0][0], a[0][1])
                return [a[0][0] / m, a[0][1] / m] if m > 1e-9 else vec2()

        if type_name == QUAT:
            if method == 'Euler':
                return _quat_from_euler(a[0][0], a[0][1], a[0][2])
            if method == 'Inverse':
                return _quat_inv(a[0])
            if method == 'AngleAxis':
                ang = math.radians(a[0]) * 0.5
                ax = a[1]
                m = math.sqrt(sum(x * x for x in ax)) or 1.0
                s = math.sin(ang) / m
                return [ax[0] * s, ax[1] * s, ax[2] * s, math.cos(ang)]
            if method == 'op_Multiply':
                if len(a[1]) == 3:
                    return _quat_rot_vec(a[0], a[1])
                return _quat_mul(a[0], a[1])

        if type_name == 'UnityEngine.Mathf':
            if method == 'Clamp':
                return max(a[1], min(a[0], a[2]))
            if method == 'Approximately':
                return abs(a[0] - a[1]) < 1e-5
            if method == 'Abs':
                return abs(a[0])
            if method == 'Sign':
                return 1.0 if a[0] >= 0.0 else -1.0
            if method == 'Sqrt':
                return math.sqrt(max(0.0, a[0]))
            if method == 'Floor':
                return float(math.floor(a[0]))
            if method == 'Ceil':
                return float(math.ceil(a[0]))
            if method == 'Round':
                return float(round(a[0]))
            if method == 'DeltaAngle':
                return (a[1] - a[0] + 180.0) % 360.0 - 180.0
            if method == 'Repeat':
                return a[0] - math.floor(a[0] / a[1]) * a[1]
            if method == 'PingPong':
                t = self.static('UnityEngine.Mathf', 'Repeat', [a[0], a[1] * 2.0])
                return a[1] - abs(t - a[1])
            if method == 'Sin':
                return math.sin(a[0])
            if method == 'Cos':
                return math.cos(a[0])
            if method == 'Tan':
                return math.tan(a[0])
            if method == 'Asin':
                return math.asin(max(-1.0, min(1.0, a[0])))
            if method == 'Acos':
                return math.acos(max(-1.0, min(1.0, a[0])))
            if method == 'Atan':
                return math.atan(a[0])
            if method == 'Atan2':
                return math.atan2(a[0], a[1])
            if method == 'Pow':
                return math.pow(a[0], a[1])
            if method == 'Exp':
                return math.exp(a[0])
            if method == 'Log':
                return math.log(a[0])
            if method == 'Min':
                return min(a[0], a[1])
            if method == 'Max':
                return max(a[0], a[1])
            if method == 'Lerp':
                t = max(0.0, min(a[2], 1.0))
                return a[0] + (a[1] - a[0]) * t
            if method == 'LerpUnclamped':
                return a[0] + (a[1] - a[0]) * a[2]
            if method == 'InverseLerp':
                if a[0] == a[1]:
                    return 0.0
                return max(0.0, min(1.0, (a[2] - a[0]) / (a[1] - a[0])))
            if method == 'SmoothStep':
                t = max(0.0, min(1.0, a[2]))
                t = t * t * (3.0 - 2.0 * t)
                return a[0] + (a[1] - a[0]) * t
            if method == 'MoveTowards':
                d = a[1] - a[0]
                if abs(d) <= a[2]:
                    return a[1]
                return a[0] + math.copysign(a[2], d)
            if method == 'LerpAngle':
                d = (a[1] - a[0] + 180.0) % 360.0 - 180.0
                return a[0] + d * max(0.0, min(1.0, a[2]))

        if type_name == 'UnityEngine.Time':
            if method == 'get_deltaTime':
                return self.dt
            if method == 'get_fixedDeltaTime':
                return self.fdt
            if method == 'get_time':
                return self.time
        if type_name == 'UnityEngine.Physics' and method == 'get_gravity':
            return list(self.gravity)
        if type_name == 'System.Object' and method == 'Equals':
            return a[0] == a[1]
        if type_name == 'System.Boolean' and method == 'Parse':
            return a[0].strip().lower() == 'true'
        if type_name == 'System.String':
            if method == 'Format':
                return _csharp_format(str(a[0]), a[1:])
            if method == 'Concat':
                return str(a[0]) + str(a[1])
        return None

    def flush_timers(self):
        queued, self.pending = self.pending, []
        for t, f in queued:
            self.fire(t, f)

    def step(self, target='logic', field='_FixedUpdateEvent', ticks=1):
        for _ in range(ticks):
            self.time += self.fdt
            self.fire(target, field)
            self.flush_timers()


# --- self test -------------------------------------------------------------------------

CASES = []


def case(fn):
    CASES.append(fn)
    return fn


def compile_src(src):
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import ultc
    return ultc.Compiler().compile(src, '')


@case
def branch_is_exclusive():
    p = compile_src('use go "X"\nflag f = false\nvar a = 0\nvar b = 0\n\n'
                    'event go fixed:\n    a = 0\n    b = 0\n'
                    '    if f:\n        a = 1\n    else:\n        b = 1\n')
    s = Sim(p)
    s.step('go')
    assert (s.var('var_a'), s.var('var_b')) == (0, 1)
    s.set_active('flag_f', True)
    s.step('go')
    assert (s.var('var_a'), s.var('var_b')) == (1, 0)


@case
def if_is_level_triggered():
    p = compile_src('use go "X"\nflag f = true\nvar n = 0\n\n'
                    'event go fixed:\n    if f:\n        n += 1\n')
    s = Sim(p)
    s.step('go', ticks=3)
    assert s.var('var_n') == 3


@case
def when_is_edge_triggered():
    p = compile_src('use go "X"\nflag f = true\nvar n = 0\n\n'
                    'event go fixed:\n    when f:\n        n += 1\n')
    s = Sim(p)
    s.step('go', ticks=3)
    assert s.var('var_n') == 1


@case
def write_then_read_sees_the_write():
    p = compile_src('use go "X"\nvar a = 0\nvar b = 0\n\n'
                    'event go fixed:\n    a = 5\n    b = a + 1\n')
    s = Sim(p)
    s.step('go')
    assert s.var('var_b') == 6


@case
def state_survives_between_ticks():
    p = compile_src('use go "X"\nvar n = 0\n\nevent go fixed:\n    n += 2\n')
    s = Sim(p)
    s.step('go', ticks=4)
    assert s.var('var_n') == 8


@case
def arithmetic_is_exact():
    p = compile_src('use go "X"\nvar r = 0\n\n'
                    'event go fixed:\n    r = (3 + 4) * 2 - 6 / 3\n')
    s = Sim(p)
    s.step('go')
    assert abs(s.var('var_r') - 12) < 1e-6


@case
def comparisons_are_right():
    p = compile_src('use go "X"\nvar hi = 0\nvar lo = 0\nvar eq = 0\n\n'
                    'event go fixed:\n    hi = 0\n    lo = 0\n    eq = 0\n'
                    '    if 5 >= 3:\n        hi = 1\n'
                    '    if 5 <= 3:\n        lo = 1\n'
                    '    if 3 >= 3:\n        eq = 1\n')
    s = Sim(p)
    s.step('go')
    assert (s.var('var_hi'), s.var('var_lo'), s.var('var_eq')) == (1, 0, 1)


@case
def nested_branches_work():
    p = compile_src('use go "X"\nflag a = true\nflag b = false\nvar hit = 0\n\n'
                    'event go fixed:\n    hit = 0\n'
                    '    if a:\n        if !b:\n            hit = 1\n')
    s = Sim(p)
    s.step('go')
    assert s.var('var_hit') == 1
    s.set_active('flag_b', True)
    s.step('go')
    assert s.var('var_hit') == 0


@case
def elif_chains_are_exclusive():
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
        assert s.var('var_tier') == want, 'x=%g gave tier=%g, want %g' % (val, s.var('var_tier'), want)


@case
def repeat_runs_exactly_n_times():
    p = compile_src('use go "X"\nvar n = 0\n\n'
                    'event go fixed:\n    n = 0\n    repeat i 4:\n        n += 1\n')
    s = Sim(p)
    s.step('go')
    assert s.var('var_n') == 4


@case
def while_terminates_on_a_false_condition():
    p = compile_src('use go "X"\nvar n = 0\nvar guard = 0\n\n'
                    'event go fixed:\n    guard = 0\n    while guard >= 1:\n'
                    '        n += 1\n        guard -= 1\n')
    s = Sim(p)
    s.step('go')
    assert s.var('var_n') == 0


@case
def flag_assignment_round_trips():
    p = compile_src('use go "X"\nflag f = false\nvar seen = 0\n\n'
                    'event go fixed:\n    seen = 0\n    f = true\n'
                    '    if f:\n        seen = 1\n')
    s = Sim(p)
    s.step('go')
    assert s.var('var_seen') == 1


@case
def and_or_are_correct():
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
        assert (s.var('var_andv'), s.var('var_orv')) == (want_and, want_or)


@case
def when_else_is_edge_triggered_both_ways():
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
    assert s.var('var_on') == 0
    s.set_active('flag_f', True)
    s.step('go', ticks=3)
    assert s.var('var_on') == 1


@case
def vec_variables_round_trip():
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
    assert s.var('var_out') == 2


@case
def dynamic_vec3_and_vec2_construct_correctly():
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


@case
def hash_inside_string_literal_survives():
    p = compile_src("""
use hud "HUD" TMPro.TextMeshPro

event hud holder:
    hud.text = "<color=#4EA1FF>ALT #1</color>"  # real comment
""")
    s = Sim(p)
    s.fire('hud', '_Event')
    assert s.objects['hud'].text == '<color=#4EA1FF>ALT #1</color>'


@case
def fusion_rpc_4mode_fallback_works():
    """(rpc.SetValue(true) as bool) != true handles networked, offline, and no-Fusion."""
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


@case
def movetoangle_wraps_shortest_path():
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


@case
def minus_equals_subtracts():
    p = compile_src('use go "X"\nvar n = 10\n\nevent go fixed:\n    n -= 3\n')
    s = Sim(p)
    s.step('go', ticks=2)
    assert s.var('var_n') == 4


@case
def state_crosses_blocks():
    p = compile_src('use go "X"\nuse other "Y"\nvar n = 0\n\n'
                    'event other holder:\n    n = 7\n\n'
                    'event go fixed:\n    n += 1\n')
    s = Sim(p)
    s.fire('other', '_Event')
    s.step('go')
    assert s.var('var_n') == 8


@case
def while_counts_down():
    p = compile_src('use go "X"\nvar i = 0\nvar n = 0\n\n'
                    'event go fixed:\n    i = 3\n    n = 0\n'
                    '    while i >= 1:\n        n += 1\n        i -= 1\n')
    s = Sim(p)
    s.step('go')
    assert s.var('var_n') == 3


@case
def modulo_wraps_positive():
    p = compile_src('use go "X"\nvar r = 0\n\nevent go fixed:\n    r = 370 % 360\n')
    s = Sim(p)
    s.step('go')
    assert abs(s.var('var_r') - 10) < 1e-4


@case
def unary_minus_and_const_vector_folding():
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


@case
def branch_inside_branch_keeps_state():
    p = compile_src('use go "X"\nflag a = true\nvar n = 0\n\n'
                    'event go fixed:\n    n = 0\n    if a:\n        n += 1\n'
                    '        if a:\n            n += 10\n')
    s = Sim(p)
    s.step('go')
    assert s.var('var_n') == 11


@case
def not_of_a_flag():
    p = compile_src('use go "X"\nflag f = true\nvar n = 0\n\n'
                    'event go fixed:\n    n = 0\n    if !f:\n        n = 1\n')
    s = Sim(p)
    s.step('go')
    assert s.var('var_n') == 0
    s.set_active('flag_f', False)
    s.step('go')
    assert s.var('var_n') == 1


@case
def timer_body_runs_once_per_tick():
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
    assert s.var('var_n') == 3


@case
def string_format_renders_values():
    p = compile_src("""
use hud "HUD" TMPro.TextMeshPro
var spd = 42.6

event hud holder:
    hud.text = fmt("SPD {0:F1} m/s", spd)
""")
    s = Sim(p)
    s.fire('hud', '_Event')
    assert s.objects['hud'].text == 'SPD 42.6 m/s', 'got %r' % s.objects['hud'].text


def selftest():
    failures = []
    for fn in CASES:
        try:
            fn()
            print('  ok    %s' % fn.__name__)
        except AssertionError as e:
            failures.append((fn.__name__, str(e)))
            print('  FAIL  %s: %s' % (fn.__name__, e))
        except Exception as e:
            failures.append((fn.__name__, '%s: %s' % (type(e).__name__, e)))
            print('  ERROR %s: %s: %s' % (fn.__name__, type(e).__name__, e))
    print('\n%d/%d behaviours correct' % (len(CASES) - len(failures), len(CASES)))
    return 1 if failures else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('plan', nargs='?', help='compiled .json plan OR .ult source file')
    ap.add_argument('--selftest', action='store_true', help='run built-in behaviour test suite')
    ap.add_argument('--block', default='logic:_FixedUpdateEvent',
                    help='entry block as <target>:<field> (default: logic:_FixedUpdateEvent)')
    ap.add_argument('--steps', type=int, default=1, help='ticks to simulate')
    ap.add_argument('--trace', action='store_true', help='print every call and return value')
    args = ap.parse_args(argv)

    if args.selftest or not args.plan:
        return selftest()

    if args.plan.endswith('.ult'):
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import ultc
        with open(args.plan, encoding='utf-8') as f:
            plan = ultc.Compiler().compile(f.read(), '')
    else:
        with open(args.plan, encoding='utf-8') as f:
            plan = json.load(f)

    if ':' not in args.block:
        print('ultsim: --block must be <target>:<field>', file=sys.stderr)
        return 2
    target, field = args.block.split(':', 1)
    s = Sim(plan, trace=args.trace)
    s.step(target, field, args.steps)
    for name in sorted(s.objects):
        o = s.objects[name]
        if name.startswith(('var_', 'vec_', 'flag_')):
            print('%-24s active=%-5s pos=%s' % (name, o.active,
                                                ['%.3f' % c for c in o.pos]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
