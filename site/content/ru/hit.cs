// Ударь ящик, и лампа переключится.
using Ult;
using UnityEngine;

public class Crate : UltScript
{
    [Use("Lamp")] GameObject lamp;
    [Expose] float force = 2f;

    int hits;

    void OnCollisionEnter(Collision collision)
    {
        if (collision.relativeVelocity.magnitude > force)
        {
            hits++;
            lamp.SetActive(!lamp.activeSelf);
            Debug.Log($"hit {hits}");
        }
    }
}
