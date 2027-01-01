# VS Code

The extension underlines mistakes while you type, colors `.ult` files and completes names.

## Installation

1. Copy the folder `editors/vscode` of the repository to `%USERPROFILE%\.vscode\extensions\ultc`.
2. Restart VS Code.

From the folder of ultc, the same in one command:

```=

## What it can do

- In `.ult` files: mistakes, colors, completion of functions, events and your objects, snippets for `event`, `func`, `when`, `repeat`.
- In `.py`, `.js`, `.cs`, `.rs`: mistakes found by ultc, in files that are written for it. Ordinary files in these languages are left alone.

To complete classes of the game in these four languages, press `Ctrl+Shift+P` and choose **ultc: Write type files next to this script**.

## If ultc was not found

The extension looks for `ultc.py` next to itself, in the open folder and in the folders above the script. If it is somewhere else, set the path:

| Setting | What to write |
|---|---|
| `ultc.path` | The path of `ultc.py` |
| `ultc.python` | The path of `python.exe`, if the command `python` does not work |
