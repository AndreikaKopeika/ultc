# The ultc language

A script names objects of a prefab, declares what has to be remembered, and says what happens in
which event. Blocks are marked by indentation and comments start with `#`.

```ult
use door "Door" Transform
use button "Button" UltEventHolder

flag open

event button holder:
    open = !open

event door fixed:
    angle = 90 if open else 0
    door.localRotation = qrotateto(door.localRotation, euler(0, angle, 0), 120 * fdt)
```

## Declarations

They stand at the beginning of a line, in any order.

| Declaration | Meaning |
|---|---|
| `prefab "Assets/Door.prefab"` | the prefab to write into |
| `use name "Path/In/Prefab" Component` | an object of the prefab; `""` is the root; without a component it is the GameObject |
| `const NAME = 5` | a value known when compiling; costs nothing |
| `expose NAME = 5` | a constant that can be changed in the Unity window or with `--set NAME=7` |
| `var name = 0` | a value that is remembered between events |
| `vec name = (0, 0, 0)` | the same as `var name: vec3` |
| `flag name = true` | the same as `var name: bool` |
| `def kmh(v) = v * 3.6` | an expression that is put in place of its call |
| `func name(x: float) -> float:` | a function |
| `timer name 0.5:` | a block that runs half a second after `name.Invoke()` |
| `static Name = "Full.Type, Assembly"` | a type that ultc does not know |
| `event target kind:` | what happens in an event |

## Types

`float`, `int`, `bool`, `string`, `vec2`, `vec3`, `quat`, `color`, and every class of the game, such
as `Rigidbody` or `MarrowEntity`. `auto` means "whatever is passed".

A type is written after a colon. Where it is left out, it follows from the value:

```ult
use h "" UltEventHolder

var speed                   # float, 0
var ammo: int = 5
var last: GameObject        # null
var angle: quat = euler(0, 90, 0)

event h holder:
    ammo -= 1
```

A `var` without a type that starts with a whole number is a float. A local name is an `int` as long
as only whole numbers are put into it.

## Events

| Kind | When |
|---|---|
| `update`, `fixed`, `late` | every frame, every physics step, after every frame |
| `awake`, `start`, `enable`, `disable`, `destroy` | in the life of the object |
| `holder`, `delayed` | when something invokes the UltEventHolder or DelayedUltEventHolder |
| `zoneEnter`, `zoneExit`, `zoneOnce` | an entity in a Marrow zone |
| `triggerEnter`, `triggerStay`, `triggerExit` | a collider in a trigger |
| `collisionEnter`, `collisionStay`, `collisionExit` | a collision |

Any other UltEvent of a component is reached by the name of its field, when `use` names the component:
`event zone onZoneEnterOneShot:`. A missing component of an event is added.

What an event passes is called `param0`, `param1` and so on:

```ult
use zone "Zone" ZoneEvents

event zone zoneEnter:
    if param0 != null:
        print(f"{param0.name} came in")
```

An event of one object may be declared once.

## Statements

```ult
use body "" Rigidbody
use spark "Spark"
use sound "Sound" AudioSource
var n = 0

event body fixed:
    speed = body.velocity.magnitude     # a local name
    n += 1                              # also -= *= /= %=
    body.velocity.y = 0                 # one part of a vector

    if speed > 10:
        n = 0
    elif speed > 5:
        n = 1
    else:
        n = 2

    when speed > 20:                    # once, when it becomes true
        sound.Play()
    else:                               # once, when it stops being true
        sound.Stop()

    repeat i 3:                         # i is 0, 1, 2
        if i == n:
            continue
        print(i)

    while n > 0:
        n -= 1
        if n == 7:
            break

    after 0.5:                          # later; the rest does not wait
        spark.SetActive(false)

    if speed < 1:
        return
    spark.SetActive(true)
```

`pass` does nothing. A block started with `after` keeps the values that local names had when it was
started. There is one place for them: if the same `after` is started again before it ran, it runs twice,
and both times with the newer values. When the object is despawned, blocks that still wait are forgotten.

The latch of a `when` lives in the prefab. When a pooled object is despawned while the condition is
true, the `else` arm runs; when it spawns again, the first arm does.

A local name that is given a value in only some of the branches cannot be used after them. The
compiler says so.

## Functions

```ult
use h "" UltEventHolder
var hits = 0

func hit(damage: float, times = 1):
    hits += damage * times

func grade(x) -> string:
    if x < 10:
        return "low"
    return "high"

func twice(x: auto) -> auto:
    return x + x

event h holder:
    hit(3)
    hit(3, 2)
    print(grade(hits) + twice("!"))
```

Parameters without a type are floats. A function cannot call itself. Short functions are copied to
where they are called; long ones become an event of their own, so the size of the prefab does not
grow with the number of calls. [Level 3](#optimization) copies long ones too.

## Expressions

From the loosest to the tightest:

| | |
|---|---|
| `a if test else b` | only the chosen side runs |
| `\|\|`, then `&&` | stop at the first answer |
| `== != < > <= >=` | |
| `+ -`, then `* / %` | `%` follows the sign of the divisor: `-1 % 4` is `3` |
| `-x !x` | |
| `x.name`, `f(x)`, `list[0]`, `x as Type` | |

`/` gives a fraction, also for whole numbers. `div(a, b)` and `rem(a, b)` divide the way C# does.
`int(x)` rounds down, `trunc(x)` cuts the fraction off.

`(1, 2, 3)` is a vec3 and `(1, 2)` is a vec2. Vectors can be added, subtracted, and multiplied by
numbers; `quat * vec3` turns a vector.

Texts are joined with `+` or written with holes. After a colon comes a
[.NET format](https://learn.microsoft.com/dotnet/standard/base-types/custom-numeric-format-strings),
after a comma the width:

```ult
use h "" UltEventHolder
var x = 1.25

event h holder:
    print(f"{x:F1} {x,8} {{braces}} {"big" if x > 1 else "small"}")
```

## The game's own methods

Everything public can be used by its C# name: `body.AddForce(up, Impulse)`, `sound.volume = 0.5`,
`Physics.gravity`, `Mathf.PerlinNoise(x, y)`, `ForceMode.Impulse`. If only one enum fits, its name can
be left out.

```ult
use h "" UltEventHolder
use source "Crate"

event h holder:
    made = instantiate(source, (0, 2, 0), Quaternion.identity)
    made.GetComponent(Rigidbody).mass = 3
    made.GetComponentsInChildren(Collider)[0].enabled = false
    destroy(made, 5)
```

`x as Type` tells the compiler a type it cannot know, for example the result of a `static` method.

## Functions of the language

| | |
|---|---|
| Numbers | `abs sign sqrt floor ceil round pow exp log min max clamp clamp01 lerp lerpu unlerp smoothstep moveto pingpong repeat approx int trunc div rem float rand` |
| Trigonometry (radians) | `sin cos tan asin acos atan atan2` |
| Angles (degrees) | `deltaangle lerpangle movetoangle` |
| Vectors | `vec2 vec3 dot cross scale dist mag sqrmag normalize lerp slerp moveto min max clampmag project onplane reflect angle signedangle` |
| Rotations | `euler angleaxis lookrot fromto inverse slerp qrotateto angle` |
| Texts | `str fmt concat print name_of` |
| Objects | `instantiate destroy` |
| Values | `dt fdt now gravity up down left right fwd back zero one PI DEG2RAD RAD2DEG MAXFLOAT` |

`round` rounds halves to the even number, like Unity. `dt` and `fdt` are the lengths of a frame and of a
physics step, `now` is the time.

## How it works, and what it costs

UltEvents can only call methods. A sum of two numbers is therefore a call of `Vector3.op_Addition`
with the numbers in `y`; a variable is a generated object that keeps its value in its position, or in
the delay of a timer that never runs; a branch is an object that is switched on. ultc does this, and leaves out what is not needed: it computes
constants, does not repeat a call whose result is still valid, and removes code without an effect.

| | Calls |
|---|---|
| reading or writing a variable | 1 |
| `+ - * /` | 1, and 1 more where a real `float` is needed |
| a comparison | 2 to 3 |
| `if`, `when` | 1 to 4 |
| a turn of `repeat` | 1 and its body |

`--stats` shows the real numbers.

### Optimization

`-O` on the command line, or *Optimization* in the Unity window:

| Level | |
|---|---|
| 0 | The calls as they are written. For looking for a mistake in the list of calls. |
| 1 | Computes constants, does not repeat a call whose result is still valid, removes calls without an effect. |
| 2 | The default. Also looks at the whole script to find the form with the fewest calls. |
| 3 | Also copies functions and the bodies of loops, as far as the prefab does not grow too much. Helps scripts with loops and functions; the others stay as they are at level 2. |

What level 2 does:

- A number that is mostly used as a real `float` is stored as one, the others stay inside a vector.
- A value that only one branch needs is computed in that branch.
- `if x == 1`, `elif x == 2`, ... are tested together, without a branch for "none of these before".
- `if c: x = f()`, `else: x = 0` sets the 0 first and needs one branch.
- `if c: door.SetActive(true)`, `else: door.SetActive(false)` needs none.
- A variable that is only given whole numbers is compared as a whole number.
- Texts are put together with as few calls as possible.

A script does the same at every level. The exceptions are numbers that are not finite, which come from a
division by zero or `log(0)`, and mistakes: a call that throws, for example on a missing object, may be made
later, or not at all if nothing needs its result.

## Limits

- `repeat` and `while` run inside one frame. A `repeat` with a constant count has no limit but time.
  Any other loop can take about 1500 turns; more of them overflow the stack and **crash the game**. If you
  are not sure that a loop ends, use `repeat` with a constant count and `break`.
- There are no lists or classes of your own. Arrays that the game returns can be read and changed, but not
  kept: a branch that needs one has to ask for it again.
- What is remembered stays with the object. It is not sent to other players.
