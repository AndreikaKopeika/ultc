# Quick start

We will make a crate that switches a lamp on and off when something hits it. It takes one prefab and four lines of code.

## What you need

- A Unity project with the Marrow SDK, the one you build your mods in.
- Python 3.11 or newer from [python.org](https://www.python.org/downloads/). Tick "Add python.exe to PATH" in the installer.

## 1. Install ultc

1. Download the [archive from GitHub](https://github.com/AndreikaKopeika/ultc/archive/refs/heads/main.zip) and unpack it.
2. Copy `ultc.py` and the folder `ultc` into `Assets/Editor/ultc/` of your project.
3. Copy the three files of `unity/Editor/` into `Assets/Editor/`.

It should look like this:

```=

When Unity has compiled the files, the menu gets **Tools > UltEvents > Compiler**.

## 2. Prepare the prefab

Take any item of yours with a `Rigidbody` on its root. Add a child object named `Lamp` and put a `Light` on it.

```prefab
Crate  Rigidbody, MeshCollider and whatever it had
  Lamp  Light
```

## 3. Write the script

Open **Tools > UltEvents > Compiler**, press **New** and save the file `crate.ult` in the `Assets` folder. The window writes a sample into it. Replace it: open the file with **Edit** and paste this.

```=

What it says:

- `use crate "" Rigidbody` gives the name `crate` to the `Rigidbody`. Empty quotes mean the root of the prefab.
- `use lamp "Lamp"` gives the name `lamp` to the child object `Lamp`.
- `event crate collisionEnter:` means "when the crate has hit something".
- `!lamp.activeSelf` is "the opposite of what it is now": a lamp that is on goes off, one that is off goes on.

A line inside an event starts with four spaces. The indent tells ultc what belongs to the event.

## 4. Compile

In the same window choose your prefab in the field **Prefab** and press **Compile and apply**.

If the script has a mistake, a line with its place appears under the buttons. Click it, and the file opens where it is.

After this the root of the prefab has the component `CollisionEvents3D` with the finished list of calls. Pack the pallet as usual and drop the crate in the game.

## 5. Improve it

Right now the lamp reacts to the lightest touch. Let it count only hard hits, and burn out after the fifth:

```=

- `expose FORCE = 2` is a setting. It shows up in the compiler window, where you can change it without touching the script.
- `var hits: int = 0` remembers the number of hits between events.
- `param0` is what the event passes along. Here it describes the collision, and the speed of the hit comes from it.

Switch on **Compile on save** in the window, and the prefab is updated each time you save the script.

## What next

- [How it works](how): why a script becomes calls, and what follows from that.
- [Objects](objects) and [Events](events): everything you can react to.
- [Examples](examples): a door, an elevator, a timer, a turret. Copy them whole.
- Prefer [Python](python), [JavaScript](javascript), [C#](csharp) or [Rust](rust)? Write in that, the steps are the same.
