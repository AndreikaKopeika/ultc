# C#

The script looks like an ordinary Unity class, but it does not get into the game. ultc reads the text and makes UltEvents of it.

```=

## The file Ult.cs

To make Unity accept `UltScript` and `[Use]`, create the file `Ult.cs` once:

```=

It has to be in `Assets`, but not inside an `Editor` folder. Completion in Visual Studio and Rider works with it too.

## What is written how

| ultc | C# |
|---|---|
| `prefab "Assets/Door.prefab"` | `[Prefab("Assets/Door.prefab")]` above the class |
| `use lamp "Lamp" Light` | `[Use("Lamp")] Light lamp;` |
| `expose FORCE = 2` | `[Expose] float force = 2f;` |
| `var ammo: int = 5` | A field `int ammo = 5;` |
| `const MAX = 12` | `const int Max = 12;` |
| `event body fixed:` | `[On(nameof(body), "fixed")]` above a method |
| `param0` | The parameter of that method |
| `when x > 5:` | `When(x > 5, () => { … });` |
| `else:` after `when` | A second function in `When` |
| `after 2:` | `After(2, () => { … });` |
| `repeat i 3:` | `for (int i = 0; i < 3; i++)` |

## Messages of Unity

Events of the root can be written as the usual methods: `Start`, `Update`, `FixedUpdate`, `LateUpdate`, `OnEnable`, `OnCollisionEnter`, `OnTriggerEnter` and so on.

```=

## What else works

`while`, `do`, `switch` in both forms, `c ? a : b`, `GetComponent<T>()`, `(int)x`, `is null`, `string.Format`, texts with `$"…"`. Dividing whole numbers gives a whole number, as it should.

## What is missing

Properties, coroutines, `foreach`, `try`, `out`, lists and classes of your own. Instead of a coroutine use `After` or a [timer](time). ultc points to the line it did not understand.
