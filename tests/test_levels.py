"""A script does the same at every optimization level.

Every level is run with the same random inputs. After each frame the variables, the objects of the
script and everything it did to them, in order and with all arguments, must be exactly equal.

    python tests/test_levels.py [script ...]      compare the levels of these scripts and print their cost
"""
import glob
import math
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import ultc
from ultc.languages import language_of
from ultc.sim import Obj, Sim, check_bindings, text

LEVELS = 0, 1, 2, 3
ASKS = 'get_', 'Get', 'Transform', 'InverseTransform', 'Equals', 'ToString', 'CompareTag'
EACH_FRAME = '_FixedUpdateEvent', '_UpdateEvent', '_LateUpdateEvent'


class Recorder(Sim):
    """Keeps what is done to objects that are not generated ones, and makes up answers for everything
    the simulator does not know: they change from frame to frame, but are the same for every level."""

    def __init__(self, plan, seed):
        self.deeds, self.seed, self.frame = [], seed, 0
        super().__init__(plan)
        own = {t['name'] for t in plan['targets'] if t['path'].startswith('__ultc')}
        self.own = {id(self.objects[n]) for n in own}

    def instance(self, o, method, args, target, component):
        if id(o) not in self.own and not method.startswith(ASKS):
            self.deeds.append((o.name, method, flat(args)))
        self.asked = o.name
        return super().instance(o, method, args, target, component)

    def static(self, owner, method, args):
        self.asked = ''
        known = len(self.log)
        out = super().static(owner, method, args)
        if len(self.log) > known and not method.startswith(ASKS):
            self.deeds.append((owner, method, flat(args)))
        return out

    def default(self, owner, method, args, static):
        usual = super().default(owner, method, args, static)
        if not method.startswith(ASKS) or isinstance(usual, str) or usual is None:
            return usual
        r = random.Random('%s %s %s %s' % (self.seed, self.frame // 3, self.asked, method))
        if isinstance(usual, bool):
            return r.random() < 0.5
        if isinstance(usual, int):
            return r.randrange(4)
        if isinstance(usual, float):
            return r.choice((0.0, 1.0, r.uniform(-1, 1), r.uniform(-30, 30)))
        return tuple(r.uniform(-2, 2) for _ in usual) if len(usual) < 4 else usual


def flat(args):
    out = []
    for a in args:
        out += a if isinstance(a, tuple) else [text(a) if isinstance(a, Obj) else a]
    return ['nan' if isinstance(x, float) and x != x else x for x in out]


def run(plan, seed, frames):
    """Yields (what can be seen after a frame, calls so far)."""
    sim, r = Recorder(plan, seed), random.Random(seed)
    users = sorted((t['name'] for t in plan['targets'] if id(sim.objects[t['name']]) not in sim.own and '.' not in t['name']))
    paths = {sim.objects[t].path for t in users}

    def shake():
        for t in users:
            if r.random() < 0.3:
                o = sim.objects[t]
                o.pos = [r.uniform(-3, 3) for _ in range(3)]
                o.velocity = [r.uniform(-9, 9) for _ in range(3)]
                o.euler = tuple(r.uniform(-60, 60) for _ in range(3))

    shake()
    sim.begin()
    events = sorted(k for k in sim.blocks if k[0] in paths and k[2] not in EACH_FRAME)
    for sim.frame in range(frames):
        if events and r.random() < 0.5:
            path, component, field = r.choice(events)
            sim.fire_on(sim.by_path[path], component, field, (sim.objects[users[0]],))
        shake()
        sim.tick()
        seen = {s['name']: flat([sim.value(s['name'])]) for s in plan['states']}
        for t in users:
            o = sim.objects[t]
            seen['object ' + t] = flat([tuple(o.pos), tuple(o.rot), tuple(o.velocity)]) + [o.active, o.text]
        seen['what was done'], sim.deeds = sim.deeds, []
        seen['printed'] = len(sim.output), sim.output[-3:]
        seen['errors'] = len(sim.errors)
        yield seen, sim.calls


def compare(source, language='ult', seeds=range(4), frames=40):
    """-> (first difference or None, calls of every level)"""
    plans = []
    for level in LEVELS:
        plans.append(ultc.Compiler(level=level).compile(source, language=language))
        problems = check_bindings(plans[-1])
        if problems:
            return 'level %d does not bind: %s' % (level, problems[0]), None
    calls = [0] * len(LEVELS)
    for seed in seeds:
        last = []
        for frame, results in enumerate(zip(*(run(p, seed, frames) for p in plans))):
            expected = results[0][0]
            for level, (seen, _) in zip(LEVELS, results):
                for key in expected:
                    if seen[key] != expected[key]:
                        return 'seed %d, frame %d, level %d: %s is %r and not %r' % (
                            seed, frame, level, key, seen[key], expected[key]), None
            last = [n for _, n in results]
        calls = [a + b for a, b in zip(calls, last)]
    return None, [math.ceil(n / len(seeds) / frames) for n in calls]


def scripts():
    found = sorted(glob.glob(os.path.join(ROOT, 'examples', '**', '*'), recursive=True))
    return [p for p in found if p.endswith(('.ult', '.py', '.js', '.cs', '.rs'))]


# what an event passes is only known in its own list, also when a branch is the only one to use it
PARAMETERS = '''
use z "Z" SLZ.Marrow.Zones.ZoneEvents
use led "Led"
use head "Head" Transform
static OP = "Some.Type, Some.Assembly"
flag armed
var n = 0
event z zoneEnter:
    who = param0
    path = OP.Path(param0) as string
    size = head.position.y * 2 + 1
    n += 1
    if n > 1:
        OP.Use(param0, who, path)
        head.localPosition = up * size
        armed = !armed
    if armed:
        led.SetActive(true)
    else:
        led.SetActive(false)
        OP.Use(who)
'''


HEAD = 'use go "Go"\nuse tf "Arm" Transform\nvar a\nvar b\nvar k\nflag f\nflag g\nvec v\n'
CASES = {
    'the test of an if runs before the halves read anything': '''
func change() -> bool:
    b += 3
    return tf.position.x > 0
event go fixed:
    if change():
        b += 2
    else:
        b += 0.5
''',
    'both halves of a choice are the same constant': '''
event go fixed:
    v.y = (clamp(0, 0, 1) if tf.position.x > 0 else 0)
''',
    'a default is set first only when the arm does not read it': '''
event go fixed:
    a += 1
    if tf.position.x > 0:
        a = a * 2 + 1
    else:
        a = 0
    if tf.position.y > 0:
        b = tf.position.z
    else:
        b = 7
    if b > 1:
        b = 4
    else:
        b = tf.position.x
''',
    'a value is not moved past a change of what it is made of': '''
event go fixed:
    a += 0.5
    old = a * 2 + tf.position.y
    a += 1
    tf.position = up * a
    if tf.position.x > -9:
        b = old
''',
    'counters and ranges': '''
event go fixed:
    k += 1
    if k == 1:
        a += 1
    elif k == 3:
        a += 10
    elif k > 4:
        a += 100
        k = 0
    else:
        a -= 1
    if k >= 2.5:
        b += 1
    f = abs(a - b) >= 3
    g = abs(tf.position.y) < 1
''',
    'a counter that is given a fraction is not a counter': '''
event go fixed:
    k += 0.5
    if k > 2:
        a = k
        k = 0
    b = min(k, tf.position.x)
''',
    'texts': '''
event go fixed:
    k += 1
    print("{" + str(k) + "} " + str(f) + f" {tf.position.x:F1}, {k,5:F0}" + " {{0}}" + str(int(k)) + str(g))
''',
}


class LevelTests(unittest.TestCase):
    def test_cases(self):
        for name, source in CASES.items():
            with self.subTest(name):
                different, calls = compare(HEAD + source)
                self.assertIsNone(different)
                self.assertLessEqual(calls[2], calls[1])

    def test_event_parameters(self):
        self.assertIsNone(compare(PARAMETERS)[0])

    def test_examples(self):
        for path in scripts():
            with self.subTest(os.path.basename(path)), open(path, encoding='utf-8') as f:
                different, calls = compare(f.read(), language_of(path))
                self.assertIsNone(different)
                self.assertEqual(calls, sorted(calls, reverse=True), 'a higher level makes more calls')


if __name__ == '__main__':
    if len(sys.argv) == 1:
        unittest.main()
    failed = 0
    for path in sys.argv[1:]:
        with open(path, encoding='utf-8-sig') as f:
            different, calls = compare(f.read(), language_of(path))
        failed += different is not None
        print('%s: %s' % (path, different or 'the same; calls in a frame at each level: %s' % calls))
    sys.exit(failed > 0)
