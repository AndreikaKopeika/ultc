# Ошибки и решения

ultc показывает все ошибки сразу, с номером строки. Вот те, что встречаются чаще всего.

## Опечатка в имени

```ult wrong
use body "" Rigidbody
use label "Label" TextMesh

event body fixed:
    label.text = f"{body.velocty}"
```

ultc предложит похожее имя. Большие и маленькие буквы различаются: `Velocity` и `velocity` это разные имена.

## Имя не объявлено

```ult wrong
use button "Button" UltEventHolder

event button holder:
    lamp.SetActive(true)
```

Каждому объекту нужна строка `use` вверху файла.

## Нет двоеточия

```ult wrong
use button "Button" UltEventHolder

event button holder
    print("hi")
```

Строка, после которой идёт отступ, кончается двоеточием.

## and вместо &&

```ult wrong
use button "Button" UltEventHolder
var heat = 0

event button holder:
    if heat > 10 and heat < 20:
        print("warm")
```

В языке ultc пишут `&&`, `||` и `!`. Слова `and`, `or`, `not` работают в [Python](python).

## Не тот тип

```ult wrong
use body "" Rigidbody

event body start:
    body.mass = "heavy"
```

Справа должно быть то же, что ждёт свойство. Число из текста делает `float("5")`, текст из числа `str(5)`.

## Событие описано дважды

```ult wrong
use button "Button" UltEventHolder

event button holder:
    print("one")

event button holder:
    print("two")
```

Сложите всё в один блок.

## Функция вызывает себя

```ult wrong
use h "" UltEventHolder

func count(n):
    print(n)
    count(n - 1)

event h holder:
    count(3)
```

Возьмите `repeat` или `while`.

## Скрипт собрался, но в игре тихо

Проверьте по порядку:

1. **Есть ли вызовы в префабе.** Выделите объект и найдите компонент события. В нём должен быть список. Если его нет, нажмите **Compile and apply** ещё раз и проверьте, тот ли префаб выбран.
2. **Дошло ли до скрипта.** Поставьте первой строкой события `print("here")`, соберите мод и ищите это слово в `Player.log`. Если слова нет, событие не запускалось: мала зона, не привязана кнопка, выключен объект.
3. **Нет ли исключения.** Найдите в том же файле `Exception`. Ошибка прерывает событие на том месте, где случилась. Чаще всего это вызов у `null`.
4. **Тот ли мод запущен.** Пересоберите паллет и проверьте, что игра загрузила новую версию.

`Player.log` лежит в `%USERPROFILE%\AppData\LocalLow\Stress Level Zero\BONELAB\`.

## Второй спавн ведёт себя иначе

Игра не создаёт предмет заново, а достаёт старый, и переменные остаются прежними. Сбросьте их в событии `enable`, [пример здесь](events#жизнь-объекта).

## «the plan will need an object selected in Unity»

Не назван префаб. Добавьте в скрипт строку `prefab "Assets/…"` или параметр `-p`. В окне Unity достаточно заполнить поле **Prefab**.

## «Calls that do not bind in this project»

В проекте нет метода, который нужен вызову. Обычно на объекте просто нет компонента, названного в `use`. Реже версия SDK в проекте отличается от той, по которой сделан список методов ultc.

## «Python was not found»

Установите Python с [python.org](https://www.python.org/downloads/) с галочкой «Add python.exe to PATH» и перезапустите Unity. Или впишите путь к `python.exe` в окне ultc, в разделе **Tools**.

## Игра вылетела

Самая вероятная причина это цикл, который не кончился. `while` дольше примерно 1500 кругов роняет игру. [Как этого избежать](logic#while-пока-верно).

Если ничего не помогло, [напишите об этом](https://github.com/AndreikaKopeika/ultc/issues) и приложите скрипт.
