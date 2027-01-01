# Examples

Every script can be copied whole. Above it you see which objects the prefab needs.

## A door with a button

```=

```=

The pivot of the door has to be at its hinges. How to connect a button to an `UltEventHolder` is described in [Buttons and grips](events#buttons-and-grips).

## Sliding doors with a sensor

```=

```=

The doors close only when everyone has left. The distance is not stored separately: the script reads it from the right door.

## An elevator

```=

```=

`MovePosition` moves the cabin through physics, and passengers ride along. While `moving` is off the event ends at once: an elevator that stands still costs almost nothing and does not ring.

## A bomb with a countdown

```prefab
Bomb  Rigidbody
  Arm  UltEventHolder
  Label  TextMeshPro
  Beep  AudioSource
  Blast  particles and sound of the explosion, object switched off
```

```=

Pressing again does no harm: during the countdown `left` is above zero. `enable` puts everything back, so the bomb can be spawned again.

## An automatic gun with reloading

```prefab
Gun  Rigidbody
  Trigger  UltEventHolder
  Reload  UltEventHolder
  Muzzle  Transform
  Bullet  Rigidbody, object switched off
  Shot  AudioSource
  Ammo  TextMeshPro
```

```=

## A turret

It turns to its target, fires while the target is close, and reloads.

```=

```=

## A trampoline

```=

```=

## A speedometer

```=

```=

The digits change ten times per second and the needle every frame, so that it moves smoothly.

## A hovering platform

While the ground is closer than the height, the platform is pushed up, and `DAMPING` calms the bouncing. The ray goes down from the center, so the platform should have no other collider of its own below that point.

```=

```=

## A code lock

The buttons have to be pressed in the order 1, 3, 2.

```=

```=

## A switch for Fusion

Every player has their own variables of a script. To switch a lamp for everyone, the value goes to the component `RPCBool` of LabFusion, which calls the handler at each player.

```prefab
Lamp post  
  Toggle  UltEventHolder
  Changed  UltEventHolder
  RPC  RPCBool, its onVariableChangedHolder is Changed
  Lamp  
```

```=

`SetValue` returns `true` only if the value went out over the network. In single player and without Fusion the script switches the lamp itself. So the mod works in both cases.

Three things that people trip over here:

- The object `RPC` has to be switched on at all times, or Fusion does not find it.
- **Requires Ownership** is off if anyone may press.
- The path of the object `RPC` is the same for all players. Rename it in an update, and the old version of the mod no longer understands the new one.
