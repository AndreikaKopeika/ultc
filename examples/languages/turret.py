"""A turret that turns to its target, fires while the target is close, and reloads."""
from ult import *

base = use("", Rigidbody)
head = use("Head", Transform)
target = use("Target", Transform)
label = use("Label", TextMesh)
shot = use("Shot", AudioSource)
trigger = use("Zone", ZoneEvents)

RANGE = expose(12.0)
TURN_SPEED = 90.0
MAGAZINE = 5

ammo: int = MAGAZINE
cooldown = 0.0
armed = False


def fire():
    global ammo, cooldown
    ammo -= 1
    cooldown = 0.25
    shot.Play()
    base.AddForce(head.forward * -40, ForceMode.Impulse)


def state(distance: float) -> str:
    if not armed:
        return "off"
    if distance > RANGE:
        return "far"
    return "ready" if ammo > 0 else "reload"


@on(trigger, "zoneEnter")
def arm(body: MarrowEntity):
    global armed
    armed = True


@on(base, "fixed")
def tick():
    global cooldown, ammo
    to_target = target.position - head.position
    distance = to_target.magnitude
    cooldown = max(0, cooldown - Time.fixedDeltaTime)
    if armed and distance > 0.1:
        look = Quaternion.LookRotation(to_target)
        head.rotation = Quaternion.RotateTowards(head.rotation, look, TURN_SPEED * Time.fixedDeltaTime)
    if armed and distance <= RANGE and ammo > 0 and cooldown <= 0:
        fire()
    with when(ammo <= 0):
        with after(2):
            ammo = MAGAZINE
    label.text = f"{state(distance)} {ammo}/{MAGAZINE} {distance:.1f} m"
