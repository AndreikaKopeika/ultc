"""Python -> syntax tree."""
import ast

from ..syntax import (After, Assign, Binary, Block, Bool, Break, Call, Cast, Cond, Const, Continue, Do, Event, Func, If,
                      Index, Logic, Member, Name, Null, Num, Pass, Prefab, Return, State, Static, Str, TypeOf, UltError,
                      Unary, Use, Vector, When, While)
from .common import (CONSTRUCTORS, Text, bits, call, counted, fail, free_name, literal_type, math_call, num,
                     one_of, same, simple, spaced, twice, variadic, whole_part)

OPS = {ast.Add: '+', ast.Sub: '-', ast.Mult: '*', ast.Div: '/', ast.Mod: '%'}
BIT_OPS = {ast.LShift: '<<', ast.RShift: '>>', ast.BitOr: '|', ast.BitAnd: '&', ast.BitXor: '^'}
COMPARE = {ast.Eq: '==', ast.NotEq: '!=', ast.Lt: '<', ast.LtE: '<=', ast.Gt: '>', ast.GtE: '>=', ast.Is: '==', ast.IsNot: '!='}
TYPES = {'str': 'string', 'None': 'void', 'object': 'object'}
MODULES = ('math', 'random')
CONSTANTS = {'pi': 'PI', 'inf': 'MAXFLOAT'}
STATEMENTS = {ast.Try: 'try', ast.Raise: 'raise', ast.Assert: 'assert', ast.Delete: 'del', ast.Nonlocal: 'nonlocal',
              ast.ClassDef: 'class', ast.FunctionDef: 'a function inside a function', ast.Lambda: 'lambda'}
WRAPPERS = ('use', 'expose', 'extern', 'const')


class Python:
    def __init__(self, text):
        self.lines = text.splitlines()
        self.errors, self.out = [], []
        self.modules, self.imported = {}, {}
        self.types = {}             # module-level name -> type, as far as it is known
        self.funcs = {}
        self.written = set()        # module variables that some function changes
        self.names, self.globals = {}, set()
        self.temps = 0
        try:
            self.tree = ast.parse(text)
        except SyntaxError as e:
            self.tree = None
            self.errors.append(UltError(e.msg, (e.lineno or 1, e.offset or 1)))

    def pos(self, n):
        line = self.lines[n.lineno - 1] if n.lineno <= len(self.lines) else ''
        return n.lineno, len(line.encode('utf-8')[:n.col_offset].decode('utf-8', 'ignore')) + 1

    def program(self):
        body = self.tree.body if self.tree else []
        for n in ast.walk(self.tree or ast.Module([], [])):
            if isinstance(n, ast.Global):
                self.written.update(n.names)
        self.funcs = {n.name: n for n in body if isinstance(n, ast.FunctionDef)}
        for n in sorted(body, key=lambda n: isinstance(n, ast.FunctionDef)):
            try:
                self.top(n)
            except UltError as e:
                self.errors.append(e)
        return self.out

    # -- the module

    def top(self, n):
        pos = self.pos(n)
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            return self.imports(n)
        if isinstance(n, ast.FunctionDef):
            return self.function(n)
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            if len(targets) != 1 or not isinstance(targets[0], ast.Name):
                fail('declare one name per line here', pos)
            return self.variable(targets[0].id, getattr(n, 'annotation', None), n.value, pos)
        if isinstance(n, ast.Expr):
            if isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                return None
            if isinstance(n.value, ast.Call) and self.plain(n.value.func) == 'prefab':
                return self.out.append(Prefab(pos, self.text_argument(n.value, 0, 'the prefab path')))
        if isinstance(n, ast.Pass):
            return None
        fail('only declarations and functions belong at the top level; put this inside an @on(...) function', pos)

    def imports(self, n):
        for a in n.names:
            module = getattr(n, 'module', None)
            if isinstance(n, ast.Import):
                if a.name not in MODULES + ('ult',):
                    fail('module %r does not exist in the game; only math and random are translated' % a.name, self.pos(n))
                self.modules[a.asname or a.name] = a.name
            elif module in MODULES:
                self.imported[a.asname or a.name] = module, a.name
            elif module not in ('ult', '__future__', 'typing'):
                fail('module %r does not exist in the game; only math and random are translated' % module, self.pos(n))

    @staticmethod
    def plain(x):
        return x.id if isinstance(x, ast.Name) else ''

    def text_argument(self, c, i, what):
        if i < len(c.args) and isinstance(c.args[i], ast.Constant) and isinstance(c.args[i].value, str):
            return c.args[i].value
        fail('expected %s in quotes' % what, self.pos(c))

    def variable(self, name, annotation, value, pos):
        kind = self.plain(value.func) if isinstance(value, ast.Call) else ''
        if kind in WRAPPERS and (kind in self.funcs or not value.args):
            fail('%s() needs a value' % kind, pos)
        if kind == 'use':
            ty = self.type(value.args[1]) if len(value.args) > 1 else ''
            self.types[name] = ty or 'GameObject'
            return self.out.append(Use(pos, name, self.text_argument(value, 0, 'the object path'), ty))
        if kind == 'extern':
            return self.out.append(Static(pos, name, self.text_argument(value, 0, 'an assembly-qualified type name')))
        final = annotation is not None and self.plain(annotation) == 'Final'
        if final:
            annotation = None
        x = self.expr(value.args[0] if kind in WRAPPERS else value) if value is not None else None
        ty = self.type(annotation) if annotation is not None else None
        if kind in ('expose', 'const') or final:
            self.types[name] = ty or literal_type(x, self.types)
            return self.out.append(Const(pos, name, x, kind == 'expose'))
        empty = x is None or isinstance(x, Null)
        ty = ty or None if empty else ty or literal_type(x, self.types)
        if ty is None:
            fail('write the type of %r: %s: <type> = ...' % (name, name), pos)
        self.types[name] = ty
        if name not in self.written and not empty and ty != 'int':
            self.out.append(Const(pos, name, x, False))
        else:
            self.out.append(State(pos, name, ty, None if empty else x))

    def type(self, a):
        """A type written as an annotation or passed as an argument."""
        if isinstance(a, ast.Constant):
            if a.value is None:
                return 'void'
            if isinstance(a.value, str):
                return self.type(ast.parse(a.value, mode='eval').body)
        if isinstance(a, ast.Name):
            return TYPES.get(a.id, a.id)
        if isinstance(a, ast.Attribute):
            return '%s.%s' % (self.type(a.value), a.attr)
        if isinstance(a, ast.BinOp) and isinstance(a.op, ast.BitOr):
            sides = [self.type(s) for s in (a.left, a.right)]
            sides = [s for s in sides if s != 'void']
            if len(sides) == 1:
                return sides[0]
        if isinstance(a, ast.Subscript):
            if self.plain(a.value) == 'Optional':
                return self.type(a.slice)
            if self.plain(a.value) in ('list', 'List'):
                return self.type(a.slice) + '[]'
        fail('this is not a type', self.pos(a))

    def function(self, n):
        pos = self.pos(n)
        args = n.args
        if args.vararg or args.kwarg or args.kwonlyargs or args.posonlyargs:
            fail('a function takes plain parameters only', pos)
        events = []
        for d in n.decorator_list:
            if not isinstance(d, ast.Call) or self.plain(d.func) != 'on' or len(d.args) != 2:
                fail('the only decorator is @on(target, "event")', self.pos(d))
            target = self.plain(d.args[0])
            if not target:
                fail('@on needs a name declared with use()', self.pos(d))
            events.append((self.pos(d), target, self.text_argument(d, 1, 'the event')))
        for where, target, kind in events:
            self.out.append(Event(where, target, kind, self.body(n, True)))
        if not events:
            params = []
            defaults = [None] * (len(args.args) - len(args.defaults)) + args.defaults
            for a, d in zip(args.args, defaults):
                ty = self.type(a.annotation) if a.annotation is not None else 'auto'
                params.append((self.param(a.arg), ty, None if d is None else self.expr(d)))
            body = self.body(n, False)
            self.out.append(Func(pos, n.name, params, self.type(n.returns) if n.returns is not None else None, body))

    def param(self, name):
        return free_name(name, set(self.types) | set(self.funcs))

    def body(self, n, event):
        self.globals = {g for s in ast.walk(n) if isinstance(s, ast.Global) for g in s.names}
        self.names = {a.arg: 'param%d' % i if event else self.param(a.arg) for i, a in enumerate(n.args.args)}
        for g in self.globals:
            if g not in self.types:
                fail('%r is declared global but the file has no such variable' % g, self.pos(n))
        return self.block(n.body)

    # -- statements

    def block(self, stmts):
        out, i = [], 0
        while i < len(stmts):
            s = stmts[i]
            i += 1
            if isinstance(s, ast.With) and self.plain(getattr(s.items[0].context_expr, 'func', None)) == 'when':
                other = []
                if i < len(stmts) and isinstance(stmts[i], ast.With) and \
                        self.plain(getattr(stmts[i].items[0].context_expr, 'func', None)) == 'otherwise':
                    other = self.block(stmts[i].body)
                    i += 1
                out.append(When(self.pos(s), self.only_argument(s), self.block(s.body), other))
                continue
            made = self.statement(s)
            out += made if isinstance(made, list) else [made]
        return out or [Pass((0, 0))]

    def only_argument(self, s):
        c = s.items[0].context_expr
        if len(s.items) != 1 or s.items[0].optional_vars or len(c.args) != 1:
            fail('write it as: with %s(...):' % self.plain(c.func), self.pos(s))
        return self.expr(c.args[0])

    def statement(self, s):
        pos = self.pos(s)
        if isinstance(s, ast.Expr):
            if isinstance(s.value, ast.Constant):
                return []
            return Do(pos, self.expr(s.value))
        if isinstance(s, ast.Assign):
            return self.assignment(s, pos)
        if isinstance(s, ast.AnnAssign):
            if s.value is None:
                return []
            return Assign(pos, self.target(s.target), '', self.expr(s.value), self.type(s.annotation))
        if isinstance(s, ast.AugAssign):
            target = self.target(s.target, True)
            if type(s.op) in OPS and not isinstance(s.op, ast.Mod):
                return Assign(pos, target, OPS[type(s.op)], self.expr(s.value), None)
            return Assign(pos, target, '', self.binary(s.op, twice(same(target), 'this operator'), self.expr(s.value), pos), None)
        if isinstance(s, ast.If):
            arms, other = [(self.expr(s.test), self.block(s.body))], s.orelse
            while len(other) == 1 and isinstance(other[0], ast.If):
                arms.append((self.expr(other[0].test), self.block(other[0].body)))
                other = other[0].orelse
            return If(pos, arms, self.block(other) if other else [])
        if isinstance(s, ast.While):
            if s.orelse:
                fail('while ... else is not supported', pos)
            return While(pos, self.expr(s.test), self.block(s.body))
        if isinstance(s, ast.For):
            return self.loop(s, pos)
        if isinstance(s, ast.With):
            if self.plain(getattr(s.items[0].context_expr, 'func', None)) == 'after':
                return After(pos, self.only_argument(s), self.block(s.body))
            fail('"with" is only used for after(seconds), when(condition) and otherwise() right after when', pos)
        if isinstance(s, ast.Match):
            return self.match(s, pos)
        if isinstance(s, ast.Return):
            empty = s.value is None or isinstance(s.value, ast.Constant) and s.value.value is None
            return Return(pos, None if empty else self.expr(s.value))
        if isinstance(s, (ast.Break, ast.Continue, ast.Pass)):
            return {ast.Break: Break, ast.Continue: Continue, ast.Pass: Pass}[type(s)](pos)
        if isinstance(s, ast.Global):
            return []
        fail('%s cannot be translated: UltEvents has nothing like it' % STATEMENTS.get(type(s), type(s).__name__.lower()), pos)

    def target(self, t, reads=False):
        if isinstance(t, ast.Name):
            if t.id in self.types and t.id not in self.globals and t.id not in self.names:
                fail('add "global %s" to this function; without it Python makes a new local variable' % t.id, self.pos(t))
            if t.id in self.funcs:
                fail('%r is a function' % t.id, self.pos(t))
            return Name(self.pos(t), self.names.setdefault(t.id, free_name(t.id, ())) if t.id not in self.globals else t.id)
        if isinstance(t, (ast.Attribute, ast.Subscript)):
            return self.expr(t)
        fail('this cannot be assigned', self.pos(t))

    def assignment(self, s, pos):
        first = s.targets[0]
        if len(s.targets) == 1 and isinstance(first, ast.Tuple):
            values = s.value.elts if isinstance(s.value, ast.Tuple) else ()
            if len(values) != len(first.elts):
                fail('both sides need the same number of values', pos)
            out, held = [], []
            for v in values:
                held.append(self.temp(pos))
                out.append(Assign(pos, held[-1], '', self.expr(v), None))
            return out + [Assign(pos, self.target(t), '', same(h), None) for t, h in zip(first.elts, held)]
        if len(s.targets) == 1:
            value = self.expr(s.value)
            return Assign(pos, self.target(first), '', value, None)
        held = self.temp(pos)
        return [Assign(pos, held, '', self.expr(s.value), None)] + [
            Assign(pos, self.target(t), '', same(held), None) for t in s.targets]

    def temp(self, pos):
        self.temps += 1
        return Name(pos, 'temp%d' % self.temps)

    def loop(self, s, pos):
        r = s.iter
        if s.orelse:
            fail('for ... else is not supported', pos)
        if not (isinstance(r, ast.Call) and self.plain(r.func) == 'range' and isinstance(s.target, ast.Name) and r.args):
            fail('a loop goes over range(...); lists cannot be kept in the game', pos)
        if s.target.id in self.types:
            fail('the counter needs a name that is not used at the top of the file', pos)
        args = [self.expr(a) for a in r.args]
        first, last = (num(pos, 0), args[0]) if len(args) == 1 else args[:2]
        step = 1
        if len(args) == 3:
            value = args[2].x if isinstance(args[2], Unary) and args[2].op == '-' else args[2]
            if not isinstance(value, Num) or not value.value:
                fail('the step has to be a number', pos)
            step = -value.value if value is not args[2] else value.value
        name = self.names.setdefault(s.target.id, free_name(s.target.id, ()))
        writes = any(isinstance(n, ast.Name) and n.id == s.target.id and isinstance(n.ctx, ast.Store)
                     for b in s.body for n in ast.walk(b))
        return counted(pos, name, first, last, step, self.block(s.body), writes)

    def match(self, s, pos):
        subject, before = self.expr(s.subject), []
        if not simple(subject):
            held = self.temp(pos)
            before.append(Assign(pos, held, '', subject, None))
            subject = held
        arms, other = [], []
        for c in s.cases:
            test = self.pattern(c.pattern, subject)
            if c.guard is not None:
                guard = self.expr(c.guard)
                test = guard if test is None else Logic(self.pos(c.guard), '&&', [test, guard])
            body = self.block(c.body)
            if test is None:
                other = body
                break
            arms.append((test, body))
        return before + ([If(pos, arms, other)] if arms else [Block(pos, other)])

    def pattern(self, p, subject):
        where = self.pos(p)
        if isinstance(p, ast.MatchAs) and p.pattern is None and p.name is None:
            return None
        options = p.patterns if isinstance(p, ast.MatchOr) else [p]
        out = []
        for o in options:
            if isinstance(o, ast.MatchValue):
                out.append(self.expr(o.value))
            elif isinstance(o, ast.MatchSingleton):
                out.append(Null(where) if o.value is None else Bool(where, o.value))
            else:
                fail('a case is a value, several values joined with |, or _', where)
        return one_of(where, subject, out)

    # -- expressions

    def expr(self, x):
        pos = self.pos(x)
        if isinstance(x, ast.Constant):
            v = x.value
            if isinstance(v, bool):
                return Bool(pos, v)
            if isinstance(v, (int, float)):
                return num(pos, v)
            if isinstance(v, str):
                return Str(pos, v)
            if v is None:
                return Null(pos)
        elif isinstance(x, ast.Name):
            if x.id in self.imported:
                return self.module_value(*self.imported[x.id], pos)
            return Name(pos, self.names.get(x.id, x.id) if x.id not in self.globals else x.id)
        elif isinstance(x, ast.Attribute):
            if self.plain(x.value) in self.modules:
                return self.module_value(self.modules[x.value.id], x.attr, pos)
            return Member(pos, self.expr(x.value), x.attr)
        elif isinstance(x, ast.Subscript):
            return Index(pos, self.expr(x.value), self.expr(x.slice))
        elif isinstance(x, ast.Tuple):
            if len(x.elts) not in (2, 3):
                fail('a tuple is a vector here and has 2 or 3 numbers', pos)
            return Vector(pos, [self.expr(e) for e in x.elts])
        elif isinstance(x, ast.UnaryOp):
            v = self.expr(x.operand)
            if isinstance(x.op, ast.UAdd):
                return v
            if isinstance(x.op, (ast.Not, ast.USub)):
                return Unary(pos, '!' if isinstance(x.op, ast.Not) else '-', v)
        elif isinstance(x, ast.BinOp):
            return self.binary(x.op, self.expr(x.left), self.expr(x.right), pos)
        elif isinstance(x, ast.BoolOp):
            return Logic(pos, '&&' if isinstance(x.op, ast.And) else '||', [self.expr(v) for v in x.values])
        elif isinstance(x, ast.IfExp):
            return Cond(pos, self.expr(x.test), self.expr(x.body), self.expr(x.orelse))
        elif isinstance(x, ast.Compare):
            return self.compare(x, pos)
        elif isinstance(x, ast.JoinedStr):
            return self.fstring(x, pos)
        elif isinstance(x, ast.Call):
            return self.call(x, pos)
        fail('%s cannot be translated: UltEvents has nothing like it' % type(x).__name__, pos)

    def binary(self, op, a, b, pos):
        if type(op) in OPS:
            return Binary(pos, OPS[type(op)], a, b)
        if isinstance(op, ast.FloorDiv):
            return call(pos, 'int', Binary(pos, '/', a, b))
        if isinstance(op, ast.Pow):
            return call(pos, 'pow', a, b)
        if type(op) in BIT_OPS:
            return bits(BIT_OPS[type(op)], a, b, pos)
        fail('this operator cannot be translated', pos)

    def compare(self, x, pos):
        if len(x.ops) == 1 and isinstance(x.ops[0], (ast.In, ast.NotIn)):
            options = getattr(x.comparators[0], 'elts', None)
            if not options:
                fail('"in" needs the values written out: x in (1, 2, 3)', pos)
            test = one_of(pos, twice(self.expr(x.left), '"in"'), [self.expr(o) for o in options])
            return test if isinstance(x.ops[0], ast.In) else Unary(pos, '!', test)
        items = [self.expr(v) for v in [x.left] + x.comparators]
        for middle in items[1:-1]:
            twice(middle, 'a chained comparison')
        tests = [Binary(pos, COMPARE[type(op)], a if n == 0 else same(a), b)
                 for n, (op, a, b) in enumerate(zip(x.ops, items, items[1:]))]
        return tests[0] if len(tests) == 1 else Logic(pos, '&&', tests)

    def fstring(self, x, pos):
        text = Text(pos)
        for part in x.values:
            if isinstance(part, ast.Constant):
                text.literal(part.value)
                continue
            spec = ''
            if part.format_spec is not None:
                if any(not isinstance(v, ast.Constant) for v in part.format_spec.values):
                    fail('the format has to be written out', self.pos(part))
                spec = ''.join(v.value for v in part.format_spec.values)
            text.formatted(self.expr(part.value), spec, self.pos(part))
        return text.node()

    def module_value(self, module, name, pos):
        if module == 'math' and name in CONSTANTS:
            return Name(pos, CONSTANTS[name])
        if module == 'math' and name == 'tau':
            return Binary(pos, '*', Name(pos, 'PI'), num(pos, 2))
        fail('%s.%s has to be called' % (module, name), pos)

    def module_call(self, module, name, args, pos):
        if module == 'math':
            if name in ('floor', 'ceil') and len(args) == 1:
                return whole_part(pos, name, args[0])
            if name == 'fabs':
                name = 'abs'
            if name in ('radians', 'degrees') and len(args) == 1:
                return Binary(pos, '*', args[0], Name(pos, 'DEG2RAD' if name == 'radians' else 'RAD2DEG'))
            out = math_call(pos, name, args)
            if out is not None:
                return out
        elif name == 'random' and not args:
            return call(pos, 'rand', num(pos, 0), num(pos, 1))
        elif name == 'uniform' and len(args) == 2:
            return call(pos, 'rand', *args)
        elif name == 'randint' and len(args) == 2:
            return Call(pos, Member(pos, Name(pos, 'Random'), 'Range'),
                        [call(pos, 'int', args[0]), call(pos, 'int', Binary(pos, '+', args[1], num(pos, 1)))])
        fail('%s.%s() has no counterpart in the game' % (module, name), pos)

    def call(self, x, pos):
        if any(isinstance(a, ast.Starred) for a in x.args):
            fail('* cannot be used in a call', pos)
        name = self.plain(x.func)
        if x.keywords:
            return self.keyword_call(x, name, pos)
        if name == 'cast' and len(x.args) == 2 and name not in self.funcs:
            return Cast(pos, self.expr(x.args[1]), self.type(x.args[0]))
        if name == 'typeof' and len(x.args) == 1:
            return TypeOf(pos, self.type(x.args[0]))
        args = [self.expr(a) for a in x.args]
        if name in self.imported:
            return self.module_call(*self.imported[name], args, pos)
        if isinstance(x.func, ast.Attribute) and self.plain(x.func.value) in self.modules:
            return self.module_call(self.modules[x.func.value.id], x.func.attr, args, pos)
        if name and name not in self.funcs:
            return self.builtin(name, args, pos)
        fn = self.expr(x.func)
        if not isinstance(fn, (Name, Member)):
            fail('this cannot be called', pos)
        return Call(fn.pos, fn, args)

    def keyword_call(self, x, name, pos):
        if name not in self.funcs:
            fail('names of arguments work only for functions of this file', pos)
        params = [a.arg for a in self.funcs[name].args.args]
        given = dict(zip(params, x.args))
        for k in x.keywords:
            if k.arg not in params or k.arg in given:
                fail('%s() has no free parameter %r' % (name, k.arg), pos)
            given[k.arg] = k.value
        defaults = self.funcs[name].args.defaults
        for p, d in zip(params[len(params) - len(defaults):], defaults):
            given.setdefault(p, d)
        for p in params:
            if p not in given:
                fail('%s() needs a value for %r' % (name, p), pos)
        return call(pos, name, *[self.expr(given[p]) for p in params])

    def builtin(self, name, args, pos):
        if name in ('min', 'max'):
            return variadic(pos, name, args)
        if name == 'print':
            return call(pos, 'print', spaced(pos, args) if args else Str(pos, ''))
        if name == 'int':
            return call(pos, 'int' if args and isinstance(args[0], (Str, Bool)) else 'trunc', *args)
        if name == 'len' and len(args) == 1:
            return Member(pos, args[0], 'Length')
        if name == 'round' and len(args) != 1:
            fail('round() takes one number; use an f-string to show fewer digits', pos)
        if name in ('range', 'list', 'dict', 'set', 'tuple', 'open', 'input', 'bool', 'sum', 'sorted', 'isinstance'):
            fail('%s() cannot be used here' % name, pos)
        return call(pos, CONSTRUCTORS.get(name, name), *args)


def parse(text):
    p = Python(text)
    return p.program(), p.errors
