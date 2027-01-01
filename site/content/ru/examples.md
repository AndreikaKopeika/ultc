# Примеры

Каждый скрипт можно скопировать целиком. Над ним показано, какие объекты нужны в префабе.

## Дверь по кнопке

```prefab
Door frame  
  Door  Transform
  Button  UltEventHolder
  Creak  AudioSource
```

```ult
use button "Button" UltEventHolder
use door "Door" Transform
use creak "Creak" AudioSource
expose ANGLE = 95
expose SPEED = 140
flag open

event button holder:
    open = !open
    creak.Play()

event door update:
    goal = euler(0, ANGLE if open else 0, 0)
    door.localRotation = qrotateto(door.localRotation, goal, SPEED * dt)
```

Точка вращения двери должна стоять на петлях. Как связать кнопку с `UltEventHolder`, написано в разделе [Кнопки и ручки](events#кнопки-и-ручки).

## Раздвижные двери с датчиком

```prefab
Gate  
  Zone  BoxCollider (Is Trigger), Zone, ZoneEvents
  Left  Transform
  Right  Transform
```

```ult
use zone "Zone" ZoneEvents
use left "Left" Transform
use right "Right" Transform
var inside: int = 0

event zone zoneEnter:
    inside += 1

event zone zoneExit:
    inside = max(0, inside - 1)

event left update:
    gap = moveto(right.localPosition.x, 1.2 if inside > 0 else 0, 3 * dt)
    right.localPosition = (gap, 0, 0)
    left.localPosition = (-gap, 0, 0)
```

Двери закроются, только когда выйдут все. Расстояние не хранится отдельно: скрипт читает его у правой створки.

## Лифт

```prefab
Shaft  
  Cabin  Rigidbody (Is Kinematic)
  Button  UltEventHolder
  Top  Transform
  Bottom  Transform
  Bell  AudioSource
```

```ult
use cabin "Cabin" Rigidbody
use button "Button" UltEventHolder
use top "Top" Transform
use bottom "Bottom" Transform
use bell "Bell" AudioSource
expose SPEED = 2
flag going_up
flag moving

event button holder:
    going_up = !going_up
    moving = true

event cabin fixed:
    if !moving:
        return
    goal = top.position if going_up else bottom.position
    cabin.MovePosition(moveto(cabin.position, goal, SPEED * fdt))
    if dist(cabin.position, goal) < 0.01:
        moving = false
        bell.Play()
```

`MovePosition` двигает кабину через физику, и пассажиры едут вместе с ней. Пока `moving` выключен, событие сразу заканчивается: стоящий лифт почти ничего не стоит и не звонит.

## Бомба с обратным отсчётом

```prefab
Bomb  Rigidbody
  Arm  UltEventHolder
  Label  TextMeshPro
  Beep  AudioSource
  Blast  частицы и звук взрыва, объект выключен
```

```ult run="arm; wait 6"
use bomb "" Rigidbody
use arm "Arm" UltEventHolder
use label "Label" TextMeshPro
use beep "Beep" AudioSource
use blast "Blast"
expose SECONDS = 5
var left: int = 0

timer tick 1:
    left -= 1
    label.text = f"{left}"
    print(label.text)
    if left > 0:
        beep.Play()
        tick.Invoke()
    else:
        blast.SetActive(true)
        print("boom")

event arm holder:
    if left == 0:
        left = SECONDS
        label.text = f"{left}"
        tick.Invoke()

event bomb enable:
    left = 0
    label.text = "OFF"
    blast.SetActive(false)
```

Повторное нажатие ничего не испортит: пока идёт отсчёт, `left` больше нуля. В `enable` всё возвращается к началу, поэтому бомбу можно заспавнить снова.

## Автомат с перезарядкой

```prefab
Gun  Rigidbody
  Trigger  UltEventHolder
  Reload  UltEventHolder
  Muzzle  Transform
  Bullet  Rigidbody, объект выключен
  Shot  AudioSource
  Ammo  TextMeshPro
```

```ult
use gun "" Rigidbody
use trigger "Trigger" UltEventHolder
use reload "Reload" UltEventHolder
use muzzle "Muzzle" Transform
use bullet "Bullet" Rigidbody
use shot "Shot" AudioSource
use label "Ammo" TextMeshPro
const MAGAZINE = 12
expose SPEED = 40
var ammo: int = MAGAZINE
var ready_at = 0
flag reloading

event trigger holder:
    if reloading || ammo == 0 || now < ready_at:
        return
    ready_at = now + 0.12
    ammo -= 1
    label.text = f"{ammo}"
    shot.pitch = rand(0.95, 1.05)
    shot.Play()
    copy = instantiate(bullet, muzzle.position, muzzle.rotation)
    copy.gameObject.SetActive(true)
    copy.velocity = muzzle.forward * SPEED
    destroy(copy.gameObject, 3)
    gun.AddForceAtPosition(muzzle.forward * -2, muzzle.position, Impulse)

event reload holder:
    if reloading:
        return
    reloading = true
    label.text = "..."
    after 1.5:
        ammo = MAGAZINE
        reloading = false
        label.text = f"{ammo}"
```

## Турель

Поворачивается к цели, стреляет, пока цель близко, и перезаряжается.

```prefab
Turret  Rigidbody
  Head  Transform
  Target  Transform
  Label  TextMesh
  Shot  AudioSource
  Zone  BoxCollider (Is Trigger), Zone, ZoneEvents
```

```ult
use base "" Rigidbody
use head "Head" Transform
use target "Target" Transform
use label "Label" TextMesh
use shot "Shot" AudioSource
use zone "Zone" ZoneEvents
expose RANGE = 12
const TURN_SPEED = 90
const MAGAZINE = 5
var ammo: int = MAGAZINE
var cooldown
flag armed

func fire():
    ammo -= 1
    cooldown = 0.25
    shot.Play()
    base.AddForce(head.forward * -40, Impulse)

event zone zoneEnter:
    armed = true

event base fixed:
    to_target = target.position - head.position
    distance = to_target.magnitude
    cooldown = max(0, cooldown - fdt)
    if armed && distance > 0.1:
        head.rotation = qrotateto(head.rotation, lookrot(to_target), TURN_SPEED * fdt)
    if armed && distance <= RANGE && ammo > 0 && cooldown <= 0:
        fire()
    when ammo <= 0:
        after 2:
            ammo = MAGAZINE
    label.text = f"{ammo}/{MAGAZINE} {distance:F1} m"
```

## Батут

```prefab
Trampoline  
  Zone  BoxCollider (Is Trigger)
  Boing  AudioSource
```

```ult
use zone "Zone" Collider
use boing "Boing" AudioSource
expose POWER = 9

event zone triggerEnter:
    body = param0.attachedRigidbody
    if body != null:
        body.velocity.y = POWER
        boing.Play()
```

## Спидометр

```prefab
Car  Rigidbody
  Dash  
    Speed  TextMeshPro
    Needle  Transform
```

```ult
use car "" Rigidbody
use speed "Dash/Speed" TextMeshPro
use needle "Dash/Needle" Transform
const MAX = 120

timer refresh 0.1:
    speed.text = f"{car.velocity.magnitude * 3.6:F0}"
    refresh.Invoke()

event car enable:
    refresh.Invoke()

event needle update:
    part = clamp01(car.velocity.magnitude * 3.6 / MAX)
    needle.localRotation = slerp(needle.localRotation, euler(0, 0, 120 - part * 240), 8 * dt)
```

Цифры обновляются десять раз в секунду, а стрелка каждый кадр, чтобы двигалась гладко.

## Парящая платформа

Пока до опоры меньше заданной высоты, платформу толкает вверх, а `DAMPING` гасит скачки. Луч идёт вниз из центра, поэтому под центром не должно быть других коллайдеров самой платформы.

```prefab
Hover  Rigidbody
```

```ult
use body "" Rigidbody
expose HEIGHT = 2
expose STIFFNESS = 30
expose DAMPING = 6

event body fixed:
    if Physics.Raycast(body.position, down, HEIGHT):
        body.AddForce(up * (STIFFNESS - body.velocity.y * DAMPING), Acceleration)
```

## Кодовый замок

Нужно нажать кнопки в порядке 1, 3, 2.

```prefab
Lock  
  One  UltEventHolder
  Two  UltEventHolder
  Three  UltEventHolder
  Door  
```

```ult run="two; one; three; two"
use one "One" UltEventHolder
use two "Two" UltEventHolder
use three "Three" UltEventHolder
use door "Door"
var step: int = 0

func press(key: int):
    wanted: int = 1
    if step == 1:
        wanted = 3
    elif step == 2:
        wanted = 2
    if key == wanted:
        step += 1
        print(f"{step} of 3")
    else:
        step = 0
        print("wrong")
    if step == 3:
        door.SetActive(false)
        print("open")

event one holder:
    press(1)
event two holder:
    press(2)
event three holder:
    press(3)
```

## Выключатель для Fusion

Переменные скрипта у каждого игрока свои. Чтобы лампа переключилась у всех, значение отдают компоненту `RPCBool` из LabFusion, а он вызывает обработчик у каждого.

```prefab
Lamp post  
  Toggle  UltEventHolder
  Changed  UltEventHolder
  RPC  RPCBool, в поле onVariableChangedHolder стоит Changed
  Lamp  
```

```ult
use toggle "Toggle" UltEventHolder
use changed "Changed" UltEventHolder
use rpc "RPC" RPCBool
use lamp "Lamp"

event toggle holder:
    wanted = !lamp.activeSelf
    if (rpc.SetValue(wanted) as bool) != true:
        lamp.SetActive(wanted)

event changed holder:
    lamp.SetActive(rpc.GetLatestValue())
```

`SetValue` возвращает `true`, только если значение ушло по сети. В одиночной игре и без Fusion лампу переключает сам скрипт. Поэтому мод работает в обоих случаях.

Три вещи, о которые здесь спотыкаются:

- Объект `RPC` должен быть всегда включён, иначе Fusion его не найдёт.
- Галочка **Requires Ownership** снята, если нажимать могут все.
- Путь к объекту `RPC` одинаков у всех игроков. Переименовали его в обновлении, и старая версия мода перестанет понимать новую.
