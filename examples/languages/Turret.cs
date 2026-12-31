using SLZ.Marrow.Interaction;
using SLZ.Marrow.Zones;
using Ult;
using UnityEngine;

// A turret that turns to its target, fires while the target is close, and reloads.
public class Turret : UltScript
{
    [Use("")] Rigidbody body;
    [Use("Head")] Transform head;
    [Use("Target")] Transform target;
    [Use("Label")] TextMesh label;
    [Use("Shot")] AudioSource shot;
    [Use("Zone")] ZoneEvents trigger;

    [Expose] float Range = 12f;
    const float TurnSpeed = 90f;
    const int Magazine = 5;

    int ammo = Magazine;
    float cooldown;
    bool armed;

    void Fire()
    {
        ammo--;
        cooldown = 0.25f;
        shot.Play();
        body.AddForce(head.forward * -40, ForceMode.Impulse);
    }

    string State(float distance)
    {
        if (!armed) return "off";
        if (distance > Range) return "far";
        return ammo > 0 ? "ready" : "reload";
    }

    [On(nameof(trigger), "zoneEnter")]
    void Arm(MarrowEntity entity)
    {
        armed = true;
    }

    void FixedUpdate()
    {
        Vector3 toTarget = target.position - head.position;
        float distance = toTarget.magnitude;
        cooldown = Mathf.Max(0, cooldown - Time.fixedDeltaTime);
        if (armed && distance > 0.1f)
        {
            var look = Quaternion.LookRotation(toTarget);
            head.rotation = Quaternion.RotateTowards(head.rotation, look, TurnSpeed * Time.fixedDeltaTime);
        }
        if (armed && distance <= Range && ammo > 0 && cooldown <= 0)
            Fire();
        When(ammo <= 0, () =>
        {
            After(2, () => { ammo = Magazine; });
        });
        label.text = $"{State(distance)} {ammo}/{Magazine} {distance:F1} m";
    }
}
