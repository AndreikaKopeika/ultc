"""Runs a compiled plan without Unity, following the rules that UltEvents and Unity follow:

  * a list runs in order, and a call can use the results of earlier calls of the same list;
  * SetActive runs OnEnable/OnDisable before it returns, for the object and its active children;
  * a null passed where a number or a vector is expected arrives as zero;
  * numbers are single precision.

Physics, rendering and other mods are not simulated. mock() supplies their answers.
"""
import json
import math
import random
import re
import sys
from decimal import ROUND_HALF_UP, Decimal

from . import api as api_module
from .api import BOOL, COLOR, FLOAT, INT, QUAT, SHORT, STRING, VEC2, VEC3
from .builtins import f32, number_text

MAX_DEPTH = 100         # events nested deeper than this risk the stack of the game
LIFECYCLE = 'UltEvents.LifeCycleEvents'
IDENTITY = (0.0, 0.0, 0.0, 1.0)
DEFAULTS = {FLOAT: 0.0, INT: 0, BOOL: False, VEC2: (0.0, 0.0), VEC3: (0.0, 0.0, 0.0), QUAT: IDENTITY}


class Color(tuple):
    pass


class EnumValue(int):
    pass


# -- maths

def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def scaled(a, s):
    return tuple(x * s for x in a)


def length(a):
    return math.sqrt(dot(a, a))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def unit(a):
    m = length(a)
    return scaled(a, 1 / m) if m > 1e-5 else tuple(0.0 for _ in a)


def clamp01(t):
    return max(0.0, min(1.0, t))


def mix(a, b, t):
    return type(a)(x + (y - x) * t for x, y in zip(a, b)) if isinstance(a, tuple) else a + (b - a) * t


def toward(a, b, step):
    if isinstance(a, tuple):
        d = sub(b, a)
        m = length(d)
        return b if m <= step or m == 0 else add(a, scaled(d, step / m))
    return b if abs(b - a) <= step else a + math.copysign(step, b - a)


def angle(a, b):
    m = math.sqrt(dot(a, a) * dot(b, b))
    return math.degrees(math.acos(max(-1.0, min(1.0, dot(a, b) / m)))) if m > 1e-15 else 0.0


def repeat(t, n):
    return max(0.0, min(t - math.floor(t / n) * n, n)) if n else math.nan


def delta_angle(a, b):
    d = repeat(b - a, 360.0)
    return d - 360.0 if d > 180.0 else d


def project(a, n):
    m = dot(n, n)
    return scaled(n, dot(a, n) / m) if m > 1e-12 else tuple(0.0 for _ in a)


def divide(a, b):
    if b:
        return a / b
    return math.nan if a == 0 or a != a else math.copysign(math.inf, a)


def slerp(a, b, t):
    la, lb = length(a), length(b)
    if la < 1e-5 or lb < 1e-5:
        return mix(a, b, t)
    w = math.radians(angle(a, b))
    if math.sin(w) < 1e-5:
        return mix(a, b, t)
    u = add(scaled(unit(a), math.sin((1 - t) * w) / math.sin(w)), scaled(unit(b), math.sin(t * w) / math.sin(w)))
    return scaled(u, la + (lb - la) * t)


def euler(x, y, z):
    (cx, sx), (cy, sy), (cz, sz) = ((math.cos(math.radians(a) / 2), math.sin(math.radians(a) / 2)) for a in (x, y, z))
    return (cy * sx * cz + sy * cx * sz, sy * cx * cz - cy * sx * sz, cy * cx * sz - sy * sx * cz, cy * cx * cz + sy * sx * sz)


def to_euler(q):
    x, y, z, w = q
    s = 2 * (w * x - y * z)
    if abs(s) > 0.99999:
        return (math.copysign(90.0, s) % 360, math.degrees(2 * math.atan2(y, w)) % 360, 0.0)
    return (math.degrees(math.asin(s)) % 360,
            math.degrees(math.atan2(2 * (w * y + x * z), 1 - 2 * (x * x + y * y))) % 360,
            math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (x * x + z * z))) % 360)


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def qinv(q):
    n = dot(q, q)
    return (-q[0] / n, -q[1] / n, -q[2] / n, q[3] / n) if n else IDENTITY


def rotate(q, v):
    return qmul(qmul(q, tuple(v) + (0.0,)), qinv(q))[:3]


def qangle(a, b):
    d = min(abs(dot(a, b)), 1.0)
    return 0.0 if d > 1 - 1e-6 else math.degrees(math.acos(d)) * 2


def qslerp(a, b, t):
    if dot(a, b) < 0:
        b = scaled(b, -1)
    w = math.acos(min(dot(a, b), 1.0))
    if w < 1e-4:
        return unit4(mix(a, b, t))
    return unit4(add(scaled(a, math.sin((1 - t) * w) / math.sin(w)), scaled(b, math.sin(t * w) / math.sin(w))))


def unit4(q):
    m = math.sqrt(dot(q, q))
    return scaled(q, 1 / m) if m else IDENTITY


def angle_axis(deg, axis):
    s, c = math.sin(math.radians(deg) / 2), math.cos(math.radians(deg) / 2)
    return scaled(unit(axis), s) + (c,)


def from_to(a, b):
    axis = cross(a, b)
    if length(axis) < 1e-6:
        return IDENTITY if dot(a, b) >= 0 else angle_axis(180.0, cross(a, (1, 0, 0)) if abs(unit(a)[0]) < 0.9 else cross(a, (0, 1, 0)))
    return angle_axis(angle(a, b), axis)


def look(f, up=(0.0, 1.0, 0.0)):
    f = unit(f)
    if not any(f):
        return IDENTITY
    r = unit(cross(up, f))
    if not any(r):
        return from_to((0.0, 0.0, 1.0), f)
    u = cross(f, r)
    m = ((r[0], u[0], f[0]), (r[1], u[1], f[1]), (r[2], u[2], f[2]))
    w = math.sqrt(max(0.0, 1 + m[0][0] + m[1][1] + m[2][2])) / 2
    x = math.copysign(math.sqrt(max(0.0, 1 + m[0][0] - m[1][1] - m[2][2])) / 2, m[2][1] - m[1][2])
    y = math.copysign(math.sqrt(max(0.0, 1 - m[0][0] + m[1][1] - m[2][2])) / 2, m[0][2] - m[2][0])
    z = math.copysign(math.sqrt(max(0.0, 1 - m[0][0] - m[1][1] + m[2][2])) / 2, m[1][0] - m[0][1])
    return unit4((x, y, z, w))


# -- text

def text(x):
    """object.ToString() with invariant formatting."""
    if x is None:
        return ''
    if isinstance(x, bool):
        return 'True' if x else 'False'
    if isinstance(x, float):
        return 'NaN' if x != x else ('Infinity' if x > 0 else '-Infinity') if math.isinf(x) else number_text(x)
    if isinstance(x, tuple):
        return '(%s)' % ', '.join('%.2f' % v for v in x)
    if isinstance(x, Obj):
        return '%s (%s)' % (x.name, 'UnityEngine.GameObject')
    return str(x)


def custom_number(x, spec):
    """Digit patterns such as 000, 0.0 or +0;-0;0."""
    parts = spec.split(';')
    if len(parts) > 1:
        part = parts[0] if x > 0 or x == 0 and len(parts) < 3 else parts[1] if x < 0 else parts[2]
        x = abs(x)
    else:
        part = parts[0]
    pattern = max(re.findall(r'[0#][0#,]*(?:\.[0#]+)?|\.[0#]+', part) or [''], key=len)
    if not pattern:
        return part
    if '%' in part:
        x *= 100
    whole, _, frac = pattern.partition('.')
    digits = fixed(abs(x), len(frac))
    left, _, right = digits.partition('.')
    least = len(frac.rstrip('#'))
    while len(right) > least and right.endswith('0'):
        right = right[:-1]
    left = left.lstrip('0').rjust(whole.count('0'), '0')
    if ',' in whole:
        left = re.sub(r'(?<=\d)(?=(\d{3})+$)', ',', left)
    sign = '-' if x < 0 and (left.strip('0,') or right.strip('0')) else ''
    return sign + part.replace(pattern, left + ('.' + right if right else ''), 1)


def fixed(x, places, comma=''):
    """Mono takes the seven digits a float has and rounds halves away from zero."""
    if isinstance(x, float) and not math.isfinite(x):
        return text(x)
    exact = Decimal('%.7g' % x if isinstance(x, float) else x)
    out = format(exact.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP), comma + 'f')
    return out if out.strip('-0.,') else out.lstrip('-')


def format_value(x, spec):
    if not spec or not isinstance(x, (int, float)) or isinstance(x, bool):
        if isinstance(x, tuple) and spec and spec[0] in 'Ff':
            return '(%s)' % ', '.join(fixed(v, int(spec[1:] or 2)) for v in x)
        return text(x)
    letter, digits = spec[0].upper(), spec[1:]
    if digits.isdigit() or not digits:
        n = int(digits) if digits else None
        if letter == 'F':
            return fixed(x, 2 if n is None else n)
        if letter == 'N':
            return fixed(x, 2 if n is None else n, ',')
        if letter == 'P':
            return fixed(x * 100, 2 if n is None else n, ',') + ' %'
        if letter == 'E':
            out = '%.*e' % (6 if n is None else n, x)
            head, exp = out.split('e')
            return '%s%s%s%03d' % (head, spec[0], exp[0], int(exp[1:]))
        if letter == 'G':
            return text(x) if not n else '%.*g' % (n, x)
        if letter in 'DX' and isinstance(x, float):
            raise SimError('FormatException: %r cannot format a float' % spec)
        if letter == 'D':
            return ('-' if x < 0 else '') + str(abs(x)).rjust(n or 0, '0')
        if letter == 'X':
            out = '%X' % (x & 0xFFFFFFFF)
            return (out if spec[0] == 'X' else out.lower()).rjust(n or 0, '0')
    return custom_number(x, spec)


def format_text(pattern, values):
    def one(m):
        if m[0] in ('{{', '}}'):
            return m[0][0]
        out = format_value(values[int(m[1])], m[3])
        width = int(m[2][1:]) if m[2] else 0
        return out.rjust(width) if width >= 0 else out.ljust(-width)
    return re.sub(r'\{\{|\}\}|\{(\d+)(,-?\d+)?(?::([^{}]*))?\}', one, pattern)


def parse_float(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        raise SimError('FormatException: %r is not a number' % s)


class StackOverflow(RuntimeError):
    """The game would crash here."""


class SimError(Exception):
    """The game would throw here, which ends the running event list."""


# -- static methods

_F = {
    'Abs': abs, 'Sign': lambda x: 1.0 if x >= 0 else -1.0, 'Sqrt': lambda x: math.sqrt(x) if x >= 0 else math.nan,
    'Floor': lambda x: float(math.floor(x)), 'Ceil': lambda x: float(math.ceil(x)), 'Round': lambda x: float(round(x)),
    'FloorToInt': lambda x: math.floor(x), 'RoundToInt': lambda x: round(x), 'CeilToInt': lambda x: math.ceil(x),
    'Sin': math.sin, 'Cos': math.cos, 'Tan': math.tan, 'Asin': lambda x: math.asin(x) if abs(x) <= 1 else math.nan,
    'Acos': lambda x: math.acos(x) if abs(x) <= 1 else math.nan, 'Atan': math.atan, 'Atan2': math.atan2,
    'Pow': math.pow, 'Exp': math.exp, 'Log': lambda x: math.log(x) if x > 0 else -math.inf if x == 0 else math.nan,
    'Log10': math.log10, 'Min': min, 'Max': max,
    'Clamp': lambda x, lo, hi: lo if x < lo else hi if x > hi else x, 'Clamp01': clamp01,
    'Lerp': lambda a, b, t: mix(a, b, clamp01(t)), 'LerpUnclamped': mix,
    'InverseLerp': lambda a, b, x: clamp01((x - a) / (b - a)) if a != b else 0.0,
    'SmoothStep': lambda a, b, t: a + (b - a) * (clamp01(t) ** 2 * (3 - 2 * clamp01(t))),
    'MoveTowards': toward, 'Repeat': repeat, 'PingPong': lambda t, n: n - abs(repeat(t, n * 2) - n),
    'DeltaAngle': delta_angle, 'LerpAngle': lambda a, b, t: a + delta_angle(a, b) * clamp01(t),
    'Approximately': lambda a, b: abs(b - a) < max(1e-6 * max(abs(a), abs(b)), 1.4e-45 * 8),
}
_V = {
    'op_Addition': add, 'op_Subtraction': sub, 'op_UnaryNegation': lambda a: scaled(a, -1),
    'op_Multiply': lambda a, b: scaled(a, b) if isinstance(a, tuple) else scaled(b, a),
    'op_Division': lambda a, b: tuple(divide(x, b) for x in a),
    'op_Equality': lambda a, b: dot(sub(a, b), sub(a, b)) < 9.99999944e-11,
    'op_Inequality': lambda a, b: not dot(sub(a, b), sub(a, b)) < 9.99999944e-11,
    'op_Implicit': lambda a: a[:2] if len(a) == 3 else a + (0.0,),
    'Dot': dot, 'Cross': cross, 'Scale': lambda a, b: tuple(x * y for x, y in zip(a, b)),
    'Magnitude': length, 'SqrMagnitude': lambda a: dot(a, a), 'Normalize': unit, 'Distance': lambda a, b: length(sub(a, b)),
    'Lerp': lambda a, b, t: mix(a, b, clamp01(t)), 'LerpUnclamped': mix, 'Slerp': lambda a, b, t: slerp(a, b, clamp01(t)),
    'MoveTowards': toward, 'ClampMagnitude': lambda a, n: scaled(unit(a), n) if length(a) > n else a,
    'Project': project, 'ProjectOnPlane': lambda a, n: sub(a, project(a, n)),
    'Reflect': lambda a, n: sub(a, scaled(n, 2 * dot(a, n))),
    'Min': lambda a, b: tuple(map(min, a, b)), 'Max': lambda a, b: tuple(map(max, a, b)), 'Angle': angle,
    'SignedAngle': lambda a, b, n=None: angle(a, b) * math.copysign(1.0, dot(cross(a, b), n) if n else a[0] * b[1] - a[1] * b[0]),
}
_Q = {
    'Euler': lambda *a: euler(*(a if len(a) == 3 else a[0])), 'Inverse': qinv, 'AngleAxis': angle_axis, 'Angle': qangle,
    'op_Multiply': lambda a, b: rotate(a, b) if len(b) == 3 else qmul(a, b), 'FromToRotation': from_to,
    'LookRotation': look, 'Slerp': lambda a, b, t: qslerp(a, b, clamp01(t)),
    'Lerp': lambda a, b, t: unit4(mix(a, b if dot(a, b) >= 0 else scaled(b, -1), clamp01(t))),
    'RotateTowards': lambda a, b, d: b if qangle(a, b) == 0 else qslerp(a, b, min(1.0, d / qangle(a, b))),
    'op_Equality': lambda a, b: dot(a, b) > 0.999999, 'op_Inequality': lambda a, b: not dot(a, b) > 0.999999,
}
_C = {
    'Lerp': lambda a, b, t: mix(a, b, clamp01(t)), 'LerpUnclamped': mix, 'op_Addition': lambda a, b: Color(add(a, b)),
    'op_Subtraction': lambda a, b: Color(sub(a, b)), 'op_Division': lambda a, b: Color(divide(x, b) for x in a),
    'op_Multiply': lambda a, b: Color(scaled(a, b)), 'op_Equality': lambda a, b: a == b,
}


def to_bool(x):
    return x.strip().lower() == 'true' if isinstance(x, str) else bool(x)


STATICS = {
    'UnityEngine.Mathf': _F, 'UnityEngine.Vector3': _V, 'UnityEngine.Vector2': _V, 'UnityEngine.Quaternion': _Q,
    'UnityEngine.Color': _C,
    'System.Object': {'Equals': lambda a, b: type(a) is type(b) and (a == b or a != a and b != b)},
    'System.String': {'Concat': lambda *a: ''.join(map(text, a)), 'Format': lambda p, *a: format_text(p, a),
                      'IsNullOrEmpty': lambda s: not s, 'Equals': lambda a, b: a == b},
    'System.Convert': {'ToSingle': lambda x: parse_float(x) if isinstance(x, str) else float(x), 'ToBoolean': to_bool,
                       'ToInt32': lambda x: int(parse_float(x)) if isinstance(x, str) else round(x), 'ToString': text},
    'System.Boolean': {'Parse': to_bool}, 'System.Single': {'Parse': parse_float}, 'System.Int32': {'Parse': int},
    'UnityEngine.Object': {'op_Equality': lambda a, b: a is b, 'op_Inequality': lambda a, b: a is not b,
                           'GetName': lambda o: o.name if o else ''},
    'System.Array': {'CreateInstance': lambda t, n: [None] * n},
    'System.Enum': {'Parse': lambda t, s: EnumValue(s)},
    'Newtonsoft.Json.JsonConvert': {'DeserializeObject': lambda s, t: [TypeRef(n) for n in json.loads(s)]},
    'System.ComponentModel.MemberDescriptor': {'FindMethod': lambda t, n, p, r, public: MethodRef(t, n, p)},
}


class TypeRef:
    def __init__(self, name):
        self.name = name.split(',')[0]


class MethodRef:
    def __init__(self, owner, name, params):
        self.owner, self.name, self.params = owner.name, name, params


class FieldRef:
    def __init__(self, owner, name):
        self.owner, self.name = owner, name


class Obj:
    """A GameObject together with all its components."""

    def __init__(self, name, path=None, active=True):
        self.name, self.path, self.active = name, path, active
        self.pos, self.rot, self.scale = [0.0, 0.0, 0.0], IDENTITY, (1.0, 1.0, 1.0)
        self.velocity, self.text = [0.0, 0.0, 0.0], ''
        self.props = {}

    @property
    def euler(self):
        return to_euler(self.rot)

    @euler.setter
    def euler(self, v):
        self.rot = euler(*v)


class Sim:
    def __init__(self, plan, trace=False, dt=0.02, fdt=0.02, api=None):
        self.api = api or api_module.load()
        sys.setrecursionlimit(max(sys.getrecursionlimit(), MAX_DEPTH * 10))      # nested events nest calls here too
        self.trace, self.dt, self.fdt = trace, dt, fdt
        self.time, self.gravity = 0.0, (0.0, -9.81, 0.0)
        self.log, self.output, self.errors = [], [], []
        self.random = random.Random(0)
        self.depth, self.pending, self.mocks, self.calls = 0, [], {}, 0
        self.states = {s['name']: s for s in plan.get('states', ())}

        self.by_path, self.objects, self.component, self.names = {}, {}, {}, {}
        for t in plan['targets']:
            o = self.by_path.get(t['path'])
            if o is None:
                o = self.by_path[t['path']] = Obj(t['path'].rpartition('/')[2] or 'root', t['path'])
            self.objects[t['name']] = o
            self.component[t['name']] = t['component']
            self.names.setdefault(id(o), []).append(t['name'])
        for g in plan['objects']:
            o = self.by_path.setdefault(g['path'], Obj(g['name'], g['path']))
            self.objects[g['name']] = o
            o.active = g['active']
            o.pos = [g['x'], g['y'], g['z']]
            o.rot = euler(g.get('rx', 0), g.get('ry', 0), g.get('rz', 0))
            o.name = g.get('label', o.name)
            o.props['Delay'] = g['delay']
            if 'value' in g:
                o.props['interactorSource'] = self.objects.get(g['value'])
        self.blocks = {}
        for b in plan['events']:
            self.blocks[self.objects[b['target']].path, b['component'], b['field']] = b['calls']

    # -- looking at and changing the state

    def mock(self, target, method, result):
        """Answer calls of target.method with a value or with result(args)."""
        self.mocks[target, method] = result
        return self

    def var(self, name):
        if 'num_' + name in self.objects:
            return self.objects['num_' + name].props['Delay']
        return self.objects[name if name in self.objects else 'var_' + name].pos[1]

    def vec_var(self, name):
        return list(self.objects[name if name in self.objects else 'vec_' + name].pos)

    def flag(self, name):
        return self.objects[name if name in self.objects else 'flag_' + name].active

    def value(self, name):
        """The current value of a state variable, whatever its type."""
        s = self.states[name]
        o = self.objects[s['target']]
        if s['type'] in (FLOAT, INT) and s['target'].startswith('num_'):
            return o.props['Delay'] if s['type'] == FLOAT else int(o.props['Delay'])
        return {FLOAT: lambda: o.pos[1], INT: lambda: int(o.pos[1]), VEC2: lambda: tuple(o.pos[:2]), VEC3: lambda: tuple(o.pos),
                QUAT: lambda: o.rot, BOOL: lambda: o.active, STRING: lambda: o.name}.get(
                    s['type'], lambda: o.props.get('interactorSource') or o.props.get('sharedMaterials'))()

    def alive(self, o):
        """activeInHierarchy"""
        while o is not None:
            if not o.active:
                return False
            if not o.path:
                return True
            path = o.path
            o = None
            while path and o is None:
                path = path.rpartition('/')[0]
                o = self.by_path.get(path)
        return True

    def family(self, o):
        if o.path is None:
            return [o]
        head = o.path + '/' if o.path else ''
        return [o] + [c for p, c in self.by_path.items() if c is not o and p.startswith(head)]

    # -- driving

    def set_active(self, name, value):
        self.activate(self.objects[name], bool(value))

    def activate(self, o, value):
        if o.active == value:
            return
        family = self.family(o)
        before = [self.alive(c) for c in family]
        o.active = value
        for c, was in zip(family, before):
            now = self.alive(c)
            if was != now:
                if not now:
                    self.pending = [p for p in self.pending if p[1] is not c]
                self.fire_on(c, LIFECYCLE, '_EnableEvent' if now else '_DisableEvent')

    def respawn(self):
        """Switch the prefab off and on, as despawning and spawning from the pool does."""
        root = self.by_path.setdefault('', Obj('root', ''))
        self.activate(root, False)
        self.activate(root, True)

    def begin(self):
        """Awake, OnEnable and Start of everything that is active."""
        live = [o for o in self.by_path.values() if self.alive(o)]
        for field in ('_AwakeEvent', '_EnableEvent', '_StartEvent'):
            for o in live:
                self.fire_on(o, LIFECYCLE, field)

    def tick(self, frames=1):
        """Whole frames: FixedUpdate, Update, timers, LateUpdate."""
        for _ in range(frames):
            self.time = f32(self.time + self.dt)
            for field in ('_FixedUpdateEvent', '_UpdateEvent', None, '_LateUpdateEvent'):
                if field is None:
                    self.run_due()
                    continue
                for path, component, name in list(self.blocks):
                    if name == field and self.alive(self.by_path[path]):
                        self.fire_on(self.by_path[path], component, field)

    def step(self, target, field='_FixedUpdateEvent', ticks=1):
        """Run one event repeatedly; every waiting timer fires after each run."""
        for _ in range(ticks):
            self.time = f32(self.time + self.fdt)
            self.fire(target, field)
            self.flush_timers()

    def run_due(self):
        due = [p for p in self.pending if p[0] <= self.time + 1e-6]
        self.pending = [p for p in self.pending if p[0] > self.time + 1e-6]
        for _, o, component in due:
            self.fire_on(o, component, '_Event')

    def flush_timers(self):
        due, self.pending = self.pending, []
        for _, o, component in due:
            self.fire_on(o, component, '_Event')

    def fire(self, target, field, *params):
        o = self.objects[target]
        for path, component, name in list(self.blocks):
            if path == o.path and name == field:
                self.fire_on(o, component, field, params)

    def fire_on(self, o, component, field, params=()):
        calls = self.blocks.get((o.path, component, field))
        if not calls:
            return
        if self.depth >= MAX_DEPTH:
            raise StackOverflow('%s.%s: too many events run inside one another; the game would crash' % (o.name, field))
        if self.trace:
            print('%s%s.%s' % ('  ' * self.depth, o.name, field))
        self.depth += 1
        try:
            self.run(calls, params)
        except SimError as e:
            self.errors.append('%s.%s: %s' % (o.name, field, e))
        finally:
            self.depth -= 1

    def run(self, calls, params=()):
        rets = []
        for n, c in enumerate(calls):
            self.calls += 1
            args = [self.decode(a, rets, params) for a in c['args']]
            if c['target'] is None:
                owner, _, method = c['method'].rpartition('.')
                out = self.static(owner.split(',')[0], method, args)
            else:
                out = self.instance(self.objects[c['target']], c['method'], args, c['target'], self.component[c['target']])
            rets.append(rounded(out))
            if self.trace:
                head = c['target'] or c['method'].split(',')[0].rpartition('.')[2]
                print('%s$%-3d %s.%s(%s) -> %s' % ('  ' * self.depth, n, head, c['method'].rpartition('.')[2],
                                                   ', '.join(repr(text(a)) for a in args), text(rets[-1])))
        return rets

    def decode(self, a, rets, params):
        t = a['t']
        if t in (1, 2, 3, 4, 5):
            return {1: lambda: bool(a['i']), 2: lambda: a['str'], 5: lambda: f32(a['x'])}.get(t, lambda: a['i'])()
        if t in (6, 7):
            return tuple(f32(a.get(k, 0.0)) for k in 'xyz'[:t - 4])
        if t == 9:
            return euler(a['x'], a['y'], a['z'])
        if t == 10:
            return Color(f32(a[k]) for k in 'xyzw')
        if t == 13:
            return self.objects[a['target']] if a['target'] else None
        value = rets[a['i']] if t == 15 else params[a['i']] if a['i'] < len(params) else None
        return self.passed(value, a['s'].split(',')[0])

    def passed(self, value, clr):
        """What a parameter of this type receives; reflection turns null into zero and refuses other types."""
        ty = SHORT.get(clr, clr)
        if value is None:
            return DEFAULTS.get(ty)
        got = {bool: BOOL, int: INT, float: FLOAT, str: STRING, Color: COLOR}.get(type(value))
        if type(value) is tuple:
            got = {2: VEC2, 3: VEC3, 4: QUAT}[len(value)]
        if got and ty != 'object' and got != ty and not (got == INT and self.api.enum(ty)):
            raise SimError('ArgumentException: %s passed as %s' % (got, clr))
        if got is None and ty in DEFAULTS:
            raise SimError('ArgumentException: %s passed as %s' % (type(value).__name__, clr))
        return value

    # -- calls

    def static(self, owner, method, args):
        if (owner.rpartition('.')[2], method) in self.mocks:
            return self.answer(self.mocks[owner.rpartition('.')[2], method], args)
        fn = STATICS.get(owner, {}).get(method)
        if fn:
            return fn(*args)
        if owner == 'System.Type' and method == 'GetType':
            return TypeRef(args[0])
        if owner == 'System.SecurityUtils':
            return self.reflect(*args)
        if owner == 'System.Linq.Expressions.Interpreter.CallInstruction':
            args[0][args[1]] = args[2]
            return None
        if owner == 'UnityEngine.Debug':
            self.output.append(text(args[0]))
            return None
        if owner == 'UnityEngine.Random' and method == 'Range':
            return self.random.uniform(*args) if isinstance(args[0], float) else self.random.randrange(*args)
        simple = {'get_deltaTime': self.dt, 'get_fixedDeltaTime': self.fdt, 'get_time': self.time, 'get_gravity': self.gravity}
        if method in simple:
            return simple[method]
        if owner == 'UnityEngine.Object' and method == 'Instantiate':
            made = Obj(args[0].name + '(Clone)')
            if len(args) > 1:
                made.pos, made.rot = list(args[1]), args[2]
            return made
        if owner == 'UnityEngine.Object' and method == 'Destroy':
            self.log.append((args[0], 'Destroy', args[1:]))
            return None
        self.log.append((owner, method, args))
        return self.default(owner, method, args, True)

    def reflect(self, info, obj, args):
        if info is None:
            raise SimError('NullReferenceException: the method was not found')
        types = [t.name for t in info.params]
        args = [self.passed(a, t) for a, t in zip(args, types)]
        if isinstance(obj, TypeRef) and info.name == 'GetField':
            return FieldRef(obj.name, args[0])
        if isinstance(obj, FieldRef):
            holder = args[0].props if isinstance(args[0], Obj) else self.__dict__.setdefault('fields', {}).setdefault(obj.owner, {})
            if info.name == 'GetValue':
                found = self.api.field(obj.owner, obj.name)
                return holder.get(obj.name, DEFAULTS.get(found[1]) if found else None)
            holder[obj.name] = args[1]
            return None
        if isinstance(obj, (list, str)) and info.name in ('GetValue', 'get_Length'):
            return {'GetValue': lambda: obj[args[0]], 'get_Length': lambda: len(obj)}[info.name]()
        if isinstance(obj, Obj):
            return self.instance(obj, info.name, args, None, SHORT.get(info.owner, info.owner))
        if obj is None:
            if self.api.overloads(info.owner, info.name, static=True):
                return self.static(info.owner, info.name, args)
            raise SimError('NullReferenceException: %s.%s on null' % (info.owner, info.name))
        if info.name.startswith('get_') and isinstance(obj, dict):
            return obj.get(info.name[4:])
        self.log.append((obj, info.name, args))
        return self.default(info.owner, info.name, args, False)

    def answer(self, mock, args):
        return mock(args) if callable(mock) else mock

    def instance(self, o, method, args, target, component):
        for name in [target] if target else self.names.get(id(o), []):
            if (name, method) in self.mocks:
                return self.answer(self.mocks[name, method], args)
        fn = getattr(self, 'on_' + method, None)
        if fn:
            return fn(o, args, component)
        if method.startswith('set_'):
            o.props[method[4:]] = args[0]
            return None
        if method.startswith('get_') and method[4:] in o.props:
            return o.props[method[4:]]
        if not method.startswith('get_'):
            self.log.append((target or o, method, args))
        return self.default(component or 'UnityEngine.GameObject', method, args, False)

    def default(self, owner, method, args, static):
        for o in self.api.overloads(owner, method, static):
            if len(o.params) == len(args):
                return DEFAULTS.get(o.ret, 0 if self.api.enum(o.ret) else '' if o.ret == STRING else None)
        return None

    def on_SetActive(self, o, a, _):
        self.activate(o, a[0])

    def on_Translate(self, o, a, _):
        by = a[0] if len(a) > 1 and a[1] == 0 else rotate(o.rot, a[0])
        o.pos = [f32(p + d) for p, d in zip(o.pos, by)]

    def on_get_activeSelf(self, o, a, _):
        return o.active

    def on_get_activeInHierarchy(self, o, a, _):
        return self.alive(o)

    def on_get_enabled(self, o, a, _):
        return o.props.get('enabled', True)

    def on_get_isActiveAndEnabled(self, o, a, _):
        return self.alive(o) and o.props.get('enabled', True)

    def on_get_name(self, o, a, _):
        return o.name

    def on_set_name(self, o, a, _):
        o.name = a[0]

    def on_get_gameObject(self, o, a, _):
        return o

    on_get_transform = on_GetComponent = on_GetComponentInParent = on_GetComponentInChildren = on_get_gameObject

    def on_get_localPosition(self, o, a, _):
        return tuple(o.pos)

    def on_set_localPosition(self, o, a, _):
        o.pos = list(a[0])

    on_get_position, on_set_position = on_get_localPosition, on_set_localPosition

    def on_get_localRotation(self, o, a, _):
        return tuple(o.rot)

    def on_set_localRotation(self, o, a, _):
        o.rot = a[0]

    on_get_rotation, on_set_rotation = on_get_localRotation, on_set_localRotation

    def on_get_localEulerAngles(self, o, a, _):
        return o.euler

    def on_set_localEulerAngles(self, o, a, _):
        o.euler = a[0]

    on_get_eulerAngles, on_set_eulerAngles = on_get_localEulerAngles, on_set_localEulerAngles

    def on_get_localScale(self, o, a, _):
        return tuple(o.scale)

    def on_set_localScale(self, o, a, _):
        o.scale = a[0]

    def on_get_up(self, o, a, _):
        return rotate(o.rot, (0.0, 1.0, 0.0))

    def on_get_forward(self, o, a, _):
        return rotate(o.rot, (0.0, 0.0, 1.0))

    def on_get_right(self, o, a, _):
        return rotate(o.rot, (1.0, 0.0, 0.0))

    def on_TransformDirection(self, o, a, _):
        return rotate(o.rot, a[0])

    def on_InverseTransformDirection(self, o, a, _):
        return rotate(qinv(o.rot), a[0])

    def on_TransformPoint(self, o, a, _):
        return add(o.pos, rotate(o.rot, tuple(p * s for p, s in zip(a[0], o.scale))))

    def on_InverseTransformPoint(self, o, a, _):
        return tuple(divide(p, s) for p, s in zip(rotate(qinv(o.rot), sub(a[0], o.pos)), o.scale))

    def on_get_velocity(self, o, a, _):
        return tuple(o.velocity)

    def on_set_velocity(self, o, a, _):
        o.velocity = list(a[0])

    def on_get_text(self, o, a, _):
        return o.text

    def on_set_text(self, o, a, _):
        o.text = a[0]

    def on_get_Delay(self, o, a, _):
        return o.props.get('Delay', 0.0)

    def on_set_Delay(self, o, a, _):
        o.props['Delay'] = a[0]

    def on_Invoke(self, o, a, component):
        if component.endswith('DelayedUltEventHolder') and o.props.get('Delay', 0) >= 0:
            if self.alive(o):
                self.pending.append((self.time + o.props.get('Delay', 0), o, component))
        else:
            self.fire_on(o, component, '_Event')


def rounded(x):
    if type(x) is float:
        return f32(x)
    if isinstance(x, tuple):
        return type(x)(f32(v) for v in x)
    return x


def check_bindings(plan, api=None):
    """Every call that would not bind in the game, as text. Unknown components are skipped."""
    api = api or api_module.load()
    kinds = {1: BOOL, 2: STRING, 3: INT, 5: FLOAT, 6: VEC2, 7: VEC3, 9: QUAT, 10: COLOR}
    component = {t['name']: t['component'] or 'UnityEngine.GameObject' for t in plan['targets']}
    problems = []

    def type_of(a):
        clr = a['s'].partition(',')[0]
        ty = SHORT.get(clr, clr)
        if a['s'] != api.aqn(ty) and api.known(ty):
            problems.append('line %d: %s has the wrong assembly' % (line, a['s']))
        return ty

    for b in plan['events']:
        returns = []
        for c in b['calls']:
            line = c['line']
            params = [kinds.get(a['t']) or type_of(a) for a in c['args']]
            if c['target'] is None:
                owner, _, method = c['method'].rpartition('.')
                clr = owner.partition(',')[0]
                ty, static = SHORT.get(clr, clr), True
            else:
                ty, method, static = component[c['target']], c['method'], False
            if api_module.blocked(ty):
                problems.append('line %d: %s is blocked by the game' % (line, ty))
            options = api.overloads(ty, method, static)
            fits = [o for o in options if len(o.params) == len(params)
                    and all(p == q or q == 'object' for p, q in zip(params, o.params))]
            fits.sort(key=lambda o: -sum(p == q for p, q in zip(params, o.params)))
            ret = fits[0].ret if fits else None
            if not fits and api.known(ty):
                problems.append('line %d: %s.%s(%s) does not exist' % (line, ty, method, ', '.join(params)))
            for a, p in zip(c['args'], params):
                if a['t'] == 15:
                    got = returns[a['i']]
                    if got and got != 'object' and not (api.derives(got, p) or api.derives(p, got)):
                        problems.append('line %d: %s.%s gets a %s for a %s' % (line, ty, method, got, p))
            returns.append(ret)
    return problems
