"""Generate the Fern Falls terrain, walkable cave and river in meters."""
import argparse
from math import cos, exp, pi, sin, sqrt
from pathlib import Path
from random import Random
import sys

import bpy
from mathutils import Vector

ENVIRONMENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENVIRONMENT.parent / "granite-woodland" / "tools"))
from build_granite_woodland import load_mesh
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cliff_textures import add_cliff_texture, bed_height, project_cliff_uv
from river_plants import populate_river_plants
from underwater import add_underwater_volume

RIVER_WIDTH = 15.0
RIVER_SURFACE_Z = .012
GRAVITY = 9.81
RIVER_DEPTH = 3.6
FALL_WIDTH = 3.8
FALL_X = -1.55
CAVE_FLOOR = 1.55
CAVE_HALF_WIDTH = 3.75


def clamp(value):
    return min(1.0, max(0.0, value))


def bank(x):
    return 4.6 + .50*sin(x*.14) + .26*sin(x*.33)


def river_width(x):
    # A gravel bar constricts the river before it widens below the falls.
    return RIVER_WIDTH + 1.10*sin(x*.17) + .46*sin(x*.52)


def outer_bank(x):
    return bank(x) - river_width(x)


def plateau(x):
    return 1.7 + .247 * min(29, max(0, x + 34))


def arch(x):
    return CAVE_FLOOR + 1.1 + 2.0 * max(0, 1-(x/CAVE_HALF_WIDTH)**2)**.5


def surface(name, columns, rows, point, materials, choose=None, smooth=True):
    vertices = [point(i/columns, j/rows) for j in range(rows+1) for i in range(columns+1)]
    stride = columns + 1
    faces = [(k, k+1, k+1+stride, k+stride) for j in range(rows) for i in range(columns)
             for k in (j*stride+i,)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    for material in materials:
        mesh.materials.append(material)
    for face in mesh.polygons:
        face.use_smooth = smooth
        if choose:
            face.material_index = choose(face.center, face.index)
    if any("cross_section_uv" in mat for mat in materials):
        project_cliff_uv(mesh)
    return obj


def material(name, color, roughness, texture_scale=None, secondary=None, stretch=(1, 1, 1)):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    if texture_scale is None:
        return mat
    coordinate = nodes.new("ShaderNodeNewGeometry")
    scale = nodes.new("ShaderNodeVectorMath")
    scale.operation = "MULTIPLY"
    scale.inputs[1].default_value = stretch
    links.new(coordinate.outputs["Position"], scale.inputs[0])
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = texture_scale
    noise.inputs["Detail"].default_value = 3
    links.new(scale.outputs["Vector"], noise.inputs["Vector"])
    colors = nodes.new("ShaderNodeValToRGB")
    colors.color_ramp.elements[0].position = .22
    colors.color_ramp.elements[0].color = (*color, 1)
    colors.color_ramp.elements[1].position = .76
    colors.color_ramp.elements[1].color = (*secondary, 1)
    links.new(noise.outputs["Fac"], colors.inputs[0])
    links.new(colors.outputs[0], shader.inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Distance"].default_value = .13
    bump.inputs["Strength"].default_value = .39
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], shader.inputs["Normal"])
    return mat


def trail_center(x):
    return 7.8 + .75*sin(x*.18)


def terrain_point(u, v):
    x = -39 + 78*u
    y = bank(x) + 28*v
    trail = clamp((abs(y-trail_center(x))-1)/2)
    hills = .21*sin(x*.43 + y*.27) + .17*cos(y*.8-x*.11)
    channel = .45*exp(-((x-feeder_x(y)) / 1.8)**6)
    lip = exp(-((y-bank(x))/1.4)**2)
    return x, y, plateau(x) + hills*trail*(1-lip) - channel


def feeder_x(y):
    return FALL_X + .55*sin((y-bank(FALL_X))*.19)


def build_terrain(soil, path, rock, dark, gravel):
    def terrain_material(point, _):
        x, y, _ = point
        width = 1.2 + .17*sin(1.7*x) + .08*sin(4.8*x)
        return int(abs(y-trail_center(x)) < width and x < -4.5)

    plateau_mesh = surface("Plateau and uphill trail", 240, 106, terrain_point,
                           (soil, path), terrain_material)
    plateau_mesh["walkable_trail_grade"] = .247

    def riverbed(u, v):
        x = -41 + 82*u
        width = river_width(x)
        across = (width+16)*(v-1)
        if across < -width:
            z = min(3.2, (-across-width)*.24)
            z += (.27*sin(x*.40) + .16*cos(x*1.38))*clamp((-across-width)/3)
        else:
            t = clamp(-across/width)
            z = -RIVER_DEPTH * sin(pi*t)**1.44
            z -= .65*exp(-((x-FALL_X)/3.4)**2-((across+3.6)/2.4)**2)
        return x, bank(x)+across, z

    bed = surface("Deep riverbed and gradual gravel entry", 220, 116, riverbed, (gravel,))
    bed["channel_width_m"] = RIVER_WIDTH
    bed["channel_depth_m"] = RIVER_DEPTH

    for index, (left, right) in enumerate(((-39, -CAVE_HALF_WIDTH),
                                           (-CAVE_HALF_WIDTH, CAVE_HALF_WIDTH),
                                           (CAVE_HALF_WIDTH, 39))):
        def cliff(u, v):
            x = left + (right-left)*u
            if index == 1:
                low = arch(x)
            else:
                low = CAVE_FLOOR
            top = terrain_point((x+39)/78, 0)[2]
            z = low + (top-low)*v
            bedding = z - bed_height(x, 0)
            strata = cos(5.7*bedding) + .35*cos(10.9*bedding + .28*sin(x*.68))
            joints = .045*sin(x*2.9 + .5*z) + .026*sin(x*4.1-2.9*z)
            ledge = .10*strata + joints + .09*sin(x*.91+z*1.8)
            ledge *= clamp((top-z)*2.4) * clamp((z-CAVE_FLOOR)*2.4)
            ledge *= clamp(abs(abs(x)-CAVE_HALF_WIDTH)*2.5)
            return x, bank(x)+ledge, z
        surface(f"Stratified cliff {index+1}", max(24, round((right-left)*4)), 31,
                cliff, (rock,))

    def shelf(u, v):
        x = -39 + 78*u
        edge = 2.30 + .32*sin(.47*x) + .17*sin(1.18*x)
        z = CAVE_FLOOR + .12*clamp(abs(x)/12)
        return x, bank(x)-edge*(1-v), z

    surface("Walkable ledge to cave", 225, 10, shelf, (path, rock),
            lambda _, index: int(index//225 == 0))
    def ledge_face(u, v):
        x, y, z = shelf(u, 0)
        return x, y+.21*sin(pi*v)*sin(x*1.5), -.62+(z+.62)*v

    surface("Ledge rock below the trail", 225, 8, ledge_face, (rock,))

    # Close the wall below the short vertical jambs of the opening.
    for side in (-1, 1):
        x = side*CAVE_HALF_WIDTH
        surface(f"Cave jamb {side}", 1, 12,
                lambda u, v: (x, bank(x)+1.4*u, CAVE_FLOOR+1.1*v), (rock,))

    def cave_section(u, v):
        angle = pi*u
        x = CAVE_HALF_WIDTH*cos(angle) * (1-.43*v) + .95*v
        z = CAVE_FLOOR + 1.1 + 2*sin(angle)*(1-.20*v)
        z += .19*sin(angle*5+v*18)*sin(pi*v)
        return x, bank(x)+12*v, z

    surface("Cave vault", 56, 36, cave_section, (dark,))
    for side, angle in enumerate((0, 1)):
        def cave_wall(u, v):
            x, y, z = cave_section(angle, u)
            return x, y, CAVE_FLOOR+(z-CAVE_FLOOR)*v
        surface(f"Cave side {side}", 36, 8, cave_wall, (dark,))

    def cave_floor(u, v):
        a, _, _ = cave_section(1, v)
        b, _, _ = cave_section(0, v)
        x = a+(b-a)*u
        return x, bank(x)+12*v, CAVE_FLOOR

    surface("Walkable cave floor", 32, 48, cave_floor, (path,))
    def back_wall(u, v):
        x = .95+CAVE_HALF_WIDTH*.57*(2*u-1)
        z = CAVE_FLOOR + v*(1.1+1.6*sin(pi*u)**.5)
        return x, bank(x)+12, z
    surface("Cave back wall", 30, 12, back_wall, (dark,))
    return riverbed


def build_water():
    water = material("Deep teal water", (.018, .075, .076), .18, 3.8,
                     (.05, .165, .16), (.70, 2.5, 1))
    shader = water.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Transmission Weight"].default_value = .62
    shader.inputs["IOR"].default_value = 1.333

    tint_node = water.node_tree.nodes.new("ShaderNodeVertexColor")
    tint_node.layer_name = "Water depth tint"
    water.node_tree.links.new(tint_node.outputs["Color"], shader.inputs["Base Color"])

    def river_point(u, v):
        x = -41+82*u
        return x, bank(x)-river_width(x)*(1-v), RIVER_SURFACE_Z

    river = surface("Fern River", 220, 54, river_point, (water,))
    river["width_m"] = RIVER_WIDTH
    river["width_range_m"] = [RIVER_WIDTH-1.56, RIVER_WIDTH+1.56]
    tint = river.data.color_attributes.new(name="Water depth tint", type="FLOAT_COLOR", domain="POINT")
    for vertex, sample in zip(river.data.vertices, tint.data):
        x, y, _ = vertex.co
        across = clamp((bank(x)-y)/river_width(x))
        depth = RIVER_DEPTH*sin(pi*across)**1.44
        shallow = (1-clamp(depth/1.35))**1.6
        variation = .004*sin(1.3*y+.41*x)
        sample.color = (.018+.10*shallow+variation, .075+.07*shallow+variation,
                        .076+.024*shallow+variation, 1)
    river.data.color_attributes.active_color = tint
    river["direction_blender"] = [1.0, 0.0, 0.0]
    fall = material("Aerated falling water", (.66, .80, .79), .24)
    shader = fall.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Transmission Weight"].default_value = .16
    shader.inputs["IOR"].default_value = 1.333
    colors = fall.node_tree.nodes.new("ShaderNodeVertexColor")
    colors.layer_name = "Water aeration"
    fall.node_tree.links.new(colors.outputs["Color"], shader.inputs["Base Color"])

    def feeder(u, v):
        distance = 23*v
        x = FALL_X + .55*sin(distance*.19) + (u-.5)*FALL_WIDTH
        y = bank(x) + distance
        return x, y, plateau(x)-.25+.035*sin(4*x+3*y)*clamp(distance)

    feeder_water = water.copy()
    feeder_shader = feeder_water.node_tree.nodes.get("Principled BSDF")
    feeder_water.node_tree.links.remove(feeder_shader.inputs["Base Color"].links[0])
    surface("Plateau feeder", 30, 110, feeder, (feeder_water,))
    rng = Random(427)
    landing_y = bank(FALL_X) - 3.65
    columns, rows = 96, 80

    def curtain(u, v):
        t = 1-v
        swell = sin(pi*t)
        edge = abs(2*u-1)**5
        cross = (u-.5) * FALL_WIDTH * (1-.045*swell+.035*t)
        cross += edge*t*(.075*sin(33*t+8*u) + .045*sin(75*t-18*u))
        x = FALL_X + cross
        # A broad sheet accelerates from the lip, with uneven ridges in its face.
        ridge = .065*sin(43*u+6*t) + .038*sin(107*u-15*t) + .12*sin(16*u+8*t)
        lip_z = plateau(x)-.25
        fall_time = sqrt(2*(lip_z-.026)/GRAVITY)
        elapsed = fall_time*t
        launch_speed = (bank(x)-landing_y)/fall_time
        y = bank(x) - launch_speed*elapsed + ridge*t
        z = lip_z - .5*GRAVITY*elapsed**2
        return x, y, z

    waterfall = surface("Waterfall curtain", columns, rows, curtain, (fall,))
    waterfall["lip_width_m"] = FALL_WIDTH
    waterfall["gravity_m_s2"] = GRAVITY
    tint = waterfall.data.color_attributes.new(name="Water aeration", type="FLOAT_COLOR", domain="POINT")
    thickness = waterfall.vertex_groups.new(name="Water thickness")
    for index, sample in enumerate(tint.data):
        u = (index % (columns+1))/columns
        t = 1-(index // (columns+1))/rows
        surge = .16*sin(22*u+7*t) + .12*cos(54*u-3*t+sin(11*t))
        surge += .07*sin(107*u+16*t)
        air = clamp(.45 + .35*t + surge + .17*t**5)
        sample.color = (.27+.69*air, .44+.54*air, .47+.50*air, 1)
        thickness.add([index], clamp(.15+.85*t + .18*sin(16*u+7*t)*t), "REPLACE")
    waterfall.data.color_attributes.active_color = tint
    solid = waterfall.modifiers.new("Water sheet thickness", "SOLIDIFY")
    solid.vertex_group = thickness.name
    solid.thickness = .32
    solid.thickness_vertex_group = .25
    solid.offset = -1
    with bpy.context.temp_override(object=waterfall):
        bpy.ops.object.modifier_apply(modifier=solid.name)

    foam = material("Scattered whitewater", (.72, .83, .80), .38)
    for patch in range(91):
        downstream = rng.random()**2
        x = FALL_X + rng.uniform(-1.85, 1.85) + 6.3*downstream
        y = landing_y + rng.uniform(-1, 1)*(.57+1.05*downstream)
        length = rng.uniform(.065, .56)*(1+.35*downstream)
        width = rng.uniform(.019, .16)*(1-.55*downstream)
        phase = rng.uniform(0, 2*pi)

        def fragment(u, v):
            angle = 2*pi*u
            rim = v*(1+.24*sin(3*angle+phase)+.16*sin(7*angle-phase))
            return (x+length*rim*cos(angle),
                    y+width*rim*sin(angle)+.16*rim*cos(angle)*sin(phase),
                    .026+.002*(patch % 7))

        surface(f"Whitewater foam {patch+1:02}", 14, 1,
                lambda u, v: fragment(u, 1-v*.99), (foam,))
    return river, fall


def animate_waterfall(material):
    """Advect fine whitewater down the surface in the Blender preview."""
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = nodes.get("Principled BSDF")
    color = shader.inputs["Base Color"].links[0].from_socket
    geometry = nodes.new("ShaderNodeNewGeometry")
    flow = nodes.new("ShaderNodeVectorMath")
    flow.operation = "ADD"
    flow.inputs[1].driver_add("default_value", 2).driver.expression = "frame*.36"
    links.new(geometry.outputs["Position"], flow.inputs[0])
    scale = nodes.new("ShaderNodeVectorMath")
    scale.operation = "MULTIPLY"
    scale.inputs[1].default_value = (1.35, 1.1, .31)
    links.new(flow.outputs["Vector"], scale.inputs[0])
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 4.7
    noise.inputs["Detail"].default_value = 3.0
    links.new(scale.outputs["Vector"], noise.inputs["Vector"])
    aeration = nodes.new("ShaderNodeValToRGB")
    aeration.color_ramp.elements[0].position = .32
    aeration.color_ramp.elements[0].color = (.59, .67, .67, 1)
    aeration.color_ramp.elements[1].position = .72
    aeration.color_ramp.elements[1].color = (1, 1, 1, 1)
    links.new(noise.outputs["Fac"], aeration.inputs[0])
    tint = nodes.new("ShaderNodeMixRGB")
    tint.blend_type = "MULTIPLY"
    tint.inputs[0].default_value = 1
    links.new(color, tint.inputs[1])
    links.new(aeration.outputs[0], tint.inputs[2])
    links.new(tint.outputs[0], shader.inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Distance"].default_value = .036
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], shader.inputs["Normal"])


def mist():
    bpy.ops.mesh.primitive_cube_add(size=2, location=(FALL_X+.33, bank(FALL_X)-3.9, 1.14))
    plume = bpy.context.object
    plume.name = "Waterfall mist"
    plume.scale = (4.5, 2.65, 1.52)
    mat = bpy.data.materials.new("Soft turbulent spray")
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.remove(nodes.get("Principled BSDF"))
    coord = nodes.new("ShaderNodeTexCoord")
    distance = nodes.new("ShaderNodeVectorMath")
    distance.operation = "DISTANCE"
    distance.inputs[1].default_value = (.46, .53, .28)
    links.new(coord.outputs["Generated"], distance.inputs[0])
    envelope = nodes.new("ShaderNodeMapRange")
    envelope.interpolation_type = "SMOOTHSTEP"
    envelope.inputs["From Min"].default_value = .07
    envelope.inputs["From Max"].default_value = .46
    envelope.inputs["To Min"].default_value = 1.0
    envelope.inputs["To Max"].default_value = 0.0
    links.new(distance.outputs["Value"], envelope.inputs[0])
    noise = nodes.new("ShaderNodeTexNoise")
    noise.noise_dimensions = "4D"
    noise.inputs["Scale"].default_value = 6
    noise.inputs["W"].driver_add("default_value").driver.expression = "frame*.027"
    links.new(coord.outputs["Generated"], noise.inputs["Vector"])
    density = nodes.new("ShaderNodeMath")
    density.operation = "MULTIPLY"
    wisps = nodes.new("ShaderNodeMath")
    wisps.operation = "MULTIPLY"
    wisps.inputs[1].default_value = 3.4
    links.new(noise.outputs["Fac"], wisps.inputs[0])
    links.new(wisps.outputs[0], density.inputs[0])
    links.new(envelope.outputs["Result"], density.inputs[1])
    scatter = nodes.new("ShaderNodeVolumeScatter")
    scatter.inputs["Color"].default_value = (.87, .94, .96, 1)
    scatter.inputs["Anisotropy"].default_value = .25
    links.new(density.outputs[0], scatter.inputs["Density"])
    links.new(scatter.outputs[0], nodes.get("Material Output").inputs["Volume"])
    plume.data.materials.append(mat)


def dress(riverbed):
    rng = Random(20261129)
    trees = [load_mesh(name) for name in (
        "deciduous/silver-birch/silver-birch.glb",
        "conifers/norway-spruce/norway-spruce.glb",
    )]
    stone = load_mesh("rocks/granite-rocks/granite-cobble.glb")
    slab = load_mesh("rocks/granite-rocks/granite-slab.glb")
    grass = load_mesh("grasses/sheep-fescue/sheep-fescue.glb")
    fern = load_mesh("ferns/hard-fern/hard-fern.glb")
    def instance(name, mesh, x, y, z, scale):
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        obj.location = x, y, z
        obj.rotation_euler.z = rng.random()*2*pi
        obj.scale = scale

    for _ in range(205):
        x = rng.uniform(-37, 37)
        y = rng.uniform(bank(x)+1.0, 32)
        if abs(x-feeder_x(y)) < 2.6 or (x < -3 and abs(y-trail_center(x)) < 1.9):
            continue
        clearing = .51 + .25*sin(x*.28+y*.22) + .19*cos(y*.52-x*.18)
        if rng.random() > clearing+.23:
            continue
        if y < 10 and abs(x) < 6:
            continue
        z = terrain_point((x+39)/78, (y-bank(x))/28)[2]
        size = rng.uniform(.63, 1.32)
        instance("Plateau tree", rng.choice(trees), x, y, z-.10, (size,)*3)

    for _ in range(260):
        x = rng.uniform(-36, 37)
        if rng.random() < .63:
            y = outer_bank(x)-rng.uniform(-.42, 4.7)
            z = riverbed((x+41)/82, 1+(y-bank(x))/(river_width(x)+16))[2]
        else:
            y = bank(x)-rng.uniform(2.1, 2.95)
            z = CAVE_FLOOR - .22
            if abs(x) < 4.3:
                continue
        size = rng.uniform(.22, 1.55)
        instance("Waterworn cobble", stone, x, y, z, (size*1.2, size, size*.65))

    for _ in range(48):
        x = rng.uniform(-37, 37)
        if abs(x) < 5.2:
            continue
        y = bank(x)-rng.uniform(2.7, 3.65)
        z = riverbed((x+41)/82, 1+(y-bank(x))/(river_width(x)+16))[2]
        size = rng.uniform(.9, 2.0)
        instance("Fallen cliff slab", slab, x, y, z+.29, (size, size*.80, size*.83))

    for _ in range(460):
        x = rng.uniform(-37, 37)
        if rng.random() < .52:
            y = outer_bank(x)-rng.uniform(.7, 5.8)
            z = riverbed((x+41)/82, 1+(y-bank(x))/(river_width(x)+16))[2]
        else:
            y = bank(x)+rng.uniform(.45, 8)
            if abs(x-feeder_x(y)) < 2.45 or (x < -3 and abs(y-trail_center(x)) < 1.55):
                continue
            z = terrain_point((x+39)/78, (y-bank(x))/28)[2]
        patch = .56+.29*sin(x*.60+y*.92)*cos(x*.33-y*.53)
        if rng.random() > patch:
            continue
        size = rng.uniform(.55, 1.35)
        instance("Understory", grass if rng.random() < .72 else fern, x, y, z-.035, (size,)*3)


def setup_camera(name, location, target, lens):
    camera = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    bpy.context.collection.objects.link(camera)
    camera.location = location
    camera.rotation_euler = (Vector(target)-camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.lens = lens
    return camera


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--render", action="store_true")
    parser.add_argument("--glb", action="store_true")
    output = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    output.output_dir.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    soil = material("Plateau meadow", (.067, .096, .030), .89, 2.1, (.24, .30, .09))
    path = material("Worn footpath", (.18, .134, .083), .92, 4.4, (.40, .32, .22))
    rock = material("Layered siltstone and exposed soil", (.13, .105, .076), .84)
    add_cliff_texture(rock)
    dark = material("Damp cave walls", (.039, .038, .033), .77, 2.3,
                    (.18, .16, .125), (.51, .74, 1.8))
    gravel = material("Shore and river gravel", (.11, .104, .079), .84, 6.9,
                      (.31, .28, .222))
    riverbed = build_terrain(soil, path, rock, dark, gravel)
    river, fall = build_water()
    dress(riverbed)

    def bed_surface(x, y):
        return riverbed((x+41)/82, 1+(y-bank(x))/(river_width(x)+16))[2]

    river_plants = populate_river_plants(bed_surface, bank, river_width, FALL_X, RIVER_SURFACE_Z)
    if output.glb:
        bpy.ops.export_scene.gltf(filepath=str(output.output_dir/"fern-falls.glb"),
                                  export_format="GLB", export_extras=True, export_tangents=True,
                                  export_animations=False, export_vertex_color="ACTIVE")
    add_underwater_volume(river, bed_surface)
    animate_waterfall(fall)
    mist()
    bpy.ops.object.light_add(type="SUN", location=(-12, -16, 21))
    sun = bpy.context.object
    sun.data.energy = 2.7
    sun.data.angle = .27
    sun.rotation_euler = (-sun.location).to_track_quat("-Z", "Y").to_euler()
    scene.world = bpy.data.worlds.new("Cloud-bright woodland sky")
    scene.world.use_nodes = True
    background = scene.world.node_tree.nodes.get("Background")
    background.inputs["Color"].default_value = (.51, .66, .82, 1)
    background.inputs["Strength"].default_value = .55
    scene.camera = setup_camera("Riverbank overview", (15, -22, 8.0), (-5.6, 5.8, 4.1), 30)
    setup_camera("Trail overview", (2.7, -9.5, 17.8), (-16, 7, 4.7), 28)
    setup_camera("Cave approach", (7.6, 3.47, 3.24), (1.2, 7.6, 2.72), 26)
    pondweed = min((plant for plant in river_plants.objects if plant.name.startswith("Willow pondweed")),
                   key=lambda plant: abs(plant.location.x-11)+max(0, plant.location.y+6)*3)
    target = pondweed.location + Vector((0, 0, .27))
    setup_camera("Underwater near the gravel bank", target+Vector((.65, 1.05, .23)), target, 26)
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 7
    scene.render.resolution_x = 1000
    scene.render.resolution_y = 600
    scene.render.resolution_percentage = 100
    scene.frame_set(27)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(output.output_dir/"fern-falls.blend"), compress=True)
    if output.render:
        scene.render.filepath = str(output.output_dir/"fern-falls.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
