# Методы игры

Функции ultc это малая часть того, что доступно. Всё открытое в Unity, Marrow и BONELAB вызывается по своему имени из C#. Если вы нашли метод в документации Unity, скорее всего, он заработает.

```ult
use body "" Rigidbody
use screen "Screen" Renderer
use smoke "Smoke" ParticleSystem
use door "Door" Animator
use button "Button" UltEventHolder

event button holder:
    body.useGravity = false
    body.AddTorque(up * 5, Impulse)
    screen.material.color = color(1, 0.3, 0)
    smoke.Play()
    door.SetBool("open", true)
```

## Создать и удалить

`instantiate` делает копию объекта, который уже есть в префабе. Образец держат выключенным.

```ult
use button "Button" UltEventHolder
use ball "Ball" Rigidbody
use hole "Hole" Transform

event button holder:
    copy = instantiate(ball, hole.position, hole.rotation)
    copy.gameObject.SetActive(true)
    copy.velocity = hole.forward * 12
    destroy(copy.gameObject, 5)
```

Копия исчезнет через пять секунд. Если их не удалять, игра начнёт тормозить.

> Так можно копировать простые объекты. Предметы BONELAB с `MarrowEntity` и `Poolee` создавайте через `CrateSpawner`: на нём есть метод `SpawnSpawnable()`.

```ult
use button "Button" UltEventHolder
use spawner "Spawner" CrateSpawner

event button holder:
    spawner.SpawnSpawnable()
```

Убрать сам предмет, на котором стоит скрипт, можно так:

```ult
use me "" Poolee
use button "Button" UltEventHolder

event button holder:
    me.Despawn()
```

## Найти компонент

У объекта, который пришёл из события, компоненты ищут через `GetComponent`:

```ult
use zone "Zone" ZoneEvents

event zone zoneEnter:
    body = param0.GetComponentInChildren(Rigidbody, false)
    if body != null:
        body.AddForce(up * 8, VelocityChange)
```

Если компонента нет, вернётся `null`. Вызов метода у `null` прервёт всё событие, поэтому проверяйте.

## Луч

```ult
use eye "Eye" Transform
use lamp "Lamp"

event eye fixed:
    lamp.SetActive(Physics.Raycast(eye.position, eye.forward, 5))
```

Лампа горит, если впереди ближе пяти метров что-то есть.

## Где игрок

Ближе всего к голове игрока стоит камера:

```ult
use sign "Sign" Transform

event sign late:
    eye = Camera.main.transform
    sign.rotation = lookrot(sign.position - eye.position)
```

Табличка всегда повёрнута к игроку.

## Массивы от игры

Массив, который вернула игра, можно читать по номеру. Сохранить его в переменную или пронести внутрь `if` нельзя, поэтому берите нужное сразу:

```ult
use crate "" Rigidbody
use button "Button" UltEventHolder

event button holder:
    parts = crate.gameObject.GetComponentsInChildren(Renderer)
    print(parts.Length)
    parts[0].enabled = false
```

## Подсказать тип

Некоторые методы возвращают просто «объект». Если вы знаете, что это, скажите через `as`:

```ult
use root "" Transform
use button "Button" UltEventHolder

event button holder:
    sound = root.GetComponentInChildren(AudioSource, true) as AudioSource
    sound.Play()
```

## Чего вызвать нельзя

Файлы, сеть, процессы и `Application`: BONELAB не пускает к ним моды. Методы с `ref` и `out` UltEvents вызвать не умеет.
