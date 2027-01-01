# Events

Code in ultc runs when something happens. First comes the object, then the event:

```=

This cube turns 90 degrees per second. ultc adds the event component to the object by itself.

## Every frame

| Event | When |
|---|---|
| `update` | Every frame. For what is seen: rotations, texts, light. |
| `fixed` | Every physics step. For forces and speeds. |
| `late` | After the frame, when everything has moved. For following something. |

Frames do not all last the same time. To keep a speed independent of that, multiply by `dt` in `update` and `late`, and by `fdt` in `fixed`.

> These events cost the most: their calls are made dozens of times per second. If a zone or a timer will do, use that.

## The life of an object

| Event | When |
|---|---|
| `awake` | The object was created |
| `enable` | The object was switched on, also after it is spawned |
| `start` | Before the first frame, once |
| `disable` | The object was switched off |
| `destroy` | The object was removed |

BONELAB does not create an item anew if it was spawned before: the game takes the old one and switches it on. `start` does not run again then, and variables keep their old values. So reset them in `enable`:

```=

## Collisions and triggers

| Event | When | `param0` |
|---|---|---|
| `collisionEnter` | The object hit something | `Collision` |
| `collisionStay`, `collisionExit` | It touches, it stopped touching | `Collision` |
| `triggerEnter` | A collider came into the trigger | `Collider` |
| `triggerStay`, `triggerExit` | The collider is inside, it left | `Collider` |

What an event passes along is in `param0`. If there is more than one value, `param1` and `param2` follow.

```=

## Marrow zones

To learn that a player or an item came in, a zone is handier: it reacts once to the whole creature and not to each of its colliders.

```=

The object `Zone` needs a collider with **Is Trigger** on, the component `Zone` and `ZoneEvents`. Who is let in is set in `ZoneEvents`, in the field Activator Tags. For the player it is the tag `Player`.

`zoneOnce` runs only for the first one who comes in.

> If a zone stays silent, make its collider much larger first. A zone that is too small is more common than a mistake in the script.

## Buttons and grips

`holder` runs when something calls the `UltEventHolder`. It is the bridge to everything that can call events itself: buttons, grips, seats.

```=

In the prefab find, for example, the `SimpleGripEvents` of a grip. Add a call to `OnIndexDown`, drag the object `Logic/Fire` into it and choose `UltEventHolder.Invoke`. Now the trigger of the controller runs your script.

A script can call such an event too: `fire.Invoke()`.

## Any other event

If a component has an UltEvent, you can reach it by the name of its field. The component has to be named in `use`:

```=

## The rule of one event

One event of one object is declared once in a script. If there are several things to do, write them one after another in the same block or put them into [functions](functions).
