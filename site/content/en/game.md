# Methods of the game

The functions of ultc are a small part of what you can use. Everything public in Unity, Marrow and BONELAB is called by its C# name. If you found a method in the documentation of Unity, it will most likely work.

```=

## Create and remove

`instantiate` makes a copy of an object that is already in the prefab. Keep the original switched off.

```=

The copy disappears after five seconds. If copies are never removed, the game slows down.

> This works for simple objects. Create BONELAB items with a `MarrowEntity` and a `Poolee` through a `CrateSpawner`: it has the method `SpawnSpawnable()`.

```=

The item that carries the script can be removed like this:

```=

## Finding a component

Components of an object that came from an event are found with `GetComponent`:

```=

If there is no such component, you get `null`. Calling a method of `null` stops the whole event, so check for it.

## A ray

```=

The lamp is on when there is something less than five meters ahead.

## Where the player is

The thing closest to the head of the player is the camera:

```=

The sign always faces the player.

## Arrays from the game

An array that the game returned can be read by number. You cannot keep it in a variable or take it into an `if`, so take what you need at once:

```=

## Telling the type

Some methods return just "an object". If you know what it is, say so with `as`:

```=

## What cannot be called

Files, network, processes and `Application`: BONELAB keeps mods away from them. Methods with `ref` and `out` cannot be called by UltEvents.
