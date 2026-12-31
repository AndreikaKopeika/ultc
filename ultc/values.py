"""Compile-time values and the operations on them: argument encoding, arithmetic, comparisons, text.

UltEvents has no float operators, so arithmetic borrows them from Vector3: a float travels
"boxed" as (0, x, 0). A number remembers which of its forms already exist - raw float, boxed
vector, Int32 - and every operation picks the cheapest call for the forms it is given.
"""
import re

from .api import (ANY, BOOL, COLOR, FLOAT, INT, QUAT, STRING, TYPE, UOBJECT, VALUE_TYPES, VEC2, VEC3, VOID, display)
from .builtins import f32, number_text
from .graph import EFFECT, PURE, READ, Effect, Op
from .syntax import UltError

MATHF, V3, V2 = 'UnityEngine.Mathf', 'UnityEngine.Vector3', 'UnityEngine.Vector2'
QUATERNION, CONVERT, OBJECT, TEXT = 'UnityEngine.Quaternion', 'System.Convert', 'System.Object', 'System.String'
NUMBERS = (FLOAT, INT)
VECTORS = (VEC2, VEC3)
AXES = {'x': 0, 'y': 1, 'z': 2}
EXACT = 1e5                # whole numbers up to this differ clearly from their neighbours


class V:
    """A value. Exactly one of these describes it:

    const    known at compile time (for enums: the number)
    target   an object of the prefab, by target name; '' is null
    op       the operation that returns it, or ('param', i)
    raw/box/i32   the available forms of a number computed in the game
    """
    __slots__ = ('ty', 'const', 'target', 'op', 'box', 'i32', 'solid', 'neg', 'parts', 'word', 'clr', 'integral', 'steady')

    def __init__(self, ty, const=None, target=None, op=None, box=None, i32=None, solid=True):
        self.ty, self.const, self.target, self.op, self.box, self.i32 = ty, const, target, op, box, i32
        self.solid = solid           # never null; False for results of code we know nothing about
        self.neg = None              # for booleans: a value that holds the opposite
        self.parts = None            # how the value was computed, for the peephole rules
        self.word = None             # a bare name that can still become an enum member
        self.clr = None              # for System.Type values known at compile time
        self.integral = False        # a float that can only hold whole numbers, like (1 if x else 0)
        self.steady = False          # a float that happens to be whole; must not change what the program means

    @property
    def known(self):
        return self.const is not None

    @property
    def whole(self):
        return self.ty == INT or self.integral or self.ty == FLOAT and self.known and self.const == int(self.const)

    @property
    def even(self):
        return self.whole or self.steady

    @property
    def fixed(self):
        """True when the value means the same thing in every call list."""
        return self.known or self.target is not None or self.clr is not None

    def __repr__(self):
        return 'V(%s, const=%r, target=%r, op=%s)' % (self.ty, self.const, self.target, bool(self.op))


def const(ty, value):
    return V(ty, const=value)


def number(x):
    return V(FLOAT, const=float(x))


class Silent(UltError):
    """Raised for expressions that use a value whose own error was already reported."""


def _exact_line(c, k):
    """Whether Lerp(c, c + k, x) computes c + k * x without extra rounding."""
    return abs(c) < 1e30 and f32(f32(c + k) - c) == k


class Values:
    """Mixin for the compiler: everything that turns values into operations."""

    # -- emitting

    def emit(self, target, method, args, kind, key=None, effect=None):
        scope = self.scope
        same = None
        if kind in (PURE, READ):
            same = (target, method) + tuple(tuple((k, id(v) if k == 'op' else v) for k, v in sorted(a.items()))
                                            for a in args)
            hit = scope.pure.get(same) or scope.reads.get(same)
            if hit is not None and self.level:
                return hit
        op = Op(target, method, args, kind, (self.site or self.pos)[0], key, effect)
        scope.block.ops.append(op)
        if kind == PURE:
            scope.pure[same] = op
        elif kind == READ:
            scope.reads[same] = op
        elif effect is not None:
            self.apply_effect(effect)
        return op

    def static(self, owner, method, args, kind=PURE, effect=None):
        return self.emit(None, self.aqn(owner) + '.' + method, args, kind, effect=effect)

    def aqn(self, ty):
        name = self.extra_types.get(ty) or self.api.aqn(ty)
        if name is None:
            self.err('the assembly of %s is unknown; declare it: static %s = "%s, <Assembly>, Version=0.0.0.0, '
                     'Culture=neutral, PublicKeyToken=null"' % (ty, display(ty), ty))
        self.check_blocked(name.split(',')[0])
        return name

    # -- encoding arguments

    def ref(self, op, ty):
        if isinstance(op, tuple):
            return {'t': 14, 'i': op[1], 's': self.aqn(ty)}
        return {'t': 15, 'op': op, 's': self.aqn(ty)}

    def arg(self, v, want=None):
        """Encode a value as an argument whose parameter type is `want`."""
        want = want or v.ty
        if v.clr is not None:
            return self.ref(self.type_ref(v.clr), want)
        if v.target is not None:
            ty = v.ty if want == ANY else want
            if not self.extra_types.get(ty) and self.api.aqn(ty) is None:
                ty = UOBJECT
            return {'t': 13, 'target': v.target or None, 's': self.aqn(ty)}
        if v.known:
            return self.const_arg(v, v.ty if want == ANY else want)
        if v.ty in NUMBERS:
            if want == INT or (want == ANY and v.i32):
                return self.ref(self.to_i32(v), want)
            return self.ref(self.to_raw(v), want)
        return self.ref(v.op, want)

    def const_arg(self, v, want):
        c = v.const
        if want == FLOAT:
            return {'t': 5, 'x': f32(c)}
        if want == INT:
            return {'t': 3, 'i': int(c)}
        if want == BOOL:
            return {'t': 1, 'i': 1 if c else 0}
        if want == STRING:
            return {'t': 2, 'str': self.const_text(v)}
        if want in (VEC2, VEC3, QUAT, COLOR):
            arg = {'t': {VEC2: 6, VEC3: 7, QUAT: 9, COLOR: 10}[want]}
            arg.update(zip('xyzw', map(f32, c)))
            return arg
        return {'t': 4, 'i': int(c), 's': self.aqn(want)}

    def const_text(self, v):
        if v.ty in NUMBERS:
            return number_text(v.const)
        return ('True' if v.const else 'False') if v.ty == BOOL else v.const

    # -- number forms

    def to_raw(self, v):
        if v.op is None:
            if v.box is not None:
                v.op = self.static(V3, 'Dot', [self.ref(v.box, VEC3), {'t': 7, 'x': 0.0, 'y': 1.0, 'z': 0.0}])
            else:
                v.op = self.static(CONVERT, 'ToSingle', [self.ref(v.i32, INT)])
        return v.op

    def to_box(self, v):
        if v.box is None:
            v.box = self.static(V3, 'op_Multiply', [{'t': 7, 'x': 0.0, 'y': 1.0, 'z': 0.0},
                                                    self.ref(self.to_raw(v), FLOAT)])
        return v.box

    def to_i32(self, v):
        if v.i32 is None:
            v.i32 = self.static(MATHF, 'RoundToInt', [self.ref(self.to_raw(v), FLOAT)])
        return v.i32

    def raw_arg(self, v):
        return self.arg(v, FLOAT)

    def box_arg(self, v):
        if v.known:
            return {'t': 7, 'x': 0.0, 'y': f32(v.const), 'z': 0.0}
        return self.ref(self.to_box(v), VEC3)

    def raw(self, method, *args):
        return V(FLOAT, op=self.static(MATHF, method, [self.raw_arg(a) for a in args]))

    # -- arithmetic

    def arith(self, op, a, b, want=None):
        for v in (a, b):
            self.check_value(v)
        if op == '+' and STRING in (a.ty, b.ty):
            return self.join(a, b)
        if a.ty in NUMBERS and b.ty in NUMBERS:
            out = self.number_op(op, a, b, want)
            if op != '/' and a.whole and b.whole and not out.known:
                out = V(INT if INT in (a.ty, b.ty) else FLOAT, op=out.op, box=out.box, i32=out.i32)
                out.integral = True
            elif out.known and out.whole and INT in (a.ty, b.ty):
                out = const(INT, int(out.const))
            if op in '+-*' and out is not a and out is not b:
                out.steady = a.even and b.even
            return out
        if a.ty in VECTORS or b.ty in VECTORS or QUAT in (a.ty, b.ty):
            return self.vector_op(op, a, b)
        if a.ty == b.ty == COLOR and op in '+-' or a.ty == COLOR and b.ty in NUMBERS and op in '*/':
            name = {'+': 'op_Addition', '-': 'op_Subtraction', '*': 'op_Multiply', '/': 'op_Division'}[op]
            return V(COLOR, op=self.static('UnityEngine.Color', name, [self.arg(a), self.arg(b, FLOAT if op in '*/' else COLOR)]))
        self.err('cannot apply %r to %s and %s' % (op, display(a.ty), display(b.ty)))

    def number_op(self, op, a, b, want):
        if a.known and b.known:
            return self.fold_number(op, a.const, b.const)
        if op == '%':
            return self.raw('Repeat', a, b)
        if op in '+-':
            if a.known or b.known:
                return self.line(a, b, op, want)
            name = 'op_Addition' if op == '+' else 'op_Subtraction'
            return V(FLOAT, box=self.static(V3, name, [self.box_arg(a), self.box_arg(b)]))
        if op == '*':
            return self.times(a, b, want)
        if b.known:
            if b.const == 0:
                self.err('division by zero')
            if f32(1 / b.const) * b.const == 1 and abs(b.const) in (2.0 ** n for n in range(-20, 21)):
                out = self.times(a, number(1 / b.const), want)
                out.parts = ('/', a, b.const)
                return out
        out = V(FLOAT, box=self.static(V3, 'op_Division', [self.box_arg(a), self.raw_arg(b)]))
        if b.known:
            out.parts = ('/', a, b.const)
        return out

    def fold_number(self, op, a, b):
        if op in '/%' and b == 0:
            self.err('division by zero')
        return number({'+': lambda: a + b, '-': lambda: a - b, '*': lambda: a * b, '/': lambda: a / b,
                       '%': lambda: a % b}[op]())

    def line(self, a, b, op, want):
        """x + c, x - c or c - x."""
        if b.known:
            x, k, c = a, 1.0, f32(b.const if op == '+' else -b.const)
        else:
            x, k, c = b, 1.0 if op == '+' else -1.0, f32(a.const)
        if c == 0 and k == 1:
            return x
        if x.parts and x.parts[0] == '*' and (x.parts[1].op is not None or want == 'raw') \
                and _exact_line(c, f32(k * x.parts[2])):
            x, k = x.parts[1], f32(k * x.parts[2])      # c + k * x is one Lerp from c to c + k
            if want == 'box':
                return V(FLOAT, box=self.static(V3, 'LerpUnclamped', [
                    self.box_arg(number(c)), self.box_arg(number(c + k)), self.raw_arg(x)]))
            return self.raw('LerpUnclamped', number(c), number(c + k), x)
        if (x.box is None or want == 'raw' and x.op is not None) and _exact_line(c, k):
            if want == 'box':
                out = V(FLOAT, box=self.static(V3, 'LerpUnclamped', [
                    self.box_arg(number(c)), self.box_arg(number(c + k)), self.raw_arg(x)]))
            else:
                out = self.raw('LerpUnclamped', number(c), number(c + k), x)
        else:
            first, second = (x, number(c)) if k == 1 else (number(c), x)
            name = 'op_Addition' if k == 1 else 'op_Subtraction'
            if k == 1 and c < 0:
                name, second = 'op_Subtraction', number(-c)
            out = V(FLOAT, box=self.static(V3, name, [self.box_arg(first), self.box_arg(second)]))
        if k == 1:
            out.parts = ('+', x, c)
        return out

    def times(self, a, b, want):
        if a.known:
            a, b = b, a
        if b.known and f32(b.const) == 1:
            return a
        out = self.product(a, b, want)
        if b.known:
            out.parts = ('*', a, f32(b.const))
        return out

    def product(self, a, b, want):
        if b.known:
            if a.box is None or want == 'raw' and a.op is not None:
                if want == 'box':
                    return V(FLOAT, box=self.static(V3, 'op_Multiply', [self.box_arg(b), self.raw_arg(a)]))
                return self.raw('LerpUnclamped', number(0), b, a)
            if want == 'raw':
                return V(FLOAT, op=self.static(V3, 'Dot', [self.box_arg(a), self.box_arg(b)]))
            return V(FLOAT, box=self.static(V3, 'op_Multiply', [self.box_arg(a), self.raw_arg(b)]))
        if a.box is None and b.box is not None:
            a, b = b, a
        if a.box is None:
            return self.raw('LerpUnclamped', number(0), a, b)
        if b.op is None and b.i32 is None:
            if want == 'raw':
                return V(FLOAT, op=self.static(V3, 'Dot', [self.box_arg(a), self.box_arg(b)]))
            return V(FLOAT, box=self.static(V3, 'Scale', [self.box_arg(a), self.box_arg(b)]))
        return V(FLOAT, box=self.static(V3, 'op_Multiply', [self.box_arg(a), self.raw_arg(b)]))

    def negate(self, v, want=None):
        self.check_value(v)
        if v.known and v.ty in VECTORS:
            return const(v.ty, tuple(-x for x in v.const))
        if v.ty in NUMBERS + VECTORS:
            return self.arith('*', v, number(-1), want)
        self.err('cannot negate %s' % display(v.ty))

    def vector_op(self, op, a, b):
        if op == '*' and a.ty in NUMBERS and b.ty in VECTORS:
            a, b = b, a
        if a.ty == QUAT and op == '*' and b.ty in (QUAT, VEC3):
            return V(b.ty, op=self.static(QUATERNION, 'op_Multiply', [self.arg(a), self.arg(b)]))
        same = a.ty == b.ty and a.ty in VECTORS and op in '+-'
        scaled = a.ty in VECTORS and b.ty in NUMBERS and op in '*/'
        if not same and not scaled:
            hint = '; use scale(a, b) for a component-wise product' if op == '*' and a.ty == b.ty else ''
            self.err('cannot apply %r to %s and %s%s' % (op, display(a.ty), display(b.ty), hint))
        if a.known and b.known:
            if scaled and op == '/' and b.const == 0:
                self.err('division by zero')
            pairs = zip(a.const, b.const) if same else ((x, b.const) for x in a.const)
            return const(a.ty, tuple({'+': lambda: x + y, '-': lambda: x - y, '*': lambda: x * y,
                                      '/': lambda: x / y}[op]() for x, y in pairs))
        if self.smart and a.ty == VEC3 and op == '*' and a.known and a.const[0] == a.const[2] == 0 and b.box is not None:
            c = f32(a.const[1])                         # up * b is the vector that b is kept in
            return V(VEC3, op=b.box if c == 1 else self.static(V3, 'op_Multiply', [self.ref(b.box, VEC3), {'t': 5, 'x': c}]))
        if a.ty == VEC3 and op == '*' and a.known and a.const[1] == 0 and b.op is None and b.i32 is None:
            # (0, b, 0) x (-z, 0, x) = (x, 0, z) * b, without unboxing b first
            x, _, z = a.const
            out = V(VEC3, op=self.static(V3, 'Cross', [self.box_arg(b), self.arg(const(VEC3, (-z, 0.0, x)))]))
            return self.along_axis(out, a, b)
        name = {'+': 'op_Addition', '-': 'op_Subtraction', '*': 'op_Multiply', '/': 'op_Division'}[op]
        out = V(a.ty, op=self.static(V3 if a.ty == VEC3 else V2, name,
                                     [self.arg(a), self.arg(b) if same else self.raw_arg(b)]))
        return self.along_axis(out, a, b) if op == '*' else out

    @staticmethod
    def along_axis(v, a, b):
        """Remember that v is a number along one axis."""
        if a.known and a.ty == VEC3 and sorted(a.const) == [0, 0, 1]:
            v.parts = ('xyz', [b if x else number(0) for x in a.const])
        return v

    def vector(self, items):
        """Build a vec2/vec3 from numbers, some of them known."""
        ty = VEC3 if len(items) == 3 else VEC2
        for v in items:
            self.check_value(v)
            if v.ty not in NUMBERS:
                self.err('a vector component must be a number, got %s' % display(v.ty))
        if all(v.known for v in items):
            return const(ty, tuple(v.const for v in items))
        owner = V3 if ty == VEC3 else V2
        base = [f32(v.const) if v.known else 0.0 for v in items]
        rest = [i for i, v in enumerate(items) if not v.known]
        out = None
        if ty == VEC3 and not items[1].known and items[1].box is not None:
            out = V(VEC3, op=items[1].box)         # already (0, y, 0)
            rest.remove(1)
        if any(base):
            axis = next((i for i in rest if _exact_line(base[i], 1.0)), None) if out is None else None
            if axis is not None:
                end = tuple(c + (i == axis) for i, c in enumerate(base))
                out = V(ty, op=self.static(owner, 'LerpUnclamped', [
                    self.const_arg(const(ty, base), ty), self.const_arg(const(ty, end), ty), self.raw_arg(items[axis])]))
                rest.remove(axis)
            elif out is None:
                out = const(ty, tuple(base))
            else:
                out = self.vector_op('+', out, const(ty, tuple(base)))
        for i in rest:
            unit = const(ty, tuple(1.0 if j == i else 0.0 for j in range(len(items))))
            term = self.vector_op('*', unit, items[i])
            out = term if out is None else self.vector_op('+', out, term)
        if ty == VEC3:
            out.parts = ('xyz', items)
        return out

    def component(self, v, axis):
        i = AXES[axis]
        if i >= (3 if v.ty == VEC3 else 2):
            self.err('a vec2 has no .%s' % axis)
        if v.known:
            return number(v.const[i])
        unit = const(v.ty, tuple(1.0 if j == i else 0.0 for j in range(3 if v.ty == VEC3 else 2)))
        return V(FLOAT, op=self.static(V3 if v.ty == VEC3 else V2, 'Dot', [self.arg(v), self.arg(unit)]))

    def with_component(self, v, axis, x):
        """v with one component replaced."""
        i, n = AXES[axis], 3 if v.ty == VEC3 else 2
        if i >= n:
            self.err('a vec2 has no .%s' % axis)
        if v.known:
            return self.vector([x if j == i else number(v.const[j]) for j in range(n)])
        mask = const(v.ty, tuple(0.0 if j == i else 1.0 for j in range(n)))
        rest = V(v.ty, op=self.static(V3 if n == 3 else V2, 'Scale', [self.arg(v), self.arg(mask)]))
        return self.vector_op('+', rest, self.vector([x if j == i else number(0) for j in range(n)]))

    def clamp01(self, v):
        """Clamp01, folding a preceding (x - a) / b into one InverseLerp."""
        x, a, b = v, 0.0, 1.0
        if x.parts and x.parts[0] == '/':
            x, b = x.parts[1], f32(x.parts[2])
        if x.parts and x.parts[0] == '+':
            inner, c = x.parts[1], -x.parts[2]
            if _exact_line(c, b):
                x, a = inner, c
        if x is v or (x.op is None and x.box is None and x.i32 is None) or b == 0 or not _exact_line(a, b):
            return self.raw('Clamp01', v)
        return self.raw('InverseLerp', number(a), number(a + b), x)

    # -- booleans

    def negation(self, v):
        self.want_bool(v, '!')
        if v.known:
            return const(BOOL, not v.const)
        if v.neg is not None:
            return v.neg
        out = V(BOOL, op=self.static(OBJECT, 'Equals', [self.arg(v, ANY), {'t': 1, 'i': 0}]))
        if v.solid:
            out.neg = v
        return out

    def want_bool(self, v, where):
        self.check_value(v)
        if v.ty != BOOL:
            hint = '; compare it with null' if v.ty not in VALUE_TYPES and v.ty != STRING else ''
            self.err('%s needs a bool, got %s%s' % (where, display(v.ty), hint))

    def logic(self, op, items):
        """&& and ||. Concat prints bools as "TrueFalse", so one text comparison decides up to three."""
        stop = op == '||'
        run = []
        for v in items:
            self.want_bool(v, op)
            if v.known:
                if v.const == stop:
                    return const(BOOL, stop)
            else:
                run.append(v)
        if stop:
            run = [v if v.solid else self.equals(v, const(BOOL, True)) for v in run]
        while len(run) > 1:
            part, run = run[:3], run[3:]
            text = V(STRING, op=self.static(TEXT, 'Concat', [self.arg(v, ANY) for v in part]))
            same = self.equals(text, const(STRING, ('False' if stop else 'True') * len(part)))
            run.insert(0, self.negation(same) if stop else same)
        return run[0] if run else const(BOOL, not stop)

    def equals(self, a, b):
        return V(BOOL, op=self.static(OBJECT, 'Equals', [self.arg(a, ANY), self.arg(b, ANY)]))

    def compare(self, op, a, b):
        for v in (a, b):
            self.check_value(v)
        if a.ty in NUMBERS and b.ty in NUMBERS:
            return self.compare_numbers(op, a, b)
        if op not in ('==', '!='):
            self.err('%r compares numbers, got %s and %s' % (op, display(a.ty), display(b.ty)))
        if a.known and b.known and a.ty == b.ty:
            return const(BOOL, (a.const == b.const) == (op == '=='))
        differ = op == '!='
        for x, y in ((a, b), (b, a)):
            if y.ty == BOOL and y.known and x.ty == BOOL and x.solid:
                return self.negation(x) if y.const == differ else x
        objects = [v for v in (a, b) if v.ty not in VALUE_TYPES and v.ty != STRING and self.api.derives(v.ty, UOBJECT)]
        null = [v for v in (a, b) if v.target == '']
        if objects and (len(objects) + len(null) >= 2):
            name = 'op_Inequality' if differ else 'op_Equality'
            return V(BOOL, op=self.static(UOBJECT, name, [self.arg(a, UOBJECT), self.arg(b, UOBJECT)], READ))
        if a.ty != b.ty and ANY not in (a.ty, b.ty) and not null and not (
                self.api.derives(a.ty, b.ty) or self.api.derives(b.ty, a.ty)):
            self.err('cannot compare %s with %s' % (display(a.ty), display(b.ty)))
        owner = {VEC2: V2, VEC3: V3, QUAT: QUATERNION, COLOR: 'UnityEngine.Color'}.get(a.ty)
        if owner and a.ty == b.ty:
            name = 'op_Inequality' if differ and a.ty != COLOR else 'op_Equality'
            out = V(BOOL, op=self.static(owner, name, [self.arg(a), self.arg(b)]))
            return self.negation(out) if differ and name == 'op_Equality' else out
        out = self.equals(a, b)
        return self.negation(out) if differ else out

    def compare_numbers(self, op, a, b):
        if a.known and b.known:
            x, y = f32(a.const), f32(b.const)
            return const(BOOL, {'==': x == y, '!=': x != y, '<': x < y, '>': x > y, '<=': x <= y, '>=': x >= y}[op])
        if op == '!=':
            return self.negation(self.compare_numbers('==', a, b))
        boxed = self.smart and all(v.known or v.box is not None for v in (a, b)) and any(not v.known and v.op is None for v in (a, b))
        near = any(v.known and abs(v.const) <= EXACT for v in (a, b)) or a.ty == b.ty == INT
        if op == '==':
            if boxed and near and a.even and b.even:
                return self.equals_boxed(self.box_arg(a), self.box_arg(b))
            if all(v.i32 is not None or v.known and v.const == int(v.const) for v in (a, b)):
                args = [{'t': 3, 'i': int(v.const)} if v.known else self.ref(v.i32, ANY) for v in (a, b)]
                return V(BOOL, op=self.static(OBJECT, 'Equals', args))
            return V(BOOL, op=self.static(MATHF, 'Approximately', [self.raw_arg(a), self.raw_arg(b)]))
        if a.known:
            a, b, op = b, a, {'<': '>', '>': '<', '<=': '>=', '>=': '<='}[op]
        if boxed and op in '<>' and b.known and near and a.even:       # n > 2 is n >= 3
            b, op = number(b.const // 1 + 1 if op == '>' else -(-b.const // 1) - 1), op + '='
        if boxed and op in ('>=', '<='):
            edge = self.static(V3, 'Max' if op == '>=' else 'Min', [self.box_arg(a), self.box_arg(b)])
            return self.equals_boxed(self.ref(edge, ANY), self.box_arg(a))
        if op in ('>=', '<='):
            edge = self.raw('Max' if op == '>=' else 'Min', a, b)
            return self.equals(V(FLOAT, op=edge.op), V(FLOAT, op=self.to_raw(a)))
        if b.known:
            # InverseLerp is above zero exactly when a lies past b, and ToBoolean tests for zero.
            c = f32(b.const)
            step = max(1.0, abs(c)) * (1 if op == '>' else -1)
            past = self.raw('InverseLerp', number(c), number(c + step), a)
            return V(BOOL, op=self.static(CONVERT, 'ToBoolean', [self.raw_arg(past)]))
        return self.negation(self.compare_numbers('<=' if op == '>' else '>=', a, b))

    def equals_boxed(self, a, b):
        """Vector3.Equals compares exactly, unlike Vector3 ==."""
        return V(BOOL, op=self.static(OBJECT, 'Equals', [a, b]))

    # -- text

    def text_piece(self, v):
        self.check_value(v)
        if v.ty == VOID or v.target is not None:
            self.err('cannot turn %s into text' % (display(v.ty) if v.target is None else 'an object; use name_of(x)'))
        return const(STRING, self.const_text(v)) if v.known and v.ty in NUMBERS + (BOOL, STRING) else v

    def join(self, a, b):
        """Text concatenation. A chain of "+" becomes calls that take three pieces each."""
        if self.smart:
            return self.text_of(self.fields(a) + self.fields(b))
        pieces = []
        for v in (a, b):
            pieces += v.parts[1] if v.parts and v.parts[0] == 'text' else [self.text_piece(v)]
        merged = []
        for v in pieces:
            if v.known and v.ty == STRING and merged and merged[-1].known and merged[-1].ty == STRING:
                merged[-1] = const(STRING, merged[-1].const + v.const)
            elif not (v.known and v.const == ''):
                merged.append(v)
        if len(merged) == 1 and merged[0].ty == STRING:
            return merged[0]
        if not merged:
            return const(STRING, '')
        if len(merged) == 1:
            merged.insert(0, const(STRING, ''))
        while len(merged) > 3:
            merged = [self.concat(merged[:3])] + merged[3:]
        out = self.concat(merged)
        out.parts = ('text', merged)
        return out

    def fields(self, v):
        """What a text is made of: plain text, or (value, how it is formatted)."""
        if v.parts and v.parts[0] == 'text':
            return v.parts[1]
        v = self.text_piece(v)
        return [v.const] if v.known and v.ty == STRING else [(v, '')]

    def text_of(self, fields):
        """The text made with the fewest calls. Every call takes three values; plain text between them is free
        in String.Format, so Concat is used only when it needs no more calls."""
        merged = []
        for f in fields:
            if isinstance(f, str) and merged and isinstance(merged[-1], str):
                merged[-1] += f
            elif f != '':
                merged.append(f)
        if all(isinstance(f, str) for f in merged):
            return const(STRING, ''.join(merged))
        if len(merged) == 1 and merged[0][1] == '' and merged[0][0].ty == STRING:
            return merged[0][0]
        groups, text, used = [], '', []
        for f in merged:
            if isinstance(f, str):
                text += f.replace('{', '{{').replace('}', '}}')
                continue
            v, how = f
            if v not in used:
                if len(used) == 3:
                    groups.append((text, used[bool(groups):]))
                    text, used = '{0}', [None]
                used.append(v)
            text += '{%d%s}' % (used.index(v), how)
        groups.append((text, used[bool(groups):]))
        pieces = [const(STRING, f) if isinstance(f, str) else f[0] for f in merged]
        if len(pieces) == 1:
            pieces.insert(0, const(STRING, ''))
        if len(pieces) // 2 <= len(groups) and not any(f[1] for f in merged if not isinstance(f, str)):
            while len(pieces) > 3:
                pieces = [self.concat(pieces[:3])] + pieces[3:]
            out = self.concat(pieces)
        else:
            out = None
            for text, used in groups:
                before = [self.arg(out, ANY)] if out else []
                out = V(STRING, op=self.static(TEXT, 'Format', [{'t': 2, 'str': text}] + before + [self.arg(v, ANY) for v in used]))
        out.parts = ('text', merged)
        return out

    def concat(self, pieces):
        ty = STRING if all(v.ty == STRING for v in pieces) else ANY
        return V(STRING, op=self.static(TEXT, 'Concat', [self.arg(v, ty) for v in pieces]))

    FIELD = re.compile(r'\{\{|\}\}|\{(\d+)(,-?\d+)?(?::([^{}]*))?\}|[{}]')

    def format(self, pattern, values):
        """String.Format, split into several calls when there are more than three values."""
        for v in values:
            self.text_piece(v)
        if not pattern.known:
            if not 1 <= len(values) <= 3:
                self.err('fmt() with a pattern that is not a plain text takes 1 to 3 values')
            return V(STRING, op=self.static(TEXT, 'Format', [self.arg(pattern, STRING)] + [self.arg(v, ANY) for v in values]))
        groups, text, used, fields = [], '', [], []
        pos = 0
        for m in self.FIELD.finditer(pattern.const):
            text += pattern.const[pos:m.start()]
            fields.append(pattern.const[pos:m.start()])
            pos = m.end()
            if m[1] is None:
                if m[0] in '{}':
                    self.err('the pattern has a single %r; double it to print it' % m[0])
                text += m[0]
                fields.append(m[0][0])
                continue
            n = int(m[1])
            if n >= len(values):
                self.err('the pattern uses {%d} but only %d value%s given' % (n, len(values), ' is' if len(values) == 1 else 's are'))
            v = self.formatted(values[n], m[3])
            how = (m[2] or '') + (':' + m[3] if m[3] else '')
            fields += [(v, how)] if how else self.fields(v) if self.smart else []
            if v not in used and len(used) == 3:
                groups.append((text, used))
                text, used = '', []
            if v not in used:
                used.append(v)
            text += '{%d%s}' % (used.index(v), how)
        text += pattern.const[pos:]
        if self.smart:
            return self.text_of(fields + [pattern.const[pos:]])
        groups.append((text, used))
        out = const(STRING, '')
        for text, used in groups:
            if used:
                piece = V(STRING, op=self.static(TEXT, 'Format', [{'t': 2, 'str': text}] + [self.arg(v, ANY) for v in used]))
            else:
                piece = const(STRING, text.replace('{{', '{').replace('}}', '}'))
            out = self.join(out, piece)
        return out

    def formatted(self, v, spec):
        """A wrong format letter throws in the game and stops the event, so it is caught here."""
        if spec and spec[0] in 'dDxX' and spec[1:].isdigit() | (len(spec) == 1):
            if v.ty != INT:
                self.err('format %r needs an int; use int(x), or "000" for leading zeros' % spec)
            if not v.known:
                return V(INT, i32=self.to_i32(v))
        return v

    def check_value(self, v):
        if v.ty == 'error':
            raise Silent('')
        if v.ty == 'name':
            self.unknown_name(v.word)
        if v.ty is None:
            self.err('the type of this value is unknown; add "as <type>"')
        if v.ty == VOID:
            self.err('this call returns nothing')


__all__ = ['V', 'Values', 'const', 'number', 'Silent', 'NUMBERS', 'VECTORS', 'AXES', 'EFFECT', 'Effect', 'EXACT', 'MATHF', 'TYPE']
