# Функции

Когда одно и то же нужно в нескольких местах, дайте этому имя.

```ult run="fire*2; reload; fire"
use fire "Fire" UltEventHolder
use reload "Reload" UltEventHolder
use label "Label" TextMesh
var ammo: int = 7

func show():
    label.text = f"{ammo} left"
    print(label.text)

event fire holder:
    ammo -= 1
    show()

event reload holder:
    ammo = 7
    show()
```

## Параметры

В скобках перечисляют то, что функция получает. Без типа это дробное число. После `=` пишут значение на случай, если его не передали.

```ult run="h"
use h "" UltEventHolder
var health: int = 100

func hurt(damage: int, times: int = 1):
    health -= damage * times
    print(health)

event h holder:
    hurt(10)
    hurt(5, 3)
```

## Результат

Тип результата пишут после стрелки, а сам результат после `return`:

```ult run="h"
use h "" UltEventHolder

func grade(speed) -> string:
    if speed < 10:
        return "slow"
    if speed < 30:
        return "fast"
    return "crazy"

event h holder:
    print(grade(25))
```

## Формула в одну строку

Для короткой формулы есть `def`. Она подставляется прямо в место вызова.

```ult
use body "" Rigidbody
use label "Label" TextMesh
def kmh(v) = v * 3.6

event body update:
    label.text = f"{kmh(body.velocity.magnitude):F0} km/h"
```

## Любой тип

`auto` принимает что угодно:

```ult run="h"
use h "" UltEventHolder

func twice(x: auto) -> auto:
    return x + x

event h holder:
    print(twice(4))
    print(twice("ha"))
```

Функция не может вызывать саму себя. Вместо этого возьмите [цикл](logic#while-пока-верно).
