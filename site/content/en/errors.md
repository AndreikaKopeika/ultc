# Mistakes and solutions

ultc shows all mistakes at once, with the number of the line. These are the most common ones.

## A typo in a name

```=

ultc suggests a similar name. Upper and lower case matter: `Velocity` and `velocity` are different names.

## A name that is not declared

```=

Every object needs a `use` line at the top of the file.

## A missing colon

```=

A line that is followed by an indent ends with a colon.

## and instead of &&

```=

The ultc language has `&&`, `||` and `!`. The words `and`, `or`, `not` work in [Python](python).

## The wrong type

```=

On the right there has to be what the property expects. `float("5")` makes a number of a text, `str(5)` makes a text of a number.

## An event declared twice

```=

Put everything into one block.

## A function that calls itself

```=

Use `repeat` or `while`.

## It compiled, but nothing happens in the game

Check in this order:

1. **Are the calls in the prefab?** Select the object and find the component of the event. It should have a list. If not, press **Compile and apply** again and check that the right prefab is chosen.
2. **Was the script reached?** Put `print("here")` first in the event, build the mod and look for this word in `Player.log`. If it is not there, the event did not run: the zone is too small, the button is not connected, the object is off.
3. **Was there an exception?** Look for `Exception` in the same file. An error stops the event where it happened. Most often it is a call of `null`.
4. **Is it the right mod?** Pack the pallet again and check that the game loaded the new version.

`Player.log` is in `%USERPROFILE%\AppData\LocalLow\Stress Level Zero\BONELAB\`.

## The second spawn behaves differently

The game does not create the item anew but takes the old one, and its variables keep their values. Reset them in the event `enable`, [here is an example](events#the-life-of-an-object).

## "the plan will need an object selected in Unity"

No prefab is named. Add the line `prefab "Assets/…"` to the script or the option `-p`. In the Unity window it is enough to fill in the field **Prefab**.

## "Calls that do not bind in this project"

The project has no method that a call needs. Usually the object simply lacks the component named in `use`. Less often the version of the SDK differs from the one the list of methods in ultc was made from.

## "Python was not found"

Install Python from [python.org](https://www.python.org/downloads/) with "Add python.exe to PATH" ticked and restart Unity. Or write the path of `python.exe` into the ultc window, under **Tools**.

## The game crashed

The most likely cause is a loop that did not end. A `while` of more than about 1500 turns crashes the game. [How to avoid it](logic#while-as-long-as-it-is-true).

If nothing helped, [write about it](https://github.com/AndreikaKopeika/ultc/issues) and attach the script.
