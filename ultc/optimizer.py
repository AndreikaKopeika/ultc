"""Decisions that need the whole program: how often a list runs, how a number is best stored, and
whether a value can be computed in the only branches that use it.

Levels
  0   calls exactly as written, nothing shared or removed; for looking for a mistake
  1   constants are computed, equal calls are shared, calls without a use are removed
  2   also chooses storage, branches and call forms by their cost
  3   also copies functions and loops where that saves calls; the prefab grows

Only rewrites that give the same result for every finite number are used, at every level.
"""
from functools import partial

from .graph import EFFECT, GET, PURE, READ, SET, Op

EVERY_FRAME = ('_UpdateEvent', '_FixedUpdateEvent', '_LateUpdateEvent')
RARELY = 0.02              # weight of an event that is not run by every frame
PARAMETER = 14             # what the event passes; a branch does not get it
MOVED = 24                 # a value made of more calls than this stays where it is


def frequencies(lists):
    """id(list) -> how often it is expected to run in a frame."""
    invoked = {(b.target, b.field): b for b in lists}
    edges, opened = {}, set()
    for b in lists:
        edges[id(b)] = out = []
        for op in b.ops:
            to = op.block
            if to is None and op.method == 'Invoke':
                to = invoked.get((op.target, '_Event'))
            if to is not None:
                always = to.field == '_Event' or op.args and op.args[0].get('i') == 1 and op.args[0]['t'] == 1
                out.append((to, to.chance if not always or to.chance < 0.5 else 1.0))
                opened.add(id(to))
    order, seen = [], set()

    def visit(b):
        seen.add(id(b))
        todo = [(b, iter(edges[id(b)]))]
        while todo:
            cur, rest = todo[-1]
            for to, _ in rest:
                if id(to) in edges and id(to) not in seen:
                    seen.add(id(to))
                    todo.append((to, iter(edges[id(to)])))
                    break
            else:
                order.append(cur)
                todo.pop()

    for b in lists:
        if id(b) not in opened:
            visit(b)
    for b in lists:
        if id(b) not in seen:
            visit(b)
    weight = {id(b): 0.0 if id(b) in opened else 1.0 if b.field in EVERY_FRAME else RARELY for b in lists}
    done = set()
    for b in reversed(order):
        done.add(id(b))
        for to, chance in edges[id(b)]:
            if id(to) in weight and id(to) not in done:         # a loop leads back; its turns count once
                weight[id(to)] += weight[id(b)] * chance
    return weight


def cost(lists):
    weight = frequencies(lists)
    return sum(weight[id(b)] * len(b.ops) for b in lists)


# -- storage

def is_unit(a):
    return a['t'] == 7 and (a['x'], a['y'], a['z']) == (0.0, 1.0, 0.0)


def boxes(op):
    """(0, 1, 0) * x"""
    return op.method.startswith('UnityEngine.Vector3,') and op.method.endswith('.op_Multiply') and is_unit(op.args[0])


def unboxes(op):
    return op.method.startswith('UnityEngine.Vector3,') and op.method.endswith('.Dot') and any(map(is_unit, op.args))


def storage_votes(lists, states):
    """Calls that each stored number saves in a frame when it is kept as a float and not inside a vector.
    `states` tells for every target whether it is a float now."""
    weight = frequencies(lists)
    votes = {}
    for b in lists:
        users = {}
        for op in b.ops:
            for a in op.args:
                if 'op' in a:
                    users.setdefault(id(a['op']), []).append(op)
        for op in b.ops:
            if op.key not in states or op.kind not in (GET, SET):
                continue
            turns, turns_back = (boxes, unboxes) if states[op.key] else (unboxes, boxes)
            gain = 0
            if op.kind == GET:                      # the other form saves a conversion here, or needs one
                reads = users.get(id(op), ())
                converted = sum(map(turns, reads))
                gain = bool(converted) - (converted < len(reads))
            elif 'op' in op.args[0]:
                made = op.args[0]['op']
                if turns_back(made):
                    gain = int(len(users[id(made)]) == 1)
                elif not any(map(turns, users[id(made)])):
                    gain = -1
            votes[op.key] = votes.get(op.key, 0.0) + (-gain if states[op.key] else gain) * weight[id(b)]
    return votes


# -- sizes

def compare_sizes(lists, boxes_in):
    """abs(n) that is only compared with a constant is the length of the vector n is kept in, and abs(a - b)
    the distance of two of them. The square inside is exact except for numbers far beyond the limits below."""
    for b in lists:
        users = {}
        for op in b.ops:
            for a in op.args:
                if 'op' in a:
                    users.setdefault(id(a['op']), []).append(op)
        for op in b.ops:
            if not op.method.endswith('.Abs') or 'op' not in op.args[0]:
                continue
            taken = op.args[0]['op']
            if not unboxes(taken) or not all(map(partial(_against_constant, op, users), users.get(id(op), ()))):
                continue
            whole = next(a for a in taken.args if not is_unit(a))
            if len(users[id(taken)]) > 1 or 'op' not in whole or not _one_number(whole, boxes_in):
                continue
            made = whole['op']
            owner = taken.method.rpartition('.')[0]
            if made.method == owner + '.op_Subtraction' and len(users[id(made)]) == 1:
                op.method, op.args = owner + '.Distance', list(made.args)
            else:
                op.method, op.args = owner + '.Magnitude', [whole]


def _against_constant(size, users, op):
    plain = [a['x'] for a in op.args if a['t'] == 5]
    if op.method.endswith('.InverseLerp'):
        return len(plain) == 2 and all(1e-6 <= abs(x) <= 1e6 for x in plain)
    if op.method.endswith(('.Max', '.Min')):
        return len(plain) == 1 and 1e-6 <= plain[0] <= 1e6 and all(
            u.method.endswith('.Equals') and any(a.get('op') is size for a in u.args) for u in users.get(id(op), ()))
    return op.method.endswith('.Equals') and any(
        'op' in a and a['op'].method.endswith(('.Max', '.Min')) and any(i.get('op') is size for i in a['op'].args) for a in op.args)


def _one_number(a, boxes_in):
    """Whether x and z of a vector are always zero."""
    if 'op' not in a:
        return a['t'] == 7 and a['x'] == a['z'] == 0
    op = a['op']
    if op.kind == GET:
        return op.key in boxes_in
    if op.target is not None or not op.method.startswith('UnityEngine.Vector3,'):
        return False
    name = op.method.rpartition('.')[2]
    vectors = [i for i in op.args if i['t'] == 7 or i.get('s', '').startswith('UnityEngine.Vector3,')]
    return name in ('op_Addition', 'op_Subtraction', 'op_Multiply', 'op_Division', 'Max', 'Min', 'Lerp', 'LerpUnclamped') \
        and all(_one_number(i, boxes_in) for i in vectors)


# -- moving values into branches

def sink(lists, hidden):
    """A local that only branches read is computed in those branches, and not stored."""
    openers, sets, gets, reads_later = {}, {}, {}, set()
    for b in lists:
        for op in b.ops:
            if op.block is not None:
                openers.setdefault(id(op.block), []).append((b, op))
            if op.key in hidden and op.kind in (GET, SET):
                (gets if op.kind == GET else sets).setdefault(op.key, []).append((b, op))
                if b.field == '_Event' and op.kind == GET:      # runs apart from the list that stored the value
                    reads_later.add(op.key)
    weight = frequencies(lists)
    waiting = [key for key, found in sets.items() if len(found) == 1 and key in gets and key not in reads_later]
    places = {}
    while waiting:
        moved = [key for key in waiting if _sink_one(sets[key][0], gets, openers, weight, places)]
        waiting = [key for key in waiting if key not in moved] if moved else []


def _positions(block, known):
    if id(block) not in known:
        known[id(block)] = {id(op): i for i, op in enumerate(block.ops)}
    return known[id(block)]


def _sink_one(stored, gets, openers, weight, known):
    home, setter = stored
    reads = gets[setter.key]
    places = {id(b): b for b, _ in reads}
    if id(home) in places:
        return False
    source = setter.args[0]
    tree = _tree(source['op']) if 'op' in source else None if source['t'] == PARAMETER else []
    if tree is None:
        return False
    paths = [_path(home, b, openers) for b in places.values()]
    if None in paths:
        return False
    paid = sum(weight[id(b)] * (len(tree) - 1) for b in places.values())
    if weight[id(home)] * (1 + len(tree)) <= paid + 1e-9:
        return False
    at = _positions(home, known)
    if any(at[id(path[0][1])] < at[id(setter)] for path in paths):
        return False
    for path in paths:
        for n, (block, opener) in enumerate(path):
            end = _positions(block, known)[id(opener)]
            for leaf in tree:
                if leaf.kind in (GET, READ) and _disturbed(leaf, block.ops[at[id(leaf)] + 1 if n == 0 else 0:end]):
                    return False
    if weight[id(home)] * (1 + _only_for(home, setter, tree)) <= paid + 1e-9:
        return False
    for b in (home, *places.values()):
        known.pop(id(b), None)
    home.ops = [op for op in home.ops if op is not setter]
    for b in places.values():
        copies = {}
        for op in tree:
            args = [dict(a, op=copies[id(a['op'])]) if 'op' in a else a for a in op.args]
            copies[id(op)] = Op(op.target, op.method, args, op.kind, op.line, op.key, op.effect)
            if op.kind == GET and op.key in gets:
                gets[op.key].append((b, copies[id(op)]))
        gone = {id(op) for x, op in reads if x is b}
        for op in b.ops:
            for i, a in enumerate(op.args):
                if 'op' in a and id(a['op']) in gone:
                    op.args[i] = dict(a, op=copies[id(source['op'])]) if 'op' in source else dict(source)
        b.ops = b.ops[:b.preamble] + [copies[id(op)] for op in tree] + [op for op in b.ops[b.preamble:] if id(op) not in gone]
        share(b)
    return True


def _tree(root):
    """The calls a value is made of, first ones first; None when it cannot be computed again."""
    out, seen = [], set()

    def visit(op):
        if id(op) in seen:
            return True
        seen.add(id(op))
        if op.kind not in (PURE, GET, READ) or op.keep or len(seen) > MOVED:
            return False
        for a in op.args:
            if 'op' in a and not visit(a['op']) or a['t'] == PARAMETER:
                return False
        out.append(op)
        return True

    return out if visit(root) else None


def _path(home, block, openers):
    """[(list, the call in it that opens the next one)] from home to block, when there is exactly one way."""
    out = []
    while block is not home:
        found = openers.get(id(block), ())
        if len(found) != 1 or not block.branch or len(out) > 32:
            return None
        out.append(found[0])
        block = found[0][0]
    return out[::-1]


def _disturbed(leaf, ops):
    for op in ops:
        if op.kind == SET and leaf.kind == GET and op.key == leaf.key:
            return True
        if op.kind == EFFECT:
            e = op.effect
            if e is None or e.events or leaf.kind == READ and e.world or leaf.kind == GET and leaf.key in e.writes:
                return True
    return False


def _only_for(block, setter, tree):
    """How many calls of the tree nothing but the setter needs."""
    inside, needed = {id(op) for op in tree}, set()
    for op in reversed(block.ops):
        if op is setter or id(op) in inside and id(op) not in needed:
            continue
        needed.update(id(a['op']) for a in op.args if 'op' in a)
    return sum(id(op) not in needed for op in tree)


def share(block):
    """Use the first of several equal calls while its result still holds."""
    known, stands_for, kept = {}, {}, []
    for op in block.ops:
        for i, a in enumerate(op.args):
            if 'op' in a and id(a['op']) in stands_for:
                op.args[i] = dict(a, op=stands_for[id(a['op'])])
        if op.kind in (PURE, GET, READ) and not op.keep:
            same = (op.kind, op.target, op.method) + tuple(
                tuple((k, id(v) if k == 'op' else v) for k, v in sorted(a.items())) for a in op.args)
            if same in known:
                stands_for[id(op)] = known[same]
                continue
            known[same] = op
        else:
            for same in [s for s, other in known.items() if other.kind in (GET, READ) and _disturbed(other, [op])]:
                del known[same]
        kept.append(op)
    block.ops = kept
