"""Source text -> tokens -> syntax tree."""
import re


class UltError(Exception):
    """A mistake in the source. `line` and `col` count from 1; 0 means unknown."""

    def __init__(self, msg, pos=(0, 0), length=1):
        self.msg = msg
        self.line, self.col = pos
        self.length = length
        super().__init__('line %d: %s' % (self.line, msg) if self.line else msg)


class Node:
    fields = ()

    def __init__(self, pos, *values):
        self.pos = pos
        for name, value in zip(self.fields, values):
            setattr(self, name, value)

    def __repr__(self):
        return '%s(%s)' % (type(self).__name__, ', '.join(repr(getattr(self, f)) for f in self.fields))


def _node(name, fields=''):
    return type(name, (Node,), {'fields': tuple(fields.split()), '__module__': __name__})


# expressions
Num = _node('Num', 'value')
Str = _node('Str', 'value')
FStr = _node('FStr', 'text values')          # text is a String.Format pattern
Bool = _node('Bool', 'value')
Null = _node('Null')
Name = _node('Name', 'id')
Member = _node('Member', 'obj name')
Call = _node('Call', 'fn args')
Index = _node('Index', 'obj index')
Unary = _node('Unary', 'op x')
Binary = _node('Binary', 'op a b')
Logic = _node('Logic', 'op items')
Cond = _node('Cond', 'test a b')
Cast = _node('Cast', 'x type')
Vector = _node('Vector', 'items')
TypeOf = _node('TypeOf', 'type')

# statements
Assign = _node('Assign', 'target op value type')
Do = _node('Do', 'x')
If = _node('If', 'arms other')               # arms: [(condition, body)]
When = _node('When', 'test body other')
While = _node('While', 'test body')
Repeat = _node('Repeat', 'name count body')
After = _node('After', 'delay body')
Return = _node('Return', 'value')
Break = _node('Break')
Continue = _node('Continue')
Pass = _node('Pass')
Block = _node('Block', 'body')
Guard = _node('Guard', 'kinds body')         # made by the compiler: run body unless an exit was taken

# declarations
Prefab = _node('Prefab', 'path')
Use = _node('Use', 'name path type')
Static = _node('Static', 'name type')
Const = _node('Const', 'name value exposed')
State = _node('State', 'name type value')
Def = _node('Def', 'name params value')
Func = _node('Func', 'name params type body')   # params: [(name, type, default)]
Event = _node('Event', 'target kind body')
Timer = _node('Timer', 'name delay body')

KEYWORDS = frozenset(
    'use prefab static const expose var vec flag def func event timer if elif else when while repeat '
    'after return break continue pass call as typeof true false null param0 param1 param2 param3'.split())

TOKEN = re.compile(r'''
    (?P<ws>[ \t]+)
  | (?P<num>(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)
  | (?P<str>"(?:[^"\\]|\\.)*")
  | (?P<name>[A-Za-z_]\w*)
  | (?P<op>->|[-+*/]=|[<>=!]=|&&|\|\||[-+*/%().,:!=<>\[\]])
''', re.X)

ESCAPES = {'n': '\n', 't': '\t'}


class Token:
    __slots__ = ('kind', 'text', 'pos')

    def __init__(self, kind, text, pos):
        self.kind, self.text, self.pos = kind, text, pos


def text_end(s, i, holes):
    """Where the text whose opening quote is s[i] ends, or -1. With holes, {...} may hold other texts."""
    quote, i = s[i], i + 1
    while i < len(s):
        if s[i] == quote:
            return i + 1
        end = -1
        if holes and s[i] == '{' and s[i:i + 2] != '{{':
            end = hole_end(s, i)
        i = end if end > 0 else i + 2 if s[i] == '\\' or holes and s[i:i + 2] == '{{' else i + 1
    return -1


def hole_end(s, i):
    """Where the {...} that opens at s[i] ends, or -1"""
    i += 1
    while 0 <= i < len(s):
        if s[i] == '}':
            return i + 1
        i = text_end(s, i, s[i - 1] == 'f') if s[i] == '"' else i + 1
    return -1


def lex(text, line, col=1):
    out, i = [], 0
    while i < len(text):
        if text.startswith('f"', i):
            end = text_end(text, i + 1, True)
            if end > 0:
                out.append(Token('fstr', text[i:end], (line, col + i)))
                i = end
                continue
        if text[i] == '#':
            break
        m = TOKEN.match(text, i)
        if not m:
            what = 'this string is never closed' if text[i] == '"' else 'unexpected character %r' % text[i]
            raise UltError(what, (line, col + i))
        if m.lastgroup != 'ws':
            out.append(Token(m.lastgroup, m.group(), (line, col + i)))
        i = m.end()
    return out


def unescape(s):
    return re.sub(r'\\(.)', lambda m: ESCAPES.get(m[1], m[1]), s)


class Line:
    __slots__ = ('pos', 'indent', 'tokens')

    def __init__(self, pos, indent, tokens):
        self.pos, self.indent, self.tokens = pos, indent, tokens


def read_lines(text, errors):
    """Logical lines. An open bracket continues the line, so long calls can be wrapped."""
    out, cur, depth = [], None, 0
    for n, raw in enumerate(text.splitlines(), 1):
        body = raw.lstrip(' \t\ufeff')
        lead = raw[:len(raw) - len(body)]
        try:
            tokens = lex(body, n, len(lead) + 1)
        except UltError as e:
            errors.append(e)
            tokens = []
        if not tokens:
            continue
        if depth == 0:
            cur = Line(tokens[0].pos, len(lead.replace('\t', '    ')), [])
        cur.tokens += tokens
        for t in tokens:
            depth += (t.text in ('(', '[')) - (t.text in (')', ']')) if t.kind == 'op' else 0
            if depth < 0:
                errors.append(UltError('unmatched %r' % t.text, t.pos))
                depth = 0
        if depth == 0:
            out.append(cur)
    if depth:
        errors.append(UltError('a bracket opened here is never closed', cur.pos))
    return out


class Parser:
    def __init__(self, text):
        self.errors = []
        self.lines = read_lines(text, self.errors)
        self.n = 0
        self.toks, self.i = [], 0

    # -- tokens

    def fail(self, msg, pos=None):
        if pos is None:
            last = self.toks[-1]
            pos = self.toks[self.i].pos if self.i < len(self.toks) else (last.pos[0], last.pos[1] + len(last.text))
        raise UltError(msg, pos)

    def peek(self, ahead=0):
        j = self.i + ahead
        return self.toks[j].text if j < len(self.toks) else ''

    def kind(self, ahead=0):
        j = self.i + ahead
        return self.toks[j].kind if j < len(self.toks) else ''

    def next(self):
        if self.i >= len(self.toks):
            self.fail('something is missing at the end')
        self.i += 1
        return self.toks[self.i - 1]

    def accept(self, text):
        if self.peek() == text and self.kind() in ('op', 'name'):
            return self.next()
        return None

    def expect(self, text, where=''):
        t = self.accept(text)
        if t is None:
            got = 'end of line' if self.i >= len(self.toks) else repr(self.peek())
            self.fail('expected %r%s, got %s' % (text, where, got))
        return t

    def ident(self, what):
        if self.kind() != 'name':
            self.fail('expected %s' % what)
        t = self.next()
        if t.text in KEYWORDS:
            self.fail('%r is a keyword' % t.text, t.pos)
        return t.text

    def string(self, what):
        if self.kind() != 'str':
            self.fail('expected %s in quotes' % what)
        return unescape(self.next().text[1:-1])

    def type_name(self):
        if self.kind() != 'name':
            self.fail('expected a type name')
        name = self.next().text
        while self.peek() in ('.', '+') and self.kind(1) == 'name':
            name += self.next().text + self.next().text
        if self.peek() == '[' and self.peek(1) == ']':
            self.i += 2
            name += '[]'
        return name

    def end(self):
        if self.i < len(self.toks):
            self.fail('unexpected %r' % self.peek())

    # -- expressions, loosest binding first

    def expr(self):
        a = self.or_expr()
        t = self.accept('if')
        if not t:
            return a
        test = self.or_expr()
        self.expect('else', ' in "a if condition else b"')
        return Cond(t.pos, test, a, self.expr())

    def logic(self, op, sub):
        first = sub()
        items, pos = [first], None
        while self.peek() == op:
            pos = self.next().pos
            items.append(sub())
        return Logic(pos, op, items) if pos else first

    def or_expr(self):
        return self.logic('||', self.and_expr)

    def and_expr(self):
        return self.logic('&&', self.comparison)

    def comparison(self):
        a = self.sum()
        if self.peek() in ('==', '!=', '<', '>', '<=', '>='):
            t = self.next()
            a = Binary(t.pos, t.text, a, self.sum())
            if self.peek() in ('==', '!=', '<', '>', '<=', '>='):
                self.fail('comparisons do not chain; join two with "&&"')
        return a

    def binary(self, ops, sub):
        a = sub()
        while self.kind() == 'op' and self.peek() in ops:
            t = self.next()
            a = Binary(t.pos, t.text, a, sub())
        return a

    def sum(self):
        return self.binary(('+', '-'), self.product)

    def product(self):
        return self.binary(('*', '/', '%'), self.unary)

    def unary(self):
        if self.kind() == 'op' and self.peek() in ('-', '!'):
            t = self.next()
            return Unary(t.pos, t.text, self.unary())
        x = self.postfix()
        while self.peek() == 'as':
            t = self.next()
            x = Cast(t.pos, x, self.type_name())
        return x

    def postfix(self):
        x = self.primary()
        while self.kind() == 'op':
            if self.peek() == '.':
                self.next()
                if self.kind() != 'name':
                    self.fail('expected a member name after "."')
                t = self.next()
                x = Member(t.pos, x, t.text)
            elif self.peek() == '(' and isinstance(x, (Name, Member)):
                x = Call(x.pos, x, self.arguments())
            elif self.peek() == '[':
                t = self.next()
                index = self.expr()
                self.expect(']')
                x = Index(t.pos, x, index)
            else:
                break
        return x

    def arguments(self):
        self.expect('(')
        out = []
        while not self.accept(')'):
            out.append(self.expr())
            if self.peek() != ')':
                self.expect(',', ' or ")" between arguments')
        return out

    def primary(self):
        if self.i >= len(self.toks):
            self.fail('the expression is incomplete')
        t = self.next()
        if t.kind == 'num':
            return Num(t.pos, float(t.text))
        if t.kind == 'str':
            return Str(t.pos, unescape(t.text[1:-1]))
        if t.kind == 'fstr':
            return self.fstring(t)
        if t.text == '(':
            items = [self.expr()]
            while self.accept(','):
                items.append(self.expr())
            self.expect(')')
            if len(items) == 1:
                return items[0]
            if len(items) > 3:
                self.fail('a vector has 2 or 3 components, got %d' % len(items), t.pos)
            return Vector(t.pos, items)
        if t.kind == 'name':
            if t.text in ('true', 'false'):
                return Bool(t.pos, t.text == 'true')
            if t.text == 'null':
                return Null(t.pos)
            if t.text == 'typeof':
                return TypeOf(t.pos, self.type_name())
            if t.text not in KEYWORDS or t.text.startswith('param') or (t.text == 'repeat' and self.peek() == '('):
                return Name(t.pos, t.text)
        self.fail('unexpected %r' % t.text, t.pos)

    def fstring(self, tok):
        """f"speed {v:F1}" -> pattern "speed {0:F1}" plus the parsed expressions."""
        s, pattern, values = tok.text[2:-1], '', []
        i = 0
        while i < len(s):
            if s[i:i + 2] in ('{{', '}}'):
                pattern += s[i:i + 2]
                i += 2
            elif s[i] == '{':
                j, depth, colon = i + 1, 0, -1
                while j < len(s) and not (s[j] == '}' and depth == 0):
                    depth += (s[j] in '([') - (s[j] in ')]')
                    if s[j] == ':' and depth == 0 and colon < 0:
                        colon = j
                    end = text_end(s, j, s[j - 1] == 'f') if s[j] == '"' else j + 1
                    j = end if end > 0 else len(s)
                pos = (tok.pos[0], tok.pos[1] + 2 + i)
                if j >= len(s):
                    self.fail('"{" is never closed; write "{{" for a literal brace', pos)
                stop = colon if colon > 0 else j
                sub = Parser('')
                sub.toks = lex(s[i + 1:stop], pos[0], pos[1] + 1)
                if not sub.toks:
                    self.fail('empty {} in the text', pos)
                values.append(sub.expr())
                width = ''
                if sub.accept(','):
                    width = ',' + ('-' if sub.accept('-') else '')
                    if not sub.peek().isdigit():
                        sub.fail('expected a width: {x,8}')
                    width += sub.next().text
                sub.end()
                pattern += '{%d%s%s}' % (len(values) - 1, width, s[stop:j])
                i = j + 1
            elif s[i] == '}':
                self.fail('single "}" in the text; write "}}"', (tok.pos[0], tok.pos[1] + 2 + i))
            elif s[i] == '\\':
                pattern += s[i:i + 2]
                i += 2
            else:
                pattern += s[i]
                i += 1
        return FStr(tok.pos, unescape(pattern), values)

    # -- lines and blocks

    def body(self, indent):
        """Statements of the block that belongs to a header at `indent`."""
        if self.n >= len(self.lines) or self.lines[self.n].indent <= indent:
            self.fail('expected an indented block after this line', self.toks[0].pos)
        inner, out = self.lines[self.n].indent, []
        while self.n < len(self.lines) and self.lines[self.n].indent > indent:
            line = self.lines[self.n]
            if line.indent != inner:
                self.errors.append(UltError('this line is not indented like the lines around it', line.pos))
                inner = min(inner, line.indent)
            stmt = self.guarded(self.statement, line)
            if stmt is not None:
                out.append(stmt)
        return out

    def guarded(self, parse, line):
        """Parse one line and its block; after an error, skip both and go on."""
        self.toks, self.i = line.tokens, 0
        self.n += 1
        try:
            return parse(line)
        except UltError as e:
            self.errors.append(e)
            while self.n < len(self.lines) and self.lines[self.n].indent > line.indent:
                self.n += 1
            return None

    def header_end(self):
        self.expect(':', ' at the end of the line')
        self.end()

    def branch_line(self, keyword, indent):
        """Step onto a following `elif`/`else` line of the same block."""
        if self.n >= len(self.lines):
            return False
        line = self.lines[self.n]
        if line.indent != indent or line.tokens[0].text != keyword:
            return False
        self.toks, self.i = line.tokens, 1
        self.n += 1
        return True

    def statement(self, line):
        t = self.toks[0]
        kw, pos, indent = t.text if t.kind == 'name' else '', t.pos, line.indent
        if kw == 'if':
            self.next()
            test = self.expr()
            self.header_end()
            arms, other = [(test, self.body(indent))], []
            while self.branch_line('elif', indent):
                test = self.expr()
                self.header_end()
                arms.append((test, self.body(indent)))
            if self.branch_line('else', indent):
                self.header_end()
                other = self.body(indent)
            return If(pos, arms, other)
        if kw == 'when':
            self.next()
            test = self.expr()
            self.header_end()
            body, other = self.body(indent), []
            if self.n < len(self.lines) and self.lines[self.n].indent == indent \
                    and self.lines[self.n].tokens[0].text == 'elif':
                raise UltError('"elif" only works with "if"; nest an "if" inside "else"', self.lines[self.n].pos)
            if self.branch_line('else', indent):
                self.header_end()
                other = self.body(indent)
            return When(pos, test, body, other)
        if kw in ('elif', 'else'):
            self.fail('%r without a matching "if" above it' % kw, pos)
        if kw == 'while':
            self.next()
            test = self.expr()
            self.header_end()
            return While(pos, test, self.body(indent))
        if kw == 'repeat' and self.peek(1) != '(':
            self.next()
            name = self.ident('a counter name: repeat <name> <count>:')
            count = self.expr()
            self.header_end()
            return Repeat(pos, name, count, self.body(indent))
        if kw == 'after':
            self.next()
            delay = self.expr()
            self.header_end()
            return After(pos, delay, self.body(indent))
        if kw == 'return':
            self.next()
            value = self.expr() if self.i < len(self.toks) else None
            self.end()
            return Return(pos, value)
        if kw in ('break', 'continue', 'pass'):
            self.next()
            self.end()
            return {'break': Break, 'continue': Continue, 'pass': Pass}[kw](pos)
        if kw == 'call':
            self.next()
            target = self.postfix()
            self.end()
            return Do(pos, Call(pos, Member(pos, target, 'Invoke'), []))
        if kw in ('use', 'static', 'const', 'expose', 'var', 'vec', 'flag', 'def', 'func', 'event', 'timer', 'prefab'):
            self.fail('%r belongs at the top level, not inside a block' % kw, pos)

        x = self.expr()
        annotation = self.type_name() if self.accept(':') else None
        if self.kind() == 'op' and self.peek() in ('=', '+=', '-=', '*=', '/='):
            op = self.next().text
            value = self.expr()
            self.end()
            return Assign(x.pos, x, op[:-1], value, annotation)
        self.end()
        return Do(pos, x)

    def declaration(self, line):
        t = self.next()
        kw, pos = t.text, t.pos
        if line.indent:
            self.fail('unexpected indentation at the top level', pos)
        if kw == 'use':
            name, path = self.ident('a name'), self.string('the object path')
            type_ = self.type_name() if self.i < len(self.toks) else ''
            d = Use(pos, name, path, type_)
        elif kw == 'prefab':
            d = Prefab(pos, self.string('the prefab path'))
        elif kw == 'static':
            name = self.ident('a name')
            self.expect('=')
            d = Static(pos, name, self.string('an assembly-qualified type name'))
        elif kw in ('const', 'expose'):
            name = self.ident('a name')
            self.expect('=')
            d = Const(pos, name, self.expr(), kw == 'expose')
        elif kw in ('var', 'vec', 'flag'):
            name = self.ident('a name')
            type_ = {'var': 'float', 'vec': 'vec3', 'flag': 'bool'}[kw]
            if kw == 'var' and self.accept(':'):
                type_ = self.type_name()
            d = State(pos, name, type_, self.expr() if self.accept('=') else None)
        elif kw == 'def':
            name = self.ident('a name')
            self.expect('(')
            params = []
            while not self.accept(')'):
                params.append(self.ident('a parameter name'))
                if self.peek() != ')':
                    self.expect(',', ' or ")"')
            self.expect('=', ' after the parameters')
            d = Def(pos, name, params, self.expr())
        elif kw == 'func':
            name = self.ident('a name')
            self.expect('(')
            params = []
            while not self.accept(')'):
                p = self.ident('a parameter name')
                type_ = self.type_name() if self.accept(':') else 'float'
                params.append((p, type_, self.expr() if self.accept('=') else None))
                if self.peek() != ')':
                    self.expect(',', ' or ")"')
            type_ = self.type_name() if self.accept('->') else None
            self.header_end()
            return Func(pos, name, params, type_, self.body(0))
        elif kw == 'event':
            target, kind = self.ident('a target name'), self.next().text if self.kind() == 'name' else ''
            if not kind:
                self.fail('event <target> <kind>:')
            self.header_end()
            return Event(pos, target, kind, self.optional_body())
        elif kw == 'timer':
            name, delay = self.ident('a name'), self.expr()
            self.header_end()
            return Timer(pos, name, delay, self.optional_body())
        else:
            self.fail('expected a declaration, "event", "timer" or "func", got %r' % kw, pos)
        self.end()
        return d

    def optional_body(self):
        if self.n < len(self.lines) and self.lines[self.n].indent > 0:
            return self.body(0)
        return []

    def program(self):
        out = []
        while self.n < len(self.lines):
            d = self.guarded(self.declaration, self.lines[self.n])
            if d is not None:
                out.append(d)
        return out


def parse(text):
    """-> (declarations, errors)"""
    p = Parser(text)
    return p.program(), p.errors
