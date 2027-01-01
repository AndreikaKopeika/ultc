# Simulator

The simulator runs a script without Unity and without the game. It is good for checking logic: counters, timers, conditions.

Save this door as `door.ult`:

```=

## Press the button

```=

```=

The simulator ran the event of the button and showed the variables after it. The door is open, and it took three calls.

## See every call

```=

```=

## Run frames

```=

Without `--event` whole frames are run: `update`, `fixed`, `late` and the timers that are due. What the script prints with `print` appears after the word `log`.

## Real tests

From Python you can press, wait and check:

```text
import ultc
from ultc.sim import Sim

with open("door.ult", encoding="utf-8") as f:
    sim = Sim(ultc.Compiler().compile(f.read()))

sim.begin()                     # awake, enable, start
sim.fire("button", "_Event")    # the button was pressed
sim.tick(50)                    # 50 frames passed

assert sim.value("open")
assert not sim.errors
print(sim.objects["door"].rot)
```

| | |
|---|---|
| `sim.value("open")` | The value of a variable |
| `sim.objects["door"]` | An object: `pos`, `rot`, `text` and more |
| `sim.output` | What `print` wrote |
| `sim.errors` | Errors that would have stopped an event |
| `sim.mock("Camera", "get_main", None)` | Sets what a method of the game returns |

## What it cannot do

It has no physics: nothing falls or collides. Methods of the game it does not know do nothing and return an empty value. So check grips, zones and sound in the game.
