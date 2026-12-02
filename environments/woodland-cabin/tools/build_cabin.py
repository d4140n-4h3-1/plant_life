"""Generate a seedable woodland cabin. Run with Blender in background mode."""
import argparse
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def material(name, dark, light, scale, stretch=(1, 1, 1), roughness=.8):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*light, 1)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    link = mat.node_tree.links.new
    shader = nodes.get("Principled BSDF")
    shader.inputs["Roughness"].default_value = roughness
    coords = nodes.new("ShaderNodeTexCoord")
    vector = nodes.new("ShaderNodeVectorMath")
    vector.operation = "MULTIPLY"
    vector.inputs[1].default_value = stretch
    link(coords.outputs["Object"], vector.inputs[0])
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 4
    link(vector.outputs[0], noise.inputs["Vector"])
    tint = nodes.new("ShaderNodeValToRGB")
    tint.color_ramp.elements[0].position = .19
    tint.color_ramp.elements[0].color = (*dark, 1)
    tint.color_ramp.elements[1].position = .78
    tint.color_ramp.elements[1].color = (*light, 1)
    link(noise.outputs["Fac"], tint.inputs[0])
    link(tint.outputs[0], shader.inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = .29
    bump.inputs["Distance"].default_value = .045
    link(noise.outputs["Fac"], bump.inputs["Height"])
    link(bump.outputs[0], shader.inputs["Normal"])
    return mat


def surface(name, dark, light, stretch, *, scale, grain=False, relief=.004):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*light, 1)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    link = mat.node_tree.links.new
    shader = nodes.get("Principled BSDF")
    coords = nodes.new("ShaderNodeTexCoord")
    geometry = nodes.new("ShaderNodeNewGeometry")
    world = geometry.outputs["Position"]

    def noise(vector, frequency, detail):
        node = nodes.new("ShaderNodeTexNoise")
        node.inputs["Scale"].default_value = frequency
        node.inputs["Detail"].default_value = detail
        link(vector, node.inputs["Vector"])
        return node

    def vector_math(operation, first, second):
        node = nodes.new("ShaderNodeVectorMath")
        node.operation = operation
        link(first, node.inputs[0])
        if isinstance(second, tuple):
            node.inputs[1].default_value = second
        else:
            link(second, node.inputs[1])
        return node.outputs["Vector"]

    def mix(first, second, weight, operation="MIX"):
        node = nodes.new("ShaderNodeMixRGB")
        node.blend_type = operation
        node.inputs[0].default_value = weight
        for socket, value in zip(node.inputs[1:], (first, second)):
            if isinstance(value, tuple):
                socket.default_value = value
            else:
                link(value, socket)
        return node.outputs[0]

    scaled = vector_math("MULTIPLY", coords.outputs["Object"], stretch)
    if grain:
        # Bend small groups of fibers independently along the boards.
        warp = noise(coords.outputs["Object"], 2.8, 2).outputs["Color"]
        warp = vector_math("MULTIPLY", warp, (.07, .32, .32))
        scaled = vector_math("ADD", scaled, warp)
    structure = noise(scaled, scale, 3).outputs["Fac"]
    broad = noise(world, 1.65 if grain else 4.7, 4).outputs["Fac"]
    pores = noise(world, 115 if grain else 88, 2.4).outputs["Fac"]
    pigment = mix(structure, broad, .66 if grain else .72)
    pigment = mix(pigment, pores, .15)
    tint = nodes.new("ShaderNodeValToRGB")
    tint.color_ramp.elements[0].position = .20
    tint.color_ramp.elements[0].color = (*dark, 1)
    tint.color_ramp.elements[1].position = .81
    tint.color_ramp.elements[1].color = (*light, 1)
    link(pigment, tint.inputs[0])
    link(tint.outputs[0], shader.inputs["Base Color"])

    roughness = nodes.new("ShaderNodeMapRange")
    roughness.inputs["To Min"].default_value = .61 if grain else .75
    roughness.inputs["To Max"].default_value = .91 if grain else .98
    link(mix(broad, pores, .31), roughness.inputs[0])
    link(roughness.outputs[0], shader.inputs["Roughness"])
    bumps = nodes.new("ShaderNodeBump")
    bumps.inputs["Strength"].default_value = .32 if grain else .43
    bumps.inputs["Distance"].default_value = relief
    link(mix(structure, pores, .57 if grain else .68), bumps.inputs["Height"])
    link(bumps.outputs["Normal"], shader.inputs["Normal"])
    return mat


def box(name, location, dimensions, mat, bevel=.014, rotation=(0, 0, 0), irregularity=0, rng=None):
    unit = [(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),
            (-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]
    verts = [tuple(a*b/2 for a,b in zip(v, dimensions)) for v in unit]
    if irregularity:
        verts = [tuple(value+rng.uniform(-irregularity, irregularity) for value in vertex)
                 for vertex in verts]
    faces = [(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = rotation
    mesh.materials.append(mat)
    if bevel:
        edge = obj.modifiers.new("Soft edges", "BEVEL")
        edge.width, edge.segments = bevel, 1
        obj.modifiers.new("Face normals", "WEIGHTED_NORMAL")
    return obj


def shaped_mesh(name, location, rotation, vertices, faces, material):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = rotation
    mesh.materials.append(material)
    return obj


def hewn_log(name, location, length, material, rng, rotation=(0, 0, 0)):
    """A rounded hewn section with two cut ends and a subtly bowed middle."""
    profile = [(.132,0),(.120,.063),(.079,.101),(0,.103),(-.079,.101),
               (-.120,.063),(-.132,0),(-.120,-.063),(-.079,-.101),
               (0,-.103),(.079,-.101),(.120,-.063)]
    size = len(profile)
    taper = rng.uniform(-.075,.075)
    bow_y, bow_z = rng.uniform(-.019,.019), rng.uniform(-.008,.008)
    vertices = []
    for station, scale, bend in ((-.5,1+taper,0),(0,1,1),(.5,1-taper,0)):
        vertices.extend((length*station, y*scale+bow_y*bend, z+bow_z*bend)
                        for y,z in profile)
    faces = [tuple(reversed(range(size))),tuple(range(2*size,3*size))]
    for ring in (0,size):
        for index in range(size):
            a, b = ring+index, ring+(index+1)%size
            faces.append((a,b,b+size,a+size))
    obj = shaped_mesh(name, location, rotation, vertices, faces, material)
    for face in list(obj.data.polygons)[2:]:
        face.use_smooth = True
    for edge in obj.data.edges:
        a,b = edge.vertices
        edge.use_edge_sharp = a//size == b//size and a//size in (0,2)
    return obj


def shingle(location, width, material, rng, rotation):
    """Model the exposed corners and taper with two eight-vertex rings."""
    x, y = width/2, .164
    clip = min(.018,x*.26)
    outline = [(-x+clip,-y),(x-clip,-y),(x,-y+clip),(x,y-clip),
               (x-clip,y),(-x+clip,y),(-x,y-clip),(-x,-y+clip)]
    wear = [rng.uniform(-.006,.006) for _ in outline]
    vertices = [(u,v,w+thickness*(1 if v < 0 else .54))
                for thickness in (-.020,.020) for (u,v),w in zip(outline,wear)]
    faces = [tuple(reversed(range(8))),tuple(range(8,16))]
    for a in range(8):
        b = (a+1)%8
        faces.append((a,b,b+8,a+8))
    shaped_mesh("Split roof shingle",location,rotation,vertices,faces,material)


def beam(name, start, end, width, depth, mat):
    start, end = Vector(start), Vector(end)
    axis = end-start
    angles = axis.to_track_quat("X", "Z").to_euler()
    return box(name, (start+end)/2, (axis.length, width, depth), mat, .013, angles)


def swing_door(location, wood, iron):
    collection = bpy.context.collection
    controls = bpy.data.objects.new("Door Controls", None)
    collection.objects.link(controls)
    controls.location = location
    controls.empty_display_type = "CIRCLE"
    controls.empty_display_size = .18
    for key, value, maximum, description in (
        ("Open Degrees", 58.0, 105.0, "Door opening in degrees. Zero latches it shut."),
        ("Wind Degrees", 18.0, 30.0, "Maximum gust swing in degrees. Zero disables wind."),
    ):
        controls[key] = value
        controls.id_properties_ui(key).update(
            min=0.0, max=maximum, soft_min=0.0, soft_max=maximum,
            description=description,
        )

    hinge = bpy.data.objects.new("Door Hinge", None)
    collection.objects.link(hinge)
    hinge.parent = controls
    hinge.empty_display_size = .09
    hinge.rotation_mode = "XYZ"
    driver = hinge.driver_add("rotation_euler", 2).driver
    for name, key in (("opening", "Open Degrees"), ("wind", "Wind Degrees")):
        var = driver.variables.new()
        var.name = name
        var.type = "SINGLE_PROP"
        var.targets[0].id = controls
        var.targets[0].data_path = f'["{key}"]'
    # Three whole wave cycles fit the 240-frame test timeline.
    # Wind fades near the latch so a manually closed door stays shut.
    driver.expression = (
        "radians(max(0, min(105, opening + wind * min(1, max(0, opening/15)) * "
        "(0.55*sin((frame-1)*0.05235987756) + "
        "0.30*sin((frame-1)*0.07853981634 + 0.9) + "
        "0.15*sin((frame-1)*0.18325957146 - 0.6)))))"
    )

    def part(name, pos, size, material, bevel):
        panel = box(name, pos, size, material, bevel)
        panel.parent = hinge

    for index in range(6):
        part("Door board",(.080+.161*index,0,.968),(.161,.065,1.93),wood,.002)
    for z in (.25,1.65):
        part("Door strap",(.49,.041,z),(.91,.025,.092),iron,.007)
    for y in (-.064,.064):
        part("Door handle",(.89,y,1.02),(.11,.076,.063),iron,.009)


def generate(seed):
    rng = random.Random(seed)
    profile_rng = random.Random(seed + 187)
    woods = [surface("Weathered pine %s" % i, (.047*t,.034*t,.023*t),
                     (.179*t,.137*t,.102*t), (.30,4.6,4.6), scale=9, grain=True)
             for i,t in enumerate((.89,.95,1,1.05,1.12))]
    planks = [surface("Sawn floorboard %s" % i, (.063*t,.046*t,.031*t),
                      (.228*t,.173*t,.126*t), (5,.24,4), scale=9,
                      grain=True, relief=.0025)
              for i,t in enumerate((.91,.98,1.06))]
    plank = planks[1]
    trim = surface("Aged timber trim", (.028,.021,.015), (.116,.086,.061),
                   (.29,4,4), scale=8, grain=True)
    mortar = surface("Clay and lime chinking", (.050,.044,.037), (.144,.133,.112),
                     (1,1,1), scale=16, relief=.006)
    slate = [surface("Weathered shingle %s" % i, (.023*t,.025*t,.024*t),
                     (.107*t,.109*t,.101*t), (2,.64,2), scale=24, relief=.003)
             for i,t in enumerate((.91,.96,1,1.05,1.11))]
    stone = [surface("Fieldstone %s" % i, (.045*t,.043*t,.040*t),
                     (.174*t,.170*t,.151*t), (1,1,1), scale=16, relief=.012)
             for i,t in enumerate((.77,.89,1,1.11,1.26))]
    dark = material("Soot", (.011,.008,.006), (.044,.033,.024), 9)
    iron = material("Blackened iron", (.013,.011,.009), (.09,.075,.059), 16, roughness=.44)

    half_x, half_y = 3.0, 2.32
    floor, eave = .43, 2.95
    pitch = rng.uniform(.55,.62)
    ridge = eave + pitch*half_y

    def masonry(name, start, end, y, z0, rows, depth, width=.47, height=.20):
        for row in range(rows):
            x = start
            while x < end-.001:
                length = min(end-x, rng.uniform(width*.75,width*1.27))
                if end-x-length < .13:
                    length = end-x
                box(name, (x+length/2,y+rng.uniform(-.015,.015),z0+(row+.5)*height),
                    (length-.009,depth,height-.013),rng.choice(stone),.039,
                    (0,rng.uniform(-.059,.059),0),.019,rng)
                x += length

    box("Foundation core",(0,0,.18),(5.99,4.61,.36),mortar)
    for side in (-1,1):
        masonry("Foundation stones",-3.05,3.05,side*half_y,0,2,.28,height=.185)
        for position in (-1.82,-1.22,-.61,0,.61,1.22,1.82):
            for row in range(2):
                box("Side footing",(side*3,position,(row+.5)*.185),(.28,.59,.17),
                    rng.choice(stone),.045)
    for i in range(27):
        x = -2.94+i*.226
        seam = profile_rng.uniform(-1.1,1.1)
        segments = [(-2.40,seam-.003),(seam+.003,2.40)]
        for j,(start,end) in enumerate(segments):
            box("Floor plank",(x,(start+end)/2,.384),(.222,end-start,.092),
                planks[(i * 13 + i // 4 + j) % len(planks)],.004)

    # Build each wall course around the intended door and window openings.
    door_center = -1.22
    door_left, door_right = door_center-.56, door_center+.56
    for side in (-1,1):
        for course in range(11):
            bottom = floor+course*.228
            top = bottom+.228
            openings = []
            if side == -1 and course < 9:
                openings.append((door_left,door_right))
            if course in range(4,8):
                openings.extend([(1.01,2.03)] if side == -1 else [(-2.25,-1.24),(1.27,2.27)])
            end_overhang = .23 if course % 2 == 0 else .14
            edges = [-3-end_overhang]+[edge for opening in sorted(openings) for edge in opening]+[3+end_overhang]
            for left,right in zip(edges[::2],edges[1::2]):
                hewn_log("Horizontal log",((left+right)/2,side*half_y,(bottom+top)/2),
                         right-left,rng.choice(woods),profile_rng)
                box("Chinking",((left+right)/2,side*half_y,bottom),
                    (right-left,.209,.043),mortar,0)
    for side in (-1,1):
        for course in range(18):
            bottom = floor+course*.228
            overhang = .20 if course % 2 else .12
            reach = min(half_y+overhang,(ridge-bottom-.16)/pitch)
            if reach <= .06:
                break
            hewn_log("Gable log",(side*half_x,0,bottom+.111),2*reach,
                     rng.choice(woods),profile_rng,(0,0,math.pi/2))
            if course < 11:
                box("Gable chinking",(side*half_x,0,bottom),(2*reach,.228,.038),
                    mortar,0,(0,0,math.pi/2))

    def window(x,y):
        for end in x-.51,x+.51:
            box("Window jamb",(end,y,1.80),(.1,.34,.97),trim)
        for z in (1.35,2.25):
            box("Window sill or lintel",(x,y,z),(1.18,.42,.11),trim)
        box("Window center mullion",(x,y,1.8),(.054,.10,.9),trim)
        box("Window crossbar",(x,y,1.84),(1.02,.105,.053),trim)

    for x,y in ((1.52,-half_y),(-1.745,half_y),(1.77,half_y)):
        window(x,y)
    for x in door_left,door_right:
        box("Door jamb",(x,-half_y,1.46),(.12,.34,2.10),trim)
    box("Door lintel",(door_center,-half_y,2.49),(1.31,.37,.15),trim)
    box("Door threshold",(door_center,-half_y,.425),(1.18,.46,.08),trim)
    swing_door((door_left+.07,-half_y+.12,.47),plank,iron)
    for i in range(2):
        box("Stone entrance step",(door_center,-2.92+i*.22,.071+i*.082),
            (1.54-i*.10,.57,.142+i*.158),stone[2],.045)
    for x in (-2.55,-1.27,0,1.27,2.55):
        for side in (-1,1):
            beam("Exposed rafter",(x,0,ridge-.09),(x,side*2.59,eave-.23),.115,.17,trim)
        beam("Hewn tie beam",(x,-2.27,2.79),(x,2.27,2.79),.16,.18,woods[1])
    beam("Ridge beam",(-3.25,0,ridge-.10),(3.25,0,ridge-.10),.20,.22,trim)

    pitch_angle = math.atan(pitch)
    for side in (-1,1):
        rotation = (-side*pitch_angle,0,0)
        box("Roof decking",(0,side*1.37,ridge-pitch*1.37+.017),
            (6.81,3.23,.115),plank,.014,rotation)
        for row in range(12):
            y = 2.68-row*.232
            x = -3.46
            while x < 3.459:
                length = min(3.46-x,rng.uniform(.24,.46))
                if 3.46-x-length < .12:
                    length = 3.46-x
                offset = profile_rng.uniform(-.013,.013)
                shingle((x+length/2,side*(y+offset),ridge-pitch*(y+offset)+.115+(row%2)*.009),
                        length-.007,rng.choice(slate),profile_rng,rotation)
                x += length
        for end in (-3.43,3.43):
            beam("Rake trim",(end,0,ridge+.08),(end,side*2.82,ridge-pitch*2.82+.10),
                .15,.19,trim)
    for i in range(18):
        box("Ridge cap",(-3.25+i*.382,0,ridge+.17),(.405,.21,.09),rng.choice(slate),.026)

    # Fireplace opening faces into the room. The flue remains open at the cap.
    cx, cy = .15, 1.98
    box("Hearth slab",(cx,1.36,.49),(1.98,1.12,.12),stone[2],.055)
    box("Firebox back",(cx,cy+.20,.86),(1.16,.16,.74),dark,.014)
    for sign in (-1,1):
        pier = cx+sign*.72
        masonry("Fireplace pier",pier-.22,pier+.22,cy-.12,.51,4,.74,width=.32)
    masonry("Fireplace lintel",cx-.94,cx+.94,cy-.12,1.30,2,.78)
    box("Stone mantel",(cx,cy-.15,1.61),(2,.90,.14),stone[1],.046)
    for row in range(16):
        z = 1.70+row*.207
        shrink = min(row,5)*.082
        width = 1.75-shrink*2
        depth = .80
        for x in (cx-width/2+.085,cx+width/2-.085):
            box("Chimney side stone",(x,cy,z),(.17,depth,.193),rng.choice(stone),.039)
        for y in (cy-depth/2+.09,cy+depth/2-.09):
            masonry("Chimney face stone",cx-width/2+.13,cx+width/2-.13,y,z-.10,1,.18,
                    width=.31)
    for x in (cx-.48,cx+.48):
        box("Flue cap side",(x,cy,5.06),(.20,1.02,.14),stone[2],.038)
    for y in (cy-.42,cy+.42):
        box("Flue cap front or back",(cx,y,5.06),(.84,.18,.14),stone[2],.034)


def aim(obj, target):
    obj.rotation_euler = (Vector(target)-obj.location).to_track_quat("-Z","Y").to_euler()


def area(name, point, target, energy, color, size):
    light = bpy.data.lights.new(name,"AREA")
    light.energy,light.color,light.shape,light.size = energy,color,"DISK",size
    obj = bpy.data.objects.new(name,light)
    bpy.context.collection.objects.link(obj)
    obj.location = point
    aim(obj,target)


def scenery_mesh(name, vertices, faces, materials, indices):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    for mat in materials:
        mesh.materials.append(mat)
    for polygon, index in zip(mesh.polygons, indices):
        polygon.material_index = index
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)


def clearing(rng):
    dirt = material("Packed earth",(.027,.020,.013),(.145,.104,.059),13)
    bark = material("Pine trunks",(.016,.012,.008),(.090,.060,.035),10,(6,6,.25))
    needles = [material("Forest canopy %s" % i,(.012*t,.022*t,.013*t),
                        (.055*t,.100*t,.046*t),6)
               for i,t in enumerate((.65,.86,1.0,1.25))]
    blades = [material("Clearing grass %s" % i,(.025*t,.037*t,.010*t),
                       (.098*t,.138*t,.030*t),10)
              for i,t in enumerate((.65,.89,1.15,1.40))]
    vertices, faces, indices = [], [], []

    def face(points,index):
        start = len(vertices)
        vertices.extend(points)
        faces.append(tuple(range(start,len(vertices))))
        indices.append(index)

    door_x = -1.22
    for i in range(26):
        y = -2.8-i*.25
        next_y = y-.25
        x = door_x+(y+2.8)*.20
        next_x = x-.05
        width = rng.uniform(.40,.63)
        face([(x-width,y,-.009),(x+width,y,-.009),
              (next_x+width,next_y,-.009),(next_x-width,next_y,-.009)],0)
    for _ in range(2350):
        x,y = rng.uniform(-12,12),rng.uniform(-9,16)
        if (abs(x)<3.22 and abs(y)<2.68) or (y < -2.64 and abs(x-(door_x+(y+2.8)*.20)) < .58):
            continue
        for _ in range(rng.randrange(2,6)):
            u,v = x+rng.uniform(-.12,.12),y+rng.uniform(-.12,.12)
            height = rng.uniform(.06,.34)
            angle = rng.uniform(0,2*math.pi)
            dx,dy = math.cos(angle),math.sin(angle)
            face([(u-dx*.016,v-dy*.016,0),(u+dx*.016,v+dy*.016,0),
                  (u+dy*height*.42,v-dx*height*.42,height)],rng.randrange(1,5))
    scenery_mesh("Footpath and ground vegetation",vertices,faces,[dirt,*blades],indices)

    def tree(x,y,height):
        vertices.clear()
        faces.clear()
        indices.clear()
        segments = 9
        turn = rng.random()*math.tau
        radius = height*.017
        for i in range(segments):
            a,b = turn+i*math.tau/segments,turn+(i+1)*math.tau/segments
            face([(x+radius*math.cos(a),y+radius*math.sin(a),0),
                  (x+radius*math.cos(b),y+radius*math.sin(b),0),
                  (x+radius*.16*math.cos(b),y+radius*.16*math.sin(b),height*.92),
                  (x+radius*.16*math.cos(a),y+radius*.16*math.sin(a),height*.92)],0)
        for layer in range(9):
            z = height*(.33+layer*.072)
            reach = height*(.179-layer*.013)
            tips = []
            for i in range(segments):
                angle = turn+(i+layer*.37)*math.tau/segments
                length = reach*rng.uniform(.61,1.23)
                tips.append((x+math.cos(angle)*length,y+math.sin(angle)*length,
                             z+rng.uniform(-.27,.20)))
            for i in range(segments):
                a,b = tips[i],tips[(i+1)%segments]
                middle = ((a[0]+b[0])*.5,(a[1]+b[1])*.5,(a[2]+b[2])*.5+.19)
                middle = (x+(middle[0]-x)*.71,y+(middle[1]-y)*.71,middle[2])
                crown = (x,y,z+height*.18)
                face([a,middle,crown],rng.randrange(1,5))
                face([middle,b,crown],rng.randrange(1,5))
        scenery_mesh("Distant pine",vertices,faces,[bark,*needles],indices)

    for row in range(6):
        for col in range(15):
            tree((col-7)*3.65+rng.uniform(-1.5,1.5),
                 6+row*3.75+rng.uniform(-1.45,1.45),rng.uniform(6.3,12.0))
    for x,y,h in [(-9,2,10),(-7,4,8),(-11,-1,11),(8,1,10),(9,4,12),(11,-2,10)]:
        tree(x,y,h)


def stage():
    moss = material("Preview earth",(.019,.026,.012),(.103,.130,.055),3,(1,1,1))
    box("Preview terrain",(0,0,-.09),(200,200,.15),moss,0)
    rng = random.Random(12)
    pebble = material("Preview rocks",(.038,.043,.026),(.16,.18,.11),16)
    for i in range(84):
        x,y = rng.uniform(-10,10),rng.uniform(-9,9)
        if abs(x)<3.25 and abs(y)<3.10:
            continue
        length = rng.uniform(.045,.30)
        box("Preview scree",(x,y,.015),(length,length*.7,length*.44),
            pebble,length*.19,(0,0,rng.random()*6.28))
    clearing(rng)
    scene = bpy.context.scene
    world = bpy.data.worlds.new("Muted blue daylight")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (.37,.49,.67,1)
    world.node_tree.nodes["Background"].inputs[1].default_value = .40
    scene.world = world
    light = bpy.data.lights.new("Late afternoon sun","SUN")
    light.energy, light.angle, light.color = 2.8,.075,(1,.92,.82)
    sun = bpy.data.objects.new("Late afternoon sun",light)
    bpy.context.collection.objects.link(sun)
    sun.location = (-7,-3,8)
    aim(sun,(0,0,0))
    area("Soft bounce from the doorway",(-1.5,-2.9,2.14),(0,1.4,1.55),145,(1,.90,.80),1.4)
    area("Interior bounce",(-1,-.8,2.64),(.2,1.3,1.15),60,(1,.89,.79),2)
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 28
    scene.cycles.use_denoising = False
    scene.render.resolution_x,scene.render.resolution_y = 1200,790
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "AgX"
    scene.render.image_settings.file_format = "PNG"


def shot(name, position, target, lens):
    camera = bpy.data.cameras.new(name)
    camera.lens = lens
    obj = bpy.data.objects.new(name,camera)
    bpy.context.collection.objects.link(obj)
    obj.location = position
    aim(obj,target)
    return obj


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--output-dir",type=Path,default=Path.cwd())
    parser.add_argument("--render",action="store_true")
    parser.add_argument("--view", choices=("exterior", "interior", "both"), default="both")
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    args.output_dir.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    cabin = bpy.data.collections.new("Cabin")
    bpy.context.scene.collection.children.link(cabin)
    bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children[cabin.name]
    generate(args.seed)
    preview = bpy.data.collections.new("Preview Stage")
    bpy.context.scene.collection.children.link(preview)
    bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children[preview.name]
    stage()
    exterior = shot("Exterior",(-8.8,-12.75,5.25),(0,0,2.42),47)
    interior = shot("Interior",(2.42,-1.88,1.72),(.05,1.53,1.82),20)
    scene = bpy.context.scene
    shot("Door Light Test",(.90,1.27,1.45),(-1.13,-2.16,1.24),23)
    scene.camera = exterior
    scene.frame_end = 240
    scene.render.fps = 24
    scene.timeline_markers.new("Wind swing demo", frame=1)
    scene.frame_set(1)
    controls = bpy.data.objects["Door Controls"]
    bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children[cabin.name]
    bpy.context.view_layer.objects.active = controls
    controls.select_set(True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(args.output_dir/"woodland-cabin.blend"), compress=True)
    if args.render:
        for filename,camera in (("exterior.png",exterior),("interior.png",interior)):
            if args.view not in ("both", camera.name.lower()):
                continue
            scene.camera = camera
            bpy.data.objects["Soft bounce from the doorway"].hide_render = camera == exterior
            bpy.data.objects["Interior bounce"].hide_render = camera == exterior
            scene.render.filepath = str(args.output_dir/filename)
            bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
