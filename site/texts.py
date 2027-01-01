"""Words of the website that are not in content/."""


def calls_ru(n):
    word = 'вызовов' if n % 10 in (0, 5, 6, 7, 8, 9) or n % 100 in (11, 12, 13, 14) else 'вызов' if n % 10 == 1 else 'вызова'
    return 'Во что превратился скрипт: %d %s' % (n, word)


UI = {
    'ru': {
        'title': 'ultc: скрипты для модов BONELAB', 'about': 'ultc превращает скрипт на Python, JavaScript, C#, Rust или своём языке в UltEvents для модов BONELAB.',
        'skip': 'К тексту', 'site': 'Сайт', 'start': 'Быстрый старт', 'docs': 'Документация', 'examples': 'Примеры',
        'license': 'Лицензия MIT.', 'issues': 'Сообщить об ошибке', 'copy': 'Копировать', 'prefab': 'Объекты в префабе',
        'says': 'Что ответит ultc', 'prints': 'Что напечатает', 'calls': calls_ru, 'contents': 'Содержание',
        'pages': 'Соседние страницы', 'here': 'На этой странице', 'prev': 'Назад', 'next': 'Дальше',
    },
    'en': {
        'title': 'ultc: scripts for BONELAB mods', 'about': 'ultc turns a script in Python, JavaScript, C#, Rust or its own language into UltEvents for BONELAB mods.',
        'skip': 'To the text', 'site': 'Site', 'start': 'Quick start', 'docs': 'Documentation', 'examples': 'Examples',
        'license': 'MIT license.', 'issues': 'Report a problem', 'copy': 'Copy', 'prefab': 'Objects in the prefab',
        'says': 'What ultc says', 'prints': 'What it prints', 'calls': lambda n: 'What the script became: %d call%s' % (n, 's' * (n != 1)),
        'contents': 'Contents', 'pages': 'Pages before and after', 'here': 'On this page', 'prev': 'Back', 'next': 'Next',
    },
}

GROUPS = [
    ({'ru': 'Начало', 'en': 'Beginning'}, ['start', 'how']),
    ({'ru': 'Язык', 'en': 'Language'}, ['objects', 'events', 'values', 'logic', 'functions', 'time', 'text', 'math', 'game']),
    ({'ru': 'Готовые решения', 'en': 'Ready-made'}, ['examples']),
    ({'ru': 'Другие языки', 'en': 'Other languages'}, ['python', 'javascript', 'csharp', 'rust']),
    ({'ru': 'Инструменты', 'en': 'Tools'}, ['unity', 'cli', 'simulator', 'vscode', 'speed', 'errors']),
    ({'ru': 'Справочник', 'en': 'Reference'}, ['functions-list']),
]
PAGES = [p for _, group in GROUPS for p in group]

# name, how it is written, what it does (ru, en)
FUNCTIONS = [
    ({'ru': 'Числа', 'en': 'Numbers'}, [
        ('abs', 'abs(x)', 'Число без знака: `abs(-3)` это 3.', 'The number without its sign: `abs(-3)` is 3.'),
        ('sign', 'sign(x)', '1 или -1. Для нуля 1.', '1 or -1. For zero it is 1.'),
        ('min', 'min(a, b)', 'Меньшее из двух. Для векторов по каждой оси отдельно.', 'The smaller one. For vectors, axis by axis.'),
        ('max', 'max(a, b)', 'Большее из двух. Для векторов по каждой оси отдельно.', 'The larger one. For vectors, axis by axis.'),
        ('clamp', 'clamp(x, low, high)', 'Держит число в пределах от `low` до `high`.', 'Keeps a number between `low` and `high`.'),
        ('clamp01', 'clamp01(x)', 'Держит число в пределах от 0 до 1.', 'Keeps a number between 0 and 1.'),
        ('floor', 'floor(x)', 'Округляет вниз: `floor(2.7)` это 2.', 'Rounds down: `floor(2.7)` is 2.'),
        ('ceil', 'ceil(x)', 'Округляет вверх: `ceil(2.1)` это 3.', 'Rounds up: `ceil(2.1)` is 3.'),
        ('round', 'round(x)', 'Округляет до ближайшего целого. Половины идут к чётному: `round(2.5)` это 2.', 'Rounds to the nearest whole number. Halves go to the even one: `round(2.5)` is 2.'),
        ('int', 'int(x)', 'Целое число, округление вниз. Понимает и текст: `int("7")`.', 'A whole number, rounded down. Reads text too: `int("7")`.'),
        ('trunc', 'trunc(x)', 'Отбрасывает дробную часть: `trunc(-1.5)` это -1.', 'Cuts the fraction off: `trunc(-1.5)` is -1.'),
        ('float', 'float(x)', 'Дробное число из целого, текста или да/нет.', 'A float from a whole number, a text or a bool.'),
        ('div', 'div(a, b)', 'Целочисленное деление, как `/` у целых в C#: `div(7, 2)` это 3.', 'Whole division, like `/` of integers in C#: `div(7, 2)` is 3.'),
        ('rem', 'rem(a, b)', 'Остаток со знаком делимого, как `%` в C#.', 'The remainder with the sign of the first number, like `%` in C#.'),
        ('sqrt', 'sqrt(x)', 'Квадратный корень.', 'Square root.'),
        ('pow', 'pow(x, y)', '`x` в степени `y`.', '`x` to the power of `y`.'),
        ('exp', 'exp(x)', 'Число e в степени `x`.', 'e to the power of `x`.'),
        ('log', 'log(x)', 'Натуральный логарифм.', 'Natural logarithm.'),
        ('approx', 'approx(a, b)', 'Да, если числа почти равны. Нужна для дробных чисел после вычислений.', 'True if the numbers are nearly equal. Meant for floats that were computed.'),
        ('rand', 'rand(low, high)', 'Случайное дробное число от `low` до `high`.', 'A random float from `low` to `high`.'),
    ]),
    ({'ru': 'Плавное движение чисел', 'en': 'Moving numbers smoothly'}, [
        ('lerp', 'lerp(a, b, t)', 'Точка между `a` и `b`: при `t` = 0 это `a`, при 1 это `b`. Для чисел, векторов, поворотов и цветов.', 'A point between `a` and `b`: `a` at `t` = 0, `b` at 1. For numbers, vectors, rotations and colors.'),
        ('lerpu', 'lerpu(a, b, t)', 'То же, но `t` может выходить за 0 и 1.', 'The same, but `t` may go beyond 0 and 1.'),
        ('unlerp', 'unlerp(a, b, x)', 'Обратное к `lerp`: где `x` стоит между `a` и `b`, от 0 до 1.', 'The reverse of `lerp`: where `x` is between `a` and `b`, from 0 to 1.'),
        ('smoothstep', 'smoothstep(a, b, t)', 'Как `lerp`, но с мягким началом и концом.', 'Like `lerp`, with a soft start and end.'),
        ('moveto', 'moveto(x, goal, step)', 'Двигает `x` к `goal` не больше чем на `step` и никогда не проскакивает. Для чисел и векторов.', 'Moves `x` towards `goal` by at most `step` and never past it. For numbers and vectors.'),
        ('pingpong', 'pingpong(t, length)', 'Бегает от 0 до `length` и обратно, пока растёт `t`.', 'Goes from 0 to `length` and back while `t` grows.'),
        ('repeat', 'repeat(t, length)', 'Идёт от 0 до `length` и начинает снова.', 'Goes from 0 to `length` and starts again.'),
    ]),
    ({'ru': 'Углы и тригонометрия', 'en': 'Angles and trigonometry'}, [
        ('deltaangle', 'deltaangle(a, b)', 'Кратчайший поворот от `a` к `b` в градусах, от -180 до 180.', 'The shortest turn from `a` to `b` in degrees, from -180 to 180.'),
        ('lerpangle', 'lerpangle(a, b, t)', '`lerp` для градусов: правильно проходит через 360.', '`lerp` for degrees: goes the right way over 360.'),
        ('movetoangle', 'movetoangle(x, goal, step)', '`moveto` для градусов: правильно проходит через 360.', '`moveto` for degrees: goes the right way over 360.'),
        ('sin', 'sin(x)', 'Синус. Угол в радианах, как и у остальных ниже.', 'Sine. The angle is in radians, as for all below.'),
        ('cos', 'cos(x)', 'Косинус.', 'Cosine.'), ('tan', 'tan(x)', 'Тангенс.', 'Tangent.'),
        ('asin', 'asin(x)', 'Арксинус.', 'Arc sine.'), ('acos', 'acos(x)', 'Арккосинус.', 'Arc cosine.'), ('atan', 'atan(x)', 'Арктангенс.', 'Arc tangent.'),
        ('atan2', 'atan2(y, x)', 'Угол точки (`x`, `y`). Умножьте на `RAD2DEG`, чтобы получить градусы.', 'The angle of the point (`x`, `y`). Multiply by `RAD2DEG` for degrees.'),
    ]),
    ({'ru': 'Векторы', 'en': 'Vectors'}, [
        ('vec3', 'vec3(x, y, z)', 'Вектор из трёх чисел. Короче: `(x, y, z)`.', 'A vector of three numbers. Shorter: `(x, y, z)`.'),
        ('vec2', 'vec2(x, y)', 'Вектор из двух чисел. Короче: `(x, y)`.', 'A vector of two numbers. Shorter: `(x, y)`.'),
        ('dist', 'dist(a, b)', 'Расстояние между двумя точками.', 'The distance between two points.'),
        ('mag', 'mag(v)', 'Длина вектора, то же что `v.magnitude`.', 'The length of a vector, the same as `v.magnitude`.'),
        ('sqrmag', 'sqrmag(v)', 'Квадрат длины.', 'The length squared.'),
        ('normalize', 'normalize(v)', 'Вектор того же направления длиной 1.', 'A vector of the same direction with length 1.'),
        ('clampmag', 'clampmag(v, max)', 'Укорачивает вектор, если он длиннее `max`.', 'Shortens a vector that is longer than `max`.'),
        ('dot', 'dot(a, b)', 'Скалярное произведение: насколько векторы смотрят в одну сторону.', 'Dot product: how much the vectors point the same way.'),
        ('cross', 'cross(a, b)', 'Векторное произведение: перпендикуляр к обоим.', 'Cross product: at a right angle to both.'),
        ('scale', 'scale(a, b)', 'Умножает по осям: x на x, y на y, z на z.', 'Multiplies axis by axis: x by x, y by y, z by z.'),
        ('project', 'project(v, onto)', 'Часть `v` вдоль направления `onto`.', 'The part of `v` along `onto`.'),
        ('onplane', 'onplane(v, normal)', 'Часть `v` вдоль поверхности с нормалью `normal`.', 'The part of `v` along the surface with this `normal`.'),
        ('reflect', 'reflect(v, normal)', 'Отскок `v` от поверхности.', '`v` bounced off a surface.'),
        ('angle', 'angle(a, b)', 'Угол между векторами или поворотами в градусах.', 'The angle between vectors or rotations in degrees.'),
        ('signedangle', 'signedangle(a, b, axis)', 'То же со знаком: в какую сторону вокруг `axis`.', 'The same with a sign: which way around `axis`.'),
    ]),
    ({'ru': 'Повороты', 'en': 'Rotations'}, [
        ('euler', 'euler(x, y, z)', 'Поворот из углов в градусах.', 'A rotation from angles in degrees.'),
        ('angleaxis', 'angleaxis(degrees, axis)', 'Поворот на угол вокруг оси.', 'A turn by an angle around an axis.'),
        ('lookrot', 'lookrot(direction)', 'Поворот, при котором объект смотрит в эту сторону. Вторым можно передать верх.', 'The rotation that looks this way. A second argument is the upwards direction.'),
        ('fromto', 'fromto(a, b)', 'Поворот от направления `a` к `b`.', 'The rotation from direction `a` to `b`.'),
        ('inverse', 'inverse(q)', 'Обратный поворот.', 'The opposite rotation.'),
        ('slerp', 'slerp(a, b, t)', '`lerp` по дуге, для поворотов и направлений.', '`lerp` along an arc, for rotations and directions.'),
        ('qrotateto', 'qrotateto(q, goal, degrees)', 'Поворачивает `q` к `goal` не больше чем на `degrees`.', 'Turns `q` towards `goal` by at most `degrees`.'),
    ]),
    ({'ru': 'Текст', 'en': 'Text'}, [
        ('str', 'str(x)', 'Текст из любого значения.', 'A text from any value.'),
        ('fmt', 'fmt("{0:F1} m", x)', 'Текст по шаблону. Обычно удобнее `f"{x:F1} m"`.', 'A text from a pattern. `f"{x:F1} m"` is usually easier.'),
        ('concat', 'concat(a, b)', 'Склеивает тексты, то же что `+`.', 'Joins texts, the same as `+`.'),
        ('print', 'print(x)', 'Пишет в журнал игры, `Player.log`. Для поиска ошибок.', 'Writes to the log of the game, `Player.log`. For finding mistakes.'),
        ('name_of', 'name_of(object)', 'Имя объекта в сцене.', 'The name of an object in the scene.'),
    ]),
    ({'ru': 'Объекты', 'en': 'Objects'}, [
        ('instantiate', 'instantiate(object, position, rotation)', 'Создаёт копию. Место и поворот можно не указывать.', 'Makes a copy. Position and rotation may be left out.'),
        ('destroy', 'destroy(object, seconds)', 'Удаляет объект, сразу или через столько секунд.', 'Removes an object, at once or after this many seconds.'),
        ('color', 'color(r, g, b, a)', 'Цвет, каждая часть от 0 до 1. `a` можно не указывать.', 'A color, each part from 0 to 1. `a` may be left out.'),
    ]),
    ({'ru': 'Готовые значения', 'en': 'Values'}, [
        ('dt', 'dt', 'Сколько секунд длится кадр. Для события `update`.', 'How many seconds a frame lasts. For `update`.'),
        ('fdt', 'fdt', 'Сколько секунд длится шаг физики. Для события `fixed`.', 'How many seconds a physics step lasts. For `fixed`.'),
        ('now', 'now', 'Время с запуска игры в секундах.', 'Seconds since the game started.'),
        ('gravity', 'gravity', 'Притяжение, обычно `(0, -9.81, 0)`.', 'Gravity, usually `(0, -9.81, 0)`.'),
        ('up', 'up', '`(0, 1, 0)`', '`(0, 1, 0)`'), ('down', 'down', '`(0, -1, 0)`', '`(0, -1, 0)`'),
        ('left', 'left', '`(-1, 0, 0)`', '`(-1, 0, 0)`'), ('right', 'right', '`(1, 0, 0)`', '`(1, 0, 0)`'),
        ('fwd', 'fwd', '`(0, 0, 1)`', '`(0, 0, 1)`'), ('back', 'back', '`(0, 0, -1)`', '`(0, 0, -1)`'),
        ('zero', 'zero', '`(0, 0, 0)`', '`(0, 0, 0)`'), ('one', 'one', '`(1, 1, 1)`', '`(1, 1, 1)`'),
        ('PI', 'PI', '3.14159…', '3.14159…'),
        ('DEG2RAD', 'DEG2RAD', 'Умножьте градусы на это, чтобы получить радианы.', 'Multiply degrees by this to get radians.'),
        ('RAD2DEG', 'RAD2DEG', 'Умножьте радианы на это, чтобы получить градусы.', 'Multiply radians by this to get degrees.'),
        ('MAXFLOAT', 'MAXFLOAT', 'Самое большое число.', 'The largest number.'),
    ]),
]
