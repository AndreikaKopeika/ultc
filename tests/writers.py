"""Rewrites a program of the core language in Python, JavaScript, C# or Rust, for the tests.

Only what the random generator produces is covered. The meaning has to stay the same, so a result
that differs from the reference interpreter is a mistake of the front end.
"""
import re

from ultc import analysis
from ultc import syntax as s


class CannotWrite(Exception):
    """The program uses something that this language spells in another way."""


class Writer:
    float_suffix, unit = '', '    '

    def __init__(self, program):
        self.program, self.lines, self.depth = program, [], 0
        self.states = {d.name: d for d in program if isinstance(d, s.State)}
        self.funcs = {d.name: d for d in program if isinstance(d, s.Func)}
        self.known, self.real, self.limits = set(), 0, 0

    def line(self, text):
        self.lines.append(self.unit * self.depth + text)

    def expr(self, x):
        return getattr(self, 'x_' + type(x).__name__.lower())(x)

    def x_num(self, x):
        value = '%g' % x.value
        return self.number(value, self.real or '.' in value)

    def number(self, value, real):
        return value

    def x_str(self, x):
        return '"%s"' % x.value

    def x_bool(self, x):
        return 'true' if x.value else 'false'

    def x_name(self, x):
        return x.id

    def x_member(self, x):
        return '%s.%s' % (self.expr(x.obj), x.name)

    def x_unary(self, x):
        return '%s(%s)' % (x.op, self.expr(x.x))

    def x_binary(self, x):
        self.real += x.op == '/'
        try:
            return '(%s %s %s)' % (self.expr(x.a), x.op, self.expr(x.b))
        finally:
            self.real -= x.op == '/'

    def x_logic(self, x):
        return '(%s)' % (' %s ' % x.op).join(map(self.expr, x.items))

    def x_cond(self, x):
        return '(%s ? %s : %s)' % (self.expr(x.test), self.expr(x.a), self.expr(x.b))

    def x_call(self, x):
        args = [self.expr(a) for a in x.args]
        if isinstance(x.fn, s.Member):
            return self.expr(x.fn) + '()'
        if x.fn.id in self.funcs:
            return self.own_call(x.fn.id, args)
        return self.calls[x.fn.id].format(*args)

    def own_call(self, name, args):
        return '%s(%s)' % (name, ', '.join(args))

    def x_fstr(self, x):
        out = self.quotes[0]
        for part in re.split(r'(\{\d+(?::F\d)?\})', x.text):
            m = re.fullmatch(r'\{(\d+)(?::F(\d))?\}', part)
            out += self.hole(self.expr(x.values[int(m[1])]), m[2]) if m else part
        return out + self.quotes[1]

    # -- statements, C style

    def block(self, stmts):
        self.depth += 1
        for x in stmts:
            self.statement(x)
        self.depth -= 1

    def statement(self, x):
        getattr(self, 's_' + type(x).__name__.lower())(x)

    def s_assign(self, x):
        if isinstance(x.target, s.Name) and x.target.id not in self.states and x.target.id not in self.known:
            self.known.add(x.target.id)
            return self.declare(x.target.id, x.type or ('float' if isinstance(x.value, s.Num) else None), self.expr(x.value))
        self.line('%s %s= %s;' % (self.expr(x.target), x.op, self.expr(x.value)))

    def s_if(self, x):
        for n, (test, body) in enumerate(x.arms):
            self.line('%s (%s) {' % ('if' if n == 0 else '} else if', self.expr(test)))
            self.block(body)
        if x.other:
            self.line('} else {')
            self.block(x.other)
        self.line('}')

    def s_while(self, x):
        self.line('while (%s) {' % self.expr(x.test))
        self.block(x.body)
        self.line('}')

    def s_repeat(self, x):
        count = self.expr(x.count)
        if not isinstance(x.count, s.Num):
            self.limits += 1
            self.declare('limit%d' % self.limits, 'int', count)
            count = 'limit%d' % self.limits
        self.known.add(x.name)
        self.line(self.counter % ((x.name,) * 2 + (count, x.name)))
        self.block(x.body)
        self.line('}')

    def s_when(self, x):
        if 'return' in analysis.exits(x.body + x.other):
            raise CannotWrite('return inside a function that is passed to when')
        self.line('%s(%s, () => {' % (self.names[0], self.expr(x.test)))
        self.block(x.body)
        if x.other:
            self.line('}, () => {')
            self.block(x.other)
        self.line('});')

    def s_after(self, x):
        self.line('%s(%s, () => {' % (self.names[1], self.expr(x.delay)))
        self.block(x.body)
        self.line('});')

    def s_do(self, x):
        self.line(self.expr(x.x) + ';')

    def s_return(self, x):
        self.line('return %s;' % self.expr(x.value) if x.value else 'return;')

    def s_break(self, x):
        self.line('break;')

    def s_continue(self, x):
        self.line('continue;')

    def write(self):
        for d in self.program:
            self.known = set()
            getattr(self, 'd_' + type(d).__name__.lower())(d)
        return '\n'.join(self.lines) + '\n'


class Python(Writer):
    calls = {'abs': 'abs({})', 'min': 'min({}, {})', 'max': 'max({}, {})', 'int': 'math.floor({})', 'str': 'str({})',
             'clamp': 'clamp({}, {}, {})', 'dot': 'Vector3.Dot({}, {})', 'print': 'print({})'}
    quotes = 'f"', '"'
    types = {'string': 'str'}

    def hole(self, value, digits):
        return '{%s%s}' % (value, ':.%sf' % digits if digits else '')

    def x_bool(self, x):
        return str(x.value)

    def x_unary(self, x):
        return '(%s(%s))' % ('not ' if x.op == '!' else '-', self.expr(x.x))

    def x_logic(self, x):
        return '(%s)' % (' and ' if x.op == '&&' else ' or ').join(map(self.expr, x.items))

    def x_cond(self, x):
        return '(%s if %s else %s)' % (self.expr(x.a), self.expr(x.test), self.expr(x.b))

    def x_vector(self, x):
        return 'Vector%d(%s)' % (len(x.items), ', '.join(map(self.expr, x.items)))

    def s_assign(self, x):
        note = ': ' + x.type if x.type and x.target.id not in self.states else ''
        self.line('%s%s %s= %s' % (self.expr(x.target), note, x.op, self.expr(x.value)))

    def suite(self, head, body):
        self.line(head)
        self.block(body)

    def s_if(self, x):
        for n, (test, body) in enumerate(x.arms):
            self.suite('%s %s:' % ('elif' if n else 'if', self.expr(test)), body)
        if x.other:
            self.suite('else:', x.other)

    def s_while(self, x):
        self.suite('while %s:' % self.expr(x.test), x.body)

    def s_repeat(self, x):
        self.suite('for %s in range(%s):' % (x.name, self.expr(x.count)), x.body)

    def s_when(self, x):
        self.suite('with when(%s):' % self.expr(x.test), x.body)
        if x.other:
            self.suite('with otherwise():', x.other)

    def s_after(self, x):
        self.suite('with after(%s):' % self.expr(x.delay), x.body)

    def s_do(self, x):
        self.line(self.expr(x.x))

    def s_return(self, x):
        self.line('return %s' % self.expr(x.value) if x.value else 'return')

    def s_break(self, x):
        self.line('break')

    def s_continue(self, x):
        self.line('continue')

    def write(self):
        self.line('import math\nfrom ult import *\n')
        return super().write()

    def d_use(self, d):
        self.line('%s = use("%s"%s)' % (d.name, d.path, ', ' + d.type if d.type else ''))

    def d_const(self, d):
        self.line('%s: Final = %s' % (d.name, self.expr(d.value)))

    def d_state(self, d):
        self.line({'float': '%s = 0.0', 'int': '%s: int = 0', 'bool': '%s = False', 'string': '%s = ""',
                   'vec3': '%s = Vector3(0, 0, 0)', 'vec2': '%s = Vector2(0, 0)'}[d.type] % d.name)

    def function(self, name, params, result, body):
        self.line('def %s(%s)%s:' % (name, ', '.join(params), ' -> ' + result if result else ''))
        self.depth += 1
        self.line('global ' + ', '.join(self.states))
        self.depth -= 1
        self.block(body)

    def d_func(self, d):
        ty = lambda t: {'vec3': 'Vector3'}.get(t, t)
        self.function(d.name, ['%s: %s' % (n, ty(t)) for n, t, _ in d.params], ty(d.type), d.body)

    def d_event(self, d):
        self.line('@on(%s, "%s")' % (d.target, d.kind))
        self.function('%s_%s' % (d.target, d.kind), [], None, d.body)


class JavaScript(Writer):
    calls = {'abs': 'Math.abs({})', 'min': 'Math.min({}, {})', 'max': 'Math.max({}, {})', 'int': 'Math.floor({})',
             'str': 'String({})', 'clamp': 'clamp({}, {}, {})', 'dot': 'Vector3.Dot({}, {})', 'print': 'console.log({})'}
    quotes, names, counter = ('`', '`'), ('when', 'after'), 'for (let %s = 0; %s < %s; %s++) {'

    def hole(self, value, digits):
        return '${%s}' % ('(%s).toFixed(%s)' % (value, digits) if digits else value)

    def x_vector(self, x):
        return 'new Vector%d(%s)' % (len(x.items), ', '.join(map(self.expr, x.items)))

    def x_binary(self, x):
        return '(%s %s %s)' % (self.expr(x.a), {'==': '===', '!=': '!=='}.get(x.op, x.op), self.expr(x.b))

    def declare(self, name, ty, value):
        self.line('%slet %s = %s;' % ('/** @type {int} */ ' if ty == 'int' else '', name, value))

    def d_use(self, d):
        self.line('const %s = use("%s"%s);' % (d.name, d.path, ', ' + d.type if d.type else ''))

    def d_const(self, d):
        self.line('const %s = %s;' % (d.name, self.expr(d.value)))

    def d_state(self, d):
        self.line({'float': 'let %s = 0;', 'int': '/** @type {int} */\nlet %s = 0;', 'bool': 'let %s = false;', 'string': 'let %s = "";',
                   'vec3': 'let %s = new Vector3(0, 0, 0);', 'vec2': 'let %s = new Vector2(0, 0);'}[d.type] % d.name)

    def d_func(self, d):
        self.known = {p[0] for p in d.params}
        ty = lambda t: {'float': 'number', 'vec3': 'Vector3', 'bool': 'boolean'}.get(t, t)
        self.line('/**%s%s */' % (''.join('\n * @param {%s} %s' % (ty(t), n) for n, t, _ in d.params),
                                  '\n * @returns {%s}' % ty(d.type) if d.type else ''))
        self.line('function %s(%s) {' % (d.name, ', '.join(p[0] for p in d.params)))
        self.block(d.body)
        self.line('}')

    def d_event(self, d):
        self.line('on(%s, "%s", () => {' % (d.target, d.kind))
        self.block(d.body)
        self.line('});')


class CSharp(Writer):
    calls = {'abs': 'Mathf.Abs({})', 'min': 'Mathf.Min({}, {})', 'max': 'Mathf.Max({}, {})', 'int': 'Mathf.FloorToInt({})',
             'str': '({}).ToString()', 'clamp': 'Mathf.Clamp({}, {}, {})', 'dot': 'Vector3.Dot({}, {})', 'print': 'Debug.Log({})'}
    quotes, names, counter = ('$"', '"'), ('When', 'After'), 'for (int %s = 0; %s < %s; %s++) {'
    types = {'vec3': 'Vector3', 'vec2': 'Vector2', None: 'var'}

    def hole(self, value, digits):
        return '{%s%s}' % (value, ':F' + digits if digits else '')

    def number(self, value, real):
        return value + 'f' if real else value

    def x_vector(self, x):
        return 'new Vector%d(%s)' % (len(x.items), ', '.join(map(self.expr, x.items)))

    def declare(self, name, ty, value):
        self.line('%s %s = %s;' % (self.types.get(ty, ty), name, value))

    def write(self):
        self.line('using UnityEngine;\npublic class Test : UltScript {')
        self.depth = 1
        super().write()
        self.depth = 0
        self.line('}')
        return '\n'.join(self.lines) + '\n'

    def d_use(self, d):
        self.line('[Use("%s")] %s %s;' % (d.path, d.type or 'GameObject', d.name))

    def d_const(self, d):
        self.line('const float %s = %sf;' % (d.name, self.expr(d.value).rstrip('f')))

    def d_state(self, d):
        self.line('%s %s;' % (self.types.get(d.type, d.type), d.name))

    def d_func(self, d):
        self.known = {p[0] for p in d.params}
        self.line('%s %s(%s) {' % (self.types.get(d.type, d.type) if d.type else 'void', d.name,
                                   ', '.join('%s %s' % (self.types.get(t, t), n) for n, t, _ in d.params)))
        self.block(d.body)
        self.line('}')

    def d_event(self, d):
        self.line('[On(nameof(%s), "%s")] void %s_%s() {' % (d.target, d.kind, d.target, d.kind))
        self.block(d.body)
        self.line('}')


class Rust(Writer):
    """Rust converts nothing by itself, so this writer works out the type of every expression."""

    names = 'when', 'after'
    types = {'vec3': 'Vector3', 'vec2': 'Vector2', 'float': 'f32', 'int': 'i32', 'string': 'String'}
    RESULTS = {'int': 'int', 'str': 'string', 'dot': 'float', 'clamp': 'float', 'print': None}

    def __init__(self, program):
        super().__init__(program)
        self.receiver = 0
        self.shared = {d.name: d.type for d in self.states.values()}
        self.shared.update({d.name: 'float' for d in program if isinstance(d, s.Const)})

    def find_types(self, d):
        self.vars = {**self.shared, **{n: t for n, t, _ in getattr(d, 'params', ())}}
        fixed, changed = set(self.vars), True
        while changed:                          # a local is a float when any value it gets is one
            changed = False
            for x in analysis.walk(getattr(d, 'body', [])):
                if isinstance(x, s.Repeat):
                    self.vars[x.name] = 'int'
                elif isinstance(x, s.Assign) and isinstance(x.target, s.Name) and x.target.id not in fixed:
                    name, ty = x.target.id, self.type(x.value)
                    ty = x.type or ('float' if ty == 'number' else ty)
                    if ty and self.vars.get(name) in (None, 'int') and self.vars.get(name) != ty:
                        self.vars[name] = ty
                        changed = True

    def type(self, x):
        """'number' is a whole number that fits both f32 and i32."""
        kind = type(x)
        if kind is s.Num:
            return 'number' if x.value == int(x.value) else 'float'
        if kind is s.Name:
            return self.vars.get(x.id)
        if kind in (s.Str, s.FStr):
            return 'string'
        if kind is s.Vector:
            return 'vec%d' % len(x.items)
        if kind is s.Member:
            return 'float'
        if kind is s.Unary:
            return 'bool' if x.op == '!' else self.type(x.x)
        if kind is s.Cond:
            return self.join(x.a, x.b)
        if kind is s.Binary:
            both = [self.type(x.a), self.type(x.b)]
            if x.op in ('==', '!=', '<', '>', '<=', '>='):
                return 'bool'
            special = [t for t in both if t in ('string', 'vec2', 'vec3')]
            return special[0] if special else 'float' if x.op == '/' else self.join(x.a, x.b)
        if kind is s.Call and isinstance(x.fn, s.Name):
            if x.fn.id in self.funcs:
                return self.funcs[x.fn.id].type
            return self.RESULTS[x.fn.id] if x.fn.id in self.RESULTS else self.join(*x.args)
        return 'bool'

    def join(self, *items):
        found = {self.type(i) for i in items}
        return next((t for t in ('float', 'int', 'number') if t in found), None) if found & {'float', 'int', 'number'} else found.pop()

    def expr(self, x, want=None):
        ty = self.type(x)
        want = want or ('float' if ty == 'number' else ty)
        if ty == 'int' and want == 'float':
            return '(%s as f32)' % self.expr(x, 'int')
        if want == 'int' and ty == 'float':
            raise CannotWrite('a fraction for a whole number')
        kind = type(x)
        if kind is s.Num:
            value = '%g' % x.value
            return value if want == 'int' else (value if '.' in value else value + '.0') + '_f32' * bool(self.receiver)
        if kind is s.Unary:
            return '%s(%s)' % (x.op, self.expr(x.x, want))
        if kind is s.Cond:
            return '(if %s { %s } else { %s })' % (self.expr(x.test), self.expr(x.a, want), self.expr(x.b, want))
        if kind is s.Binary:
            return self.binary(x, ty, want)
        if kind is s.Call and isinstance(x.fn, s.Name):
            return self.function_call(x, want)
        return super().expr(x)

    def binary(self, x, ty, want):
        a, b = self.type(x.a), self.type(x.b)
        if ty == 'string':
            return 'format!("{}{}", %s, %s)' % (self.expr(x.a), self.expr(x.b))
        if ty in ('vec2', 'vec3'):
            if 'float' not in (a, b) and 'int' not in (a, b) and 'number' not in (a, b) and x.op not in '+-':
                raise CannotWrite('a product of vectors')
            sides = [self.expr(i, 'float' if t in ('int', 'number') else None) for i, t in ((x.a, a), (x.b, b))]
        else:
            both = self.join(x.a, x.b) if ty == 'bool' else want
            both = 'float' if both == 'number' else both
            sides = [self.expr(x.a, both), self.expr(x.b, both)]
        return '(%s %s %s)' % (sides[0], x.op, sides[1])

    def function_call(self, x, want):
        name = x.fn.id
        if name in self.funcs:
            if self.calls_own(x.args):
                raise CannotWrite('self is borrowed twice')
            return 'self.%s(%s)' % (name, ', '.join(self.expr(a, p[1]) for a, p in zip(x.args, self.funcs[name].params)))
        if name == 'print':
            return 'println!("{}", %s)' % self.expr(x.args[0])
        if name == 'str':
            return '(%s).to_string()' % self.received(x.args[0], None)
        if name == 'dot':
            return 'Vector3::Dot(%s, %s)' % tuple(self.expr(a) for a in x.args)
        if name == 'int':
            return '((%s).floor() as i32)' % self.received(x.args[0], 'float')
        ty = 'float' if name == 'clamp' else want
        out = [self.received(x.args[0], ty)] + [self.expr(a, ty) for a in x.args[1:]]
        return '(%s).%s(%s)' % (out[0], name, ', '.join(out[1:]))

    def received(self, x, want):
        """The number that a method is called on needs its type written."""
        self.receiver += 1
        try:
            return self.expr(x, want)
        finally:
            self.receiver -= 1

    def x_name(self, x):
        out = 'self.' + x.id if x.id in self.states or x.id in ('go', 'other') else x.id
        return out + '.clone()' if self.vars.get(x.id) == 'string' else out

    def x_vector(self, x):
        return 'Vector%d::new(%s)' % (len(x.items), ', '.join(self.expr(i, 'float') for i in x.items))

    def x_str(self, x):
        return '"%s".to_string()' % x.value

    def s_assign(self, x):
        name = x.target.id if isinstance(x.target, s.Name) else None
        ty = self.type(x.target)
        value = self.expr(x.value, ty if ty in ('float', 'int') else None)
        if name and name not in self.states and name not in self.known:
            self.known.add(name)
            return self.declare(name, ty, value)
        target = self.expr(x.target).replace('.clone()', '')
        if ty == 'string' and x.op:
            return self.line('%s = format!("{}{}", %s, %s);' % (target, target, value))
        if x.op and self.calls_own(x.value):
            raise CannotWrite('self is borrowed twice')
        self.line('%s %s= %s;' % (target, x.op, value))

    def calls_own(self, x):
        return any(isinstance(n, s.Call) and isinstance(n.fn, s.Name) and n.fn.id in self.funcs for n in analysis.walk(x))

    def s_return(self, x):
        self.line('return %s;' % self.expr(x.value, self.result) if x.value else 'return;')

    def x_fstr(self, x):
        text = re.sub(r'\{\d+(?::F(\d))?\}', lambda m: '{:.%s}' % m[1] if m[1] else '{}', x.text)
        return 'format!("%s", %s)' % (text, ', '.join(map(self.expr, x.values)))

    def declare(self, name, ty, value):
        self.line('let mut %s%s = %s;' % (name, ': ' + self.types.get(ty, ty) if ty else '', value))

    def s_if(self, x):
        for n, (test, body) in enumerate(x.arms):
            self.line('%s %s {' % ('if' if n == 0 else '} else if', self.expr(test)))
            self.block(body)
        if x.other:
            self.line('} else {')
            self.block(x.other)
        self.line('}')

    def s_while(self, x):
        self.line('while %s {' % self.expr(x.test))
        self.block(x.body)
        self.line('}')

    def s_repeat(self, x):
        self.known.add(x.name)
        self.line('for %s in 0..%s {' % (x.name, self.expr(x.count, 'int')))
        self.block(x.body)
        self.line('}')

    def s_when(self, x):
        if 'return' in analysis.exits(x.body + x.other):
            raise CannotWrite('return inside a closure')
        self.line('when(%s, || {' % self.expr(x.test))
        self.block(x.body)
        if x.other:
            self.line('}).otherwise(|| {')
            self.block(x.other)
        self.line('});')

    def s_after(self, x):
        self.line('after(%s, || {' % self.expr(x.delay, 'float'))
        self.block(x.body)
        self.line('});')

    def write(self):
        consts = [d for d in self.program if isinstance(d, s.Const)]
        fields = [d for d in self.program if isinstance(d, (s.Use, s.State))]
        self.line('use ult::*;')
        for d in consts:
            self.line('const %s: f32 = %s;' % (d.name, self.expr(d.value, 'float')))
        self.line('#[derive(Script)]\nstruct Test {')
        self.depth = 1
        for d in fields:
            if isinstance(d, s.Use):
                self.line('#[object("%s")] %s: %s,' % (d.path, d.name, d.type or 'GameObject'))
            else:
                self.line('%s: %s,' % (d.name, self.types.get(d.type, d.type)))
        self.depth = 0
        self.line('}\nimpl Test {')
        self.depth = 1
        for d in self.program:
            self.known = {p[0] for p in getattr(d, 'params', ())}
            self.result = getattr(d, 'type', None)
            self.find_types(d)
            if isinstance(d, s.Func):
                self.line('fn %s(&mut self%s)%s {' % (d.name, ''.join(', mut %s: %s' % (n, self.types.get(t, t)) for n, t, _ in d.params),
                                                      ' -> ' + self.types.get(d.type, d.type) if d.type else ''))
            elif isinstance(d, s.Event):
                self.line('#[on(%s, %s)]\n    fn %s_%s(&mut self) {' % (d.target, d.kind, d.target, d.kind))
            else:
                continue
            self.block(d.body)
            self.line('}')
        self.depth = 0
        self.line('}')
        return '\n'.join(self.lines) + '\n'


WRITERS = {'python': Python, 'javascript': JavaScript, 'csharp': CSharp, 'rust': Rust}


def write(source, language):
    return WRITERS[language](s.parse(source)[0]).write()
