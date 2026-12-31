"""Readable views of a compiled plan: the call graph, its cost, and JSON for editors."""
from collections import Counter

from . import builtins
from .api import CLR, COLOR, FLOAT, GAMEOBJECT, INT, STRING, VEC2, VEC3, VOID, display
from .syntax import KEYWORDS, UltError

ENGINE_FIELDS = {'_FixedUpdateEvent': 'every physics step', '_UpdateEvent': 'every frame', '_LateUpdateEvent': 'every frame'}


def argument(a):
    t = a['t']
    if t == 1:
        return 'true' if a['i'] else 'false'
    if t == 2:
        return repr(a['str'])
    if t in (3, 4):
        return str(a['i'])
    if t == 5:
        return '%g' % a['x']
    if t in (6, 7, 9, 10):
        return '(%s)' % ', '.join('%g' % a[k] for k in 'xyzw' if k in a)
    if t == 13:
        return a['target'] or 'null'
    return ('param%d' if t == 14 else '$%d') % a['i']


def short(clr):
    return clr.partition(',')[0].rpartition('.')[2]


def method(c):
    owner, _, name = c['method'].rpartition('.')
    return '%s.%s' % (c['target'] or short(owner), name)


def dump(plan):
    """The graph as pseudocode. $n is the result of call n."""
    out = []
    for o in plan['objects']:
        out.append('%-28s %-24s %s' % (o['path'], short(o['component']) or 'GameObject', 'on' if o['active'] else 'off'))
    for b in plan['events']:
        out.append('\n%s  %s.%s' % (b['target'], short(b['component']), b['field']))
        for n, c in enumerate(b['calls']):
            out.append('  %4d  $%-3d %s(%s)' % (c['line'], n, method(c), ', '.join(map(argument, c['args']))))
    return '\n'.join(out)


class Cost:
    """Calls made by an event: `always`, and `most` when every branch it can open runs once."""

    def __init__(self, plan):
        self.path = {t['name']: t['path'] for t in plan['targets']}
        self.path.update((o['name'], o['path']) for o in plan['objects'])
        self.made = {o['path'] for o in plan['objects']}
        self.lists = {}
        for b in plan['events']:
            self.lists.setdefault(self.path[b['target']], {})[b['field']] = b['calls']

    def most(self, calls, stack=()):
        """-> (calls, whether a loop repeats some of them)"""
        total, loops = len(calls), False
        for c in calls:
            path = self.path.get(c['target'])
            field = {'SetActive': '_EnableEvent', 'Invoke': '_Event'}.get(c['method'])
            if path not in self.made or field is None or c['args'] and c['args'][0]['t'] == 1 and not c['args'][0]['i']:
                continue
            if path in stack:
                loops = True
            else:
                n, inner = self.most(self.lists.get(path, {}).get(field, ()), stack + (path,))
                total, loops = total + n, loops or inner
        return total, loops


def costs(plan):
    """One row per event written in the source, most expensive first."""
    cost = Cost(plan)
    rows = []
    for b in plan['events']:
        path = cost.path[b['target']]
        if path in cost.made and not path.startswith('__ultc/timer_'):
            continue
        most, loops = cost.most(b['calls'], (path,))
        rows.append({'target': b['target'], 'event': short(b['component']) + '.' + b['field'], 'field': b['field'],
                     'always': len(b['calls']), 'most': most, 'loops': loops})
    return sorted(rows, key=lambda r: -r['most'])


def stats(plan):
    rows = costs(plan)
    out = ['ultc cost report', '',
           'Each call goes through reflection, so the number of calls is the cost.', '']
    for field, when in (('_FixedUpdateEvent', 'FixedUpdate'), ('_UpdateEvent', 'Update'), ('_LateUpdateEvent', 'LateUpdate')):
        chosen = [r for r in rows if r['field'] == field]
        if chosen:
            out.append('%-12s %5d calls, %5d with every branch taken' % (
                when, sum(r['always'] for r in chosen), sum(r['most'] for r in chosen)))
    out += ['', '%7s %7s  %s' % ('always', 'at most', 'event')]
    for r in rows[:20]:
        out.append('%7d %7d%s %s %s' % (r['always'], r['most'], '+' if r['loops'] else ' ', r['target'], r['event']))
    if any(r['loops'] for r in rows[:20]):
        out.append('"+": contains a loop, counted as one turn')
    return '\n'.join(out)


def summary(plan):
    events = len(costs(plan))
    return '%d event%s, %d calls, %d generated objects' % (
        events, 's' * (events != 1), sum(len(b['calls']) for b in plan['events']), len(plan['objects']))


def line_costs(plan):
    return dict(Counter(c['line'] for b in plan['events'] for c in b['calls']))


def diagnostics(compiler):
    out = [{'severity': 'error', 'line': e.line, 'col': e.col, 'length': e.length, 'message': e.msg}
           for e in compiler.errors]
    out += [{'severity': 'warning', 'line': pos[0], 'col': pos[1], 'length': 1, 'message': msg}
            for msg, pos in compiler.notes]
    return sorted(out, key=lambda d: (d['line'], d['col']))


def symbols(compiler):
    """What the names of the file mean, for hover text and completion."""
    out = []

    def add(name, kind, ty, pos, detail=''):
        out.append({'name': name, 'kind': kind, 'type': ty, 'line': pos[0], 'detail': detail})

    declared = {getattr(d, 'name', None): d for d in compiler.program}
    for d in compiler.program:
        name, kind = getattr(d, 'name', None), type(d).__name__.lower()
        if kind in ('use', 'timer') and name in compiler.targets:
            t = compiler.targets[name]
            add(name, 'target', t['component'] or 'UnityEngine.GameObject', d.pos, t['path'] or '(prefab root)')
        elif kind == 'state' and name in compiler.states:
            add(name, 'state', compiler.states[name].ty, d.pos)
        elif kind == 'const' and name in compiler.consts:
            v = compiler.consts[name]
            add(name, 'expose' if d.exposed else 'const', v.ty, d.pos, str(v.const if v.known else v.target or 'null'))
        elif kind == 'static' and name in compiler.types:
            add(name, 'type', compiler.types[name], d.pos)
        elif kind == 'def':
            add(name, 'macro', '', d.pos, '%s(%s)' % (name, ', '.join(d.params)))
        elif kind == 'func' and declared.get(name) is d:
            add(name, 'function', d.type if isinstance(d.type, str) else '', d.pos,
                '%s(%s)' % (name, ', '.join('%s: %s' % (p[0], display(p[1])) for p in d.params)))
    return out


def local_names(compiler):
    """Names assigned inside events and functions: where they start, where their block ends, their type."""
    starts = sorted(d.pos[0] for d in compiler.program)
    found = {}
    for frame in compiler.frames:
        for sym, v in frame.items():
            end = next((n - 1 for n in starts if n > sym.pos[0]), 10 ** 9)
            found[sym.name, sym.pos[0]] = {'name': sym.name, 'line': sym.pos[0], 'end': end, 'type': getattr(v, 'ty', None) or ''}
    return list(found.values())


def language_info():
    """What the core language offers, for editors."""
    from .compiler import EVENTS
    functions = {name: [{'type': CLR[ret], 'text': '%s %s(%s)' % (display(ret), name, ', '.join(display(p) for p in sig))} for _, _, sig, ret in found]
                 for name, found in builtins.FUNCS.items()}
    results = {'vec2': VEC2, 'vec3': VEC3, 'color': COLOR, 'int': INT, 'trunc': INT, 'div': INT, 'rem': FLOAT, 'float': FLOAT, 'str': STRING, 'fmt': STRING,
               'concat': STRING, 'name_of': STRING, 'movetoangle': FLOAT, 'instantiate': GAMEOBJECT, 'print': VOID, 'destroy': VOID}
    functions.update({name: [{'type': CLR.get(results[name], results[name]), 'text': text}] for name, text in builtins.SPECIAL.items()})
    constants = {name: CLR[ty] for name, (ty, _) in builtins.CONSTS.items()}
    constants.update({name: CLR[VEC3 if name == 'gravity' else FLOAT] for name in builtins.PROPERTIES})
    return {'keywords': sorted(KEYWORDS), 'builtins': functions, 'constants': constants,
            'events': [{'name': name, 'detail': '%s.%s' % (short(owner), field)} for name, (owner, field) in EVENTS.items()]}


def explain(path, text, e):
    """An error with the line it is on."""
    if not isinstance(e, UltError) or not e.line:
        return '%s: error: %s' % (path, getattr(e, 'msg', e))
    lines = text.splitlines()
    source = lines[e.line - 1].replace('\t', ' ') if e.line <= len(lines) else ''
    return '%s:%d:%d: error: %s\n    %s\n    %s^' % (path, e.line, e.col, e.msg, source, ' ' * (max(e.col, 1) - 1))
