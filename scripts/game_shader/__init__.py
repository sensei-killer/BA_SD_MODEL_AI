"""Public shader identifiers shared by the exporter, validator and Blender."""

ROLES={
    'C-General_Layer4':'Body','C-General_Layer4-Inline':'Body',
    'C-General_Single':'General','C-General_Single-Inline':'General',
    'C-General_Single-NoOutlineNoShadowcast':'General','C-General_Transparent':'General',
    'C-Hair':'Hair','C-Hair-Transparent':'Hair','C-Face':'Face',
    'C-Eyebrow':'Brow','C-Eyebrow-OneColor':'Brow',
    'C-Simple':'Simple','C-Simple-Transparent':'Simple','C-Transparent-ST':'ST',
    'C-Weapon':'Weapon','C-Weapon-NoOutline':'Weapon','C-Halo_UnlitTextured':'Halo','C-Halo_Simple':'Halo'
}
NAMES={'_MainTex':'Base color','_MaskTex':'Mask','_SourceTex':'Weapon channels','_HairSpecTex':'Hair direction'}

LIGHTS = ("formation", "cafe", "cool", "day")
SOLID = {"C-Eyebrow-OneColor", "C-Halo_Simple"}
TRANSPARENT = {"C-Simple-Transparent", "C-Transparent-ST", "C-General_Transparent", "C-Hair-Transparent"}
EXPRESSION = "C-EyesMouth"
AUXILIARY = {
    "Body": ("_MaskTex",),
    "General": ("_MaskTex",),
    "Face": ("_MaskTex",),
    "Hair": ("_MaskTex", "_HairSpecTex"),
    "ST": ("_MaskTex",),
    "Weapon": ("_SourceTex",),
}


def slots_for(shader):
    if shader in SOLID:
        return ()
    return ("_MainTex", *AUXILIARY.get(ROLES[shader], ()))


def alpha_mode(row):
    if "_CHAR_CUTOUT_MODE" in row.get("keywords", []):
        return "CUTOUT"
    p = row.get("rawProperties", {})
    if row["shader"] in TRANSPARENT or (p.get("_SrcBlend"), p.get("_DstBlend")) == (5, 10):
        return "BLEND"
    return "OPAQUE"


def wants_outline(row):
    return ("_OutlineTint" in row["rawProperties"] and
            row["shader"] not in ("C-Weapon-NoOutline", "C-General_Single-NoOutlineNoShadowcast"))
