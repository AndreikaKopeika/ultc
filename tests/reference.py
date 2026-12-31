"""A direct interpreter of the language and a generator of random programs.

The interpreter walks the syntax tree the way a programmer reads it and knows nothing about
UltEvents. test_random.py runs the same program through it and through the compiler plus the
simulator; any difference is a compiler bug.
"""
import math
import random

from ultc import syntax as s
from ultc.builtins import f32
from ultc.sim import dot, format_text, text


class Unclear(Exception):
    """The program depends on rounding, so the two sides may rightly differ."""


class Leave(Exception):
    def __init__(self, kind, value=None):
        self.kind, self.value = kind, value


START = {'float': 0.0, 'int': 0, 'bool': False, 'vec3': (0.0, 0.0, 0.0), 'vec2': (0.0, 0.0), 'string': ''}


class Reference:
    def __init__(self, program):
        self.state, self.types, self.consts, self.funcs, self.events = {}, {}, {}, {}, {}
        self.latched, self.waiting, self.output, self.steps = {}, [], [], 0
        self.frames = [{}]
        for d in program:
            if isinstance(d, s.State):
                self.types[d.name] = d.type
                self.state[d.name] = self.fit(self.eval(d.value), d.type) if d.value else START[d.type]
            elif isinstance(d, s.Const):
                self.consts[d.name] = self.eval(d.value)
            elif isinstance(d, s.Func):
                self.funcs[d.name] = d
            elif isinstance(d, s.Event):
                self.events[d.target] = d.body

    def fit(self, v, ty):
        return float(v) if ty == 'float' and type(v) is int else int(v) if ty == 'int' and type(v) is float else v

    def fire(self, name):
        self.frames.append({})
        try:
            self.block(self.events[name])
        except Leave:
            pass
        finally:
            self.frames.pop()

    def run_waiting(self):
        now, self.waiting = self.waiting, []
        for body, frame in now:
            self.frames.append(frame)
            try:
                self.block(body)
            except Leave:
                pass
            finally:
                self.frames.pop()

    def block(self, stmts):
        for x in stmts:
            self.steps += 1
            if self.steps > 20000:
                raise Unclear('too long')
            self.statement(x)

    def statement(self, x):
        kind = type(x)
        if kind is s.Assign:
            v = self.eval(x.value) if not x.op else None
            if x.op:
                old = self.eval(x.target)
                v = self.binary(x.op, old, self.eval(x.value))
            self.assign(x.target, v)
        elif kind is s.If:
            for test, body in x.arms:
                if self.eval(test):
                    return self.block(body)
            self.block(x.other)
        elif kind is s.When:
            now, before = self.eval(x.test), self.latched.get(id(x), False)
            self.latched[id(x)] = now
            if now != before:
                self.block(x.body if now else x.other)
        elif kind is s.While:
            while self.eval(x.test) and self.turn(x.body):
                pass
        elif kind is s.Repeat:
            count, i = self.eval(x.count), 0
            frame = self.frames[-1]
            while i < count:
                frame[x.name] = i
                if not self.turn(x.body):
                    break
                i += 1
        elif kind is s.After:
            self.waiting.append((x.body, self.frames[-1]))
        elif kind is s.Return:
            raise Leave('return', x.value and self.eval(x.value))
        elif kind is s.Break:
            raise Leave('break')
        elif kind is s.Continue:
            raise Leave('continue')
        elif kind is s.Do:
            self.eval(x.x)

    def turn(self, body):
        self.steps += 1
        try:
            self.block(body)
        except Leave as e:
            if e.kind == 'return':
                raise
            return e.kind == 'continue'
        return True

    def assign(self, target, v):
        if isinstance(target, s.Member):
            old = self.eval(target.obj)
            i = 'xyz'.index(target.name)
            return self.assign(target.obj, old[:i] + (float(v),) + old[i + 1:])
        if target.id in self.state:
            self.state[target.id] = self.fit(v, self.types[target.id])
        else:
            self.frames[-1][target.id] = v

    def eval(self, x):
        kind = type(x)
        if kind is s.Num:
            return x.value
        if kind in (s.Str, s.Bool):
            return x.value
        if kind is s.Name:
            for table in (self.frames[-1], self.state, self.consts):
                if x.id in table:
                    return table[x.id]
            raise KeyError(x.id)
        if kind is s.Vector:
            return tuple(f32(float(self.eval(i))) for i in x.items)
        if kind is s.Member:
            return self.eval(x.obj)['xyz'.index(x.name)]
        if kind is s.Unary:
            v = self.eval(x.x)
            return not v if x.op == '!' else self.binary('*', v, -1.0) if isinstance(v, tuple) else -v
        if kind is s.Logic:
            return (all if x.op == '&&' else any)(self.eval(i) for i in x.items)
        if kind is s.Cond:
            return self.eval(x.a if self.eval(x.test) else x.b)
        if kind is s.Binary:
            return self.binary(x.op, self.eval(x.a), self.eval(x.b))
        if kind is s.FStr:
            return format_text(x.text, [self.eval(v) for v in x.values])
        if kind is s.Call:
            return self.call(x)
        raise NotImplementedError(kind)

    def binary(self, op, a, b):
        if op == '+' and (isinstance(a, str) or isinstance(b, str)):
            out = self.words(a) + self.words(b)
            if len(out) > 2000:
                raise Unclear('too long')
            return out
        if op in ('==', '!='):
            if isinstance(a, (int, float)) and not isinstance(a, bool):
                self.clear(a, b)
            return (a == b) == (op == '==')
        if op in ('<', '>', '<=', '>='):
            self.clear(a, b)
            return {'<': a < b, '>': a > b, '<=': a <= b, '>=': a >= b}[op]
        if isinstance(a, tuple) or isinstance(b, tuple):
            if not isinstance(a, tuple):
                a, b = b, a
            other = b if isinstance(b, tuple) else (b,) * len(a)
            return tuple(self.number(op, p, q) for p, q in zip(a, other))
        out = self.number(op, a, b)
        whole = op != '/' and a == int(a) and b == int(b) and int in (type(a), type(b))
        return int(out) if whole else out

    def words(self, v):
        if isinstance(v, float) and v != int(v):
            raise Unclear('digits of a fraction')
        return text(v)

    def number(self, op, a, b):
        if op == '/' and abs(b) < 1e-3:
            raise Unclear('division by zero')
        out = f32({'+': lambda: a + b, '-': lambda: a - b, '*': lambda: a * b, '/': lambda: a / b,
                   '%': lambda: a - math.floor(a / b) * b}[op]())
        if abs(out) > 1e5:
            raise Unclear('large numbers')
        return out

    def clear(self, a, b):
        if a != b and abs(a - b) < 1e-2:
            raise Unclear('the numbers are too close')

    def call(self, x):
        if isinstance(x.fn, s.Member):
            return self.fire(x.fn.obj.id)
        args = [self.eval(a) for a in x.args]
        name = x.fn.id
        if name in self.funcs:
            d = self.funcs[name]
            self.frames.append({p: self.fit(v, t) for (p, t, _), v in zip(d.params, args)})
            try:
                self.block(d.body)
            except Leave as e:
                return e.value
            finally:
                self.frames.pop()
            return None
        if name == 'print':
            self.output.append(self.words(args[0]))
            return None
        if name == 'int' and args[0] != int(args[0]) and abs(args[0] - round(args[0])) < 1e-2:
            raise Unclear('rounding')
        return {'abs': abs, 'min': min, 'max': max, 'int': lambda v: int(v // 1), 'float': float, 'str': self.words,
                'clamp': lambda v, lo, hi: lo if v < lo else hi if v > hi else v,
                'dot': lambda a, b: self.number('+', f32(dot(a, b)), 0.0)}[name](*args)


class Generator:
    """Writes a random program. Everything it writes is valid and terminates."""

    def __init__(self, seed):
        self.r = random.Random(seed)
        self.lines = []
        self.n = 0
        self.state = {'float': ['a', 'b', 'c'], 'int': ['i', 'j'], 'bool': ['f', 'g'], 'vec3': ['v', 'w'], 'vec2': ['p'],
                      'string': ['t']}
        self.scopes = [{}]
        self.state['float'] += ['k', 'm']           # changed by whole() only
        self.funcs, self.counters = [], {'k', 'm'}
        self.in_func = self.in_loop = False
        self.returns = None

    def pick(self, *items):
        return self.r.choice(items)

    def names(self, ty):
        out = list(self.state[ty])
        for scope in self.scopes:
            out += [n for n, t in scope.items() if t == ty] * 2
        return out

    def number(self):
        return self.pick('0', '1', '2', '3', '0.5', '4', '-1', '-2', '7', '0.25', '10')

    def expr(self, ty, depth=2):
        r = self.r
        if depth <= 0 or r.random() < 0.2:
            if ty in ('float', 'int') and r.random() < 0.4:
                return self.number() if ty == 'float' else self.pick('0', '1', '2', '3', '5', '-1')
            if ty == 'string' and r.random() < 0.5:
                return self.pick('"x"', '"{ok}"', '""', '"y z"')
            if ty == 'bool' and r.random() < 0.1:
                return self.pick('true', 'false')
            if ty in ('vec3', 'vec2') and r.random() < 0.4:
                return '(%s)' % ', '.join(self.number() for _ in range(int(ty[3])))
            return r.choice(self.names(ty))
        sub = lambda t: self.expr(t, depth - 1)
        calls = [f for f in self.funcs if f[2] == ty]
        if calls and r.random() < 0.15:
            name, params, _ = r.choice(calls)
            return '%s(%s)' % (name, ', '.join(self.expr(t, 1) for t in params))
        if r.random() < 0.1:
            return '(%s if %s else %s)' % (sub(ty), sub('bool'), sub(ty))
        if ty == 'float':
            return self.pick(lambda: '(%s %s %s)' % (sub('float'), self.pick('+', '-', '*'), sub(self.pick('float', 'float', 'int'))),
                             lambda: '(%s / %s)' % (sub('float'), self.pick('2', '4', '3', '0.5', '(1 + abs(%s))' % sub('float'))),
                             lambda: '-(%s)' % sub('float'), lambda: 'abs(%s)' % sub('float'),
                             lambda: '%s(%s, %s)' % (self.pick('min', 'max'), sub('float'), sub('float')),
                             lambda: 'clamp(%s, %s, %s)' % (sub('float'), self.pick('0', '-2'), self.pick('1', '5')),
                             lambda: 'dot(%s, %s)' % (sub('vec3'), sub('vec3')),
                             lambda: '%s.%s' % (self.r.choice(self.names('vec3')), self.pick('x', 'y', 'z')))()
        if ty == 'int':
            return self.pick(lambda: '(%s %s %s)' % (sub('int'), self.pick('+', '-', '*'), sub('int')),
                             lambda: 'int(%s)' % sub('float'))()
        if ty == 'bool':
            kind = self.pick('float', 'float', 'int')
            return self.pick(lambda: '(%s %s %s)' % (sub(kind), self.pick('<', '>', '<=', '>=', '==', '!='), sub(kind)),
                             lambda: '(%s)' % (self.pick(' && ', ' || ').join('(%s)' % sub('bool') for _ in range(self.r.randint(2, 4)))),
                             lambda: '!(%s)' % sub('bool'),
                             lambda: '((%s) %s (%s))' % (sub('bool'), self.pick('==', '!='), sub('bool')))()
        if ty == 'string':
            return self.pick(lambda: '(%s + %s)' % (sub('string'), sub(self.pick('string', 'int', 'bool'))),
                             lambda: 'f"<{%s}|{%s:F1}>"' % (self.r.choice(self.names('int')), self.r.choice(self.names('int'))),
                             lambda: 'str(%s)' % sub('int'))()
        n = int(ty[3])
        return self.pick(lambda: '(%s %s %s)' % (sub(ty), self.pick('+', '-'), sub(ty)),
                         lambda: '(%s * %s)' % (sub(ty), sub('float')), lambda: '-(%s)' % sub(ty),
                         lambda: '(%s)' % ', '.join(sub('float') for _ in range(n)))()

    def emit(self, indent, line):
        self.lines.append('    ' * indent + line)

    def body(self, indent, depth, least=1):
        self.scopes.append({})
        for _ in range(self.r.randint(least, 4)):
            self.statement(indent, depth)
        self.scopes.pop()

    def fresh(self, stem):
        self.n += 1
        return '%s%d' % (stem, self.n)

    def statement(self, indent, depth):
        r = self.r
        if r.random() < 0.22:
            return self.pick(self.whole, self.whole, self.cases, self.halves, self.used_in_one_arm, self.sizes, self.words)(indent, depth)
        kind = r.random()
        if depth > 0 and kind < 0.22:
            self.emit(indent, 'if %s:' % self.expr('bool'))
            self.body(indent + 1, depth - 1)
            if r.random() < 0.3:
                self.emit(indent, 'elif %s:' % self.expr('bool'))
                self.body(indent + 1, depth - 1)
            if r.random() < 0.5:
                self.emit(indent, 'else:')
                self.body(indent + 1, depth - 1)
        elif depth > 0 and kind < 0.30:
            loop, self.in_loop = self.in_loop, True
            name = self.fresh('n')
            if r.random() < 0.6:
                self.emit(indent, 'repeat %s %s:' % (name, self.pick('2', '3', '5', 'abs(i) % 4')))
                self.scopes.append({name: 'int'})
                self.counters.add(name)
                self.body(indent + 1, depth - 1)
                self.scopes.pop()
            else:
                self.emit(indent, '%s = 0' % name)
                self.scopes[-1][name] = 'float'
                self.emit(indent, 'while %s < %s:' % (name, self.pick('3', '4')))
                self.emit(indent + 1, '%s += 1' % name)
                hidden = self.scopes[-1].pop(name)
                self.body(indent + 1, depth - 1)
                self.scopes[-1][name] = hidden
            self.in_loop = loop
        elif depth > 0 and kind < 0.35 and not self.in_func and not self.in_loop:
            self.emit(indent, 'when %s:' % self.expr('bool'))
            self.body(indent + 1, depth - 1)
            if r.random() < 0.5:
                self.emit(indent, 'else:')
                self.body(indent + 1, depth - 1)
        elif kind < 0.38 and self.in_loop:
            self.emit(indent, 'if %s:' % self.expr('bool', 1))
            self.emit(indent + 1, self.pick('break', 'continue'))
        elif kind < 0.41 and self.returns is None:
            self.emit(indent, 'if %s:' % self.expr('bool', 1))
            self.emit(indent + 1, 'return')
        elif kind < 0.44 and not self.in_func and not self.in_loop:
            self.emit(indent, 'call other')
        elif kind < 0.47:
            self.emit(indent, 'print(%s)' % self.expr(self.pick('string', 'int')))
        elif kind < 0.65:
            ty = self.pick('float', 'int', 'bool', 'vec3', 'string')
            name = self.fresh('x')
            self.emit(indent, '%s = %s' % (name, self.expr(ty)) if ty not in ('int', 'float') or r.random() < 0.0
                      else '%s: %s = %s' % (name, ty, self.expr(ty)))
            self.scopes[-1][name] = ty
        elif kind < 0.72:
            self.emit(indent, '%s.%s = %s' % (self.pick('v', 'w'), self.pick('x', 'y', 'z'), self.expr('float')))
        elif kind < 0.85:
            ty = self.pick('float', 'float', 'int', 'vec3', 'string')
            self.emit(indent, '%s %s %s' % (r.choice([n for n in self.names(ty) if n not in self.counters]), '+=' if ty == 'string' else self.pick('+=', '-='), self.expr(ty)))
        else:
            ty = self.pick('float', 'int', 'bool', 'vec3', 'vec2', 'string')
            self.emit(indent, '%s = %s' % (r.choice([n for n in self.names(ty) if n not in self.counters]), self.expr(ty)))

    # what the optimizer looks for

    def whole(self, indent, depth):
        """Counters; m is given a fraction in some programs."""
        name = self.pick('k', 'm')
        change = self.pick('+= 1', '-= 1', '= 0', '= k * 2 - 3', '+= 4', '= (k + 1 if %s else 0)' % self.expr('bool', 1))
        self.emit(indent, '%s %s' % (name, '+= 0.5' if name == 'm' and self.fraction else change))
        if depth > 0:
            self.emit(indent, 'if %s %s %s:' % (self.pick('k', 'm'), self.pick('==', '!=', '<', '>', '<=', '>='),
                                                self.pick('0', '1', '2', '3', '2.5', '-1', 'k', 'm')))
            self.body(indent + 1, depth - 1)

    def cases(self, indent, depth):
        if depth <= 0:
            return self.whole(indent, 0)
        ty = self.pick('int', 'float', 'string')
        subject = self.pick('i', 'j') if ty == 'int' else self.pick('k', 'm') if ty == 'float' else 't'
        values = ['"x"', '""', '"y z"'] if ty == 'string' else ['0', '1', '2', '3', '-1']
        self.r.shuffle(values)
        for n, value in enumerate(values[:self.r.randint(2, 4)]):
            sign = '==' if ty == 'string' or self.r.random() < 0.7 else self.pick('>', '>=', '<', '<=')
            self.emit(indent, '%s %s %s %s:' % ('elif' if n else 'if', subject, sign, value))
            self.body(indent + 1, depth - 1)
            if self.r.random() < 0.4:
                self.emit(indent + 1, '%s = 0' % self.pick('k', 'm'))
        if self.r.random() < 0.5:
            self.emit(indent, 'else:')
            self.body(indent + 1, depth - 1)

    def sizes(self, indent, depth):
        self.emit(indent, '%s = abs(%s) %s %s' % (self.pick('f', 'g'), self.pick('a - b', 'b - c', 'a', 'a * 2 - c', 'v.y', 'a + 1.5'),
                                                  self.pick('<', '>', '<=', '>='), self.pick('0.5', '2', '0', '1', 'c')))
        if depth > 0:                   # one arm sets what the other one computes
            names = self.r.sample(['a', 'b', 'c'], self.r.randint(1, 2))
            arms = [['%s = %s' % (n, self.expr('float', 1)) for n in names], ['%s = %s' % (n, self.number()) for n in names]]
            self.r.shuffle(arms)
            for word, arm in zip(('if %s:' % self.pick('f', 'g', '%s > 1' % names[0], self.expr('bool', 1)), 'else:'), arms):
                self.emit(indent, word)
                for line in arm:
                    self.emit(indent + 1, line)

    def words(self, indent, depth):
        parts = [self.pick('t', 'str(i)', '"{{"', 'f"{i:F1}, {j}"', 'f"[{f}] {i:F2}"', '"-"', 'f"<{j:F1}|{t}>"', 'f"{i}{j}{g}"') for _ in range(self.r.randint(2, 6))]
        self.emit(indent, 'print("" + %s)' % ' + '.join(parts))

    def halves(self, indent, depth):
        parts = [self.pick(('f = true', 'f = false'), ('g = false', 'g = true'), ('a = 1', 'a = 0'), ('b += 2', 'b += 0.5'),
                           ('v = (1, 0, 2)', 'v = (0, 0, -1)'), ('i = 3', 'i = 4')) for _ in range(self.r.randint(1, 2))]
        self.emit(indent, 'if %s:' % self.expr('bool'))
        for yes, _ in parts:
            self.emit(indent + 1, yes)
        self.emit(indent, 'else:')
        for _, no in parts:
            self.emit(indent + 1, no)

    def used_in_one_arm(self, indent, depth):
        ty, name = self.pick('float', 'vec3'), self.fresh('y')
        self.emit(indent, '%s = %s' % (name, self.expr(ty) if ty == 'vec3' else 'a * 0.5 + ' + self.expr(ty)))
        between = self.r.random()
        if between < 0.3:
            self.emit(indent, 'a += 1' if ty == 'float' else 'v.x += 1')
        elif between < 0.45 and not self.in_func and not self.in_loop:
            self.emit(indent, 'call other')
        self.emit(indent, 'if %s:' % self.expr('bool', 1))
        if self.r.random() < 0.3:
            self.emit(indent + 1, 'a -= 1' if ty == 'float' else 'v.y -= 1')
        self.emit(indent + 1, 'c = %s' % name if ty == 'float' else 'w = %s' % name)
        if self.r.random() < 0.3:
            self.emit(indent, 'if %s:' % self.expr('bool', 1))
            self.emit(indent + 1, 'b = %s * 2' % name if ty == 'float' else 'w = %s * 2' % name)

    def program(self):
        r = self.r
        self.fraction = r.random() < 0.4
        self.lines += ['use go "Go"', 'use other "Other" UltEventHolder', 'const K = 1.5']
        for ty, names in self.state.items():
            word = {'float': 'var %s', 'vec3': 'vec %s', 'bool': 'flag %s'}.get(ty, 'var %%s: %s' % ty)
            self.lines += [word % n for n in names]
        for _ in range(r.randint(0, 2)):
            name, params, ret = self.fresh('fn'), [self.pick('float', 'int', 'bool', 'vec3') for _ in range(r.randint(0, 2))], \
                self.pick('float', 'bool', 'vec3', None)
            self.emit(0, 'func %s(%s)%s:' % (name, ', '.join('q%d: %s' % (i, t) for i, t in enumerate(params)),
                                            ' -> ' + ret if ret else ''))
            self.scopes = [{'q%d' % i: t for i, t in enumerate(params)}]
            self.in_func, self.returns = True, ret
            for _ in range(r.randint(1, 3)):
                self.statement(1, 1)
            if ret:
                if r.random() < 0.4:
                    self.emit(1, 'if %s:' % self.expr('bool', 1))
                    self.emit(2, 'return %s' % self.expr(ret, 1))
                self.emit(1, 'return %s' % self.expr(ret, 1))
            self.funcs.append((name, params, ret or 'none'))
        self.in_func, self.returns = False, None
        for event, least in (('other holder', 1), ('go fixed', 3)):
            self.emit(0, 'event %s:' % event)
            self.scopes = [{}]
            if event.startswith('other'):
                self.in_func = True             # keeps it from calling itself
            for _ in range(r.randint(least, 6)):
                self.statement(1, 2)
            for name, params, ret in self.funcs:
                if ret == 'none' and r.random() < 0.7:
                    self.emit(1, '%s(%s)' % (name, ', '.join(self.expr(t, 1) for t in params)))
            if r.random() < 0.3 and not self.in_func:
                self.emit(1, 'after 1:')
                self.in_func = True
                self.body(2, 1)
            self.in_func = False
        return '\n'.join(self.lines) + '\n'
