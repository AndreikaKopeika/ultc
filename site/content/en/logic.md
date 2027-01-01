# Conditions and loops

## if

```=

Comparisons: `==` equal, `!=` not equal, `<`, `>`, `<=`, `>=`.

Conditions are joined like this: `&&` is "and", `||` is "or", `!` is "not". As soon as the answer is known, the rest is not computed, so a check for `null` goes first:

```=

## A choice in one line

```=

Read it as "90 if open, otherwise 0".

## when: once

In `update`, an `if` runs every frame while its condition is true. For a sound that is bad: it starts over sixty times per second. `when` runs once, at the moment the condition becomes true.

```=

The `else` of a `when` also runs once, when the condition stops being true. You can leave it out.

| | `if` | `when` |
|---|---|---|
| True for 100 frames | Runs 100 times | Runs once |
| Good for | Forces, movement, choices | Sounds, flashes, messages, counting |

## repeat: a number of times

```=

`i` counts from zero: 0, 1, 2. If you do not need the number, write `repeat 3:`.

## while: as long as it is true

```=

Inside a loop, `break` leaves it and `continue` starts the next turn.

> A loop runs completely within one frame. After about 1500 turns the game crashes. If you are not sure that a `while` ends, use `repeat 100:` and `break`. To do something little by little you need not a loop but the event `update` or a [timer](time).

## A name from a branch

If a name got its value in only one of the branches, you cannot use it after them:

```=

Give it a value first, and it works:

```=

## Ending early

`return` ends the event. It is handy for getting rid of cases that do not matter:

```=
