# Rust

Скрипт описывает структуру с объектами и данными, а события это её методы. ultc переводит текст в UltEvents, в игру Rust не попадает.

```rust
use ult::*;

#[derive(Script)]
struct LampButton {
    #[object("Button")]
    button: UltEventHolder,
    #[object("Lamp")]
    lamp: Light,
    clicks: i32,
}

impl LampButton {
    #[on(button, holder)]
    fn press(&mut self) {
        self.clicks += 1;
        self.lamp.enabled = !self.lamp.enabled;
        println!("click {}", self.clicks);
    }
}
```

Файл должен заканчиваться на `.rs`. Остальное как в [быстром старте](start).

## Что как пишется

| ultc | Rust |
|---|---|
| `use lamp "Lamp" Light` | Поле `#[object("Lamp")] lamp: Light` |
| `expose FORCE = 2` | Поле `#[expose(2.0)] force: f32` |
| `var ammo: int = 5` | Поле `#[init(5)] ammo: i32` |
| `var last: GameObject` | Поле `#[init(None)] last: Option<GameObject>` |
| `event body fixed:` | `#[on(body, fixed)]` над методом |
| `param0` | Параметр этого метода |
| `when x > 5:` | `when(x > 5.0, \|\| { … });` |
| `else:` после `when` | `.otherwise(\|\| { … })` |
| `after 2:` | `after(2.0, \|\| { … });` |
| `repeat i 3:` | `for i in 0..3` |
| `dt`, `fdt`, `now` | `Time::deltaTime()`, `Time::fixedDeltaTime()`, `Time::time()` |

## Два правила

- Если у метода игры несколько вариантов, аргументы передают одной скобкой: `AddForce((force, mode))`. В Rust нет перегрузок, поэтому так.
- Статические свойства вызывают как функции: `Time::deltaTime()`, `Vector3::up()`.

## Пример побольше

```rust
use ult::*;

#[derive(Script)]
struct Alarm {
    #[object("")]
    body: Rigidbody,
    #[object("Label")]
    label: TextMesh,
    #[object("Siren")]
    siren: AudioSource,
    #[expose(20.0)]
    limit: f32,
}

impl Alarm {
    fn kmh(&self, speed: f32) -> f32 {
        speed * 3.6
    }

    #[on(body, fixed)]
    fn tick(&mut self) {
        let speed = self.body.velocity.magnitude;
        self.label.text = format!("{:.0} km/h", self.kmh(speed));
        when(speed > self.limit, || {
            self.siren.Play();
            after(3.0, || self.siren.Stop());
        });
    }

    #[on(body, collisionEnter)]
    fn crash(&mut self, hit: Collision) {
        let force = hit.relativeVelocity.magnitude.sqrt();
        for i in 0..3 {
            self.body.AddForce((Vector3::up() * force * i as f32, ForceMode::Impulse));
        }
    }
}
```

## Что ещё работает

`while`, `loop`, `match`, `if` и блоки как значения, `(0..10).rev()`, `.step_by(2)`, `const`, `format!`.

## Чего нет

`if let`, трейтов, обобщений, `Vec`, модулей. ultc укажет на строку, которую не понял.

## Подсказки в редакторе

```powershell
python ultc.py Scripts --types rust
```

Команда создаст `Cargo.toml` и папку `ult-types`. С ними работает rust-analyzer, а `cargo check --examples` проверит скрипты настоящим компилятором Rust.
