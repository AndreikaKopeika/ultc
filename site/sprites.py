"""Pixel pictures of the pages. # ink, b blue, l light blue, w white, r red, . nothing"""
import re

SPRITES = {
    'start': '''
##..........
#b##........
#bbb##......
#bbbbb##....
#bbbbbbb##..
#bbbbbbbbb##
#llllllllb##
#lllllbb##..
#lllbb##....
#lbb##......
#b##........
##..........''',
    'how': '''
#######.....
#wwwww#.....
#wbb.w#.....
#wwwww#.b...
#wbbbw#.bb..
#wwwww#bbbb.
#######.bb..
......#.b...
...#########
...#llbbll##
...#lbllbl##
...#########''',
    'objects': '''
############
#llllllllll#
#l########l#
#l#bb###b#l#
#l#bbb###b#l
#l##bbb###l#
#l###bbb##l#
#l#b###bbb#l
#l#b###bb#l#
#l########l#
#llllllllll#
############''',
    'events': '''
............
...######...
..#rrrrrr#..
.#rrwwrrrr#.
.#rwrrrrrr#.
.#rrrrrrrr#.
.##########.
############
#llllllllll#
#lbbbbbbbbl#
#llllllllll#
############''',
    'values': '''
..########..
..#llllll#..
..########..
.#wwwwwwww#.
#wwwwwwwwww#
#wwww##wwww#
#bbb###bbbb#
#bbbb##bbbb#
#bbbb##bbbb#
#bbb####bbb#
.#bbbbbbbb#.
..########..''',
    'logic': '''
.....##.....
....#bb#....
...#bbbb#...
..#bb##bb#..
...#bbbb#...
....#bb#....
.....##.....
..########..
..#......#..
####....####
#ll#....#rr#
####....####''',
    'functions': '''
..###....##.
.#b#....#..#
.#b#....#..#
####.##.....
.#b#.#......
.#b#.#.#..#.
.#b#.#..##..
.#b#.#..##..
.#b#.#.#..#.
##b#.##.....
#b#.....#..#
##.......##.''',
    'time': '''
############
.#llllllll#.
.#wwwwwwww#.
.#wbbbbbbw#.
..#wbbbbw#..
...#wbbw#...
...#wwbw#...
..#wwwbww#..
.#wwwbbwww#.
.#wbbbbbbw#.
.#llllllll#.
############''',
    'text': '''
############
#llllllllll#
#l##bbbb##l#
#l#..bb..#l#
#l...bb...l#
#l...bb...l#
#l...bb...l#
#l...bb...l#
#l...bb...l#
#l..####..l#
#llllllllll#
############''',
    'math': '''
..b....#....
..b....#..#.
bbbbb...##..
..b.....##..
..b....#..#.
.......#....
............
#####..bbbb.
............
.......bbbb.
#####.......
............''',
    'game': '''
.##......##.
#ww#....#ww#
#www#..#www#
.#www##www#.
..#wwwwww#..
...#wwww#...
...#wwww#...
..#wwwwww#..
.#lww##wwl#.
#lww#..#wwl#
#ll#....#ll#
.##......##.''',
    'examples': '''
.#########..
.#bbbbbbb#..
.#b#####b#..
.#b#lll#b#..
.#b#lll#b#..
.#b#####b#..
.#bbbbbbb#..
.#bbbbbrb#..
.#bbbbbbb#..
.#bbbbbbb#..
.#bbbbbbb#..
############''',
    'python': '''
...#####....
..#bbbbb#...
..#bwbbb#...
..#bbbbb#...
...###bb#...
.#####bb###.
#bbbbbbb#ll#
#bb#####lll#
#bb#llllll#.
.##lll####..
..#lllwl#...
...#####....''',
    'javascript': '''
############
#bbbbbbbbbb#
#bbbbbbbbbb#
#bbbbwbbwwb#
#bbbbwbwbbb#
#bbbbwbwbbb#
#bbbbwbbwbb#
#bwbbwbbbwb#
#bwbbwbbbwb#
#bbwwbbwwbb#
#bbbbbbbbbb#
############''',
    'csharp': '''
..######....
.#bbbbbb#...
#bb####bb#..
#bb#..###.#.
#bb#..#.#.#.
#bb#.#######
#bb#..#.#.#.
#bb#.#######
#bb#..#.#.#.
#bb####.#.#.
.#bbbbbb#...
..######....''',
    'rust': '''
##........##
#r#......#r#
#r##....##r#
.#r#.##.#r#.
..#r#rr#r#..
.##########.
#rrwrrrrwrr#
#rr#rrrr#rr#
#rrrrrrrrrr#
.#rr####rr#.
#.########.#
#.#.#..#.#.#''',
    'unity': '''
.....##.....
...##ll##...
.##llllll##.
#llllllllll#
#b##llll##w#
#bbb####www#
#bbbb##wwww#
#bbbb##wwww#
#bbbb##wwww#
.##bb##ww##.
...######...
.....##.....''',
    'cli': '''
############
#llllllllll#
############
#..........#
#.b........#
#..b.......#
#...b......#
#..b.......#
#.b..wwww..#
#..........#
#..........#
############''',
    'simulator': '''
...######...
....#ww#....
....#ww#....
....#ww#....
...#wwww#...
...#wbbw#...
..#bbwbbb#..
.#bbbbbwbb#.
.#bwbbbbbb#.
#bbbbwbbbbb#
#bbbbbbbbbb#
############''',
    'vscode': '''
............
...#....#...
..##....##..
.#b#..r.#b#.
#b#..rr..#b#
#b#..r...#b#
#b#..r...#b#
#b#.rr...#b#
.#b#r...#b#.
..##....##..
...#....#...
............''',
    'speed': '''
......#####.
.....#bbb#..
....#bbb#...
...#bbb#....
..#bbb####..
.#bbbbbbb#..
..####bb#...
....#bb#....
...#bb#.....
..#bb#......
..#b#.......
..##........''',
    'errors': '''
#..........#
.#..####..#.
..########..
..#w####w#..
#.########.#
.##rrrrrr##.
..#rr##rr#..
####r##r####
..#rr##rr#..
.##rrrrrr##.
#..#rrrr#..#
....####....''',
    'functions-list': '''
.##########.
#bbbbbbbbbb#
#b########b#
#b#llllll#b#
#b########b#
#bbbbbbbbbb#
#bbbbbbbbbb#
#bbbbbbbbbb#
############
#wwwwwwwwww#
#l#########.
.##########.''',
}
SPRITES = {name: [row.ljust(12, '.')[:12] for row in art.strip('\n').split('\n')] for name, art in SPRITES.items()}


def svg(name):
    """One path for each colour, one run of pixels for each piece of it."""
    paths = {}
    for y, row in enumerate(SPRITES[name]):
        x = 0
        while x < len(row):
            end = x
            while end < len(row) and row[end] == row[x]:
                end += 1
            if row[x] != '.':
                paths.setdefault(row[x], []).append('M%d %dh%dv1h-%dz' % (x, y, end - x, end - x))
            x = end
    names = {'#': 'ink'}
    return '<svg class="sprite" viewBox="0 0 12 12" aria-hidden="true">%s</svg>' % ''.join(
        '<path class="p-%s" d="%s"/>' % (names.get(c, c), ''.join(d)) for c, d in paths.items())


def path(rows, char='#'):
    return ''.join('M%d %dh%dv1h-%dz' % (m.start(), y, len(m[0]), len(m[0])) for y, row in enumerate(rows) for m in re.finditer(re.escape(char) + '+', row))


# the letter u with one lit pixel; the tab of the browser may be light or dark
MARK = '<path class="ink" d="M1 1h5v9h9v5h-14z"/><path fill="#3d9eff" d="M10 1h5v5h-5z"/><path class="ink" d="M10 6h5v4h-5z"/>'
LOGO = '<svg class="mark" viewBox="0 0 16 16" shape-rendering="crispEdges" aria-hidden="true">%s</svg>' % MARK
ICON = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" shape-rendering="crispEdges"><style>.ink{fill:#0d1724}@media(prefers-color-scheme:dark){.ink{fill:#fff}}</style>%s</svg>\n' % MARK

WORD = '''
.........###....###...........
.........###....###...........
.........###....###...........
###..###.###...#######..######
###..###.###...#######.#######
###..###.###....###....###....
###..###.###....###....###....
###..###.###....###....###....
########.#####..######.#######
.#######..####...#####..######'''.strip().split()
LETTERS = '<svg viewBox="0 0 30 10" shape-rendering="crispEdges" aria-hidden="true"><path d="%s"/></svg>' % path(WORD)


def bayer(x, y):
    """The order in which the pixels of an 8 by 8 square light up, from 0 to 1."""
    value = 0
    for bit in range(3):
        value |= ((x ^ y) >> bit & 1) << 5 - 2 * bit | (y >> bit & 1) << 4 - 2 * bit
    return (value + .5) / 64


# a colour that thins out upwards, drawn as a mask
EDGE = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 16" width="40" height="80" shape-rendering="crispEdges"><path d="%s"/></svg>' % path(
    [''.join('#' if bayer(x, y % 8) < (y + .5) / 16 else '.' for x in range(8)) for y in range(16)])
