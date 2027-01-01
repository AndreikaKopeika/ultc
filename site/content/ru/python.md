# Python

Скрипт на Python переводится на язык ultc, а оттуда в UltEvents. Сам Python в игре не работает, поэтому доступно не всё, зато синтаксис обычный и редактор его понимает.

```python
from ult import *

button = use("Button", UltEventHolder)
lamp = use("Lamp", Light)
clicks: int = 0


@on(button, "holder")
def press():
    global clicks
    clicks += 1
    lamp.enabled = not lamp.enabled
    print(f"click {clicks}")
```

Файл должен заканчиваться на `.py`. Остальное как в [быстром старте](start).

## Что как пишется

| ultc | Python |
|---|---|
| `use lamp "Lamp" Light` | `lamp = use("Lamp", Light)` |
| `expose FORCE = 2` | `FORCE = expose(2.0)` |
| `var ammo: int = 5` | `ammo: int = 5` |
| `event body fixed:` | `@on(body, "fixed")` над функцией |
| `param0` | Параметр этой функции |
| `a && !b` | `a and not b` |
| `when x > 5:` | `with when(x > 5):` |
| `else:` после `when` | `with otherwise():` |
| `after 2:` | `with after(2):` |
| `repeat i 3:` | `for i in range(3):` |
| `(0, 1, 0)` | `Vector3(0, 1, 0)` |
| `dt`, `fdt`, `now` | `Time.deltaTime`, `Time.fixedDeltaTime`, `Time.time` |

Имена событий те же, [вот они все](events).

## Переменные файла

То, что объявлено вверху файла, помнится между событиями. Чтобы менять такую переменную в функции, нужна строка `global`, как в обычном Python. Без неё получится местная переменная с тем же именем.

## Пример побольше

```python
import math
from ult import *

body = use("", Rigidbody)
label = use("Label", TextMeshPro)
alarm = use("Alarm", AudioSource)
LIMIT = expose(20.0)


def kmh(speed: float) -> float:
    return speed * 3.6


@on(body, "fixed")
def tick():
    speed = body.velocity.magnitude
    label.text = f"{kmh(speed):.0f} km/h"
    with when(speed > LIMIT):
        alarm.Play()
        with after(3):
            alarm.Stop()


@on(body, "collisionEnter")
def crash(hit: Collision):
    force = math.sqrt(hit.relativeVelocity.magnitude)
    for i in range(3):
        body.AddForce(Vector3.up * force * i, ForceMode.Impulse)
```

## Что ещё работает

`while`, `break`, `continue`, `match`, `a < b < c`, `x in (1, 2)`, `a, b = b, a`, выбор `a if c else b`, аргументы по имени, `math.*`, `random.random()` и `random.uniform(a, b)`.

Числа считаются как в Python: `-7 % 3` это 2, `7 // 2` это 3.

## Чего нет

Списков, словарей, классов, `try`, генераторов и импорта других файлов. ultc укажет на строку, которую не понял.

## Подсказки в редакторе

```powershell
python ultc.py Assets/Scripts --types python
```

Команда положит в папку файл `ult.pyi`. После этого редактор знает классы игры, дополняет имена и показывает параметры.
