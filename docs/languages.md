# Python, JavaScript, C# and Rust

A script in one of these languages is translated to the [ultc language](language.md) and compiled from
there. It never runs as Python or C#: only what can be expressed as UltEvents is accepted, and the rest
is refused with a message that names the line.

`python ultc.py script.py --ult` prints the translation.

What is the same in all four:

- objects of the prefab are declared with `use`, constants for the Unity window with `expose`
- values at the top of the file (fields in C# and Rust) are remembered between events
- `when` runs once when a condition becomes true, `after` runs later
- the classes and methods of the game have their C# names
- numbers behave as in the language you write: `-7 % 3` is `2` in Python and `-1` in the others,
  `7 / 2` is `3` for whole numbers in C# and Rust, `Math.round(2.5)` is `3`
- `after` started again before it ran sees the newer values of local names, see
  [Statements](language.md#statements)
- there are no lists, dictionaries, exceptions, imports of other files or classes of your own

## Python

```python
import math
from ult import *

body = use("", Rigidbody)
zone = use("Zone", ZoneEvents)
LIMIT = expose(5.0)

count: int = 0
last: GameObject = None


def grade(x: float) -> str:
    return "low" if x < LIMIT else "high"


@on(zone, "zoneEnter")
def enter(entity: MarrowEntity):
    global count, last
    if entity is None:
        return
    last = entity.gameObject
    count += 1
    with when(count > 3):
        print("many")
    with otherwise():
        print("few again")
    with after(0.5):
        print(f"{count:03d} {math.sqrt(count):.2f} {grade(count)}")
    for i in range(3):
        body.AddForce(Vector3.up * i, ForceMode.Impulse)
```

Also: `while`, `match`, `a < b < c`, `x in (1, 2)`, `a, b = b, a`, arguments by name, `math.*`,
`random.random()` and `random.uniform(a, b)`. As in Python, a function needs `global` to change a value of the file.

A parameter without a type takes whatever is passed.

## JavaScript

```js
const body = use("", Rigidbody);
const zone = use("Zone", ZoneEvents);
const LIMIT = expose(5);

let count = 0;
/** @type {GameObject} */
let last = null;

const grade = (x) => (x < LIMIT ? "low" : "high");

on(zone, "zoneEnter", (entity) => {
  if (entity == null) return;
  last = entity.gameObject;
  count++;
  when(count > 3, () => console.log("many"), () => console.log("few again"));
  after(0.5, () => {
    console.log(`${count} ${Math.sqrt(count).toFixed(2)} ${grade(count)}`);
  });
  for (let i = 0; i < 3; i++) {
    body.AddForce(Vector3.up * i, ForceMode.Impulse);
  }
});
```

Also: `while`, `do`, `switch`, `new Vector3(x, y, z)`, `typeOf(Rigidbody)`, `cast(Rigidbody, x)`. Vectors
are added and multiplied with `+ - * /`. Names have no types, so a type that does not follow from a
value is written in a `/** @type {...} */` comment.

`Object` of Unity is called `UnityObject` here.

## C#

```csharp
using Ult;
using UnityEngine;
using SLZ.Marrow.Interaction;
using SLZ.Marrow.Zones;

public class Counter : UltScript
{
    [Use("")] Rigidbody body;
    [Use("Zone")] ZoneEvents zone;
    [Expose] float limit = 5f;

    int count;
    GameObject last;

    string Grade(float x) => x < limit ? "low" : "high";

    [On(nameof(zone), "zoneEnter")]
    void Enter(MarrowEntity entity)
    {
        if (entity == null) return;
        last = entity.gameObject;
        count++;
        When(count > 3, () => Debug.Log("many"), () => Debug.Log("few again"));
        After(0.5f, () => { Debug.Log($"{count:D3} {Mathf.Sqrt(count):F2} {Grade(count)}"); });
        for (int i = 0; i < 3; i++)
            body.AddForce(Vector3.up * i, ForceMode.Impulse);
    }

    void FixedUpdate()
    {
        transform.Rotate(0, 90 * Time.fixedDeltaTime, 0);
    }
}
```

Also: `while`, `do`, `switch` in both forms, `Start`, `Update`, `OnTriggerEnter` and the other messages of
Unity, `GetComponent<T>()`, `(int)x`, `is null`, `string.Format`. `[Prefab("Assets/Door.prefab")]` on the class
names the prefab. Not supported: properties, coroutines, `foreach`, `try`, `out`.

The script needs [`Ult.cs`](#completion) to compile in Unity. Neither file reaches the game; only the
events do.

## Rust

```rust
use ult::*;

#[derive(Script)]
struct Counter {
    #[object("")]
    body: Rigidbody,
    #[object("Zone")]
    zone: ZoneEvents,
    #[expose(5.0)]
    limit: f32,
    count: i32,
    #[init(None)]
    last: Option<GameObject>,
}

impl Counter {
    fn grade(&self, x: f32) -> String {
        if x < self.limit { "low".to_string() } else { "high".to_string() }
    }

    #[on(zone, zoneEnter)]
    fn enter(&mut self, entity: MarrowEntity) {
        self.last = Some(entity.gameObject);
        self.count += 1;
        when(self.count > 3, || println!("many")).otherwise(|| println!("few again"));
        after(0.5, || println!("{:03} {:.2} {}", self.count, (self.count as f32).sqrt(), self.grade(self.count as f32)));
        for i in 0..3 {
            self.body.AddForce((Vector3::up() * i as f32, ForceMode::Impulse));
        }
    }
}
```

Also: `while`, `loop`, `match`, `if` and blocks as values, `(0..10).rev()`, `.step_by(2)`, `const`. A method with
several versions takes its arguments as one tuple: `AddForce((force, mode))`. Static properties are
functions: `Time::deltaTime()`. Not supported: `if let`, traits, generics, `Vec`.

## Completion

`--types` writes files that describe the game's classes to your editor. Run it for the folder with
your scripts, or use "ultc: Write type files next to this script" in VS Code:

```bash
python ultc.py path/to/scripts --types python
```

| | Written | Editor |
|---|---|---|
| `python` | `ult.pyi` | any with Python support |
| `javascript` | `ult.d.ts`, `jsconfig.json` | any with JavaScript support |
| `csharp` | `Ult.cs` | Unity's usual ones; put it in `Assets`, outside of an `Editor` folder |
| `rust` | `Cargo.toml`, `ult-types/` | rust-analyzer; `cargo check --examples` checks the scripts |

JavaScript has no operators for vectors, so the editor takes `a.position - b.position` for a number.
Write `/** @type {Vector3} */` before such a name to get completion for it. ultc itself does not need this.
