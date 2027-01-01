# Командная строка

ultc работает и без Unity. Нужен только Python, ставить пакеты не надо.

```powershell
python ultc.py door.ult -p Assets/Door.prefab
```

Рядом со скриптом появится `door.json`. Это план, который записывается в префаб через **Tools > UltEvents > Apply Plan...**

## Самое нужное

```powershell
python ultc.py door.ult --check
```

Только найти ошибки, ничего не записывая.

```powershell
python ultc.py door.ult --stats
```

Показать, сколько вызовов делает каждое событие.

```powershell
python ultc.py door.py --ult
```

Показать, как скрипт на Python, JavaScript, C# или Rust выглядит на языке ultc.

## Все параметры

| Параметр | Что делает |
|---|---|
| `-p`, `--prefab` | Префаб. Важнее строки `prefab` в скрипте. |
| `-o`, `--out` | Куда записать план |
| `--set FORCE=7` | Меняет значение `expose`. Можно повторять. |
| `-O 0` … `-O 3` | [Уровень оптимизации](speed#уровни), обычно 2 |
| `--check` | Ищет ошибки, ничего не пишет |
| `--stats` | Цена каждого события |
| `--dump` | Печатает все вызовы |
| `--ult` | Печатает перевод на язык ultc |
| `--types python` | Пишет файлы подсказок для редактора. Ещё бывает `javascript`, `csharp`, `rust`. |
| `--strict` | Предупреждения считаются ошибками |
| `--require-prefab` | Ошибка, если префаб не назван |
| `--quiet` | Печатает только ошибки и предупреждения |
| `--json` | Ошибки, план и цены в JSON, для редакторов |
| `--stdin` | Читает текст со входа, а по имени файла узнаёт язык |
| `--info` | Слова, функции и события языка в JSON |

Код возврата 0 значит, что скрипт собрался. Это удобно для своих сборочных скриптов.

## Короткие команды

Чтобы писать `ultc` вместо `python ultc.py`, установите его из папки с репозиторием:

```powershell
pip install .
```

Появятся команды `ultc` и `ultsim`.

## Из Python

```text
import ultc

compiler = ultc.Compiler()
try:
    plan = compiler.compile(text, language="ult")
except ultc.UltError:
    for error in compiler.errors:
        print(error)
```

Языки называются `ult`, `python`, `javascript`, `csharp` и `rust`.
