"""Explicit level-zero bilinear sampling for the single-mip texture data."""
import bpy

from . import character as ba
from .graph import C, F, Graph, V, node, paint, wire


def decode_group():
    if 'Linear sRGB' in ba.GRAPH:return ba.GRAPH['Linear sRGB']
    g=Graph(ba.PREFIX+'Linear sRGB',description='Read unassociated 8-bit sRGB once as raw data and decode each texel before interpolation.')
    rgb=g.inp('Encoded',C,(1.,1.,1.))
    def channel(v):
        low=g.div(v,12.92,'Toe')
        high=g.math('POWER',g.div(g.add(v,.055),1.055),2.4,label='Power curve')
        return g.mix(g.gt(v,.04045),low,high,'Linear channel')
    g.out('Linear',V,g.xyz(*[channel(v) for v in g.sep(rgb,'sRGB bytes')]))
    return ba.keep(g,'Linear sRGB')

def source(image,edge):
    key='BA Image | '+image.name.removeprefix('BA | ')
    tree=bpy.data.node_groups.get(key)
    if tree and tree.nodes.get('Image') and tree.nodes['Image'].image==image and tree.nodes['Image'].extension==edge:return tree
    g=Graph(key,description='Shared texture source. Change the image here once for all four samples.')
    uv=g.inp('UV',V,(0,0,0))
    decode=image.get('source_space',image.colorspace_settings.name)=='sRGB'
    if decode and image.is_float:raise ValueError('The byte sampler expects an 8-bit atlas')
    if decode:
        image['source_space']='sRGB'
        image.colorspace_settings.name='Non-Color'
    tex=g.new('ShaderNodeTexImage','sRGB bytes  /  Non-Color' if decode else 'Data  /  Non-Color',295,image=image,interpolation='Closest',extension=edge)
    tex.name='Image'
    g.link(uv,tex.inputs[0])
    color=g.group(decode_group(),'Decode sRGB once',{'Encoded':tex.outputs[0]}).outputs[0] if decode else tex.outputs[0]
    g.out('Color',C,color)
    g.out('Alpha',F,tex.outputs[1])
    t=g.finish()
    t.nodes.active=tex
    return t

def sampler(image,edge='EXTEND'):
    key='BA Sampler | '+image.name.removeprefix('BA | ')
    src=source(image,edge)
    tree=bpy.data.node_groups.get(key)
    if tree is not None and all(x.node_tree==src for x in tree.nodes if x.type=='GROUP'):
        return tree
    g=Graph(key,description='Four closest lookups of one image. Bilinear interpolation independent of screen derivatives.')
    w,h=image.size
    uv=g.inp('Vector',V,(0,0,0),desc='Texture coordinates in UV space.')
    size=g.xyz(w,h,1.,'Image size')
    paint(size.node,(.22,.34,.15))
    d=g.vs(g.vmul(uv,size),(.5,.5,0.),'Pixel-center coordinates')
    fract=g.vm('FRACTION',d,label='Subpixel offset')
    rounded=g.vm('FLOOR',g.va(g.scale(fract,256.),(.5,.5,.5)) ,label='Eight-bit filter weights')
    x,y,_z=g.sep(g.scale(rounded,1./256.),'Horizontal and vertical weights')
    start=g.vm('FLOOR',d,label='Lower pixel')
    corners=[]
    for j in range(2):
        for i in range(2):
            coord=g.vm('DIVIDE',g.va(start,(i+.5,j+.5,0.)),size,label=f'Center {i}, {j}')
            tex=g.group(src,f'Texel {i}, {j}',{'UV':coord})
            tex.width=207
            corners.append(tex.outputs)
    for name,t in [('Color',C),('Alpha',F)]:
        a,b,c,d=[s[name] for s in corners]
        mix=g.lerp if t==C else g.mix
        g.out(name,t,mix(y,mix(x,a,b,'Bottom row'),mix(x,c,d,'Top row'),'Bilinear '+name))
    tr=g.finish()
    tr['image']=image.name
    tr['width']=w
    tr['height']=h
    return tr

def apply(material,roles=('_MainTex',)):
    tree=material.node_tree
    for role in roles:
        old=tree.nodes.get(role)
        if not old or old.type!='TEX_IMAGE' or not old.image or old.interpolation=='Closest':continue
        s=old.inputs['Vector']
        encoded=old.image.get('source_space',old.image.colorspace_settings.name)=='sRGB'
        title=old.label.split('  /  ')[0]+('  /  sRGB decode' if encoded else '  /  linear data')
        new=node(tree,'ShaderNodeGroup',title+'  /  L0',312,node_tree=sampler(old.image,old.extension))
        new.location=old.location
        paint(new,old.color)
        if s.is_linked:wire(tree,s.links[0].from_socket,new.inputs['Vector'])
        for k in ('Color','Alpha'):
            for l in list(old.outputs[k].links):wire(tree,new.outputs[k],l.to_socket)
        tree.nodes.remove(old)
        new.name=role
