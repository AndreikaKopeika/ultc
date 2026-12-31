"""Command line: `ultc` compiles a file, `ultsim` runs one without Unity."""
import argparse
import json
import os
import sys

from . import report
from .printer import to_ult
from .compiler import VERSION, Compiler
from .languages import language_of
from .syntax import UltError


def read(path):
    with open(path, encoding='utf-8-sig') as f:
        return f.read()


def compile_file(path, prefab='', overrides=None, text=None, level=2):
    """-> (compiler, source text, plan or None). The errors are in compiler.errors."""
    text = read(path) if text is None else text
    c = Compiler(level=level)
    try:
        return c, text, c.compile(text, prefab, overrides, language_of(path))
    except UltError as e:
        if e not in c.errors:
            c.errors.append(e)
        return c, text, None


def add_level(ap):
    ap.add_argument('-O', dest='level', type=int, choices=range(4), default=2, metavar='LEVEL',
                    help='0: calls as written; 1: no needless calls; 2: fewest calls (default); 3: also a bigger prefab for speed')


def settings(items, ap):
    out = {}
    for item in items:
        name, eq, value = item.partition('=')
        if not eq:
            ap.error('--set needs name=value, got %r' % item)
        out[name.strip()] = value
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ultc', description='Compile a .ult, .py, .js, .cs or .rs file into a plan of UltEvents calls.')
    ap.add_argument('source', nargs='?', help='the script; with --types a folder')
    ap.add_argument('--stdin', action='store_true', help='read the text from the input; the name of the script still tells the language')
    ap.add_argument('--info', action='store_true', help='print the keywords, functions and events of the language as JSON')
    ap.add_argument('--types', choices=('python', 'javascript', 'csharp', 'rust'),
                    help='write the files that let an editor complete scripts of this language into the folder')
    ap.add_argument('-o', '--out', help='where to write the plan (default: next to the source, .json)')
    ap.add_argument('-p', '--prefab', default='', help='prefab the plan is for; overrides the "prefab" line of the source')
    ap.add_argument('--set', action='append', default=[], metavar='NAME=VALUE', help='replace the value of an "expose" constant')
    add_level(ap)
    ap.add_argument('--check', action='store_true', help='report mistakes, write nothing')
    ap.add_argument('--dump', action='store_true', help='print the call graph, write nothing')
    ap.add_argument('--stats', action='store_true', help='print how many calls every event makes')
    ap.add_argument('--ult', action='store_true', help='print the program in the core language, write nothing')
    ap.add_argument('--json', action='store_true', help='print diagnostics, plan, costs and symbols as JSON, write nothing')
    ap.add_argument('--quiet', action='store_true', help='print only errors and warnings')
    ap.add_argument('--strict', action='store_true', help='treat warnings as errors')
    ap.add_argument('--require-prefab', action='store_true', help='fail when no prefab is given')
    ap.add_argument('--warnings', action='store_true', help=argparse.SUPPRESS)      # always shown since 3.0
    ap.add_argument('--version', action='version', version='ultc ' + VERSION)
    args = ap.parse_args(argv)
    if args.info:
        json.dump(report.language_info(), sys.stdout)
        return 0
    if args.source is None:
        ap.error('name a script')
    if args.types:
        from . import stubs
        print('\n'.join(stubs.write(args.types, args.source)))
        return 0

    try:
        c, text, plan = compile_file(args.source, args.prefab, settings(args.set, ap),
                                      sys.stdin.buffer.read().decode('utf-8-sig') if args.stdin else None, args.level)
    except (OSError, UnicodeDecodeError) as e:
        print('ultc: %s' % e, file=sys.stderr)
        return 2
    if args.json:
        json.dump({'version': VERSION, 'ok': plan is not None, 'diagnostics': report.diagnostics(c),
                   'symbols': report.symbols(c), 'locals': report.local_names(c), 'exposed': c.exposed, 'plan': plan,
                   'costs': report.costs(plan) if plan else [],
                   'lines': [{'line': k, 'calls': v} for k, v in sorted(report.line_costs(plan).items())] if plan else []},
                  sys.stdout)
        return 0 if plan else 1

    for msg, pos in c.notes:
        print('%s:%d:%d: warning: %s' % (args.source, pos[0], pos[1], msg), file=sys.stderr)
    if plan is None:
        for e in c.errors:
            print(report.explain(args.source, text, e), file=sys.stderr)
        return 1
    if args.strict and c.notes:
        return 1
    writes = not (args.check or args.dump or args.ult)
    if writes and not plan['prefab']:
        msg = 'no -p <prefab> and no "prefab" line; the plan will need an object selected in Unity'
        print('%s: %s: %s' % (args.source, 'error' if args.require_prefab else 'warning', msg), file=sys.stderr)
        if args.require_prefab:
            return 1
    if args.ult:
        print(to_ult(c.source), end='')
        return 0
    if args.dump:
        print(report.dump(plan))
    if args.stats:
        print(report.stats(plan))
    if writes:
        out = args.out or os.path.splitext(args.source)[0] + '.json'
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(plan, f, separators=(',', ':'))
    if not args.quiet:
        print('%s%s' % (report.summary(plan), ' -> ' + out if writes else ''))
    return 0


def simulate(argv=None):
    from .sim import Sim, StackOverflow
    ap = argparse.ArgumentParser(prog='ultsim', description='Run a .ult file or a plan without Unity and print its state.')
    ap.add_argument('source', help='.ult source or .json plan')
    ap.add_argument('--event', metavar='TARGET[:FIELD]', help='run only this event, e.g. button or go:_FixedUpdateEvent; '
                                                             'without it whole frames are run')
    ap.add_argument('--steps', type=int, default=1, help='number of frames or runs (default 1)')
    ap.add_argument('--trace', action='store_true', help='print every call and its result')
    add_level(ap)
    args = ap.parse_args(argv)
    if args.source.endswith('.json'):
        plan = json.loads(read(args.source))
    else:
        c, text, plan = compile_file(args.source, level=args.level)
        if plan is None:
            for e in c.errors:
                print(report.explain(args.source, text, e), file=sys.stderr)
            return 1
    sim = Sim(plan, trace=args.trace)
    target, _, field = (args.event or '').partition(':')
    if target and target not in sim.objects:
        print('ultsim: no target %r in this file' % target, file=sys.stderr)
        return 2
    try:
        if target:
            sim.step(target, field or '_Event', args.steps)
        else:
            sim.begin()
            sim.tick(args.steps)
    except StackOverflow as e:
        sim.errors.append(str(e))
    for line in sim.output:
        print('log   %s' % line)
    for line in sim.errors:
        print('error %s' % line)
    for s in plan['states']:
        print('%-24s %s' % (s['name'], show(sim.value(s['name']))))
    print('%d calls' % sim.calls)
    return 1 if sim.errors else 0


def show(value):
    from .sim import text
    return text(value) or repr(value)
