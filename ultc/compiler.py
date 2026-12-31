"""Syntax tree -> call lists.

Where UltEvents lacks a feature, a generated object under `__ultc/` provides it:
  storage   a Transform position, a timer's delay, an active state or an object name keeps a value
  branch    a LifeCycleEvents object is switched on by the condition and runs its body
  loop      a branch that switches itself on again
  after     a DelayedUltEventHolder
"""
import copy
import difflib
import json
import math

from . import analysis, api as api_module, builtins, languages, optimizer, syntax
from .api import (ANY, BEHAVIOUR, BOOL, COLOR, COMPONENT, FLOAT, GAMEOBJECT, INT, QUAT, STRING, TRANSFORM, TYPE, UOBJECT,
                  VALUE_TYPES, VEC2, VEC3, VOID, Overload, display)
from .graph import EFFECT, FILL, GET, PURE, READ, SET, CallList, Effect, optimize, to_plan
from .syntax import UltError
from .values import AXES, EXACT, MATHF, NUMBERS, V2, V3, VECTORS, Silent, V, Values, const, number

VERSION = '3.1.0'
ROOT = '__ultc'

LIFECYCLE = 'UltEvents.LifeCycleEvents'
UPDATE = 'UltEvents.UpdateEvents'
HOLDER = 'UltEvents.UltEventHolder'
DELAYED = 'UltEvents.DelayedUltEventHolder'
ZONE = 'SLZ.Marrow.Zones.ZoneEvents'
TRIGGER = 'UltEvents.TriggerEvents3D'
COLLISION = 'UltEvents.CollisionEvents3D'

EVENTS = {
    'update': (UPDATE, '_UpdateEvent'), 'fixed': (UPDATE, '_FixedUpdateEvent'), 'late': (UPDATE, '_LateUpdateEvent'),
    'awake': (LIFECYCLE, '_AwakeEvent'), 'start': (LIFECYCLE, '_StartEvent'), 'enable': (LIFECYCLE, '_EnableEvent'),
    'disable': (LIFECYCLE, '_DisableEvent'), 'destroy': (LIFECYCLE, '_DestroyEvent'),
    'holder': (HOLDER, '_Event'), 'delayed': (DELAYED, '_Event'),
    'zoneEnter': (ZONE, 'onZoneEnter'), 'zoneExit': (ZONE, 'onZoneExit'), 'zoneOnce': (ZONE, 'onZoneEnterOneShot'),
    'triggerEnter': (TRIGGER, '_TriggerEnterEvent'), 'triggerStay': (TRIGGER, '_TriggerStayEvent'),
    'triggerExit': (TRIGGER, '_TriggerExitEvent'),
    'collisionEnter': (COLLISION, '_CollisionEnterEvent'), 'collisionStay': (COLLISION, '_CollisionStayEvent'),
    'collisionExit': (COLLISION, '_CollisionExitEvent'),
}
ENGINE_DRIVEN = ('update', 'fixed', 'late', 'timer', 'delayed')      # never run in the middle of another event

# type -> (component that stores it, getter, setter, prefix of the object name)
OBJECT_STORE = 'UnityEngine.XR.Interaction.Toolkit.AffordanceSystem.State.XRInteractorAffordanceStateProvider'
STORAGE = {
    FLOAT: (TRANSFORM, 'get_localPosition', 'set_localPosition', 'var_'),
    INT: (TRANSFORM, 'get_localPosition', 'set_localPosition', 'var_'),
    VEC2: (TRANSFORM, 'get_localPosition', 'set_localPosition', 'var_'),
    VEC3: (TRANSFORM, 'get_localPosition', 'set_localPosition', 'vec_'),
    QUAT: (TRANSFORM, 'get_localRotation', 'set_localRotation', 'var_'),
    BOOL: ('', 'get_activeSelf', 'SetActive', 'flag_'),
    STRING: ('', 'get_name', 'set_name', 'var_'),
    'UnityEngine.Material[]': ('UnityEngine.MeshRenderer', 'get_sharedMaterials', 'set_sharedMaterials', 'var_'),
}
ZERO = {FLOAT: 0.0, INT: 0, VEC2: (0, 0), VEC3: (0, 0, 0), QUAT: (0, 0, 0), BOOL: False, STRING: ''}
PLAIN = DELAYED, 'get_Delay', 'set_Delay', 'num_'          # a number that is mostly used as a float

PURE_TYPES = frozenset(('UnityEngine.Mathf', V2, V3, 'UnityEngine.Vector4', 'UnityEngine.Quaternion', 'UnityEngine.Color',
                        'UnityEngine.Time', 'UnityEngine.LayerMask', 'System.Math', 'System.String', 'System.Boolean',
                        'System.Single', 'System.Int32', 'System.Convert', 'System.Text.RegularExpressions.Regex'))
READ_PREFIXES = ('get_', 'Get', 'Is', 'Has', 'Find', 'Transform', 'InverseTransform', 'ClosestPoint', 'Compare', 'ToString',
                 'Equals', 'Raycast', 'Linecast', 'Check', 'Contains', 'IndexOf', 'Substring', 'Split', 'Evaluate')
WAKES_EVENTS = ('SetActive', 'set_enabled', 'set_parent', 'SetParent', 'DetachChildren', 'SendMessage', 'BroadcastMessage',
                'Invoke', 'Instantiate', 'DestroyImmediate', 'AddComponent')

ROUNDING = ('floor', 'ceil', 'round', 'sign')
KEEPS_WHOLE = ('abs', 'min', 'max', 'clamp', 'repeat')
VALUE_MEMBERS = ('x', 'y', 'z', 'w', 'r', 'g', 'b', 'a', 'magnitude', 'sqrMagnitude', 'normalized', 'Length')
# functions of numbers that Vector3 has too -> how many of their arguments are vectors there
VECTOR_ARGS = {'min': 2, 'max': 2, 'clamp': 3, 'lerp': 2, 'lerpu': 2, 'moveto': 2}
# methods that take x, y, z as well as a vector
SPREAD = ('Rotate', 'Translate', 'AddForce', 'AddRelativeForce', 'AddTorque', 'AddRelativeTorque', 'TransformPoint',
          'TransformDirection', 'TransformVector', 'InverseTransformPoint', 'InverseTransformDirection', 'InverseTransformVector')
AUTO = 'auto'              # a parameter that takes whatever type it is given

INLINE_SIZE = 4, 40        # a function this short is copied into its callers; the second number is for level 3
UNROLL_SIZE = 32, 128      # a counted loop is unrolled up to this many statements
COPIES = 3000              # statements that level 3 may copy in one script
NESTED_TURNS = 32          # turns that may run one inside another; the stack holds about a hundred
GROUP = 16                 # longer loops run their turns in groups of this many
MANY_TURNS = 2000          # worth a warning: the game waits for all of them


class Scope:
    def __init__(self, block, stored=()):
        self.block = block
        self.pure, self.reads, self.stored = {}, {}, dict(stored)


class Routine:
    """One event, function call or `after` body while it is being compiled."""

    def __init__(self, frame, reentrant, params=None):
        self.frame = frame                  # Local -> V, or State when it is stored
        self.reentrant = reentrant
        self.flags = {}                     # exit kind -> State
        self.result = None
        self.returns = None
        self.direct = False                 # the only `return` is the last statement
        self.params = params or []
        self.param_syms = {}


class State:
    def __init__(self, name, ty, target, hidden, pos, key, access):
        self.name, self.ty, self.target, self.hidden, self.pos = name, ty, target, hidden, pos
        self.key = key                          # the same in every pass over the source
        self.getter, self.setter = access[1:3]
        self.form = 'raw' if access is PLAIN else 'box' if ty in NUMBERS else None
        self.steady = False                     # a float that is only ever given whole numbers
        self.was_read = self.was_written = False
        self.starts = None                      # position of the first value when no type was written


class Fraction(Exception):
    """A name that started with a whole number is given a fraction later."""


class Compiler(Values):
    def __init__(self, api=None, level=2, fractions=(), plain=()):
        self.api = api or api_module.load()
        self.level = level                      # see optimizer.py
        self.smart = level >= 2
        self.fractions = set(fractions)         # where names start that need the type float
        self.plain = set(plain)                 # keys of the numbers that are stored as floats
        self.copied = 0
        self.targets = {}           # name -> {'name', 'path', 'component'}
        self.objects = []
        self.blocks = []
        self.consts = {}
        self.exposed = []
        self.states = {}
        self.macros = {}
        self.funcs = {}
        self.types = {}             # `static` aliases: name -> type
        self.extra_types = {}       # type -> assembly-qualified name given in the source
        self.events = {}            # (target path, component, field) -> line
        self.errors, self.warnings, self.notes = [], [], []
        self.hidden = set()
        self.sync_writes = set()
        self.compiled_funcs = {}
        self.active_funcs = []
        self.calls_to = {}
        self.scope = None
        self.routine = None
        self.frames = []            # the locals of every routine, for editors
        self.stores = []            # every State
        self.source = None          # the program as written
        self.macro_args = None
        self.counter = 0
        self.taken = set()          # names of the script and of the generated objects
        self.pos = (0, 0)
        self.site = None            # where the macro being expanded is used
        self.prefab = ''

    # -- diagnostics

    def err(self, msg, pos=None):
        raise UltError(msg, pos or self.pos)

    def warn(self, msg, pos=None):
        pos = pos or self.pos
        if (msg, pos) not in self.notes:
            self.notes.append((msg, pos))
            self.warnings.append('line %d: %s' % (pos[0], msg))

    def report(self, e):
        if not isinstance(e, Silent):
            self.errors.append(e)

    def unknown_name(self, name):
        names = (list(self.states) + list(self.targets) + list(self.consts) + list(self.macros) + list(self.funcs)
                 + list(builtins.CONSTS) + [s.name for s in (self.routine.frame if self.routine else ())])
        near = difflib.get_close_matches(name, names, 1, 0.7)
        self.err('unknown name %r%s' % (name, '; did you mean %r?' % near[0] if near else
                                        ' - declare it with use, var or const, or assign it in this block first'))

    # -- entry point

    def compile(self, text, prefab='', overrides=None, language='ult'):
        """-> plan. Raises the first UltError; `errors` then holds all of them."""
        while True:
            try:
                self.translate(text, overrides, language)
                break
            except Fraction as e:
                self.__init__(self.api, self.level, self.fractions | {e.args[0]})
        if self.smart:
            self.choose_storage(text, overrides, language)
        for s in self.states.values():
            if not s.was_read:
                word = 'written but never read' if s.was_written else 'never used'
                self.warn('%r is %s' % (s.name, word), s.pos)
        states = [{'name': s.name, 'type': s.ty, 'target': s.target} for s in self.states.values()]
        self.plan = to_plan(self.blocks, list(self.targets.values()), self.objects, states, VERSION, prefab or self.prefab)
        return self.plan

    def choose_storage(self, text, overrides, language):
        """A number can be kept as a float or inside a vector. Start with vectors, let the uses of every
        number vote, and keep the program that makes fewer calls."""
        for _ in range(self.level):
            numbers = {s.target: s.form == 'raw' for s in self.stores if s.ty in NUMBERS}
            votes = optimizer.storage_votes(self.blocks, numbers)
            total = {}
            for s in self.stores:
                if s.target in votes:
                    total[s.key] = total.get(s.key, 0.0) + votes[s.target]
            plain = {key for key, gain in total.items() if gain > 1e-9}
            if plain == self.plain:
                return
            before, now = dict(self.__dict__), optimizer.cost(self.blocks)
            self.__init__(self.api, self.level, self.fractions, plain)
            self.source = before['source']
            self.translate(text, overrides, language)
            if optimizer.cost(self.blocks) >= now:
                self.__dict__ = before
                return

    def translate(self, text, overrides, language):
        program, errors = languages.parse(text, language)
        self.errors += errors
        self.overrides = dict(overrides or {})
        self.program = program
        if self.source is None:
            self.source = copy.deepcopy(program)       # what follows changes the declarations
        self.taken = {d.name for d in program if hasattr(d, 'name')}
        for d in program:
            self.guard(self.declare, d)
        for name in self.overrides:
            self.errors.append(UltError('there is no "expose %s" to set' % name))
        self.count_calls(program)
        self.find_sync_writes(program)
        if self.smart:
            self.find_steady(program)
        for d in program:
            if isinstance(d, (syntax.Event, syntax.Timer)):
                self.guard(self.event, d)
        for name, f in self.funcs.items():
            if not self.calls_to.get(name):
                self.warn('function %r is never called' % name, f.pos)
        if not any(isinstance(d, (syntax.Event, syntax.Timer)) for d in program) and not self.errors:
            self.errors.append(UltError('nothing to compile: there is no "event" or "timer"'))
        if self.errors:
            self.errors.sort(key=lambda e: (e.line, e.col))
            raise self.errors[0]
        if self.level:
            optimize(self.blocks, self.hidden)
        if self.smart:
            optimizer.sink(self.blocks, self.hidden)
            optimizer.compare_sizes(self.blocks, {s.target for s in self.stores if s.form == 'box'})
            optimize(self.blocks, self.hidden)

    def guard(self, fn, d):
        try:
            fn(d)
        except UltError as e:
            self.report(e)

    # -- declarations

    def declare(self, d):
        self.pos = d.pos
        kind = type(d)
        if kind is syntax.Prefab:
            self.prefab = d.path
        elif kind is syntax.Use:
            self.check_free(d.name)
            self.targets[d.name] = {'name': d.name, 'path': d.path, 'component': self.component_type(d.type)}
        elif kind is syntax.Static:
            self.check_free(d.name)
            name = d.type.split(',')[0].strip()
            if ',' not in d.type:
                self.err('static needs the assembly too: "%s, <Assembly>"' % name)
            self.check_blocked(name)
            ty = api_module.SHORT.get(name, name)
            self.types[d.name] = ty
            if not self.api.known(ty):
                self.extra_types[ty] = d.type
        elif kind is syntax.Const:
            self.check_free(d.name)
            v = self.constant(d.value, 'a const')
            if d.exposed:
                v = self.expose(d, v)
            self.consts[d.name] = v
        elif kind is syntax.State:
            self.check_free(d.name)
            self.declare_state(d)
        elif kind is syntax.Def:
            self.check_free(d.name)
            self.macros[d.name] = d
        elif kind is syntax.Func:
            self.check_free(d.name)
            self.funcs[d.name] = d
            d.base, d.versions, d.weight = d.name, {}, analysis.size(d.body)
            d.params = [self.parameter(*p) for p in d.params]
            d.type = None if d.type in (None, AUTO) else self.type(d.type)
        elif kind is syntax.Timer:
            self.check_free(d.name)
            delay = self.constant(d.delay, 'a timer delay')
            if delay.ty not in NUMBERS or delay.const < 0:
                self.err('a timer delay is a number of seconds')
            o = self.new_object(self.free('timer_' + d.name), DELAYED, delay=delay.const)
            self.targets[d.name] = {'name': d.name, 'path': o['path'], 'component': DELAYED}
        elif kind is syntax.Event and d.kind == 'holder':
            self.events.setdefault(('holder', d.target), d.pos[0])

    def parameter(self, name, ty, default):
        default = default and self.constant(default, 'a default value')
        if ty == AUTO:
            return name, AUTO, default
        ty = self.type(ty)
        return name, ty, default and self.convert(default, ty, 'parameter %r' % name)

    def check_free(self, name):
        for table in (self.targets, self.consts, self.states, self.macros, self.funcs, self.types):
            if name in table:
                self.err('%r is already declared' % name)

    def constant(self, node, what):
        scope, self.scope = self.scope, Scope(CallList('', '', ''))
        try:
            v = self.lower(node)
        finally:
            self.scope = scope
        self.pos = node.pos
        self.check_value(v)
        if not v.fixed or v.clr:
            self.err('%s must be known at compile time' % what)
        return v

    def literal(self, node):
        """The value of an expression made of plain values and constants, or None. Translates nothing else,
        so it can be asked about any expression."""
        for n in analysis.walk(node):
            if isinstance(n, syntax.Name):
                if getattr(n, 'sym', None) or n.id not in self.consts and n.id not in builtins.CONSTS or n.id in (self.macro_args or ()):
                    return None
            elif not isinstance(n, (syntax.Num, syntax.Str, syntax.Bool, syntax.Unary, syntax.Binary, syntax.Vector)):
                return None
        try:
            v = self.constant(node, '')
        except UltError:
            return None
        return v if v.known else None

    def expose(self, d, v):
        if v.ty not in ZERO or v.ty == QUAT:
            self.err('only numbers, vectors, bools and texts can be exposed, not %s' % display(v.ty))
        default = v
        if d.name in self.overrides:
            v = self.parse_override(d.name, self.overrides.pop(d.name), v.ty)
        self.exposed.append({'name': d.name, 'type': v.ty, 'default': default.const, 'value': v.const, 'line': d.pos[0],
                             'text': self.override_text(default)})
        return v

    @staticmethod
    def override_text(v):
        """A value the way --set takes it."""
        if v.ty in VECTORS:
            return ', '.join(map(builtins.number_text, v.const))
        return builtins.number_text(v.const) if v.ty in NUMBERS else str(v.const).lower() if v.ty == BOOL else v.const

    def parse_override(self, name, text, ty):
        if ty == STRING:
            return const(STRING, text)
        try:
            if ty == BOOL:
                return const(BOOL, {'true': True, 'false': False, '1': True, '0': False}[text.strip().lower()])
            parts = [float(p) for p in text.strip('() ').split(',')]
            if len(parts) == {VEC2: 2, VEC3: 3}.get(ty, 1):
                return const(ty, tuple(parts) if ty in VECTORS else parts[0])
        except (KeyError, ValueError):
            pass
        self.err('%r is not a %s for %r' % (text, ty, name))

    def type(self, name):
        if name in self.types:
            return self.types[name]
        self.check_blocked(name)
        try:
            ty = self.api.find(name)
        except ValueError as e:
            self.err(str(e))
        if ty is None:
            near = difflib.get_close_matches(name, self.api.by_short, 1, 0.75)
            self.err('unknown type %r%s' % (name, '; did you mean %r?' % near[0] if near else ''))
        return ty

    def check_blocked(self, name):
        if api_module.blocked(name):
            self.err('%s: the game refuses to run anything from this type in an UltEvent' % name)

    def component_type(self, name):
        if not name or name == 'GameObject':
            return ''
        if name in self.types:
            return self.types[name]
        if '.' in name:
            try:
                return self.api.find(name) or name          # a component from some other mod
            except ValueError:
                return name
        ty = self.type(name)
        if ty != GAMEOBJECT and not self.api.derives(ty, COMPONENT):
            self.err('%s is not a component' % name)
        return ty

    # -- generated objects and storage

    def new_object(self, name, component='', active=True, delay=0.0, hidden=False, **values):
        o = {'name': name, 'path': ROOT + '/' + name, 'component': component, 'active': active,
             'x': 0.0, 'y': 0.0, 'z': 0.0, 'delay': float(delay), 'hidden': hidden}
        o.update(values)
        self.objects.append(o)
        self.taken.add(name)
        return o

    def new_target(self, name, component='', **options):
        self.new_object(name, component, **options)
        self.targets[name] = {'name': name, 'path': ROOT + '/' + name, 'component': '' if component == LIFECYCLE else component}
        return name

    def free(self, name):
        """The script may have a `use if_1` or `use var_x` of its own."""
        while name in self.taken:
            name += '_'
        return name

    def unique(self, stem):
        self.counter += 1
        return '%s_%d' % (stem, self.counter)

    def storage_for(self, ty):
        if ty in STORAGE:
            return STORAGE[ty]
        if ty not in VALUE_TYPES and not self.api.enum(ty) and self.api.derives(ty, UOBJECT):
            return OBJECT_STORE, 'get_interactorSource', 'set_interactorSource', 'var_'
        return None

    def new_state(self, name, ty, init=None, hidden=True, pos=None):
        key = name, pos or self.pos
        store = PLAIN if key in self.plain and ty in NUMBERS else self.storage_for(ty)
        if store is None:
            self.err('%r is a %s, and a branch or a variable can only keep numbers, vectors, rotations, bools, texts and '
                     'Unity objects; get it again where it is used' % (name, display(ty)))
        component, _, _, prefix = store
        values, active = {}, True
        if init is not None and init.known:
            if ty in NUMBERS:
                values['delay' if store is PLAIN else 'y'] = float(init.const)
            elif ty in VECTORS:
                values.update(zip('xyz', map(float, init.const)))
            elif ty == QUAT:
                values.update(zip(('rx', 'ry', 'rz'), map(float, init.const)))
            elif ty == BOOL:
                active = init.const
        elif init is not None and init.target:
            values['value'] = init.target
        if ty == BOOL and init is None:
            active = False
        if ty == STRING:
            values.update(named=True, label=init.const if init is not None else '')
        if component == OBJECT_STORE:
            active = False                      # its own OnEnable must never run
        full = self.free(prefix + (self.unique(name) if hidden else name))
        self.new_object(full, component if component != TRANSFORM else '', active=active, hidden=hidden, **values)
        self.targets[full] = {'name': full, 'path': ROOT + '/' + full, 'component': component}
        state = State(name if not hidden else full, ty, full, hidden, pos or (0, 0), key, store)
        self.stores.append(state)
        if hidden:
            self.hidden.add(full)
        return state

    def declare_state(self, d):
        ty = self.type(d.type)
        init = None
        if d.value is not None:
            init = self.convert(self.constant(d.value, 'an initial value'), ty, repr(d.name))
        self.states[d.name] = self.new_state(d.name, ty, init, hidden=False, pos=d.pos)

    def read_state(self, s):
        s.was_read = True
        held = self.scope.stored.get(s.target) if self.level else None
        if held is not None:
            return held
        op = self.emit(s.target, s.getter, [], GET, key=s.target)
        self.scope.block.effect.reads.add(s.target)
        if s.ty in NUMBERS:
            v = V(s.ty, box=op) if s.form == 'box' else V(s.ty, op=op)
            v.steady = s.steady
        elif s.ty == VEC2:
            v = V(VEC2, op=self.static(V2, 'op_Implicit', [self.ref(op, VEC3)]))
        else:
            v = V(s.ty, op=op)
        self.scope.stored[s.target] = v
        return v

    def write_state(self, s, v):
        s.was_written = True
        held = self.scope.stored.get(s.target) if self.level else None
        if held is not None and held.known and v.known and held.const == v.const:
            return
        if s.ty in NUMBERS:
            arg = self.box_arg(v) if s.form == 'box' else self.raw_arg(v)
        elif s.ty == VEC2 and v.known:
            arg = self.const_arg(const(VEC3, tuple(v.const) + (0.0,)), VEC3)
        elif s.ty == VEC2:
            arg = self.ref(self.static(V2, 'op_Implicit', [self.arg(v)]), VEC3)
        elif self.storage_for(s.ty)[0] == OBJECT_STORE:
            arg = self.arg(v, UOBJECT)
        else:
            arg = self.arg(v, s.ty)
        self.emit(s.target, s.setter, [arg], SET, key=s.target)
        self.scope.block.effect.writes.add(s.target)
        self.scope.stored[s.target] = v

    def apply_effect(self, e):
        """Forget everything the operation may have changed."""
        scope = self.scope
        if e.world or e.events:
            scope.reads.clear()
        gone = set(e.writes)
        if e.events:
            gone |= self.sync_writes
            if self.routine and self.routine.reentrant:
                gone |= self.hidden
        for key in gone:
            scope.stored.pop(key, None)
        scope.block.effect.add(e)

    # -- whole-program facts

    def count_calls(self, program):
        """How often every function is called, counting only what can be reached."""
        graph = {}
        for d in program:
            if isinstance(d, (syntax.Event, syntax.Timer, syntax.Func, syntax.Def)):
                graph[id(d)] = [n.fn.id for n in analysis.walk(d.value if isinstance(d, syntax.Def) else d.body)
                                if isinstance(n, syntax.Call) and isinstance(n.fn, syntax.Name)]
        self.graph = graph
        seen = set()

        def visit(d):
            for name in graph[id(d)]:
                callee = self.funcs.get(name) or self.macros.get(name)
                if callee is None:
                    continue
                if name in self.funcs:
                    self.calls_to[name] = self.calls_to.get(name, 0) + 1
                if name not in seen:
                    seen.add(name)
                    visit(callee)

        for d in program:
            if isinstance(d, (syntax.Event, syntax.Timer)):
                visit(d)

    def find_sync_writes(self, program):
        """Storage that an event triggered in the middle of another one can change."""
        for d in program:
            if isinstance(d, syntax.Event) and d.kind not in ENGINE_DRIVEN:
                todo, seen = [d], set()
                while todo:
                    cur = todo.pop()
                    if not isinstance(cur, syntax.Def):
                        names = analysis.assigned(cur.body)
                        self.sync_writes |= {self.states[n].target for n in names if n in self.states}
                    for name in self.graph[id(cur)]:
                        callee = self.funcs.get(name) or self.macros.get(name)
                        if callee is not None and name not in seen:
                            seen.add(name)
                            todo.append(callee)

    def find_steady(self, program):
        """Floats that are counters in truth: every value the source gives them is a whole number."""
        taken = {p[0] if isinstance(p, tuple) else p for d in program if isinstance(d, (syntax.Func, syntax.Def)) for p in d.params}
        values = {name: [] for name, s in self.states.items() if s.ty == FLOAT and name not in taken}
        for d in program:
            if isinstance(d, syntax.State) and d.name in values and d.value is not None:
                values[d.name].append(d.value)
            for n in analysis.walk(getattr(d, 'body', None) or []):
                if isinstance(n, syntax.Assign) and isinstance(n.target, syntax.Name) and n.target.id in values:
                    values[n.target.id].append(n.value if n.op in ('', '+', '-', '*') else None)
                elif isinstance(n, syntax.Repeat):
                    values.pop(n.name, None)
        steady = set(values)

        def whole(x):
            if isinstance(x, syntax.Num):
                return float(x.value).is_integer() and abs(x.value) <= EXACT
            if isinstance(x, syntax.Name):
                c = self.consts.get(x.id)
                return x.id in steady or c is not None and c.ty in NUMBERS and c.whole
            if isinstance(x, syntax.Unary):
                return x.op == '-' and whole(x.x)
            if isinstance(x, syntax.Binary):
                return x.op in ('+', '-', '*') and whole(x.a) and whole(x.b)
            return isinstance(x, syntax.Cond) and whole(x.a) and whole(x.b)

        while True:
            broken = {name for name in steady if not all(map(whole, values[name]))}
            if not broken:
                break
            steady -= broken
        for name in steady:
            self.states[name].steady = True

    # -- events

    def prepare(self, stmts):
        """The passes that come before the names of a body are bound."""
        if self.smart:
            stmts = analysis.merge_halves(stmts, self.selectable, self.harmless)
            stmts = analysis.default_first(stmts, set(self.states), self.harmless, self.mentions)
        return analysis.structure(analysis.short_circuit(stmts, self.harmless), self.warn)

    def selectable(self, a, b):
        """Whether `a if test else b` can be computed without a branch."""
        a, b = self.literal(a), self.literal(b)
        return bool(a and b) and (a.ty == b.ty == BOOL or self.can_blend(a, b))

    def mentions(self, x, names):
        return any(isinstance(n, syntax.Name) and (n.id in names or n.id in self.macros) for n in analysis.walk(x))

    @staticmethod
    def can_blend(a, b):
        """Whether b + (a - b) * 1 is exactly a."""
        if a.ty != b.ty or a.ty not in (FLOAT, VEC2, VEC3) or not (a.known and b.known):
            return False
        f = builtins.f32
        pairs = [(a.const, b.const)] if a.ty == FLOAT else zip(a.const, b.const)
        return all(f(f(q) + f(f(p) - f(q))) == f(p) for p, q in pairs)

    def harmless(self, x):
        """Whether running x can change nothing and never fail."""
        kind = type(x)
        if kind in (syntax.Num, syntax.Str, syntax.Bool, syntax.Null, syntax.Name, syntax.TypeOf):
            return True
        if kind in (syntax.Unary, syntax.Binary, syntax.Vector, syntax.FStr, syntax.Logic, syntax.Cond, syntax.Cast):
            return all(self.harmless(n) for f in x.fields for n in self.nodes(getattr(x, f)))
        if kind is syntax.Member:
            return self.static_type(x.obj) is not None or self.never_null(x.obj) or x.name in VALUE_MEMBERS and self.harmless(x.obj)
        if kind is syntax.Call and all(map(self.harmless, x.args)):
            if isinstance(x.fn, syntax.Name):
                name = x.fn.id
                if name in self.funcs:
                    return False
                if name in self.macros:
                    return self.harmless(self.macros[name].value)
                return name in builtins.FUNCS and name != 'rand' or name in builtins.PROPERTIES or name in ('vec2', 'vec3', 'color')
            return (self.never_null(x.fn.obj) or self.static_type(x.fn.obj) is not None) and x.fn.name.startswith(READ_PREFIXES)
        return False

    @staticmethod
    def nodes(field):
        return field if isinstance(field, list) else [field] if isinstance(field, syntax.Node) else []

    def never_null(self, x):
        while isinstance(x, syntax.Member) and x.name in ('transform', 'gameObject'):
            x = x.obj
        return isinstance(x, syntax.Name) and x.id in self.targets

    def event(self, d):
        self.pos = d.pos
        if isinstance(d, syntax.Timer):
            component, field, kind, params, target = DELAYED, '_Event', 'timer', [], d.name
        else:
            target, kind = d.target, d.kind
            if target not in self.targets:
                self.err('event target %r is not declared; add: use %s "<path>"' % (target, target))
            component, field, params = self.event_field(target, kind)
        key = (self.targets[target]['path'], component, field)
        if key in self.events:
            self.err('duplicate event block: %s %s is already defined on line %d' % (target, kind, self.events[key]))
        self.events[key] = d.pos[0]
        block = CallList(target, component, field)
        self.blocks.append(block)
        routine = Routine({}, kind not in ENGINE_DRIVEN, params)
        body = self.prepare(d.body)
        _, routine.param_syms = analysis.resolve(body, [], self.is_global)
        for name, sym in routine.param_syms.items():
            n = int(name[5:])
            if params is not None and n >= len(params):
                self.err('%s: a %r event passes %s' % (
                    name, kind, 'no parameters' if not params else '%d parameter%s' % (len(params), 's' * (len(params) > 1))),
                    sym.pos)
        if kind in ('disable', 'destroy') and not self.targets[target]['path'] and self.has_branches(d):
            self.warn('branches and loops do not run here: when the root is switched off, the objects that carry them are off too')
        self.run_routine(routine, block, body)

    def has_branches(self, d):
        return any(isinstance(n, (syntax.If, syntax.When, syntax.While, syntax.Repeat, syntax.Cond))
                   for n in analysis.walk(d.body))

    def event_field(self, target, kind):
        if kind in EVENTS:
            component, field = EVENTS[kind]
            return component, field, self.api.event_params(component, field) or []
        component = self.targets[target]['component']
        if not component:
            self.err('unknown event kind %r - one of: %s; or the name of an UltEvent field when the target is a component'
                     % (kind, ', '.join(sorted(EVENTS))))
        if self.api.known(component):
            found = self.api.field(component, kind)
            if not found:
                self.err('unknown event kind %r, and %s has no field of that name%s'
                         % (kind, display(component), self.api.suggest(component, kind)))
            params = self.api.event_params(component, kind)
            if params is None:
                self.err('%s.%s is not an UltEvent' % (display(component), kind))
            return component, kind, params
        return component, kind, None

    def is_global(self, name):
        return any(name in t for t in (self.states, self.targets, self.consts, self.macros, self.funcs, self.types))

    def run_routine(self, routine, block, body):
        outer = self.scope, self.routine
        self.scope, self.routine = Scope(block), routine
        try:
            for name, sym in routine.param_syms.items():
                n = int(name[5:])
                ty = routine.params[n] if routine.params else None
                v = V(ty, op=('param', n), solid=False)
                if sym.captured:
                    if ty is None:
                        self.err('%s is used inside a branch, so its type must be known: copy it first, '
                                 'x = %s as <type>' % (name, name), sym.pos)
                    self.store_local(sym, v)
                else:
                    routine.frame[sym] = v
            self.whole_body(body)
        finally:
            self.frames.append(routine.frame)
            self.scope, self.routine = outer

    # -- statements

    def whole_body(self, stmts):
        """The body of a routine, with the flag that remembers an early return."""
        if analysis.returns_early(stmts):
            self.routine.flags['return'] = self.flag('return')
        self.body(stmts)

    def body(self, stmts):
        for s in stmts:
            self.pos = s.pos
            try:
                getattr(self, 'do_' + type(s).__name__.lower())(s)
            except UltError as e:
                self.report(e)
                t = getattr(s, 'target', None)
                if isinstance(t, syntax.Name) and getattr(t, 'sym', None):
                    self.routine.frame[t.sym] = V('error')

    def do_pass(self, s):
        pass

    def do_block(self, s):
        self.body(s.body)

    def do_do(self, s):
        before = len(self.scope.block.ops)
        v = self.lower(s.x)
        if v.ty == 'name':
            self.unknown_name(v.word)
        new = self.scope.block.ops[before:]
        last = v.op if v.op is not None and not isinstance(v.op, tuple) else v.i32
        if any(op.kind in (EFFECT, SET) for op in new):
            return
        if last is not None and last.kind == READ and isinstance(s.x, syntax.Call):
            last.keep = True
        elif isinstance(s.x, syntax.Call) and isinstance(s.x.fn, syntax.Name) and s.x.fn.id in self.funcs:
            return
        else:
            self.warn('this line has no effect')

    def do_assign(self, s):
        if s.type is not None and not isinstance(s.target, syntax.Name):
            self.err('a type can only be given to a plain name')
        if isinstance(s.target, syntax.Name):
            return self.assign_name(s)
        if s.op:
            old = self.lower(s.target)
            self.pos = s.pos
            self.assign(s.target, lambda want: self.arith(s.op, old, self.lower(s.value), want))
        else:
            self.assign(s.target, lambda want: self.loose(s.value, want))

    def assign_name(self, s):
        name, sym = s.target.id, s.target.sym if not self.is_global(s.target.id) else None
        if sym is None and name not in self.states:
            if self.is_global(name):
                self.err('%r cannot be assigned: it is declared as something else' % name)
            self.unknown_name(name)
        if name in self.states and sym is None:
            state = self.states[name]
            seen = state.was_read
            want = state.form
            if s.op:
                old = self.read_state(state)
                state.was_read = seen               # n += 1 is not a use of n
                v = self.arith(s.op, old, self.lower(s.value, None), want)
            else:
                v = self.loose(s.value, want)
            self.pos = s.pos
            if s.type is not None:
                self.err('%r already has a type' % name)
            return self.write_state(state, self.convert(v, state.ty, repr(name)))
        held = self.routine.frame.get(sym)
        want = held.form if isinstance(held, State) else self.form_of(sym) if sym.captured else None
        if s.op:
            v = self.arith(s.op, self.read_local(sym), self.lower(s.value), want)
        else:
            v = self.lower(s.value, want)
        self.pos = s.pos
        self.check_value(v)
        if s.type is not None:
            v = self.convert(v, self.type(s.type), repr(name))
        self.store_local(sym, v, s.type is not None)

    def store_local(self, sym, v, typed=False):
        frame = self.routine.frame
        held = frame.get(sym)
        if isinstance(held, State):
            if held.starts and v.ty == FLOAT and self.distance(v, INT) is None:
                raise Fraction(held.starts)
            return self.write_state(held, self.convert(v, held.ty, repr(sym.name)))
        if sym.writes <= 1 and v.fixed or not sym.captured:
            frame[sym] = v
            return
        ty = v.ty
        if v.target == '':
            self.err('the type of %r is unknown; write it: %s: <type> = null' % (sym.name, sym.name))
        if ty == INT and not typed:
            ty = FLOAT if sym.pos in self.fractions else INT
        state = frame[sym] = self.new_state(sym.name, ty, pos=sym.pos)
        state.starts = sym.pos if ty == INT and not typed else None
        self.write_state(state, self.convert(v, ty, repr(sym.name)))

    def form_of(self, sym):
        return 'raw' if (sym.name, sym.pos) in self.plain else 'box'

    def read_local(self, sym):
        held = self.routine.frame.get(sym)
        if held is None:
            self.err('%r has no value here yet' % sym.name)
        return self.read_state(held) if isinstance(held, State) else held

    def assign(self, target, value):
        """Store value(want) into a member or an element. Reads and rebuilds a vector for v.x = ..."""
        if isinstance(target, syntax.Name):
            sym = getattr(target, 'sym', None)
            if sym:
                return self.store_local(sym, value(None))
            if target.id in self.states:
                s = self.states[target.id]
                return self.write_state(s, self.convert(value(None), s.ty, repr(target.id)))
            self.err('%r cannot be assigned' % target.id)
        if isinstance(target, syntax.Index):
            arr = self.lower(target.obj)
            index = self.convert(self.lower(target.index), INT, 'an index')
            self.check_value(arr)
            if not arr.ty.endswith('[]') and arr.ty != 'System.Array':
                self.err('%s has no elements to assign' % display(arr.ty))
            item = arr.ty[:-2] if arr.ty.endswith('[]') else ANY
            v = self.convert(value(None), item, 'an element') if item != ANY else value(None)
            self.pos = target.pos
            self.set_item(arr.op, self.arg(index, INT), self.arg(v, ANY), arr.ty, EFFECT, Effect(world=True))
            return
        if not isinstance(target, syntax.Member):
            self.err('this cannot be assigned', target.pos)
        if target.name in AXES and not (isinstance(target.obj, syntax.Name) and target.obj.id in self.targets):
            x = value(None)                     # first: it may change the vector
            value = lambda want: x
            base = self.lower(target.obj)
            if base.ty in VECTORS:
                self.pos = target.pos
                if x.ty not in NUMBERS:
                    self.err('.%s takes a number, got %s' % (target.name, display(x.ty)))
                new = self.with_component(base, target.name, x)
                return self.assign(target.obj, lambda want: new)
        owner = self.static_type(target.obj)
        if owner:
            v = value('raw')
            self.pos = target.pos
            return self.set_static(owner, target.name, v)
        base = self.lower(target.obj)
        self.pos = target.pos
        self.check_value(base)
        v = value('raw')
        self.pos = target.pos
        self.set_member(base, target.name, v)

    # -- branches

    def do_if(self, s):
        self.pos = s.pos
        if not (self.smart and self.switch(s.arms, s.other)):
            self.if_arms(s.arms, s.other)

    def if_arms(self, arms, other):
        test, body = arms[0]
        cond = self.condition(test, 'if')
        rest = (lambda: self.if_arms(arms[1:], other)) if len(arms) > 1 else (lambda: self.body(other)) if other else None
        self.branch(cond, lambda: self.body(body), rest, test)

    def switch(self, arms, other):
        """x == 1, x == 2, x > 5, ...: at most one can hold, so all are tested in one list, and none of
        them needs the branch "not the ones before"."""
        subject, seen = None, []
        for test, _ in arms:
            if not isinstance(test, syntax.Binary) or test.op not in ('==', '<', '<=', '>', '>=') or not self.harmless(test.a) or subject not in (None, repr(test.a)):
                return False
            subject = repr(test.a)
            c = self.literal(test.b)
            if c is None or c.ty not in NUMBERS and (c.ty != STRING or test.op != '=='):
                return False
            if c.ty == STRING:
                span = c.const, c.const, True
            else:
                n, wide = builtins.f32(c.const), 1e-3 * max(1.0, abs(c.const))         # == on floats is not exact
                span = {'==': (n - wide, n + wide, True), '<': (-math.inf, n, False), '<=': (-math.inf, n, True),
                        '>': (n, math.inf, False), '>=': (n, math.inf, True)}[test.op]
            for low, high, closed in seen:
                if type(low) is not type(span[0]) or not (high < span[0] or span[1] < low or not (closed and span[2]) and
                                                         (high == span[0] or span[1] == low)):
                    return False
            seen.append(span)
        if len(arms) < 2:
            return False
        conds = [self.condition(test, 'if') for test, _ in arms]
        if any(c.known for c in conds):
            return False
        cases = [(c, lambda body=body: self.body(body), self.learn(test, True)) for c, (test, body) in zip(conds, arms)]
        if other:
            cases.append((self.negation(self.logic('||', conds)), lambda: self.body(other), {}))
        self.open_cases('case', cases)
        return True

    def condition(self, node, what):
        v = self.lower(node)
        self.pos = node.pos
        self.want_bool(v, what)
        return v

    def branch(self, cond, then, other=None, test=None):
        if cond.known:
            chosen = then if cond.const else other
            if chosen:
                chosen()
            return
        yes, no = (self.learn(test, True), self.learn(test, False)) if test is not None and self.smart else ({}, {})
        cases = [(cond, then, yes)]
        if other:
            cases.append((None, other, no))
        self.open_cases('if', cases)

    def open_cases(self, stem, cases):
        """(condition, body, what is known when it holds) of branches of which at most one runs. No
        condition: when the first one does not hold. What is known before them is still so in each."""
        known = {k: v for k, v in self.scope.stored.items() if v.fixed} if self.smart else {}
        for cond, body, facts in cases:
            if cond is None:
                self.open_branch(stem + 'else', self.negation(cases[0][0]), body, {**known, **facts})
            else:
                self.open_branch(stem, cond, body, {**known, **facts})

    def open_branch(self, stem, cond, body, known):
        """Run body() as a separate event when cond holds. The branch switches itself off again
        first, so it can run every time, re-enter itself, and never fires on a pool respawn."""
        block, pos = self.new_latch(stem), self.pos
        block.branch, block.chance = True, 0.5
        self.fill(block, body, known=known)
        self.pos = pos
        self.open_block(block, cond)

    def learn(self, test, holds):
        """Values of variables that follow from a condition: target -> V."""
        if isinstance(test, syntax.Unary) and test.op == '!':
            return self.learn(test.x, not holds)
        if isinstance(test, syntax.Logic) and (test.op == '&&') == holds:
            out = {}
            for x in test.items:
                out.update(self.learn(x, holds))
            return out if self.harmless(test) else {}
        if isinstance(test, syntax.Name):
            s = self.state_of(test)
            return {s.target: const(BOOL, holds)} if s and s.ty == BOOL else {}
        if isinstance(test, syntax.Binary) and test.op == ('==' if holds else '!=') and isinstance(test.a, syntax.Name):
            s = self.state_of(test.a)
            if s and (s.steady or s.ty in (INT, STRING)):
                c = self.literal(test.b)
                if c and (c.ty == s.ty == STRING or c.ty in NUMBERS and s.ty != STRING and c.whole and abs(c.const) <= EXACT):
                    return {s.target: const(s.ty, c.const)}
        return {}

    def state_of(self, name):
        """The storage behind a name, when its value has just been read."""
        sym = getattr(name, 'sym', None)
        if sym is None and self.macro_args and name.id in self.macro_args:
            return None
        s = self.routine.frame.get(sym) if sym else self.states.get(name.id)
        return s if isinstance(s, State) and s.target in self.scope.stored else None

    def new_latch(self, stem):
        """A list that runs when its object is switched on."""
        return CallList(self.new_target(self.free(self.unique(stem)), LIFECYCLE, active=False, hidden=True), LIFECYCLE, '_EnableEvent')

    def fill(self, block, body, reset=True, known=()):
        block.optional = True
        self.blocks.append(block)
        outer, self.scope = self.scope, Scope(block, known)
        try:
            if reset:
                self.emit(block.target, 'SetActive', [{'t': 1, 'i': 0}], EFFECT, effect=Effect())
                block.preamble = 1
            body()
        finally:
            self.scope = outer

    def open_block(self, block, cond):
        op = self.emit(block.target, 'SetActive', [self.arg(cond, BOOL)], EFFECT, effect=block.effect)
        op.block = block

    def do_when(self, s):
        cond = self.condition(s.test, 'when')
        on = self.new_latch('when')
        on.chance = 0.1
        self.fill(on, lambda: self.body(s.body), reset=False)
        if s.other:
            off = CallList(on.target, LIFECYCLE, '_DisableEvent')
            self.fill(off, lambda: self.body(s.other), reset=False)
            on.effect.add(off.effect)
            on.optional = off.optional = False
        self.pos = s.pos
        self.open_block(on, cond)

    def do_guard(self, s):
        """The rest of a list after a statement that may have left it."""
        flags = [self.read_state(self.routine.flags[k]) for k in sorted(s.kinds)]
        self.branch(self.negation(self.logic('||', flags)), lambda: self.body(s.body))

    def leave(self, kind):
        flag = self.routine.flags.get(kind)
        if flag is not None:
            self.write_state(flag, const(BOOL, True))

    def do_break(self, s):
        self.leave('break')

    def do_continue(self, s):
        self.leave('continue')

    def do_return(self, s):
        r = self.routine
        if s.value is not None:
            if r.returns is None:
                self.err('an event cannot return a value')
            v = self.lower(s.value)
            self.pos = s.pos
            self.check_value(v)
            if r.returns is not VOID and r.returns != '?':
                v = self.convert(v, r.returns, 'the result')
            elif r.returns == '?':
                r.returns = v.ty
            if r.direct:
                r.result = v
            else:
                if r.result is None:
                    r.result = self.new_state('result', v.ty)
                self.write_state(r.result, v)
        elif r.returns not in (None, '?', VOID):
            self.err('this function must return a %s' % display(r.returns))
        self.leave('return')

    # -- loops

    def flag(self, kind):
        state = self.new_state(kind, BOOL)
        self.write_state(state, const(BOOL, False))
        return state

    def do_while(self, s):
        self.loop(lambda: self.condition(s.test, 'while'), s.body)

    def do_repeat(self, s):
        count = self.lower(s.count)
        self.pos = s.pos
        self.check_value(count)
        if count.ty not in NUMBERS:
            self.err('repeat needs a number of times, got %s' % display(count.ty))
        if s.sym.writes:
            self.err('%r counts the turns and cannot be assigned; copy it to another name, or use while' % s.name)
        frame = self.routine.frame
        if count.known:
            if count.const <= 0:
                return self.warn('this loop never runs')
            times = int(-(-count.const // 1))
            if self.may_copy(times * max(1, analysis.size(s.body)), UNROLL_SIZE) and not analysis.exits(s.body):
                for i in range(times):
                    frame[s.sym] = const(INT, i)
                    self.body(s.body)
                return
            if times > MANY_TURNS:
                self.warn('%d turns run in one go, and the game stands still until they are done' % times)
        else:
            times = None
            total = self.new_state(s.name + '_count', count.ty)
            self.write_state(total, count)
        i = frame[s.sym] = self.new_state(s.name, INT)
        self.write_state(i, const(INT, 0))
        step = lambda: self.write_state(i, self.arith('+', self.read_state(i), const(INT, 1), 'box'))
        if times and not {'break', 'return'} & analysis.exits(s.body):
            return self.counted_loop(times, s.body, step)
        self.loop(lambda: self.compare('<', self.read_state(i), count if count.known else self.read_state(total)), s.body, step, times)

    def may_copy(self, size, limits):
        if self.level < 3:
            return size <= limits[0] and self.level > 0
        self.copied += size if size > limits[0] else 0
        return size <= limits[0] or size <= limits[1] and self.copied <= COPIES

    def turn(self, body, step=None):
        flags = self.routine.flags
        if 'continue' in analysis.exits(body):
            flags['continue'] = self.flag('continue')
        self.body(body)
        if step:
            step()

    def counted_loop(self, times, body, step):
        """The number of turns is known and nothing leaves early, so nothing has to be compared:
        the turn is opened that many times, through groups when there are many."""
        flags, pos = dict(self.routine.flags), self.pos
        levels = [self.new_latch('loop')]
        self.fill(levels[0], lambda: self.turn(body, step))
        self.routine.flags, self.pos = flags, pos
        while GROUP ** len(levels) < times:
            inner = levels[-1]
            levels.append(self.new_latch('loops'))
            self.fill(levels[-1], lambda: self.open_many(inner, GROUP))
        for n in range(len(levels) - 1, -1, -1):
            self.open_many(levels[n], times // GROUP ** n)
            times %= GROUP ** n

    def open_many(self, block, times):
        for _ in range(times):
            self.open_block(block, const(BOOL, True))

    def loop(self, test, body, step=None, limit=None):
        """A turn ends by finding out whether there is another one. A short loop then opens itself again.
        A long one leaves the answer in a flag for the lists that run it, or the turns would pile up on the stack."""
        r, flags = self.routine, dict(self.routine.flags)
        leaves = analysis.exits(body)
        if 'break' in leaves:
            r.flags['break'] = self.flag('break')
        stops = [r.flags[k] for k in ('break', 'return') if k in leaves and r.flags.get(k)]

        def go_on():
            cond = test()
            return self.logic('&&', [self.negation(self.read_state(f)) for f in stops] + [cond]) if stops else cond

        first = go_on()
        if first.known and not first.const:
            return
        nested = limit is not None and limit <= NESTED_TURNS
        start = turn = self.new_latch('loop')
        more = None if nested else self.new_state('more', BOOL)

        def run():
            self.turn(body, step)
            again = go_on()
            if again.known and again.const:
                self.err('this loop never ends')
            if nested:
                self.open_block(turn, again)
            else:
                self.write_state(more, again)

        pos = self.pos
        self.fill(turn, run)
        if not nested:
            def group(times, then):
                self.open_block(turn, const(BOOL, True))
                for _ in range(times - 1):
                    self.open_block(turn, self.read_state(more))
                self.open_block(then, self.read_state(more))

            start, rest = self.new_latch('loops'), self.new_latch('loops')
            self.fill(rest, lambda: group(GROUP, rest))
            self.fill(start, lambda: group(4, rest))
            rest.optional = False
        turn.optional = start.optional = False
        self.pos = pos
        self.open_block(start, first)
        r.flags = flags

    def do_after(self, s):
        delay = self.lower(s.delay)
        self.pos = s.pos
        self.check_value(delay)
        if delay.ty not in NUMBERS or delay.known and delay.const < 0:
            self.err('after needs a number of seconds')
        name = self.new_target(self.free(self.unique('after')), DELAYED, delay=delay.const if delay.known else 0.0, hidden=True)
        block = CallList(name, DELAYED, '_Event')
        block.chance = 0.1
        self.blocks.append(block)
        r = self.routine
        later = Routine(r.frame, r.reentrant, r.params)
        outer = self.scope, self.routine
        self.scope, self.routine = Scope(block), later
        try:
            self.whole_body(s.body)
        finally:
            self.scope, self.routine = outer
        self.scope.block.effect.reads |= block.effect.reads
        if not delay.known:
            self.emit(name, 'set_Delay', [self.arg(delay, FLOAT)], EFFECT, effect=Effect())
        started = Effect()
        started.reads |= block.effect.reads
        self.emit(name, 'Invoke', [], EFFECT, effect=started)

    # -- functions

    def call_func(self, d, args):
        name = d.name
        if name in self.active_funcs:
            self.err('%s calls itself; functions cannot be recursive' % name)
        values = []
        if len(args) > len(d.params):
            self.err('%s() takes %d argument(s), got %d' % (name, len(d.params), len(args)))
        for i, (param, ty, default) in enumerate(d.params):
            if i < len(args):
                v = self.loose(args[i])
                if ty == AUTO:
                    self.check_value(v)
                    if v.target == '':
                        self.err('%s() cannot tell the type of %r from null; write its type in the declaration' % (name, param))
                else:
                    v = self.convert(v, ty, 'parameter %r of %s()' % (param, name))
            elif default is not None:
                v = default
            else:
                self.err('%s() needs a value for %r' % (name, param))
            values.append(v)
        if any(ty == AUTO for _, ty, _ in d.params):
            d, values = self.version_for(d, values)
        self.pos = pos = d.pos if not args else self.pos
        if self.calls_to.get(name, 0) <= 1 or self.may_copy(d.weight, INLINE_SIZE):
            out = self.expand_func(d, values)
        else:
            out = self.run_func(d, values)
        self.pos = pos
        return out

    def version_for(self, d, values):
        """A function with `auto` parameters is compiled once for every set of types it is called with."""
        types = tuple((FLOAT if v.ty in NUMBERS else v.ty) if ty == AUTO else ty for v, (_, ty, _) in zip(values, d.params))
        if types not in d.versions:
            name = d.name if not d.versions else '%s_%d' % (d.name, len(d.versions) + 1)
            made = d.versions[types] = syntax.Func(d.pos, name, [(p[0], ty, None) for p, ty in zip(d.params, types)], d.type, d.body)
            made.base, made.weight = d.name, d.weight
        return d.versions[types], [self.convert(v, ty, 'parameter %r' % p[0]) for v, ty, p in zip(values, types, d.params)]

    def prepare_func(self, d, routine):
        returns = [n for n in analysis.walk(d.body) if isinstance(n, syntax.Return)]
        gives = any(n.value is not None for n in returns)
        if d.type and d.type != VOID and not analysis.always_exits(d.body):
            self.err('%s() does not return a value on every path' % d.name, d.pos)
        if gives and not analysis.always_exits(d.body):
            self.err('%s() returns a value on some paths only' % d.name, d.pos)
        routine.returns = d.type or ('?' if gives else VOID)
        body = self.prepare(d.body)
        routine.direct = len(returns) == 1 and bool(body) and isinstance(body[-1], syntax.Return)
        syms, _ = analysis.resolve(body, [(p, d.pos) for p, _, _ in d.params], self.is_global)
        return body, syms

    def expand_func(self, d, values):
        """Copy the function into the current list."""
        outer = self.routine
        r = self.routine = Routine({}, outer.reentrant if outer else False)
        self.active_funcs.append(d.base)
        try:
            body, syms = self.prepare_func(d, r)
            for sym, v in zip(syms, values):
                self.store_local(sym, v)
            self.whole_body(body)
            return self.func_result(r)
        finally:
            self.active_funcs.pop()
            self.frames.append(r.frame)
            self.routine = outer

    def func_result(self, r):
        if r.result is None:
            return V(VOID)
        return self.read_state(r.result) if isinstance(r.result, State) else r.result

    def run_func(self, d, values):
        """Compile the function once as its own event and call that."""
        if d.name not in self.compiled_funcs:
            target = self.new_target(self.free('func_' + d.name), HOLDER, hidden=True)
            block = CallList(target, HOLDER, '_Event')
            self.blocks.append(block)
            outer = self.scope, self.routine
            self.scope, self.routine = Scope(block), Routine({}, True)
            self.active_funcs.append(d.base)
            r = self.routine
            try:
                body, syms = self.prepare_func(d, r)
                r.direct = False
                params = []
                for sym, (name, ty, _) in zip(syms, d.params):
                    sym.captured = True
                    r.frame[sym] = self.new_state(name, ty, pos=sym.pos)
                    params.append(r.frame[sym])
                self.whole_body(body)
            finally:
                self.frames.append(r.frame)
                self.active_funcs.pop()
                self.scope, self.routine = outer
            self.compiled_funcs[d.name] = target, block, params, r.result
        target, block, params, result = self.compiled_funcs[d.name]
        for state, v in zip(params, values):
            self.write_state(state, v)
        self.emit(target, 'Invoke', [], EFFECT, effect=block.effect)
        return self.read_state(result) if result else V(VOID)

    def expand_macro(self, d, args):
        if len(args) != len(d.params):
            self.err('%s() takes %d argument(s), got %d' % (d.name, len(d.params), len(args)))
        if d.name in self.active_funcs:
            self.err('%s expands into itself; def cannot be recursive' % d.name)
        values = dict(zip(d.params, [self.loose(a) for a in args]))
        outer, self.macro_args, pos, site = self.macro_args, values, self.pos, self.site
        self.site = site or pos
        self.active_funcs.append(d.name)
        try:
            return self.lower(analysis.short_circuit(d.value, self.harmless))
        finally:
            self.active_funcs.pop()
            self.macro_args, self.pos, self.site = outer, pos, site

    # -- expressions

    def lower(self, x, want=None):
        """Compile an expression. `want` hints which form of a number is needed: 'raw' or 'box'."""
        pos, self.pos = self.pos, x.pos or self.pos
        v = getattr(self, 'x_' + type(x).__name__.lower())(x, want)
        if v.ty == 'error':
            raise Silent('')
        self.pos = pos
        return v

    def loose(self, x, want=None):
        """Like lower(), but an unknown name survives: it may be an enum member of the type it is passed to."""
        if isinstance(x, syntax.Name) and self.find_name(x.id, getattr(x, 'sym', None)) is None:
            clr = self.static_type(x)
            v = V(TYPE if clr else 'name')
            v.word, v.clr = x.id, clr
            return v
        if isinstance(x, syntax.Member):
            clr = self.static_type(x)
            if clr:
                v = V(TYPE)
                v.clr = clr
                return v
        return self.lower(x, want)

    def find_name(self, name, sym):
        if sym:
            return self.read_local(sym)
        if self.macro_args and name in self.macro_args:
            return self.macro_args[name]
        if name in self.consts:
            return self.consts[name]
        if name in self.states:
            return self.read_state(self.states[name])
        if name in self.targets:
            return self.target(name)
        if name in builtins.CONSTS:
            return const(*builtins.CONSTS[name])
        if name in builtins.PROPERTIES:
            return self.get_static(*builtins.PROPERTIES[name])
        if name in builtins.ENUM_SHORTCUTS:
            ty = builtins.ENUM_SHORTCUTS[name]
            v = const(ty, self.api.enum(ty)[name])
            v.word = name
            return v
        return None

    def target(self, name):
        component = self.targets[name]['component']
        return V(component or GAMEOBJECT, target=name)

    def x_name(self, x, want):
        v = self.find_name(x.id, getattr(x, 'sym', None))
        if v is None:
            if x.id in self.funcs or x.id in self.macros or x.id in builtins.FUNCS or x.id in builtins.SPECIAL:
                self.err('%s is a function; call it with ( )' % x.id)
            if self.static_type(x):
                self.err('%s is a type; write typeof %s, or use one of its members' % (x.id, x.id))
            self.unknown_name(x.id)
        return v

    def x_num(self, x, want):
        return number(x.value)

    def x_str(self, x, want):
        return const(STRING, x.value)

    def x_bool(self, x, want):
        return const(BOOL, x.value)

    def x_null(self, x, want):
        return V(UOBJECT, target='')

    def x_fstr(self, x, want):
        return self.format(const(STRING, x.text), [self.lower(v) for v in x.values])

    def x_typeof(self, x, want):
        v = V(TYPE)
        v.clr = self.type(x.type)
        return v

    def x_vector(self, x, want):
        return self.vector([self.lower(i) for i in x.items])

    def x_unary(self, x, want):
        if x.op == '-':
            return self.negate(self.lower(x.x), want)
        return self.negation(self.lower(x.x))

    def x_binary(self, x, want):
        if x.op in ('==', '!=', '<', '>', '<=', '>='):
            a, b = self.loose(x.a, 'raw'), self.loose(x.b, 'raw')
            for v, other in ((a, b), (b, a)):
                if v.word is not None and other.ty and self.api.enum(other.ty):
                    self.name_to_enum(v, other.ty)
            self.pos = x.pos
            return self.compare(x.op, a, b)
        side = {'%': 'raw', '+': 'box', '-': 'box'}.get(x.op)
        known = isinstance(x.b, syntax.Num) or isinstance(x.a, syntax.Num)
        a = self.lower(x.a, want if known else side)
        b = self.lower(x.b, want if known else 'raw' if x.op == '/' else side)
        self.pos = x.pos
        return self.arith(x.op, a, b, want)

    def x_logic(self, x, want):
        return self.logic(x.op, [self.lower(i) for i in x.items])

    def x_cond(self, x, want):
        cond = self.condition(x.test, 'a conditional expression')
        if cond.known:
            return self.lower(x.a if cond.const else x.b, want)
        fixed = self.pick_constant(cond, x, want)
        if fixed is not None:
            return fixed
        out, whole = [], []

        def choose(node):
            v = self.lower(node, 'box')
            self.check_value(v)
            whole.append(v.ty if v.whole else None)
            if not out:
                if v.target == '':
                    self.err('put the value first and null second: x if condition else null')
                out.append(self.new_state('pick', FLOAT if v.ty == INT else v.ty))
            self.write_state(out[0], self.convert(v, out[0].ty, 'the other half of the expression'))

        if isinstance(x.b, (syntax.Num, syntax.Str, syntax.Bool)):
            choose(x.b)
            self.branch(cond, lambda: choose(x.a))
        else:
            self.branch(cond, lambda: choose(x.a), lambda: choose(x.b))
        v = self.read_state(out[0])
        return self.keep_whole(v, whole)

    def keep_whole(self, v, halves):
        if v.ty == FLOAT and None not in halves:
            if v.known:
                return const(INT, int(v.const)) if INT in halves else v
            v = V(INT if INT in halves else FLOAT, op=v.op, box=v.box)
            v.integral = True
        return v

    def pick_constant(self, cond, x, want):
        """a if c else b for two known numbers or vectors: b + (a - b) * (1 or 0)."""
        nodes = [n for n in analysis.walk([x.a, x.b])]
        if any(isinstance(n, (syntax.Call, syntax.Member, syntax.Index, syntax.Cond)) for n in nodes):
            return None
        for n in nodes:
            if isinstance(n, syntax.Name) and not (n.id in self.consts or n.id in builtins.CONSTS) or getattr(n, 'sym', None):
                return None
        a, b = self.lower(x.a), self.lower(x.b)
        if a.ty == b.ty == BOOL and self.smart:
            return const(BOOL, a.const) if a.const == b.const else cond if a.const else self.negation(cond)
        if not self.can_blend(a, b):
            return None
        t = V(FLOAT, op=self.static('System.Convert', 'ToSingle', [self.arg(cond, BOOL)]))
        if a.ty != FLOAT:
            return V(a.ty, op=self.static(V3 if a.ty == VEC3 else V2, 'LerpUnclamped', [self.arg(b), self.arg(a), self.raw_arg(t)]))
        if want == 'box':
            out = V(FLOAT, box=self.static(V3, 'LerpUnclamped', [self.box_arg(b), self.box_arg(a), self.raw_arg(t)]))
        else:
            out = self.raw('LerpUnclamped', b, a, t)
        return self.keep_whole(out, [v.ty if v.whole else None for v in (a, b)])

    def x_cast(self, x, want):
        ty = self.type(x.type)
        v = self.lower(x.x)
        if v.ty == 'name':
            self.unknown_name(v.word)
        if v.ty == ty:
            return v
        if v.ty in NUMBERS and ty == VEC3 and v.box is not None:
            return V(VEC3, op=v.box)
        if v.ty in NUMBERS and ty in NUMBERS:
            self.err('"as" does not convert numbers; use %s(x)' % ty)
        if v.ty not in (None, VOID, ANY) and (v.ty in VALUE_TYPES or v.ty == STRING or ty in VALUE_TYPES or ty == STRING):
            if ty not in (ANY,):
                self.err('a %s cannot be read as %s' % (display(v.ty), display(ty)))
        if v.known:
            self.err('a %s cannot be read as %s' % (display(v.ty), display(ty)))
        if ty == INT:
            return V(INT, i32=v.op, solid=v.solid)
        return V(ty, target=v.target, op=v.op, solid=v.solid and ty not in VALUE_TYPES)

    def x_index(self, x, want):
        v = self.lower(x.obj)
        self.check_value(v)
        index = self.lower(x.index)
        self.pos = x.pos
        if v.ty in VECTORS and index.known and index.const in (0, 1, 2):
            return self.component(v, 'xyz'[int(index.const)])
        index = self.convert(index, INT, 'an index')
        if v.ty.endswith('[]') or v.ty == 'System.Array':
            item = v.ty[:-2] if v.ty.endswith('[]') else ANY
            o = Overload('System.Array', 'GetValue', False, 'System.Object|System.Int32')
            return self.typed(self.reflect(v, o, [self.arg(index, INT)], READ, None), item)
        items = [o for o in self.api.overloads(v.ty, 'get_Item') if o.params == [INT]]
        if items:
            return self.typed(self.reflect(v, items[0], [self.arg(index, INT)], READ, None), items[0].ret)
        self.err('%s has no elements' % display(v.ty))

    def x_member(self, x, want):
        owner = self.static_type(x.obj)
        if owner:
            return self.get_static(owner, x.name)
        v = self.lower(x.obj)
        self.pos = x.pos
        self.check_value(v)
        return self.get_member(v, x.name)

    def x_call(self, x, want):
        if isinstance(x.fn, syntax.Name):
            return self.call_name(x.fn.id, x.args, want, x)
        owner = self.static_type(x.fn.obj)
        if owner:
            name = builtins.MATHF_NAMES.get(x.fn.name) if owner == MATHF and self.smart else None
            args = self.arguments(name, x.args, want)
            self.pos = x.pos
            if name and all(a.ty == FLOAT for a in args) and len(args) == len(builtins.FUNCS[name][0][2]):
                return self.builtin(name, args, x.pos, want)
            return self.call_static(owner, x.fn.name, args)
        base = self.lower(x.fn.obj)
        args = [self.loose(a, 'raw') for a in x.args]
        self.pos = x.pos
        self.check_value(base)
        return self.call_member(base, x.fn.name, args)

    # -- built-in functions

    def call_name(self, name, nodes, want, x):
        if name in self.funcs:
            return self.call_func(self.funcs[name], nodes)
        if name in self.macros:
            return self.expand_macro(self.macros[name], nodes)
        if name in builtins.SPECIAL:
            args = [self.loose(n) for n in nodes]
            self.pos = x.pos
            return getattr(self, 'f_' + name)(args)
        if name in builtins.PROPERTIES and not nodes:
            return self.get_static(*builtins.PROPERTIES[name])
        if name not in builtins.FUNCS:
            known = list(builtins.FUNCS) + list(builtins.SPECIAL) + list(self.funcs) + list(self.macros)
            near = difflib.get_close_matches(name, known, 1, 0.7)
            self.err('unknown function %s()%s' % (name, '; did you mean %s()?' % near[0] if near else ''))
        if name == 'euler' and len(nodes) == 1:
            nodes = self.vector_parts(nodes[0]) or nodes
        return self.builtin(name, self.arguments(name, nodes, want), x.pos, want)

    def arguments(self, name, nodes, want):
        """The arguments of a function; where its vector version is used, numbers may stay in vectors."""
        boxed = VECTOR_ARGS.get(name, 0) if want == 'box' and self.smart else 0
        return [self.loose(n, 'box' if i < boxed else 'raw') for i, n in enumerate(nodes)]

    def vector_parts(self, node):
        """The three components of a vector written out in place, so that it need not be built."""
        if isinstance(node, syntax.Vector) and len(node.items) == 3:
            return node.items
        if isinstance(node, syntax.Call) and isinstance(node.fn, syntax.Name) and node.fn.id == 'vec3' \
                and len(node.args) == 3 and not self.is_global('vec3'):
            return node.args
        return None

    def builtin(self, name, args, pos=None, want=None):
        self.pos = pos or self.pos
        for a in args:
            self.check_value(a)
        given = [FLOAT if a.ty == INT else a.ty for a in args]
        if given == [VEC2] and name in ('mag', 'normalize', 'sqrmag'):
            return self.vec2_length(name, args[0])
        options = builtins.FUNCS[name]
        for owner, method, params, ret in options:
            if params != given:
                continue
            if all(a.known for a in args):
                out = builtins.fold(name, params, ret, [a.const for a in args])
                if out is not None:
                    return const(ret, out)
                if name == 'euler':
                    return const(QUAT, args[0].const if len(args) == 1 else tuple(a.const for a in args))
            if name == 'clamp01':
                return self.clamp01(args[0])
            if self.smart and name in VECTOR_ARGS and ret == FLOAT:
                out = self.boxed_call(name, method, args, want)
                if out is not None:
                    return self.mark_whole(out, name, args)
            if name == 'euler' and len(args) == 1 and self.smart:
                spread = self.spread(args[0])
                if spread:
                    return self.builtin(name, spread, pos)
            kind = EFFECT if name == 'rand' else PURE
            effect = Effect() if name == 'rand' else None
            out = V(ret, op=self.static(owner, method, [self.arg(a, p) for a, p in zip(args, params)], kind, effect))
            return self.mark_whole(out, name, args) if ret == FLOAT else out
        shapes = ' or '.join('%s(%s)' % (name, ', '.join(o[2])) for o in options)
        self.err('%s() does not take (%s); expected %s' % (name, ', '.join(display(g) for g in given), shapes))

    @staticmethod
    def mark_whole(v, name, args):
        v.integral = name in ROUNDING or name in KEEPS_WHOLE and all(a.whole for a in args)
        v.steady = name in KEEPS_WHOLE and all(a.even for a in args)
        return v

    def boxed_call(self, name, method, args, want):
        """The vector version of a function of numbers, if that saves conversions."""
        inside = [a for a in args[:VECTOR_ARGS[name]] if not a.known]
        calls = 1
        if name == 'clamp':
            lo, hi = args[1:]
            if not (lo.known and hi.known and lo.const <= hi.const):
                return None
            calls = 2
        if name == 'moveto' and not (args[2].known and args[2].const >= 0):
            return None                 # Mathf steps away from the target when the step is negative
        plain = sum(a.op is None for a in inside) + 1 + (want == 'box')
        boxed = sum(a.box is None for a in inside) + calls + (want == 'raw')
        if boxed >= plain:
            return None
        if name == 'clamp':             # in this order, so that "not a number" passes as it does in Mathf
            low = self.static(V3, 'Max', [self.box_arg(lo), self.box_arg(args[0])])
            return V(FLOAT, box=self.static(V3, 'Min', [self.box_arg(hi), self.ref(low, VEC3)]))
        return V(FLOAT, box=self.static(V3, method, [
            self.box_arg(a) if i < VECTOR_ARGS[name] else self.raw_arg(a) for i, a in enumerate(args)]))

    def spread(self, v):
        """x, y and z of a vector made here, when passing them one by one takes fewer calls."""
        if not v.parts or v.parts[0] != 'xyz':
            return None
        items = v.parts[1]
        moving = [i for i in items if not i.known]
        whole = 2 * len(moving) - 1 - (items[1].box is not None)
        return items if sum(i.op is None for i in moving) <= whole else None

    def vec2_length(self, name, v):
        """Vector2 has no static Magnitude or Normalize; the distance from zero does exist."""
        if name == 'sqrmag':
            return self.builtin('dot', [v, v])
        length = self.builtin('dist', [v, const(VEC2, (0.0, 0.0))])
        if name == 'mag':
            return length
        return self.vector_op('/', v, self.builtin('max', [length, number(1e-5)]))

    def takes(self, name, args, *counts):
        if len(args) not in counts:
            self.err('%s() is written %s' % (name, builtins.SPECIAL[name]))
        for a in args:
            self.check_value(a)

    def f_vec2(self, args):
        self.takes('vec2', args, 1, 2)
        if len(args) == 1:
            if args[0].ty != VEC3:
                self.err('vec2(x) with one value takes a vec3')
            if args[0].known:
                return const(VEC2, args[0].const[:2])
            return V(VEC2, op=self.static(V2, 'op_Implicit', [self.arg(args[0])]))
        return self.vector(args)

    def f_vec3(self, args):
        self.takes('vec3', args, 1, 3)
        if len(args) == 1:
            if args[0].ty != VEC2:
                self.err('vec3(x) with one value takes a vec2')
            if args[0].known:
                return const(VEC3, tuple(args[0].const) + (0.0,))
            return V(VEC3, op=self.static(V2, 'op_Implicit', [self.arg(args[0])]))
        return self.vector(args)

    def f_color(self, args):
        self.takes('color', args, 3, 4)
        if not all(a.known and a.ty in NUMBERS for a in args):
            self.err('color() takes numbers known at compile time; blend two colors with lerp(a, b, t)')
        return const(COLOR, tuple(a.const for a in args) + (1.0,) * (4 - len(args)))

    def f_int(self, args):
        self.takes('int', args, 1)
        v = args[0]
        if v.ty == INT:
            return v
        if v.ty == FLOAT:
            if v.known:
                return const(INT, int(v.const // 1))
            return V(INT, i32=self.static('UnityEngine.Mathf', 'FloorToInt', [self.raw_arg(v)]))
        if v.ty in (BOOL, STRING):
            return V(INT, i32=self.static('System.Convert', 'ToInt32', [self.arg(v)]))
        self.err('int() takes a number, a bool or a text, got %s' % display(v.ty))

    def f_trunc(self, args):
        self.takes('trunc', args, 1)
        v = args[0]
        if v.ty not in NUMBERS:
            return self.f_int(args)             # a text or a bool
        if v.known:
            return const(INT, int(v.const))
        if v.whole:
            return v
        whole = self.builtin('floor', [self.builtin('abs', [v])])
        out = self.arith('*', self.builtin('sign', [v]), whole)
        return self.keep_whole(V(FLOAT, op=out.op, box=out.box), [INT, INT])

    def f_div(self, args):
        self.takes('div', args, 2)
        out = self.arith('/', *args)
        return self.f_trunc([out]) if args[0].whole and args[1].whole else out

    def f_rem(self, args):
        self.takes('rem', args, 2)
        a, b = args
        if a.ty not in NUMBERS or b.ty not in NUMBERS:
            self.err('rem() takes two numbers')
        if a.known and b.known and b.const:
            return const(INT if a.whole and b.whole else FLOAT, math.fmod(a.const, b.const))
        out = self.arith('-', a, self.arith('*', b, self.f_trunc([self.arith('/', a, b)])))
        return self.keep_whole(V(FLOAT, out.const, op=out.op, box=out.box), [INT if v.whole else None for v in (a, b)])

    def f_float(self, args):
        self.takes('float', args, 1)
        v = args[0]
        if v.ty in NUMBERS:
            return V(FLOAT, v.const, op=v.op, box=v.box, i32=v.i32)
        if v.ty in (BOOL, STRING):
            if v.known and v.ty == BOOL:
                return number(v.const)
            return V(FLOAT, op=self.static('System.Convert', 'ToSingle', [self.arg(v)]))
        self.err('float() takes a number, a bool or a text, got %s' % display(v.ty))

    def f_str(self, args):
        self.takes('str', args, 1)
        return self.join(const(STRING, ''), args[0])

    def f_concat(self, args):
        self.takes('concat', args, 2)
        return self.join(self.join(const(STRING, ''), args[0]), args[1])

    def f_fmt(self, args):
        if len(args) < 2:
            self.err('fmt() is written %s' % builtins.SPECIAL['fmt'])
        if args[0].ty != STRING:
            self.err('fmt() starts with the pattern text')
        return self.format(args[0], args[1:])

    def f_print(self, args):
        self.takes('print', args, 1)
        if args[0].ty in NUMBERS and args[0].known:
            args = [const(STRING, self.const_text(args[0]))]
        return self.call_static('UnityEngine.Debug', 'Log', args)

    def f_movetoangle(self, args):
        """Mathf.MoveTowardsAngle was stripped from the game."""
        self.takes('movetoangle', args, 3)
        cur, target, most = args
        diff = self.builtin('deltaangle', [cur, target])
        return self.arith('+', cur, self.builtin('clamp', [diff, self.negate(most, 'raw'), most]))

    def f_name_of(self, args):
        self.takes('name_of', args, 1)
        return self.get_member(args[0], 'name')

    def f_destroy(self, args):
        self.takes('destroy', args, 1, 2)
        return self.call_static(UOBJECT, 'Destroy', args)

    def f_instantiate(self, args):
        self.takes('instantiate', args, 1, 3, 4)
        return self.call_static(UOBJECT, 'Instantiate', args)

    # -- types, members and calls

    def static_type(self, node):
        """The type a dotted name refers to, unless something in scope has that name."""
        path = []
        while isinstance(node, syntax.Member):
            path.append(node.name)
            node = node.obj
        if not isinstance(node, syntax.Name) or getattr(node, 'sym', None):
            return None
        name = node.id
        if name in self.types and not path:
            return self.types[name]
        if (self.macro_args and name in self.macro_args or self.is_global(name) or name in builtins.CONSTS
                or name in builtins.PROPERTIES or name in builtins.ENUM_SHORTCUTS):
            return None
        name = '.'.join([name] + path[::-1])
        try:
            ty = self.api.find(name)
            if ty or path:
                self.check_blocked(ty or name)
            return ty
        except ValueError as e:
            self.err(str(e))

    def typed(self, op, ty, solid=True):
        if ty == INT:
            return V(INT, i32=op, solid=solid)
        return V(ty, op=op, solid=solid)

    def classify(self, owner, name, static, ret):
        """-> (kind, effect) of calling a method."""
        self.check_blocked(owner)
        clr = api_module.CLR.get(owner, owner)
        if static and clr in PURE_TYPES:
            return PURE, None
        if clr == 'UnityEngine.Debug':
            return EFFECT, Effect()
        if ret != VOID and name.startswith(READ_PREFIXES) and not name.startswith(WAKES_EVENTS):
            return READ, None
        quiet = clr.startswith(('UnityEngine.', 'TMPro.')) and not clr.startswith(('UnityEngine.UI.', 'UnityEngine.Events'))
        return EFFECT, Effect(world=True, events=not quiet or name.startswith(WAKES_EVENTS))

    def convert(self, v, ty, what):
        """Check a value against a type; only int -> float and whole constants -> int are implicit."""
        if v.word is not None and self.api.enum(ty):
            return self.name_to_enum(v, ty)
        self.check_value(v)
        if self.distance(v, ty) is not None:
            if ty == INT and v.ty == FLOAT:
                return const(INT, int(v.const)) if v.known else V(INT, op=v.op, box=v.box, i32=v.i32)
            if ty == FLOAT and v.ty == INT:
                return V(FLOAT, v.const, op=v.op, box=v.box, i32=v.i32)
            if v.target == '' or v.ty != ty and v.op is not None and ty not in VALUE_TYPES:
                return V(ty, target=v.target, op=v.op, solid=v.solid)
            return v
        hint = ''
        if ty == STRING:
            hint = '; use str(x) or f"{x}"'
        elif ty == INT and v.ty == FLOAT:
            hint = '; use int(x), which rounds down'
        self.err('%s takes a %s, got %s%s' % (what, display(ty), display(v.ty), hint))

    def name_to_enum(self, v, ty):
        members = self.api.enum(ty)
        if v.word not in members:
            near = difflib.get_close_matches(v.word, members, 1, 0.5)
            self.err('%s has no member %r%s' % (display(ty), v.word, '; did you mean %r?' % near[0] if near else
                                                ' - one of: ' + ', '.join(list(members)[:12])))
        v.ty, v.const, v.word = ty, members[v.word], None
        return v

    def distance(self, v, ty):
        """How far a value is from a parameter type; None when it does not fit."""
        if v.ty == 'name':
            members = self.api.enum(ty)
            return 0 if members and v.word in members else None
        if v.word is not None and self.api.enum(ty) and v.word in self.api.enum(ty):
            return 0
        if v.ty is None:
            return 6
        if v.ty == ty:
            return 0
        if v.target == '':
            return 1 if ty not in VALUE_TYPES and not self.api.enum(ty) else None
        if v.ty == FLOAT and ty == INT:
            return 1 if v.whole else None
        if v.ty == INT and ty == FLOAT:
            return 1
        if ty == ANY:
            return 9
        if v.ty in VALUE_TYPES or v.ty == STRING or ty in VALUE_TYPES or ty == STRING:
            return 8 if v.ty == ANY else None
        if v.known:
            return None
        bases = self.api.bases(v.ty)
        if ty in bases:
            return 1 + bases.index(ty)
        if v.op is not None and (v.ty == ANY or self.api.derives(ty, v.ty)):
            return 7                            # Component handed to a Rigidbody parameter: trust the source
        return None

    def pick(self, options, args, what):
        """Choose an overload the way C# does: the one whose parameters are closest."""
        best = None
        for o in options:
            if len(o.params) != len(args):
                continue
            costs = [self.distance(a, p) for a, p in zip(args, o.params)]
            if None in costs or any(a.known and not self.can_write(a, p) for a, p in zip(args, o.params)):
                continue
            if best is None or sum(costs) < best[0]:
                best = sum(costs), o
        if best:
            o = best[1]
            return o, [self.arg(self.convert(a, p, what) if a.ty is not None else a, p) if a.ty is not None else
                       self.ref(a.op, p) for a, p in zip(args, o.params)]
        for a in args:
            if a.ty == 'name':
                enums = [p for o in options for p in o.params if self.api.enum(p)]
                if enums:
                    self.name_to_enum(a, enums[0])
                self.unknown_name(a.word)
            self.check_value(a)
        same = [o for o in options if len(o.params) == len(args)] or options
        self.err('%s does not take (%s); it has %s' % (what, ', '.join(display(a.ty) for a in args),
                                                       ' or '.join(str(o) for o in same[:4])))

    def can_write(self, v, ty):
        return ty in (FLOAT, INT, BOOL, STRING, VEC2, VEC3, QUAT, COLOR, ANY) or bool(self.api.enum(ty))

    def refine(self, o, args):
        """GetComponent(Rigidbody) returns a Rigidbody, Instantiate(x) what x is."""
        if o.name.startswith(('GetComponent', 'AddComponent', 'FindObject')) and args and args[0].clr:
            return args[0].clr + ('[]' if o.ret.endswith('[]') else '')
        if o.name == 'Instantiate' and args[0].ty and args[0].ty != VOID:
            return args[0].ty
        return o.ret

    def call_static(self, owner, name, args):
        options = self.api.overloads(owner, name, static=True)
        if not options:
            if self.api.known(owner) and not self.api.unbindable(owner, name):
                if self.api.overloads(owner, name):
                    self.err('%s.%s() needs an object, not the type' % (display(owner), name))
                self.err('%s has no static method %s() in the shipped game%s' % (
                    display(owner), name, self.api.suggest(owner, name, static=True)))
            for a in args:
                self.check_value(a)
            kind, effect = self.classify(owner, name, True, None)
            return V(None, op=self.static(owner, name, [self.arg(a) for a in args], kind, effect), solid=False)
        o, encoded = self.pick(options, args, '%s.%s()' % (display(owner), name))
        if owner == TYPE and name == 'GetType':
            if not args[0].known:
                self.err('GetType() needs the type name written out')
            self.check_blocked(args[0].const.split(',')[0])
        kind, effect = self.classify(o.owner, name, True, o.ret)
        return self.typed(self.static(o.owner, name, encoded, kind, effect), self.refine(o, args))

    def get_static(self, owner, name):
        members = self.api.enum(owner)
        if members is not None:
            if name not in members:
                self.err('%s has no member %r - one of: %s' % (display(owner), name, ', '.join(list(members)[:16])))
            return const(owner, members[name])
        clr = api_module.CLR.get(owner, owner)
        if (clr, name) in builtins.TYPE_CONSTS:
            return const(*builtins.TYPE_CONSTS[clr, name])
        if self.api.overloads(owner, 'get_' + name, static=True):
            return self.call_static(owner, 'get_' + name, [])
        found = self.api.field(owner, name)
        if found:
            return self.get_field(None, found[0], name, found[1])
        if self.api.known(owner):
            self.err('%s has no static member %r%s' % (display(owner), name, self.api.suggest(owner, name, static=True)))
        return self.call_static(owner, 'get_' + name, [])

    def set_static(self, owner, name, v):
        if self.api.overloads(owner, 'set_' + name, static=True) or not self.api.known(owner):
            return self.call_static(owner, 'set_' + name, [v])
        found = self.api.field(owner, name)
        if not found:
            self.err('%s.%s cannot be assigned' % (display(owner), name))
        self.set_field(None, found[0], name, self.convert(v, found[1], '%s.%s' % (display(owner), name)))

    def sibling(self, v, component):
        """The GameObject or Transform of a declared target, as a target of its own."""
        path = self.targets[v.target]['path']
        for t in self.targets.values():
            if t['path'] == path and t['component'] == component:
                return self.target(t['name'])
        name = '%s.%s' % (v.target, 'transform' if component else 'gameObject')
        self.targets[name] = {'name': name, 'path': path, 'component': component}
        return self.target(name)

    def describe(self, v):
        return v.target or display(v.ty)

    def get_member(self, v, name):
        if v.ty in VECTORS:
            if name in AXES:
                return self.component(v, name)
            if name in ('magnitude', 'normalized', 'sqrMagnitude'):
                return self.builtin({'magnitude': 'mag', 'normalized': 'normalize', 'sqrMagnitude': 'sqrmag'}[name], [v])
        if v.target and name in ('gameObject', 'transform') and self.api.derives(v.ty, UOBJECT) | (not self.api.known(v.ty)):
            return self.sibling(v, TRANSFORM if name == 'transform' else '')
        options = [o for o in self.api.overloads(v.ty, 'get_' + name) if not o.params]
        if options:
            if name == 'name' and v.target is None:
                return V(STRING, op=self.static(UOBJECT, 'GetName', [self.arg(v, UOBJECT)], READ))
            return self.call(v, options[0], [])
        found = self.api.field(v.ty, name)
        if found:
            return self.get_field(v, found[0], name, found[1])
        if self.api.known(v.ty):
            hint = self.api.suggest(v.ty, name)
            if self.api.overloads(v.ty, name):
                hint = '; it is a method, call it with ( )'
            self.err('%s has no property %r%s' % (self.describe(v), name, hint))
        for ty in (BEHAVIOUR, TRANSFORM, 'UnityEngine.Rigidbody', 'UnityEngine.AudioSource', 'UnityEngine.Light',
                   'UnityEngine.ConfigurableJoint', 'TMPro.TextMeshPro'):
            o = [o for o in self.api.overloads(ty, 'get_' + name) if not o.params]
            if o:
                return self.call_unknown(v, 'get_' + name, [], o[0].ret)
        return self.call_unknown(v, 'get_' + name, [], None)

    def set_member(self, v, name, value):
        what = '%s.%s' % (self.describe(v), name)
        options = [o for o in self.api.overloads(v.ty, 'set_' + name) if len(o.params) == 1]
        if options:
            o = options[0]
            return self.call(v, o, [self.arg(self.convert(value, o.params[0], what), o.params[0])])
        found = self.api.field(v.ty, name)
        if found:
            return self.set_field(v, found[0], name, self.convert(value, found[1], what))
        if self.api.known(v.ty):
            if self.api.overloads(v.ty, 'get_' + name):
                self.err('%s is read-only' % what)
            hint = self.api.suggest(v.ty, name)
            if name == 'active' and v.ty == GAMEOBJECT:
                hint = '; use SetActive(x)'
            self.err('%s has no property %r%s' % (self.describe(v), name, hint))
        self.check_value(value)
        self.call_unknown(v, 'set_' + name, [value], VOID)

    def call_member(self, v, name, args):
        options = self.api.overloads(v.ty, name)
        if name == 'Invoke' and v.ty == GAMEOBJECT and v.target and ('holder', v.target) in self.events:
            path = self.targets[v.target]['path']
            holder = v.target + '.holder'
            self.targets.setdefault(holder, {'name': holder, 'path': path, 'component': HOLDER})
            return self.call_member(self.target(holder), name, args)
        if not options:
            hint = ''
            if v.ty != GAMEOBJECT and self.api.overloads(GAMEOBJECT, name):
                hint = '; it belongs to the GameObject: %s.gameObject.%s(...)' % (self.describe(v), name)
            elif self.api.known(v.ty) and self.api.unbindable(v.ty, name):
                hint = '; it exists, but UltEvents cannot call a generic method or one with ref parameters'
            elif name == 'Invoke' and v.target:
                hint = '; declare the UltEventHolder: use %s "%s" UltEventHolder' % (v.target, self.targets[v.target]['path'])
            if hint or self.api.known(v.ty):
                self.err('%s has no method %s()%s' % (self.describe(v), name, hint or self.api.suggest(v.ty, name)))
            options = self.api.overloads(BEHAVIOUR, name)
            if not options:
                for a in args:
                    self.check_value(a)
                return self.call_unknown(v, name, args, None)
        if name in SPREAD and args and args[0].ty == VEC3 and self.smart:
            parts = self.spread(args[0])
            if parts and any(o.params[:3] == [FLOAT] * 3 and len(o.params) == len(args) + 2 for o in options):
                args = list(parts) + args[1:]
        o, encoded = self.pick(options, args, '%s.%s()' % (self.describe(v), name))
        return self.call(v, o, encoded, self.refine(o, args))

    def call_unknown(self, v, name, args, ret):
        """A component the catalogue does not know: bind by the types of the arguments."""
        if v.target is None:
            self.err('%s is not part of the game, so %r can only be used on a "use" target' % (display(v.ty), name))
        kind, effect = self.classify(v.ty, name, False, ret)
        op = self.emit(v.target, name, [self.arg(a) for a in args], kind, effect=effect)
        return V(ret, op=op, solid=False) if ret != INT else V(INT, i32=op, solid=False)

    def call(self, v, o, encoded, ret=None):
        ret = ret or o.ret
        kind, effect = self.classify(v.ty if v.ty in api_module.MOD_TYPES else o.owner, o.name, False, o.ret)
        if v.target == '':
            self.err('null has no members')
        if v.target:
            op = self.emit(v.target, o.name, encoded, kind, effect=effect)
        else:
            op = self.reflect(v, o, encoded, kind, effect)
        return self.typed(op, ret, solid=v.ty not in api_module.MOD_TYPES)

    # -- calls on objects that are only known in the game: MethodInfo.Invoke through System.dll

    def type_ref(self, ty):
        return self.static(TYPE, 'GetType', [{'t': 2, 'str': self.aqn(ty)}, {'t': 1, 'i': 1}, {'t': 1, 'i': 1}])

    def method_info(self, owner, name, params, ret):
        if params:
            names = json.dumps([self.aqn(p) for p in params])
            types = self.static('Newtonsoft.Json.JsonConvert', 'DeserializeObject', [
                {'t': 2, 'str': names}, self.ref(self.type_ref('System.Type[]'), TYPE)])
        else:
            types = self.static('System.Array', 'CreateInstance', [self.ref(self.type_ref(TYPE), TYPE), {'t': 3, 'i': 0}])
        return self.static('System.ComponentModel.MemberDescriptor', 'FindMethod', [
            self.ref(self.type_ref(owner), TYPE), {'t': 2, 'str': name}, self.ref(types, 'System.Type[]'),
            self.ref(self.type_ref(ret), TYPE), {'t': 1, 'i': 0}])

    def set_item(self, array, index, value, ty, kind, effect=None):
        op = self.emit(None, self.aqn('System.Linq.Expressions.Interpreter.CallInstruction') + '.ArrayItemSetter1',
                       [self.ref(array, 'System.Array'), index, value], kind, effect=effect)
        op.key = array
        return op

    def argument_array(self, args):
        """An object[] with the arguments. Equal arrays are shared within a list."""
        scope = self.scope
        same = ('array',) + tuple(tuple((k, id(x) if k == 'op' else x) for k, x in sorted(a.items())) for a in args)
        if same not in scope.pure:
            made = self.emit(None, self.aqn('System.Array') + '.CreateInstance',
                             [self.ref(self.type_ref(ANY), TYPE), {'t': 3, 'i': len(args)}], FILL)
            for i, a in enumerate(args):
                self.set_item(made, {'t': 3, 'i': i}, a, None, FILL)
            scope.pure[same] = made
        return scope.pure[same]

    def reflect(self, v, o, encoded, kind, effect):
        info = self.method_info(o.owner, o.name, o.params, o.ret)
        return self.invoke_info(info, v, encoded, kind, effect)

    def invoke_info(self, info, v, encoded, kind, effect):
        obj = {'t': 13, 'target': None, 's': self.aqn(UOBJECT)} if v is None else self.arg(v, ANY)
        return self.static('System.SecurityUtils', 'MethodInfoInvoke', [
            self.ref(info, 'System.Reflection.MethodInfo'), obj, self.ref(self.argument_array(encoded), 'System.Object[]')],
            kind, effect)

    def field_info(self, owner, name):
        flags = self.static('System.Enum', 'Parse', [
            self.ref(self.type_ref('System.Reflection.BindingFlags'), TYPE), {'t': 2, 'str': '60'}])
        find = self.method_info(TYPE, 'GetField', [STRING, 'System.Reflection.BindingFlags'], 'System.Reflection.FieldInfo')
        on = V(TYPE, op=self.type_ref(owner))
        return V('System.Reflection.FieldInfo', op=self.invoke_info(
            find, on, [{'t': 2, 'str': name}, self.ref(flags, ANY)], PURE, None))

    def get_field(self, v, owner, name, ty):
        info = self.field_info(owner, name)
        getter = self.method_info('System.Reflection.FieldInfo', 'GetValue', [ANY], ANY)
        obj = {'t': 13, 'target': None, 's': self.aqn(UOBJECT)} if v is None else self.arg(v, ANY)
        return self.typed(self.invoke_info(getter, info, [obj], READ, None), ty)

    def set_field(self, v, owner, name, value):
        info = self.field_info(owner, name)
        setter = self.method_info('System.Reflection.FieldInfo', 'SetValue', [ANY, ANY], VOID)
        obj = {'t': 13, 'target': None, 's': self.aqn(UOBJECT)} if v is None else self.arg(v, ANY)
        self.invoke_info(setter, info, [obj, self.arg(value, ANY)], EFFECT, Effect(world=True))
        return V(VOID)
