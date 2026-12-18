"""Bind texture roles and Unity-style parameter records to editable Blender materials."""
import hashlib
import json
from pathlib import Path

import bpy

from . import NAMES, ROLES, alpha_mode
from . import character as ba
from .graph import Graph, S, node, paint, set_default, wire
from .values import linear_color, needs_decode

GENERIC={
    'Threshold':'_ShadowThreshold','Shadow color':'_ShadowTint','Rim width':'_RimAreaMultiplier',
    'Rim strength':'_RimStrength','Rim level':'_RimAreaLeveler','Sensitivity':'_MaskGSensitivity',
    'Glow':'_GlowTint','Glow strength':'_GlowStrength','Back tint':'_TwoSideTint',
    'Multiply':'_CodeMultiplyColor','Add':'_CodeAddColor','Add rim':'_CodeAddRimColor',
    'Face light':'_ShadowLightDir','Spec offset':'_SpecDirMultiplier','Upper slope':'_SpecTopMultiplier',
    'Upper level':'_SpecTopLeveler','Lower extent':'_SpecBotArea','Lower slope':'_SpecBotMultiplier',
    'Spec strength':'_SpecStrength','Inline tint':'_InlineTint','Shadow strength':'_ShadowStrong',
    'Highlight threshold':'_LightValue','Highlight slope':'_LightStrong','Spec color':'_SpecColor',
    'Transparency':'_SeeThroughTransparency','Smoothness':'_SeeThroughSmoothness',
    'Minimum':'_SeeThroughMinValue','Mask R to G':'_MaskRtoG',
    'Glow key':'_GlowMaskColor0','Strictness':'_GlowStrictness0',
    **{label:key for label,key,_ in ba.FIELDS}
}

def read(f):
    return json.loads(Path(f).read_text(encoding='utf-8-sig'))

def sha(f):
    return hashlib.sha256(Path(f).read_bytes()).hexdigest()

def role(row):
    return ROLES[row['shader']]

def config(row):
    props=row['rawProperties']
    kind=role(row)
    tag=row['shader']
    def value(k):
        v=props[k]
        if needs_decode(kind,k):
            return linear_color(v)
        return v
    vals={label:value(key) for label,key in GENERIC.items() if key in props}
    tint='_Color' if kind=='Weapon' else ('_SimpleBaseColor' if tag=='C-Halo_Simple' else '_Tint')
    if tint in props:
        vals['Tint']=value(tint)
        vals['Tint opacity']=value(tint)[3]
    if kind in ('Halo','Weapon'):
        vals['Glow']=props.get('_GlowTint0',[0.,0.,0.])
        vals['Glow strength']=props.get('_GlowStrength0',0.) if '_GLOW_0' in row['keywords'] else 0.
    if kind=='Weapon':
        vals['Spec strength']=props.get('_SpecStrong',0.)
        f=props.get('_FakeLightDir',[.1,.65,0.])
        vals['Fake light']=[f[0],f[2],f[1]]
    if kind in ('Hair','Face'):vals['Red adjustment']=props.get('_Adjustive'+kind+'Shadow',0.)
    if kind in ('General','Body'):
        vals['Inline strength']=props.get('_InlineAmount',0.) if '-Inline' in tag else 0.
    if kind=='Body':
        for i in range(4):
            vals['Shadow color '+str(i)]=[props['_ShadowTint'+c+'4'][i] for c in 'RGB']
            for label,key,default in ba.FIELDS:
                vals[label+' '+str(i)]=props.get(key+'4',[default]*4)[i]
    return vals

def load_tex(info,base,cache):
    f=(Path(base)/info['file']).resolve()
    if not f.is_relative_to(Path(base).resolve()) or not f.is_file():raise ValueError('Invalid image path '+f.name)
    if info.get('pngHash') and sha(f)!=info['pngHash']:raise ValueError('Image digest mismatch '+f.name)
    if not info.get('bindingMatches',True) or not info.get('uvMatches',True):raise ValueError('Binding mismatch '+f.name)
    k=(str(f),info['imageSpace'],info.get('filter',1))
    if k not in cache:
        # All four channels are independent, including sRGB base maps with data under A=0.
        img=bpy.data.images.load(str(f),check_existing=False)
        img.alpha_mode='CHANNEL_PACKED'
        img.colorspace_settings.name=info['imageSpace']
        img.name='BA | '+f.stem
        if tuple(img.size)!=tuple(info.get('size',img.size)):raise ValueError('Image size changed')
        img.pack()
        img.filepath='//'+Path(info['file']).as_posix()
        for part in img.packed_files:part.filepath=img.filepath
        cache[k]=img
    return cache[k]

def tex_node(tree,key,image,uv,y,info):
    name=NAMES[key]
    tex=node(tree,'ShaderNodeTexImage',name+'  /  '+info['imageSpace'],272,image=image,interpolation='Closest' if info.get('filter',1)==0 else 'Linear',
             extension='REPEAT' if info.get('wrap',[1,1])[0]==0 else 'EXTEND')
    tex.name=key
    tex.location=(-540,y)
    paint(tex, (.15,.24,.34) if key=='_MainTex' else (.14,.30,.245))
    st=info.get('uvST',[1.,1.,0.,0.])
    if list(st)!=[1,1,0,0]:
        off=node(tree,'ShaderNodeVectorMath','UV transform',185,operation='MULTIPLY_ADD')
        off.location=(-800,y)
        wire(tree,uv,off.inputs[0])
        wire(tree,(st[0],st[1],1.),off.inputs[1]);wire(tree,(st[2],st[3],0.),off.inputs[2])
        uv=off.outputs[0]
    wire(tree,uv,tex.inputs['Vector'])
    return tex.outputs

def bind_material(row,images,name,uv_layer='',color_layer='Color',axes=None):
    prop=row.get('rawProperties',{})
    tag=row['shader']
    kind=role(row)
    mat=bpy.data.materials.new(name)
    if not mat.node_tree:mat.use_nodes=True
    mat['game_shader']=tag
    mat['game_version']='1.0'
    mat['depth_write']=bool(prop.get('_ZWrite',tag not in ('C-Simple-Transparent','C-General_Transparent')))
    mat['cull_mode']=int(prop.get('_Cull',2 if kind=='Weapon' else 0))
    mat['alpha_mode']=mode=alpha_mode(row)
    mat.use_backface_culling=prop.get('_Cull',2. if kind=='Weapon' else 0.)==2.
    if hasattr(mat,'use_backface_culling_shadow'):mat.use_backface_culling_shadow=mat.use_backface_culling
    if hasattr(mat,'cycles') and hasattr(mat.cycles,'emission_sampling'):mat.cycles.emission_sampling='NONE'
    if mode=='BLEND':
        mat.surface_render_method='BLENDED'
        mat.use_transparency_overlap=True
        mat.use_transparent_shadow=False
    else:mat.surface_render_method='DITHERED'
    tr=mat.node_tree
    tr.nodes.clear()
    g=node(tr,'ShaderNodeGroup',ba.GRAPH[kind].name,320,node_tree=ba.GRAPH[kind])
    g.name='Character shader'
    g.location=(-95,310)
    paint(g,(.105,.31,.255))
    settings=config(row)
    if axes:settings.update(axes)
    for k,v in settings.items():
        if k in g.inputs:set_default(g.inputs[k],v)
    sources={}
    if images:
        uv=node(tr,'ShaderNodeUVMap','Primary UV',192,uv_map=uv_layer)
        uv.name='Base UV'
        uv.location=(-1070,270)
        for slot in NAMES:
            if slot not in images:continue
            src=tex_node(tr,slot,images[slot],uv.outputs[0],310-350*len(sources),row['textures'][slot])
            sources[slot]=src
            target={'_MainTex':'Base_Color' if kind=='Weapon' else 'basecolor','_MaskTex':'mask','_SourceTex':'Mask','_HairSpecTex':'Spec'}[slot]
            if target not in g.inputs:raise ValueError('Unexpected sampler '+slot+' in '+kind)
            wire(tr,src['Color'],g.inputs[target])
            al={'_MainTex':'Base A','_MaskTex':'mask_alpha','_HairSpecTex':'specalpha'}.get(slot)
            if al is not None and al in g.inputs:wire(tr,src['Alpha'],g.inputs[al])
    if 'Vertex A' in g.inputs and color_layer:
        color=node(tr,'ShaderNodeVertexColor','Rim weight  /  vertex A',210,layer_name=color_layer)
        color.location=(-535,310-350*len(sources))
        wire(tr,color.outputs['Alpha'],g.inputs['Vertex A'])
    for k in ('basecolor','mask','mask_alpha','Spec','specalpha','Vertex A','Base A','Base_Color','Mask'):
        if k in g.inputs and not g.inputs[k].is_linked and images:g.inputs[k].hide=True
    color=g.outputs['Result']
    if mode=='OPAQUE':
        out=node(tr,'ShaderNodeEmission','Unlit output',185)
        wire(tr,color,out.inputs['Color'])
    else:
        out=node(tr,'ShaderNodeGroup','Alpha surface',210,node_tree=ba.GRAPH['Alpha surface'])
        wire(tr,color,out.inputs['Color'])
        if mode=='BLEND':wire(tr,g.outputs['Opacity'],out.inputs['Opacity'])
        else:
            cut=node(tr,'ShaderNodeMath','Discard below cutoff',175,operation='LESS_THAN')
            cut.location=(303,-195)
            wire(tr,sources['_MainTex']['Alpha'],cut.inputs[0])
            wire(tr,prop['_Cutoff'],cut.inputs[1])
            inv=node(tr,'ShaderNodeMath','Keep visible pixels',176,operation='SUBTRACT')
            inv.location=(523,-195)
            inv.inputs[0].default_value=1.
            wire(tr,cut.outputs[0],inv.inputs[1])
            wire(tr,inv.outputs[0],out.inputs['Opacity'])
    if mat['cull_mode']==1:
        side=node(tr,'ShaderNodeNewGeometry','Back faces only',177)
        side.location=(94,-375)
        gate=node(tr,'ShaderNodeMixShader','Cull front faces',185)
        gate.location=(655,310)
        trans=node(tr,'ShaderNodeBsdfTransparent','Skip front',186)
        trans.location=(370,-148)
        wire(tr,side.outputs['Backfacing'],gate.inputs[0])
        wire(tr,trans.outputs[0],gate.inputs[1])
        wire(tr,out.outputs[0],gate.inputs[2])
    out.name='Display'
    out.location=(364,310)
    result=node(tr,'ShaderNodeOutputMaterial','Surface',184)
    result.location=(930 if mat['cull_mode']==1 else 700,310)
    wire(tr,(gate if mat['cull_mode']==1 else out).outputs[0],result.inputs['Surface'])
    tr.nodes.active=g
    return mat

def interpolator():
    from .vertex import build
    return build(read(Path(__file__).with_name('stages.json')))

def cycles_culling(mat):
    """Mirror raster back-face culling for Cycles ray intersections."""
    if not mat.use_backface_culling:return
    tr=mat.node_tree
    output=next(n for n in tr.nodes if n.type=='OUTPUT_MATERIAL' and n.target=='ALL')
    output.target='EEVEE'
    output.label='EEVEE'
    output.is_active_output=True
    src=output.inputs[0].links[0].from_socket
    key='Front faces'
    if key not in ba.GRAPH:
        g=Graph(ba.PREFIX+key,description='Skip culled triangles when tracing camera rays in Cycles.')
        shader=g.inp('Shader',S)
        geom=g.new('ShaderNodeNewGeometry','Surface orientation')
        trn=g.new('ShaderNodeBsdfTransparent','Discard back faces')
        mix=g.new('ShaderNodeMixShader','Cull back faces')
        g.link(geom.outputs['Backfacing'],mix.inputs[0]);g.link(shader,mix.inputs[1]);g.link(trn.outputs[0],mix.inputs[2])
        g.out('Front',S,mix.outputs[0])
        ba.keep(g,key)
    n=node(tr,'ShaderNodeGroup','Cull back faces',204,node_tree=ba.GRAPH[key])
    n.name='Cycles culling'
    n.location=(output.location.x,output.location.y-(865 if mat.get('alpha_mode')=='CUTOUT' else 244))
    out=node(tr,'ShaderNodeOutputMaterial','Cycles',190)
    out.target='CYCLES'
    out.is_active_output=True
    out.location=(n.location.x+270,n.location.y)
    wire(tr,src,n.inputs[0]);wire(tr,n.outputs[0],out.inputs[0])
