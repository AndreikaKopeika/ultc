"""C# -> syntax tree. A script is one class with fields and methods, as a MonoBehaviour is."""
import re

from ..syntax import (Assign, Binary, Call, Cast, Cond, Const, Event, Func, Member, Name, Null, Num, Prefab, Return, State,
                      Str, TypeOf, UltError, Use)
from .common import CONSTRUCTORS, Text, call, fail, num, same, simple, spaced
from .curly import Curly, Lambda, unescape

TYPES = {'float': 'float', 'double': 'float', 'decimal': 'float', 'int': 'int', 'uint': 'int', 'long': 'int', 'ulong': 'int',
         'short': 'int', 'ushort': 'int', 'byte': 'int', 'sbyte': 'int', 'bool': 'bool', 'string': 'string', 'char': 'string',
         'object': 'object', 'void': 'void'}
MODIFIERS = ('public', 'private', 'protected', 'internal', 'static', 'readonly', 'const', 'sealed', 'partial', 'override',
             'virtual', 'new', 'unsafe', 'volatile', 'abstract')
UNITY_EVENTS = {
    'Awake': 'awake', 'Start': 'start', 'OnEnable': 'enable', 'OnDisable': 'disable', 'OnDestroy': 'destroy',
    'Update': 'update', 'FixedUpdate': 'fixed', 'LateUpdate': 'late',
    'OnTriggerEnter': 'triggerEnter', 'OnTriggerStay': 'triggerStay', 'OnTriggerExit': 'triggerExit',
    'OnCollisionEnter': 'collisionEnter', 'OnCollisionStay': 'collisionStay', 'OnCollisionExit': 'collisionExit',
}
OURS = ('Prefab', 'Use', 'Expose', 'On')
ROOT = {'gameObject': 'GameObject', 'transform': 'Transform'}
OWN_METHODS = ('GetComponent', 'GetComponentInChildren', 'GetComponentInParent', 'GetComponents', 'GetComponentsInChildren', 'CompareTag')


class CSharp(Curly):
    strings = r'''| (?P<verb>(?:\$@|@\$?)"(?:[^"]|"")*") | (?P<tmpl>\$"(?:\{\{|\{[^{}\n]*\}|[^"\\\n{]|\\.)*") | (?P<str>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)+')'''
    suffix = '[fFdDmMuUlL]{0,2}'
    keywords = frozenset('as base break case catch class const continue default delegate do else enum event explicit extern finally '
                         'for foreach goto if implicit in interface is lock namespace new operator out override params private '
                         'protected public readonly ref return sealed sizeof static struct switch this throw try typeof unsafe '
                         'using virtual while'.split())
    whole_division = True
    names = {'when': 'When', 'after': 'After'}

    def __init__(self, text):
        super().__init__(re.sub(r'(?m)^([ \t]*)#.*$', '', text))        # #region, #if
        self.root_used = set()

    def program(self):
        self.top_level(self.outer)
        self.read_functions()
        root = [Use((1, 1), n, '', '' if n == 'gameObject' else ROOT[n]) for n in sorted(self.root_used)]
        return root + self.out

    # -- the file and the class

    def outer(self):
        if self.accept('using'):
            while not self.accept(';'):
                self.next()
            return
        if self.accept('namespace'):
            while self.kind() == 'name' or self.peek() == '.':
                self.next()
            if not self.accept(';'):
                self.expect('{')
            return
        if self.accept('}'):
            return
        attributes, _ = self.attributes(), self.modifiers()
        for pos, name, args in attributes:
            if name == 'Prefab':
                self.out.append(Prefab(pos, self.text_of(args, 0, 'the prefab path', pos)))
        if not self.accept('class'):
            self.fail('expected a class with the script in it')
        self.word('the name of the class')
        while self.peek() != '{':
            self.next()
        self.next()
        while not self.accept('}'):
            if self.i >= len(self.toks):
                self.fail('"}" is missing')
            start = self.i
            self.scopes = []
            try:
                self.class_member()
            except UltError as e:
                self.errors.append(e)
                self.skip(start)

    def attributes(self):
        out = []
        while self.peek() == '[':
            self.next()
            while not self.accept(']'):
                pos, name = self.here(), self.word('an attribute')
                while self.accept('.'):
                    name = self.word('an attribute')
                args = []
                if self.peek() == '(' and name in OURS:
                    args = self.arguments()
                elif self.peek() == '(':
                    self.balanced()
                out.append((pos, name, args))
                self.accept(',')
        return out

    def balanced(self):
        depth = 0
        while True:
            t = self.next().text
            depth += (t == '(') - (t == ')')
            if not depth:
                return

    def modifiers(self):
        out = set()
        while self.peek() in MODIFIERS and self.kind() == 'name':
            out.add(self.next().text)
        return out

    def text_of(self, args, i, what, pos):
        if i < len(args) and isinstance(args[i], (Str, Name)):
            return args[i].value if isinstance(args[i], Str) else args[i].id
        fail('expected %s in quotes' % what, pos)

    def class_member(self):
        attributes, modifiers = self.attributes(), self.modifiers()
        ours = {name: (pos, args) for pos, name, args in attributes if name in OURS}
        if self.peek() in ('class', 'struct', 'enum', 'interface', 'event', 'delegate'):
            self.fail('%r inside the script class is not supported' % self.peek())
        pos = self.here()
        ty = self.type_name()
        name_pos, name = self.here(), self.word('a name')
        if self.peek() == '(':
            self.funcs[name] = ty
            events = [(p, a) for p, n, a in attributes if n == 'On']
            return self.postpone(lambda: self.method(name_pos, name, ty, events))
        if self.peek() == '{' or self.peek() == '=>':
            self.fail('properties are not supported; use a field or a method')
        while True:
            value = None
            if self.accept('='):
                self.expected = ty
                value = self.expr()
            self.field(name_pos, name, ty, value, modifiers, ours)
            if not self.accept(','):
                break
            name_pos, name = self.here(), self.word('a name')
        self.expect(';')

    def field(self, pos, name, ty, value, modifiers, ours):
        if ty in (None, 'void'):
            fail('a field needs a type', pos)
        self.types[name] = ty
        if 'Use' in ours:
            return self.out.append(Use(pos, name, self.text_of(ours['Use'][1], 0, 'the object path', pos),
                                       '' if ty.split('.')[-1] == 'GameObject' else ty))
        empty = value is None or isinstance(value, Null)
        if 'Expose' in ours and empty:
            fail('an exposed field needs a value', pos)
        if not empty and ('Expose' in ours or modifiers & {'const', 'readonly'}):
            if ty == 'int' and not isinstance(value, Num):
                value = call(pos, 'int', value)
            return self.out.append(Const(pos, name, value, 'Expose' in ours))
        self.out.append(State(pos, name, ty, None if empty else value))

    def type_name(self):
        """-> the type, or None for var"""
        if self.kind() != 'name':
            self.fail('expected a type')
        t = self.next()
        if t.text in self.keywords:
            self.fail('expected a type, got %r' % t.text, t.pos)
        name = TYPES.get(t.text, t.text)
        while self.peek() == '.' and self.kind(1) == 'name':
            self.next()
            name += '.' + self.next().text
        self.accept('?')
        if self.peek() == '[' and self.peek(1) == ']':
            self.i += 2
            name += '[]'
        return None if name == 'var' else name.replace('UnityEngine.', '') if name.count('.') == 1 else name

    def method(self, pos, name, ty, events):
        self.expect('(')
        params, defaults = [], []
        while not self.accept(')'):
            if self.peek() in ('ref', 'out', 'in', 'params'):
                self.fail('%r parameters are not supported' % self.peek())
            kind, p = self.type_name(), self.word('a parameter name')
            params.append((p, kind))
            defaults.append(self.expr() if self.accept('=') else None)
            if self.peek() != ')':
                self.expect(',')
        targets = []
        for where, args in events:
            if not args or len(args) > 2:
                fail('write it as [On(nameof(target), "event")]', where)
            root = len(args) == 1
            if root:
                self.root_used.add('gameObject')
            targets.append((where, 'gameObject' if root else self.text_of(args, 0, 'the target', where),
                            self.text_of(args, len(args) - 1, 'the event', where)))
        if not targets and name in UNITY_EVENTS and ty == 'void':
            self.root_used.add('gameObject')
            targets = [(pos, 'gameObject', UNITY_EVENTS[name])]
        for n, (where, target, kind) in enumerate(targets):
            start = self.i
            self.function_scope([(p, 'param%d' % i, t) for i, (p, t) in enumerate(params)])
            self.out.append(Event(where, target, kind, self.method_body(ty)))
            if n < len(targets) - 1:
                self.i = start
        if not targets:
            named = [(p, self.param(p), t) for p, t in params]
            self.function_scope(named)
            self.out.append(Func(pos, name, [(out, t, d) for (_, out, t), d in zip(named, defaults)], ty, self.method_body(ty)))

    def method_body(self, ty):
        if self.peek() == '=>':
            pos = self.next().pos
            if ty == 'void':
                made = self.expression_statement()
                out = made if isinstance(made, list) else [made]
            else:
                out = [Return(pos, self.expr())]
            self.expect(';')
            return out
        return self.block()

    # -- statements

    def statement(self):
        if self.kind() == 'name' and self.peek() in ('foreach', 'try', 'throw', 'using', 'lock', 'goto', 'yield'):
            self.fail('%r cannot be translated: UltEvents has nothing like it' % self.peek())
        return super().statement()

    def is_declaration(self):
        """Type name =  |  Type name;  |  Type name,  |  Type name :"""
        j = self.i
        if self.kind() != 'name' or self.peek() in self.keywords and self.peek() != 'const':
            return False
        if self.peek() == 'const':
            return True
        j += 1
        text = lambda n: self.toks[n].text if n < len(self.toks) else ''
        while text(j) == '.' and self.toks[j + 1].kind == 'name':
            j += 2
        if text(j) == '?' and j + 2 < len(self.toks) and self.toks[j + 1].kind == 'name' and text(j + 2) in ('=', ';'):
            return True
        if text(j) == '[' and text(j + 1) == ']':
            j += 2
        return j + 1 < len(self.toks) and self.toks[j].kind == 'name' and text(j) not in self.keywords and text(j + 1) in ('=', ';', ',')

    def declaration_statement(self):
        if not self.is_declaration():
            return None
        self.accept('const')
        ty, out = self.type_name(), []
        while True:
            pos, name = self.here(), self.word()
            value = None
            if self.accept('='):
                self.expected = ty
                value = self.expr()
            known = ty or ('float' if value is not None and self.is_float(value) else None)
            new = self.declare(name, known)
            if value is not None:
                out.append(Assign(pos, Name(pos, new), '', value, known))
            if not self.accept(','):
                return out

    def finish_statement(self, pos, x):
        if isinstance(x, Call) and isinstance(x.fn, Name) and x.fn.id == 'StartCoroutine':
            fail('coroutines are not supported; use After(seconds, () => { ... })', pos)
        return super().finish_statement(pos, x)

    # -- expressions

    expected = None

    def expr(self):
        pos = self.here()
        if self.peek() == '(' and self.peek(1) == ')' and self.peek(2) == '=>':
            self.i += 3
            return Lambda(pos, [], self.lambda_body({}))
        if self.kind() == 'name' and self.peek(1) == '=>' and self.peek() != '_':
            self.fail('a function here takes no parameters: () => { ... }')
        x = super().expr()
        while self.kind() == 'name' and self.peek() == 'switch':
            x = self.switch_expression(x)
        return x

    def level(self, n):
        a = super().level(n)
        while n == 4 and self.kind() == 'name' and self.peek() in ('is', 'as'):      # as tight as < and >
            pos, word = self.here(), self.next().text
            if word == 'as':
                a = Cast(pos, a, self.type_name())
                continue
            op = '!=' if self.accept('not') else '=='
            if self.peek() != 'null':
                self.fail('"is" works only with null here')
            self.next()
            a = Binary(pos, op, a, Null(pos))
        return a

    def switch_expression(self, subject):
        pos = self.next().pos
        if not simple(subject):
            fail('switch needs this value several times; give it a name first', subject.pos)
        self.expect('{')
        arms, other = [], None
        while not self.accept('}'):
            if self.accept('_'):
                self.expect('=>')
                other = self.expr()
            else:
                test = self.or_level()
                self.expect('=>')
                arms.append((Binary(test.pos, '==', same(subject), test), self.expr()))
            if self.peek() != '}':
                self.expect(',')
        if other is None:
            fail('this switch needs a "_ =>" arm for all other values', pos)
        for test, value in reversed(arms):
            other = Cond(test.pos, test, value, other)
        return other

    def unary(self):
        ty = self.cast_ahead()
        if ty:
            pos = self.here()
            self.next()
            ty = self.type_name()
            self.expect(')')
            x = self.unary()
            if ty == 'int':
                return call(pos, 'trunc', x)
            if ty in ('float', 'string'):
                return call(pos, 'float' if ty == 'float' else 'str', x)
            return Cast(pos, x, ty)
        return super().unary()

    def cast_ahead(self):
        """Whether "(Type)" stands before a value, by the rule C# itself uses."""
        if self.peek() != '(' or self.kind(1) != 'name' or self.kind() != 'op':
            return False
        j = 2
        while self.peek(j) == '.' and self.kind(j + 1) == 'name':
            j += 2
        if self.peek(j) == '[' and self.peek(j + 1) == ']':
            j += 2
        if self.peek(j) != ')':
            return False
        if self.peek(1) in TYPES:
            return True
        after = self.peek(j + 1)
        return self.kind(j + 1) in ('num', 'str', 'tmpl', 'verb') or after in ('(', '!') and self.kind(j + 1) == 'op' or \
            self.kind(j + 1) == 'name' and after not in ('is', 'as', 'switch')

    def special(self, t):
        if t.text == 'null' or t.text == 'default':
            self.next()
            return Null(t.pos)
        if t.text == 'this':
            self.next()
            if self.peek() != '.':
                fail('"this" alone means nothing here; use gameObject', t.pos)
            self.next()
            at = self.next()
            return self.field_name(at.pos, at.text)
        if t.text in ('typeof', 'nameof') and self.peek(1) == '(':
            self.i += 2
            if t.text == 'typeof':
                ty = self.type_name()
                self.expect(')')
                return TypeOf(t.pos, ty)
            x = self.expr()
            self.expect(')')
            return Str(t.pos, x.id if isinstance(x, Name) else x.name)
        if t.text == 'new':
            return self.new()
        if t.text in TYPES and self.peek(1) == '.':
            self.next()
            return Name(t.pos, {'string': 'String', 'int': 'Int32', 'float': 'Single'}.get(t.text, t.text))
        return None

    def new(self):
        pos = self.next().pos
        ty = self.expected if self.peek() == '(' else self.type_name()
        args = self.arguments() if self.peek() == '(' else []
        if self.peek() == '{' or ty not in CONSTRUCTORS:
            fail('only Vector2, Vector3 and Color can be created; use Instantiate() for objects', pos)
        if ty == 'Vector3' and len(args) == 2:
            args.append(num(pos, 0))
        return call(pos, CONSTRUCTORS[ty], *(args or [num(pos, 0)] * (2 if ty == 'Vector2' else 3)))

    def field_name(self, pos, name):
        if name not in self.types and name in ROOT:
            self.root_used.add(name)
        return Name(pos, name)

    def name(self, pos, name):
        found = self.find(name)
        if found:
            return Name(pos, found)
        if name in OWN_METHODS and name not in self.funcs:
            self.root_used.add('gameObject')
            return Member(pos, Name(pos, 'gameObject'), name)
        return self.field_name(pos, name)

    def primary(self):
        t = self.toks[self.i] if self.i < len(self.toks) else None
        if t and t.kind == 'str':
            self.next()
            return Str(t.pos, unescape(t.text[1:-1], t.pos))
        if t and t.kind == 'tmpl':
            return self.template(self.next(), 2, False)
        if t and t.kind == 'verb':
            self.next()
            if '$' in t.text[:2]:
                return self.template(t, 3, True)
            return Str(t.pos, t.text[2:-1].replace('""', '"'))
        x = super().primary()
        if isinstance(x, (Name, Member)) and self.generic_ahead():
            return self.generic(x)
        return x

    def generic_ahead(self):
        """<Type>( or <Type>."""
        j = 1
        if self.peek() != '<' or self.kind(1) != 'name':
            return False
        while self.kind(j) == 'name' or self.peek(j) in ('.', ',', '[', ']'):
            j += 1
        return self.peek(j) == '>' and self.peek(j + 1) == '('

    def generic(self, x):
        self.expect('<')
        pos, ty = self.here(), self.type_name()
        self.expect('>')
        return self.finish_call(x.pos, x, self.arguments() + [TypeOf(pos, ty)])

    def member(self, x):
        out = super().member(x)
        return self.generic(out) if self.generic_ahead() else out

    def template(self, t, start, verbatim):
        text, s, i = Text(t.pos), t.text, start
        base = self.starts[t.pos[0] - 1] + t.pos[1] - 1
        while i < len(s) - 1:
            if s[i:i + 2] in ('{{', '}}'):
                text.literal(s[i])
                i += 2
            elif s[i] == '{':
                depth, j, colon, comma = 0, i + 1, 0, 0
                while j < len(s) and not (s[j] == '}' and depth == 0):
                    depth += (s[j] in '([') - (s[j] in ')]')
                    if s[j] == ':' and not depth and not colon:
                        colon = j
                    if s[j] == ',' and not depth and not colon:
                        comma = j
                    j += 1
                x = self.inside(base + i + 1, base + (comma or colon or j))
                width = s[comma + 1:colon or j].strip() if comma else ''
                text.value(x, s[colon + 1:j] if colon else '', width)
                i = j + 1
            else:
                j = i + (2 if s[i] == '\\' and not verbatim or verbatim and s[i:i + 2] == '""' else 1)
                text.literal('"' if verbatim and s[i] == '"' else s[i] if verbatim else unescape(s[i:j], t.pos))
                i = j
        return text.node()

    def finish_call(self, pos, fn, args):
        name = fn.id if isinstance(fn, Name) else ''
        if name in self.funcs:
            return super().finish_call(pos, fn, args)
        if name == 'print':
            return call(pos, 'print', *args)
        if name in ('Destroy', 'Instantiate'):
            return call(pos, name.lower(), *args)
        if isinstance(fn, Member):
            owner = fn.obj.id if isinstance(fn.obj, Name) else ''
            if owner == 'Debug' and fn.name == 'Log':
                return call(pos, 'print', spaced(pos, args))
            if owner in ('Object', 'UnityEngine') and fn.name in ('Destroy', 'Instantiate'):
                return call(pos, fn.name.lower(), *args)
            if owner == 'String' and fn.name == 'Format' and args and isinstance(args[0], Str):
                return call(pos, 'fmt', *args)
            if owner in ('Int32', 'Single') and fn.name == 'Parse' and len(args) == 1:
                return call(pos, 'int' if owner == 'Int32' else 'float', *args)
            if fn.name == 'ToString' and not args:
                return call(pos, 'str', fn.obj)
            if fn.name == 'ToString' and len(args) == 1 and isinstance(args[0], Str):
                text = Text(pos)
                text.value(fn.obj, args[0].value)
                return text.node()
        return super().finish_call(pos, fn, args)


def parse(text):
    p = CSharp(text)
    return p.program(), p.errors
