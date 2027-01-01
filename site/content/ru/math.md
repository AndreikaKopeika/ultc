# Математика и движение

## Действия

```ult run="h"
use h "" UltEventHolder

event h holder:
    print(7 / 2)
    print(div(7, 2))
    print(7 % 3)
    print(-1 % 4)
    print(2 + 2 * 2)
```

`/` всегда даёт дробь. Целое деление делает `div`. Остаток `%` для положительного делителя никогда не бывает отрицательным, поэтому им удобно ходить по кругу.

## Векторы

Вектор это три числа в скобках: вправо, вверх, вперёд. Их можно складывать, вычитать и умножать на число.

```ult run="h"
use h "" UltEventHolder

event h holder:
    a = (1, 2, 3)
    b = a * 2 + up
    print(b)
    print(b.y)
    print(dist(a, b))
```

Готовые направления: `up`, `down`, `left`, `right`, `fwd`, `back`. Это стороны мира. Стороны самого объекта берут у него: `door.forward`, `door.up`, `door.right`.

Можно менять одну часть вектора:

```ult
use body "" Rigidbody

event body fixed:
    body.velocity.y = 0
```

## Двигать плавно

| Функция | Как движется | Когда брать |
|---|---|---|
| `moveto(x, goal, step)` | С постоянной скоростью, доходит точно | Двери, лифты, стрелки |
| `lerp(x, goal, 5 * dt)` | Сначала быстро, потом всё медленнее | Мягкое слежение |
| `smoothstep(a, b, t)` | Плавно трогается и плавно тормозит | Путь, который идёт по времени |

```ult
use door "Door" Transform
use button "Button" UltEventHolder
flag open

event button holder:
    open = !open

event door update:
    goal = (0, 2.5, 0) if open else (0, 0, 0)
    door.localPosition = moveto(door.localPosition, goal, 2 * dt)
```

Дверь поднимается на 2,5 метра со скоростью 2 метра в секунду.

## Повороты

Поворот задают углами через `euler(x, y, z)`. Чтобы повернуть постепенно, есть `qrotateto`: третье число говорит, на сколько градусов можно повернуть за раз.

```ult
use head "Head" Transform
use target "Target" Transform

event head update:
    look = lookrot(target.position - head.position)
    head.rotation = qrotateto(head.rotation, look, 90 * dt)
```

`lookrot` делает из направления поворот, который туда смотрит. Направление от одной точки к другой это «куда минус откуда».

Складывать углы обычным `moveto` нельзя: между 350 и 10 градусами он пойдёт длинной дорогой. Для углов есть `movetoangle`, `lerpangle` и `deltaangle`.

## Силы

Предмет с физикой двигают силой, а не через `position`, иначе он пройдёт сквозь стены.

```ult
use body "" Rigidbody
use nozzle "Nozzle" Transform
expose THRUST = 15

event body fixed:
    body.AddForce(nozzle.up * THRUST, Acceleration)
```

Вторым словом говорят, что это за сила:

| Слово | Что делает |
|---|---|
| `Force` | Обычная сила. Тяжёлое разгоняется медленнее. |
| `Acceleration` | Ускорение, одинаковое при любой массе |
| `Impulse` | Толчок один раз. Тяжёлое улетит слабее. |
| `VelocityChange` | Толчок один раз, одинаковый при любой массе |

`Force` и `Acceleration` ставят в событие `fixed`, где они действуют всё время. `Impulse` и `VelocityChange` хороши для удара или выстрела.

## Случайность

```ult
use button "Button" UltEventHolder
use sound "Sound" AudioSource

event button holder:
    sound.pitch = rand(0.9, 1.1)
    sound.Play()
    if rand(0, 1) < 0.2:
        print("lucky")
```

Условие в конце верно примерно в одном случае из пяти.

## Качаться и мигать

```ult
use buoy "Buoy" Transform
use lamp "Lamp" Light

event buoy update:
    buoy.localPosition = (0, sin(now * 2) * 0.3, 0)
    lamp.intensity = pingpong(now * 4, 2)
```

Все функции с описанием собраны в [справочнике](functions-list).
