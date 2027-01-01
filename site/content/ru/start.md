# Быстрый старт

Сделаем ящик, который включает и выключает лампу, когда по нему ударили. На это уйдёт один префаб и четыре строки кода.

## Что понадобится

- Проект Unity с Marrow SDK, в котором вы собираете моды.
- Python 3.11 или новее с [python.org](https://www.python.org/downloads/). При установке отметьте «Add python.exe to PATH».

## 1. Установите ultc

1. Скачайте [архив с GitHub](https://github.com/AndreikaKopeika/ultc/archive/refs/heads/main.zip) и распакуйте.
2. Скопируйте `ultc.py` и папку `ultc` в `Assets/Editor/ultc/` вашего проекта.
3. Скопируйте три файла из `unity/Editor/` в `Assets/Editor/`.

Должно получиться так:

```text
Assets/
  Editor/
    UltEventCompiler.cs
    UltcBuild.cs
    UltcWindow.cs
    ultc/
      ultc.py
      ultc/
```

Когда Unity скомпилирует файлы, в меню появится **Tools > UltEvents > Compiler**.

## 2. Подготовьте префаб

Возьмите любой свой предмет с `Rigidbody` на корне. Добавьте внутрь дочерний объект с именем `Lamp` и повесьте на него `Light`.

```prefab
Crate  Rigidbody, MeshCollider и остальное, что было
  Lamp  Light
```

## 3. Напишите скрипт

Откройте **Tools > UltEvents > Compiler**, нажмите **New** и сохраните файл `crate.ult` в папке `Assets`. Окно предложит заготовку. Замените её этим текстом: откройте файл кнопкой **Edit** и вставьте.

```ult
use crate "" Rigidbody
use lamp "Lamp"

event crate collisionEnter:
    lamp.SetActive(!lamp.activeSelf)
```

Что здесь написано:

- `use crate "" Rigidbody` даёт имя `crate` компоненту `Rigidbody`. Пустые кавычки означают корень префаба.
- `use lamp "Lamp"` даёт имя `lamp` дочернему объекту `Lamp`.
- `event crate collisionEnter:` значит «когда ящик с чем-то столкнулся».
- `!lamp.activeSelf` это «наоборот тому, что сейчас»: включённую лампу выключит, выключенную включит.

Строка внутри события начинается с четырёх пробелов. По отступу ultc понимает, что относится к событию.

## 4. Соберите

В том же окне выберите свой префаб в поле **Prefab** и нажмите **Compile and apply**.

Если в скрипте есть ошибка, под кнопками появится строка с её местом. Щёлкните по ней, и файл откроется там, где нужно.

После сборки на корне префаба появится компонент `CollisionEvents3D`, а в нём готовый список вызовов. Соберите паллет как обычно и уроните ящик в игре.

## 5. Доработайте

Сейчас лампа реагирует даже на лёгкое касание. Пусть считает только сильные удары, а после пятого перегорает:

```ult
use crate "" Rigidbody
use lamp "Lamp"

expose FORCE = 2
var hits: int = 0

event crate collisionEnter:
    if param0.relativeVelocity.magnitude > FORCE:
        hits += 1
        lamp.SetActive(!lamp.activeSelf && hits < 5)
```

- `expose FORCE = 2` это настройка. Она появится в окне компилятора, и её можно менять, не трогая скрипт.
- `var hits: int = 0` запоминает число ударов между событиями.
- `param0` это то, что событие передало с собой. Здесь это сведения о столкновении, из них берётся скорость удара.

Включите в окне **Compile on save**, и префаб будет обновляться при каждом сохранении скрипта.

## Что дальше

- [Как это работает](how): почему скрипт превращается в вызовы и что из этого следует.
- [Объекты](objects) и [События](events): всё, на что можно реагировать.
- [Примеры](examples): дверь, лифт, таймер, турель. Их можно скопировать целиком.
- Больше нравится [Python](python), [JavaScript](javascript), [C#](csharp) или [Rust](rust)? Пишите на них, шаги те же самые.
