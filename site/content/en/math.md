# Math and movement

## Operations

```=

`/` always gives a fraction. `div` divides whole numbers. The remainder `%` of a positive divisor is never negative, which makes it handy for going in circles.

## Vectors

A vector is three numbers in brackets: right, up, forward. Vectors can be added, subtracted and multiplied by a number.

```=

Ready-made directions: `up`, `down`, `left`, `right`, `fwd`, `back`. These are the directions of the world. Those of an object come from the object: `door.forward`, `door.up`, `door.right`.

You can change one part of a vector:

```=

## Moving smoothly

| Function | How it moves | When to use it |
|---|---|---|
| `moveto(x, goal, step)` | At a steady speed, arrives exactly | Doors, elevators, needles |
| `lerp(x, goal, 5 * dt)` | Fast at first, then slower and slower | Soft following |
| `smoothstep(a, b, t)` | Starts and stops softly | A path that follows the time |

```=

The door rises by 2.5 meters at 2 meters per second.

## Rotations

A rotation is made from angles with `euler(x, y, z)`. To turn little by little there is `qrotateto`: its third number says how many degrees it may turn at a time.

```=

`lookrot` turns a direction into the rotation that looks there. The direction from one point to another is "where to minus where from".

Angles cannot be moved with plain `moveto`: between 350 and 10 degrees it would take the long way. For angles there are `movetoangle`, `lerpangle` and `deltaangle`.

## Forces

An item with physics is moved by a force and not by `position`, or it goes through walls.

```=

The second word says what kind of force it is:

| Word | What it does |
|---|---|
| `Force` | An ordinary force. Heavy things speed up more slowly. |
| `Acceleration` | The same acceleration for any mass |
| `Impulse` | One push. Heavy things fly less far. |
| `VelocityChange` | One push, the same for any mass |

`Force` and `Acceleration` belong into the event `fixed`, where they act all the time. `Impulse` and `VelocityChange` suit a hit or a shot.

## Chance

```=

The condition at the end is true about one time in five.

## Swinging and blinking

```=

All functions with descriptions are in the [reference](functions-list).
