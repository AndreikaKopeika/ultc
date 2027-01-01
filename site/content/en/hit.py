# Hit the crate and the lamp switches.
from ult import *

crate = use("", Rigidbody)
lamp = use("Lamp")

FORCE = expose(2.0)

hits: int = 0


@on(crate, "collisionEnter")
def hit(collision: Collision):
    global hits
    if collision.relativeVelocity.magnitude > FORCE:
        hits += 1
        lamp.SetActive(not lamp.activeSelf)
        print(f"hit {hits}")
