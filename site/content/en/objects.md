# Objects and components

A script begins with the objects it works with. The word for this is `use`.

```=

```=

After `use` come three things:

| Part | What it is |
|---|---|
| `door` | The name in the script. Choose any. |
| `"Frame/Door"` | The path inside the prefab, from the root. The root is `""`. |
| `Transform` | The component. Without it you get the GameObject itself. |

The letters of the path have to match exactly, upper and lower case included.

## Object or component

A GameObject can be switched on and off as a whole. A component gives you what it can do itself. If you need both, declare the object twice:

```=

From a component you can always get to its object: `bulb.gameObject.SetActive(false)`. And to its place in the world: `bulb.transform.position`.

## Common components

| Component | What you do with it |
|---|---|
| `Transform` | Move and turn: `position`, `localPosition`, `rotation`, `localRotation`, `Rotate()` |
| `Rigidbody` | Push: `AddForce()`, `velocity`, `mass`, `MovePosition()` |
| `AudioSource` | Sound: `Play()`, `Stop()`, `volume`, `pitch` |
| `Light` | Light: `enabled`, `intensity`, `color` |
| `TextMeshPro`, `TextMesh` | Text: `text`, `color` |
| `ParticleSystem` | Particles: `Play()`, `Stop()` |
| `Animator` | Animations: `SetBool()`, `SetTrigger()`, `SetFloat()` |
| `UltEventHolder` | A point that anyone can call: `Invoke()` |
| `ZoneEvents` | A Marrow zone: someone came in or left |

All other components of Unity, Marrow and BONELAB work too. Methods have the names they have in C#.

## Which prefab to write into

The script can name its prefab, so that you do not have to choose it in the window:

```=

## Classes ultc does not know

If a method exists in your project but ultc does not find it, give its class a name with `static` and write it in full, with the assembly:

```=
