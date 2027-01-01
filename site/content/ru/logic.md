# Условия и циклы

## if

```ult run="button*3"
use button "Button" UltEventHolder
var heat = 0

event button holder:
    heat += 40
    if heat > 100:
        print("too hot")
    elif heat > 50:
        print("warm")
    else:
        print("cold")
```

Сравнения: `==` равно, `!=` не равно, `<`, `>`, `<=`, `>=`.

Условия соединяют так: `&&` это «и», `||` это «или», `!` это «не». Как только ответ ясен, остальное не вычисляется, поэтому проверку на `null` ставят первой:

```ult
use zone "Zone" ZoneEvents
var guest: GameObject

event zone zoneEnter:
    guest = param0.gameObject

event zone zoneExit:
    if guest != null && guest.activeInHierarchy:
        guest.SetActive(false)
```

## Выбор в одну строку

```ult
use door "Door" Transform
flag open

event door update:
    angle = 90 if open else 0
    door.localRotation = qrotateto(door.localRotation, euler(0, angle, 0), 120 * dt)
```

Читается как «90, если открыто, иначе 0».

## when: один раз

`if` в событии `update` срабатывает каждый кадр, пока условие верно. Для звука это беда: он начнёт играть сначала по шестьдесят раз в секунду. `when` срабатывает один раз, в тот миг, когда условие стало верным.

```ult
use body "" Rigidbody
use wind "Wind" AudioSource

event body fixed:
    when body.velocity.magnitude > 10:
        wind.Play()
    else:
        wind.Stop()
```

`else` у `when` тоже выполняется один раз, когда условие перестало быть верным. Можно обойтись и без него.

| | `if` | `when` |
|---|---|---|
| Условие верно 100 кадров | Выполнится 100 раз | Выполнится 1 раз |
| Для чего | Силы, движение, выбор | Звук, вспышка, сообщение, счёт |

## repeat: сколько-то раз

```ult run="button"
use button "Button" UltEventHolder

event button holder:
    repeat i 3:
        print(i)
```

`i` идёт с нуля: 0, 1, 2. Если номер не нужен, пишите просто `repeat 3:`.

## while: пока верно

```ult run="button"
use button "Button" UltEventHolder

event button holder:
    n = 100
    steps: int = 0
    while n > 1:
        n = n / 2
        steps += 1
    print(steps)
```

Внутри цикла `break` выходит из него, а `continue` начинает следующий круг.

> Цикл выполняется целиком внутри одного кадра. После примерно 1500 кругов игра упадёт. Если не уверены, что `while` закончится, возьмите `repeat 100:` и `break`. Чтобы делать что-то постепенно, нужен не цикл, а событие `update` или [таймер](time).

## Имя из ветки

Если имя получило значение только в одной ветке, после неё пользоваться им нельзя:

```ult wrong
use button "Button" UltEventHolder
flag loud

event button holder:
    if loud:
        volume = 1
    print(volume)
```

Дайте значение заранее, и всё заработает:

```ult run="button"
use button "Button" UltEventHolder
flag loud

event button holder:
    volume = 0.3
    if loud:
        volume = 1
    print(volume)
```

## Закончить раньше

`return` прекращает событие. Удобно, чтобы сразу отсечь лишнее:

```ult
use body "" Rigidbody
use sound "Hit" AudioSource

event body collisionEnter:
    if param0.relativeVelocity.magnitude < 2:
        return
    sound.Play()
```
