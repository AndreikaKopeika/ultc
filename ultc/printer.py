"""Syntax tree -> .ult source."""
import re

from .syntax import (KEYWORDS, After, Assign, Binary, Block, Bool, Break, Call, Cast, Cond, Const, Continue, Def, Do, Event, FStr,
                     Func, If, Index, Logic, Member, Name, Null, Num, Pass, Prefab, Repeat, Return, State, Static, Str, Timer,
                     TypeOf, Unary, Use, Vector, When, While)

LEVEL = {'==': 3, '!=': 3, '<': 3, '>': 3, '<=': 3, '>=': 3, '+': 4, '-': 4, '*': 5, '/': 5, '%': 5}
COND, OR, AND, COMPARE, UNARY, POSTFIX = 0, 1, 2, 3, 6, 7
SPACED = (Func, Event, Timer)


def quoted(s):
    return s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n').replace('\t', '\\t')


def name(s):
    """A name that is a keyword here gets an underscore."""
    return s + '_' if s in KEYWORDS and not s.startswith('param') else s


def expr(x, least=0):
    text, level = _expr(x)
    return '(%s)' % text if level < least else text


def _expr(x):
    kind = type(x)
    if kind is Num:
        return ('%r' % x.value).replace('.0', '') if x.value == int(x.value) and abs(x.value) < 1e15 else repr(x.value), POSTFIX
    if kind is Str:
        return '"%s"' % quoted(x.value), POSTFIX
    if kind is FStr:
        return fstring(x), POSTFIX
    if kind is Bool:
        return 'true' if x.value else 'false', POSTFIX
    if kind is Null:
        return 'null', POSTFIX
    if kind is Name:
        return name(x.id), POSTFIX
    if kind is Member:
        return '%s.%s' % (expr(x.obj, POSTFIX), x.name), POSTFIX
    if kind is Call:
        return '%s(%s)' % (expr(x.fn, POSTFIX), ', '.join(map(expr, x.args))), POSTFIX
    if kind is Index:
        return '%s[%s]' % (expr(x.obj, POSTFIX), expr(x.index)), POSTFIX
    if kind is Unary:
        return x.op + expr(x.x, UNARY), UNARY
    if kind is Binary:
        level = LEVEL[x.op]
        return '%s %s %s' % (expr(x.a, level + (level == COMPARE)), x.op, expr(x.b, level + 1)), level
    if kind is Logic:
        level = AND if x.op == '&&' else OR
        return (' %s ' % x.op).join(expr(i, level + 1) for i in x.items), level
    if kind is Cond:
        return '%s if %s else %s' % (expr(x.a, OR), expr(x.test, OR), expr(x.b)), COND
    if kind is Cast:
        return '%s as %s' % (expr(x.x, UNARY), x.type), UNARY
    if kind is Vector:
        return '(%s)' % ', '.join(map(expr, x.items)), POSTFIX
    if kind is TypeOf:
        return 'typeof ' + x.type, UNARY
    raise TypeError(kind.__name__)


def fstring(x):
    out = 'f"'
    for part in re.split(r'(\{\{|\}\}|\{\d+(?:,-?\d+)?(?::[^{}]*)?\})', x.text):
        if part[:1] == '{' and part != '{{':
            number, rest = re.match(r'\{(\d+)(.*)\}', part).groups()
            out += '{%s%s}' % (expr(x.values[int(number)], OR), rest)
        else:
            out += quoted(part)
    return out + '"'


def body(stmts, depth):
    out = []
    for s in stmts:
        out += statement(s, depth)
    return out or ['    ' * depth + 'pass']


def statement(s, depth):
    pad, kind = '    ' * depth, type(s)
    if kind is Block:
        return [line for inner in s.body for line in statement(inner, depth)]
    if kind is Assign:
        note = ': ' + s.type if s.type else ''
        return ['%s%s%s %s= %s' % (pad, expr(s.target), note, s.op, expr(s.value))]
    if kind is Do:
        return [pad + expr(s.x)]
    if kind is If:
        out = []
        for n, (test, stmts) in enumerate(s.arms):
            out += ['%s%s %s:' % (pad, 'elif' if n else 'if', expr(test))] + body(stmts, depth + 1)
        return out + ([pad + 'else:'] + body(s.other, depth + 1) if s.other else [])
    if kind is When:
        out = ['%swhen %s:' % (pad, expr(s.test))] + body(s.body, depth + 1)
        return out + ([pad + 'else:'] + body(s.other, depth + 1) if s.other else [])
    if kind is While:
        return ['%swhile %s:' % (pad, expr(s.test))] + body(s.body, depth + 1)
    if kind is Repeat:
        return ['%srepeat %s %s:' % (pad, name(s.name), expr(s.count, UNARY))] + body(s.body, depth + 1)
    if kind is After:
        return ['%safter %s:' % (pad, expr(s.delay))] + body(s.body, depth + 1)
    if kind is Return:
        return [pad + ('return ' + expr(s.value) if s.value is not None else 'return')]
    return [pad + {Break: 'break', Continue: 'continue', Pass: 'pass'}[kind]]


def declaration(d):
    kind = type(d)
    if kind is Prefab:
        return ['prefab "%s"' % quoted(d.path)]
    if kind is Use:
        return [('use %s "%s" %s' % (name(d.name), quoted(d.path), d.type)).rstrip()]
    if kind is Static:
        return ['static %s = "%s"' % (name(d.name), quoted(d.type))]
    if kind is Const:
        return ['%s %s = %s' % ('expose' if d.exposed else 'const', name(d.name), expr(d.value))]
    if kind is State:
        head = {'float': 'var %s', 'vec3': 'vec %s', 'bool': 'flag %s'}.get(d.type, 'var %%s: %s' % d.type) % name(d.name)
        return [head + (' = ' + expr(d.value) if d.value is not None else '')]
    if kind is Def:
        return ['def %s(%s) = %s' % (name(d.name), ', '.join(map(name, d.params)), expr(d.value))]
    if kind is Func:
        params = ', '.join('%s: %s%s' % (name(p), ty, ' = ' + expr(v) if v is not None else '') for p, ty, v in d.params)
        return ['func %s(%s)%s:' % (name(d.name), params, ' -> ' + d.type if d.type and d.type != 'void' else '')] + body(d.body, 1)
    if kind is Event:
        return ['event %s %s:' % (name(d.target), d.kind)] + body(d.body, 1)
    if kind is Timer:
        return ['timer %s %s:' % (name(d.name), expr(d.delay))] + body(d.body, 1)
    raise TypeError(kind.__name__)


def to_ult(program):
    out, last = [], None
    for d in program:
        if last is not None and (isinstance(d, SPACED) or type(d) is not last):
            out.append('')
        out += declaration(d)
        last = type(d)
    return '\n'.join(out) + '\n'
