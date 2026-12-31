"""Rust -> syntax tree. A script is a struct with the variables and an impl block with the functions."""
import re

from .. import analysis, api
from ..syntax import (Assign, Binary, Block, Bool, Break, Call, Cast, Cond, Const, Continue, Event, Func, If, Logic, Member, Name,
                      Null, Num, Prefab, Return, State, Str, TypeOf, UltError, Unary, Use, When, While, _node)
from .common import (CONSTRUCTORS, Text, call, counted, fail, math_call, num, one_of, round_half_away, same,
                     simple, twice)
from .curly import Curly, Lambda, unescape

TYPES = {'f32': 'float', 'f64': 'float', 'String': 'string', 'str': 'string', 'bool': 'bool', 'char': 'string'}
TYPES.update({s + n: 'int' for s in 'iu' for n in ('8', '16', '32', '64', '128', 'size')})
SAME = ('clone', 'to_owned', 'unwrap', 'into', 'as_str')
CONSTANTS = {'PI': 'PI', 'MAX': 'MAXFLOAT', 'INFINITY': 'MAXFLOAT'}

# An if or a match: arms are (test, block), a block is (statements, value or None).
IfValue = _node('IfValue', 'arms other')
Tuple = _node('Tuple', 'items')


class Rust(Curly):
    strings = r'''| (?P<str>"(?:[^"\\]|\\(?:.|\n))*") | (?P<raw>r"[^"]*"|r\#"(?:.|\n)*?"\#) | (?P<char>'(?:[^'\\]|\\.)')'''
    suffix = '(?:_?(?:f32|f64|[iu](?:8|16|32|64|128|size)))?'
    keywords = frozenset('as break const continue crate dyn else enum extern false fn for if impl in let loop match mod move mut pub '
                         'ref return static struct super trait true type unsafe use where while'.split())
    whole_division = True

    def program(self):
        self.top_level(self.item)
        self.read_functions()
        return self.out

    # -- items

    def attributes(self):
        """#[name(args)] -> [(position, name, index of the first token inside the brackets)]"""
        out = []
        while self.peek() == '#':
            self.next()
            self.accept('!')
            self.expect('[')
            pos, name = self.here(), self.next().text
            out.append((pos, name, self.i))
            depth = 1
            while depth:
                t = self.next()
                depth += (t.text == '[') - (t.text == ']') if t.kind == 'op' else 0
        return out

    def attribute(self, found, name):
        """The arguments of an attribute, or None"""
        for pos, n, start in found:
            if n == name:
                after, self.i = self.i, start
                try:
                    if self.peek() == '=':
                        self.next()
                        return pos, [self.expr()]
                    return pos, self.arguments()
                finally:
                    self.i = after
        return None

    def text_of(self, x, what):
        if not isinstance(x, Str):
            fail('expected %s in quotes' % what, x.pos)
        return x.value

    def visibility(self):
        if self.accept('pub') and self.peek() == '(':
            self.arguments()

    def item(self):
        found = self.attributes()
        if self.i >= len(self.toks):
            return
        self.visibility()
        pos, word = self.here(), self.peek()
        if word in ('use', 'extern', 'mod'):
            while not self.accept(';'):
                self.next()
        elif word in ('const', 'static'):
            self.next()
            name = self.word()
            self.expect(':')
            ty = self.type_name()
            self.expect('=')
            self.types[name] = ty
            self.out.append(Const(pos, name, self.expr(), False))
            self.expect(';')
        elif word == 'struct':
            self.next()
            self.word('the name of the struct')
            prefab = self.attribute(found, 'prefab')
            if prefab:
                self.out.append(Prefab(prefab[0], self.text_of(prefab[1][0], 'the prefab path')))
            if self.accept(';'):
                return
            self.expect('{')
            while not self.accept('}'):
                self.field()
                if self.peek() != '}':
                    self.expect(',')
        elif word == 'impl':
            self.next()
            self.type_name()
            if self.peek() != '{':
                self.fail('traits are not supported')
            self.next()
            while self.peek() not in ('}', ''):
                self.item()
            self.expect('}')
        elif word == 'fn':
            self.next()
            name = self.word('the name of the function')
            events = [(p, start) for p, n, start in found if n == 'on']
            start, ty = self.i, None
            if name == 'main':
                return self.skip(self.i)
            self.arguments_skipped()
            if self.accept('->'):
                ty = self.type_name()
            self.funcs[name], self.i = ty or 'void', start
            self.postpone(lambda: self.function(pos, name, ty, events))
        else:
            self.fail('expected use, const, struct, impl or fn, got %r' % word)

    def arguments_skipped(self):
        depth = 0
        while True:
            t = self.next().text
            depth += (t == '(') - (t == ')')
            if not depth:
                return

    def field(self):
        found = self.attributes()
        self.visibility()
        pos, name = self.here(), self.word('the name of a variable')
        self.expect(':')
        ty = self.type_name()
        self.types[name] = ty
        used, init, exposed = (self.attribute(found, n) for n in ('object', 'init', 'expose'))
        if used:
            self.out.append(Use(pos, name, self.text_of(used[1][0], 'the object path'), '' if ty == 'GameObject' else ty))
        elif exposed:
            self.out.append(Const(pos, name, exposed[1][0], True))
        else:
            value = init[1][0] if init else None
            self.out.append(State(pos, name, ty, None if isinstance(value, Null) else value))

    def type_name(self):
        while self.peek() in ('&', '*'):
            self.next()
        self.accept('mut')
        if self.accept('('):
            self.expect(')')
            return 'void'
        if self.kind() != 'name':
            self.fail('expected a type')
        name = self.next().text
        while self.peek() == '::' and self.kind(1) == 'name':
            self.next()
            name = self.next().text
        if self.accept('<'):
            inner = self.type_name()
            self.expect('>')
            if name in ('Option', 'Box', 'Rc'):
                return inner
            if name == 'Vec':
                return inner + '[]'
            self.fail('type %s<...> is not supported' % name)
        return TYPES.get(name, name)

    def function(self, pos, name, ty, events):
        self.expect('(')
        params = []
        while not self.accept(')'):
            while self.peek() in ('&', 'mut'):
                self.next()
            if not self.accept('self'):
                p = self.word('a parameter name')
                self.expect(':')
                params.append((p, self.type_name()))
            if self.peek() != ')':
                self.expect(',')
        if self.accept('->'):
            self.type_name()
        body = self.i
        for where, start in events:
            self.i = start
            self.expect('(')
            target = self.word('a field with #[object]')
            self.expect(',')
            kind = self.string_value(self.next()) if self.kind() == 'str' else self.next().text
            self.expect(')')
            self.i = body
            self.function_scope([(p, 'param%d' % i, t) for i, (p, t) in enumerate(params)])
            self.out.append(Event(where, target, kind, self.function_body(None)))
        if not events:
            named = [(p, self.param(p), t) for p, t in params]
            self.function_scope(named)
            self.out.append(Func(pos, name, [(out, t, None) for _, out, t in named], ty or 'void', self.function_body(ty)))

    def function_body(self, ty):
        stmts, last = self.value_block()
        if last is None:
            return stmts
        return stmts + self.deliver(last, (lambda x: [Return(x.pos, x)]) if ty else self.as_statement)

    # -- blocks with a value

    def value_block(self):
        """{ statements; value } -> (statements, value or None)"""
        self.expect('{')
        self.scopes.append({})
        out, last = [], None
        try:
            while not self.accept('}'):
                if self.i >= len(self.toks):
                    self.fail('"}" is missing')
                start = self.i
                try:
                    if last is not None:
                        out += self.deliver(last, self.as_statement)
                        last = None
                    made = self.statement()
                    if isinstance(made, tuple):
                        last = made[0]
                    else:
                        out += made if isinstance(made, list) else [made]
                except UltError as e:
                    self.errors.append(e)
                    self.skip(start)
        finally:
            self.scopes.pop()
        return out, last

    def block(self):
        stmts, last = self.value_block()
        return stmts + (self.deliver(last, self.as_statement) if last is not None else [])

    def as_statement(self, x):
        made = self.finish_statement(x.pos, x)
        return made if isinstance(made, list) else [made]

    def deliver(self, x, sink):
        """Statements that work out x and hand it to sink; x may be an if or a match with statements inside."""
        if not isinstance(x, IfValue):
            return sink(x)
        arms = [(t, self.deliver_block(b, sink)) for t, b in x.arms]
        other = self.deliver_block(x.other, sink) if x.other else []
        return x.before + ([If(x.pos, arms, other)] if arms else [Block(x.pos, other)])

    def deliver_block(self, body, sink):
        stmts, last = body
        return stmts + (self.deliver(last, sink) if last is not None else [])

    def pure(self, x):
        """An if or a match in the middle of an expression."""
        if isinstance(x, Tuple):
            fail('a tuple can only carry the arguments of a method: x.Method((a, b))', x.pos)
        if not isinstance(x, IfValue):
            return x
        if x.before or not x.other or any(b[0] or b[1] is None for b in [b for _, b in x.arms] + [x.other]):
            fail('inside an expression every branch has to be a single value; use "let" for this one', x.pos)
        out = self.pure(x.other[1])
        for test, body in reversed(x.arms):
            out = Cond(test.pos, test, self.pure(body[1]), out)
        return out

    # -- statements

    def statement(self):
        """Gives a tuple (expression,) when no semicolon follows it."""
        t = self.toks[self.i]
        pos, word = t.pos, t.text if t.kind == 'name' else ''
        if self.accept(';'):
            return []
        if self.peek() == '#':
            self.attributes()
            return []
        if word == 'let':
            return self.let()
        if word in ('while', 'loop'):
            self.next()
            if word == 'while' and self.peek() == 'let':
                self.fail('"while let" is not supported')
            test = Bool(pos, True) if word == 'loop' else self.expr()
            return While(pos, test, self.block())
        if word == 'for':
            return self.for_in(pos)
        if word in ('break', 'continue', 'return'):
            self.next()
            if word == 'return':
                value = None if self.peek() in (';', '}', ',') else self.raw()
                self.accept(';')
                return Return(pos, None) if value is None else self.deliver(value, lambda x: [Return(x.pos, x)])
            if self.peek() not in (';', '}', ','):
                self.fail('%s takes no value here' % word)
            self.accept(';')
            return (Break if word == 'break' else Continue)(pos)
        if t.text == '{' or word == 'unsafe':
            self.accept('unsafe')
            return Block(pos, self.block())
        if word in ('if', 'match'):
            x = self.branches()
            if self.peek() == '}':
                return (x,)
            self.accept(';')
            return self.deliver(x, self.as_statement)
        x = self.raw()
        if self.kind() == 'op' and self.peek() in ('=', '+=', '-=', '*=', '/=', '%='):
            op = self.next().text[:-1]
            value = self.raw()
            self.end_statement()
            return self.deliver(value, lambda v: [self.store(pos, self.assignable(same(x)), op, v)])
        if self.peek() in ('}', ',', ')'):
            return (x,)
        self.end_statement()
        return self.finish_statement(pos, x)

    def end_statement(self):
        if self.peek() not in ('}', ',', ')'):
            self.expect(';')

    def let(self):
        pos = self.next().pos
        self.accept('mut')
        where, name = self.here(), self.word()
        ty = self.type_name() if self.accept(':') else None
        value = self.raw() if self.accept('=') else None
        if self.peek() == 'else':
            self.fail('"let ... else" is not supported')
        self.expect(';')
        known = ty or ('float' if value is not None and self.is_float(value) else None)
        new = self.declare(name, known)
        if value is None:
            return []
        return self.deliver(value, lambda v: [Assign(pos, Name(where, new), '', v, known)])

    def for_in(self, pos):
        self.next()
        self.scopes.append({})
        name = '_' if self.accept('_') else self.word('a counter')
        self.expect('in')
        bracket = self.accept('(')
        first = self.or_level()
        inclusive = self.peek() == '..='
        if not inclusive and self.peek() != '..':
            self.fail('a loop goes over a range: for i in 0..10')
        self.next()
        last = self.or_level()
        step, back = 1, False
        if bracket:
            self.expect(')')
            while self.accept('.'):
                word = self.word('step_by or rev')
                args = self.arguments()
                if word == 'step_by' and len(args) == 1 and isinstance(args[0], Num) and not back:
                    step = int(args[0].value)
                elif word == 'rev' and step == 1:
                    back = True
                else:
                    self.fail('only .rev() or .step_by(number) can follow a range')
        if inclusive:
            last = num(pos, last.value + 1) if isinstance(last, Num) else Binary(pos, '+', last, num(pos, 1))
        new = self.declare('turn' if name == '_' else name, 'int')
        body = self.block()
        self.scopes.pop()
        if not back:
            return counted(pos, new, first, last, step, body, False)
        low = self.temp(pos)
        down = counted(pos, new + '_back', num(pos, 0), Binary(pos, '-', last, same(low)), 1, [
            Assign(pos, Name(pos, new), '', Binary(pos, '-', Binary(pos, '-', Name(pos, new + '_end'), num(pos, 1)),
                                                   Name(pos, new + '_back')), None)] + body, False)
        return [Assign(pos, low, '', first, None), Assign(pos, Name(pos, new + '_end'), '', same(last), None)] + down

    def finish_statement(self, pos, x):
        if isinstance(x, Call) and isinstance(x.fn, Member) and x.fn.name == 'otherwise' and len(x.args) == 1:
            made = self.finish_statement(pos, x.fn.obj)
            other = x.args[0]
            if isinstance(made, When) and isinstance(other, Lambda) and not made.other:
                if 'return' in analysis.exits(other.body):
                    fail('return inside otherwise() is not supported; use if and else', pos)
                return When(pos, made.test, made.body, other.body)
            fail('otherwise() follows when(...)', pos)
        return super().finish_statement(pos, x)

    # -- expressions

    def raw(self):
        """An expression that may be an if or a match with statements inside."""
        if self.kind() == 'name' and self.peek() in ('if', 'match'):
            x = self.branches()
            if self.peek() in (';', '}', ')', ',') or self.i >= len(self.toks):
                return x
            self.fail('give the value of this if or match a name first')
        return self.expr()

    def branches(self):
        t = self.next()
        out = IfValue(t.pos, [], None)
        out.before = []
        if t.text == 'match':
            return self.match(out)
        if self.peek() == 'let':
            self.fail('"if let" is not supported; compare with null: x.is_some()')
        test = self.expr()
        out.arms.append((test, self.value_block()))
        while self.accept('else'):
            if self.accept('if'):
                test = self.expr()
                out.arms.append((test, self.value_block()))
            else:
                out.other = self.value_block()
                break
        return out

    def match(self, out):
        subject = self.expr()
        if not simple(subject):
            held = self.temp(out.pos)
            out.before = [Assign(out.pos, held, '', subject, None)]
            subject = held
        self.expect('{')
        while not self.accept('}'):
            test = self.pattern(subject)
            if self.accept('if'):
                guard = self.expr()
                test = guard if test is None else Logic(guard.pos, '&&', [test, guard])
            self.expect('=>')
            body = self.arm()
            if test is None:
                if out.other is None:
                    out.other = body
            elif out.other is None:
                out.arms.append((test, body))
        return out

    def arm(self):
        if self.peek() == '{':
            body = self.value_block()
            self.accept(',')
            return body
        self.scopes.append({})
        made = self.statement()
        self.scopes.pop()
        if self.peek() != '}':
            self.accept(',')
        if isinstance(made, tuple):
            return [], made[0]
        return made if isinstance(made, list) else [made], None

    def pattern(self, subject):
        if self.accept('_'):
            return None
        tests, pos = [], self.here()
        self.accept('|')
        while True:
            first = self.unary()
            if self.peek() in ('..', '..='):
                op = '<=' if self.next().text == '..=' else '<'
                last = self.unary()
                tests.append(Logic(pos, '&&', [Binary(pos, '>=', same(subject), first), Binary(pos, op, same(subject), last)]))
            elif isinstance(first, Name) and first.id not in self.types:
                fail('a pattern is a value, a range, several of them joined with |, or _', first.pos)
            else:
                tests.append(one_of(pos, subject, [first]))
            if not self.accept('|'):
                return tests[0] if len(tests) == 1 else Logic(pos, '||', tests)

    def unary(self):
        if self.kind() == 'op' and self.peek() in ('&', '*'):
            self.next()
            self.accept('mut')
            return self.unary()
        x = super().unary() if self.peek() != '-' else self.minus()
        while self.kind() == 'name' and self.peek() == 'as':
            pos = self.next().pos
            ty = self.type_name()
            x = call(pos, 'trunc' if ty == 'int' else ty, x) if ty in ('int', 'float') else Cast(pos, x, ty)
        return x

    def minus(self):
        t = self.next()
        return Unary(t.pos, '-', self.postfix())

    def primary(self):
        t = self.toks[self.i] if self.i < len(self.toks) else None
        if t and t.kind in ('str', 'char'):
            self.next()
            return Str(t.pos, self.string_value(t))
        if t and t.kind == 'raw':
            self.next()
            return Str(t.pos, t.text[3:-2] if t.text[1] == '#' else t.text[2:-1])
        if t and (t.text in ('|', '||') and t.kind == 'op' or t.text == 'move'):
            return self.closure()
        if t and t.text == '(' and t.kind == 'op':
            return self.group()
        return super().primary()

    def closure(self):
        self.accept('move')
        pos = self.here()
        if not self.accept('||'):
            self.expect('|')
            if not self.accept('|'):
                self.fail('a closure here takes no parameters: || { ... }')
        if self.peek() == '{':
            return Lambda(pos, [], self.block())
        self.scopes.append({})
        made = self.statement()
        self.scopes.pop()
        if isinstance(made, tuple):
            made = self.as_statement(made[0])
        return Lambda(pos, [], made if isinstance(made, list) else [made])

    def string_value(self, t):
        return unescape(re.sub(r'\\\n\s*', '', t.text[1:-1]), t.pos)

    def special(self, t):
        if t.text in ('if', 'match'):
            return self.pure(self.branches())
        if t.text == 'None':
            self.next()
            return Null(t.pos)
        if t.text in ('self', 'Self') and self.peek(1) in ('.', '::'):
            self.i += 2
            at = self.next()
            if at.text not in self.types and at.text not in self.funcs:
                fail('the struct has no field %r' % at.text, at.pos)
            return Name(at.pos, at.text)
        if self.peek(1) == '!' and self.peek(2) == '(':
            self.i += 2
            return self.macro(t)
        return None

    def name(self, pos, name):
        found = self.find(name)
        if not found and name in self.types and not name.isupper():
            fail('write self.%s' % name, pos)
        return Name(pos, found or name)

    def member(self, x):
        if self.peek() == '::' and self.peek(1) == '<':
            self.i += 2
            pos, ty = self.here(), self.type_name()
            self.expect('>')
            return self.finish_call(x.pos, x, self.arguments() + [TypeOf(pos, ty)])
        out = super().member(x)
        if isinstance(x, Name) and x.id in ('f32', 'f64', 'consts', 'std', 'core'):
            if x.id in ('std', 'core') or out.name in ('consts', 'f32', 'f64'):
                return Name(out.pos, out.name)
            if out.name == 'MIN':
                return Unary(out.pos, '-', Name(out.pos, 'MAXFLOAT'))
            if out.name in CONSTANTS:
                return Name(out.pos, CONSTANTS[out.name])
            if out.name == 'TAU':
                return Binary(out.pos, '*', Name(out.pos, 'PI'), num(out.pos, 2))
        return out

    def finish_call(self, pos, fn, args):
        if len(args) == 1 and isinstance(args[0], Tuple) and isinstance(fn, Member):
            args = args[0].items
        args = [self.pure(a) for a in args]
        if isinstance(fn, Name):
            if fn.id == 'Some' and len(args) == 1:
                return args[0]
            return super().finish_call(pos, fn, args)
        if not isinstance(fn, Member):
            fail('this cannot be called', pos)
        x, name = fn.obj, fn.name
        owner = x.id if isinstance(x, Name) else ''
        if name == 'new' and owner in CONSTRUCTORS:
            return call(pos, CONSTRUCTORS[owner], *args)
        if owner == 'String':
            return args[0] if args else Str(pos, '')
        if owner in ('f32', 'f64'):
            if not args:
                fail('%s::%s needs a value' % (owner, name), pos)
            return self.float_method(pos, name, args[0], args[1:]) or fail('%s has no counterpart in the game' % name, pos)
        if owner == 'Default' or name == 'default' and not args:
            fail('write the value out', pos)
        if name.endswith('_with'):
            name = name[:-5]
        if name[:1].islower() or '_' in name:
            made = self.method(pos, name, x, args)
            if made is not None:
                return made
        out = Member(fn.pos, x, name)
        if owner[:1].isupper() and not args and self.is_property(owner, name):
            return out                      # Time::deltaTime(); Rust has no properties of a type
        return Call(fn.pos, out, args)

    @staticmethod
    def is_property(owner, name):
        types = api.load()
        ty = types.find(owner)
        return bool(ty and types.overloads(ty, 'get_' + name, static=True) and not types.overloads(ty, name, static=True))

    def method(self, pos, name, x, args):
        if name in SAME and not args:
            return x
        if name == 'to_string' and not args:
            return x if isinstance(x, Str) else call(pos, 'str', x)
        if name in ('is_null', 'is_none', 'is_some') and not args:
            return Binary(pos, '!=' if name == 'is_some' else '==', x, Null(pos))
        if name == 'len' and not args:
            return Member(pos, x, 'Length')
        if name == 'cast' and len(args) == 1 and isinstance(args[0], TypeOf):
            return Cast(pos, x, args[0].type)
        return self.float_method(pos, name, x, args)

    def float_method(self, pos, name, x, args):
        both = [x] + args
        if name in ('to_radians', 'to_degrees'):
            return Binary(pos, '*', x, Name(pos, 'DEG2RAD' if name == 'to_radians' else 'RAD2DEG'))
        if name in ('powf', 'powi'):
            return call(pos, 'pow', *both)
        if name == 'signum':
            return call(pos, 'sign', x)
        if name == 'round':
            return round_half_away(pos, x)
        if name == 'clamp':
            return call(pos, 'clamp', *both)
        if name == 'rem_euclid':
            return Binary(pos, '%', *both)
        if name == 'fract':
            return call(pos, 'rem', x, num(pos, 1))
        if name == 'mul_add' and len(args) == 2:
            return Binary(pos, '+', Binary(pos, '*', x, args[0]), args[1])
        if name == 'recip':
            return Binary(pos, '/', num(pos, 1), x)
        if name == 'ln':
            return call(pos, 'log', x)
        if name == 'trunc':
            return call(pos, 'float', call(pos, 'trunc', x))
        if name == 'log':
            return None
        return math_call(pos, name, both)

    def expr(self):
        return self.or_level()

    def arguments(self):
        self.expect('(')
        out = []
        while not self.accept(')'):
            out.append(self.raw())
            if self.peek() != ')':
                self.expect(',', ' or ")" between arguments')
        return out

    def group(self):
        """(a) or the tuple (a, b) that carries the arguments of an overloaded method"""
        alone = self.i > 0 and self.toks[self.i - 1].text == '('
        t = self.next()
        items = []
        while not self.accept(')'):
            items.append(self.pure(self.raw()))
            if self.peek() != ')':
                self.expect(',')
        if len(items) == 1:
            return items[0]
        out = Tuple(t.pos, items)
        return out if alone and self.peek() == ')' else self.pure(out)

    # -- println! and format!

    def macro(self, t):
        self.expect('(')
        if t.text not in ('println', 'print', 'format', 'eprintln', 'panic', 'matches', 'log'):
            fail('the macro %s! is not supported' % t.text, t.pos)
        if t.text == 'matches':
            subject = twice(self.expr(), 'matches!')
            self.expect(',')
            test = self.pattern(subject)
            self.expect(')')
            return test
        text = Str(t.pos, '')
        if self.kind() == 'str':
            token, values, named = self.next(), [], {}
            while self.accept(','):
                if self.peek() == ')':
                    break
                if self.kind() == 'name' and self.peek(1) == '=' and self.kind(1) == 'op':
                    name = self.next().text
                    self.next()
                    named[name] = self.pure(self.raw())
                else:
                    values.append(self.pure(self.raw()))
            text = self.formatted(token, values, named)
        self.expect(')')
        return text if t.text == 'format' else call(t.pos, 'print', text)

    def formatted(self, token, values, named):
        out, n, used = Text(token.pos), 0, set()
        for part in re.split(r'(\{\{|\}\}|\{[^{}]*\})', self.string_value(token)):
            if part in ('{{', '}}'):
                out.literal(part[0])
            elif part.startswith('{'):
                name, _, spec = part[1:-1].partition(':')
                if not name:
                    name, n = str(n), n + 1
                if name.isdigit():
                    if int(name) >= len(values):
                        fail('there is no value for %s' % part, token.pos)
                    x = values[int(name)] if int(name) not in used else same(values[int(name)])
                    used.add(int(name))
                else:
                    x = named.get(name) or self.name(token.pos, name)
                out.formatted(x, spec.replace('?', ''), token.pos)
            else:
                out.literal(part)
        return out.node()


def parse(text):
    p = Rust(text)
    return p.program(), p.errors
