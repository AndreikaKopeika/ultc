# Время и таймеры

## after: чуть позже

```ult run="button; wait 2"
use button "Button" UltEventHolder

event button holder:
    print("three")
    after 0.5:
        print("two")
        after 0.5:
            print("one")
    print("this does not wait")
```

`after` откладывает только свой блок. Всё, что написано ниже него, выполняется сразу.

Внутри блока доступны имена, которые были до него:

```ult
use zone "Zone" ZoneEvents

event zone zoneEnter:
    guest = param0.gameObject
    after 3:
        if guest != null:
            guest.SetActive(false)
```

Место под эти имена одно. Если за три секунды войдёт второй гость, блок выполнится два раза, и оба раза со вторым. Если это мешает, не принимайте новых, пока ждёте:

```ult
use zone "Zone" ZoneEvents
flag busy

event zone zoneEnter:
    if busy:
        return
    busy = true
    guest = param0.gameObject
    after 3:
        busy = false
        if guest != null:
            guest.SetActive(false)
```

## timer: снова и снова

Таймер с именем запускают через `Invoke()`. Чтобы он повторялся, пусть запускает сам себя.

```ult run="wait 1.1"
use lamp "Lamp"
var beats: int = 0

timer blink 0.25:
    lamp.SetActive(!lamp.activeSelf)
    beats += 1
    print(f"beat {beats}")
    if beats < 4:
        blink.Invoke()

event lamp start:
    blink.Invoke()
```

Таймер намного дешевле, чем `update`: четыре раза в секунду вместо шестидесяти.

## Перезарядка

Чтобы что-то срабатывало не чаще, чем раз в полсекунды, запомните время:

```ult run="button*3; wait 1; button"
use button "Button" UltEventHolder
var ready_at = 0

event button holder:
    if now < ready_at:
        return
    ready_at = now + 0.5
    print("bang")
```

`now` это время с запуска игры в секундах. Кнопку нажали три раза подряд, потом ещё раз через секунду, и выстрелов вышло два.

## Плавно, а не рывком

`moveto` двигает число к цели с постоянной скоростью. Здесь свет разгорается за полсекунды:

```ult
use lamp "Lamp" Light
flag on = true

event lamp update:
    lamp.intensity = moveto(lamp.intensity, 2 if on else 0, 4 * dt)
```

Другие способы собраны на странице [Математика и движение](math).

## Если объект исчез

Когда предмет убрали из мира, всё, что ждало своего часа, забывается. После нового спавна таймер надо запустить снова, поэтому запускайте его в `enable`, а не в `start`, если предмет достают из спавн-гана.
