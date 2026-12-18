"""Small node graph helpers. All evaluated results are standard Blender nodes."""
from collections import defaultdict
from statistics import mean

import bpy

F='NodeSocketFloat'
V='NodeSocketVector'
C='NodeSocketColor'
S='NodeSocketShader'
K='NodeSocketBool'
G='NodeSocketGeometry'
white=(1.,1.,1.)
black=(0.,0.,0.)

def set_default(socket,value):
    if value is None:return
    t=getattr(socket,'bl_idname',None) or socket.socket_type
    if t==C:
        if isinstance(value,(int,float)): value=(value,)*3
        value=(*value[:3],value[3] if len(value)>3 else 1.)
    elif t.startswith(V):
        if isinstance(value,(int,float)): value=(value,)*3
        value=value[:3]
    elif t==K:value=bool(value)
    socket.default_value=value

def node(tree,t,label='',width=165,**kw):
    n=tree.nodes.new(t)
    if label:n.label=label
    n.width=width
    for k,v in kw.items():setattr(n,k,v)
    n.select=False
    return n

def wire(tree,v,s):
    if isinstance(v,bpy.types.NodeSocket):tree.links.new(v,s)
    else:set_default(s,v)

def paint(n,rgb):
    n.use_custom_color=True
    n.color=rgb
    return n

def layout(tree):
    # Longest path to the output. Keep sources near their first consumer.
    outgoing=defaultdict(list)
    ids={n:i for i,n in enumerate(tree.nodes)}
    for l in tree.links:outgoing[l.from_node].append(l.to_node)
    pos={}
    def rank(n):
        if n not in pos:
            pos[n]=max((rank(d)+1 for d in outgoing.get(n,())),default=0)
        return pos[n]
    groups=defaultdict(list)
    for n in tree.nodes:
        n.select=False
        if n.type in {'GROUP_INPUT','GROUP'}:
            for s in n.outputs:
                if not s.is_linked and s.enabled:s.hide=True
        if n.type in {'GROUP_OUTPUT','GROUP_INPUT'}:n.width=202
        if n.type in {'MATH','VECT_MATH','SEPXYZ','COMBXYZ'}:n.width=168
        groups[rank(n)].append(n)
    def height(n):
        if n.hide:return 60
        sockets=[s for s in (*n.inputs,*n.outputs) if not s.hide and s.enabled and s.type!='CUSTOM']
        count=len(sockets)
        if n.type in {'VALUE','RGB'}:return 115 if n.type=='VALUE' else 295
        return 115+count*25+sum(68 for s in sockets if not s.is_output and s.type in {'VECTOR','ROTATION'} and not s.is_linked)+(
            95 if n.type in {'ATTRIBUTE','VECT_TRANSFORM','TEX_IMAGE','STORE_NAMED_ATTRIBUTE','INPUT_NAMED_ATTRIBUTE'} else 0)
    right=0
    center={}
    for r,layer in sorted(groups.items()):
        def target(n):return mean(center[d] for d in outgoing[n]) if outgoing.get(n) else 0
        layer.sort(key=lambda n:(-target(n),ids[n]))
        w=max(n.width for n in layer)
        right-=w
        cursor=sum(height(n) for n in layer)/2
        for n in layer:
            n.location=(right,cursor)
            center[n]=cursor-height(n)/2
            cursor-=height(n)
        right-=103
    offset=-right*.5
    for n in tree.nodes:n.location.x+=offset
    tree.nodes.active=None

class Graph:
    def __init__(self,name,engine='ShaderNodeTree',description=''):
        self.name=name
        self.t=bpy.data.node_groups.new(name,engine)
        self.t.use_fake_user=False
        self.t.description=description
        self.t['version']='1.0'
        self.t['graph']=name
        self.panels={}
        self.sources={}
        self.inputs={}
        self.sink=self.new('NodeGroupOutput','Outputs')
        self.sink.is_active_output=True
    def new(self,t,label='',width=166,**kw):return node(self.t,t,label,width,**kw)
    def link(self,v,s):
        wire(self.t,v,s)
        return s
    def inp(self,name,typ=F,default=None,panel=None,desc='',limits=None,section=None,closed=True):
        if name in self.inputs:return self.inputs[name]
        if panel and panel not in self.panels:
            self.panels[panel]=self.t.interface.new_panel(name=panel,default_closed=closed)
        opt={'parent':self.panels[panel]} if panel else {}
        s=self.t.interface.new_socket(name=name,in_out='INPUT',socket_type=typ,**opt)
        if limits:
            s.min_value,s.max_value=limits
            if typ==F and limits==(0,1):s.subtype='FACTOR'
        if desc:s.description=desc
        set_default(s,default)
        field=section or panel or 'Inputs'
        if field not in self.sources:self.sources[field]=self.new('NodeGroupInput',field)
        self.inputs[name]=self.sources[field].outputs[name]
        return self.inputs[name]
    def out(self,name,typ,v,desc=''):
        s=self.t.interface.new_socket(name=name,in_out='OUTPUT',socket_type=typ)
        if desc:s.description=desc
        self.link(v,self.sink.inputs[name])
    def finish(self):
        layout(self.t)
        return self.t
    def group(self,tree,label='',inputs=None):
        n=self.new('ShaderNodeGroup' if self.t.bl_idname=='ShaderNodeTree' else 'GeometryNodeGroup',label,222,node_tree=tree)
        for k,v in (inputs or {}).items():self.link(v,n.inputs[k])
        return n
    def val(self,x,label):
        n=self.new('ShaderNodeValue',label,188)
        n.name=label
        n.outputs[0].default_value=x
        return n.outputs[0]
    def color(self,x,label):
        n=self.new('ShaderNodeRGB',label,190)
        n.name=label
        set_default(n.outputs[0],x)
        return n.outputs[0]
    def math(self,op,*args,label='',sat=False):
        m=self.new('ShaderNodeMath',label,operation=op,use_clamp=sat)
        for i,v in enumerate(args):self.link(v,m.inputs[i])
        return m.outputs[0]
    def vm(self,op,*args,label=''):
        m=self.new('ShaderNodeVectorMath',label,operation=op)
        for i,v in enumerate(args):self.link(v,m.inputs[3 if op=='SCALE' and i==1 else i])
        return m.outputs[1 if op in ('DOT_PRODUCT','LENGTH','DISTANCE') else 0]
    def add(self,x,y,label=''):return self.math('ADD',x,y,label=label)
    def mul(self,x,y,label=''):return self.math('MULTIPLY',x,y,label=label)
    def sub(self,x,y,label=''):return self.math('SUBTRACT',x,y,label=label)
    def mx(self,x,y,label=''):return self.math('MAXIMUM',x,y,label=label)
    def mn(self,x,y,label=''):return self.math('MINIMUM',x,y,label=label)
    def mad(self,x,y,z,label='',sat=False):return self.math('MULTIPLY_ADD',x,y,z,label=label,sat=sat)
    def inv(self,x):return self.sub(1.,x)
    def square(self,x):return self.mul(x,x)
    def sat(self,x,label='Clamp to 0-1'):return self.math('ADD',x,0,label=label,sat=True)
    def div(self,a,b,label=''):return self.math('DIVIDE',a,b,label=label)
    def gt(self,a,b,label=''):return self.math('GREATER_THAN',a,b,label=label)
    def lt(self,a,b,label=''):return self.math('LESS_THAN',a,b,label=label)
    def scale(self,v,x,label=''):return self.vm('SCALE',v,x,label=label)
    def dot(self,v,b,label=''):return self.vm('DOT_PRODUCT',v,b,label=label)
    def unit(self,v,label=''):return self.vm('NORMALIZE',v,label=label)
    def va(self,a,b,label=''):return self.vm('ADD',a,b,label=label)
    def vs(self,a,b,label=''):return self.vm('SUBTRACT',a,b,label=label)
    def vmul(self,a,b,label=''):return self.vm('MULTIPLY',a,b,label=label)
    def mix(self,t,a,b,label='',vector=False):
        n=self.new('ShaderNodeMix',label,data_type='VECTOR' if vector else 'FLOAT',clamp_factor=False)
        self.link(t,n.inputs[0])
        j=4 if vector else 2
        self.link(a,n.inputs[j])
        self.link(b,n.inputs[j+1])
        return n.outputs[1 if vector else 0]
    def lerp(self,t,a,b,label=''):return self.mix(t,a,b,label,True)
    def sep(self,v,label=''):
        n=self.new('ShaderNodeSeparateXYZ',label)
        self.link(v,n.inputs[0])
        return tuple(n.outputs)
    def xyz(self,x,y,z,label=''):
        n=self.new('ShaderNodeCombineXYZ',label)
        if label:n.name=label
        for s,v in zip(n.inputs,[x,y,z]):self.link(v,s)
        return n.outputs[0]
    def transform(self,v,mode='VECTOR',src='OBJECT',dst='WORLD',label=''):
        n=self.new('ShaderNodeVectorTransform',label or f'{src.title()} to {dst.title()}',
                   vector_type=mode,convert_from=src,convert_to=dst)
        self.link(v,n.inputs['Vector'])
        return n.outputs['Vector']
