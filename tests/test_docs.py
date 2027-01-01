"""The scripts shown in the documentation compile."""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'site')]

import build
import ultc

LANGUAGES = {'ult': 'ult', 'python': 'python', 'js': 'javascript', 'csharp': 'csharp', 'rust': 'rust'}
SCRIPT = re.compile(r'^event |^from ult import|= use\(|: UltScript|^use ult::', re.M)


class DocumentationTests(unittest.TestCase):
    def test_scripts(self):
        found = 0
        for name in ('README.md', 'docs/language.md', 'docs/languages.md', 'docs/toolchain.md'):
            with open(os.path.join(ROOT, name), encoding='utf-8') as f:
                text = f.read()
            for m in re.finditer(r'^```(\w+)\n(.*?)^```', text, re.M | re.S):
                if m[1] not in LANGUAGES or not SCRIPT.search(m[2]):
                    continue
                found += 1
                with self.subTest('%s:%d' % (name, text.count('\n', 0, m.start()) + 1)):
                    c = ultc.Compiler()
                    try:
                        c.compile(m[2], language=LANGUAGES[m[1]])
                    except ultc.UltError:
                        self.fail('\n'.join(map(str, c.errors)))
        self.assertGreater(found, 10)

    def test_every_function_of_the_language_is_listed(self):
        with open(os.path.join(ROOT, 'docs', 'language.md'), encoding='utf-8') as f:
            listed = set(re.findall(r'\w+', f.read()))
        old = {'dist2', 'dot2', 'vlerp', 'vlerpu', 'vmax', 'vmin', 'vmoveto', 'vslerp', 'qangle', 'qlerp', 'qslerp', 'color'}
        names = set(ultc.builtins.FUNCS) | set(ultc.builtins.SPECIAL) | set(ultc.builtins.CONSTS) | set(ultc.builtins.PROPERTIES)
        self.assertEqual(names - listed - old, set())

    def test_website(self):
        """Its scripts compile, scripts with a mistake do not, links lead somewhere, every function is described."""
        build.problems.clear()
        with tempfile.TemporaryDirectory() as out:
            build.build(Path(out))
        self.assertEqual(build.problems, [])


if __name__ == '__main__':
    unittest.main()
