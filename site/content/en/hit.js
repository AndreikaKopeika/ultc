// Hit the crate and the lamp switches.
const crate = use("", Rigidbody);
const lamp = use("Lamp");

const FORCE = expose(2);

/** @type {int} */
let hits = 0;

on(crate, "collisionEnter", (collision) => {
  if (collision.relativeVelocity.magnitude > FORCE) {
    hits++;
    lamp.SetActive(!lamp.activeSelf);
    console.log(`hit ${hits}`);
  }
});
