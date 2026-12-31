/// <reference path="ult.d.ts" />
// A turret that turns to its target, fires while the target is close, and reloads.

const base = use("", Rigidbody);
const head = use("Head", Transform);
const target = use("Target", Transform);
const label = use("Label", TextMesh);
const shot = use("Shot", AudioSource);
const trigger = use("Zone", ZoneEvents);

const RANGE = expose(12);
const TURN_SPEED = 90;
const MAGAZINE = 5;

/** @type {int} */
let ammo = MAGAZINE;
let cooldown = 0;
let armed = false;

function fire() {
  ammo--;
  cooldown = 0.25;
  shot.Play();
  base.AddForce(head.forward * -40, ForceMode.Impulse);
}

/**
 * @param {number} distance
 * @returns {string}
 */
function state(distance) {
  if (!armed) return "off";
  if (distance > RANGE) return "far";
  return ammo > 0 ? "ready" : "reload";
}

on(trigger, "zoneEnter", (body) => {
  armed = true;
});

on(base, "fixed", () => {
  const toTarget = target.position - head.position;
  const distance = toTarget.magnitude;
  cooldown = Math.max(0, cooldown - Time.fixedDeltaTime);
  if (armed && distance > 0.1) {
    const look = Quaternion.LookRotation(toTarget);
    head.rotation = Quaternion.RotateTowards(head.rotation, look, TURN_SPEED * Time.fixedDeltaTime);
  }
  if (armed && distance <= RANGE && ammo > 0 && cooldown <= 0) {
    fire();
  }
  when(ammo <= 0, () => {
    after(2, () => {
      ammo = MAGAZINE;
    });
  });
  label.text = `${state(distance)} ${ammo}/${MAGAZINE} ${distance.toFixed(1)} m`;
});
