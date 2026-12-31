"""Random programs: the compiled result must do what the source says.

python tests/test_random.py 5000 [first seed] [language]   runs more of them than the test suite does
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ultc
from reference import Generator, Reference, Unclear
from ultc.sim import Sim, check_bindings
from ultc.syntax import parse
from writers import CannotWrite, write

FRAMES = 4


def same(a, b):
    if isinstance(a, tuple):
        return all(map(same, a, b))
    if isinstance(a, (int, float)) and not isinstance(a, bool):
        return abs(a - b) <= 2e-3 * max(1.0, abs(a), abs(b))
    return a == b


def check(seed, language='ult', level=2):
    """-> None when both sides agree, False when the program cannot be judged, or a description."""
    source = Generator(seed).program()
    ref = Reference(parse(source)[0])
    if language != 'ult':
        try:
            source = write(source, language)
        except CannotWrite:
            return False
    compiler = ultc.Compiler(level=level)
    try:
        plan = compiler.compile(source, language=language)
    except ultc.UltError:
        return 'rejected: ' + '; '.join(map(str, compiler.errors)) + '\n' + source
    problems = check_bindings(plan)
    if problems:
        return 'does not bind: %s\n%s' % (problems[0], source)
    sim = Sim(plan)
    try:
        for frame in range(FRAMES):
            ref.fire('go')
            ref.run_waiting()
            sim.step('go')
            if sim.errors:
                return 'frame %d: %s\n%s' % (frame, sim.errors[0], source)
            for name, value in ref.state.items():
                if not same(value, sim.value(name)):
                    return 'frame %d: %s is %r, expected %r\n%s' % (frame, name, sim.value(name), value, source)
            if ref.output != sim.output:
                return 'frame %d: printed %r, expected %r\n%s' % (frame, sim.output[-4:], ref.output[-4:], source)
    except Unclear:
        return False
    return None


class RandomPrograms(unittest.TestCase):
    def test_compiled_programs_do_what_the_source_says(self):
        judged = 0
        for seed in range(400):
            result = check(seed)
            self.assertFalse(result, 'seed %d: %s' % (seed, result))
            judged += result is None
        self.assertGreater(judged, 150)

    def test_every_level(self):
        for level in (0, 1, 3):
            for seed in range(1000, 1130):
                result = check(seed, level=level)
                self.assertFalse(result, 'level %d, seed %d: %s' % (level, seed, result))

    def test_other_languages_mean_the_same(self):
        for language in ('python', 'javascript', 'csharp', 'rust'):
            with self.subTest(language):
                judged = 0
                for seed in range(150):
                    result = check(seed, language)
                    self.assertFalse(result, 'seed %d: %s' % (seed, result))
                    judged += result is None
                self.assertGreater(judged, 50)


if __name__ == '__main__':
    count, first = int(sys.argv[1]) if len(sys.argv) > 1 else 1000, int(sys.argv[2]) if len(sys.argv) > 2 else 0
    language = sys.argv[3] if len(sys.argv) > 3 else 'ult'
    level = int(sys.argv[4]) if len(sys.argv) > 4 else 2
    judged = failed = 0
    for seed in range(first, first + count):
        try:
            result = check(seed, language, level)
        except Exception as e:
            result = '%s: %s\n%s' % (type(e).__name__, e, Generator(seed).program())
        judged += result is None
        if result:
            failed += 1
            if failed <= 3:
                print('seed %d: %s' % (seed, result))
    print('%d programs, %d judged, %d failed' % (count, judged, failed))
    sys.exit(failed > 0)
