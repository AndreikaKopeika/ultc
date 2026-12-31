"""Are the scripts valid in the languages they are written in?

python tests/real_languages.py [programs] [first seed]

Writes random programs in every language, adds the examples and the files of "ultc --types", and gives
them to python, node, cargo and dotnet. A tool that is not installed is skipped. C# needs Unity:
its UnityEngine folder is found by itself or taken from UNITY_MANAGED.
"""
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.dirname(os.path.abspath(__file__))]

from reference import Generator
from ultc import stubs
from writers import CannotWrite, write

EXAMPLES = os.path.join(ROOT, 'examples', 'languages')
MANAGED = os.environ.get('UNITY_MANAGED') or (glob.glob('C:/Program Files/Unity/Hub/Editor/2021.3*/Editor/Data/Managed/UnityEngine') + [''])[0]
# Types of the game that a Unity installation does not have.
GAME_TYPES = '''
namespace SLZ.Marrow.Zones { public class ZoneEvents : UnityEngine.MonoBehaviour { } }
namespace SLZ.Marrow.Interaction { public class MarrowEntity : UnityEngine.MonoBehaviour { } }
namespace UltEvents { public class UltEventHolder : UnityEngine.MonoBehaviour { public void Invoke() { } } }
'''
PROJECT = '''<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup><TargetFramework>netstandard2.1</TargetFramework><LangVersion>9</LangVersion></PropertyGroup>
  <ItemGroup><Reference Include="%s/*.dll" /></ItemGroup>
</Project>
'''


def save(folder, name, text):
    with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
        f.write(text)


def run(folder, *command):
    p = subprocess.run(command, cwd=folder, capture_output=True, text=True, encoding='utf-8', errors='replace')
    return '' if p.returncode == 0 else (p.stdout + p.stderr)


def programs(language, count, first):
    for seed in range(first, first + count):
        try:
            yield seed, write(Generator(seed).program(), language)
        except CannotWrite:
            pass


def python(folder, count, first):
    paths = glob.glob(os.path.join(EXAMPLES, '*.py'))
    texts = [open(p, encoding='utf-8').read() for p in paths] + [text for _, text in programs('python', count, first)]
    for text in texts + [stubs.PythonStubs(stubs.Library()).text()]:
        try:
            compile(text, 'script', 'exec')
        except SyntaxError as e:
            return '%s\n%s' % (e, text)
    return ''


def javascript(folder, count, first):
    # One module that holds every script in a function of its own.
    texts = [open(p, encoding='utf-8').read() for p in glob.glob(os.path.join(EXAMPLES, '*.js'))]
    texts += [text for _, text in programs('javascript', count, first)]
    save(folder, 'all.mjs', '\n'.join('function script%d() {\n%s\n}' % (n, t) for n, t in enumerate(texts)))
    return run(folder, 'node', '--check', 'all.mjs')


def rust(folder, count, first):
    for path in glob.glob(os.path.join(EXAMPLES, '*.rs')):
        shutil.copy(path, folder)
    save(folder, 'random.rs', '#![allow(warnings)]\n' + '\n'.join('mod seed%d {\n%s\n}' % found for found in programs('rust', count, first)))
    stubs.write('rust', folder)
    return run(folder, 'cargo', 'check', '--offline', '--examples')


def csharp(folder, count, first):
    for path in glob.glob(os.path.join(EXAMPLES, '*.cs')):
        shutil.copy(path, folder)
    stubs.write('csharp', folder)
    save(folder, 'Game.cs', GAME_TYPES)
    save(folder, 'Scripts.csproj', PROJECT % MANAGED)
    out = 'using Ult;\nusing UltEvents;\nusing UnityEngine;\n'
    for seed, text in programs('csharp', count, first):
        out += re.sub(r'^using .*\n', '', text).replace('class Test', 'class Seed%d' % seed)
    save(folder, 'Random.cs', out)
    return run(folder, 'dotnet', 'build', '-nologo', '-v', 'q')


def main():
    count, first = (int(a) for a in (sys.argv[1:] + ['60', '0'][len(sys.argv) - 1:])[:2])
    checks = {python: True, javascript: shutil.which('node'), rust: shutil.which('cargo'), csharp: shutil.which('dotnet') and MANAGED}

    def check(fn):
        if not checks[fn]:
            return fn.__name__ + ': skipped, not installed'
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            problems = fn(folder, count, first)
        lines = [line for line in dict.fromkeys(problems.splitlines()) if 'warning' not in line]
        return fn.__name__ + (': valid' if not problems else ': INVALID\n' + '\n'.join(lines[:60]))

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(check, checks))
    print('\n'.join(results))
    return any('INVALID' in r for r in results)


if __name__ == '__main__':
    sys.exit(main())
