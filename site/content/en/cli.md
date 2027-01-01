# Command line

ultc also works without Unity. It needs only Python, no packages.

```=

This writes `door.json` next to the script. It is the plan that **Tools > UltEvents > Apply Plan...** writes into the prefab.

## What you need most

```=

Only look for mistakes, write nothing.

```=

Show how many calls each event makes.

```=

Show what a Python, JavaScript, C# or Rust script looks like in the ultc language.

## All options

| Option | What it does |
|---|---|
| `-p`, `--prefab` | The prefab. Replaces the `prefab` line of the script. |
| `-o`, `--out` | Where to write the plan |
| `--set FORCE=7` | Changes the value of an `expose`. May be repeated. |
| `-O 0` … `-O 3` | The [optimization level](speed#levels), normally 2 |
| `--check` | Looks for mistakes, writes nothing |
| `--stats` | The price of each event |
| `--dump` | Prints all calls |
| `--ult` | Prints the translation into the ultc language |
| `--types python` | Writes completion files for an editor. Also `javascript`, `csharp`, `rust`. |
| `--strict` | Warnings count as errors |
| `--require-prefab` | An error if no prefab is named |
| `--quiet` | Prints only errors and warnings |
| `--json` | Mistakes, plan and prices as JSON, for editors |
| `--stdin` | Reads the text from the input and the language from the file name |
| `--info` | Words, functions and events of the language as JSON |

The exit code 0 means that the script compiled. This is handy in your own build scripts.

## Short commands

To write `ultc` instead of `python ultc.py`, install it from the folder of the repository:

```=

You get the commands `ultc` and `ultsim`.

## From Python

```=

The languages are called `ult`, `python`, `javascript`, `csharp` and `rust`.
