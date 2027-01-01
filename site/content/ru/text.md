# Текст и экраны

Поставьте `f` перед кавычками, и в фигурные скобки можно вписать значение:

```ult run="h"
use h "" UltEventHolder
use label "Label" TextMeshPro
var speed = 12.345
var ammo: int = 7

event h holder:
    label.text = f"{speed} m/s, {ammo} left"
    print(label.text)
```

## Сколько знаков показать

После двоеточия пишут формат:

```ult run="h"
use h "" UltEventHolder
var x = 1234.5678
var n: int = 7

event h holder:
    print(f"{x:F0}")
    print(f"{x:F2}")
    print(f"{n:D3}")
    print(f"{0.25:P0}")
    print(f"[{n,5}]")
```

| Формат | Что делает |
|---|---|
| `:F1` | Один знак после точки |
| `:D3` | Целое число, дополненное нулями до трёх знаков |
| `:P0` | Проценты |
| `:0.##` | До двух знаков, лишние нули не показываются |
| `,5` | Ширина в пять знаков, слева пробелы |

Это форматы .NET, [полный список у Microsoft](https://learn.microsoft.com/dotnet/standard/base-types/standard-numeric-format-strings). Если нужна сама фигурная скобка, напишите её дважды: `{{`.

## Выбор внутри текста

```ult run="h"
use h "" UltEventHolder
var ammo: int = 0

event h holder:
    print(f"state: {"ready" if ammo > 0 else "empty"}")
```

## Цвет и размер

TextMeshPro понимает теги прямо в тексте:

```ult
use body "" Rigidbody
use hud "Screen/Text" TextMeshPro

event body update:
    speed = body.velocity.magnitude
    if speed > 20:
        hud.text = f"<color=red><b>{speed:F0}</b></color>"
    else:
        hud.text = f"{speed:F0}"
```

## Экран, который не тормозит

Обновлять надпись каждый кадр незачем. Десяти раз в секунду хватит с запасом:

```ult
use body "" Rigidbody
use hud "Screen/Text" TextMeshPro

timer refresh 0.1:
    hud.text = f"{body.velocity.magnitude:F0} m/s"
    refresh.Invoke()

event body start:
    refresh.Invoke()
```

## print

`print` пишет в журнал игры. Он лежит в `%USERPROFILE%\AppData\LocalLow\Stress Level Zero\BONELAB\Player.log`. Так проще всего узнать, дошло ли дело до нужной строки. В [симуляторе](simulator) текст виден сразу.
