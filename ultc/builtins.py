"""Built-in functions and constants, and the arithmetic used to fold them at compile time."""
import math
import struct

from .api import BOOL, COLOR, FLOAT, QUAT, STRING, VEC2, VEC3

FLOAT_MAX = 3.4028234663852886e38


def f32(x):
    """Round to the single precision the game computes in."""
    try:
        return struct.unpack('f', struct.pack('f', x))[0]
    except OverflowError:
        return math.inf if x > 0 else -math.inf


CONSTS = {
    'up': (VEC3, (0, 1, 0)), 'down': (VEC3, (0, -1, 0)), 'right': (VEC3, (1, 0, 0)), 'left': (VEC3, (-1, 0, 0)),
    'fwd': (VEC3, (0, 0, 1)), 'back': (VEC3, (0, 0, -1)), 'zero': (VEC3, (0, 0, 0)), 'one': (VEC3, (1, 1, 1)),
    'PI': (FLOAT, math.pi), 'DEG2RAD': (FLOAT, math.pi / 180), 'RAD2DEG': (FLOAT, 180 / math.pi),
    'MAXFLOAT': (FLOAT, FLOAT_MAX),
}
# The same constants under their C# names.
TYPE_CONSTS = {
    ('UnityEngine.Vector3', 'forward'): CONSTS['fwd'],
    ('UnityEngine.Vector2', 'zero'): (VEC2, (0, 0)), ('UnityEngine.Vector2', 'one'): (VEC2, (1, 1)),
    ('UnityEngine.Vector2', 'up'): (VEC2, (0, 1)), ('UnityEngine.Vector2', 'down'): (VEC2, (0, -1)),
    ('UnityEngine.Vector2', 'left'): (VEC2, (-1, 0)), ('UnityEngine.Vector2', 'right'): (VEC2, (1, 0)),
    ('UnityEngine.Quaternion', 'identity'): (QUAT, (0, 0, 0)),
    ('UnityEngine.Mathf', 'PI'): CONSTS['PI'], ('UnityEngine.Mathf', 'Deg2Rad'): CONSTS['DEG2RAD'],
    ('UnityEngine.Mathf', 'Rad2Deg'): CONSTS['RAD2DEG'], ('UnityEngine.Mathf', 'Infinity'): CONSTS['MAXFLOAT'],
}
TYPE_CONSTS.update({('UnityEngine.Vector3', n): CONSTS[n] for n in ('up', 'down', 'left', 'right', 'back', 'zero', 'one')})

_T = {'f': FLOAT, 'v': VEC3, 'V': VEC2, 'q': QUAT, 'c': COLOR, 'b': BOOL, 's': STRING}
_M, _V3, _V2, _Q, _C = ('UnityEngine.' + n for n in ('Mathf', 'Vector3', 'Vector2', 'Quaternion', 'Color'))

# name -> [(type, method, parameters, result)]; the first entry whose types fit is used
FUNCS = {}
for _line in '''
abs Mathf.Abs f f | sign Mathf.Sign f f | sqrt Mathf.Sqrt f f | floor Mathf.Floor f f | ceil Mathf.Ceil f f
round Mathf.Round f f | sin Mathf.Sin f f | cos Mathf.Cos f f | tan Mathf.Tan f f | asin Mathf.Asin f f
acos Mathf.Acos f f | atan Mathf.Atan f f | atan2 Mathf.Atan2 ff f | pow Mathf.Pow ff f | exp Mathf.Exp f f
log Mathf.Log f f | min Mathf.Min ff f | min Vector3.Min vv v | min Vector2.Min VV V
max Mathf.Max ff f | max Vector3.Max vv v | max Vector2.Max VV V
clamp Mathf.Clamp fff f | clamp01 Mathf.Clamp01 f f
lerp Mathf.Lerp fff f | lerp Vector3.Lerp vvf v | lerp Vector2.Lerp VVf V | lerp Quaternion.Lerp qqf q | lerp Color.Lerp ccf c
lerpu Mathf.LerpUnclamped fff f | lerpu Vector3.LerpUnclamped vvf v | lerpu Vector2.LerpUnclamped VVf V
unlerp Mathf.InverseLerp fff f | smoothstep Mathf.SmoothStep fff f
moveto Mathf.MoveTowards fff f | moveto Vector3.MoveTowards vvf v | moveto Vector2.MoveTowards VVf V
pingpong Mathf.PingPong ff f | repeat Mathf.Repeat ff f | approx Mathf.Approximately ff b
deltaangle Mathf.DeltaAngle ff f | lerpangle Mathf.LerpAngle fff f
dot Vector3.Dot vv f | dot Vector2.Dot VV f | cross Vector3.Cross vv v
scale Vector3.Scale vv v | scale Vector2.Scale VV V
dist Vector3.Distance vv f | dist Vector2.Distance VV f | mag Vector3.Magnitude v f
sqrmag Vector3.SqrMagnitude v f | normalize Vector3.Normalize v v
vlerp Vector3.Lerp vvf v | vlerpu Vector3.LerpUnclamped vvf v | vslerp Vector3.Slerp vvf v
vmoveto Vector3.MoveTowards vvf v | clampmag Vector3.ClampMagnitude vf v | clampmag Vector2.ClampMagnitude Vf V
project Vector3.Project vv v | onplane Vector3.ProjectOnPlane vv v | reflect Vector3.Reflect vv v
angle Vector3.Angle vv f | angle Vector2.Angle VV f | angle Quaternion.Angle qq f
signedangle Vector3.SignedAngle vvv f | signedangle Vector2.SignedAngle VV f
vmin Vector3.Min vv v | vmax Vector3.Max vv v | dot2 Vector2.Dot VV f | dist2 Vector2.Distance VV f
euler Quaternion.Euler v q | euler Quaternion.Euler fff q | inverse Quaternion.Inverse q q
slerp Quaternion.Slerp qqf q | slerp Vector3.Slerp vvf v | qslerp Quaternion.Slerp qqf q | qlerp Quaternion.Lerp qqf q
lookrot Quaternion.LookRotation vv q | lookrot Quaternion.LookRotation v q
angleaxis Quaternion.AngleAxis fv q | fromto Quaternion.FromToRotation vv q | qangle Quaternion.Angle qq f
qrotateto Quaternion.RotateTowards qqf q | rand Random.Range ff f
'''.strip().replace('\n', '|').split('|'):
    _name, _method, _sig, _ret = _line.split()
    _owner, _method = _method.split('.')
    FUNCS.setdefault(_name, []).append(('UnityEngine.' + _owner, _method, [_T[c] for c in _sig], _T[_ret]))

MATHF_NAMES = {options[0][1]: name for name, options in FUNCS.items() if options[0][0] == 'UnityEngine.Mathf'}

# Property reads that look like functions.
PROPERTIES = {
    'gravity': ('UnityEngine.Physics', 'gravity'), 'dt': ('UnityEngine.Time', 'deltaTime'),
    'fdt': ('UnityEngine.Time', 'fixedDeltaTime'), 'now': ('UnityEngine.Time', 'time'),
}
# Handled by the compiler itself: name -> the way it is written
SPECIAL = {
    'vec2': 'vec2(x, y)', 'vec3': 'vec3(x, y, z)', 'color': 'color(r, g, b[, a])', 'int': 'int(x)', 'trunc': 'trunc(x)',
    'div': 'div(a, b)', 'rem': 'rem(a, b)', 'float': 'float(x)',
    'str': 'str(x)', 'fmt': 'fmt("{0:F1}", x, ...)', 'concat': 'concat(a, b)', 'print': 'print(x)',
    'movetoangle': 'movetoangle(current, target, maxStep)', 'name_of': 'name_of(object)', 'destroy': 'destroy(object[, delay])',
    'instantiate': 'instantiate(object[, position, rotation[, parent]])',
}
# Enum members that may be written without their type anywhere.
ENUM_SHORTCUTS = {
    'Force': 'UnityEngine.ForceMode', 'Impulse': 'UnityEngine.ForceMode', 'VelocityChange': 'UnityEngine.ForceMode',
    'Acceleration': 'UnityEngine.ForceMode', 'Locked': 'UnityEngine.ConfigurableJointMotion',
    'Limited': 'UnityEngine.ConfigurableJointMotion', 'Free': 'UnityEngine.ConfigurableJointMotion',
    'World': 'UnityEngine.Space', 'Self': 'UnityEngine.Space',
}


def _clamp01(t):
    return max(0.0, min(1.0, t))


def _length(v):
    return math.sqrt(sum(x * x for x in v))


def _lerp(a, b, t):
    return tuple(p + (q - p) * t for p, q in zip(a, b)) if isinstance(a, tuple) else a + (b - a) * t


def _round_even(x):
    return float(round(x))


FOLD = {
    'abs': abs, 'sign': lambda x: 1.0 if x >= 0 else -1.0, 'sqrt': math.sqrt,
    'floor': lambda x: float(math.floor(x)), 'ceil': lambda x: float(math.ceil(x)), 'round': _round_even,
    'sin': math.sin, 'cos': math.cos, 'tan': math.tan, 'asin': math.asin, 'acos': math.acos, 'atan': math.atan,
    'atan2': math.atan2, 'pow': math.pow, 'exp': math.exp, 'log': math.log,
    'min': lambda a, b: min(a, b) if not isinstance(a, tuple) else tuple(map(min, a, b)),
    'max': lambda a, b: max(a, b) if not isinstance(a, tuple) else tuple(map(max, a, b)),
    'clamp': lambda x, lo, hi: lo if x < lo else hi if x > hi else x, 'clamp01': _clamp01,
    'lerp': lambda a, b, t: _lerp(a, b, _clamp01(t)), 'lerpu': _lerp,
    'unlerp': lambda a, b, x: 0.0 if a == b else _clamp01((x - a) / (b - a)),
    'repeat': lambda t, n: _repeat(t, n), 'deltaangle': lambda a, b: _delta_angle(a, b),
    'dot': lambda a, b: float(sum(p * q for p, q in zip(a, b))), 'mag': _length, 'sqrmag': lambda v: sum(x * x for x in v),
    'dist': lambda a, b: _length([p - q for p, q in zip(a, b)]),
    'scale': lambda a, b: tuple(p * q for p, q in zip(a, b)),
    'cross': lambda a, b: (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]),
}
FOLD['dot2'], FOLD['dist2'] = FOLD['dot'], FOLD['dist']


def _repeat(t, length):
    return max(0.0, min(t - math.floor(t / length) * length, length))


def _delta_angle(a, b):
    d = _repeat(b - a, 360.0)
    return d - 360.0 if d > 180.0 else d


def fold(name, sig, ret, values):
    """Value of a call with constant arguments, or None when it has to run in the game."""
    fn = FOLD.get(name)
    if fn is None or QUAT in sig or COLOR in sig or ret not in (FLOAT, VEC2, VEC3):
        return None
    try:
        out = fn(*values)
        return out if not isinstance(out, float) or math.isfinite(out) else None
    except (ValueError, ZeroDivisionError, OverflowError):
        return None


def number_text(x):
    """A number the way C# prints a float: 5 rather than 5.0."""
    x = f32(float(x))
    if x == int(x) and abs(x) < 1e7:
        return str(int(x))
    return ('%.7g' % x).replace('e+', 'E+').replace('e-', 'E-')
