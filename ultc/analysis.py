"""Tree passes that run before lowering: early exits, then the scope of every local name.

A branch is a separate UltEvent call list. It cannot jump and it cannot see the values of the
list that opened it, so both facts are worked out here: where the statements after an exit
belong, and which locals are used across lists and therefore need storage.
"""
from .syntax import (After, Assign, Block, Bool, Break, Call, Cond, Continue, Do, Guard, If, Logic, Member, Name, Node, Num,
                     Repeat, Return, Unary, UltError, Vector, When, While)

EXIT_KIND = {Return: 'return', Break: 'break', Continue: 'continue'}


def bodies(s):
    """The statement lists nested directly in a statement."""
    if isinstance(s, If):
        return [b for _, b in s.arms] + [s.other]
    if isinstance(s, When):
        return [s.body, s.other]
    if isinstance(s, (While, Repeat, After, Guard, Block)):
        return [s.body]
    return []


def exits(stmts):
    """Kinds of exit that can leave this statement list."""
    out = set()
    for s in stmts:
        if type(s) in EXIT_KIND:
            out.add(EXIT_KIND[type(s)])
        elif isinstance(s, After):
            continue                            # runs later, as its own routine
        else:
            inner = set().union(*[exits(b) for b in bodies(s)])
            out |= inner - {'break', 'continue'} if isinstance(s, (While, Repeat)) else inner
    return out


def always_exits(stmts):
    return any(type(s) in EXIT_KIND
               or isinstance(s, Block) and always_exits(s.body)
               or isinstance(s, If) and always_exits(s.other) and all(always_exits(b) for _, b in s.arms)
               for s in stmts)


def returns_early(stmts):
    """Whether a `return` has to be remembered because statements or loop turns could follow it."""
    return any(not isinstance(s, After) and (
        isinstance(s, Guard) and 'return' in s.kinds
        or isinstance(s, (While, Repeat)) and 'return' in exits(s.body)
        or any(returns_early(b) for b in bodies(s))) for s in stmts)


def size(stmts):
    return sum(1 + sum(size(b) for b in bodies(s)) for s in stmts)


def merge_halves(x, selectable, harmless):
    """`if c: a.SetActive(true) else: a.SetActive(false)` becomes `a.SetActive(c)`; the same for halves
    that assign constants. `selectable(a, b)` tells whether `a if c else b` needs no branch."""
    if isinstance(x, (list, tuple)):
        return type(x)(merge_halves(i, selectable, harmless) for i in x)
    if not isinstance(x, Node):
        return x
    x = type(x)(x.pos, *[merge_halves(getattr(x, f), selectable, harmless) for f in x.fields])
    while isinstance(x, If) and len(x.other) == 1 and isinstance(x.other[0], If):       # else: if  is  elif
        x = If(x.pos, x.arms + x.other[0].arms, x.other[0].other)
    if not isinstance(x, If) or len(x.arms) != 1 or len(x.arms[0][1]) != len(x.other) or not x.other:
        return x
    test, body = x.arms[0]
    pairs = [_differ_in_constant(a, b) for a, b in zip(body, x.other)]
    if None in pairs or sum(not isinstance(a, Bool) for _, _, a, _ in pairs) > 2 \
            or not all(selectable(a, b) for _, _, a, b in pairs):
        return x
    out = []
    if len(pairs) > 1 or not harmless(test):         # the test comes before everything the halves read
        out.append(Assign(x.pos, Name(x.pos, 'test$'), '', test, None))
        test = Name(x.pos, 'test$')
    return Block(x.pos, out + [rebuild(s, Cond(a.pos, test, a, b)) for s, rebuild, a, b in pairs])


def default_first(x, states, harmless, mentions):
    """`if c: v = f() else: v = 0` becomes `v = 0` and `if c: v = f()`, which needs no second branch.
    Only when nothing can see v in between: the first statements of the arm must be what sets it."""
    if isinstance(x, (list, tuple)):
        return type(x)(default_first(i, states, harmless, mentions) for i in x)
    if not isinstance(x, Node):
        return x
    x = type(x)(x.pos, *[default_first(getattr(x, f), states, harmless, mentions) for f in x.fields])
    if not isinstance(x, If) or len(x.arms) != 1 or not x.other:
        return x
    test, body = x.arms[0]
    for defaults, arm, holds in ((x.other, body, True), (body, x.other, False)):
        names = {s.target.id if isinstance(s, Assign) and isinstance(s.target, Name) and not s.op and s.type is None
                 and _constant(s.value) else None for s in defaults}
        if not names <= states or not _sets_first(arm, set(names), harmless, mentions):
            continue
        out = []
        if not harmless(test) or mentions(test, names):
            out.append(Assign(x.pos, Name(x.pos, 'test$'), '', test, None))
            test = Name(x.pos, 'test$')
        return Block(x.pos, out + defaults + [If(x.pos, [(test if holds else Unary(x.pos, '!', test), arm)], [])])
    return x


def _sets_first(arm, names, harmless, mentions):
    for s in arm:
        if not isinstance(s, Assign) or not isinstance(s.target, Name) or s.type is not None or not harmless(s.value) \
                or mentions(s.value, names) or s.op and s.target.id in names:
            return False
        names.discard(s.target.id)
        if not names:
            return True
    return False


def _differ_in_constant(p, q):
    """-> (statement, rebuild(statement, new value), constant, the other constant) or None"""
    if isinstance(p, Assign) and isinstance(q, Assign):
        if p.type is q.type is None and p.op == q.op and repr(p.target) == repr(q.target) and _constant(p.value) and _constant(q.value):
            return p, lambda s, v: Assign(s.pos, s.target, s.op, v, None), p.value, q.value
    elif isinstance(p, Do) and isinstance(q, Do) and isinstance(p.x, Call) and isinstance(q.x, Call):
        a, b = p.x, q.x
        if repr(a.fn) == repr(b.fn) and len(a.args) == len(b.args):
            other = [i for i, (m, n) in enumerate(zip(a.args, b.args)) if repr(m) != repr(n)]
            if len(other) == 1 and isinstance(a.args[other[0]], Bool) and isinstance(b.args[other[0]], Bool):
                n = other[0]
                return p, lambda s, v: Do(s.pos, Call(s.x.pos, s.x.fn, s.x.args[:n] + [v] + s.x.args[n + 1:])), a.args[n], b.args[n]
    return None


def _constant(x):
    return isinstance(x, (Num, Bool)) or isinstance(x, Unary) and _constant(x.x) or isinstance(x, Vector) and all(map(_constant, x.items))


def short_circuit(x, harmless):
    """`a && b` runs b only when a holds. A comparison costs less than a branch, so an operand
    becomes conditional only if running it could be noticed."""
    if isinstance(x, (list, tuple)):
        return type(x)(short_circuit(i, harmless) for i in x)
    if not isinstance(x, Node):
        return x
    x = type(x)(x.pos, *[short_circuit(getattr(x, f), harmless) for f in x.fields])
    if isinstance(x, If) and len(x.arms) == 1 and not x.other:
        test, body = x.arms[0]
        if isinstance(test, Cond) and isinstance(test.b, Bool) and not test.b.value and getattr(test, 'split', False):
            return If(x.pos, [(test.test, [short_circuit(If(x.pos, [(test.a, body)], []), harmless)])], [])
    if isinstance(x, Logic):
        for n, item in enumerate(x.items):
            if n and not harmless(item):
                first = x.items[0] if n == 1 else Logic(x.pos, x.op, x.items[:n])
                rest = item if n == len(x.items) - 1 else short_circuit(Logic(x.pos, x.op, x.items[n:]), harmless)
                both = x.op == '&&'
                out = Cond(x.pos, first, rest, Bool(x.pos, False)) if both else Cond(x.pos, first, Bool(x.pos, True), rest)
                out.split = True
                return out
    return x


def structure(stmts, warn, loop=False):
    """Move the statements that follow a possible exit under a condition."""
    out = []
    for i, s in enumerate(stmts):
        rest = stmts[i + 1:]
        if type(s) in EXIT_KIND:
            if not loop and not isinstance(s, Return):
                raise UltError('%r is only valid inside a loop' % EXIT_KIND[type(s)], s.pos)
            if rest:
                warn('this line can never run', rest[0].pos)
            return out + [s]
        leaves = exits([s])
        if leaves and rest and isinstance(s, If):
            arms = [b for _, b in s.arms] + [s.other]
            falling = [n for n, b in enumerate(arms) if not always_exits(b)]
            if not falling:
                warn('this line can never run', rest[0].pos)
                rest = []
            elif len(falling) == 1:
                arms[falling[0]] = arms[falling[0]] + [Block(rest[0].pos, rest)]
                rest, leaves = [], set()
                s = If(s.pos, [(t, b) for (t, _), b in zip(s.arms, arms)], arms[-1])
                return out + [_inner(s, warn, loop)]
        out.append(_inner(s, warn, loop))
        if leaves and rest:
            return out + [Guard(rest[0].pos, leaves, structure(rest, warn, loop))]
    return out


def _inner(s, warn, loop):
    if isinstance(s, If):
        return If(s.pos, [(t, structure(b, warn, loop)) for t, b in s.arms], structure(s.other, warn, loop))
    if isinstance(s, When):
        return When(s.pos, s.test, structure(s.body, warn, loop), structure(s.other, warn, loop))
    if isinstance(s, While):
        return While(s.pos, s.test, structure(s.body, warn, True))
    if isinstance(s, Repeat):
        return Repeat(s.pos, s.name, s.count, structure(s.body, warn, True))
    if isinstance(s, After):
        return After(s.pos, s.delay, structure(s.body, warn))
    if isinstance(s, Block):
        return Block(s.pos, structure(s.body, warn, loop))
    return s


class Local:
    """A name first assigned inside a routine. `captured`: used from a nested call list."""
    __slots__ = 'name', 'home', 'pos', 'captured', 'writes'

    def __init__(self, name, home, pos):
        self.name, self.home, self.pos = name, home, pos
        self.captured = False
        self.writes = 0


class _Resolver:
    def __init__(self, is_global, outer=()):
        self.is_global = is_global
        self.outer = outer                      # names that outlive the block they are first assigned in
        self.closed, self.escaping = set(), set()
        self.params = {}
        self.scopes = [{}]
        self.lists = [object()]

    def lookup(self, name, reads=True):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        if reads and name in self.closed:
            self.escaping.add(name)
        return None

    def use(self, sym):
        if sym.home is not self.lists[-1]:
            sym.captured = True

    def declare(self, name, pos):
        out = name in self.outer
        sym = self.scopes[0 if out else -1][name] = Local(name, self.lists[0 if out else -1], pos)
        return sym

    def close(self):
        self.closed.update(self.scopes.pop())

    def expr(self, x):
        if isinstance(x, Name):
            if x.id.startswith('param') and x.id[5:].isdigit():
                x.sym = self.params.setdefault(x.id, Local(x.id, self.lists[0], x.pos))
            else:
                x.sym = self.lookup(x.id)
            if x.sym:
                self.use(x.sym)
        elif isinstance(x, Cond):
            self.expr(x.test)
            for arm in (x.a, x.b):
                self.lists.append(object())
                self.expr(arm)
                self.lists.pop()
        elif isinstance(x, Node):
            for f in x.fields:
                self.expr(getattr(x, f))
        elif isinstance(x, list):
            for item in x:
                self.expr(item)

    def nested(self, stmts, before=None, after=None):
        self.lists.append(object())
        self.scopes.append({})
        if before is not None:
            self.expr(before)
        self.block(stmts)
        self.close()
        if after is not None:
            self.expr(after)
        self.lists.pop()

    def block(self, stmts):
        for s in stmts:
            self.statement(s)

    def statement(self, s):
        if isinstance(s, Assign):
            self.expr(s.value)
            if isinstance(s.target, Name) and not self.is_global(s.target.id):
                sym = self.lookup(s.target.id, bool(s.op))
                if sym is None and not s.op:
                    sym = self.declare(s.target.id, s.pos)
                s.target.sym = sym
                if sym:
                    sym.writes += 1
                    self.use(sym)
            else:
                self.expr(s.target)
                base = s.target
                while isinstance(base, Member):
                    base = base.obj
                if isinstance(base, Name) and base.sym:
                    base.sym.writes += 1
        elif isinstance(s, If):
            self.expr(s.arms[0][0])
            self.nested(s.arms[0][1])
            for test, body in s.arms[1:]:
                self.lists.append(object())
                self.expr(test)
                self.nested(body)
            self.nested(s.other)
            del self.lists[len(self.lists) - len(s.arms) + 1:]
        elif isinstance(s, When):
            self.expr(s.test)
            self.nested(s.body)
            self.nested(s.other)
        elif isinstance(s, While):
            self.expr(s.test)
            self.nested(s.body, after=s.test)
        elif isinstance(s, Repeat):
            self.expr(s.count)
            self.scopes.append({})
            s.sym = self.scopes[-1][s.name] = Local(s.name, self.lists[-1], s.pos)
            self.nested(s.body)
            self.scopes.pop()       # the counter ends with its loop
        elif isinstance(s, After):
            self.expr(s.delay)
            self.nested(s.body)
        elif isinstance(s, Guard):
            self.nested(s.body)
        elif isinstance(s, Block):
            self.scopes.append({})
            self.block(s.body)
            self.close()
        elif isinstance(s, Do):
            self.expr(s.x)
        elif isinstance(s, Return):
            self.expr(s.value)


class _Assigned:
    """Refuses a read of a name that some way through the code leaves without a value."""

    def __init__(self, names):
        self.names, self.sure = names, set()

    def read(self, x):
        for n in walk(x):
            if isinstance(n, Name) and n.id in self.names and n.id not in self.sure:
                raise UltError('%r may have no value here; give it one before the block that assigns it' % n.id, n.pos)

    def branch(self, stmts):
        """-> the names that are sure to have a value when this list ends; None if it never does"""
        outer, self.sure = self.sure, set(self.sure)
        self.block(stmts)
        inner, self.sure = self.sure, outer
        return None if always_exits(stmts) else inner

    def block(self, stmts):
        for s in stmts:
            if isinstance(s, If):
                ends = []
                for test, body in s.arms:
                    self.read(test)
                    ends.append(self.branch(body))
                ends = [e for e in ends + [self.branch(s.other)] if e is not None]
                if ends:
                    self.sure = set.intersection(*ends)
            elif isinstance(s, Block):
                self.block(s.body)
            elif isinstance(s, Guard):
                self.block(s.body)
            elif bodies(s):
                self.read([getattr(s, f) for f in ('test', 'count', 'delay') if hasattr(s, f)])
                outer, self.sure = self.sure, self.sure | {getattr(s, 'name', None)}
                for b in bodies(s):
                    self.branch(b)
                self.sure = outer
            elif isinstance(s, Assign):
                self.read(s.value)
                if isinstance(s.target, Name) and not s.op:
                    self.sure.add(s.target.id)
                else:
                    self.read(s.target)
            else:
                self.read(s)


def resolve(stmts, params, is_global):
    """Bind local names. -> ([Local per parameter], {'param0': Local, ...} actually used)"""
    r = _Resolver(is_global)
    r.block(stmts)
    r = _Resolver(is_global, r.escaping - {name for name, _ in params})
    if r.outer:
        _Assigned(r.outer).block(stmts)
    out = []
    for name, pos in params:
        sym = r.declare(name, pos)
        sym.writes = 1
        out.append(sym)
    r.block(stmts)
    return out, r.params


def walk(x):
    """Every node below x, x included."""
    if isinstance(x, Node):
        yield x
        for f in x.fields:
            yield from walk(getattr(x, f, None))
    elif isinstance(x, (list, tuple)):
        for item in x:
            yield from walk(item)


def assigned(stmts):
    """Names assigned anywhere in the statements, including through `x.y = ...`."""
    out = set()
    for n in walk(stmts):
        if isinstance(n, Assign):
            base = n.target
            while isinstance(base, Member):
                base = base.obj
            if isinstance(base, Name):
                out.add(base.id)
    return out


