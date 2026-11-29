"""Generate the Fern Falls terrain, walkable cave and river in meters."""
import argparse
from math import cos, exp, pi, sin
from pathlib import Path
from random import Random
import sys

import bpy
from mathutils import Vector

ENVIRONMENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENVIRONMENT.parent / "granite-woodland" / "tools"))
from build_granite_woodland import load_mesh

RIVER_WIDTH = 15.0
RIVER_DEPTH = 3.6
FALL_WIDTH = 3.8
FALL_X = -1.55
CAVE_FLOOR = 1.55
CAVE_HALF_WIDTH = 3.75


def clamp(value):
    return min(1.0, max(0.0, value))


def bank(x):
    return 4.6 + .50*sin(x*.14) + .26*sin(x*.33)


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
        across = 31*v - 31
        if across < -RIVER_WIDTH:
            z = min(3.2, (-across-RIVER_WIDTH)*.24)
            z += .24*sin(x*.32)*clamp((-across-RIVER_WIDTH)/3)
        else:
            t = -across/RIVER_WIDTH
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
            strata = sin(4.8*z + .63*sin(x*.8) + .41*cos(x*2.1+z))
            joints = .13*sin(x*2.9 + .5*z) + .09*sin(x*4.1-2.9*z)
            ledge = (.18*strata + joints + .13*sin(x*.91+z*1.8))
            ledge *= clamp((top-z)*2.4) * clamp((z-CAVE_FLOOR)*2.4)
            ledge *= clamp(abs(abs(x)-CAVE_HALF_WIDTH)*2.5)
            return x, bank(x)+ledge, z
        surface(f"Stratified cliff {index+1}", max(24, round((right-left)*4)), 31,
                cliff, (rock,))

    def shelf(u, v):
        x = -39 + 78*u
        edge = 2.25 + .27*sin(.47*x)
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

    def river_point(u, v):
        x = -41+82*u
        return x, bank(x)-RIVER_WIDTH*(1-v), .012

    river = surface("Fern River", 170, 18, river_point, (water,))
    river["width_m"] = RIVER_WIDTH
    river["direction_blender"] = [1.0, 0.0, 0.0]
    fall = material("Aerated falling water", (.24, .47, .48), .28, 5.0,
                    (.85, .94, .91), (3.1, 1.3, .43))
    shader = fall.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Transmission Weight"].default_value = .28
    shader.inputs["IOR"].default_value = 1.333
    noise = next(node for node in fall.node_tree.nodes if node.type == "TEX_NOISE")
    noise.noise_dimensions = "4D"
    noise.inputs["W"].driver_add("default_value").driver.expression = "frame*.075"

    def feeder(u, v):
        distance = 23*v
        x = FALL_X + .55*sin(distance*.19) + (u-.5)*FALL_WIDTH
        y = bank(x) + distance
        return x, y, plateau(x)-.25+.035*sin(4*x+3*y)*clamp(distance)

    surface("Plateau feeder", 30, 110, feeder, (water,))
    def curtain(u, v):
        v = 1-v
        x = FALL_X + (u-.5)*FALL_WIDTH*(1-.10*sin(pi*v))
        # The lip starts on the feeder; the landing falls clear of the cave ledge.
        y = bank(x)*(1-v) + bank(FALL_X)*v - 3.30*v**.60 + .06*(sin(u*71+v*13)+.54*cos(u*95-v*25))*sin(pi*v)
        z = (plateau(x)-.25)*(1-v*v)+.028*v
        return x, y, z
    waterfall = surface("Waterfall curtain", 58, 69, curtain, (fall,))
    waterfall["lip_width_m"] = FALL_WIDTH

    foam = material("Impact foam", (.50, .72, .70), .46, 11,
                    (.92, .98, .95), (1, 2.4, 1))
    for ring in range(5):
        def ripple(u, v):
            a = -u*2*pi
            radius = .21 + ring*.24 + .07*sin(7*a+ring) + .052*sin(a*13+2*ring)
            radius += .045*v
            return (FALL_X+radius*2.35*cos(a), bank(FALL_X)-3.3+radius*sin(a),
                    .027+ring*.001)
        surface(f"Impact wash {ring+1}", 96, 1, ripple, (foam,))


def mist():
    bpy.ops.mesh.primitive_cube_add(size=2, location=(FALL_X, bank(FALL_X)-3.6, 1.05))
    plume = bpy.context.object
    plume.name = "Waterfall mist"
    plume.scale = (4.0, 2.35, 1.25)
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
    wisps.inputs[1].default_value = 1.65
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
    def instance(name, mesh, x, y, z, scale):
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        obj.location = x, y, z
        obj.rotation_euler.z = rng.random()*2*pi
        obj.scale = scale

    for _ in range(155):
        x = rng.uniform(-37, 37)
        y = rng.uniform(bank(x)+1.0, 32)
        if abs(x-feeder_x(y)) < 2.6 or (x < -3 and abs(y-trail_center(x)) < 1.9):
            continue
        if y < 10 and abs(x) < 6:
            continue
        z = terrain_point((x+39)/78, (y-bank(x))/28)[2]
        size = rng.uniform(.63, 1.32)
        instance("Plateau tree", rng.choice(trees), x, y, z-.10, (size,)*3)

    for _ in range(260):
        x = rng.uniform(-36, 37)
        if rng.random() < .63:
            y = bank(x)-RIVER_WIDTH-rng.uniform(-.42, 4.7)
            z = riverbed((x+41)/82, (y-bank(x)+31)/31)[2]
        else:
            y = bank(x)-rng.uniform(2.1, 2.95)
            z = CAVE_FLOOR - .22
            if abs(x) < 4.3:
                continue
        size = rng.uniform(.22, 1.55)
        instance("Waterworn cobble", stone, x, y, z, (size*1.2, size, size*.65))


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
    rock = material("Layered siltstone", (.070, .074, .060), .81, 2.65,
                    (.29, .28, .23), (.64, 1.3, 1.9))
    rock_ramp = next(node.color_ramp for node in rock.node_tree.nodes if node.type == "VALTORGB")
    rock_ramp.elements.new(.36).color = (.105, .136, .063, 1)
    rock_ramp.elements.new(.56).color = (.19, .19, .147, 1)
    dark = material("Damp cave walls", (.039, .038, .033), .77, 2.3,
                    (.18, .16, .125), (.51, .74, 1.8))
    gravel = material("Shore and river gravel", (.11, .104, .079), .84, 6.9,
                      (.31, .28, .222))
    riverbed = build_terrain(soil, path, rock, dark, gravel)
    build_water()
    dress(riverbed)
    if output.glb:
        bpy.ops.export_scene.gltf(filepath=str(output.output_dir/"fern-falls.glb"),
                                  export_format="GLB", export_extras=True,
                                  export_animations=False)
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
