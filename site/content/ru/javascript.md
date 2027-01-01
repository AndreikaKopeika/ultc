# JavaScript

Скрипт на JavaScript переводится на язык ultc, а оттуда в UltEvents. В игре нет движка JavaScript, поэтому доступно не всё, но пишется как обычно.

```js
const button = use("Button", UltEventHolder);
const lamp = use("Lamp", Light);

/** @type {int} */
let clicks = 0;

on(button, "holder", () => {
  clicks++;
  lamp.enabled = !lamp.enabled;
  console.log(`click ${clicks}`);
});
```

Файл должен заканчиваться на `.js`. Остальное как в [быстром старте](start).

## Что как пишется

| ultc | JavaScript |
|---|---|
| `use lamp "Lamp" Light` | `const lamp = use("Lamp", Light);` |
| `expose FORCE = 2` | `const FORCE = expose(2);` |
| `var heat = 0` | `let heat = 0;` вверху файла |
| `event body fixed:` | `on(body, "fixed", () => { … });` |
| `param0` | Параметр этой функции |
| `when x > 5:` | `when(x > 5, () => { … });` |
| `else:` после `when` | Вторая функция: `when(x > 5, () => { … }, () => { … });` |
| `after 2:` | `after(2, () => { … });` |
| `repeat i 3:` | `for (let i = 0; i < 3; i++)` |
| `(0, 1, 0)` | `new Vector3(0, 1, 0)` |
| `dt`, `fdt`, `now` | `Time.deltaTime`, `Time.fixedDeltaTime`, `Time.time` |

Имена событий те же, [вот они все](events). Векторы складываются и умножаются обычными знаками: `a + b * 2`.

## Типы

В JavaScript их не пишут, и обычно ultc догадывается сам. Если значения ещё нет или число должно быть целым, помогает комментарий:

```js
const zone = use("Zone", ZoneEvents);
const button = use("Button", UltEventHolder);

/** @type {GameObject} */
let guest = null;

on(zone, "zoneEnter", (entity) => {
  guest = entity.gameObject;
});

on(button, "holder", () => {
  if (guest != null) console.log(guest.name);
});
```

## Пример побольше

```js
const body = use("", Rigidbody);
const label = use("Label", TextMeshPro);
const alarm = use("Alarm", AudioSource);
const LIMIT = expose(20);

const kmh = (speed) => speed * 3.6;

on(body, "fixed", () => {
  const speed = body.velocity.magnitude;
  label.text = `${kmh(speed).toFixed(0)} km/h`;
  when(speed > LIMIT, () => {
    alarm.Play();
    after(3, () => alarm.Stop());
  });
});

on(body, "collisionEnter", (hit) => {
  const force = Math.sqrt(hit.relativeVelocity.magnitude);
  for (let i = 0; i < 3; i++) {
    body.AddForce(Vector3.up * force * i, ForceMode.Impulse);
  }
});
```

## Что ещё работает

`while`, `do`, `switch`, выбор `c ? a : b`, `Math.*`, `toFixed`, `typeOf(Rigidbody)`, `cast(Rigidbody, x)`. Класс `Object` из Unity называется `UnityObject`, чтобы не путать с обычным.

## Чего нет

Массивов и объектов в скобках, классов, `try`, `async`, `import`. ultc укажет на строку, которую не понял.

## Подсказки в редакторе

```powershell
python ultc.py Assets/Scripts --types javascript
```

Команда положит в папку `ult.d.ts` и `jsconfig.json`. После этого редактор дополняет имена классов и методов.

В самом JavaScript векторы не складывают, поэтому редактор примет `a.position - b.position` за число. На сборку это не влияет. Чтобы вернуть подсказки, поставьте перед именем `/** @type {Vector3} */`.
