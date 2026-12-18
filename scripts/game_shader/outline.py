"""Back-facing shell using a dedicated direction stream and the active camera projection."""
import bpy

from . import character as ba
from .graph import F, G, Graph, K, V, node, paint, set_default, white, wire

AXIS='ba_ol_axis'
WEIGHT='ba_ol_alpha'
BASE='ba_ol_color'
INK='ba_ol_tint'
def new(name,description):
    return Graph(ba.PREFIX+name,engine='GeometryNodeTree',description=description)
def read_attr(g,kind,name,label):
    n=g.new('GeometryNodeInputNamedAttribute',label,190,data_type=kind)
    g.link(name,n.inputs['Name'])
    return n.outputs['Attribute'],n.outputs['Exists']
def store(g,geo,name,value,kind='FLOAT_VECTOR',domain='CORNER',sel=True,label=''):
    n=g.new('GeometryNodeStoreNamedAttribute',label or name,205,data_type=kind,domain=domain)
    for k,v in [('Geometry',geo),('Selection',sel),('Name',name),('Value',value)]:g.link(v,n.inputs[k])
    return n.outputs[0]
def switch(g,cond,a,b,kind,label):
    n=g.new('GeometryNodeSwitch',label,174,input_type=kind)
    for i,v in enumerate([cond,a,b]):g.link(v,n.inputs[i])
    return n.outputs[0]
def rot(g,v,r,label):
    n=g.new('FunctionNodeRotateVector',label)
    g.link(v,n.inputs[0]);g.link(r,n.inputs[1])
    return n.outputs[0]
def camera_vectors(g):
    cam=g.new('GeometryNodeInputActiveCamera','Scene camera')
    info=g.new('GeometryNodeCameraInfo','Projection',203)
    rel=g.new('GeometryNodeObjectInfo','Camera in object space',205,transform_space='RELATIVE')
    g.link(cam.outputs[0],rel.inputs['Object']);g.link(cam.outputs[0],info.inputs['Camera'])
    proj=g.new('FunctionNodeSeparateMatrix','Camera matrix',194)
    g.link(info.outputs[0],proj.inputs[0])
    for i,s in enumerate(proj.outputs):
        if i not in (0,5):s.hide=True
    sx,sy=proj.outputs[0],proj.outputs[5]
    loc,rotation=rel.outputs['Location'],rel.outputs['Rotation']
    position=g.new('GeometryNodeInputPosition','Vertex position').outputs[0]
    camto=g.vs(loc,position,'Toward camera')
    back=rot(g,(0,0,1),rotation,'Camera Z axis')
    depth=g.dot(camto,back,'Depth on view axis')
    ortho=info.outputs['Is Orthographic']
    scale=g.sep(rel.outputs['Scale'],'Camera to object scale')[0]
    w=switch(g,ortho,depth,scale,'FLOAT','Perspective or ortho')
    return sx,sy,rotation,w,camto,ortho,back
def shift_group():
    g=new('Outline shift','Clip displacement from the dedicated OL tangent, vertex alpha and camera projection.')
    axis=g.inp('Axis',V,(0.,0.,1.),desc='OL direction, transformed into object coordinates.')
    alpha=g.inp('Alpha',F,1.,desc='Outline width at this vertex.')
    scale=g.inp('Width',F,1.,limits=(0,8),desc='1.0 means 0.001 of the full frame width at alpha 1.')
    use=g.inp('Project',K,True,desc='Align with active camera. Disable for an approximate all-angle preview.')
    sx,sy,r,w,t,ortho,z=camera_vectors(g)
    inv=g.new('FunctionNodeInvertRotation','View rotation')
    g.link(r,inv.inputs[0])
    view=rot(g,axis,inv.outputs[0],'Object to camera')
    d=g.vmul(view,g.xyz(sx,sy,0.),'Projection XY')
    den=g.math('INVERSE_SQRT',g.mx(g.dot(d,d),.00006103515625),label='Guarded inverse length')
    plane=rot(g,g.scale(d,den,'Unit direction in screen space'),r,'Return to object')
    # With square pixels, the Y aspect factor and projection ratio cancel on unprojection.
    amount=g.mul(g.mul(.002,scale),g.mul(alpha,g.div(w,sx)),'Width in object space')
    vector=switch(g,use,axis,plane,'VECTOR','Camera or local shell')
    g.out('Offset',V,g.scale(vector,amount))
    g.out('Toward camera',V,switch(g,ortho,g.unit(t),z,'VECTOR','Brow depth direction'))
    return ba.keep(g,'Outline shift')
def ink_material(name='Outline',tint=(.5,.5,.5),attributes=True):
    m=bpy.data.materials.new(ba.PREFIX+name)
    if not m.node_tree:m.use_nodes=True
    m.use_backface_culling=True
    m.surface_render_method='DITHERED'
    m['game_shader']='Outline'
    if hasattr(m.cycles,'emission_sampling'):m.cycles.emission_sampling='NONE'
    tr=m.node_tree
    tr.nodes.clear()
    shader=node(tr,'ShaderNodeGroup','Vertex tint and scene light',250,node_tree=ba.GRAPH['Outline'])
    shader.name='Outline'
    shader.location=(-180,150)
    paint(shader,(.10,.32,.26))
    set_default(shader.inputs['Tint'],tint)
    if attributes:
        for i,(key,sock,title) in enumerate([(BASE,'Base','Sampled base color'),(INK,'Tint','Material tint')]):
            n=node(tr,'ShaderNodeAttribute',title,211,attribute_name=key)
            n.location=(-526,150-i*280)
            wire(tr,n.outputs['Vector'],shader.inputs[sock])
    em=node(tr,'ShaderNodeEmission','Outline surface',180)
    em.location=(171,150)
    wire(tr,shader.outputs[0],em.inputs['Color'])
    out=node(tr,'ShaderNodeOutputMaterial','Surface',196)
    out.location=(456,150)
    wire(tr,em.outputs[0],out.inputs[0])
    tr.nodes.active=shader
    return m
def finalize(g,base,geo,offset,material,keep):
    move=g.new('GeometryNodeSetPosition','Offset shell vertices')
    g.link(geo,move.inputs[0]);g.link(offset,move.inputs['Offset'])
    flip=g.new('GeometryNodeFlipFaces','Reverse winding')
    g.link(move.outputs[0],flip.inputs[0])
    assign=g.new('GeometryNodeSetMaterial','Back-facing shell only')
    g.link(flip.outputs[0],assign.inputs['Geometry']);g.link(material,assign.inputs['Material'])
    join=g.new('GeometryNodeJoinGeometry','Shell and original')
    g.link(base,join.inputs[0]);g.link(assign.outputs[0],join.inputs[0])
    final=switch(g,keep,base,join.outputs[0],'GEOMETRY','Show the outline')
    g.out('Geometry',G,final)
    t=g.finish()
    t.is_modifier=True
    return t
def material_selection(g,mat,label):
    n=g.new('GeometryNodeMaterialSelection',label,216)
    g.link(mat,n.inputs[0])
    return n.outputs[0]
def filter_faces(g,geo,sel,label):
    sep=g.new('GeometryNodeSeparateGeometry',label,190,domain='FACE')
    g.link(geo,sep.inputs[0]);g.link(sel,sep.inputs[1])
    return sep.outputs[0]
def linearize():
    key='Decode sRGB'
    if key in ba.GRAPH:return ba.GRAPH[key]
    g=new(key,'IEC sRGB to linear light. Sample from 8-bit packed texture data.')
    rgb=g.inp('RGB',V,white)
    def f(x):
        c=g.div(g.add(x,.055),1.055,'High range')
        return g.mix(g.gt(x,.04045),g.div(x,12.92),g.math('POWER',c,2.4),'Decode')
    g.out('Linear',V,g.xyz(*[f(c)for c in g.sep(rgb,'Channels')]))
    return ba.keep(g,key)
def bilinear(extension):
    key='Outline texels - '+extension.title()
    if key in ba.GRAPH:return ba.GRAPH[key]
    g=new(key,'Decode the four source texels before filtering and interpolating vertex colors.')
    uv=g.inp('UV',V,(0,0,0))
    img=g.inp('Image','NodeSocketImage')
    img_info=g.new('GeometryNodeImageInfo','Texture size')
    g.link(img,img_info.inputs[0])
    size=g.xyz(img_info.outputs[0],img_info.outputs[1],1,'Dimensions')
    p=g.vs(g.vmul(uv,size),(.5,.5,0.),'Texel space')
    start=g.vm('FLOOR',p)
    frac=g.vm('FRACTION',p)
    quantized=g.vm('FLOOR',g.va(g.scale(frac,256.),(.5,.5,.5)),label='Eight-bit filter weights')
    x,y,_z=g.sep(g.scale(quantized,1./256.),'Filter weights')
    dec=linearize()
    taps=[]
    for j in range(2):
        for i in range(2):
            pos=g.vm('DIVIDE',g.va(start,(i+.5,j+.5,0.)),size)
            tex=g.new('GeometryNodeImageTexture',f'Pixel {i}, {j}',205,extension=extension,interpolation='Closest')
            g.link(img,tex.inputs[0]);g.link(pos,tex.inputs['Vector'])
            taps.append(g.group(dec,'Linear RGB',{'RGB':tex.outputs[0]}).outputs[0])
    a,b,c,d=taps
    g.out('Color',V,g.lerp(y,g.lerp(x,a,b),g.lerp(x,c,d),'Linear bilinear filter'))
    return ba.keep(g,key)



def projected_shell(obj, bindings, ink, width, warnings):
    """Build one non-destructive shell per object, with per-slot ink and UVs."""
    from . import wants_outline
    from .values import linear_color

    eligible = [b for b in bindings if wants_outline(b["row"]) and width]
    brows = [b for b in bindings if b["row"]["rawProperties"].get("_ZCorrection")]
    if not eligible and not brows:
        return []
    if "Outline shift" not in ba.GRAPH:
        shift_group()
    g = new("Lines - " + obj.name, "Per-material line color and projected brow offset.")
    surface = g.inp("Geometry", G)
    amount = g.inp("Width", F, width, limits=(0, 6))
    project = g.inp("Project", K, True)
    axis, valid = read_attr(g, "FLOAT_VECTOR", AXIS, "OL direction")
    normal = g.new("GeometryNodeInputNormal", "Point normal").outputs[0]
    axis = switch(g, valid, normal, axis, "VECTOR", "Direction source")
    weight, valid = read_attr(g, "FLOAT", WEIGHT, "OL weight")
    weight = switch(g, valid, 1., weight, "FLOAT", "Width source")
    shift = g.group(ba.GRAPH["Outline shift"], "Projection",
                    {"Axis": axis, "Alpha": weight, "Width": amount, "Project": project}).outputs
    for b in brows:
        near = g.new("GeometryNodeSetPosition", "Eyebrow depth bias", 194)
        g.link(surface, near.inputs[0])
        g.link(material_selection(g, b["material"], "Eyebrow"), near.inputs["Selection"])
        offset = g.scale(shift["Toward camera"], b["row"]["rawProperties"]["_ZCorrection"])
        g.link(switch(g, project, (0,0,0), offset, "VECTOR", "Align brows"), near.inputs["Offset"])
        surface = near.outputs[0]
    selected = None
    for b in eligible:
        row, material = b["row"], b["material"]
        prop = row["rawProperties"]
        if prop.get("_OutlineZCorrection"):
            warnings.append(f"{row['name']}: outline depth correction is not reproduced")
        label = row["name"]
        sel = material_selection(g, material, label)
        selected = sel if selected is None else g.mx(selected, sel, "Outlined faces")
        tint = prop["_OutlineTint"]
        if row["shader"].startswith("C-Weapon"):
            tint = linear_color(tint)
        info = row["textures"]["_MainTex"]
        uv, _ = read_attr(g, "FLOAT_VECTOR", b["uv"], label + " UV")
        u,v,x,y = info["uvST"]
        if [u,v,x,y] != [1,1,0,0]:
            uv=g.va(g.vmul(uv,(u,v,1.)),(x,y,0.))
        edge = "REPEAT" if info["wrap"][0]==0 else "EXTEND"
        image = b["base"]
        raw_srgb = info["imageSpace"] == "sRGB" and image.colorspace_settings.name == "Non-Color"
        if raw_srgb and info["filter"] == 1:
            color = g.group(bilinear(edge), label + " L0", {"UV":uv, "Image":image}).outputs[0]
        else:
            tap = g.new("GeometryNodeImageTexture", label, 205, extension=edge,
                        interpolation="Closest" if info["filter"] == 0 else "Linear")
            g.link(image, tap.inputs[0])
            g.link(uv, tap.inputs["Vector"])
            color = tap.outputs[0]
            if raw_srgb:
                color = g.group(linearize(), "Decode", {"RGB":color}).outputs[0]
        surface = store(g, surface, BASE, color, sel=sel, label=label+" base")
        surface = store(g, surface, INK, tint[:3], sel=sel, label=label+" tint")
    if eligible:
        shell = filter_faces(g, surface, selected, "Limit to outlined faces")
        group = finalize(g, surface, shell, shift["Offset"], ink, g.gt(amount,0,"Width > 0"))
    else:
        g.out("Geometry",G,surface)
        group=g.finish()
        group.is_modifier=True
    mod = obj.modifiers.new(ba.PREFIX+"Screen outline", "NODES")
    mod.node_group = group
    return [b["row"]["name"] for b in eligible]
