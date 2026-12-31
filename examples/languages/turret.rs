//! A turret that turns to its target, fires while the target is close, and reloads.
use ult::*;

const TURN_SPEED: f32 = 90.0;
const MAGAZINE: i32 = 5;

#[derive(Script)]
struct Turret {
    #[object("")]
    base: Rigidbody,
    #[object("Head")]
    head: Transform,
    #[object("Target")]
    target: Transform,
    #[object("Label")]
    label: TextMesh,
    #[object("Shot")]
    shot: AudioSource,
    #[object("Zone")]
    trigger: ZoneEvents,

    #[expose(12.0)]
    range: f32,
    #[init(MAGAZINE)]
    ammo: i32,
    cooldown: f32,
    armed: bool,
}

impl Turret {
    fn fire(&mut self) {
        self.ammo -= 1;
        self.cooldown = 0.25;
        self.shot.Play();
        self.base.AddForce((self.head.forward * -40.0, ForceMode::Impulse));
    }

    fn state(&self, distance: f32) -> String {
        if !self.armed {
            return "off".to_string();
        }
        if distance > self.range {
            return "far".to_string();
        }
        if self.ammo > 0 { "ready".to_string() } else { "reload".to_string() }
    }

    #[on(trigger, zoneEnter)]
    fn arm(&mut self, _body: MarrowEntity) {
        self.armed = true;
    }

    #[on(base, fixed)]
    fn tick(&mut self) {
        let to_target = self.target.position - self.head.position;
        let distance = to_target.magnitude;
        self.cooldown = (self.cooldown - Time::fixedDeltaTime()).max(0.0);
        if self.armed && distance > 0.1 {
            let look = Quaternion::LookRotation(to_target);
            self.head.rotation =
                Quaternion::RotateTowards(self.head.rotation, look, TURN_SPEED * Time::fixedDeltaTime());
        }
        if self.armed && distance <= self.range && self.ammo > 0 && self.cooldown <= 0.0 {
            self.fire();
        }
        when(self.ammo <= 0, || {
            after(2.0, || self.ammo = MAGAZINE);
        });
        self.label.text = format!("{} {}/{} {:.1} m", self.state(distance), self.ammo, MAGAZINE, distance);
    }
}
