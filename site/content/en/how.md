# How it works

The game is built in a way that C# from mods does not run. But it has UltEvents: components that hold a list of calls and make them one after another. They can call almost any method of the game and of Unity, and pass the result of one call to a later one.

You can click such a list together in the inspector. For a lamp that is enough, but a formula for lift takes a hundred rows that nobody can read afterwards. ultc writes these lists for you.

## The way of a script

1. You write a script. It names objects of the prefab and says what to do in each event.
2. ultc checks it and turns it into a plan: a `.json` file with all the calls.
3. The window in Unity writes the plan into the prefab.

Only the prefab gets into the game. The script, ultc and Python are needed by you alone.

## What is inside

Take a counter:

```=

The number to the left of a line is how many calls it makes. Open the list under the script to see them all.

UltEvents cannot add, so ultc puts the number into a vector and calls the addition of vectors. They cannot store values either, so `clicks` lives in the position of an empty object. You do not have to think about it, but now you know where the price of a line comes from.

## The object __ultc

Everything a script needs to work is in the prefab, inside the object `__ultc`. It is deleted and built anew each time you compile, so keep nothing of your own in it.

Events that the script declares are overwritten completely. Other events of the prefab are left alone.

## What ultc cannot do

- Anything the game does not have. You can use methods of Unity, Marrow and BONELAB, but not classes of your own.
- Files, network and processes. BONELAB forbids them in mods, and ultc refuses them at once.
- Keep lists. A variable holds one number, vector, text or object.
- Send variables to other players. For Fusion there is [an example](examples#a-switch-for-fusion).
