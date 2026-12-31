"""The call graph: operations, what they may touch, clean-up passes, and the JSON plan."""

PURE = 'pure'          # result depends on the arguments alone
READ = 'read'          # reads the scene; merged only until something changes it
GET = 'get'            # reads storage owned by the compiler
SET = 'set'            # writes storage owned by the compiler
FILL = 'fill'          # writes one element of an argument array
EFFECT = 'effect'


class Effect:
    """What an operation may do besides returning a value."""
    __slots__ = ('writes', 'reads', 'world', 'events')

    def __init__(self, world=False, events=False):
        self.writes, self.reads = set(), set()
        self.world = world           # changes objects of the scene
        self.events = events         # may run other events of this file before it returns

    def add(self, other):
        self.writes |= other.writes
        self.reads |= other.reads
        self.world |= other.world
        self.events |= other.events


class Op:
    __slots__ = ('target', 'method', 'args', 'kind', 'key', 'effect', 'line', 'keep', 'index', 'block')

    def __init__(self, target, method, args, kind, line, key=None, effect=None):
        self.target, self.method, self.args, self.kind, self.line = target, method, args, kind, line
        self.key = key               # storage name for GET/SET, the array operation for FILL
        self.effect = effect
        self.keep = False
        self.index = -1
        self.block = None            # the branch this operation opens


class CallList:
    """One UltEvent."""

    def __init__(self, target, component, field):
        self.target, self.component, self.field = target, component, field
        self.ops = []
        self.effect = Effect()
        self.preamble = 0            # leading calls that only serve the branch mechanism
        self.optional = False        # may be dropped when it does nothing
        self.branch = False          # runs only where it is opened, at most once each time
        self.chance = 1.0            # how often it runs when the call that opens it does


def optimize(lists, hidden):
    """Drop calls nobody needs. `hidden` holds storage names the user cannot see."""
    while True:
        for block in lists:
            _drop_unused(block)
            _drop_overwritten(block)
        read = {op.key for b in lists for op in b.ops if op.kind == GET}
        dead = hidden - read
        empty = {id(b) for b in lists if b.optional and len(b.ops) <= b.preamble}
        changed = False
        for block in lists:
            keep = [op for op in block.ops
                    if not (op.kind == SET and op.key in dead)
                    and not (op.block is not None and id(op.block) in empty)]
            if len(keep) != len(block.ops):
                block.ops, changed = keep, True
        lists[:] = [b for b in lists if id(b) not in empty]
        if not changed:
            return


def _drop_unused(block):
    needed, kept = set(), []
    for op in reversed(block.ops):
        if op.kind in (SET, EFFECT) or op.keep or id(op) in needed or (op.kind == FILL and id(op.key) in needed):
            kept.append(op)
            needed.update(id(a['op']) for a in op.args if 'op' in a)
    block.ops = kept[::-1]


def _drop_overwritten(block):
    """A write is useless when the same storage is written again before anything reads it."""
    overwritten, kept = set(), []
    for op in reversed(block.ops):
        if op.kind == SET:
            if op.key in overwritten:
                continue
            overwritten.add(op.key)
        elif op.kind == GET:
            overwritten.discard(op.key)
        elif op.effect is not None:
            if op.effect.events:
                overwritten.clear()
            overwritten -= op.effect.reads
        kept.append(op)
    block.ops = kept[::-1]


def to_plan(lists, targets, objects, states, version, prefab):
    used = {b.target for b in lists} | {o.get('value') for o in objects}
    for block in lists:
        for i, op in enumerate(block.ops):
            op.index = i
            used.add(op.target)
            used.update(a.get('target') for a in op.args)
    events = []
    for block in lists:
        calls = []
        for i, op in enumerate(block.ops):
            args = []
            for a in op.args:
                if 'op' in a:
                    ref = a['op']
                    if not (0 <= ref.index < i and block.ops[ref.index] is ref):
                        raise AssertionError('value used outside its call list, line %d' % op.line)
                    a = {'t': 15, 'i': ref.index, 's': a['s']}
                args.append(a)
            calls.append({'target': op.target, 'method': op.method, 'args': args, 'line': op.line})
        events.append({'target': block.target, 'component': block.component, 'field': block.field, 'calls': calls})
    objects = [o for o in objects if o['name'] in used or not o.get('hidden')]
    made = {o['name'] for o in objects}
    return {
        'version': version, 'prefab': prefab,
        'targets': [t for t in targets if not t['path'].startswith('__ultc/') or t['path'][7:] in made],
        'objects': [{k: v for k, v in o.items() if k != 'hidden'} for o in objects],
        'states': states,
        'events': events,
    }
