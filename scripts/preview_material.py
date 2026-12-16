"""Camera-relative material response for a readable, colored figure study."""

from fnmatch import fnmatchcase
import re
from typing import NamedTuple

from mathutils import Vector
from face_shading import NORMAL, VISIBILITY


class Finish(NamedTuple):
    fill: float
    key: float
    gloss: float
    exponent: float
    occlusion: float


FINISHES = {
    "hair": Finish(0.11, 0.46, 0.075, 17, 0.88),
    "cloth": Finish(0.12, 0.49, 0.039, 16, 0.90),
    "skin": Finish(0.185, 0.75, 0.048, 18, 0.76),
    "face": Finish(0.20, 0.74, 0.060, 32, 0.88),
    "detail": Finish(0.57, 0.37, 0.0, 1, 0.32),
    "accent": Finish(0.23, 0.55, 0.045, 23, 0.75),
    "matte": Finish(0.16, 0.70, 0.033, 16, 0.82),
}
FINISHES["expression"] = FINISHES["face"]
FINISHES["body"] = FINISHES["matte"]


def parse_roles(rules):
    pairs = []
    for rule in rules:
        pattern, sep, role = rule.rpartition("=")
        if not sep or not pattern or role not in FINISHES:
            raise ValueError(f"Use PATTERN=ROLE with a role from {', '.join(FINISHES)}")
        pairs.append((pattern, role))
    return pairs


def choose_role(name, rules):
    for pattern, role in reversed(rules):
        if fnmatchcase(name, pattern):
            return role
    tokens = re.sub(r"([a-z])([A-Z])", r"\1 \2", name).lower()
    words = set(re.findall("[a-z]+", tokens))
    if words.intersection({"eyemouth", "mouth"}):
        return "expression"
    kinds = (
        ("detail", "eye eyes eyelash eyelashes eyebrow eyebrows brow brows iris pupil lip lips lash lashes"),
        ("hair", "hair bangs ponytail fringe braid braids"),
        ("face", "face head"),
        ("skin", "skin hand hands leg legs arm arms"),
        ("cloth", "cloth clothing dress skirt pants jacket coat shirt hoodie fabric suit gloves"),
        ("accent", "halo trim metal buckle boot boots shoes jewelry"),
        ("body", "body"),
    )
    return next((role for role, tags in kinds if words.intersection(tags.split())), "matte")


def apply_figure_finish(mat, emit, role, span, shared=False, maps=None):
    """Modify an isolated preview material only after the unlit pass is complete."""
    profile = FINISHES[role]
    shared = shared and role in ("face", "expression")
    nodes, links = mat.node_tree.nodes, mat.node_tree.links

    def plug(value, socket):
        if isinstance(value, (int, float, tuple)):
            socket.default_value = value
        else:
            links.new(value, socket)

    def math_op(operation, *values, clamp=False):
        node = nodes.new("ShaderNodeMath")
        node.operation = operation
        node.use_clamp = clamp
        for value, socket in zip(values, node.inputs):
            plug(value, socket)
        return node.outputs[0]

    def vector_op(operation, a, b):
        node = nodes.new("ShaderNodeVectorMath")
        node.operation = operation
        plug(a, node.inputs[0])
        plug(b, node.inputs[1])
        return node.outputs["Value" if operation == "DOT_PRODUCT" else "Vector"]

    def scale(color, value):
        node = nodes.new("ShaderNodeVectorMath")
        node.operation = "SCALE"
        plug(color, node.inputs[0])
        plug(value, node.inputs["Scale"])
        return node.outputs["Vector"]

    def facing(direction):
        dot = vector_op("DOT_PRODUCT", normal, tuple(Vector(direction).normalized()))
        return math_op("MAXIMUM", dot, 0.0, clamp=True)

    def visibility(radius, samples):
        ao = nodes.new("ShaderNodeAmbientOcclusion")
        ao.samples = samples
        ao.inputs["Distance"].default_value = span * radius
        return ao.outputs["AO"]

    def channel_from(image, channel):
        node = nodes.new("ShaderNodeTexImage")
        node.image = image
        if channel == "A":
            return node.outputs["Alpha"]
        separate = nodes.new("ShaderNodeSeparateColor")
        links.new(node.outputs["Color"], separate.inputs["Color"])
        return separate.outputs["Green"]

    color_input = emit.inputs["Color"]
    base = (color_input.links[0].from_socket if color_input.is_linked
            else tuple(color_input.default_value[:3]))
    edge = highlight = None
    if role == "hair" and maps:
        if "hair_mask" in maps:
            edge = channel_from(maps["hair_mask"], "G")
        if "hair_spec" in maps:
            highlight = channel_from(maps["hair_spec"], "A")
    geo = nodes.new("ShaderNodeNewGeometry")
    transform = nodes.new("ShaderNodeVectorTransform")
    transform.vector_type = "NORMAL"
    transform.convert_from = "WORLD"
    transform.convert_to = "CAMERA"
    if shared:
        face_normal = nodes.new("ShaderNodeAttribute")
        face_normal.attribute_name = NORMAL
        links.new(face_normal.outputs["Vector"], transform.inputs[0])
    elif role == "hair":
        bevel = nodes.new("ShaderNodeBevel")
        bevel.samples = 8
        bevel.inputs["Radius"].default_value = span * 0.004
        hair_normal = bevel.outputs[0]
        if edge is not None:
            relief = nodes.new("ShaderNodeBump")
            relief.invert = True
            relief.inputs["Strength"].default_value = 0.34
            relief.inputs["Distance"].default_value = span * 0.003
            links.new(hair_normal, relief.inputs["Normal"])
            links.new(edge, relief.inputs["Height"])
            hair_normal = relief.outputs[0]
        links.new(hair_normal, transform.inputs[0])
    else:
        links.new(geo.outputs["Normal"], transform.inputs[0])
    normal = transform.outputs[0]

    # Keep shapes readable as the camera moves between orthographic views.
    key = facing((-0.16, 0.56, -0.81))
    center = facing((0, 0, -1))
    wrap = math_op("MULTIPLY_ADD", key, 0.62, math_op("MULTIPLY", center, 0.38))
    skin = trim = None
    if role == "body" and maps and "body_mask" in maps:
        # Packed alpha classes on a verified shared skin, cloth, and trim atlas.
        packed = channel_from(maps["body_mask"], "A")
        skin = math_op("MULTIPLY_ADD", packed, -5.0, 2.0, clamp=True)
        trim = math_op("COMPARE", packed, 0.6, 0.07)

    def parameter(name):
        if skin is None:
            return getattr(profile, name)
        cloth = getattr(FINISHES["cloth"], name)
        delta_skin = getattr(FINISHES["skin"], name) - cloth
        delta_trim = getattr(FINISHES["accent"], name) - cloth
        value = math_op("MULTIPLY_ADD", skin, delta_skin, cloth)
        return math_op("MULTIPLY_ADD", trim, delta_trim, value)

    if role in ("hair", "matte", "cloth", "body"):
        power = math_op("MULTIPLY_ADD", skin, -0.48, 1.55) if skin is not None else 1.4
        wrap = math_op("POWER", wrap, power)
    diffuse = math_op("MULTIPLY_ADD", wrap, parameter("key"), parameter("fill"))
    if edge is not None:
        continuity = math_op("MULTIPLY_ADD", edge, -0.53, 1.08, clamp=True)
        diffuse = math_op("MULTIPLY", diffuse, continuity)
    result = scale(base, diffuse)
    if profile.gloss:
        half_vector = facing((-0.14, 0.17, -0.975))
        shine = math_op("POWER", half_vector, parameter("exponent"))
        spec = math_op("MULTIPLY", shine, parameter("gloss"))
        if edge is not None:
            spec = math_op("MULTIPLY", spec, math_op("MULTIPLY_ADD", edge, -0.88, 1.0))
        if highlight is not None:
            mask = math_op("MULTIPLY", highlight, 2.5, clamp=True)
            lobe = math_op("MULTIPLY_ADD", wrap, 0.030, 0.004)
            spec = math_op("MULTIPLY_ADD", mask, lobe, math_op("MULTIPLY", spec, 0.8))
        result = vector_op("ADD", result, scale((0.95, 0.97, 1.0), spec))

    # Evaluate actual nearby mesh occlusion at two scales, independent of units.
    if shared:
        shade = nodes.new("ShaderNodeAttribute")
        shade.attribute_name = VISIBILITY
        blend = shade.outputs["Fac"]
    else:
        contact = visibility(0.008, 6)
        broad = visibility(0.055, 8)
        blend = math_op("MULTIPLY_ADD", contact, 0.33, math_op("MULTIPLY", broad, 0.67))
    blend = math_op("POWER", blend, 1.75 if role == "hair" else 1.25)
    ao = math_op("MULTIPLY_ADD", math_op("SUBTRACT", blend, 1.0), parameter("occlusion"), 1.0)
    links.new(scale(result, ao), color_input)
    for link in list(emit.inputs["Strength"].links):
        links.remove(link)
    emit.inputs["Strength"].default_value = 1.0
