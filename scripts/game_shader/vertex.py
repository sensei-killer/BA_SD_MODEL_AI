"""Optional native vertex interpolants. Keep free-view navigation independent of the camera."""
from . import character as ba
from .graph import G, Graph, V, black, white


def new(name,desc):
    return Graph(ba.PREFIX+name,engine='GeometryNodeTree',description=desc)
def put(g,src,name,value,label,domain='CORNER'):
    n=g.new('GeometryNodeStoreNamedAttribute',label,205,data_type='FLOAT_VECTOR',domain=domain)
    for k,v in [('Geometry',src),('Name',name),('Value',value)]:g.link(v,n.inputs[k])
    return n.outputs[0]
def transformed(g,m,v,point,label):
    n=g.new('FunctionNodeTransformPoint' if point else 'FunctionNodeTransformDirection',label,182)
    g.link(v,n.inputs[0]);g.link(m,n.inputs[1])
    return n.outputs[0]
def probe():
    g=new('Vertex probe','Evaluate the clamped probe at each mesh corner before rasterization.')
    n=g.inp('Normal',V,(0.,0.,1.))
    c0=g.inp('Constant',V,white)
    c1=g.inp('Up',V,black)
    c2=g.inp('Depth',V,black)
    c3=g.inp('Difference',V,black)
    x,y,z=g.sep(n)
    a=g.va(c0,g.scale(c1,z))
    b=g.va(g.scale(c2,g.square(y)),g.scale(c3,g.sub(g.square(x),g.square(z))))
    rgb=g.vm('MAXIMUM',g.va(a,b),black,label='Clamp low')
    g.out('Radiance',V,g.scale(rgb,g.div(.3,g.mx(.3,g.dot(rgb,white))),'Limit RGB sum'))
    return ba.keep(g,'Vertex probe')

def build(stages):
    pr=probe()
    g=new('Vertex stage','Preserve the normal, view, half vector and clamped ambient before interpolation. Apply after the armature.')
    src=g.inp('Geometry',G)
    object_id=g.new('GeometryNodeSelfObject','Current mesh')
    local=g.new('GeometryNodeObjectInfo','Object transform',196,transform_space='ORIGINAL')
    g.link(object_id.outputs[0],local.inputs[0])
    matrix=local.outputs['Transform']
    inv=g.new('FunctionNodeInvertMatrix','World to object')
    g.link(matrix,inv.inputs[0])
    tr=g.new('FunctionNodeTransposeMatrix','Normal transform')
    g.link(inv.outputs[0],tr.inputs[0])
    n=g.new('GeometryNodeInputNormal','Split normals').outputs['Normal']
    world_n=g.unit(transformed(g,tr.outputs[0],n,False,'Corner to world'),'Unit corner normal')
    geo=put(g,src,ba.NORM_ATTR,world_n,'Save corner normal')
    cam=g.new('GeometryNodeInputActiveCamera','Render camera')
    camera=g.new('GeometryNodeObjectInfo','World camera',195,transform_space='ORIGINAL')
    g.link(cam.outputs[0],camera.inputs['Object'])
    position=g.new('GeometryNodeInputPosition','Current position').outputs[0]
    world_pos=transformed(g,matrix,position,True,'World position')
    perspective=g.unit(g.vs(camera.outputs['Location'],world_pos),'Vertex view')
    projection=g.new('GeometryNodeCameraInfo','Projection')
    g.link(cam.outputs[0],projection.inputs['Camera'])
    ortho=g.new('FunctionNodeRotateVector','Parallel view rays')
    g.link((0.,0.,1.),ortho.inputs[0])
    g.link(camera.outputs['Rotation'],ortho.inputs[1])
    view=g.lerp(projection.outputs['Is Orthographic'],perspective,ortho.outputs[0],'Camera ray')
    light=stages[ba.STAGES[0]]['direction']
    half=g.unit(g.va(view,light),'Vertex half vector')
    geo=put(g,geo,'ba_view',view,'Interpolated view','POINT')
    geo=put(g,geo,'ba_half',half,'Interpolated half vector','POINT')
    # The weapon supplies two scalar dot products before perspective interpolation.
    key=g.unit(g.va(view,ba.WEAPON_LIGHT),'Weapon fake light')
    dots=g.xyz(g.dot(world_n,view,'Weapon view'),g.dot(world_n,key,'Weapon light'),1.,'Weapon terms')
    geo=put(g,geo,'ba_weapon_dots',dots,'Save weapon angles')
    for idx,name in enumerate(ba.STAGES):
        p=stages[name]['probe']
        ambient=g.group(pr,name,{'Normal':world_n,'Constant':p['constant'],'Up':p['up'],'Depth':p['depth'],'Difference':p['difference']})
        geo=put(g,geo,'ba_probe_'+str(idx),ambient.outputs[0],name)
    g.out('Geometry',G,geo)
    t=ba.keep(g,'Vertex stage')
    t.is_modifier=True
    return t
