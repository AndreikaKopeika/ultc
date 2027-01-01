# Time and timers

## after: a little later

```=

`after` delays only its own block. Everything written below it runs at once.

Inside the block you can use the names that existed before it:

```=

There is one place for these names. If a second guest comes in within the three seconds, the block runs twice, both times with the second one. If that is a problem, take no new ones while you wait:

```=

## timer: again and again

A timer with a name is started with `Invoke()`. To make it repeat, let it start itself.

```=

A timer is much cheaper than `update`: four times per second instead of sixty.

## Cooldown

To keep something from happening more than twice per second, remember the time:

```=

`now` is the time since the game started, in seconds. The button was pressed three times in a row and once more a second later, and it fired twice.

## Smoothly

`moveto` moves a number to its goal at a steady speed. Here a light comes up within half a second:

```=

Other ways are on the page [Math and movement](math).

## When the object disappears

When an item is removed from the world, everything that was waiting is forgotten. After it spawns again the timer has to be started again, so for items from the spawn gun start it in `enable` and not in `start`.
