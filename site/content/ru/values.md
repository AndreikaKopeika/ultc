# Переменные и типы

Есть два вида имён. Одни живут, пока выполняется событие. Другие помнят значение дальше.

```ult run="button*3"
use button "Button" UltEventHolder
var total = 0

event button holder:
    bonus = 5
    total += bonus * 2
    print(total)
```

`bonus` появилась внутри события и исчезнет вместе с ним. `total` объявлена через `var` в начале строки, поэтому помнит сумму до следующего нажатия.

Заводите `var` только для того, что нужно помнить. Обычное имя не стоит ничего, а чтение или запись `var` это один вызов.

## Как объявить

| Запись | Что получится |
|---|---|
| `var speed` | Дробное число, 0 |
| `var ammo: int = 5` | Целое число |
| `var open = false` | Да или нет |
| `var title = "ready"` | Текст |
| `var home = (0, 1, 0)` | Вектор |
| `var angle = euler(0, 90, 0)` | Поворот |
| `var last: GameObject` | Объект, пока пустой |

> `var ammo = 5` без типа это дробное число. Для счётчиков пишите `: int`, тогда на экране будет `5`, а деление и сравнение останутся точными.

Для вектора и флага есть короткие слова: `vec home = (0, 1, 0)` и `flag open`.

## Типы

| Тип | Пример |
|---|---|
| `float` | `1.5` |
| `int` | `5` |
| `bool` | `true`, `false` |
| `string` | `"text"` |
| `vec2`, `vec3` | `(1, 2)`, `(1, 2, 3)` |
| `quat` | `euler(0, 90, 0)` |
| `color` | `color(1, 0, 0)` |
| Любой класс игры | `Rigidbody`, `MarrowEntity` |

## Числа, которые не меняются

`const` это имя для числа. Оно ничего не стоит, потому что подставляется при сборке.

`expose` это такое же число, но его видно в окне Unity. Туда выносят то, что захочется подкрутить: силу, скорость, время.

```ult
use body "" Rigidbody
const GRAVITY = 9.81
expose LIFT = 1.2

event body fixed:
    body.AddForce(up * GRAVITY * LIFT, Acceleration)
```

## Запомнить объект

В переменной может лежать объект. Пустой равен `null`, и это надо проверять:

```ult
use zone "Zone" ZoneEvents
use button "Button" UltEventHolder
var guest: GameObject

event zone zoneEnter:
    guest = param0.gameObject

event button holder:
    if guest != null:
        print(guest.name)
```

## Что нельзя хранить

Массивы и сложные сведения вроде `Collision`. Возьмите из них нужное сразу, в том же событии:

```ult wrong
use body "" Rigidbody
var last: Collision

event body collisionEnter:
    last = param0
```

```ult
use body "" Rigidbody
var record = 0

event body collisionEnter:
    record = max(record, param0.relativeVelocity.magnitude)
    print(f"hardest hit: {record:F1}")
```
