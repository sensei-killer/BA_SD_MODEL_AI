"""Construct desktop character shading with native, editable Blender nodes."""
from .graph import C, F, Graph, S, V, black, paint, white

PREFIX='BA Game | '
STAGES=('Formation','Cafe','Battle - Cool','Battle - Day')
GRAPH={}
NORM_ATTR='ba_vertex_normal'
WEAPON_LIGHT=(.1,0.,.65)

def new(name,description=''):
    return Graph(PREFIX+name,description=description)

def group(g,key,ins=None,label=None):
    return g.group(GRAPH[key],label if label else key,ins).outputs

def keep(g,key):
    t=g.finish()
    GRAPH[key]=t
    return t

def environment(stages):
    # All four measured SH fields have the same sparse basis after the Y/Z conversion.
    def coeffs(z):
        p=z['probe']
        return {'Light':z['light'],'Main':z['main'],'Shade':z['shade'],'Intensity':z['intensity'],
                'Threshold Shift':z['thresholdShift'],'SH Constant':p['constant'],
                'SH Up':p['up'],'SH Depth':p['depth'],
                'SH Difference':p['difference']}
    modes=[coeffs(stages[k]) for k in STAGES]
    g=new('Light profiles',description='Formation, cafe, cool battle and daylight battle. Blender Z is up.')
    p=g.inp('Preset',F,0,desc='0 Formation, 1 Cafe, 2 Battle - Cool, 3 Battle - Day',limits=(0,3))
    keys=[g.gt(p,x) for x in (.5,1.5,2.5)]
    for name in modes[0]:
        value=modes[0][name]
        vector=isinstance(value,list)
        for k,t in enumerate(keys):value=g.mix(t,value,modes[k+1][name],STAGES[k+1],vector=vector)
        g.out(name,V if vector else F,value)
    keep(g,'Profiles')
    g=new('Lighting',description='Shared directional light and ambient profile. Edit Preset here for all materials.')
    preset=g.val(0,'Preset')
    preset.node.label='Preset   0 / 1 / 2 / 3'
    paint(preset.node,(.045,.35,.28))
    c=group(g,'Profiles',{'Preset':preset},'Captured lighting')
    light=g.xyz(*stages['Formation']['direction'],label='Light direction')
    paint(light.node,(.43,.25,.08))
    g.out('Light Vector',V,g.unit(light,'World direction'))
    g.out('Preset',F,preset)
    g.out('Light Tone',V,c['Light'])
    g.out('Main light',V,c['Main'])
    g.out('Shadow Tone',V,c['Shade'])
    g.out('Intensity',F,c['Intensity'])
    g.out('Threshold Shift',F,c['Threshold Shift'])
    for k in ('Constant','Up','Depth','Difference'):g.out('SH '+k,V,c['SH '+k])
    keep(g,'Lighting')
    g=new('Ambient',description='Second-order probe. Limit total incident RGB to 0.3.')
    n=g.inp('Normal',V)
    x,y,z=g.sep(n,'Blender world normal')
    sh=group(g,'Lighting')
    sh0=g.va(sh['SH Constant'],g.scale(sh['SH Up'],z))
    sh2=g.va(g.scale(sh['SH Depth'],g.square(y)),g.scale(sh['SH Difference'],g.sub(g.square(x),g.square(z))))
    radiance=g.vm('MAXIMUM',g.va(sh0,sh2),black,label='Positive energy')
    scale=g.div(.3,g.mx(.3,g.dot(radiance,white,'R + G + B')),'Limit energy')
    pixel=g.scale(radiance,scale,'Fallback per pixel')
    probes=[g.new('ShaderNodeAttribute',name,attribute_name='ba_probe_'+str(i)).outputs['Vector'] for i,name in enumerate(STAGES)]
    stored=probes[0]
    for i,c in enumerate(probes[1:]):
        stored=g.lerp(g.gt(sh['Preset'],.5+i),stored,c,STAGES[i+1])
    valid=g.gt(g.dot(stored,stored),1e-8,'Vertex probe supplied')
    g.out('Ambient',V,g.lerp(valid,pixel,stored,'Ambient interpolation'))
    keep(g,'Ambient')
    g=new('Surface vectors',description='Unnormalized corner interpolation when available. Uses shading normals otherwise.')
    geom=g.new('ShaderNodeNewGeometry','Surface and viewing ray')
    attr=g.new('ShaderNodeAttribute','Optional corner normals',attribute_name=NORM_ATTR)
    sign=g.mad(geom.outputs['Backfacing'],-2.,1.,'Front +1 / Back -1')
    stored=attr.outputs['Vector']
    obj_n=stored
    has=g.gt(g.dot(stored,stored),.000001,'Stored normal present')
    unflipped=g.scale(geom.outputs['Normal'],sign)
    n=g.lerp(has,unflipped,obj_n,'Original orientation')
    n_dir=g.scale(n,sign,'Face the camera')
    ray=geom.outputs['Incoming']
    vtx=g.new('ShaderNodeAttribute','Vertex view',attribute_name='ba_view').outputs['Vector']
    delta=g.vs(g.unit(vtx),ray)
    matched=g.lt(g.dot(delta,delta),.000004,'Match render camera')
    view=g.lerp(matched,ray,vtx,'Camera or free orbit')
    half=g.new('ShaderNodeAttribute','Vertex half vector',attribute_name='ba_half').outputs['Vector']
    key=group(g,'Lighting')['Light Vector']
    ld=g.vs(key,stages['Formation']['direction'])
    fit=g.mul(matched,g.lt(g.dot(ld,ld),.0000001),'Match measured light')
    g.out('Half',V,g.lerp(fit,g.unit(g.va(view,key)),half,'Half-vector interpolation'))
    g.out('Normal',V,n_dir)
    g.out('Unflipped',V,n)
    g.out('View',V,view)
    g.out('Back',F,geom.outputs['Backfacing'])
    g.out('Camera match',F,matched)
    keep(g,'Surface')
    g=new('Renderer axes',description='Convert a direction from the skinned renderer basis to Blender object and world space.')
    p=g.inp('Direction',V,(0,1,0))
    x=g.inp('Axis X',V,(0,0,-1))
    y=g.inp('Axis Y',V,(0,-1,0))
    z=g.inp('Axis Z',V,(1,0,0))
    a,b,c=g.sep(p,'Renderer coordinates')
    loc=g.va(g.va(g.scale(x,a),g.scale(y,b)),g.scale(z,c),'Bind-space direction')
    g.out('World',V,g.unit(g.transform(loc,label='Object to world'),'Normalized direction'))
    keep(g,'Axes')

def shadow_groups():
    g=new('Shadow test','Signed mask bias, view term, threshold and transition.')
    nl=g.inp('N dot L',F)
    nv=g.inp('N dot V',F)
    base=g.inp('Mask channel',F,.5)
    adjustment=g.inp('Red adjustment',F,0.)
    sensitivity=g.inp('Sensitivity',F,1.)
    threshold=g.inp('Threshold',F,.5)
    ramp=g.inp('Transition',F,10.)
    shift=g.inp('Stage shift',F,0.)
    bias=g.add(g.mad(base,-2.,1.,'1 - 2G'),adjustment,'Local adjustment')
    offset=g.mul(bias,sensitivity,'Mask offset')
    margin=g.sub(g.add(g.mad(nv,.77,nl,'Key + 0.77 view'),offset),g.add(threshold,shift),'Lit margin')
    g.out('Shadow',F,g.math('MULTIPLY',g.mul(-1.,ramp),margin,label='Dark weight',sat=True))
    g.out('Margin',F,margin)
    g.out('Shift',F,offset)
    keep(g,'Shadow')
    g=new('Rim light',description='Vertex alpha gates the edge response. The light-facing side receives more energy.')
    nv=g.inp('N dot V',F)
    nl=g.inp('N dot L',F)
    width=g.inp('Width',F,3.)
    level=g.inp('Level',F,2.)
    strength=g.inp('Strength',F,1.)
    alpha=g.inp('Vertex alpha',F,1.)
    edge=g.sat(g.sub(g.mul(g.inv(nv),width),level),'Edge response')
    rim=g.mul(edge,g.mul(alpha,strength))
    gain=g.mix(g.mad(4,nl,.25,sat=True),.3,.7,'Directional gain')
    g.out('Rim',F,rim)
    g.out('Gain',F,gain)
    keep(g,'Rim')
    g=new('View light',description='Direct and grazing view lobes used on general materials.')
    n=g.inp('Normal',V)
    view=g.inp('View',V)
    light=g.inp('Light',V)
    bias=g.inp('Shift',F,0)
    off=g.inp('Offset',F)
    pow1=g.inp('Power',F,1.)
    v1=g.inp('Strength',F)
    pow2=g.inp('Grazing power',F,1.)
    v2=g.inp('Grazing strength',F)
    sharp=g.inp('Sharpness',F)
    axis=g.unit(g.va(view,g.scale(light,off)),'Shifted axis')
    def response(axis,pw,mag,k,mid,lab):
        term=g.math('POWER',g.sat(axis),pw,label=lab)
        smooth=g.math('ADD',term,bias,sat=True)
        sharp_v=g.mad(k,smooth,mid,'Hard response',sat=True)
        return g.mul(g.mix(sharp,smooth,sharp_v),mag)
    g.out('Direct',F,response(g.dot(n,axis),pow1,v1,10.,-5.,'Facing lobe'))
    g.out('Grazing',F,response(g.inv(g.dot(n,view)),pow2,v2,4000.,0.,'Grazing lobe'))
    keep(g,'View')

def spec_group():
    g=new('Hair direction highlight','Decode the signed direction, use asymmetric lobes and an alpha-dependent threshold.')
    tex=g.inp('Spec',C,(.5,.5,.5))
    alpha=g.inp('Spec alpha',F,0)
    half=g.inp('Half vector',V)
    margin=g.inp('Margin',F)
    direction=g.inp('Offset',V)
    top=g.inp('Upper slope',F,8)
    level=g.inp('Upper level',F,7)
    area=g.inp('Lower extent',F,.25)
    bottom=g.inp('Lower slope',F,16.)
    strength=g.inp('Strength',F,1.)
    p=g.vs(g.scale(tex,2.),white,'Signed RGB')
    w=group(g,'Axes',dict({'Direction':p},**{'Axis '+c:g.inp('Axis '+c,V,v) for c,v in zip('XYZ',[(0,0,-1),(0,-1,0),(1,0,0)])}),'Hair basis')['World']
    q=g.add(g.dot(p,direction,'Local offset'),g.dot(w,half,'World response'),'Signed alignment')
    upper=g.sub(g.mul(g.inv(q),top),level,'Upper lobe')
    lower=g.mul(g.square(g.mx(g.add(q,area),0)),bottom,'Lower lobe')
    peak=g.mix(g.lt(q,0),upper,lower,'Select by sign')
    lobe=g.mul(g.mx(g.sub(peak,g.inv(alpha),'Threshold 1 - A'),0),strength,'Peak strength')
    gate=g.mad(margin,5.,-.5,'Light gate',sat=True)
    g.out('Highlight',F,g.mul(lobe,gate))
    g.out('Peak',F,peak)
    keep(g,'Hair spec')

def blend_groups():
    g=new('See-through','Opacity for the ST family. The mask channel is linear.')
    a=g.inp('Base opacity',F,1.)
    b=g.inp('Blue',F,1.)
    cutoff=g.inp('Transparency',F,0.)
    width=g.inp('Smoothness',F,1.)
    lo=g.inp('Minimum',F,0.)
    u=g.math('SUBTRACT',b,cutoff,sat=True)
    limit=g.math('ADD',g.div(u,g.mx(width,1e-8)),lo,label='Opacity scale',sat=True)
    g.out('Opacity',F,g.mul(a,limit))
    keep(g,'See-through')
    g=new('Alpha surface',description='Straight opacity. Use Blended on thin layers and Dithered for cutouts.')
    c=g.inp('Color',C,white)
    alpha=g.inp('Opacity',F,1.,limits=(0,1))
    tr=g.new('ShaderNodeBsdfTransparent','Clear')
    em=g.new('ShaderNodeEmission','Surface color')
    g.link(c,em.inputs['Color'])
    mix=g.new('ShaderNodeMixShader','Straight opacity')
    g.link(alpha,mix.inputs[0])
    g.link(tr.outputs[0],mix.inputs[1])
    g.link(em.outputs[0],mix.inputs[2])
    g.out('Shader',S,mix.outputs[0])
    keep(g,'Alpha surface')
    g=new('Color adjustment',description='Per-material multiplier, additive tint and view-dependent additive rim.')
    rgb=g.inp('Color',V)
    nv=g.inp('N dot V',F)
    mul=g.inp('Multiply',C,white)
    add=g.inp('Add',C,black)
    rim=g.inp('Rim',C,black)
    v=g.va(g.vmul(rgb,mul),add)
    g.out('Color',V,g.va(v,g.scale(rim,g.square(g.inv(nv)))))
    keep(g,'Adjust')

# Material parameter tables use the same order as the original four-component vectors.
FIELDS=[
    ('Threshold','_ShadowThreshold',.5),('Rim width','_RimAreaMultiplier',3.),
    ('Rim strength','_RimStrength',1.),('Base gain','_BaseBrightness',0.),
    ('Offset','_ViewOffset',0.),('Power','_ViewPower',1.),('Strength','_ViewStrength',0.),
    ('Grazing power','_InvViewPower',1.),('Grazing strength','_InvViewStrength',0.),
    ('Sharpness','_ViewLightEdge',0.)
]
AXES={'Axis X':(0,0,-1),'Axis Y':(0,-1,0),'Axis Z':(1,0,0)}
def palettes():
    g=new('Layer weights','Strict quarter boundaries match the captured Layer4 shader.')
    a=g.inp('Mask A',F,0.)
    bounds=(.25,.5,.75)
    weights=[]
    for j in range(4):
        if j==0:w=g.lt(a,.25,'Layer 0')
        elif j==3:w=g.gt(a,.75,'Layer 3')
        else:w=g.mul(g.gt(a,bounds[j-1]),g.lt(a,bounds[j]),'Layer '+str(j))
        weights.append(w)
        g.out('Weight '+str(j),F,w)
    keep(g,'Weights')
    g=new('Four layers',description='Select every parameter with the same four weights.')
    a=g.inp('Mask A',F,.2)
    w=group(g,'Weights',{'Mask A':a},'Open intervals')
    weights=[w['Weight '+str(i)] for i in range(4)]
    fields=['Shadow color']+[k for k,_,_ in FIELDS]
    selectors={k:[] for k in fields}
    for j in range(4):
        panel=f'Layer {j}'
        selectors['Shadow color'].append(g.inp(f'Shadow color {j}',C,(.5,.5,.5),panel))
        for k,key,v in FIELDS:selectors[k].append(g.inp(k+' '+str(j),F,v,panel))
    for k,arr in selectors.items():
        vec=k=='Shadow color'
        op=g.scale if vec else g.mul
        join=g.va if vec else g.add
        terms=[op(a,w) for a,w in zip(arr,weights)]
        value=join(join(*terms[:2]),join(*terms[2:]),k)
        g.out(k,V if vec else F,value)
    g.out('Layer ID',F,g.add(weights[1],g.mad(2.,weights[2],g.mul(3.,weights[3]))))
    keep(g,'Layer4')

def palette_inputs(g):
    a=g.inp('mask_alpha',F,.2,desc='Mask A. Selects the parameter set, independent of surface opacity.',limits=(0,1))
    params={'Mask A':a}
    for j in range(4):
        panel=f'Layer {j}   /   {64*j}-{64*j+63}'
        k=f'Shadow color {j}'
        params[k]=g.inp(k,C,(.5,.5,.5),panel,desc='RGB assembled from the three four-component shadow vectors.')
        for name,prop,default in FIELDS:
            k=name+' '+str(j)
            params[k]=g.inp(k,F,default,panel,desc=prop+'4  ['+str(j)+']')
    return group(g,'Layer4',params,'Four parameter sets')

def base_inputs(g,mask=True,spec=False):
    x={'color':g.inp('basecolor',C,white,desc='Color of the main texture, sampled as linear RGB.')}
    if mask:x['mask']=g.inp('mask',C,(0,.5,0),desc='Linear texture. Do not premultiply by mask alpha.')
    if spec:
        x['spec']=g.inp('Spec',C,(.5,.5,.5),desc='Linear hair direction. Keep RGB where A is zero.')
        x['specA']=g.inp('specalpha',F,0.,desc='Raw alpha of the hair direction map.',limits=(0,1))
    return x

def tint(g,c,panel='Color and opacity'):
    col=g.inp('Tint',C,white,panel,'_Tint.rgb')
    alpha=g.inp('Base A',F,1.,desc='Raw main texture alpha.',limits=(0,1))
    ta=g.inp('Tint opacity',F,1.,panel,'_Tint.a',limits=(0,1))
    return g.vmul(c,col,'Tinted base'),g.mul(alpha,ta,'Opacity before masking')

def axes(g):
    return {k:g.inp(k,V,v,'Renderer axes',desc='Bind-space axis in Blender object coordinates.') for k,v in AXES.items()}

def adjustment(g,c,nv):
    return group(g,'Adjust',{'Color':c,'N dot V':nv,
        'Multiply':g.inp('Multiply',C,white,'Color adjustment','_CodeMultiplyColor'),
        'Add':g.inp('Add',C,black,'Color adjustment','_CodeAddColor'),
        'Rim':g.inp('Add rim',C,black,'Color adjustment','_CodeAddRimColor')})['Color']

def shadow_inputs(g,surface,light,n,view,nl,nv,channel,adjust,threshold,ramp,sensitivity):
    return group(g,'Shadow',{'N dot L':nl,'N dot V':nv,'Mask channel':channel,
        'Red adjustment':adjust,'Sensitivity':sensitivity,'Threshold':threshold,
        'Transition':ramp,'Stage shift':light['Threshold Shift']},'Light and painted shadow')

def rim_inputs(g,nv,nl,width,level,strength):
    v=g.inp('Vertex A',F,1.,desc='Vertex color alpha (rim strength).',limits=(0,1))
    return group(g,'Rim',{'N dot V':nv,'N dot L':nl,'Width':width,'Level':level,
                         'Strength':strength,'Vertex alpha':v})

def standard(kind):
    layered=kind=='Body'
    face=kind=='Face'
    hair=kind=='Hair'
    general=kind in ('Body','General')
    label={'Body':'Body - Layer4','General':'General - Single','Face':'Face','Hair':'Hair'}[kind]
    g=new(label,'Material and diagnostic outputs for the desktop '+kind.lower()+' pass.')
    tex=base_inputs(g,spec=hair)
    if layered:
        data=palette_inputs(g)
        shade_color=data['Shadow color']
        threshold=data['Threshold']
        width=data['Rim width']
        strength=data['Rim strength']
        level=g.mx(g.sub(width,1),0,'Rim level from width')
    else:
        shade_color=g.inp('Shadow color',C,(.5,.5,.5),'Shadow','_ShadowTint.rgb',closed=False)
        threshold=g.inp('Threshold',F,.5,'Shadow','_ShadowThreshold')
        width=g.inp('Rim width',F,3.,'Rim','_RimAreaMultiplier')
        level=g.inp('Rim level',F,2.,'Rim','_RimAreaLeveler')
        strength=g.inp('Rim strength',F,1.,'Rim','_RimStrength')
        if general:data={k:g.inp(k,F,v,'View light',key) for k,key,v in FIELDS[3:]}
    base,alpha=tint(g,tex['color'])
    red,green,blue=g.sep(tex['mask'],'Mask RGB')
    light=group(g,'Lighting',label='Shared lighting')
    surface=group(g,'Surface',label='Geometry')
    n=surface['Unflipped'] if face else surface['Normal']
    view=surface['View']
    l=light['Light Vector']
    nl=g.dot(n,l,'N dot L')
    nv=g.dot(n,view,'N dot V')
    sensitivity=g.inp('Sensitivity',F,1.,'Shadow','_MaskGSensitivity')
    adj=0.
    if face or hair:
        axis=axes(g)
        adj=g.mul(red,g.inp('Red adjustment',F,0.,'Shadow','_Adjustive'+kind+'Shadow'),'Painted red bias')
    test_light=nl
    if face:
        dir=g.inp('Face light',V,(-.341903806,.939735234,0.),'Shadow','_ShadowLightDir in renderer coordinates')
        fl=group(g,'Axes',{'Direction':dir,**axis},'Face light basis')
        test_light=g.dot(n,fl['World'],'N dot face light')
    sh=shadow_inputs(g,surface,light,n,view,test_light,nv,green,adj,threshold,2. if face else (20. if hair else 10.),sensitivity)
    shade=g.vmul(shade_color,light['Shadow Tone'],'Shadow tint')
    main=g.lerp(sh['Shadow'],light['Light Tone'],shade,'Direct and shadow')
    ambient=group(g,'Ambient',{'Normal':surface['Unflipped']})['Ambient']
    factor=g.va(ambient,g.scale(main,light['Intensity']),'Diffuse and probe')
    rim=rim_inputs(g,nv,nl,width,level,strength)
    hilite=rim['Rim']
    if hair:
        spec=group(g,'Hair spec',{'Spec':tex['spec'],'Spec alpha':tex['specA'],
            'Half vector':surface['Half'],'Margin':sh['Margin'],
            'Offset':g.inp('Spec offset',V,(.3,0,0),'Hair highlight','_SpecDirMultiplier',closed=False),
            'Upper slope':g.inp('Upper slope',F,8,'Hair highlight','_SpecTopMultiplier'),
            'Upper level':g.inp('Upper level',F,7,'Hair highlight','_SpecTopLeveler'),
            'Lower extent':g.inp('Lower extent',F,.25,'Hair highlight','_SpecBotArea'),
            'Lower slope':g.inp('Lower slope',F,16,'Hair highlight','_SpecBotMultiplier'),
            'Strength':g.inp('Spec strength',F,1.,'Hair highlight','_SpecStrength'),**axis},'Directional hair specular')
        hilite=g.add(hilite,spec['Highlight'],'Rim and hair')
    factor=g.va(factor,g.scale(light['Light Tone'],g.mul(g.mul(hilite,rim['Gain']),light['Intensity'])),'Directional highlights')
    if general:
        vr=group(g,'View',{'Normal':n,'View':view,'Light':l,'Shift':sh['Shift'],**{k:data[k] for k,_,_ in FIELDS[4:]}},'Two view lobes')
        direct,graze=vr['Direct'],vr['Grazing']
        view_gain=g.add(data['Base gain'],g.add(direct,graze))
        factor=g.va(factor,g.scale(light['Light Tone'],view_gain),'Base and view light')
        inline=g.inp('Inline strength',F,0.,'Interior lines','Zero disables the inline variant.')
        inline_color=g.inp('Inline tint',C,white,'Interior lines','_InlineTint in linear RGB')
        inline_color=g.vmul(inline_color,light['Main light'],'Scene light on the interior lines')
        weight=g.mul(g.mul(red,sh['Shadow']),g.sat(g.inv(rim['Rim'])))
        weight=g.mul(g.mul(weight,inline),g.mul(g.sat(g.inv(direct)),g.sat(g.inv(graze))),'Interior lines')
        factor=g.vmul(factor,g.lerp(weight,white,inline_color))
    lit=g.vmul(base,factor,'Lit albedo')
    if not face:
        glow=g.inp('Glow',C,black,'Color and opacity','_GlowTint.rgb')
        amount=g.inp('Glow strength',F,0.,'Color and opacity','_GlowStrength')
        lit=g.va(lit,g.scale(glow,g.mul(blue,amount)),'Mask B emission')
        two=g.inp('Back tint',C,white,'Color and opacity','_TwoSideTint.rgb')
        back=g.scale(g.vmul(g.vmul(base,two),shade),g.mad(.33,nl,.5),'Back face')
        lit=g.lerp(surface['Back'],lit,back,'Two-sided color')
    color=adjustment(g,lit,nv)
    g.out('Result',C,color,'Linear RGB before display conversion.')
    g.out('Opacity',F,alpha,'Only use with a transparent or cutout material.')
    g.out('Shadow',F,sh['Shadow'])
    g.out('Rim',F,rim['Rim'])
    if hair:g.out('Highlight',F,spec['Highlight'])
    if general:g.out('View light',F,view_gain)
    if layered:g.out('Layer',F,data['Layer ID'])
    keep(g,kind)


def simple(st):
    g=new('See-through clothing' if st else 'Simple',description='Simple shading without the environment probe.')
    tex=base_inputs(g,mask=st)
    base,alpha=tint(g,tex['color'])
    light=group(g,'Lighting')
    surface=group(g,'Surface')
    n,v=surface['Unflipped'],surface['View']
    nl=g.dot(n,light['Light Vector'],'N dot L')
    nv=g.dot(n,v,'N dot V')
    chan=.5; sensitivity=0.
    if st:
        r,green,b=g.sep(tex['mask'],'Painted opacity in B')
        chan=g.mix(g.inp('Mask R to G',F,0.,'Shadow','_MaskRtoG',limits=(0,1)),r,green,'R to G')
        sensitivity=g.inp('Sensitivity',F,1.,'Shadow','_MaskGSensitivity')
        alpha=group(g,'See-through',{'Base opacity':alpha,'Blue':b,
            'Transparency':g.inp('Transparency',F,0.,'Blue channel','_SeeThroughTransparency',closed=False),
            'Smoothness':g.inp('Smoothness',F,.8,'Blue channel','_SeeThroughSmoothness',limits=(.00001,100)),
            'Minimum':g.inp('Minimum',F,.45,'Blue channel','_SeeThroughMinValue',limits=(0,1))})['Opacity']
    threshold=g.inp('Threshold',F,.5,'Shadow','_ShadowThreshold')
    sh=shadow_inputs(g,surface,light,n,v,nl,nv,chan,0.,threshold,20.,sensitivity)
    width=g.inp('Rim width',F,3.,'Rim','_RimAreaMultiplier')
    power=g.inp('Rim strength',F,1.,'Rim','_RimStrength')
    rim=rim_inputs(g,nv,nl,width,g.mx(g.sub(width,1.),0.),power)
    shade=g.vmul(light['Shadow Tone'],g.inp('Shadow color',C,(.5,.5,.5),'Shadow','_ShadowTint'))
    factor=g.va(g.lerp(sh['Shadow'],light['Light Tone'],shade),g.scale(light['Light Tone'],g.mul(rim['Rim'],rim['Gain'])))
    out=adjustment(g,g.scale(g.vmul(base,factor),light['Intensity']),nv)
    g.out('Result',C,out)
    g.out('Opacity',F,alpha)
    g.out('Shadow',F,sh['Shadow'])
    g.out('Rim',F,rim['Rim'])
    keep(g,'ST' if st else 'Simple')

def color_key(g,base):
    target=g.inp('Glow key',C,white,'Color key','_GlowMaskColor0')
    strict=g.inp('Strictness',F,3.,'Color key','_GlowStrictness0')
    color=g.inp('Glow',C,black,'Color key','_GlowTint0')
    strength=g.inp('Glow strength',F,0.,'Color key','_GlowStrength0')
    delta=g.vs(target,base,'Color distance')
    amount=g.inv(g.math('MULTIPLY',g.dot(delta,delta),strict,sat=True))
    return g.scale(color,g.mul(amount,strength),'Keyed glow')

def weapon():
    g=new('Weapon','Weapon pass with the original two independent channels.')
    base=g.inp('Base_Color',C,white)
    rg=g.inp('Mask',C,(.5,.5,0),desc='Red highlight and green shadow. Use the source image color space.')
    red,green,_=g.sep(rg,'Weapon source')
    light=group(g,'Lighting')
    surf=group(g,'Surface')
    n,v=surf['Unflipped'],surf['View']
    fake=g.inp('Fake light',V,WEAPON_LIGHT,'Shadow','_FakeLightDir in Blender world coordinates')
    dots=g.new('ShaderNodeAttribute','Vertex weapon angles',attribute_name='ba_weapon_dots').outputs['Vector']
    vertex_view,vertex_key,flag=g.sep(dots,'View / shifted light / supplied')
    use_view=g.mul(surf['Camera match'],g.gt(flag,.5),'Use vertex view')
    delta=g.vs(fake,WEAPON_LIGHT)
    use_light=g.mul(use_view,g.lt(g.dot(delta,delta),1e-12),'Match fake light')
    nv=g.mix(use_view,g.dot(n,v,'N dot V'),vertex_view,'Highlight angle')
    ndl=g.mix(use_light,g.dot(n,g.unit(g.va(v,fake)),'Shifted light'),vertex_key,'Shadow angle')
    threshold=g.inp('Threshold',F,.5,'Shadow','_ShadowThreshold')
    strong=g.inp('Shadow strength',F,10.,'Shadow','_ShadowStrong')
    normal=g.sat(g.sub(ndl,threshold),'Light coverage')
    erase=g.sat(g.sub(g.mad(2.,green,-1.),threshold),'Green-channel erase')
    amount=g.math('MULTIPLY',g.sub(normal,erase),strong,sat=True)
    shade=g.vmul(light['Shadow Tone'],g.inp('Shadow color',C,(.4,.4,.4),'Shadow','_ShadowTint'))
    result=g.scale(g.lerp(amount,shade,light['Light Tone']),light['Intensity'])
    result=g.va(result,group(g,'Ambient',{'Normal':n})['Ambient'])
    value=g.inp('Highlight threshold',F,.5,'Highlight','_LightValue')
    slope=g.inp('Highlight slope',F,10.,'Highlight','_LightStrong')
    s=g.math('MULTIPLY',g.sub(g.mul(red,nv),value),slope,label='Red-channel highlight',sat=True)
    gain=g.mul(g.mul(s,g.inp('Spec strength',F,1.,'Highlight','_SpecStrong')),light['Intensity'])
    tint=g.inp('Spec color',C,white,'Highlight','_SpecColor')
    result=g.va(result,g.scale(g.vmul(tint,light['Light Tone']),gain))
    tinted=g.vmul(base,g.inp('Tint',C,white,'Surface','_Color'))
    out=g.va(g.vmul(result,tinted),color_key(g,base))
    out=g.va(g.va(g.vmul(out,g.inp('Multiply',C,white,'Color adjustment')),g.inp('Add',C,black,'Color adjustment')),
             g.scale(g.inp('Add rim',C,black,'Color adjustment'),.5))
    g.out('Result',C,out);g.out('Highlight',F,s);g.out('Shadow',F,g.inv(amount))
    keep(g,'Weapon')

def accents():
    g=new('Halo','Unlit texture, HDR tint and optional keyed glow.')
    base=g.inp('basecolor',C,white)
    col,alpha=tint(g,base)
    g.out('Result',C,g.va(col,color_key(g,base)))
    g.out('Opacity',F,alpha)
    keep(g,'Halo')
    g=new('Eyebrow',description='Tinted brow, independent of face shadows.')
    tex=g.inp('basecolor',C,white)
    alpha=g.inp('Base A',F,1.,limits=(0,1))
    c=g.vmul(tex,g.inp('Tint',C,white))
    light=group(g,'Lighting')
    c=g.scale(g.vmul(c,light['Light Tone']),light['Intensity'])
    c=g.va(g.vmul(c,g.inp('Multiply',C,white,'Color adjustment')),g.inp('Add',C,black,'Color adjustment'))
    g.out('Result',C,g.va(c,g.scale(g.inp('Add rim',C,black,'Color adjustment'),.5)))
    g.out('Opacity',F,alpha)
    keep(g,'Brow')
    g=new('Outline','Vertex color sampled on the original shell UVs before extrusion.')
    c=g.inp('Base',C,white)
    tint_color=g.inp('Tint',C,(.35,.35,.35))
    key=group(g,'Lighting',label='Scene main light')['Main light']
    g.out('Result',C,g.vmul(g.vmul(c,tint_color),key))
    keep(g,'Outline')

def build(stages):
    GRAPH.clear()
    environment(stages)
    shadow_groups()
    spec_group()
    blend_groups()
    palettes()
    for k in ('Body','General','Face','Hair'):standard(k)
    simple(False)
    simple(True)
    weapon()
    accents()
    return GRAPH
