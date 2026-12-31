"""The part of JavaScript, C# and Rust that is the same: tokens, operators, scopes, statements."""
import re

from .. import analysis
from ..builtins import FUNCS
from ..syntax import (After, Assign, Binary, Block, Bool, Break, Call, Cond, Continue, Do, If, Index, Logic, Member, Name,
                      Node, Null, Num, Parser, Repeat, Return, Str, Token, UltError, Unary, When, While, _node)
from .common import bits, call, counted, fail, free_name, literal_type, num, same, simple, twice

Lambda = _node('Lambda', 'params body')

TOKEN = r'''
    (?P<ws>\s+)
  | (?P<doc>/\*\*(?!/)(?:.|\n)*?\*/)
  | (?P<comment>//[^\n]*|/\*(?:.|\n)*?\*/)
  %s
  | (?P<num>0[xX][0-9a-fA-F_]+|0b[01_]+|(?:\d[\d_]*(?:\.(?![.\w])|\.\d[\d_]*)?|\.\d[\d_]*)(?:[eE][-+]?\d+)?%s)
  | (?P<name>[A-Za-z_$]\w*)
  | (?P<op>===|!==|\*\*=|\.\.=|\?\?=|=>|==|!=|<=|>=|&&|\|\||\+\+|--|\+=|-=|\*=|/=|%%=|->|::|\.\.|\?\?|\?\.|\*\*|<<|[-+*/%%<>=!&|^~?:;,.(){}\[\]\#@])
'''
ESCAPES = {'n': '\n', 't': '\t', 'r': '', '0': '', '\n': ''}
LEVELS = (('|',), ('^',), ('&',), ('==', '!=', '===', '!=='), ('<', '>', '<=', '>='), ('<<', '>>'), ('+', '-'), ('*', '/', '%'))
ASSIGN = ('=', '+=', '-=', '*=', '/=', '%=')


def unescape(s, pos):
    def one(m):
        if m[1][0] in 'ux':
            return chr(int(m[1].strip('ux{}'), 16))
        return ESCAPES.get(m[1], m[1])
    return re.sub(r'\\(u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.|\n)', one, s)


class Curly(Parser):
    strings = suffix = ''
    keywords = frozenset()
    whole_division = False          # 7 / 2 is 3
    names = {'when': 'when', 'after': 'after'}

    def __init__(self, text):
        self.errors, self.text = [], text
        self.starts = [0] + [m.end() for m in re.finditer('\n', text)]
        self.docs = {}              # id of a token -> the /** comment */ before it
        self.toks, self.i = self.tokens(text), 0
        self.out = []
        self.types = {}             # name in the output -> type, for variables of the file and of the function
        self.funcs = {}             # function -> result type
        self.later = []             # functions: read once all variables of the file are known
        self.scopes, self.used, self.local_types = [], set(), {}
        self.temps = 0

    # -- tokens

    def place(self, at):
        """Offset -> (line, column)"""
        lo, hi = 0, len(self.starts)
        while hi - lo > 1:
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if self.starts[mid] <= at else (lo, mid)
        return lo + 1, at - self.starts[lo] + 1

    def tokens(self, text, start=0, end=None):
        pattern = re.compile(TOKEN % (self.strings, self.suffix), re.X)
        out, i, doc, end = [], start, '', len(text) if end is None else end
        while i < end:
            m = pattern.match(text, i, end)
            if not m:
                self.errors.append(UltError('this text is never closed' if text[i] in '"\'`' else 'unexpected character %r' % text[i],
                                            self.place(i)))
                i = text.find('\n', i) + 1 or end
                continue
            kind = m.lastgroup
            if kind == 'doc':
                doc = m[0]
            elif kind not in ('ws', 'comment'):
                t = Token(kind, m[0], self.place(i))
                out.append(t)
                if doc:
                    self.docs[id(t)], doc = doc, ''
            i = m.end()
        return out

    def inside(self, start, end):
        """The expression written between two offsets, for text with values in it."""
        outer = self.toks, self.i
        self.toks, self.i = self.tokens(self.text, start, end), 0
        try:
            if not self.toks:
                fail('an expression is missing here', self.place(start))
            x = self.expr()
            self.end()
            return x
        finally:
            self.toks, self.i = outer

    def here(self):
        return self.toks[min(self.i, len(self.toks) - 1)].pos if self.toks else (1, 1)

    def word(self, what='a name'):
        if self.kind() != 'name' or self.peek() in self.keywords:
            self.fail('expected %s' % what)
        return self.next().text

    def adjacent(self):
        """Two ">" that belong together; they are read one by one because of A<B<C>>."""
        a, b = self.toks[self.i], self.toks[self.i + 1]
        return a.pos[0] == b.pos[0] and a.pos[1] + 1 == b.pos[1]

    # -- names

    def declare(self, name, ty=None):
        taken = set(self.types) | set(self.funcs)
        visible = any(name in s for s in self.scopes)
        out = free_name(name, taken | self.used if visible else taken)
        self.scopes[-1][name] = out
        self.used.add(out)
        self.local_types[out] = ty
        return out

    def find(self, name):
        for s in reversed(self.scopes):
            if name in s:
                return s[name]
        return None

    def function_scope(self, params=()):
        """params: [(name, output name, type)]"""
        self.scopes = [{n: out for n, out, _ in params}]
        self.used = {out for _, out, _ in params}
        self.local_types = {out: ty for _, out, ty in params}

    def param(self, name):
        return free_name(name, set(self.types) | set(self.funcs))

    def temp(self, pos):
        self.temps += 1
        return Name(pos, 'temp%d' % self.temps)

    def is_real(self, x):
        """Whether the language sees a number with a fraction here, even if its value is whole."""
        if isinstance(x, Num):
            return getattr(x, 'real', False)
        if isinstance(x, Name):
            ty = self.local_types.get(x.id) or self.types.get(x.id)
            return ty not in (None, 'int')
        if isinstance(x, Unary):
            return self.is_real(x.x)
        if isinstance(x, Binary):
            return self.is_real(x.a) or self.is_real(x.b)
        if isinstance(x, Cond):
            return self.is_real(x.a) or self.is_real(x.b)
        if isinstance(x, Call):
            name = x.fn.id if isinstance(x.fn, Name) else x.fn.name
            if isinstance(x.fn, Name) and name in self.funcs:
                return self.funcs[name] not in (None, 'int')
            if name in ('min', 'max', 'abs', 'clamp', 'Min', 'Max', 'Abs', 'Clamp', 'rem', 'div'):
                return any(map(self.is_real, x.args))
            return name == 'float' or name in FUNCS or \
                isinstance(x.fn, Member) and isinstance(x.fn.obj, Name) and x.fn.obj.id == 'Mathf' and not name.endswith('ToInt')
        return False

    def is_float(self, x):
        """Whether a local declared with x and no type is a float for certain."""
        return self.is_real(x) and literal_type(x, {**self.types, **self.local_types}) == 'float'

    # -- expressions

    def expr(self):
        test = self.or_level()
        if self.peek() == '??':
            self.fail('"??" is not supported; compare with null')
        if self.kind() == 'op' and self.peek() == '?':
            pos = self.next().pos
            a = self.expr()
            self.expect(':', ' in "condition ? a : b"')
            return Cond(pos, test, a, self.expr())
        return test

    def or_level(self):
        return self.logic('||', lambda: self.logic('&&', lambda: self.level(0)))

    def level(self, n):
        if n == len(LEVELS):
            return self.unary()
        a = self.level(n + 1)
        while self.kind() == 'op':
            op, pos = self.peek(), self.here()
            if op == '>' and self.peek(1) == '>' and self.adjacent():
                if '>>' not in LEVELS[n]:
                    break
                op = '>>'
                self.next()
            if op not in LEVELS[n]:
                break
            self.next()
            a = self.binary_node(pos, op, a, self.level(n + 1))
        return a

    def binary_node(self, pos, op, a, b):
        op = {'===': '==', '!==': '!='}.get(op, op)
        if op in ('|', '^', '&', '<<', '>>'):
            return bits(op, a, b, pos)
        if op == '%':
            return call(pos, 'rem', a, b)
        if op == '/' and self.whole_division and not self.is_real(a) and not self.is_real(b):
            return call(pos, 'div', a, b)
        return Binary(pos, op, a, b)

    def unary(self):
        if self.kind() == 'op' and self.peek() in ('-', '!', '+'):
            t = self.next()
            x = self.unary()
            if t.text == '+':
                return x
            out = Unary(t.pos, t.text, x)
            return out
        if self.peek() in ('++', '--'):
            self.fail('%s works only as a statement of its own' % self.peek())
        return self.postfix()

    def postfix(self):
        x = self.primary()
        while self.kind() == 'op':
            if self.peek() in ('.', '::'):
                x = self.member(x)
            elif self.peek() == '(':
                pos = x.pos if isinstance(x, (Name, Member)) else self.here()
                x = self.finish_call(pos, x, self.arguments())
            elif self.peek() == '[':
                t = self.next()
                index = self.expr()
                self.expect(']')
                x = Index(t.pos, x, index)
            elif self.peek() == '?.':
                self.fail('"?." is not supported; compare with null first')
            else:
                break
        return x

    def member(self, x):
        self.next()
        if self.kind() != 'name':
            self.fail('expected a member name after "."')
        t = self.next()
        return Member(t.pos, x, t.text)

    def finish_call(self, pos, fn, args):
        if not isinstance(fn, (Name, Member)):
            fail('this cannot be called', pos)
        return Call(pos, fn, args)

    def number(self, t):
        text = t.text.replace('_', '')
        if text[:2] in ('0x', '0X', '0b'):
            return num(t.pos, int(text, 0))
        m = re.match(r'[\d.]+(?:[eE][-+]?\d+)?', text)
        x = num(t.pos, m[0])
        x.real = '.' in m[0] or 'e' in m[0].lower() or text[m.end():] in ('f', 'F', 'd', 'D', 'm', 'f32', 'f64')
        return x

    def primary(self):
        if self.i >= len(self.toks):
            self.fail('the expression is incomplete')
        t = self.toks[self.i]
        if t.kind == 'num':
            self.next()
            return self.number(t)
        if t.text == '(' and t.kind == 'op':
            self.next()
            x = self.expr()
            self.expect(')')
            return x
        if t.kind == 'name':
            if t.text in ('true', 'false'):
                self.next()
                return Bool(t.pos, t.text == 'true')
            special = self.special(t)
            if special is not None:
                return special
            if t.text not in self.keywords:
                self.next()
                return self.name(t.pos, t.text)
        self.fail('unexpected %r' % t.text, t.pos)

    def special(self, t):
        return None

    def name(self, pos, name):
        return Name(pos, self.find(name) or name)

    # -- statements

    def block(self):
        """{ ... } with its own names"""
        self.expect('{')
        self.scopes.append({})
        try:
            return self.statements()
        finally:
            self.scopes.pop()

    def statements(self):
        out = []
        while not self.accept('}'):
            if self.i >= len(self.toks):
                self.fail('"}" is missing')
            start = self.i
            try:
                made = self.statement()
                out += made if isinstance(made, list) else [made]
            except UltError as e:
                self.errors.append(e)
                self.skip(start)
        return out

    def skip(self, start):
        """Go on after the statement that starts at token `start`."""
        self.i, depth = start, 0
        while self.i < len(self.toks):
            t = self.toks[self.i].text if self.toks[self.i].kind == 'op' else ''
            if t == '}' and depth == 0:
                return
            self.i += 1
            depth += (t in ('{', '(', '[')) - (t in ('}', ')', ']'))
            if depth <= 0 and t in (';', '}') and self.peek() not in (')', 'else'):
                return

    def body(self):
        """A block, or the single statement that stands for one."""
        if self.peek() == '{':
            return self.block()
        self.scopes.append({})
        try:
            made = self.statement()
            return made if isinstance(made, list) else [made]
        finally:
            self.scopes.pop()

    def condition(self):
        self.expect('(')
        x = self.expr()
        self.expect(')')
        return x

    def statement(self):
        t = self.toks[self.i]
        pos, word = t.pos, t.text if t.kind == 'name' else ''
        if t.text == '{':
            return Block(pos, self.block())
        if self.accept(';'):
            return []
        if word == 'if':
            self.next()
            arms, other = [(self.condition(), self.body())], []
            while self.accept('else'):
                if self.accept('if'):
                    arms.append((self.condition(), self.body()))
                else:
                    other = self.body()
                    break
            return If(pos, arms, other)
        if word == 'while':
            self.next()
            return While(pos, self.condition(), self.body())
        if word == 'do':
            self.next()
            body = self.body()
            self.expect('while')
            stop = If(pos, [(Unary(pos, '!', self.condition()), [Break(pos)])], [])
            self.semicolon()
            before_continue(body, [stop])
            return While(pos, Bool(pos, True), body + [same(stop)])
        if word == 'for':
            return self.for_loop()
        if word == 'switch':
            return self.switch()
        if word in ('break', 'continue'):
            self.next()
            self.semicolon()
            return (Break if word == 'break' else Continue)(pos)
        if word == 'return':
            self.next()
            value = None if self.peek() in (';', '}') else self.expr()
            self.semicolon()
            return Return(pos, value)
        made = self.declaration_statement()
        if made is None:
            made = self.expression_statement()
        self.semicolon()
        return made

    def semicolon(self):
        self.expect(';')

    def declaration_statement(self):
        return None

    def expression_statement(self):
        pos = self.here()
        if self.peek() in ('++', '--'):
            op = self.next().text[0]
            return Assign(pos, self.assignable(self.postfix()), op, num(pos, 1), None)
        x = self.expr()
        if self.peek() in ('++', '--'):
            return Assign(pos, self.assignable(x), self.next().text[0], num(pos, 1), None)
        if self.kind() == 'op' and self.peek() in ASSIGN:
            op = self.next().text
            value = self.expr()
            if op == '=' and self.peek() == '=':
                targets = [x, value]
                while self.accept('='):
                    targets.append(self.expr())
                held = self.temp(pos)
                return [Assign(pos, held, '', targets.pop(), None)] + [
                    Assign(pos, self.assignable(t), '', same(held), None) for t in reversed(targets)]
            return self.store(pos, self.assignable(x), op[:-1], value)
        if self.kind() == 'op' and self.peek() in ('**=', '??='):
            self.fail('%r is not supported here' % self.peek())
        return self.finish_statement(pos, x)

    def assignable(self, x):
        if not isinstance(x, (Name, Member, Index)):
            fail('this cannot be assigned', x.pos)
        return x

    def store(self, pos, target, op, value):
        if op == '%' or op == '/' and self.whole_division and not self.is_real(target) and not self.is_real(value):
            old = same(twice(target, 'this operator'))
            return Assign(pos, target, '', self.binary_node(pos, op, old, value), None)
        return Assign(pos, target, op, value, None)

    def finish_statement(self, pos, x):
        """when(...) and after(...) are calls in these languages and statements in the core language."""
        if isinstance(x, Call) and isinstance(x.fn, Name) and x.fn.id in self.names.values():
            bodies = [a for a in x.args if isinstance(a, Lambda)]
            is_when = x.fn.id == self.names['when']
            if len(x.args) < 2 or bodies != x.args[1:] or len(bodies) > 1 + is_when or any(b.params for b in bodies):
                fail('%s takes %s and a function without parameters' % (x.fn.id, 'a condition' if is_when else 'a number of seconds'), pos)
            if not is_when:
                return After(pos, x.args[0], bodies[0].body)
            for b in bodies:
                if 'return' in analysis.exits(b.body):
                    fail('return inside %s() is not supported; use if and else' % x.fn.id, pos)
            return When(pos, x.args[0], bodies[0].body, bodies[1].body if len(bodies) > 1 else [])
        if any(isinstance(n, Lambda) for n in analysis.walk(x)):
            fail('a function can only be passed to %s, %s and event declarations' % tuple(self.names.values()), pos)
        return Do(pos, x)

    # -- for and switch

    def for_loop(self):
        pos = self.next().pos
        self.expect('(')
        self.scopes.append({})
        init = [] if self.peek() == ';' else self.declaration_statement() or self.expression_statement()
        init = init if isinstance(init, list) else [init]
        self.expect(';')
        test = Bool(pos, True) if self.peek() == ';' else self.expr()
        self.expect(';')
        step = []
        while self.peek() != ')':
            step.append(self.expression_statement())
            if not self.accept(','):
                break
        self.expect(')')
        body = self.body()
        self.scopes.pop()
        return self.repeat(pos, init, test, step, body) or self.long_loop(pos, init, test, step, body)

    def long_loop(self, pos, init, test, step, body):
        before_continue(body, step)
        return [Block(pos, init + [While(pos, test, body + step)])]

    def repeat(self, pos, init, test, step, body):
        """The usual counting loop, when nothing in the body can change how often it runs."""
        if len(init) != 1 or len(step) != 1 or not isinstance(test, Binary) or test.op not in ('<', '<='):
            return None
        i, by = init[0], step[0]
        if not (isinstance(i, Assign) and isinstance(i.target, Name) and i.target.id in self.used and isinstance(test.a, Name)
                and test.a.id == i.target.id and isinstance(by, Assign) and isinstance(by.target, Name)
                and by.target.id == i.target.id and by.op == '+' and isinstance(by.value, Num)):
            return None
        first, last, size, name = i.value, test.b, by.value.value, i.target.id
        if isinstance(first, Unary) and isinstance(first.x, Num):
            first = num(pos, -first.x.value)
        if size <= 0 or size != int(size) or i.type not in (None, 'int') or not isinstance(first, Num) or first.value != int(first.value):
            return None
        changed = analysis.assigned(body)
        calls = any(isinstance(n, Call) and (isinstance(n.fn, Member) or n.fn.id in self.funcs) for n in analysis.walk(body))
        for n in analysis.walk(last):
            if isinstance(n, Name) and (n.id in changed or n.id not in self.used and calls) or \
                    not isinstance(n, (Name, Num, Unary, Binary)):
                return None
        if name in changed:
            return None
        if test.op == '<=':
            if not (isinstance(last, Num) and last.value == int(last.value) or isinstance(last, Name)
                    and (self.local_types.get(last.id) or self.types.get(last.id)) == 'int'):
                return None
            last = num(pos, last.value + 1) if isinstance(last, Num) else Binary(pos, '+', last, num(pos, 1))
        return counted(pos, name, first, last, int(size), body, False)

    def switch(self):
        pos = self.next().pos
        subject, before = self.condition(), []
        if not simple(subject):
            held = self.temp(pos)
            before, subject = [Assign(pos, held, '', subject, None)], held
        self.expect('{')
        self.scopes.append({})
        arms, other = [], []
        while not self.accept('}'):
            tests, default = [], False
            while self.peek() in ('case', 'default'):
                if self.next().text == 'default':
                    default = True
                else:
                    x = self.or_level()
                    tests.append(Binary(x.pos, '==', same(subject), x))
                self.expect(':')
            if not tests and not default:
                self.fail('expected "case" or "default"')
            body, where = [], self.here()
            while self.peek() not in ('case', 'default', '}'):
                made = self.statement()
                body += made if isinstance(made, list) else [made]
            if len(body) == 1 and isinstance(body[0], Block):
                body = body[0].body
            if self.peek() != '}' and not analysis.always_exits(body):
                fail('this case runs on into the next one; end it with break', where)
            if body and isinstance(body[-1], Break):
                body.pop()
            if 'break' in analysis.exits(body):
                fail('break is only supported as the last statement of a case', where)
            if default:
                other = body
            else:
                arms.append((tests[0] if len(tests) == 1 else Logic(pos, '||', tests), body))
        self.scopes.pop()
        return before + ([If(pos, arms, other)] if arms else [Block(pos, other)])

    # -- functions

    def lambda_body(self, params):
        """params: names; what they are called in the output"""
        self.scopes.append(dict(params))
        try:
            if self.peek() == '{':
                return self.block()
            pos = self.here()
            made = self.expression_statement()
            return made if isinstance(made, list) else [made]
        finally:
            self.scopes.pop()

    def top_level(self, one):
        """Parse declarations until the end; after a mistake go on with the next one."""
        while self.i < len(self.toks):
            start = self.i
            try:
                one()
            except UltError as e:
                self.errors.append(e)
                self.skip(start)
                if self.i == start:
                    self.i += 1

    def postpone(self, read):
        """Remember a function that starts at the current token and go past it."""
        self.later.append((self.i, read))
        self.skip(self.i)

    def read_functions(self):
        for start, read in self.later:
            self.i = start
            try:
                read()
            except UltError as e:
                self.errors.append(e)


def before_continue(stmts, extra):
    """A turn that ends early still has to do what ends every turn."""
    for n, s in enumerate(stmts):
        if isinstance(s, Continue):
            stmts[n:n + 1] = [Block(s.pos, same(extra) + [s])]
        elif not isinstance(s, (While, Repeat, After)):
            for b in analysis.bodies(s):
                before_continue(b, extra)
