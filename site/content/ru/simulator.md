# Симулятор

Симулятор выполняет скрипт без Unity и без игры. Им удобно проверять логику: счётчики, таймеры, условия.

Сохраните дверь в `door.ult`:

```ult
use button "Button" UltEventHolder
use door "Door" Transform
flag open

event button holder:
    open = !open

event door update:
    goal = euler(0, 90 if open else 0, 0)
    door.localRotation = qrotateto(door.localRotation, goal, 120 * dt)
```

## Нажать кнопку

```powershell
python ultsim.py door.ult --event button
```

```text
open                     True
3 calls
```

Симулятор запустил событие кнопки и показал переменные после него. Дверь открыта, на это ушло три вызова.

## Увидеть каждый вызов

```powershell
python ultsim.py door.ult --event button --trace
```

```text
Button._Event
  $0   flag_open.get_activeSelf() -> False
  $1   Object.Equals('False', 'False') -> True
  $2   flag_open.SetActive('True') -> 
open                     True
3 calls
```

## Прогнать кадры

```powershell
python ultsim.py door.ult --steps 50
```

Без `--event` выполняются целые кадры: `update`, `fixed`, `late` и созревшие таймеры. Всё, что скрипт печатает через `print`, видно со словом `log`.

## Настоящие тесты

Из Python можно нажимать, ждать и проверять:

```text
import ultc
from ultc.sim import Sim

with open("door.ult", encoding="utf-8") as f:
    sim = Sim(ultc.Compiler().compile(f.read()))

sim.begin()                     # awake, enable, start
sim.fire("button", "_Event")    # нажали кнопку
sim.tick(50)                    # прошло 50 кадров

assert sim.value("open")
assert not sim.errors
print(sim.objects["door"].rot)
```

| | |
|---|---|
| `sim.value("open")` | Значение переменной |
| `sim.objects["door"]` | Объект: `pos`, `rot`, `text` и другое |
| `sim.output` | Что напечатал `print` |
| `sim.errors` | Ошибки, на которых прервалось бы событие |
| `sim.mock("Camera", "get_main", None)` | Задаёт, что вернёт метод игры |

## Чего он не умеет

Физики в нём нет: ничего не падает и не сталкивается. Методы игры, о которых он не знает, ничего не делают и возвращают пустое значение. Поэтому хватку, зоны и звук проверяйте в игре.
