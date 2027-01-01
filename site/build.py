"""Builds the website: python site/build.py [folder]

Every script in the pages is compiled here. The number in front of a line is how many calls it makes, and
what a script prints comes from the simulator. A script or a link that does not work stops the build.
"""
import base64
import hashlib
import html
import json
import re
import shutil
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent
sys.path.insert(0, str(SITE.parent))

from ultc import VERSION, builtins, report
from ultc.cli import compile_file
from ultc.sim import Sim, text as shown
from ultc.syntax import KEYWORDS

from sprites import EDGE, ICON, LETTERS, LOGO, SPRITES, svg
from texts import FUNCTIONS, GROUPS, PAGES, UI

REPO = 'https://github.com/AndreikaKopeika/ultc'
LANGUAGES = {'ult': ('ultc', 'ult'), 'python': ('Python', 'py'), 'js': ('JavaScript', 'js'), 'csharp': ('C#', 'cs'), 'rust': ('Rust', 'rs')}
WORDS = {
    'ult': KEYWORDS,
    'python': 'and as def elif else for from global if import in is None not or pass return True False while with break continue match case'.split(),
    'js': 'const let function return if else for while do switch case break continue new null true false of typeof'.split(),
    'csharp': 'using public class void int float bool string if else for while do switch case return new null true false break continue private var is'.split(),
    'rust': 'use struct impl fn let mut if else for in while loop match return self true false pub const as Some None'.split(),
}
TOKEN = {
    'ult': r'(?P<com>\#[^\n]*)|(?P<str>f?"(?:[^"\\\n]|\\.)*")',
    'python': r'(?P<com>\#[^\n]*)|(?P<str>[fr]?"(?:[^"\\\n]|\\.)*"|\'[^\'\n]*\')',
    'js': r'(?P<com>//[^\n]*|/\*.*?\*/)|(?P<str>"[^"\n]*"|`[^`]*`)',
    'csharp': r'(?P<com>//[^\n]*)|(?P<str>\$?"[^"\n]*")',
    'rust': r'(?P<com>//[^\n]*)|(?P<str>"[^"\n]*")',
}
FILES = ('style.css', 'pixels.js', 'site.js')
esc = html.escape
problems = []


def highlight(code, language):
    if language not in TOKEN:
        return esc(code, quote=False)
    words, out, at = set(WORDS[language]), [], 0
    for m in re.finditer(TOKEN[language] + r'|(?P<num>\b\d[\d_.]*f?\b)|(?P<word>\b[A-Za-z_]\w*)', code, re.S):
        out.append(esc(code[at:m.start()], quote=False))
        kind, at = m.lastgroup, m.end()
        if kind == 'word':
            kind = 'key' if m[0] in words else 'type' if m[0][0].isupper() and not m[0].isupper() and code[m.start() - 1:m.start()] != '.' else ''
        body = esc(m[0], quote=False)
        # a span must not reach over the end of a line
        out.append('\n'.join('<i class="%s">%s</i>' % (kind, l) if l else '' for l in body.split('\n')) if kind else body)
    return ''.join(out + [esc(code[at:], quote=False)])


class Recorder(Sim):
    """Remembers the calls in the order in which they start."""

    def __init__(self, plan):
        super().__init__(plan)
        self.steps, self.number = [], {id(b['calls']): i for i, b in enumerate(plan['events'])}

    def run(self, calls, params=()):
        rets = []
        for n, c in enumerate(calls):
            self.calls += 1
            step = [self.number[id(calls)], n, '']
            self.steps.append(step)
            args = [self.decode(a, rets, params) for a in c['args']]
            if c['target'] is None:
                owner, _, method = c['method'].rpartition('.')
                value = self.static(owner.split(',')[0], method, args)
            else:
                value = self.instance(self.objects[c['target']], c['method'], args, c['target'], self.component[c['target']])
            rets.append(value)
            step[2] = shown(value) if value is not None else ''
        return rets


def compile_code(code, language, where):
    c, source, plan = compile_file('script.' + LANGUAGES[language][1], text=code)
    if plan is None:
        problems.append('%s\n%s' % (where, '\n'.join(report.explain('script', source, e) for e in c.errors)))
    elif c.notes:
        problems.append('%s\nwarnings: %s' % (where, c.notes))
    return plan


def play(plan, steps, where):
    """'button*3; frames 10; wait 1' -> what the script printed"""
    sim = Sim(plan)
    sim.begin()
    for step in filter(None, (s.strip() for s in steps.split(';'))):
        word, _, n = step.partition(' ')
        if word == 'frames':
            sim.tick(int(n))
        elif word == 'wait':
            sim.tick(round(float(n) / sim.fdt))
        else:
            name, _, times = step.partition('*')
            fields = [b['field'] for b in plan['events'] if b['target'] == name]
            for _ in range(int(times or 1)):
                sim.fire(name, fields[0])
    if sim.errors:
        problems.append('%s\n%s' % (where, sim.errors))
    return sim.output


def rows(code, language, costs=None):
    out = []
    for n, line in enumerate(highlight(code, language).split('\n'), 1):
        cost = '' if costs is None else '<b>%s</b>' % (costs.get(n) or '')
        out.append('<span data-l="%d">%s<code>%s</code></span>' % (n, cost, line or ' '))
    return ''.join(out)


def listing(plan):
    """The lists of calls the way Unity stores them."""
    out = []
    for i, b in enumerate(plan['events']):
        out.append('<h4>%s <span>%s.%s</span></h4><ol start="0">' % (esc(b['target']), report.short(b['component']), b['field']))
        for n, c in enumerate(b['calls']):
            call = '%s(%s)' % (report.method(c), ', '.join(map(report.argument, c['args'])))
            out.append('<li data-c="%d-%d" data-l="%d"><code>%s</code><output></output></li>' % (i, n, c['line'], esc(call, quote=False)))
        out.append('</ol>')
    return ''.join(out)


def code_block(code, language, options, lang, where):
    ui = UI[lang]
    copy = '<button class="copy" type="button">%s</button>' % ui['copy']
    if language == 'prefab':
        lines = []
        for line in code.split('\n'):
            name, _, parts = line.strip().partition('  ')
            lines.append('<li style="--d:%d"><b>%s</b><span>%s</span></li>' % ((len(line) - len(line.lstrip())) // 2, esc(name), esc(parts.strip())))
        return '<div class="prefab"><h4>%s</h4><ul>%s</ul></div>' % (ui['prefab'], ''.join(lines))
    if language not in LANGUAGES:
        return '<div class="code plain">%s<pre>%s</pre></div>' % (copy if language in ('powershell', 'csharp-editor') else '', esc(code, quote=False))
    if 'wrong' in options:
        c, source, plan = compile_file('script.' + LANGUAGES[language][1], text=code)
        if plan is not None:
            problems.append('%s\nthis script should have a mistake' % where)
        said = '\n'.join(esc('%d: %s' % (e.line, e.msg), quote=False) for e in c.errors)
        return '<div class="code wrong"><pre>%s</pre><div class="says"><h4>%s</h4><pre>%s</pre></div></div>' % (rows(code, language), ui['says'], said)
    if 'part' in options:
        return '<div class="code">%s<pre>%s</pre></div>' % (copy, rows(code, language))
    plan = compile_code(code, language, where)
    if plan is None:
        return ''
    total = sum(len(b['calls']) for b in plan['events'])
    out = ['<div class="code">%s<pre class="cost">%s</pre>' % (copy, rows(code, language, report.line_costs(plan)))]
    if 'run' in options:
        printed = play(plan, options['run'], where)
        if not printed:
            problems.append('%s\nnothing was printed' % where)
        out.append('<div class="says"><h4>%s</h4><pre>%s</pre></div>' % (ui['prints'], esc('\n'.join(printed), quote=False)))
    out.append('<details%s><summary>%s</summary><div class="calls">%s</div></details></div>' % (' open' if 'open' in options else '', ui['calls'](total), listing(plan)))
    return ''.join(out)


def fenced(head, code, lang, where):
    """head is what follows the three quotes: ult run="button*3" """
    language, _, rest = head.partition(' ')
    options = dict((k, v.strip('"')) for k, v in re.findall(r'(\w+)(?:=("[^"]*"|\S+))?', rest))
    return code_block(code, language, options, lang, where)


def inline(s, link):
    keep = []

    def hold(m):
        keep.append('<code>%s</code>' % esc(m[1], quote=False))
        return '\0%d\0' % (len(keep) - 1)
    s = esc(re.sub(r'`([^`]+)`', hold, s), quote=False)
    s = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', lambda m: '<a href="%s">%s</a>' % (link(m[2]), m[1]), s)
    s = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', s)
    return re.sub('\0(\\d+)\0', lambda m: keep[int(m[1])], s)


def slug(title):
    return re.sub(r'[^\w]+', '-', re.sub(r'[`*]', '', title).lower()).strip('-')


FENCE = re.compile(r'^```(?:=$|.*?\n```$)', re.M | re.S)


def page_source(lang, page):
    """An English page writes ```= for a code block that is the same as in the Russian page."""
    text = (SITE / 'content' / lang / page).read_text(encoding='utf-8')
    if lang == 'ru':
        return text
    blocks = FENCE.findall((SITE / 'content' / 'ru' / page).read_text(encoding='utf-8'))
    here = len(FENCE.findall(text))
    if here != len(blocks):
        problems.append('%s/%s: %d code blocks, the Russian page has %d' % (lang, page, here, len(blocks)))
        return text
    same = iter(blocks)
    return FENCE.sub(lambda m: (next(same), m[0])[m[0] != '```='], text)


def markdown(source, lang, page, link):
    """-> (title, html, [(id, heading)])"""
    lines, out, heads, title, i = source.split('\n'), [], [], '', 0
    tabs = None
    while i < len(lines):
        line = lines[i]
        if line.startswith('```'):
            head = line[3:].strip()
            language = head.partition(' ')[0]
            end = lines.index('```', i + 1)
            block = fenced(head, '\n'.join(lines[i + 1:end]), lang, '%s/%s:%d' % (lang, page, i + 1))
            if tabs is None:
                out.append(block)
            else:
                tabs.append((language, block))
            i = end + 1
            continue
        if line == '::tabs':
            tabs = []
        elif line == '::end':
            out.append(tab_set(tabs))
            tabs = None
        elif line.startswith('#'):
            level, name = len(line) - len(line.lstrip('#')), line.lstrip('# ')
            if level == 1:
                title = name
            else:
                heads.append((slug(name), re.sub('`', '', name), level))
                out.append('<h%d id="%s">%s</h%d>' % (level, slug(name), inline(name, link), level))
        elif line.startswith('|'):
            table = []
            while i < len(lines) and lines[i].startswith('|'):
                table.append([inline(c.strip().replace('\\|', '|'), link) for c in re.split(r'(?<!\\)\|', lines[i])[1:-1]])
                i += 1
            names = table[0]
            body = ''.join('<tr>%s</tr>' % ''.join('<td data-h="%s">%s</td>' % (re.sub('<[^>]+>', '', n), c) for n, c in zip(names, r)) for r in table[2:])
            out.append('<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>' % (''.join('<th>%s</th>' % n for n in names), body))
            continue
        elif re.match(r'(- |\d+\. )', line):
            kind, items = 'ul' if line[0] == '-' else 'ol', []
            while i < len(lines) and (re.match(r'(- |\d+\. )', lines[i]) or lines[i].startswith('  ')):
                if lines[i].startswith('  '):
                    items[-1] += ' ' + lines[i].strip()
                else:
                    items.append(re.sub(r'^(- |\d+\. )', '', lines[i]))
                i += 1
            out.append('<%s>%s</%s>' % (kind, ''.join('<li>%s</li>' % inline(x, link) for x in items), kind))
            continue
        elif line == '{functions}':
            out.append(function_tables(lang, heads))
        elif line.strip():
            note, words = line.startswith('> '), []
            while i < len(lines) and lines[i].strip() and not re.match(r'(```|#|\||- |\d+\. |::)', lines[i]):
                words.append(re.sub('^> ?', '', lines[i]))
                i += 1
            out.append('<p%s>%s</p>' % (' class="note"' if note else '', inline(' '.join(words), link)))
            continue
        i += 1
    return title, ''.join(out), heads


def tab_set(blocks):
    names = ''.join('<button type="button" role="tab" data-t="%s" aria-selected="%s">%s</button>' % (
        l, 'true' if n == 0 else 'false', LANGUAGES[l][0]) for n, (l, _) in enumerate(blocks))
    body = ''.join('<div role="tabpanel" data-t="%s"%s>%s</div>' % (l, ' hidden' if n else '', b) for n, (l, b) in enumerate(blocks))
    return '<div class="tabs"><div role="tablist">%s</div>%s</div>' % (names, body)


def function_tables(lang, heads):
    """Every function of the compiler has to have a description, and the other way round."""
    old = {'dist2', 'dot2', 'vlerp', 'vlerpu', 'vmax', 'vmin', 'vmoveto', 'vslerp', 'qangle', 'qlerp', 'qslerp'}
    known = (set(builtins.FUNCS) | set(builtins.SPECIAL) | set(builtins.CONSTS) | set(builtins.PROPERTIES)) - old
    told = {name for _, group in FUNCTIONS for name, *_ in group}
    if known ^ told:
        problems.append('functions without or with a needless description: %s' % sorted(known ^ told))
    out = []
    for titles, group in FUNCTIONS:
        title = titles[lang]
        heads.append((slug(title), title, 2))
        out.append('<h2 id="%s">%s</h2><dl class="functions">' % (slug(title), title))
        for name, how, ru, en in group:
            out.append('<dt id="%s"><code>%s</code></dt><dd>%s</dd>' % (name, esc(how), inline({'ru': ru, 'en': en}[lang], lambda x: x)))
        out.append('</dl>')
    return ''.join(out)


def frame(lang, page, title, sky, body, version, kind):
    ui, other = UI[lang], 'en' if lang == 'ru' else 'ru'
    root = '../' if lang == 'ru' else ''
    there = ('../' if lang == 'ru' else 'ru/') + page + '.html'
    here = ' aria-current="page"'
    return f'''<!doctype html>
<html lang="{lang}" class="{kind} night">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>{esc(title)}</title>
<script>try {{ const c = document.documentElement.classList; if (localStorage.light === "1") c.remove("night"); if (c.contains("doc") && JSON.parse(sessionStorage.sky || "{{}}").sprite && !matchMedia("(prefers-reduced-motion: reduce)").matches) c.add("morph"); }} catch {{}}</script>
<meta name="description" content="{esc(ui['about'])}">
<link rel="alternate" hreflang="{other}" href="{there}">
<link rel="icon" href="{root}icon.svg?v={version}">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Golos+Text:wght@400;500;700&family=Handjet:wght@700&family=JetBrains+Mono:wght@400;700&display=swap">
<link rel="stylesheet" href="{root}style.css?v={version}">
</head>
<body>
<a class="skip" href="#main">{ui['skip']}</a>
<header class="top">
<a class="logo" href="index.html" aria-label="ultc">{LOGO}{LETTERS if kind == 'doc' else ''}</a>
<nav aria-label="{ui['site']}">
<a href="start.html"{here if page == 'start' else ''}>{ui['start']}</a>
<a href="how.html"{here if kind == 'doc' and page not in ('start', 'examples') else ''}>{ui['docs']}</a>
<a href="examples.html"{here if page == 'examples' else ''}>{ui['examples']}</a>
<a href="{REPO}">GitHub</a>
<a href="{there}" hreflang="{other}" lang="{other}">{'English' if other == 'en' else 'Русский'}</a>
</nav>
</header>
{sky}
{body}
<footer><p>ultc {VERSION}. {ui['license']}</p><p><a href="{REPO}/issues">{ui['issues']}</a></p></footer>
<script src="{root}pixels.js?v={version}"></script>
<script src="{root}site.js?v={version}"></script>
</body>
</html>
'''


def home(lang, titles, version):
    folder, ui = SITE / 'content' / lang, UI[lang]
    code = (folder / 'lamp.ult').read_text(encoding='utf-8').strip()
    plan = compile_code(code, 'ult', lang + '/lamp.ult')
    sim, presses = Recorder(plan), []
    sim.objects['lamp'].props['enabled'] = False
    for _ in range(7):
        sim.steps = []
        sim.fire('button', '_Event')
        presses.append({'calls': sim.steps, 'on': sim.objects['lamp'].props['enabled'], 'label': sim.objects['label'].text})
    data = json.dumps(presses, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    tabs = []
    for language, (_, end) in LANGUAGES.items():
        source = (folder / ('hit.' + end)).read_text(encoding='utf-8').strip()
        tabs.append((language, code_block(source, language, {}, lang, '%s/hit.%s' % (lang, end))))
    groups = ['<section><h3>%s</h3><ul>%s</ul></section>' % (
        names[lang], ''.join('<li><a href="%s.html">%s%s</a></li>' % (p, svg(p), titles[p]) for p in pages)) for names, pages in GROUPS]
    contents = ''.join('<div>%s</div>' % ''.join(groups[n] for n in column) for column in ((0, 3, 5), (1,), (2, 4)))
    page = FENCE.sub(lambda m: fenced(m[0].split('\n')[0][3:], '\n'.join(m[0].split('\n')[1:-1]), lang, lang + '/index.html'), page_source(lang, 'index.html'))
    for name, value in {'code': rows(code, 'ult', report.line_costs(plan)),
                        'calls': listing(plan), 'count': '0', 'data': data, 'tabs': tab_set(tabs), 'contents': contents,
                        'repo': REPO}.items():
        page = page.replace('{%s}' % name, value)
    return frame(lang, 'index', ui['title'], '<div class="sky"><canvas aria-hidden="true"></canvas></div>', page, version, 'home')


def build(out):
    for name in FILES:
        shutil.copyfile(SITE / name, out / name)
    # a mask from a file does not load when the page is opened from the disk
    style = (SITE / 'style.css').read_text(encoding='utf-8').replace('edge.svg', 'data:image/svg+xml;base64,' + base64.b64encode(EDGE.encode()).decode())
    for name, text in (('icon.svg', ICON), ('style.css', style)):
        (out / name).write_text(text, encoding='utf-8', newline='\n')
    version = hashlib.sha256(b''.join((SITE / n).read_bytes() for n in FILES + ('sprites.py',))).hexdigest()[:10]
    for lang in ('en', 'ru'):
        ui, folder = UI[lang], out / ('ru' if lang == 'ru' else '')
        folder.mkdir(exist_ok=True)
        wanted, pages = [], {}

        for page in PAGES:
            def link(to, page=page):
                if '://' in to:
                    return to
                name, _, anchor = to.partition('#')
                wanted.append((page, name or page, anchor))
                return (name + '.html' if name else '') + ('#' + anchor if anchor else '')
            pages[page] = markdown(page_source(lang, page + '.md'), lang, page + '.md', link)
        for page, name, anchor in wanted:
            ids = {h[0] for h in pages[name][2]} if name in pages else None
            if ids is None or anchor and anchor not in ids and 'id="%s"' % anchor not in pages[name][1]:
                problems.append('%s/%s.md: no such place: %s#%s' % (lang, page, name, anchor))

        titles = {p: pages[p][0] for p in PAGES}
        for n, page in enumerate(PAGES):
            title, body, heads = pages[page]
            menu = ''.join('<h3>%s</h3><ul>%s</ul>' % (names[lang], ''.join('<li><a href="%s.html"%s>%s%s</a></li>' % (
                p, ' aria-current="page"' if p == page else '', svg(p), titles[p]) for p in group)) for names, group in GROUPS)
            toc = ''.join('<li><a href="#%s">%s</a></li>' % (h, esc(name)) for h, name, level in heads if level == 2)
            step = ''.join('<a class="%s" href="%s.html"><span>%s</span>%s</a>' % (side, PAGES[k], ui[side], titles[PAGES[k]])
                           for side, k in (('prev', n - 1), ('next', n + 1)) if 0 <= k < len(PAGES))
            sky = '<div class="sky"><canvas data-sprite="%s" aria-hidden="true"></canvas><div class="title"><h1>%s</h1></div></div>' % ('/'.join(SPRITES[page]), title)
            body = f'''<div class="sheet">
<details class="menu" open><summary>{ui['contents']}</summary><nav aria-label="{ui['contents']}">{menu}</nav></details>
<main id="main">{body}<nav class="step" aria-label="{ui['pages']}">{step}</nav></main>
<aside><nav aria-label="{ui['here']}"><h3>{ui['here']}</h3><ul>{toc}</ul></nav></aside>
</div>'''
            (folder / (page + '.html')).write_text(frame(lang, page, title + ' · ultc', sky, body, version, 'doc'), encoding='utf-8', newline='\n')
        (folder / 'index.html').write_text(home(lang, titles, version), encoding='utf-8', newline='\n')
    (out / '.nojekyll').write_text('')


if __name__ == '__main__':
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else SITE / 'out'
    target.mkdir(parents=True, exist_ok=True)
    build(target)
    for p in problems:
        print(p, file=sys.stderr)
    print('%d pages, %d problems -> %s' % (2 * len(PAGES) + 2, len(problems), target))
    sys.exit(bool(problems))
