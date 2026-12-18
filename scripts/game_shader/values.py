"""Transfer functions for source colors and numeric shader fields."""

def linear(x):
    if x<=.04045:return x/12.92
    if x<1:return ((x+.055)/1.055)**2.4
    return x**2.2

def linear_color(x):
    return [linear(s) for s in x[:3]]+list(x[3:])


def needs_decode(kind,key):
    return (key == "_GlowMaskColor0" or
           (kind == "Weapon" and key in ("_ShadowTint","_SpecColor","_Color","_OutlineTint")) or
           (kind == "General" and key == "_ShadowTint"))
