# События

Код в ultc выполняется, когда что-то случилось. Сначала пишется объект, потом событие:

```ult
use cube "Cube" Transform

event cube update:
    cube.Rotate(0, 90 * dt, 0)
```

Этот куб поворачивается на 90 градусов в секунду. Нужный компонент событий ultc добавит на объект сам.

## Каждый кадр

| Событие | Когда |
|---|---|
| `update` | Каждый кадр. Для того, что видно: повороты, надписи, свет. |
| `fixed` | Каждый шаг физики. Для сил и скоростей. |
| `late` | После кадра, когда всё уже сдвинулось. Для слежения за чем-то. |

Кадры длятся по-разному. Чтобы скорость от этого не зависела, умножайте на `dt` в `update` и `late` и на `fdt` в `fixed`.

> Эти события самые дорогие: их вызовы выполняются десятки раз в секунду. Если можно обойтись зоной или таймером, обойдитесь.

## Жизнь объекта

| Событие | Когда |
|---|---|
| `awake` | Объект создан |
| `enable` | Объект включился, в том числе после спавна |
| `start` | Перед первым кадром, один раз |
| `disable` | Объект выключился |
| `destroy` | Объект удалён |

BONELAB не создаёт предмет заново, если он уже спавнился: игра достаёт старый и включает его. `start` тогда не повторится, а переменные сохранят прежние значения. Поэтому сбрасывайте их в `enable`:

```ult
use piggy "" Rigidbody
use coins "Coins"
var hits: int = 0

event piggy enable:
    hits = 0
    coins.SetActive(false)

event piggy collisionEnter:
    hits += 1
    if hits == 3:
        coins.SetActive(true)
```

## Столкновения и триггеры

| Событие | Когда | `param0` |
|---|---|---|
| `collisionEnter` | Объект обо что-то ударился | `Collision` |
| `collisionStay`, `collisionExit` | Касается, перестал касаться | `Collision` |
| `triggerEnter` | В триггер вошёл коллайдер | `Collider` |
| `triggerStay`, `triggerExit` | Коллайдер внутри, вышел | `Collider` |

То, что событие передало с собой, лежит в `param0`. Если значений несколько, дальше идут `param1`, `param2`.

```ult
use body "" Rigidbody
use sound "Hit" AudioSource

event body collisionEnter:
    speed = param0.relativeVelocity.magnitude
    if speed > 1:
        sound.volume = clamp01(speed / 10)
        sound.Play()
```

## Зоны Marrow

Чтобы узнать, что вошёл игрок или предмет, удобнее зона: она реагирует один раз на существо целиком, а не на каждый его коллайдер.

```ult
use zone "Zone" ZoneEvents
use light "Light"
var inside: int = 0

event zone zoneEnter:
    inside += 1
    light.SetActive(true)
    print(f"{param0.name} came in")

event zone zoneExit:
    inside -= 1
    if inside <= 0:
        inside = 0
        light.SetActive(false)
```

На объекте `Zone` нужны коллайдер с галочкой **Is Trigger**, компонент `Zone` и `ZoneEvents`. Кого пускать, выбирают в `ZoneEvents`, в поле Activator Tags. Для игрока это тег `Player`.

`zoneOnce` срабатывает только на первого вошедшего.

> Если зона молчит, сначала сделайте коллайдер заметно больше. Слишком маленькая зона встречается чаще, чем ошибка в скрипте.

## Кнопки и ручки

`holder` запускается, когда кто-то вызвал `UltEventHolder`. Это мостик ко всему, что умеет вызывать события само: кнопкам, хватам, сиденьям.

```ult
use fire "Logic/Fire" UltEventHolder
use muzzle "Muzzle" ParticleSystem

event fire holder:
    muzzle.Play()
```

В префабе найдите, например, `SimpleGripEvents` на ручке. Добавьте в `OnIndexDown` новый вызов, перетащите туда объект `Logic/Fire` и выберите `UltEventHolder.Invoke`. Теперь курок запускает ваш скрипт.

Из скрипта такое событие тоже можно вызвать: `fire.Invoke()`.

## Любое другое событие

Если у компонента есть UltEvent, до него можно дойти по имени поля. Компонент при этом указывают в `use`:

```ult
use zone "Zone" ZoneEvents

event zone onZoneEnterOneShot:
    print("the first one")
```

## Правило одного события

Одно и то же событие одного объекта описывают в скрипте один раз. Если дел несколько, пишите их подряд в одном блоке или разнесите по [функциям](functions).
