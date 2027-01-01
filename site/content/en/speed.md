# Speed

The game looks up every UltEvents call by the name of its method, which is much slower than ordinary code. So the price of a script is its number of calls. ultc tries to make fewer of them and shows you how many there are.

## Where to look

The number to the left of a line, in the examples on this site and in the Unity window, is how many calls the line makes. A line without a number costs nothing or is counted with its neighbour.

```=

## How much is it in calls

| What | Calls |
|---|---|
| Read or write a variable | 1 |
| `+`, `-`, `*`, `/` | 1, sometimes 2 |
| Compare | 2–3 |
| `if`, `when` | 1–4 |
| A turn of `repeat` | 1 and what is inside |
| `const`, `expose`, math with known numbers | 0 |

## How to write cheaper scripts

The events `update` and `fixed` cost the most, because they run every frame. Nobody notices a hundred calls in the event of a button, but the same hundred in `update` are thousands per second.

- Update texts with a [timer](text#a-screen-that-does-not-slow-the-game), not every frame.
- Put a zone instead of checking a distance every frame.
- Do the heavy things only when they are needed:

```=

While nobody is at the wheel, the event costs almost nothing.

## Levels

The level is chosen in the Unity window or with `-O`. The default is 2, and it is usually the best choice.

| Level | What it does | The plane above, calls per step |
|---|---|---|
| 0 | Calls as written. For finding a mistake in the list of calls. | 35 to 46 |
| 1 | Computes known numbers beforehand, does not repeat itself, removes what is not needed | 25 to 36 |
| 2 | Also looks for the form with the fewest calls in the whole script | 22 to 31 |
| 3 | Also copies functions and bodies of loops. Bigger prefab, faster loops. | 22 to 31 |

The smaller number is for when no branch runs, the larger one for when all of them do.

A script does the same at every level. Only two things can differ: infinities that come from dividing by zero, and the moment at which a call of `null` fails.

## Repeating yourself is fine

If you write `body.velocity.magnitude` three times in a row, it is called once: ultc sees that the answer has not changed. So write what is easy to read and leave the saving to it.
