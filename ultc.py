"""ultc - compile a small expression language into Unity UltEvents persistent calls.

    python ultc.py flight.ult --dump                 # show the graph, write nothing
    python ultc.py flight.ult -p Assets/Plane.prefab # write flight.json
    python ultc.py flight.ult --stats                # show per-block call cost report
    python ultc.py flight.ult --check                # validate only, write nothing

The compiled JSON plan is applied to a prefab by `UltEventCompiler.cs` inside Unity,
or interactively from the compiler window (Tools > UltEvents > Compiler).

UltEvents cannot add two floats, has no variables, no comparisons, and no branches.
All four are expressible — awkwardly — and this compiler automates the awkward part:
scalars ride in a Vector3's Y component, state lives in generated Transforms and
GameObjects under `__ultc/`, and branches become driven LifeCycleEvents latches.

See `docs/language.md` for the full language specification.
"""
import argparse
import json
import math
import re
import sys

VERSION = '2.1.0'

# --- assembly-qualified names, verified against shipped Unity/IL2CPP builds -----------

MSCORLIB = 'mscorlib, Version=4.0.0.0, Culture=neutral, PublicKeyToken=b77a5c561934e089'
CORE = 'UnityEngine.CoreModule, Version=0.0.0.0, Culture=neutral, PublicKeyToken=null'
PHYS = 'UnityEngine.PhysicsModule, Version=0.0.0.0, Culture=neutral, PublicKeyToken=null'

AQN = {
    'float':  'System.Single, ' + MSCORLIB,
    'int':    'System.Int32, ' + MSCORLIB,
    'bool':   'System.Boolean, ' + MSCORLIB,
    'string': 'System.String, ' + MSCORLIB,
    'vec3':   'UnityEngine.Vector3, ' + CORE,
    'vec2':   'UnityEngine.Vector2, ' + CORE,
    'quat':   'UnityEngine.Quaternion, ' + CORE,
    'obj':    'UnityEngine.Object, ' + CORE,
    'tf':     'UnityEngine.Transform, ' + CORE,
}
T_TRANSFORM = 'UnityEngine.Transform, ' + CORE
T_V3 = 'UnityEngine.Vector3, ' + CORE
T_V2 = 'UnityEngine.Vector2, ' + CORE
T_QUAT = 'UnityEngine.Quaternion, ' + CORE
T_MATHF = 'UnityEngine.Mathf, ' + CORE
T_TIME = 'UnityEngine.Time, ' + CORE
T_RANDOM = 'UnityEngine.Random, ' + CORE
T_PHYSICS = 'UnityEngine.Physics, ' + PHYS
T_UOBJECT = 'UnityEngine.Object, ' + CORE
T_SYSOBJ = 'System.Object, ' + MSCORLIB
T_SYSBOOL = 'System.Boolean, ' + MSCORLIB
T_SYSSTR = 'System.String, ' + MSCORLIB

T_MARROWENTITY = ('SLZ.Marrow.Interaction.MarrowEntity, SLZ.Marrow, Version=0.0.0.0, '
                  'Culture=neutral, PublicKeyToken=null')

FLOAT_MAX = 3.4028235e38          # JSON has no Infinity literal; a clamp is the same clamp

ENUMS = {
    'Force': ('UnityEngine.ForceMode, ' + PHYS, 0),
    'Impulse': ('UnityEngine.ForceMode, ' + PHYS, 1),
    'VelocityChange': ('UnityEngine.ForceMode, ' + PHYS, 2),
    'Acceleration': ('UnityEngine.ForceMode, ' + PHYS, 5),
    'Locked': ('UnityEngine.ConfigurableJointMotion, ' + PHYS, 0),
    'Limited': ('UnityEngine.ConfigurableJointMotion, ' + PHYS, 1),
    'Free': ('UnityEngine.ConfigurableJointMotion, ' + PHYS, 2),
    'Self': ('UnityEngine.Space, ' + CORE, 0),
    'World': ('UnityEngine.Space, ' + CORE, 1),
}

# Event kind -> (component type, serialized field)
KINDS = {
    'update':    ('UltEvents.UpdateEvents', '_UpdateEvent'),
    'fixed':     ('UltEvents.UpdateEvents', '_FixedUpdateEvent'),
    'late':      ('UltEvents.UpdateEvents', '_LateUpdateEvent'),
    'awake':     ('UltEvents.LifeCycleEvents', '_AwakeEvent'),
    'start':     ('UltEvents.LifeCycleEvents', '_StartEvent'),
    'enable':    ('UltEvents.LifeCycleEvents', '_EnableEvent'),
    'disable':   ('UltEvents.LifeCycleEvents', '_DisableEvent'),
    'destroy':   ('UltEvents.LifeCycleEvents', '_DestroyEvent'),
    'holder':    ('UltEvents.UltEventHolder', '_Event'),
    'delayed':   ('UltEvents.DelayedUltEventHolder', '_Event'),
    'zoneEnter': ('SLZ.Marrow.Zones.ZoneEvents', 'onZoneEnter'),
    'zoneExit':  ('SLZ.Marrow.Zones.ZoneEvents', 'onZoneExit'),
    'zoneOnce':  ('SLZ.Marrow.Zones.ZoneEvents', 'onZoneEnterOneShot'),
}

# Methods that exist in the editor but are stripped from shipped IL2CPP builds: the
# call binds to nothing, returns null, and the null then poisons everything downstream.
STRIPPED = {
    'MoveTowardsAngle': 'compose it from deltaangle() and clamp() instead',
}

# Argument types Unity checks when binding. A mismatch does not error at runtime —
# the call is skipped in silence.
ARG_TYPES = {
    'SetParent': ['UnityEngine.Transform'],
    'set_parent': ['UnityEngine.Transform'],
}

C_LIFECYCLE = 'UltEvents.LifeCycleEvents'
C_DELAYED = 'UltEvents.DelayedUltEventHolder'
C_HOLDER = 'UltEvents.UltEventHolder'
GEN_ROOT = '__ultc'

# Property -> type, so `foo.velocity` needs no `as` annotation.
PROPS = {
    'velocity': 'vec3', 'angularVelocity': 'vec3', 'position': 'vec3',
    'localPosition': 'vec3', 'localScale': 'vec3', 'lossyScale': 'vec3',
    'eulerAngles': 'vec3', 'localEulerAngles': 'vec3', 'centerOfMass': 'vec3',
    'worldCenterOfMass': 'vec3', 'inertiaTensor': 'vec3',
    'up': 'vec3', 'forward': 'vec3', 'right': 'vec3',
    'rotation': 'quat', 'localRotation': 'quat', 'targetRotation': 'quat',
    'targetAngularVelocity': 'vec3', 'targetPosition': 'vec3', 'targetVelocity': 'vec3',
    'connectedAnchor': 'vec3', 'anchor': 'vec3', 'axis': 'vec3',
    'mass': 'float', 'drag': 'float', 'angularDrag': 'float', 'maxAngularVelocity': 'float',
    'pitch': 'float', 'volume': 'float', 'time': 'float', 'spatialBlend': 'float',
    'panStereo': 'float', 'intensity': 'float', 'range': 'float', 'cutoffFrequency': 'float',
    'radius': 'float', 'height': 'float', 'fieldOfView': 'float',
    'activeInHierarchy': 'bool', 'activeSelf': 'bool', 'enabled': 'bool',
    'isKinematic': 'bool', 'useGravity': 'bool', 'isPlaying': 'bool', 'loop': 'bool',
    'mute': 'bool', 'detectCollisions': 'bool', 'freezeRotation': 'bool',
    'isTrigger': 'bool', 'enableCollision': 'bool', 'enablePreprocessing': 'bool',
    'swapBodies': 'bool', 'autoConfigureConnectedAnchor': 'bool',
    'xMotion': 'enum', 'yMotion': 'enum', 'zMotion': 'enum',
    'angularXMotion': 'enum', 'angularYMotion': 'enum', 'angularZMotion': 'enum',
    'text': 'string', 'name': 'string', 'tag': 'string',
    'parent': 'tf', 'gameObject': 'obj', 'transform': 'tf', 'sharedMaterial': 'obj',
    'material': 'obj', 'clip': 'obj', 'connectedBody': 'obj',
}

# Instance methods whose return type we know, so `as` is needed less often.
METHODS = {
    'InverseTransformDirection': 'vec3', 'TransformDirection': 'vec3',
    'InverseTransformPoint': 'vec3', 'TransformPoint': 'vec3',
    'InverseTransformVector': 'vec3', 'TransformVector': 'vec3',
    'GetThumbStickAxis': 'vec2', 'GetTrigger': 'float', 'GetGrip': 'float',
    'GetHand': 'obj', 'HasAttachedHands': 'bool',
    'IsOwner': 'bool', 'HasServer': 'bool', 'SetValue': 'bool',
    'Find': 'tf', 'GetChild': 'tf', 'GetComponent': 'obj',
    'GetComponentInParent': 'obj', 'GetComponentInChildren': 'obj',
    'GetPointVelocity': 'vec3', 'GetRelativePointVelocity': 'vec3',
    'ClosestPoint': 'vec3', 'ClosestPointOnBounds': 'vec3',
    'Invoke': 'void', 'Play': 'void', 'Stop': 'void', 'Pause': 'void',
    'PlayOneShot': 'void', 'SetActive': 'void', 'PlayAudio': 'void',
    'RANDOMPLAY': 'void', 'WakeUp': 'void', 'Sleep': 'void',
    'ResetCenterOfMass': 'void', 'TakeOwnership': 'void',
    'Rotate': 'void', 'LookAt': 'void', 'SetParent': 'void',
    'AddForce': 'void', 'AddRelativeForce': 'void', 'AddForceAtPosition': 'void',
    'AddTorque': 'void', 'AddRelativeTorque': 'void',
    'SetFloat': 'void', 'SetInt': 'void',
}

# Free functions: name -> (declaring type, method, [arg types], return type)
# 'f' float, 'v' vec3, 'V' vec2, 'q' quat, 'b' bool, 's' string, 'o' object
BUILTINS = {
    # --- Mathf -----------------------------------------------------------------------
    'abs':        (T_MATHF, 'Abs', 'f', 'float'),
    'sign':       (T_MATHF, 'Sign', 'f', 'float'),
    'sqrt':       (T_MATHF, 'Sqrt', 'f', 'float'),
    'floor':      (T_MATHF, 'Floor', 'f', 'float'),
    'ceil':       (T_MATHF, 'Ceil', 'f', 'float'),
    'round':      (T_MATHF, 'Round', 'f', 'float'),
    'sin':        (T_MATHF, 'Sin', 'f', 'float'),
    'cos':        (T_MATHF, 'Cos', 'f', 'float'),
    'tan':        (T_MATHF, 'Tan', 'f', 'float'),
    'asin':       (T_MATHF, 'Asin', 'f', 'float'),
    'acos':       (T_MATHF, 'Acos', 'f', 'float'),
    'atan':       (T_MATHF, 'Atan', 'f', 'float'),
    'atan2':      (T_MATHF, 'Atan2', 'ff', 'float'),
    'pow':        (T_MATHF, 'Pow', 'ff', 'float'),
    'exp':        (T_MATHF, 'Exp', 'f', 'float'),
    'log':        (T_MATHF, 'Log', 'f', 'float'),
    'min':        (T_MATHF, 'Min', 'ff', 'float'),
    'max':        (T_MATHF, 'Max', 'ff', 'float'),
    'clamp':      (T_MATHF, 'Clamp', 'fff', 'float'),
    'lerp':       (T_MATHF, 'Lerp', 'fff', 'float'),
    'lerpu':      (T_MATHF, 'LerpUnclamped', 'fff', 'float'),
    'unlerp':     (T_MATHF, 'InverseLerp', 'fff', 'float'),
    'smoothstep': (T_MATHF, 'SmoothStep', 'fff', 'float'),
    'moveto':     (T_MATHF, 'MoveTowards', 'fff', 'float'),
    'pingpong':   (T_MATHF, 'PingPong', 'ff', 'float'),
    'repeat':     (T_MATHF, 'Repeat', 'ff', 'float'),
    'approx':     (T_MATHF, 'Approximately', 'ff', 'bool'),
    'deltaangle': (T_MATHF, 'DeltaAngle', 'ff', 'float'),
    'lerpangle':  (T_MATHF, 'LerpAngle', 'fff', 'float'),
    'movetoangle': (T_MATHF, 'MoveTowardsAngle', 'fff', 'float'),
    # --- Vector3 ---------------------------------------------------------------------
    'dot':        (T_V3, 'Dot', 'vv', 'float'),
    'cross':      (T_V3, 'Cross', 'vv', 'vec3'),
    'scale':      (T_V3, 'Scale', 'vv', 'vec3'),
    'dist':       (T_V3, 'Distance', 'vv', 'float'),
    'mag':        (T_V3, 'Magnitude', 'v', 'float'),
    'sqrmag':     (T_V3, 'SqrMagnitude', 'v', 'float'),
    'normalize':  (T_V3, 'Normalize', 'v', 'vec3'),
    'vlerp':      (T_V3, 'Lerp', 'vvf', 'vec3'),
    'vlerpu':     (T_V3, 'LerpUnclamped', 'vvf', 'vec3'),
    'vslerp':     (T_V3, 'Slerp', 'vvf', 'vec3'),
    'vmoveto':    (T_V3, 'MoveTowards', 'vvf', 'vec3'),
    'clampmag':   (T_V3, 'ClampMagnitude', 'vf', 'vec3'),
    'project':    (T_V3, 'Project', 'vv', 'vec3'),
    'onplane':    (T_V3, 'ProjectOnPlane', 'vv', 'vec3'),
    'reflect':    (T_V3, 'Reflect', 'vv', 'vec3'),
    'angle':      (T_V3, 'Angle', 'vv', 'float'),
    'signedangle': (T_V3, 'SignedAngle', 'vvv', 'float'),
    'vmin':       (T_V3, 'Min', 'vv', 'vec3'),
    'vmax':       (T_V3, 'Max', 'vv', 'vec3'),
    # --- Vector2 ---------------------------------------------------------------------
    'dot2':       (T_V2, 'Dot', 'VV', 'float'),
    'mag2':       (T_V2, 'Magnitude', 'V', 'float'),
    'dist2':      (T_V2, 'Distance', 'VV', 'float'),
    'normalize2': (T_V2, 'Normalize', 'V', 'vec2'),
    # --- Quaternion ------------------------------------------------------------------
    'euler':      (T_QUAT, 'Euler', 'v', 'quat'),
    'inverse':    (T_QUAT, 'Inverse', 'q', 'quat'),
    'qslerp':     (T_QUAT, 'Slerp', 'qqf', 'quat'),
    'qlerp':      (T_QUAT, 'Lerp', 'qqf', 'quat'),
    'lookrot':    (T_QUAT, 'LookRotation', 'vv', 'quat'),
    'angleaxis':  (T_QUAT, 'AngleAxis', 'fv', 'quat'),
    'fromto':     (T_QUAT, 'FromToRotation', 'vv', 'quat'),
    'qangle':     (T_QUAT, 'Angle', 'qq', 'float'),
    'qrotateto':  (T_QUAT, 'RotateTowards', 'qqf', 'quat'),
    # --- engine ----------------------------------------------------------------------
    'gravity':    (T_PHYSICS, 'get_gravity', '', 'vec3'),
    'dt':         (T_TIME, 'get_deltaTime', '', 'float'),
    'fdt':        (T_TIME, 'get_fixedDeltaTime', '', 'float'),
    'now':        (T_TIME, 'get_time', '', 'float'),
    'rand':       (T_RANDOM, 'Range', 'ff', 'float'),
    # --- misc ------------------------------------------------------------------------
    'name_of':    (T_UOBJECT, 'GetName', 'o', 'string'),
    'destroy':    (T_UOBJECT, 'Destroy', 'o', 'void'),
    'instantiate': (T_UOBJECT, 'Instantiate', 'o', 'obj'),
    'concat':     (T_SYSSTR, 'Concat', 'ss', 'string'),
}
SIG_TYPE = {'f': 'float', 'v': 'vec3', 'V': 'vec2', 'q': 'quat',
            'b': 'bool', 's': 'string', 'o': 'obj'}

CONSTS = {
    'up': ('vec3', (0, 1, 0)), 'down': ('vec3', (0, -1, 0)),
    'fwd': ('vec3', (0, 0, 1)), 'back': ('vec3', (0, 0, -1)),
    'right': ('vec3', (1, 0, 0)), 'left': ('vec3', (-1, 0, 0)),
    'zero': ('vec3', (0, 0, 0)), 'one': ('vec3', (1, 1, 1)),
    'PI': ('float', 3.14159265358979), 'DEG2RAD': ('float', 0.0174532925199433),
    'RAD2DEG': ('float', 57.2957795130823), 'MAXFLOAT': ('float', FLOAT_MAX),
}
AXIS = {'x': (1, 0, 0), 'y': (0, 1, 0), 'z': (0, 0, 1)}
TYPES = ('float', 'vec3', 'vec2', 'bool', 'string', 'quat', 'obj', 'tf', 'void')
KEYWORDS = ('use', 'const', 'var', 'vec', 'flag', 'def', 'static', 'event', 'timer',
            'param0', 'param1', 'param2', 'param3',
            'if', 'elif', 'when', 'else', 'while', 'repeat', 'call', 'as', 'true', 'false')


class UltError(Exception):
    pass


# --- values ---------------------------------------------------------------------------

class V:
    """A compiled value: a constant, or the return value of call `idx`.

    A float may be `boxed`, meaning it physically exists as the Y component of a Vector3.
    Keeping floats boxed between operations is what makes the output shorter than a
    hand-built graph: Dot is emitted only when a real float is finally needed.
    """

    __slots__ = ('ty', 'const', 'idx', 'boxed')

    def __init__(self, ty, const=None, idx=None, boxed=False):
        self.ty, self.const, self.idx, self.boxed = ty, const, idx, boxed

    @property
    def is_const(self):
        return self.idx is None

    def __repr__(self):
        return 'V(%s,%r,%s,%s)' % (self.ty, self.const, self.idx, self.boxed)


def num(x):
    return float(x)


def is_target_ref(v):
    return (v.is_const and isinstance(v.const, tuple) and len(v.const) == 2
            and v.const[0] == '@target')


def _const_math_eval(name, vals):
    """Evaluate pure scalar/vector builtins at compile time when all inputs are const."""
    try:
        if name == 'abs':
            return V('float', const=abs(vals[0]))
        if name == 'sign':
            return V('float', const=1.0 if vals[0] >= 0.0 else -1.0)
        if name == 'sqrt' and vals[0] >= 0.0:
            return V('float', const=math.sqrt(vals[0]))
        if name == 'floor':
            return V('float', const=float(math.floor(vals[0])))
        if name == 'ceil':
            return V('float', const=float(math.ceil(vals[0])))
        if name == 'round':
            return V('float', const=float(round(vals[0])))
        if name == 'sin':
            return V('float', const=math.sin(vals[0]))
        if name == 'cos':
            return V('float', const=math.cos(vals[0]))
        if name == 'tan':
            return V('float', const=math.tan(vals[0]))
        if name == 'asin' and -1.0 <= vals[0] <= 1.0:
            return V('float', const=math.asin(vals[0]))
        if name == 'acos' and -1.0 <= vals[0] <= 1.0:
            return V('float', const=math.acos(vals[0]))
        if name == 'atan':
            return V('float', const=math.atan(vals[0]))
        if name == 'atan2':
            return V('float', const=math.atan2(vals[0], vals[1]))
        if name == 'pow':
            return V('float', const=math.pow(vals[0], vals[1]))
        if name == 'exp':
            return V('float', const=math.exp(vals[0]))
        if name == 'log' and vals[0] > 0.0:
            return V('float', const=math.log(vals[0]))
        if name == 'min':
            return V('float', const=min(vals[0], vals[1]))
        if name == 'max':
            return V('float', const=max(vals[0], vals[1]))
        if name == 'clamp':
            return V('float', const=max(vals[1], min(vals[0], vals[2])))
        if name == 'clamp01':
            return V('float', const=max(0.0, min(vals[0], 1.0)))
        if name == 'lerp':
            t = max(0.0, min(vals[2], 1.0))
            return V('float', const=vals[0] + (vals[1] - vals[0]) * t)
        if name == 'lerpu':
            return V('float', const=vals[0] + (vals[1] - vals[0]) * vals[2])
        if name == 'unlerp':
            if vals[0] == vals[1]:
                return V('float', const=0.0)
            t = (vals[2] - vals[0]) / (vals[1] - vals[0])
            return V('float', const=max(0.0, min(t, 1.0)))
        if name == 'repeat' and vals[1] != 0.0:
            return V('float', const=vals[0] - math.floor(vals[0] / vals[1]) * vals[1])
        if name == 'deltaangle':
            return V('float', const=(vals[1] - vals[0] + 180.0) % 360.0 - 180.0)
        if name == 'dot':
            return V('float', const=sum(x * y for x, y in zip(vals[0], vals[1])))
        if name == 'dot2':
            return V('float', const=vals[0][0] * vals[1][0] + vals[0][1] * vals[1][1])
        if name == 'scale':
            return V('vec3', const=tuple(x * y for x, y in zip(vals[0], vals[1])))
        if name == 'mag':
            return V('float', const=math.sqrt(sum(x * x for x in vals[0])))
        if name == 'mag2':
            return V('float', const=math.hypot(vals[0][0], vals[0][1]))
        if name == 'sqrmag':
            return V('float', const=sum(x * x for x in vals[0]))
        if name == 'dist':
            return V('float', const=math.sqrt(sum((x - y) ** 2 for x, y in zip(vals[0], vals[1]))))
        if name == 'dist2':
            return V('float', const=math.hypot(vals[0][0] - vals[1][0], vals[0][1] - vals[1][1]))
        if name == 'cross':
            a, b = vals[0], vals[1]
            return V('vec3', const=(
                a[1] * b[2] - a[2] * b[1],
                a[2] * b[0] - a[0] * b[2],
                a[0] * b[1] - a[1] * b[0],
            ))
    except (ValueError, ZeroDivisionError, OverflowError):
        return None
    return None


# --- lexer ----------------------------------------------------------------------------

TOKEN = re.compile(r"""
    (?P<ws>[ \t]+)
  | (?P<num>\d+\.\d*(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?|\d+(?:[eE][-+]?\d+)?)
  | (?P<str>"(?:[^"\\]|\\.)*")
  | (?P<name>[A-Za-z_][A-Za-z_0-9]*)
  | (?P<op>>=|<=|==|!=|&&|\|\||[-+*/%().,:!=<>])
""", re.X)


def strip_comment(raw):
    """Strip `# ...` comments while ignoring `#` characters inside double-quoted strings."""
    in_str = False
    esc = False
    for idx, ch in enumerate(raw):
        if esc:
            esc = False
            continue
        if ch == '\\' and in_str:
            esc = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if ch == '#' and not in_str:
            return raw[:idx].rstrip()
    return raw.rstrip()


def lex(line, lineno):
    out, pos = [], 0
    while pos < len(line):
        m = TOKEN.match(line, pos)
        if not m:
            raise UltError('line %d: cannot read %r' % (lineno, line[pos:pos + 12]))
        pos = m.end()
        if m.lastgroup != 'ws':
            out.append((m.lastgroup, m.group()))
    return out


def read_lines(text):
    """-> [(lineno, indent, tokens, raw)] with blanks and comments removed.

    A line whose parentheses are still open continues onto the next one, so a long call
    can be wrapped without a continuation character.
    """
    out = []
    pending, depth, start, first = [], 0, 0, None
    for n, raw in enumerate(text.splitlines(), 1):
        stripped = strip_comment(raw)
        if not stripped.strip():
            continue
        ts = lex(stripped.strip(), n)
        if not ts:
            continue
        if depth == 0:
            lead = stripped[:len(stripped) - len(stripped.lstrip(' \t'))]
            start = len(lead.replace('\t', '    '))
            first = n
            pending = []
        pending.extend(ts)
        depth += sum(1 for k, t in ts if t == '(') - sum(1 for k, t in ts if t == ')')
        if depth < 0:
            raise UltError('line %d: unbalanced ")"' % n)
        if depth == 0:
            out.append((first, start, pending, stripped.strip()))
    if depth != 0:
        raise UltError('line %d: unclosed "(" at end of file' % first)
    return out


# --- compiler --------------------------------------------------------------------------

class Scope:
    """Per-event-block state. `if`/`when`/`while` bodies get a fresh one."""

    def __init__(self, calls, outer_consts, shadowed=()):
        self.calls = calls
        self.cse = {}
        self.locals = dict(outer_consts)
        self.shadowed = set(shadowed)


class Compiler:
    def __init__(self):
        self.targets = {}      # name -> {'name','path','component'}
        self.objects = []      # GameObjects the applier must create
        self.blocks = []
        self.consts = {}       # name -> V (compile-time constants)
        self.macros = {}       # name -> (params, tokens)
        self.statics = {}      # name -> assembly-qualified type
        self.state = {}        # name -> ('var'|'vec'|'flag', target name)
        self.state_reads = set()
        self.state_writes = set()
        self.used_targets = set()
        self.seen_events = {}  # (target, comp, field) -> lineno
        self.scope = None
        self.lineno = 0
        self.gen = 0
        self.warnings = []
        self.logical_ops = 0

    # -- diagnostics --------------------------------------------------------------------

    def err(self, msg):
        raise UltError('line %d: %s' % (self.lineno, msg))

    def warn(self, msg):
        self.warnings.append(msg)

    # -- generated objects --------------------------------------------------------------

    def new_object(self, name, component='', active=True, pos=None, delay=None,
                   target_component=''):
        """Declare a GameObject for the applier to create, and a target that names it."""
        if name in self.targets:
            self.err('generated name %r collides with an existing target' % name)
        path = GEN_ROOT + '/' + name
        obj = {'name': name, 'path': path, 'component': component,
               'active': bool(active), 'x': 0.0, 'y': 0.0, 'z': 0.0, 'delay': 0.0}
        if pos:
            obj['x'], obj['y'], obj['z'] = [num(c) for c in pos]
        if delay is not None:
            obj['delay'] = num(delay)
        self.objects.append(obj)
        self.targets[name] = {'name': name, 'path': path,
                              'component': target_component}
        return name

    def unique(self, stem):
        self.gen += 1
        return '%s_%d' % (stem, self.gen)

    # -- emit ---------------------------------------------------------------------------

    def emit(self, method, args, target=None, ret='void'):
        sc = self.scope
        if target is not None:
            self.used_targets.add(target)
        pure = ret != 'void' and (target is None or method.startswith('get_'))
        key = None
        if pure:
            key = (target, method, json.dumps(args, sort_keys=True))
            hit = sc.cse.get(key)
            if hit is not None:
                return hit
        else:
            # Drop cached instance reads after any side-effecting call.
            for k in [k for k in sc.cse if k[0] is not None]:
                del sc.cse[k]
        sc.calls.append({'target': target, 'method': method, 'args': args})
        idx = len(sc.calls) - 1
        if pure:
            sc.cse[key] = idx
        return idx

    def static(self, type_aqn, method, args, ret):
        return V(ret, idx=self.emit(type_aqn + '.' + method, args, None, ret))

    # -- argument encoding --------------------------------------------------------------

    def arg(self, v, want=None):
        want = want or v.ty
        if want == 'float' and v.ty == 'float' and v.boxed:
            v = self.unbox(v)
        if v.is_const:
            c = v.const
            if is_target_ref(v):
                self.used_targets.add(c[1])
                decl = self.targets.get(c[1], {}).get('component', '')
                return {'t': 13, 'target': c[1],
                        's': T_TRANSFORM if decl == 'UnityEngine.Transform'
                        else AQN['obj']}
            if isinstance(c, tuple) and len(c) == 2 and c[0] == '@param':
                return {'t': 14, 'i': c[1], 's': T_MARROWENTITY}
            if v.ty == 'enum' or want == 'enum':
                if not (isinstance(c, tuple) and len(c) == 2):
                    self.err('expected an enum value')
                return {'t': 4, 'i': c[1], 's': c[0]}
            if want == 'float':
                return {'t': 5, 'x': num(c)}
            if want == 'bool':
                return {'t': 1, 'i': 1 if c else 0}
            if want == 'string':
                return {'t': 2, 'str': c}
            if want == 'vec3':
                if v.ty == 'float':                       # a boxed constant float
                    return {'t': 7, 'x': 0.0, 'y': num(c), 'z': 0.0}
                if not (isinstance(c, tuple) and len(c) == 3):
                    self.err('expected a Vector3, got %s' % v.ty)
                return {'t': 7, 'x': num(c[0]), 'y': num(c[1]), 'z': num(c[2])}
            if want == 'vec2':
                if not (isinstance(c, tuple) and len(c) == 2):
                    self.err('expected a Vector2, got %s' % v.ty)
                return {'t': 6, 'x': num(c[0]), 'y': num(c[1])}
            self.err('cannot pass a constant %s where a %s is wanted' % (v.ty, want))
        src = 'vec3' if (v.ty == 'float' and v.boxed) else v.ty
        return {'t': 15, 'i': v.idx, 's': AQN.get(src, AQN['obj'])}

    # -- boxing -------------------------------------------------------------------------

    def unbox(self, v):
        if not (v.ty == 'float' and v.boxed):
            return v
        if v.is_const:
            return V('float', const=v.const)
        return self.static(T_V3, 'Dot',
                           [{'t': 15, 'i': v.idx, 's': AQN['vec3']},
                            {'t': 7, 'x': 0.0, 'y': 1.0, 'z': 0.0}], 'float')

    def box(self, v):
        if v.ty != 'float':
            self.err('expected a float, got %s' % v.ty)
        if v.boxed or v.is_const:
            return V('float', const=v.const, idx=v.idx, boxed=True)
        r = self.static(T_V3, 'op_Multiply',
                        [{'t': 7, 'x': 0.0, 'y': 1.0, 'z': 0.0},
                         {'t': 15, 'i': v.idx, 's': AQN['float']}], 'vec3')
        return V('float', idx=r.idx, boxed=True)

    def vec_arg(self, v):
        return self.arg(self.box(v), 'vec3') if v.ty == 'float' else self.arg(v, 'vec3')

    def coerce(self, v, want):
        """Argument for a builtin slot; only float<->boxed is implicit."""
        if want == 'vec3' and v.ty != 'vec3':
            self.err('expected a Vector3, got %s' % v.ty)
        if want == 'vec2' and v.ty != 'vec2':
            self.err('expected a Vector2, got %s' % v.ty)
        if want == 'float':
            return self.arg(self.unbox(v), 'float')
        return self.arg(v, want)

    # -- vector composition -------------------------------------------------------------

    def make_vec(self, vals, dim):
        """Construct a constant or runtime vec2/vec3 from float expressions."""
        if len(vals) != dim:
            self.err('vec%d() takes %d float arguments, got %d' % (dim, dim, len(vals)))
        for idx, v in enumerate(vals):
            if v.ty != 'float':
                self.err('vec%d() component %d must be float, got %s' % (dim, idx, v.ty))
        if all(v.is_const for v in vals):
            return V('vec%d' % dim, const=tuple(num(v.const) for v in vals))

        ty = 'vec%d' % dim
        axes = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)) if dim == 3 \
            else ((1.0, 0.0), (0.0, 1.0))

        # Collect constant parts into one literal and add each non-constant component once.
        const_part = [num(v.const) if v.is_const else 0.0 for v in vals]
        acc = V(ty, const=tuple(const_part)) if any(c != 0.0 for c in const_part) else None

        for axis_i, v in enumerate(vals):
            if v.is_const:
                continue
            if dim == 3 and axis_i == 1 and v.boxed:
                # A boxed float already lives in (0, y, 0) — zero extra calls!
                term = V('vec3', idx=v.idx)
            else:
                term = self.arith('*', V(ty, const=axes[axis_i]), v)
            acc = term if acc is None else self.arith('+', acc, term)

        return acc if acc is not None else V(ty, const=(0.0,) * dim)

    # -- operators ----------------------------------------------------------------------

    def arith(self, op, a, b):
        if a.is_const and b.is_const and a.ty == 'float' and b.ty == 'float':
            f = {'+': lambda p, q: p + q, '-': lambda p, q: p - q,
                 '*': lambda p, q: p * q, '/': lambda p, q: p / q,
                 '%': lambda p, q: p % q}[op]
            try:
                return V('float', const=f(num(a.const), num(b.const)))
            except ZeroDivisionError:
                self.err('division by zero')

        # Constant vector folding
        if a.is_const and b.is_const and a.ty in ('vec3', 'vec2') and b.ty == a.ty and op in ('+', '-'):
            if op == '+':
                return V(a.ty, const=tuple(x + y for x, y in zip(a.const, b.const)))
            return V(a.ty, const=tuple(x - y for x, y in zip(a.const, b.const)))
        if a.is_const and b.is_const and op in ('*', '/'):
            if a.ty in ('vec3', 'vec2') and b.ty == 'float':
                s = num(b.const)
                if op == '/' and s == 0.0:
                    self.err('division by zero')
                return V(a.ty, const=tuple(x * s if op == '*' else x / s for x in a.const))
            if op == '*' and a.ty == 'float' and b.ty in ('vec3', 'vec2'):
                s = num(a.const)
                return V(b.ty, const=tuple(x * s for x in b.const))

        if op == '%':
            return self.builtin('repeat', [a, b])

        if op in ('+', '-'):
            name = 'op_Addition' if op == '+' else 'op_Subtraction'
            if a.ty == 'string' or b.ty == 'string':
                if op == '-':
                    self.err('strings cannot be subtracted')
                if a.is_const and b.is_const and a.ty == 'string' and b.ty == 'string':
                    return V('string', const=a.const + b.const)
                return self.static(T_SYSSTR, 'Concat',
                                   [self.arg(a, 'string'), self.arg(b, 'string')], 'string')
            if a.ty != b.ty:
                self.err('cannot %s a %s and a %s' % (op, a.ty, b.ty))
            if a.ty == 'float':
                r = self.static(T_V3, name, [self.vec_arg(a), self.vec_arg(b)], 'vec3')
                return V('float', idx=r.idx, boxed=True)
            if a.ty in ('vec3', 'vec2'):
                t = T_V3 if a.ty == 'vec3' else T_V2
                return self.static(t, name, [self.arg(a), self.arg(b)], a.ty)
            self.err('cannot %s two %s values' % (op, a.ty))

        if a.ty == 'quat' and b.ty == 'quat' and op == '*':
            return self.static(T_QUAT, 'op_Multiply', [self.arg(a), self.arg(b)], 'quat')
        if a.ty == 'quat' and b.ty == 'vec3' and op == '*':
            return self.static(T_QUAT, 'op_Multiply',
                               [self.arg(a), self.arg(b, 'vec3')], 'vec3')
        if op == '*' and a.ty == 'float' and b.ty in ('vec3', 'vec2'):
            a, b = b, a                                   # normalise to (vector, scalar)
        if a.ty in ('vec3', 'vec2'):
            if b.ty != 'float':
                self.err('a %s can only be scaled by a float' % a.ty)
            t = T_V3 if a.ty == 'vec3' else T_V2
            name = 'op_Multiply' if op == '*' else 'op_Division'
            return self.static(t, name,
                               [self.arg(a), self.arg(self.unbox(b), 'float')], a.ty)
        if a.ty == 'float' and b.ty == 'float':
            name = 'op_Multiply' if op == '*' else 'op_Division'
            r = self.static(T_V3, name,
                            [self.vec_arg(a), self.arg(self.unbox(b), 'float')], 'vec3')
            return V('float', idx=r.idx, boxed=True)
        self.err('cannot %s a %s and a %s' % (op, a.ty, b.ty))

    def compare(self, op, a, b):
        # Compile-time folding for pure constants (never fold target/param refs)
        if (a.is_const and b.is_const and not is_target_ref(a) and not is_target_ref(b)
                and not (isinstance(a.const, tuple) and len(a.const) == 2 and a.const[0] == '@param')
                and not (isinstance(b.const, tuple) and len(b.const) == 2 and b.const[0] == '@param')):
            if a.ty == 'float' and b.ty == 'float':
                pa, pb = num(a.const), num(b.const)
                res = {'==': abs(pa - pb) < 1e-6, '!=': abs(pa - pb) >= 1e-6,
                       '>=': pa >= pb, '<=': pa <= pb, '>': pa > pb, '<': pa < pb}[op]
                return V('bool', const=res)
            if op in ('==', '!=') and a.ty == b.ty and a.ty in ('bool', 'string'):
                eq = (a.const == b.const)
                return V('bool', const=eq if op == '==' else not eq)

        if op in ('==', '!=') and not (a.ty == 'float' and b.ty == 'float'):
            r = self.static(T_SYSOBJ, 'Equals', [self.arg(a), self.arg(b)], 'bool')
            return self.logical_not(r) if op == '!=' else r
        a, b = self.unbox(a), self.unbox(b)
        if op == '==':
            return self.static(T_MATHF, 'Approximately',
                               [self.arg(a, 'float'), self.arg(b, 'float')], 'bool')
        if op == '!=':
            return self.logical_not(self.compare('==', a, b))
        if op == '<':
            return self.logical_not(self.compare('>=', a, b))
        if op == '>':
            return self.logical_not(self.compare('<=', a, b))
        # a >= b  <=>  a == max(a, b)  <=>  Approximately(a, Clamp(b, a, +MAX))
        # a <= b  <=>  a == min(a, b)  <=>  Approximately(a, Clamp(b, -MAX, a))
        if op == '>=':
            m = self.static(T_MATHF, 'Clamp',
                            [self.arg(b, 'float'), self.arg(a, 'float'),
                             {'t': 5, 'x': FLOAT_MAX}], 'float')
        else:
            m = self.static(T_MATHF, 'Clamp',
                            [self.arg(b, 'float'), {'t': 5, 'x': -FLOAT_MAX},
                             self.arg(a, 'float')], 'float')
        return self.static(T_MATHF, 'Approximately',
                           [self.arg(a, 'float'), self.arg(m, 'float')], 'bool')

    def logical_not(self, v):
        if v.ty != 'bool':
            self.err('"!" needs a bool, got %s' % v.ty)
        if v.is_const:
            return V('bool', const=not v.const)
        false = self.static(T_SYSBOOL, 'Parse', [{'t': 2, 'str': 'False'}], 'bool')
        return self.static(T_SYSOBJ, 'Equals',
                           [self.arg(v, 'bool'), self.arg(false, 'bool')], 'bool')

    def logical(self, op, a, b):
        """&& and || via arithmetic on 0/1 floats - UltEvents has no boolean operators."""
        if a.ty != 'bool' or b.ty != 'bool':
            self.err('"%s" needs two bools' % op)
        # Constant short-circuit folding
        if a.is_const:
            if op == '&&':
                return b if a.const else V('bool', const=False)
            return V('bool', const=True) if a.const else b
        if b.is_const:
            if op == '&&':
                return a if b.const else V('bool', const=False)
            return V('bool', const=True) if b.const else a

        self.logical_ops += 1
        fa, fb = self.bool_to_float(a), self.bool_to_float(b)
        if op == '&&':
            return self.compare('>=', self.arith('+', fa, fb), V('float', const=2.0))
        return self.compare('>=', self.arith('+', fa, fb), V('float', const=1.0))

    def bool_to_float(self, v):
        """bool -> 0/1 float via a generated LifeCycleEvents object."""
        if v.is_const:
            return V('float', const=1.0 if v.const else 0.0)
        slot = self.new_object(self.unique('bool'), component=C_LIFECYCLE, active=False)
        tf = slot + '_tf'
        self.targets[tf] = {'name': tf, 'path': self.targets[slot]['path'],
                            'component': 'UnityEngine.Transform'}
        self.emit('SetActive', [self.arg(v, 'bool')], slot)
        self.blocks.append(self.mini_block(slot, 'enable', tf, 1.0))
        self.blocks.append(self.mini_block(slot, 'disable', tf, 0.0))
        return V('float', idx=self.emit('get_localPosition', [], tf, 'vec3'), boxed=True)

    def mini_block(self, owner, kind, slot, value):
        comp, field = KINDS[kind]
        calls = [{'target': slot, 'method': 'set_localPosition',
                  'args': [{'t': 7, 'x': 0.0, 'y': num(value), 'z': 0.0}]}]
        return {'target': owner, 'component': comp, 'field': field, 'calls': calls}

    # -- builtins -----------------------------------------------------------------------

    POLY = {'dot': 'dot2', 'mag': 'mag2', 'dist': 'dist2', 'normalize': 'normalize2'}

    def builtin(self, name, a):
        if name == 'vec3':
            return self.make_vec(a, 3)
        if name == 'vec2':
            return self.make_vec(a, 2)
        if name in self.POLY and a and a[0].ty == 'vec2':
            name = self.POLY[name]
        if name == 'movetoangle':
            if len(a) != 3:
                self.err('movetoangle() takes 3 arguments, got %d' % len(a))
            cur, want, maxd = a
            diff = self.builtin('deltaangle', [cur, want])
            step = self.builtin('clamp',
                                [diff, self.arith('*', maxd, V('float', const=-1.0)), maxd])
            return self.arith('+', cur, step)
        if name == 'fmt':
            if len(a) < 2:
                self.err('fmt() takes a format string and at least one value')
            return self.static(T_SYSSTR, 'Format',
                               [self.arg(a[0], 'string')] + [self.arg(x) for x in a[1:]],
                               'string')
        if name == 'clamp01':
            if len(a) != 1:
                self.err('clamp01() takes 1 argument, got %d' % len(a))
            if a[0].is_const and a[0].ty == 'float':
                folded = _const_math_eval('clamp01', [num(a[0].const)])
                if folded is not None:
                    return folded
            return self.static(T_MATHF, 'Clamp',
                               [self.coerce(a[0], 'float'),
                                {'t': 5, 'x': 0.0}, {'t': 5, 'x': 1.0}], 'float')
        spec = BUILTINS.get(name)
        if spec is None:
            self.err('unknown function %s()' % name)
        type_aqn, method, sig, ret = spec
        if len(a) != len(sig):
            self.err('%s() takes %d argument(s), got %d' % (name, len(sig), len(a)))
        if sig and all(v.is_const for v in a) and all(c in ('f', 'v', 'V') for c in sig):
            # Validate types before attempting constant folding
            ok_types = all(
                (c == 'f' and v.ty == 'float')
                or (c == 'v' and v.ty == 'vec3')
                or (c == 'V' and v.ty == 'vec2')
                for v, c in zip(a, sig)
            )
            if ok_types:
                folded = _const_math_eval(name, [v.const for v in a])
                if folded is not None:
                    return folded
        args = [self.coerce(v, SIG_TYPE[c]) for v, c in zip(a, sig)]
        if ret == 'void':
            self.emit(type_aqn + '.' + method, args, None, 'void')
            return V('void')
        return self.static(type_aqn, method, args, ret)

    def member(self, v, name):
        if name in AXIS and v.ty in ('vec3', 'vec2'):
            if v.ty == 'vec2' and name == 'z':
                self.err('a Vector2 has no .z')
            if v.is_const:
                idx = {'x': 0, 'y': 1, 'z': 2}[name]
                return V('float', const=num(v.const[idx]))
            t = T_V2 if v.ty == 'vec2' else T_V3
            if v.ty == 'vec2':
                ax = AXIS[name][:2]
                lit = {'t': 6, 'x': num(ax[0]), 'y': num(ax[1])}
            else:
                ax = AXIS[name]
                lit = {'t': 7, 'x': num(ax[0]), 'y': num(ax[1]), 'z': num(ax[2])}
            return self.static(t, 'Dot', [self.arg(v), lit], 'float')
        if name == 'magnitude':
            return self.builtin('mag2' if v.ty == 'vec2' else 'mag', [v])
        if name == 'normalized':
            return self.builtin('normalize2' if v.ty == 'vec2' else 'normalize', [v])
        if name == 'sqrMagnitude' and v.ty == 'vec3':
            return self.builtin('sqrmag', [v])
        self.err('no member .%s on a %s value' % (name, v.ty))

    # -- state variables ----------------------------------------------------------------

    def read_state(self, name):
        self.state_reads.add(name)
        kind, tgt = self.state[name]
        if kind == 'flag':
            return V('bool', idx=self.emit('get_activeInHierarchy', [], tgt, 'bool'))
        idx = self.emit('get_localPosition', [], tgt, 'vec3')
        # A float variable IS its Transform's boxed Y, so reading costs one call.
        return V('float', idx=idx, boxed=True) if kind == 'var' else V('vec3', idx=idx)

    def accumulate_state(self, name, v, sign):
        """`x += e` on a var/vec, lowered to Transform.Translate - one call, no read."""
        self.state_writes.add(name)
        kind, tgt = self.state[name]
        if kind == 'flag':
            self.err('a flag cannot be accumulated; assign true/false')
        if kind == 'var':
            if v.ty != 'float':
                self.err('var %r takes a float, got %s' % (name, v.ty))
            if sign < 0:
                v = self.arith('*', v, V('float', const=-1.0))
            self.emit('Translate', [self.vec_arg(v), self.arg(V('enum', const=ENUMS['Self']))],
                      tgt)
        else:
            if v.ty != 'vec3':
                self.err('vec %r takes a Vector3, got %s' % (name, v.ty))
            if sign < 0:
                v = self.arith('*', v, V('float', const=-1.0))
            self.emit('Translate', [self.arg(v, 'vec3'),
                                    self.arg(V('enum', const=ENUMS['Self']))], tgt)

    def write_state(self, name, v):
        self.state_writes.add(name)
        kind, tgt = self.state[name]
        if kind == 'flag':
            if v.ty != 'bool':
                self.err('flag %r takes a bool, got %s' % (name, v.ty))
            self.emit('SetActive', [self.arg(v, 'bool')], tgt)
        elif kind == 'var':
            if v.ty != 'float':
                self.err('var %r takes a float, got %s' % (name, v.ty))
            self.emit('set_localPosition', [self.vec_arg(v)], tgt)
        else:
            if v.ty != 'vec3':
                self.err('vec %r takes a Vector3, got %s' % (name, v.ty))
            self.emit('set_localPosition', [self.arg(v, 'vec3')], tgt)

    # -- expressions --------------------------------------------------------------------

    def parse_expr(self, ts, i):
        return self.p_or(ts, i)

    def p_or(self, ts, i):
        v, i = self.p_and(ts, i)
        while i < len(ts) and ts[i][1] == '||':
            b, i = self.p_and(ts, i + 1)
            v = self.logical('||', v, b)
        return v, i

    def p_and(self, ts, i):
        v, i = self.p_cmp(ts, i)
        while i < len(ts) and ts[i][1] == '&&':
            b, i = self.p_cmp(ts, i + 1)
            v = self.logical('&&', v, b)
        return v, i

    def p_cmp(self, ts, i):
        v, i = self.p_add(ts, i)
        while i < len(ts) and ts[i][1] in ('>=', '<=', '==', '!=', '<', '>'):
            op = ts[i][1]
            b, i = self.p_add(ts, i + 1)
            v = self.compare(op, v, b)
        return v, i

    def p_add(self, ts, i):
        v, i = self.p_mul(ts, i)
        while i < len(ts) and ts[i][1] in ('+', '-'):
            op = ts[i][1]
            b, i = self.p_mul(ts, i + 1)
            v = self.arith(op, v, b)
        return v, i

    def p_mul(self, ts, i):
        v, i = self.p_unary(ts, i)
        while i < len(ts) and ts[i][1] in ('*', '/', '%'):
            op = ts[i][1]
            b, i = self.p_unary(ts, i + 1)
            v = self.arith(op, v, b)
        return v, i

    def p_unary(self, ts, i):
        if i < len(ts) and ts[i][1] == '-':
            v, i = self.p_unary(ts, i + 1)
            if v.is_const and v.ty == 'float':
                return V('float', const=-num(v.const)), i
            if v.is_const and v.ty in ('vec3', 'vec2'):
                return V(v.ty, const=tuple(-num(c) for c in v.const)), i
            return self.arith('*', v, V('float', const=-1.0)), i
        if i < len(ts) and ts[i][1] == '!':
            v, i = self.p_unary(ts, i + 1)
            return self.logical_not(v), i
        return self.p_postfix(ts, i)

    def p_postfix(self, ts, i):
        v, i = self.p_primary(ts, i)
        while i < len(ts) and ts[i][1] == '.':
            if i + 1 >= len(ts) or ts[i + 1][0] != 'name':
                self.err('expected a member name after "."')
            if i + 2 < len(ts) and ts[i + 2][1] == '(':
                self.err('methods can only be called on declared targets, not on values')
            v = self.member(v, ts[i + 1][1])
            i += 2
        if i + 1 < len(ts) and ts[i][1] == 'as' and ts[i + 1][1] in TYPES:
            target_ty = ts[i + 1][1]
            if v.ty == 'float' and v.boxed and target_ty != 'vec3':
                v = self.unbox(v)
            v = V(target_ty, const=v.const, idx=v.idx)
            i += 2
        return v, i

    def p_args(self, ts, i):
        if i >= len(ts) or ts[i][1] != '(':
            self.err('expected "("')
        i += 1
        out = []
        if i < len(ts) and ts[i][1] == ')':
            return out, i + 1
        while True:
            v, i = self.parse_expr(ts, i)
            out.append(v)
            if i >= len(ts):
                self.err('unclosed "("')
            if ts[i][1] == ',':
                i += 1
                continue
            if ts[i][1] == ')':
                return out, i + 1
            self.err('expected "," or ")" in an argument list')

    def p_primary(self, ts, i):
        if i >= len(ts):
            self.err('unexpected end of expression')
        kind, tok = ts[i]
        if kind == 'num':
            return V('float', const=float(tok)), i + 1
        if kind == 'str':
            s = tok[1:-1].replace('\\"', '"').replace('\\n', '\n').replace('\\\\', '\\')
            return V('string', const=s), i + 1
        if tok == '(':
            depth, j, commas = 0, i, 0
            while j < len(ts):
                if ts[j][1] == '(':
                    depth += 1
                elif ts[j][1] == ')':
                    depth -= 1
                    if depth == 0:
                        break
                elif ts[j][1] == ',' and depth == 1:
                    commas += 1
                j += 1
            if commas:
                vals, i2 = self.p_args(ts, i)
                if len(vals) in (2, 3):
                    return self.make_vec(vals, len(vals)), i2
                self.err('a vector literal has 2 or 3 components')
            v, i2 = self.parse_expr(ts, i + 1)
            if i2 >= len(ts) or ts[i2][1] != ')':
                self.err('unclosed "("')
            return v, i2 + 1
        if kind != 'name':
            self.err('unexpected %r' % tok)

        if tok in ('true', 'false'):
            return V('bool', const=(tok == 'true')), i + 1
        if re.fullmatch(r'param[0-3]', tok):
            return V('obj', const=('@param', int(tok[5:]))), i + 1
        if tok in ENUMS:
            return V('enum', const=ENUMS[tok]), i + 1
        if tok in self.scope.locals:
            return self.scope.locals[tok], i + 1
        if tok in self.consts:
            return self.consts[tok], i + 1
        if tok in self.state:
            return self.read_state(tok), i + 1
        if tok in self.macros:
            args, i2 = self.p_args(ts, i + 1)
            return self.expand_macro(tok, args), i2
        if tok in self.statics and i + 1 < len(ts) and ts[i + 1][1] == '.':
            return self.static_call(ts, i)
        if tok in self.targets:
            if i + 1 < len(ts) and ts[i + 1][1] == '.':
                return self.target_access(ts, i)
            return V('obj', const=('@target', tok)), i + 1
        if i + 1 < len(ts) and ts[i + 1][1] == '(':
            args, i2 = self.p_args(ts, i + 1)
            return self.builtin(tok, args), i2
        if tok in CONSTS:
            ty, c = CONSTS[tok]
            return V(ty, const=c), i + 1
        if tok in BUILTINS and not BUILTINS[tok][2]:
            return self.builtin(tok, []), i + 1
        if tok in self.scope.shadowed:
            self.err('%r holds a runtime value from the enclosing block, which cannot '
                     'cross into an if/when/while body - store it in a "var" instead'
                     % tok)
        self.err('unknown name %r - declare it with use/var/const, or check the spelling'
                 % tok)

    def static_call(self, ts, i):
        sname = ts[i][1]
        if i + 2 >= len(ts) or ts[i + 2][0] != 'name':
            self.err('expected a method name after %s.' % sname)
        method = ts[i + 2][1]
        args, i = self.p_args(ts, i + 3)
        ret = 'void'
        if i + 1 < len(ts) and ts[i][1] == 'as' and ts[i + 1][1] in TYPES:
            ret, i = ts[i + 1][1], i + 2
        enc = [self.arg(a) for a in args]
        idx = self.emit(self.statics[sname] + '.' + method, enc, None, ret)
        return V(ret, idx=idx), i

    def target_access(self, ts, i):
        tname = ts[i][1]
        if i + 2 >= len(ts) or ts[i + 2][0] != 'name':
            self.err('expected a member name after %s.' % tname)
        member = ts[i + 2][1]
        i += 3
        if i < len(ts) and ts[i][1] == '(':
            args, i = self.p_args(ts, i)
            ret = METHODS.get(member, 'void')
            if i + 1 < len(ts) and ts[i][1] == 'as' and ts[i + 1][1] in TYPES:
                ret, i = ts[i + 1][1], i + 2
            idx = self.emit(member, [self.arg(a) for a in args], tname, ret)
            return V(ret, idx=idx), i
        ty = PROPS.get(member)
        if ty is None:
            if i + 1 < len(ts) and ts[i][1] == 'as' and ts[i + 1][1] in TYPES:
                ty, i = ts[i + 1][1], i + 2
            else:
                self.err('unknown property .%s - write "%s.%s as <type>", or add it to PROPS'
                         % (member, tname, member))
        return V(ty, idx=self.emit('get_' + member, [], tname, ty)), i

    def expand_macro(self, name, args):
        params, body = self.macros[name]
        if len(args) != len(params):
            self.err('%s() takes %d argument(s), got %d' % (name, len(params), len(args)))
        saved = self.scope.locals
        self.scope.locals = dict(saved)
        self.scope.locals.update(dict(zip(params, args)))
        try:
            v, i = self.parse_expr(body, 0)
            if i != len(body):
                self.err('macro %s has trailing tokens in its body' % name)
        finally:
            self.scope.locals = saved
        return v

    # -- statements ---------------------------------------------------------------------

    def statement(self, ts):
        if ts[0][1] == 'call':
            if len(ts) != 2 or ts[1][0] != 'name':
                self.err('call <target>')
            if ts[1][1] not in self.targets:
                self.err('call: %r is not a declared target' % ts[1][1])
            self.emit('Invoke', [], ts[1][1])
            return
        # target.member = expr
        if (len(ts) > 3 and ts[0][1] in self.targets and ts[1][1] == '.'
                and ts[2][0] == 'name' and ts[3][1] == '='):
            v, i = self.parse_expr(ts, 4)
            if i != len(ts):
                self.err('trailing tokens after the assignment')
            self.emit('set_' + ts[2][1], [self.arg(v, PROPS.get(ts[2][1], v.ty))], ts[0][1])
            return
        # name += expr / name -= expr   (state variables only)
        if (len(ts) > 3 and ts[0][0] == 'name' and ts[1][1] in ('+', '-')
                and ts[2][1] == '=' and ts[0][1] in self.state):
            v, i = self.parse_expr(ts, 3)
            if i != len(ts):
                self.err('trailing tokens after the assignment')
            self.accumulate_state(ts[0][1], v, 1 if ts[1][1] == '+' else -1)
            return
        # name = expr   (state variable, or a compile-time local)
        if len(ts) > 2 and ts[0][0] == 'name' and ts[1][1] == '=':
            name = ts[0][1]
            v, i = self.parse_expr(ts, 2)
            if i != len(ts):
                self.err('trailing tokens after the assignment')
            if name in self.state:
                self.write_state(name, v)
            elif name in self.targets or name in self.consts or name in self.macros:
                self.err('%r is already a target, const or def' % name)
            elif name in self.scope.shadowed:
                self.err('%r comes from the enclosing block; assigning to it here would '
                         'be discarded when the body ends - declare it as a "var"' % name)
            else:
                self.scope.locals[name] = v
            return
        v, i = self.parse_expr(ts, 0)
        if i != len(ts):
            self.err('trailing tokens')

    # -- blocks -------------------------------------------------------------------------

    def nested(self, calls):
        outer = self.scope
        items = list(outer.locals.items()) if outer else []
        return Scope(calls,
                     {k: v for k, v in items if v.is_const},
                     [k for k, v in items if not v.is_const]
                     + list(outer.shadowed if outer else []))

    def compile_body(self, lines, start, indent, calls, label):
        """Compile statements at `indent` into `calls`; returns the next line index."""
        outer = self.scope
        self.scope = self.nested(calls)
        i = start
        try:
            while i < len(lines):
                lineno, ind, ts, raw = lines[i]
                if ind < indent:
                    break
                if ind > indent:
                    self.err('unexpected indentation')
                self.lineno = lineno
                kw = ts[0][1]
                if kw in ('if', 'when'):
                    i = self.compile_branch(lines, i, indent, label, kw == 'if')
                    continue
                if kw == 'while':
                    i = self.compile_while(lines, i, indent, label)
                    continue
                if kw == 'repeat':
                    i = self.compile_repeat(lines, i, indent, label)
                    continue
                if kw in ('else', 'elif'):
                    break
                self.statement(ts)
                i += 1
        finally:
            self.scope = outer
        return i

    def gate(self, latch, cond, forced):
        """Drive a latch object from `cond`.

        `forced` means the arm must run on every evaluation, so the latch is first forced
        LOW and then set to the condition: a true condition transitions and fires, a false
        one produces no transition at all.
        """
        if forced:
            self.emit('SetActive', [{'t': 1, 'i': 0}], latch)
        self.emit('SetActive', [self.arg(cond, 'bool')], latch)

    def body_indent(self, lines, i, indent, what):
        if i + 1 >= len(lines) or lines[i + 1][1] <= indent:
            self.err('%s needs an indented body' % what)
        return lines[i + 1][1]

    def compile_branch(self, lines, i, indent, label, forced):
        """`if`/`when` + optional `elif` chain + optional `else` -> driven latches."""
        lineno, _, ts, _ = lines[i]
        kw = ts[0][1]
        self.lineno = lineno
        if ts[-1][1] != ':':
            self.err('%s <condition>:' % kw)
        cond, j = self.parse_expr(ts, 1)
        if j != len(ts) - 1:
            self.err('trailing tokens in the %s condition' % kw)
        if cond.ty != 'bool':
            self.err('%s needs a bool condition, got %s' % (kw, cond.ty))

        stem = 'if' if forced else 'when'
        latch = self.new_object(self.unique(stem), component=C_LIFECYCLE, active=False)
        self.gate(latch, cond, forced)

        inner = self.body_indent(lines, i, indent, kw)
        then_calls = []
        i = self.compile_body(lines, i + 1, inner, then_calls, label + '/' + latch)
        self.blocks.append({'target': latch, 'component': C_LIFECYCLE,
                            'field': '_EnableEvent', 'calls': then_calls})

        if i < len(lines) and lines[i][1] == indent and lines[i][2][0][1] == 'elif':
            if not forced:
                self.lineno = lines[i][0]
                self.err('elif is only supported on "if", not "when" (nest an if inside else)')
            other = self.new_object(self.unique('ifelse'), component=C_LIFECYCLE, active=False)
            self.gate(other, self.logical_not(cond), True)
            else_calls = []
            outer = self.scope
            self.scope = self.nested(else_calls)
            try:
                i = self.compile_branch(lines, i, indent, label + '/' + other, True)
            finally:
                self.scope = outer
            self.blocks.append({'target': other, 'component': C_LIFECYCLE,
                                'field': '_EnableEvent', 'calls': else_calls})
            return i

        if i < len(lines) and lines[i][1] == indent and lines[i][2][0][1] == 'else':
            self.lineno = lines[i][0]
            if len(lines[i][2]) != 2 or lines[i][2][-1][1] != ':':
                self.err('else:')
            inner = self.body_indent(lines, i, indent, 'else')
            else_calls = []
            if forced:
                other = self.new_object(self.unique('ifelse'),
                                        component=C_LIFECYCLE, active=False)
                self.gate(other, self.logical_not(cond), True)
                i = self.compile_body(lines, i + 1, inner, else_calls,
                                      label + '/' + other)
                self.blocks.append({'target': other, 'component': C_LIFECYCLE,
                                    'field': '_EnableEvent', 'calls': else_calls})
            else:
                i = self.compile_body(lines, i + 1, inner, else_calls,
                                      label + '/' + latch)
                self.blocks.append({'target': latch, 'component': C_LIFECYCLE,
                                    'field': '_DisableEvent', 'calls': else_calls})
        return i

    def compile_while(self, lines, i, indent, label, cond_tokens=None, counter=None):
        """`while <cond>:` -> an UltEventHolder that re-invokes itself through a gate."""
        lineno, _, ts, _ = lines[i]
        self.lineno = lineno
        cond_tokens = cond_tokens if cond_tokens is not None else ts[1:-1]
        if not cond_tokens:
            self.err('while <condition>:')

        loop = self.new_object(self.unique('loop'), component=C_HOLDER,
                               target_component=C_HOLDER)
        latch = self.new_object(self.unique('loopgate'), component=C_LIFECYCLE,
                                active=False)

        def emit_gate():
            c, j = self.parse_expr(cond_tokens, 0)
            if j != len(cond_tokens):
                self.err('trailing tokens in the while condition')
            if c.ty != 'bool':
                self.err('while needs a bool condition, got %s' % c.ty)
            self.gate(latch, c, True)

        emit_gate()

        inner = self.body_indent(lines, i, indent, 'while')
        body_calls = []
        outer = self.scope
        self.scope = self.nested(body_calls)
        try:
            i = self.compile_body(lines, i + 1, inner, body_calls, label + '/' + loop)
            if counter is not None:
                self.accumulate_state(counter, V('float', const=1.0), 1)
            emit_gate()
        finally:
            self.scope = outer

        self.blocks.append({'target': loop, 'component': C_HOLDER, 'field': '_Event',
                            'calls': body_calls})
        self.blocks.append({'target': latch, 'component': C_LIFECYCLE,
                            'field': '_EnableEvent',
                            'calls': [{'target': loop, 'method': 'Invoke', 'args': []}]})
        return i

    def compile_repeat(self, lines, i, indent, label):
        """`repeat <name> <count>:` - a bounded loop over a generated counter var."""
        lineno, _, ts, _ = lines[i]
        self.lineno = lineno
        count = (None if len(ts) != 4 or ts[1][0] != 'name' or ts[3][1] != ':'
                 else self.literal_number(ts[2]))
        if count is None:
            self.err('repeat <name> <count>:  (count may be a float const)')
        name = ts[1][1]
        if count <= 0:
            self.err('repeat count must be positive')
        self.check_free(name)
        tgt = self.new_object('var_' + self.unique(name), active=True, pos=(0, 0, 0),
                              target_component='UnityEngine.Transform')
        self.state[name] = ('var', tgt)
        self.write_state(name, V('float', const=0.0))
        cond = lex('%s < %g' % (name, count), lineno)
        try:
            return self.compile_while(lines, i, indent, label, cond_tokens=cond,
                                      counter=name)
        finally:
            del self.state[name]
            self.state_reads.discard(name)
            self.state_writes.discard(name)

    # -- declarations -------------------------------------------------------------------

    def declaration(self, ts):
        kw = ts[0][1]
        if kw == 'use':
            if len(ts) < 3 or ts[1][0] != 'name' or ts[2][0] != 'str':
                self.err('use <name> "<path>" [Component]')
            name = ts[1][1]
            self.check_free(name)
            component = ''.join(t[1] for t in ts[3:])
            self.targets[name] = {'name': name, 'path': ts[2][1][1:-1],
                                  'component': component}
            return
        if kw == 'static':
            if len(ts) != 4 or ts[1][0] != 'name' or ts[2][1] != '=' or ts[3][0] != 'str':
                self.err('static <name> = "<assembly-qualified type>"')
            self.check_free(ts[1][1])
            self.statics[ts[1][1]] = ts[3][1][1:-1]
            return
        if kw == 'const':
            if len(ts) < 4 or ts[1][0] != 'name' or ts[2][1] != '=':
                self.err('const <name> = <constant expression>')
            self.check_free(ts[1][1])
            self.scope = Scope([], {})
            v, i = self.parse_expr(ts, 3)
            self.scope = None
            if i != len(ts) or not v.is_const:
                self.err('const must be a compile-time constant')
            self.consts[ts[1][1]] = v
            return
        if kw == 'def':
            if len(ts) < 5 or ts[1][0] != 'name' or ts[2][1] != '(':
                self.err('def <name>(<params>) = <expression>')
            name = ts[1][1]
            self.check_free(name)
            j, params = 3, []
            while j < len(ts) and ts[j][1] != ')':
                if ts[j][0] == 'name':
                    params.append(ts[j][1])
                elif ts[j][1] != ',':
                    self.err('bad parameter list')
                j += 1
            if j >= len(ts) or ts[j][1] != ')':
                self.err('unclosed "(" in def %s' % name)
            if j + 1 >= len(ts) or ts[j + 1][1] != '=' or j + 2 >= len(ts):
                self.err('def <name>(<params>) = <expression>')
            self.macros[name] = (params, ts[j + 2:])
            return
        if kw in ('var', 'vec', 'flag'):
            if len(ts) < 2 or ts[1][0] != 'name':
                self.err('%s <name> [= <initial value>]' % kw)
            name = ts[1][1]
            self.check_free(name)
            init = None
            if len(ts) > 2:
                if ts[2][1] != '=':
                    self.err('%s <name> [= <initial value>]' % kw)
                self.scope = Scope([], {})
                v, i = self.parse_expr(ts, 3)
                self.scope = None
                if i != len(ts) or not v.is_const:
                    self.err('a %s initial value must be a compile-time constant' % kw)
                init = v
            if kw == 'flag':
                if init is not None and init.ty != 'bool':
                    self.err('flag %r initial value must be bool, got %s' % (name, init.ty))
                on = bool(init.const) if init is not None else False
                tgt = self.new_object('flag_' + name, active=on)
            else:
                pos = (0, 0, 0)
                if init is not None:
                    if kw == 'var':
                        if init.ty != 'float':
                            self.err('var %r initial value must be float, got %s' % (name, init.ty))
                        pos = (0, num(init.const), 0)
                    else:
                        if init.ty != 'vec3':
                            self.err('vec %r initial value must be vec3, got %s' % (name, init.ty))
                        pos = tuple(num(c) for c in init.const)
                tgt = self.new_object(('var_' if kw == 'var' else 'vec_') + name,
                                      active=True, pos=pos,
                                      target_component='UnityEngine.Transform')
            self.state[name] = (kw, tgt)
            return
        self.err('unknown declaration %r' % kw)

    def check_free(self, name):
        if name in KEYWORDS:
            self.err('%r is a keyword' % name)
        if (name in self.targets or name in self.consts or name in self.macros
                or name in self.state or name in self.statics):
            self.err('%r is already declared' % name)

    # -- top level ----------------------------------------------------------------------

    def compile(self, text, prefab):
        lines = read_lines(text)
        i = 0
        while i < len(lines):
            lineno, indent, ts, raw = lines[i]
            self.lineno = lineno
            if indent != 0:
                self.err('unexpected indentation at the top level')
            kw = ts[0][1]
            if kw in ('use', 'const', 'var', 'vec', 'flag', 'def', 'static'):
                self.declaration(ts)
                i += 1
                continue
            if kw in ('event', 'timer'):
                block, body_at = self.open_block(ts)
                calls = block['calls']
                if body_at is not None and i + 1 < len(lines) and lines[i + 1][1] > 0:
                    self.blocks.append(block)
                    i = self.compile_body(lines, i + 1, lines[i + 1][1], calls,
                                          block['target'])
                else:
                    self.blocks.append(block)
                    i += 1
                continue
            self.err('expected a declaration, "event" or "timer", got %r' % kw)

        if not self.blocks:
            self.err('nothing to compile - no event blocks')

        OWNER = {'set_localPosition': 'UnityEngine.Transform',
                 'get_localPosition': 'UnityEngine.Transform',
                 'set_localEulerAngles': 'UnityEngine.Transform',
                 'Translate': 'UnityEngine.Transform',
                 'SetParent': 'UnityEngine.Transform',
                 'SetActive': '', 'get_activeInHierarchy': ''}
        by_name = {t['name']: t for t in self.targets.values()}
        for b in self.blocks:
            for c in b['calls']:
                t = by_name.get(c['target']) if c['target'] else None
                if t is None:
                    continue
                if c['method'] == 'Invoke':
                    if not t['component']:
                        raise UltError(
                            'call Invoke() on target %r would bind against the '
                            'GameObject; it belongs to an UltEvents holder' % t['name'])
                    continue
                want = OWNER.get(c['method'])
                if want is None:
                    continue
                if t['component'] != want:
                    raise UltError(
                        'call %s() on target %r would bind against %r, but that method '
                        'belongs to %s - such a call never errors, it just does nothing'
                        % (c['method'], t['name'], t['component'] or 'the GameObject',
                           want or 'the GameObject'))

        for b in self.blocks:
            for c in b['calls']:
                short = c['method'].rsplit('.', 1)[-1]
                if short in STRIPPED:
                    raise UltError('%s() is missing from the shipped game build - %s'
                                   % (short, STRIPPED[short]))
                want = ARG_TYPES.get(short)
                if not want:
                    continue
                for n, (a, wanted) in enumerate(zip(c['args'], want)):
                    got = a.get('s', '')
                    if got and got.split(',')[0] != wanted:
                        raise UltError(
                            '%s() argument %d is typed %r, but the method takes %s - '
                            'a mismatched argument makes the call bind to nothing'
                            % (short, n, got.split(',')[0], wanted))

        made = {GEN_ROOT + '/' + o['name'] for o in self.objects}
        for t in self.targets.values():
            if t['path'].startswith(GEN_ROOT + '/') and t['path'] not in made:
                raise UltError('internal: target %r points at %r, which no generated '
                               'object creates' % (t['name'], t['path']))

        # Collect static hygiene warnings (never fail unless --strict)
        for name, (kind, _) in self.state.items():
            if name not in self.state_reads and name not in self.state_writes:
                self.warn('unused %s %r' % (kind, name))
            elif name not in self.state_reads:
                self.warn('%s %r is written but never read' % (kind, name))
        if self.logical_ops > 0:
            self.warn('%d runtime &&/|| operator(s) generated %d extra bool-cast object(s); '
                      'nested `if` is cheaper in hot FixedUpdate loops'
                      % (self.logical_ops, self.logical_ops * 2))

        return {'version': VERSION, 'prefab': prefab,
                'targets': list(self.targets.values()),
                'objects': self.objects,
                'events': self.blocks}

    def literal_number(self, tok):
        """A block header's count/delay: a plain number or the name of a float const."""
        if tok[0] == 'num':
            return float(tok[1])
        c = self.consts.get(tok[1])
        if c is not None and c.is_const and c.ty == 'float':
            return num(c.const)
        return None

    def open_block(self, ts):
        if ts[-1][1] != ':':
            self.err('%s ... : is missing the colon' % ts[0][1])
        if ts[0][1] == 'timer':
            delay = (None if len(ts) != 4 or ts[1][0] != 'name'
                     else self.literal_number(ts[2]))
            if delay is None:
                self.err('timer <name> <seconds>:  (seconds may be a float const)')
            name = ts[1][1]
            self.check_free(name)
            tgt = self.new_object('timer_' + name, component=C_DELAYED, delay=delay,
                                  target_component=C_DELAYED)
            info = self.targets.pop(tgt)
            self.targets[name] = {'name': name, 'path': info['path'],
                                  'component': C_DELAYED}
            return ({'target': name, 'component': C_DELAYED, 'field': '_Event',
                     'calls': []}, True)
        if len(ts) != 4 or ts[1][0] != 'name':
            self.err('event <target> <kind>:')
        tname, kind = ts[1][1], ts[2][1]
        if tname not in self.targets:
            self.err('event target %r is not declared' % tname)
        if kind not in KINDS:
            self.err('unknown event kind %r - one of: %s'
                     % (kind, ', '.join(sorted(KINDS))))
        comp, field = KINDS[kind]
        key = (tname, comp, field)
        if key in self.seen_events:
            self.err('duplicate event block %s.%s (first defined on line %d); '
                     'applying two blocks to the same event field overwrites the first'
                     % (tname, kind, self.seen_events[key]))
        self.seen_events[key] = self.lineno
        self.used_targets.add(tname)
        return ({'target': tname, 'component': comp, 'field': field, 'calls': []}, True)


# --- pretty printer & cost report ------------------------------------------------------

def render(plan):
    def short(a):
        t = a['t']
        if t == 1:
            return 'true' if a.get('i') else 'false'
        if t == 2:
            return repr(a.get('str', ''))
        if t == 4:
            return 'enum(%d)' % a.get('i', 0)
        if t == 5:
            return '%g' % a.get('x', 0.0)
        if t == 6:
            return '(%g, %g)' % (a.get('x', 0), a.get('y', 0))
        if t == 7:
            return '(%g, %g, %g)' % (a.get('x', 0), a.get('y', 0), a.get('z', 0))
        if t == 13:
            return 'obj<%s>' % a.get('target')
        if t == 14:
            return 'param%d' % a.get('i', 0)
        if t == 15:
            return '$%d' % a['i']
        return 't%d' % t

    out = []
    if plan['objects']:
        out.append('--- generated objects under %s/' % GEN_ROOT)
        for o in plan['objects']:
            extra = o['component'].split('.')[-1] if o['component'] else ''
            out.append('    %-24s %-24s active=%s'
                       % (o['name'], extra, o['active']))
        out.append('')
    for b in plan['events']:
        out.append('=== %s  %s.%s' % (b['target'], b['component'].split('.')[-1],
                                      b['field']))
        for n, c in enumerate(b['calls']):
            m = c['method']
            if c['target'] is None and ',' in m:
                ty, meth = m.rsplit('.', 1)
                head = ty.split(',')[0].split('.')[-1] + '.' + meth
            else:
                head = (c['target'] or '?') + '.' + m
            out.append('  $%-2d %s(%s)' % (n, head, ', '.join(short(a) for a in c['args'])))
    return '\n'.join(out)


def render_stats(plan):
    """Format a compact cost & hotspot breakdown of a compiled plan."""
    by_kind = {}
    for o in plan['objects']:
        prefix = o['name'].split('_')[0]
        by_kind[prefix] = by_kind.get(prefix, 0) + 1

    ranked = sorted(plan['events'], key=lambda b: len(b['calls']), reverse=True)
    fixed_calls = sum(len(b['calls']) for b in plan['events']
                      if b['field'] == '_FixedUpdateEvent')
    update_calls = sum(len(b['calls']) for b in plan['events']
                       if b['field'] == '_UpdateEvent')

    lines = ['--- ultc cost report ---']
    lines.append('FixedUpdate top-level calls : %d' % fixed_calls)
    lines.append('Update top-level calls      : %d' % update_calls)
    if by_kind:
        breakdown = ', '.join('%s=%d' % (k, by_kind[k]) for k in sorted(by_kind))
        lines.append('Generated objects           : %d (%s)' % (len(plan['objects']), breakdown))
    lines.append('')
    lines.append('Top event blocks by call count:')
    for b in ranked[:15]:
        lines.append('  %4d  %-26s %s.%s'
                     % (len(b['calls']), b['target'],
                        b['component'].split('.')[-1], b['field']))
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('source', nargs='?', help='path to .ult source file')
    ap.add_argument('-o', '--out', help='plan path (default: <source>.json)')
    ap.add_argument('-p', '--prefab', default='', help='prefab path recorded in the plan')
    ap.add_argument('--dump', action='store_true', help='print the graph, write nothing')
    ap.add_argument('--check', action='store_true', help='compile and validate only, write nothing')
    ap.add_argument('--stats', action='store_true', help='print per-block call cost report')
    ap.add_argument('--quiet', action='store_true', help='only print errors and the summary')
    ap.add_argument('--warnings', action='store_true', help='print static hygiene warnings')
    ap.add_argument('--strict', action='store_true', help='treat warnings as errors')
    ap.add_argument('--require-prefab', action='store_true',
                    help='fail if -p/--prefab is omitted when writing a plan')
    ap.add_argument('--version', action='version', version='ultc ' + VERSION)
    args = ap.parse_args(argv)

    if not args.source:
        ap.error('the following arguments are required: source')

    try:
        with open(args.source, encoding='utf-8') as f:
            text = f.read()
    except OSError as exc:
        print('ultc: %s' % exc, file=sys.stderr)
        return 2

    compiler = Compiler()
    try:
        plan = compiler.compile(text, args.prefab)
    except UltError as exc:
        print('%s: %s' % (args.source, exc), file=sys.stderr)
        return 1

    will_write = not args.dump and not args.check
    if will_write and not args.prefab:
        msg = 'no -p <prefab> given; UltEventCompiler.Apply() will require an active scene selection'
        if args.require_prefab:
            print('%s: error: %s' % (args.source, msg), file=sys.stderr)
            return 1
        compiler.warn(msg)

    if compiler.warnings and (args.warnings or args.strict or (will_write and not args.prefab)):
        for w in compiler.warnings:
            print('%s: warning: %s' % (args.source, w), file=sys.stderr)
        if args.strict:
            return 1

    if not args.quiet and not args.check and not args.stats:
        print(render(plan))
        print('')
    if args.stats:
        print(render_stats(plan))
        print('')

    total = sum(len(b['calls']) for b in plan['events'])
    print('ultc %s: %d block(s), %d call(s), %d generated object(s)'
          % (VERSION, len(plan['events']), total, len(plan['objects'])))

    if not will_write:
        return 0
    out = args.out or (args.source.rsplit('.', 1)[0] + '.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(plan, f, indent=1)
    print('wrote %s' % out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
