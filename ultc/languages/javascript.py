"""JavaScript -> syntax tree."""
import re

from ..syntax import (Assign, Binary, Call, Cast, Cond, Const, Event, Func, Member, Name, Null, Prefab, Return, State, Static,
                      Str, TypeOf, Unary, Use)
from .common import (CONSTRUCTORS, Text, call, fail, literal_type, math_call, num, round_half_up, same, spaced, twice,
                     whole_part)
from .curly import Curly, Lambda, unescape

TYPES = {'number': 'float', 'boolean': 'bool', 'any': 'auto', '*': 'auto', 'UnityObject': 'Object'}
WRAPPERS = ('use', 'expose', 'extern')


class JavaScript(Curly):
    HOLE = re.compile(r'''\$\{(?:[^{}`"']|"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|`[^`]*`|\{[^{}]*\})*\}''')
    strings = r'''| (?P<str>"(?:[^"\\\n]|\\(?:.|\n))*"|'(?:[^'\\\n]|\\(?:.|\n))*') | (?P<tmpl>`(?:HOLE|\$(?!\{)|[^`\\$]|\\(?:.|\n))*`)'''.replace('HOLE', HOLE.pattern)
    keywords = frozenset('break case catch class const continue debugger default delete do else export extends finally for function '
                         'if import in instanceof new return super switch this throw try typeof var void while with yield let '
                         'async await of'.split())

    def program(self):
        self.top_level(self.top)
        self.read_functions()
        return self.out

    def skip(self, start):
        """Like the general one, but the end of a line can end a statement too."""
        self.i, depth = start, 0
        while self.i < len(self.toks):
            t = self.toks[self.i]
            text = t.text if t.kind == 'op' else ''
            if text == '}' and depth == 0:
                return
            self.i += 1
            depth += (text in ('{', '(', '[')) - (text in ('}', ')', ']'))
            if depth <= 0 and (text == ';' or self.i < len(self.toks) and self.toks[self.i].pos[0] > t.pos[0]
                               and (t.kind != 'op' or text in (')', ']', '}')) and self.peek() not in ('{', 'else', '=>')):
                return

    # -- types come from JSDoc comments

    def type(self, text):
        text = re.sub(r'\s|^\?|\|null\b|\bnull\|', '', text)
        return TYPES.get(text, text)

    def doc(self, start):
        """@type, @param and @returns of the comment before a token"""
        text = self.docs.get(id(self.toks[start]), '') if start < len(self.toks) else ''
        ty = re.search(r'@type\s*\{([^}]*)\}', text)
        result = re.search(r'@returns?\s*\{([^}]*)\}', text)
        return (ty and self.type(ty[1]), {m[2]: self.type(m[1]) for m in re.finditer(r'@param\s*\{([^}]*)\}\s*\[?([\w$]+)', text)},
                result and self.type(result[1]))

    # -- the file

    def top(self):
        start, pos = self.i, self.here()
        if self.accept('export'):
            return self.top()
        if self.accept(';'):
            return None
        word = self.peek()
        if word == 'import':
            while self.i < len(self.toks) and self.kind() != 'str':
                self.next()
            return self.next() and self.semicolon()
        if self.kind() == 'str':
            return self.next() and self.semicolon()
        if word == 'function':
            self.next()
            name, doc = self.word('the name of the function'), self.doc(start)
            self.funcs[name] = doc[2]
            return self.postpone(lambda: self.function(pos, name, doc))
        if word in ('const', 'let', 'var'):
            self.next()
            name = self.word()
            ty = self.doc(start)[0]
            if self.accept('='):
                if self.arrow():
                    doc = self.doc(start)
                    self.funcs[name] = doc[2]
                    return self.postpone(lambda: self.arrow_function(pos, name, doc))
                self.variable(pos, name, ty, self.expr(), word == 'const')
            else:
                self.variable(pos, name, ty, None, False)
            return self.semicolon()
        if word == 'prefab' and self.peek(1) == '(':
            self.next()
            self.out.append(Prefab(pos, self.text_of(self.arguments(), 0, 'the prefab path', pos)))
            return self.semicolon()
        if word == 'on' and self.peek(1) == '(':
            return self.postpone(lambda: self.event(pos))
        self.fail('only declarations, functions and on(...) belong at the top level')

    def text_of(self, args, i, what, pos):
        if i < len(args) and isinstance(args[i], Str):
            return args[i].value
        fail('expected %s in quotes' % what, pos)

    def variable(self, pos, name, ty, value, fixed):
        kind = value.fn.id if isinstance(value, Call) and isinstance(value.fn, Name) and value.fn.id in WRAPPERS else ''
        if kind == 'use':
            ty = self.type_of(value.args[1]) if len(value.args) > 1 else ''
            self.types[name] = ty or 'GameObject'
            return self.out.append(Use(pos, name, self.text_of(value.args, 0, 'the object path', pos), ty))
        if kind == 'extern':
            return self.out.append(Static(pos, name, self.text_of(value.args, 0, 'an assembly-qualified type name', pos)))
        if kind == 'expose':
            if len(value.args) != 1:
                fail('expose() needs a value', pos)
            value = value.args[0]
        empty = value is None or isinstance(value, Null)
        self.types[name] = ty or (None if empty else literal_type(value, self.types))
        if fixed and not empty:
            return self.out.append(Const(pos, name, value, bool(kind)))
        if self.types[name] is None:
            fail('write the type of %r before it: /** @type {...} */' % name, pos)
        self.out.append(State(pos, name, self.types[name], None if empty else value))

    def type_of(self, x):
        path = []
        while isinstance(x, Member):
            path.append(x.name)
            x = x.obj
        if not isinstance(x, Name):
            fail('expected a type', x.pos)
        return '.'.join([x.id] + path[::-1])

    def event(self, pos):
        self.next()
        self.next()
        target = self.word('a name declared with use()')
        self.expect(',')
        if self.kind() != 'str':
            self.fail('expected the event in quotes')
        kind = self.string_value(self.next())
        self.expect(',')
        self.function_scope()
        params, body = self.closure('param%d')
        self.accept(',')
        self.expect(')')
        self.semicolon()
        self.out.append(Event(pos, target, kind, body))

    # -- functions

    def arrow(self):
        """Whether (...) => or name => starts here."""
        if self.peek() == 'function' or self.kind() == 'name' and self.peek(1) == '=>':
            return True
        if self.peek() != '(':
            return False
        depth, j = 0, self.i
        while j < len(self.toks):
            t = self.toks[j].text if self.toks[j].kind == 'op' else ''
            depth += (t == '(') - (t == ')')
            j += 1
            if depth == 0:
                return j < len(self.toks) and self.toks[j].text == '=>'
        return False

    def parameters(self):
        """-> [(name, default)]"""
        if self.kind() == 'name':
            return [(self.word(), None)]
        out = []
        self.expect('(')
        while not self.accept(')'):
            name = self.word('a parameter name')
            out.append((name, self.expr() if self.accept('=') else None))
            if self.peek() != ')':
                self.expect(',')
        return out

    def closure(self, naming):
        named = self.accept('function')
        params = self.parameters()
        if not named:
            self.expect('=>')
        names = [n for n, _ in params]
        return names, self.lambda_body({n: naming % i if naming else n for i, n in enumerate(names)})

    def signature(self, doc, params):
        out = [(n, self.param(n), doc[1].get(n, 'auto')) for n, _ in params]
        self.function_scope(out)
        return [(name, ty, default) for (_, name, ty), (_, default) in zip(out, params)]

    def function(self, pos, name, doc):
        params = self.signature(doc, self.parameters())
        self.out.append(Func(pos, name, params, doc[2], self.block()))

    def arrow_function(self, pos, name, doc):
        named = self.accept('function')
        params = self.signature(doc, self.parameters())
        if not named:
            self.expect('=>')
        if self.peek() == '{':
            body = self.block()
        else:
            x = self.expr()
            body = [Return(x.pos, x)]
        self.semicolon()
        self.out.append(Func(pos, name, params, doc[2], body))

    # -- statements

    def semicolon(self):
        """May be left out at the end of a line."""
        if self.accept(';') or self.i >= len(self.toks) or self.peek() == '}':
            return
        if self.toks[self.i].pos[0] == self.toks[self.i - 1].pos[0]:
            self.fail('expected ";", got %r' % self.peek())

    def declaration_statement(self):
        if self.peek() not in ('let', 'const', 'var'):
            return None
        doc = self.doc(self.i)[0]
        self.next()
        out = []
        while True:
            pos, name = self.here(), self.word()
            value = self.expr() if self.accept('=') else None
            ty = doc if doc != 'auto' else None
            new = self.declare(name, ty)
            if value is not None:
                out.append(Assign(pos, Name(pos, new), '', value, ty))
            if not self.accept(','):
                return out

    # -- expressions

    def expr(self):
        if self.arrow():
            pos = self.here()
            return Lambda(pos, *self.closure(''))
        return super().expr()

    def unary(self):
        if self.peek() == 'typeof' and self.kind() == 'name' and self.peek(1) != '(':
            self.fail('typeof is not supported; write typeOf(Rigidbody) for a type')
        a = super().unary()
        if self.peek() == '**':
            pos = self.next().pos
            return call(pos, 'pow', a, self.unary())
        return a

    def special(self, t):
        if t.text in ('null', 'undefined'):
            self.next()
            return Null(t.pos)
        if t.text == 'new':
            self.next()
            name = self.word('a type')
            args = self.arguments() if self.peek() == '(' else []
            if name not in CONSTRUCTORS:
                fail('only Vector2, Vector3 and Color can be created; use instantiate() for objects', t.pos)
            return call(t.pos, CONSTRUCTORS[name], *(args or [num(t.pos, 0)] * 3))
        return None

    def primary(self):
        t = self.toks[self.i] if self.i < len(self.toks) else None
        if t and t.kind == 'str':
            return Str(t.pos, self.string_value(self.next()))
        if t and t.kind == 'tmpl':
            return self.template(self.next())
        return super().primary()

    def string_value(self, t):
        return unescape(t.text[1:-1], t.pos)

    def template(self, t):
        text, i = Text(t.pos), 1
        start = self.starts[t.pos[0] - 1] + t.pos[1] - 1
        s = t.text
        while i < len(s) - 1:
            if s.startswith('${', i):
                j = i + self.HOLE.match(s[i:]).end()
                x = self.inside(start + i + 2, start + j - 1)
                fixed = self.digits(x)
                text.value(*fixed) if fixed else text.value(x)
                i = j
            else:
                j = i + 2 if s[i] == '\\' else i + 1
                text.literal(unescape(s[i:j], t.pos))
                i = j
        return text.node()

    @staticmethod
    def digits(x):
        """x.toFixed(2), which became a text of its own -> (x, 'F2')"""
        return getattr(x, 'fixed', None)

    def finish_call(self, pos, fn, args):
        name = fn.id if isinstance(fn, Name) else ''
        if name and name not in self.funcs:
            return self.global_call(pos, name, args, fn)
        if isinstance(fn, Member) and isinstance(fn.obj, Name):
            owner = fn.obj.id
            if owner == 'Math':
                return self.math(pos, fn.name, args)
            if owner == 'console' and fn.name in ('log', 'info', 'warn', 'error', 'debug'):
                return call(pos, 'print', spaced(pos, args) if args else Str(pos, ''))
            if owner == 'Number' and fn.name in ('parseFloat', 'parseInt'):
                return self.global_call(pos, fn.name, args, fn)
        if isinstance(fn, Member) and fn.name == 'toFixed' and len(args) <= 1:
            places = args[0].value if args and hasattr(args[0], 'value') else 0
            text = Text(pos)
            text.value(fn.obj, 'F%d' % places)
            out = text.node()
            out.fixed = fn.obj, 'F%d' % places
            return out
        if isinstance(fn, Member) and fn.name == 'toString' and not args:
            return call(pos, 'str', fn.obj)
        return super().finish_call(pos, fn, args)

    def global_call(self, pos, name, args, fn):
        if name in ('Number', 'parseFloat'):
            return call(pos, 'float', *args)
        if name == 'parseInt':
            return call(pos, 'trunc', *args[:1])
        if name == 'String':
            return call(pos, 'str', *args)
        if name == 'typeOf' and len(args) == 1:
            return TypeOf(pos, self.type_of(args[0]))
        if name == 'cast' and len(args) == 2:
            return Cast(pos, args[1], self.type_of(args[0]))
        if name in CONSTRUCTORS:
            fail('write "new %s(...)"' % name, pos)
        return super().finish_call(pos, fn, args)

    def math(self, pos, name, args):
        if name == 'round' and len(args) == 1:
            return round_half_up(pos, args[0])
        if name in ('floor', 'ceil') and len(args) == 1:
            return whole_part(pos, name, args[0])
        if name == 'random' and not args:
            return call(pos, 'rand', num(pos, 0), num(pos, 1))
        if name == 'sign' and len(args) == 1:
            x = twice(args[0], 'Math.sign()')
            return Cond(pos, Binary(pos, '==', x, num(pos, 0)), num(pos, 0), call(pos, 'sign', same(x)))
        if name == 'cbrt' and len(args) == 1:
            x = twice(args[0], 'Math.cbrt()')
            return Binary(pos, '*', call(pos, 'sign', x), call(pos, 'pow', call(pos, 'abs', same(x)), num(pos, 1 / 3)))
        out = math_call(pos, name, args)
        if out is None:
            fail('Math.%s() has no counterpart in the game' % name, pos)
        return out

    def member(self, x):
        out = super().member(x)
        if isinstance(x, Name) and x.id == 'Math' and self.peek() != '(':
            if out.name == 'PI':
                return Name(out.pos, 'PI')
            values = {'E': 2.718281828459045, 'SQRT2': 1.4142135623730951, 'LN2': 0.6931471805599453, 'LN10': 2.302585092994046}
            if out.name not in values:
                fail('Math.%s has to be called' % out.name, out.pos)
            return num(out.pos, values[out.name])
        if isinstance(out, Member) and out.name == 'length':
            out.name = 'Length'
        return out


def parse(text):
    p = JavaScript(text)
    return p.program(), p.errors
