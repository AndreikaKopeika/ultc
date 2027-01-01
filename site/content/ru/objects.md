# Объекты и компоненты

Скрипт начинается со списка объектов, с которыми он работает. Для этого есть слово `use`.

```ult
use body "" Rigidbody
use door "Frame/Door" Transform
use lamp "Frame/Lamp"

event body start:
    door.localPosition = (0, 0, 0)
    lamp.SetActive(false)
```

```prefab
Bunker  Rigidbody
  Frame  
    Door  
    Lamp  Light
```

После `use` идут три вещи:

| Часть | Что это |
|---|---|
| `door` | Имя в скрипте. Придумайте любое. |
| `"Frame/Door"` | Путь внутри префаба, от корня. Корень пишется как `""`. |
| `Transform` | Компонент. Если его не указать, это сам GameObject. |

Буквы в пути должны совпадать точно, включая большие и маленькие.

## Объект или компонент

С GameObject можно включать и выключать объект целиком. С компонентом доступно то, что умеет он сам. Если нужно и то и другое, объявите объект дважды:

```ult
use button "Button" UltEventHolder
use lamp "Lamp"
use bulb "Lamp" Light

event button holder:
    lamp.SetActive(true)
    bulb.intensity = 2
```

От компонента всегда можно дойти до его объекта: `bulb.gameObject.SetActive(false)`. А до места в мире: `bulb.transform.position`.

## Частые компоненты

| Компонент | Что с ним делают |
|---|---|
| `Transform` | Двигают и поворачивают: `position`, `localPosition`, `rotation`, `localRotation`, `Rotate()` |
| `Rigidbody` | Толкают: `AddForce()`, `velocity`, `mass`, `MovePosition()` |
| `AudioSource` | Звук: `Play()`, `Stop()`, `volume`, `pitch` |
| `Light` | Свет: `enabled`, `intensity`, `color` |
| `TextMeshPro`, `TextMesh` | Надпись: `text`, `color` |
| `ParticleSystem` | Частицы: `Play()`, `Stop()` |
| `Animator` | Анимации: `SetBool()`, `SetTrigger()`, `SetFloat()` |
| `UltEventHolder` | Точка, которую может вызвать кто угодно: `Invoke()` |
| `ZoneEvents` | Зона Marrow: кто-то вошёл или вышел |

Работают и все остальные компоненты Unity, Marrow и BONELAB. Имена методов такие же, как в C#.

## Какой префаб собирать

Префаб можно назвать прямо в скрипте, чтобы не выбирать его в окне:

```ult
prefab "Assets/Crate/Crate.prefab"

use lamp "Lamp" Light

event lamp start:
    lamp.enabled = true
```

## Классы, которых ultc не знает

Если метод есть в вашем проекте, но ultc его не нашёл, дайте классу имя через `static` и укажите его полностью, вместе со сборкой:

```ult
static Screens = "UnityEngine.Screen, UnityEngine.CoreModule"
use h "" UltEventHolder

event h holder:
    print(Screens.width)
```
