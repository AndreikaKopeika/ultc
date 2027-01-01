# C#

Скрипт выглядит как обычный класс Unity, но в игру он не попадает. ultc читает текст и делает из него UltEvents.

```csharp
using Ult;
using UltEvents;
using UnityEngine;

public class LampButton : UltScript
{
    [Use("Button")] UltEventHolder button;
    [Use("Lamp")] Light lamp;

    int clicks;

    [On(nameof(button), "holder")]
    void Press()
    {
        clicks++;
        lamp.enabled = !lamp.enabled;
        Debug.Log($"click {clicks}");
    }
}
```

## Файл Ult.cs

Чтобы Unity не ругалась на `UltScript` и `[Use]`, один раз создайте файл `Ult.cs`:

```powershell
python ultc.py Assets/Scripts --types csharp
```

Он должен лежать в `Assets`, но не внутри папки `Editor`. С ним же работают подсказки в Visual Studio и Rider.

## Что как пишется

| ultc | C# |
|---|---|
| `prefab "Assets/Door.prefab"` | `[Prefab("Assets/Door.prefab")]` над классом |
| `use lamp "Lamp" Light` | `[Use("Lamp")] Light lamp;` |
| `expose FORCE = 2` | `[Expose] float force = 2f;` |
| `var ammo: int = 5` | Поле `int ammo = 5;` |
| `const MAX = 12` | `const int Max = 12;` |
| `event body fixed:` | `[On(nameof(body), "fixed")]` над методом |
| `param0` | Параметр этого метода |
| `when x > 5:` | `When(x > 5, () => { … });` |
| `else:` после `when` | Вторая функция в `When` |
| `after 2:` | `After(2, () => { … });` |
| `repeat i 3:` | `for (int i = 0; i < 3; i++)` |

## Сообщения Unity

События корня можно писать привычными методами: `Start`, `Update`, `FixedUpdate`, `LateUpdate`, `OnEnable`, `OnCollisionEnter`, `OnTriggerEnter` и так далее.

```csharp
using Ult;
using UnityEngine;

public class Alarm : UltScript
{
    [Use("")] Rigidbody body;
    [Use("Label")] TextMesh label;
    [Use("Siren")] AudioSource siren;
    [Expose] float limit = 20f;

    float Kmh(float speed) => speed * 3.6f;

    void FixedUpdate()
    {
        float speed = body.velocity.magnitude;
        label.text = $"{Kmh(speed):F0} km/h";
        When(speed > limit, () =>
        {
            siren.Play();
            After(3, () => { siren.Stop(); });
        });
    }

    void OnCollisionEnter(Collision hit)
    {
        float force = Mathf.Sqrt(hit.relativeVelocity.magnitude);
        for (int i = 0; i < 3; i++)
            body.AddForce(Vector3.up * force * i, ForceMode.Impulse);
    }
}
```

## Что ещё работает

`while`, `do`, `switch` в обеих формах, `c ? a : b`, `GetComponent<T>()`, `(int)x`, `is null`, `string.Format`, строки `$"…"`. Деление целых даёт целое, как и положено.

## Чего нет

Свойств, корутин, `foreach`, `try`, `out`, списков и своих классов. Вместо корутины берут `After` или [таймер](time). ultc укажет на строку, которую не понял.
