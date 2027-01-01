// Hit the crate and the lamp switches.
use ult::*;

#[derive(Script)]
struct Crate {
    #[object("")]
    body: Rigidbody,
    #[object("Lamp")]
    lamp: GameObject,
    #[expose(2.0)]
    force: f32,
    hits: i32,
}

impl Crate {
    #[on(body, collisionEnter)]
    fn hit(&mut self, collision: Collision) {
        if collision.relativeVelocity.magnitude > self.force {
            self.hits += 1;
            self.lamp.SetActive(!self.lamp.activeSelf);
            println!("hit {}", self.hits);
        }
    }
}
