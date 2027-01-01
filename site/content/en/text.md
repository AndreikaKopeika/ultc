# Text and screens

Put an `f` before the quotes, and you can write values in curly brackets:

```=

## How many digits

After a colon comes the format:

```=

| Format | What it does |
|---|---|
| `:F1` | One digit after the point |
| `:D3` | A whole number filled up with zeros to three digits |
| `:P0` | Percent |
| `:0.##` | Up to two digits, without needless zeros |
| `,5` | Five characters wide, spaces on the left |

These are .NET formats, [Microsoft has the full list](https://learn.microsoft.com/dotnet/standard/base-types/standard-numeric-format-strings). If you need a curly bracket itself, write it twice: `{{`.

## A choice inside a text

```=

## Color and size

TextMeshPro understands tags in the text:

```=

## A screen that does not slow the game

There is no need to update a text every frame. Ten times per second is plenty:

```=

## print

`print` writes to the log of the game. It is in `%USERPROFILE%\AppData\LocalLow\Stress Level Zero\BONELAB\Player.log`. This is the easiest way to learn whether a line was reached. In the [simulator](simulator) you see the text at once.
