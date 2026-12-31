# Tools

## Command line

```bash
python ultc.py door.ult -p Assets/Door.prefab
```

writes `door.json`, the plan that Unity applies. It names objects by path and components by type, so it
does not depend on the project.

| Option | |
|---|---|
| `-p PREFAB` | the prefab; replaces the `prefab` line of the script |
| `-o FILE` | where to write the plan |
| `--set NAME=VALUE` | replaces the value of an `expose` constant; may be repeated |
| `-O LEVEL` | how much to optimize, 0 to 3; see [Optimization](language.md#optimization) |
| `--check` | reports mistakes, writes nothing |
| `--stats` | how many calls every event makes |
| `--dump` | prints all calls, writes nothing |
| `--ult` | prints the script in the ultc language, writes nothing |
| `--types LANGUAGE` | writes files for completion into the folder given as the source |
| `--strict` | warnings are errors |
| `--require-prefab` | fails when no prefab is given |
| `--quiet` | prints only errors and warnings |
| `--json` | prints mistakes, plan, costs and names as JSON, for editors |
| `--stdin` | reads the text from the input; the file name still tells the language |
| `--info` | prints the words, functions and events of the language as JSON |

The exit code is 0 when the script compiled.

`pip install .` adds the commands `ultc` and `ultsim`.

## Simulator

`ultsim.py` runs a script or a plan without Unity:

```bash
python ultsim.py examples/turret_tracking.ult --steps 5 --trace
python ultsim.py door.ult --event button
```

From Python:

```python
import ultc
from ultc.sim import Sim

with open('door.ult') as f:
    sim = Sim(ultc.Compiler().compile(f.read()))
sim.begin()                             # awake, enable, start
sim.fire('button', '_Event')
sim.tick(50)                            # 50 frames
print(sim.value('open'), sim.objects['door'].rot, sim.output, sim.errors)
```

`sim.mock(target, method, result)` sets what a method of the game returns. The simulator has positions,
parents, active states, timers and the math of Unity. It has no physics: nothing falls or collides.

## Unity

**Tools > UltEvents > Compiler** compiles in the background. It shows the script with the number of calls each
line makes, the calls, and the cost of every event. A click on a mistake or a double click on a line opens your
editor there. The prefab, the values of `expose` constants, the optimization level and "Compile on save" are kept
in the `.meta` file of the script.

**Tools > UltEvents** also has:

- *Apply Plan...* for a plan made on the command line
- *Re-apply Last Plan* (Ctrl+Shift+U)
- *Validate Selected Bindings*, which checks every UltEvent of the selected object

From an editor script:

```csharp
var result = UltEventCompiler.ApplyPlan("door.json", throwOnError: true);
if (result.BrokenBindings.Count > 0)
    throw new Exception(string.Join("\n", result.BrokenBindings));
```

## When something is wrong

- **"the plan will need an object selected in Unity"**: no prefab is named. Use `-p` or a `prefab` line.
- **A call does not bind**: the component of `use` is not on that object, or the project has another
  version of the SDK than the list in `ultc/api.json.gz`. `tools/dump_api` makes that list anew from the
  assemblies of a project.
- **Python was not found**: write the path of `python.exe` under *Tools* in the window.
- **Nothing happens in the game**: look for exceptions in `Player.log`. An exception ends the event it
  happened in.

## Tests

```bash
python -m unittest discover -s tests
python tests/test_random.py 2000 1000
python tests/test_levels.py my_script.ult
python tests/real_languages.py
node tests/test_vscode.js
```

`test_random.py` makes random programs and compares what the compiled events do with an interpreter of the
source; the same programs are also written in the other four languages. `test_levels.py` runs a script at every
optimization level with the same random inputs, compares everything it does, and prints the calls of a frame at
each level. `real_languages.py` gives such
scripts to `python`, `node`, `cargo` and `dotnet` where they are installed, to see that they are valid.
