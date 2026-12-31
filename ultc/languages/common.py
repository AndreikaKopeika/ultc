"""What the front ends share: node shorthands, formatting, loops, and names that differ between languages."""
import re

from .. import analysis
from ..builtins import CONSTS
from ..syntax import (Assign, Binary, Bool, Call, Cond, FStr, Index, Logic, Member, Name, Node, Num, Repeat, Str, UltError,
                      Unary, Vector)

# Constructors that have a shorter spelling in the core language.
CONSTRUCTORS = {'Vector2': 'vec2', 'Vector3': 'vec3', 'Color': 'color'}
# Functions of one number that mean the same in Mathf, JavaScript's Math, Python's math and Rust's f32.
MATH = ('sqrt', 'floor', 'ceil', 'sin', 'cos', 'tan', 'asin', 'acos', 'atan', 'exp', 'abs')


def fail(msg, pos):
    raise UltError(msg, pos)


def num(pos, value):
    return Num(pos, float(value))


def call(pos, name, *args):
    return Call(pos, Name(pos, name), list(args))


def simple(x):
    """Whether x can be written twice: reading it again gives the same value and costs little."""
    return not any(isinstance(n, (Call, Cond, FStr, Index)) for n in analysis.walk(x))


def twice(x, what):
    if not simple(x):
        fail('%s needs this value twice; give it a name first' % what, x.pos)
    return x


def same(x):
    """A copy, for a node that has to appear in two places."""
    if isinstance(x, (list, tuple)):
        return type(x)(same(i) for i in x)
    return type(x)(x.pos, *[same(getattr(x, f)) for f in x.fields]) if isinstance(x, Node) else x


def variadic(pos, name, args):
    """min(a, b, c) -> min(min(a, b), c)"""
    if len(args) < 2:
        fail('%s() needs at least two values' % name, pos)
    out = args[0]
    for a in args[1:]:
        out = call(pos, name, out, a)
    return out


def math_call(pos, name, args):
    """Functions with one meaning everywhere; None when the language has to decide."""
    if name in MATH and len(args) == 1 or name in ('pow', 'atan2') and len(args) == 2:
        return call(pos, name, *args)
    if name in ('min', 'max'):
        return variadic(pos, name, args)
    if name == 'log' and len(args) == 1:
        return call(pos, 'log', *args)
    if name in ('log10', 'log2') and len(args) == 1:
        return Binary(pos, '/', call(pos, 'log', *args), call(pos, 'log', num(pos, name[3:])))
    if name == 'hypot' and len(args) == 2:
        return call(pos, 'mag', Vector(pos, list(args)))
    if name == 'trunc' and len(args) == 1:
        return call(pos, 'trunc', *args)
    return None


def round_half_up(pos, x):
    """JavaScript rounds 2.5 to 3 and -2.5 to -2."""
    return call(pos, 'int', Binary(pos, '+', x, num(pos, 0.5)))


def whole_part(pos, name, x):
    """floor() and ceil() of Python and JavaScript give a whole number."""
    return call(pos, 'int', x) if name == 'floor' else Unary(pos, '-', call(pos, 'int', Unary(pos, '-', x)))


def round_half_away(pos, x):
    """Rust rounds 2.5 to 3 and -2.5 to -3."""
    x = twice(x, 'round()')
    return Binary(pos, '*', call(pos, 'sign', x), call(pos, 'floor', Binary(pos, '+', call(pos, 'abs', same(x)), num(pos, 0.5))))


def bits(op, a, b, pos):
    """<< | & ^ on numbers that are written out, as in a layer mask."""
    if not isinstance(a, Num) or not isinstance(b, Num):
        fail('%r works on constants only; the game offers no such operation on numbers' % op, pos)
    p, q = int(a.value), int(b.value)
    return num(pos, {'<<': lambda: p << q, '>>': lambda: p >> q, '|': lambda: p | q, '&': lambda: p & q, '^': lambda: p ^ q}[op]())


class Text:
    """Collects the parts of a formatted text into a String.Format pattern."""

    def __init__(self, pos):
        self.pos, self.pattern, self.values = pos, '', []

    def literal(self, s):
        self.pattern += s.replace('{', '{{').replace('}', '}}')

    def value(self, x, spec='', width=''):
        self.pattern += '{%d%s%s}' % (len(self.values), ',' + width if width else '', ':' + spec if spec else '')
        self.values.append(x)

    def formatted(self, x, spec, pos):
        """A value with a format of Python or Rust. .NET puts a space before the sign of a percentage."""
        if spec.endswith('%'):
            self.value(Binary(pos, '*', x, num(pos, 100)), *number_format(spec[:-1] + ('f' if '.' in spec else '.6f'), pos))
            return self.literal('%')
        self.value(x, *number_format(spec, pos))

    def node(self):
        if not self.values:
            return Str(self.pos, self.pattern.replace('{{', '{').replace('}}', '}'))
        return FStr(self.pos, self.pattern, self.values)


def spaced(pos, args):
    """print(a, b) -> "a b" """
    if len(args) == 1:
        return args[0]
    text = Text(pos)
    for n, a in enumerate(args):
        if n:
            text.literal(' ')
        text.literal(a.value) if isinstance(a, Str) else text.value(a)
    return text.node()


def number_format(spec, pos):
    """The format mini-language of Python and Rust -> (.NET format, width)"""
    m = re.fullmatch(r'([<>]?)(0?)(\d*)(,?)(?:\.(\d+))?([fdxXe]?)', spec)
    if not m:
        fail('format %r is not supported' % spec, pos)
    align, zero, width, comma, places, kind = m.groups()
    if kind in ('x', 'X'):
        return kind + (width if zero else ''), '' if zero else width
    if kind == 'e':
        return 'e' + (places or '6'), width
    if zero and width:
        if places:
            return '0' * (int(width) - int(places) - 1) + '.' + '0' * int(places), ''
        return '0' * int(width), ''
    if places is not None or kind == 'f':
        out = ('N' if comma else 'F') + (places or '6')
    else:
        out = 'N0' if comma else ''
    return out, ('-' if align == '<' and width else '') + width


def counted(pos, name, first, last, step, body, writes):
    """for name = first; name < last; name += step. `last` and `step` are read once."""
    whole = isinstance(first, Num) and first.value == 0 and step == 1
    if whole and not writes:
        return [Repeat(pos, name, last, body)]
    before, turn = [], name + '_turn'
    start = first
    if not isinstance(first, Num):
        start = Name(pos, name + '_first')
        before.append(Assign(pos, start, '', first, None))
    span = last if isinstance(first, Num) and first.value == 0 else Binary(pos, '-', last, same(start))
    if step != 1:
        span = call(pos, 'ceil', Binary(pos, '/', span, num(pos, step)))
    here = Name(pos, turn) if step == 1 else Binary(pos, '*', Name(pos, turn), num(pos, step))
    if not (isinstance(first, Num) and first.value == 0):
        here = Binary(pos, '+', same(start), here)
    return before + [Repeat(pos, turn, span, [Assign(pos, Name(pos, name), '', here, None)] + body)]


def one_of(pos, subject, options):
    tests = [Binary(o.pos, '==', same(subject), o) for o in options]
    return tests[0] if len(tests) == 1 else Logic(pos, '||', tests)


def literal_type(x, types):
    """The type of a variable that is declared with a value and nothing else."""
    if isinstance(x, Num) or isinstance(x, Unary) and x.op == '-' and literal_type(x.x, types) == 'float':
        return 'float'
    if isinstance(x, Bool) or isinstance(x, Unary) and x.op == '!':
        return 'bool'
    if isinstance(x, (Str, FStr)):
        return 'string'
    if isinstance(x, Vector):
        return 'vec%d' % len(x.items)
    if isinstance(x, Unary):
        return literal_type(x.x, types)
    if isinstance(x, Binary) and x.op in '+-*/%':
        a, b = literal_type(x.a, types), literal_type(x.b, types)
        return a if a != 'float' else b
    if isinstance(x, Name):
        return types.get(x.id) or {'vec3': 'vec3', 'float': 'float'}.get(CONSTS.get(x.id, ('',))[0])
    if isinstance(x, Call) and isinstance(x.fn, Name):
        return {'vec2': 'vec2', 'vec3': 'vec3', 'euler': 'quat', 'color': 'color'}.get(x.fn.id)
    if isinstance(x, (Member, Call)):
        fn = x if isinstance(x, Member) else x.fn
        if isinstance(fn.obj, Name):
            return {'Vector3': 'vec3', 'Vector2': 'vec2', 'Quaternion': 'quat', 'Mathf': 'float'}.get(fn.obj.id)
    return None


def free_name(name, taken):
    """name, or name_2, name_3... `param0` and the like mean something to the compiler."""
    n, out = 1, name
    while out in taken or re.fullmatch(r'param\d+', out):
        n += 1
        out = '%s_%d' % (name, n)
    return out
