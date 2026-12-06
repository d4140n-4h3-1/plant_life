"""Generate the Fern Falls terrain, walkable cave and river in meters."""
import argparse
from bisect import bisect_right
from functools import lru_cache
from math import acos, cos, exp, pi, sin, sqrt
from pathlib import Path
from random import Random
import sys

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ENVIRONMENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENVIRONMENT.parent / "granite-woodland" / "tools"))
from build_granite_woodland import load_mesh
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cliff_textures import FAULTS, STRATA_BEDS, add_cliff_texture, bed_height, project_cliff_uv
from open_water import add_open_water_ripples, animate_open_water
from river_plants import populate_river_plants
from river_shore import add_river_surface, section_shores
from cliff_vines import add_cliff_vines
from underwater import add_underwater_volume
from terrain_pools import add_terrain_pools
from water_motion import add_water_body, bake_collision_spray, collider_tree

RIVER_WIDTH = 15.0
RIVER_SURFACE_Z = .012
GRAVITY = 9.81
RIVER_DEPTH = 4.2
FALL_WIDTH = 3.8
UPPER_BANK_OVERLAP_M = .30
LIP_BANK_OVERLAP_M = .55
UPPER_BED_OVERLAP_M = .05
CURTAIN_BOW_M = .58
UPPER_REACH_LENGTH = 28.0
UPPER_REACH_WIDTH = 11.5
UPPER_REACH_DEPTH = 3.4
THROAT_DEPTH = 1.8
FALL_X = -1.55
CAVE_FLOOR = 1.55
CAVE_HALF_WIDTH = 3.75
CLIFF_ROWS = 54
JAMB_ROWS = 11


def plateau_x_stations():
    stations = [-39+78*i/240 for i in range(241)]
    stations.extend(-39+78*(i+.5)/240 for i in range(240)
                    if -8 < -39+78*(i+.5)/240 < 8)
    for i in range(57):
        x = CAVE_HALF_WIDTH*cos(pi*i/56)
        if all(abs(x-station) > 1e-5 for station in stations):
            stations.append(x)
    return tuple(sorted(stations))


PLATEAU_X_STATIONS = plateau_x_stations()
PLATEAU_Y_STATIONS = tuple(sorted(
    [i/106 for i in range(107)] + [(i+.5)/106 for i in range(27)]
))
PLATEAU_COLUMNS = len(PLATEAU_X_STATIONS)-1
PLATEAU_ROWS = len(PLATEAU_Y_STATIONS)-1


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
    span = max(0, 1-(x/CAVE_HALF_WIDTH)**2)**.5
    fracture = .12*sin(2.6*x) + .08*cos(5.1*x) + .05*sin(9.1*x)
    return CAVE_FLOOR + 1.1 + span*(2.0+fracture)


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


def tint_surface(material, layer_name):
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = nodes.get("Principled BSDF")
    base = shader.inputs["Base Color"].links[0].from_socket
    tint = nodes.new("ShaderNodeVertexColor")
    tint.layer_name = layer_name
    blend = nodes.new("ShaderNodeMixRGB")
    blend.blend_type = "MULTIPLY"
    blend.inputs[0].default_value = 1
    links.new(base, blend.inputs[1])
    links.new(tint.outputs["Color"], blend.inputs[2])
    links.new(blend.outputs[0], shader.inputs["Base Color"])


def trail_center(x):
    return 7.8 + .75*sin(x*.18)


def upper_reach(distance):
    """Return channel center, surface width, bed depth, and water level."""
    taper = clamp((distance-4)/14)
    blend = taper*taper*(3-2*taper)
    center = FALL_X + blend*(2.75+.80*sin(distance*.22))
    # A rock sill keeps a wide, quiet pocket just upstream of the narrow lip.
    lip_pool = sin(pi*clamp(distance/5.4))**2
    width = FALL_WIDTH + (UPPER_REACH_WIDTH-FALL_WIDTH)*blend + 2.5*lip_pool
    depth = THROAT_DEPTH + (UPPER_REACH_DEPTH-THROAT_DEPTH)*blend + .28*lip_pool
    level = plateau(FALL_X)-.25 + .012*max(0, distance-4.5)
    return center, width, depth, level


def upper_depth_fraction(across):
    """A parabolic trough with a rounded center and gradually rising banks."""
    return 1-across**2


def upper_bed_profile(distance):
    center, width, depth, level = upper_reach(distance)
    erosion = clamp(distance/1.6)
    left = center-width*.5 + erosion*(.28*sin(distance*1.25) + .20*sin(distance*2.9))
    right = center+width*.5 + erosion*(.38*sin(distance*.89+.7) + .21*cos(distance*2.3))
    return center, left, right, depth, level


# Along-cliff positions, half widths, center heights, and depth offsets.
# Negative offsets project toward the river. Positive offsets cut back into the bluff.
BLUFF_FORMATIONS = ((-25.6, 4.5, .50, -.85), (-17.1, 5.4, .59, -1.40),
                    (-11.2, 2.2, .62, .79), (-7.1, 2.6, .65, -1.10),
                    (5.9, 2.5, .69, -1.65), (9.8, 2.1, .58, .92),
                    (14.0, 4.0, .69, -1.48), (20.2, 2.3, .64, .74),
                    (24.2, 4.6, .58, -1.33), (32.4, 5.2, .65, -.94))


def bluff_offset(x, height):
    offset = 0.0
    for center, width, middle, relief in BLUFF_FORMATIONS:
        section = (x-center)/width + .23*(height-middle)
        face = clamp((1-abs(section))/.55)
        level = clamp((1-abs(height-middle)/.60)/.48)
        offset += relief*face*level
    # Preserve the waterfall throat and the cave rim where separate meshes meet.
    return offset*clamp((abs(x)-CAVE_HALF_WIDTH)/1.15)


def terrain_point(u, v):
    x = -39 + 78*u
    distance = UPPER_REACH_LENGTH*v
    center, left, right, depth, level = upper_bed_profile(distance)
    bank_width = center-left if x < center else right-center
    across = abs(x-center)/bank_width
    width = right-left
    # Move the terrain rim with the bluff and feather that shift into the plateau.
    shore_clearance = clamp((across-1)*width/.9)
    rim = bluff_offset(x, 1)*clamp(1-distance/2.5)**2 * shore_clearance
    y = bank(x) + distance + rim
    trail = clamp((abs(y-trail_center(x))-1)/2)
    hills = .21*sin(x*.43 + y*.27) + .17*cos(y*.8-x*.11)
    lip = exp(-(distance/1.4)**2)
    dry_ground = plateau(x) + hills*trail*(1-lip)
    if across <= 1:
        bed = level - depth*upper_depth_fraction(across)
        return x, y, bed
    from_shore = (across-1)*bank_width
    blend = clamp(from_shore/.45)
    berm = .24*blend*(1-blend)
    shoulder = max(0, level+.24-dry_ground)*clamp((1.65-from_shore)/1.05)
    ground = level*(1-blend) + (dry_ground+shoulder)*blend + berm
    # Eroded pockets sit outside the active channel and retain water behind their rims.
    for pocket_x, pocket_distance, radius_x, radius_y in ((2.75, 1.45, .82, .72),
                                                           (-4.8, 1.65, .73, .72),
                                                           (3.05, 3.42, .72, .83)):
        radius = ((x-pocket_x)/radius_x)**2 + ((distance-pocket_distance)/radius_y)**2
        ground -= .29*clamp(1-radius)**2
    return x, y, ground


def near_upper_water(x, y, buffer):
    _, left, right, _, _ = upper_bed_profile(y-bank(x))
    return left-buffer < x < right+buffer


def cliff_relief(x, z, phase):
    """Project hard beds beside recesses in soil and fractured rock."""
    ledges = 0.0
    for index, (elevation, thickness) in enumerate(STRATA_BEDS):
        # Softer seams undercut the competent ledge above them.
        seam = (z-bed_height(x, elevation))/thickness
        recess = clamp(1-abs(seam)*.73)
        ledge = clamp(1-abs(seam-1.85)*.70)
        continuity = clamp(.42+.49*sin(x*.55+3.81*index+.58*cos(x*.93)+phase))
        continuity *= .60+.40*cos(1.18*x+index*.67)**2
        ledges += continuity*(.22*recess-.49*ledge)
    # Steep fractures offset the face in blocks without turning every bed into a ridge.
    fault = x + .42*z + .28*sin(z*1.1+x*.32)
    block = clamp((sin(fault*1.7 + .75*cos(x*.68) + phase)+.1)*2.7)
    fractured = 0.0
    for center, slope, throw in FAULTS:
        distance = x-center-slope*(z-4)-.071*sin(z*1.8)
        recess = clamp(1-abs(distance)/.45)
        shoulder = clamp(1-abs(distance-.57)/.81)
        fractured += abs(throw)*(.74*recess-.54*shoulder)
    return ledges + .29*(block-.5) + .12*sin(x*.66+z*.59) + fractured


def plateau_rim(terrain):
    """Return the actual vertices on the downstream edge of the plateau mesh."""
    return tuple(vertex.co.copy() for vertex in terrain.data.vertices[:PLATEAU_COLUMNS+1])


def sample_rim(rim, x):
    segment = max(0, min(len(rim)-2, bisect_right(rim, x, key=lambda point: point.x)-1))
    a, b = rim[segment:segment+2]
    return a.lerp(b, clamp((x-a.x)/(b.x-a.x)))


def build_terrain(soil, path, rock, dark, gravel, seed):
    fracture_phase = Random(seed ^ 0xCCA7).uniform(0, 2*pi) if seed else 0.0
    def terrain_material(point, _):
        x, y, _ = point
        width = 1.2 + .17*sin(1.7*x) + .08*sin(4.8*x)
        return int(abs(y-trail_center(x)) < width and x < -4.5)

    plateau_path = path.copy()
    plateau_path.name = "Upper river trail"
    def sampled_terrain(u, v):
        x = PLATEAU_X_STATIONS[round(u*PLATEAU_COLUMNS)]
        distance = PLATEAU_Y_STATIONS[round(v*PLATEAU_ROWS)]
        return terrain_point((x+39)/78, distance)

    plateau_mesh = surface("Plateau and uphill trail", PLATEAU_COLUMNS, PLATEAU_ROWS, sampled_terrain,
                           (soil, plateau_path), terrain_material)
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
        shore_offset = across+width
        for bar_x, length, height in ((-20, 4.8, .68), (8.5, 5.2, 1.04), (24, 3.65, .72)):
            cross = shore_offset-.61-.12*(x-bar_x)
            z += height*exp(-((x-bar_x)/length)**2-(cross/1.25)**2)
        return x, bank(x)+across, z

    bed = surface("Deep riverbed and gradual gravel entry", 220, 116, riverbed, (gravel,))
    bed["channel_width_m"] = RIVER_WIDTH
    bed["channel_depth_m"] = RIVER_DEPTH
    moisture = bed.data.color_attributes.new(name="Shore gravel tint", type="FLOAT_COLOR", domain="POINT")
    for vertex, sample in zip(bed.data.vertices, moisture.data):
        x, y, z = vertex.co
        shore_distance = abs(y-outer_bank(x))
        patch = .54+.26*sin(x*.87+y*1.9)+.18*cos(2.7*x-y*.8)
        wet = exp(-4.9*abs(z-RIVER_SURFACE_Z))*exp(-.52*shore_distance)
        loam = clamp((shore_distance-1.4)/3.7)*patch
        sample.color = (1-.33*wet-.14*loam, 1-.27*wet-.025*loam,
                        1-.18*wet-.20*loam, 1)
    bed.data.color_attributes.active_color = moisture
    tint_surface(gravel, moisture.name)

    rim_points = plateau_rim(plateau_mesh)
    _, _, _, lip_level = upper_reach(0)
    cliffs = []
    for index, (left, right) in enumerate(((-39, -CAVE_HALF_WIDTH),
                                           (-CAVE_HALF_WIDTH, CAVE_HALF_WIDTH),
                                           (CAVE_HALF_WIDTH, 39))):
        # Each cliff crown segment corresponds to a plateau edge segment.
        stations = [float(point.x) for point in rim_points if left <= point.x <= right]
        columns = len(stations)-1
        rows = CLIFF_ROWS if index == 1 else CLIFF_ROWS+JAMB_ROWS
        if index == 1:
            cave_stations = stations

        def cliff(u, v):
            x = stations[round(u*columns)]
            low = arch(x) if index == 1 else CAVE_FLOOR
            _, rim_y, top = sample_rim(rim_points, x)
            if index == 1:
                z = low+(top-low)*v
            else:
                # The upper part of each side shares the same row heights as the arch.
                split = min(CAVE_FLOOR+1.1, low+.86*(top-low))
                row = round(v*rows)
                z = (low+(split-low)*row/JAMB_ROWS if row <= JAMB_ROWS else
                     split+(top-split)*(row-JAMB_ROWS)/CLIFF_ROWS)
                v = (z-low)/(top-low) if top > low else v
            ledge = cliff_relief(x, z, fracture_phase)
            ledge *= clamp((top-z)*2.0) * clamp((z-low)*2.0)
            ledge *= clamp(abs(abs(x)-CAVE_HALF_WIDTH)*1.8)
            body = bluff_offset(x, v)
            rim = (rim_y-bank(x))*v
            face = (body-bluff_offset(x, 1)*v)*clamp(v*3.3)
            # Carry the carved water outlet into the rock and fade before the cave vault.
            throat = abs(x-FALL_X) < FALL_WIDTH*.5
            recess = .60*clamp((lip_level-top)/THROAT_DEPTH)*sin(pi*v)**2 if throat else 0
            face = max(face, -.28-1.6*clamp((z-CAVE_FLOOR-1.75)/1.35))
            return x, bank(x)+rim+face+ledge+recess, z

        cliffs.append(surface(f"Stratified cliff {index+1}", columns, rows, cliff, (rock,)))

    def shelf(u, v):
        x = -39 + 78*u
        edge = 2.30 + .32*sin(.47*x) + .17*sin(1.18*x)
        z = CAVE_FLOOR + .12*clamp(abs(x)/12)
        return x, bank(x)-edge*(1-v), z

    surface("Walkable ledge to cave", 225, 10, shelf, (path, rock),
            lambda _, index: int(index//225 == 0))
    def ledge_face(u, v):
        x, y, z = shelf(u, 0)
        elevation = -.62+(z+.62)*v
        return x, y + .80*sin(pi*v)*cliff_relief(x, elevation, fracture_phase), elevation

    surface("Ledge rock below the trail", 225, 8, ledge_face, (rock,))

    # Close the wall below the short vertical jambs of the opening.
    for side in (-1, 1):
        x = side*CAVE_HALF_WIDTH
        surface(f"Cave jamb {side}", 1, 12,
                lambda u, v: (x, bank(x)+1.4*u, CAVE_FLOOR+1.1*v), (rock,))

    def cave_section(u, v):
        front_x = cave_stations[round((1-u)*(len(cave_stations)-1))]
        angle = acos(front_x/CAVE_HALF_WIDTH)
        x = front_x*(1-.43*v) + .95*v
        z = CAVE_FLOOR + 1.1 + (arch(front_x)-CAVE_FLOOR-1.1)*(1-.20*v)
        z += .19*sin(angle*5+v*18)*sin(pi*v)
        return x, bank(x)+12*v, z

    surface("Cave vault", len(cave_stations)-1, 36, cave_section, (dark,))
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
        x, y, ceiling = cave_section(1-u, 1)
        return x, y, CAVE_FLOOR + v*(ceiling-CAVE_FLOOR)
    surface("Cave back wall", len(cave_stations)-1, 12, back_wall, (dark,))
    return riverbed, bed, plateau_mesh, cliffs


def weld_cliff_to_plateau(plateau, attachments):
    """Share edge vertices while keeping the per-corner cliff UVs."""
    bpy.ops.object.select_all(action="DESELECT")
    for obj in (plateau, *attachments):
        if obj != plateau:
            color = obj.data.color_attributes.new(name="Damp bank tint", type="FLOAT_COLOR",
                                                   domain="POINT")
            for sample in color.data:
                sample.color = (1, 1, 1, 1)
        obj.select_set(True)
    bpy.context.view_layer.objects.active = plateau
    bpy.ops.object.join()
    mesh = bmesh.new()
    mesh.from_mesh(plateau.data)
    boundary = [vertex for vertex in mesh.verts if vertex.is_boundary]
    bmesh.ops.remove_doubles(mesh, verts=boundary, dist=.00002)
    mesh.normal_update()
    mesh.to_mesh(plateau.data)
    mesh.free()
    plateau.data.update()
    plateau.data.color_attributes.active_color = plateau.data.color_attributes["Damp bank tint"]


def water_opacity(depth):
    """Bake a vertical-path approximation for renderers without scene depth."""
    return 1-.97*exp(-2.8*max(0, depth))


def configure_water_preview(material):
    """Use the exported opacity as the loss of transmission in Blender."""
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = nodes.get("Principled BSDF")
    alpha = shader.inputs["Alpha"]
    opacity = alpha.links[0].from_socket
    links.remove(alpha.links[0])
    transmission = shader.inputs["Transmission Weight"]
    clear = nodes.new("ShaderNodeMath")
    clear.operation = "SUBTRACT"
    clear.inputs[0].default_value = 1
    links.new(opacity, clear.inputs[1])
    if transmission.is_linked:
        clear_runs = nodes.new("ShaderNodeMath")
        clear_runs.operation = "MULTIPLY"
        links.new(transmission.links[0].from_socket, clear_runs.inputs[0])
        links.new(clear.outputs[0], clear_runs.inputs[1])
        links.new(clear_runs.outputs[0], transmission)
    else:
        links.new(clear.outputs[0], transmission)


def build_water(seed, bed, plateau_mesh, cliffs, river_drop=False):
    water = material("Deep teal water", (.018, .075, .076), .18, 3.8,
                     (.05, .165, .16), (.70, 2.5, 1))
    shader = water.node_tree.nodes.get("Principled BSDF")
    water.use_backface_culling = True
    shader.inputs["IOR"].default_value = 1.333

    tint_node = water.node_tree.nodes.new("ShaderNodeVertexColor")
    tint_node.layer_name = "Water depth tint"
    water.node_tree.links.new(tint_node.outputs["Color"], shader.inputs["Base Color"])
    water.node_tree.links.new(tint_node.outputs["Alpha"], shader.inputs["Alpha"])

    def central_channel(x, y):
        return .30 < (bank(x)-y)/river_width(x) < .70

    river, depths = add_river_surface(bed, RIVER_SURFACE_Z, central_channel, water)
    river["width_m"] = RIVER_WIDTH
    river["width_range_m"] = [RIVER_WIDTH-1.56, RIVER_WIDTH+1.56]
    river.data.attributes.new(name="_FLOW_SPEED", type="FLOAT", domain="POINT")
    tint = river.data.color_attributes.new(name="Water depth tint", type="FLOAT_COLOR", domain="POINT")
    downstream_flow = river.data.attributes["_FLOW_SPEED"]
    for vertex, depth, sample, flow in zip(river.data.vertices, depths, tint.data, downstream_flow.data):
        x, y, _ = vertex.co
        across = clamp((bank(x)-y)/river_width(x))
        shallow = (1-clamp(depth/1.35))**1.6
        variation = .004*sin(1.3*y+.41*x)
        impact = exp(-((x-FALL_X-2)/5)**2-((across-.25)/.16)**2)
        flow.value = (.92+.70*impact)*sin(pi*across)**.65*clamp(depth/.42)
        sample.color = (.025+.090*shallow+variation, .061+.068*shallow+variation,
                        .078+.037*shallow+variation, water_opacity(depth))
    river.data.color_attributes.active_color = tint
    river["direction_blender"] = [1.0, 0.0, 0.0]
    river["flow_speed_units"] = "m/s"
    # Carry the thick falling sheet upstream so its join sits on level water.
    columns, falling_rows, approach_rows = 96, 80, 12
    rows = falling_rows + approach_rows
    upper_rows = 140
    join_distance = 0 if river_drop else .90
    drop_rows = falling_rows if river_drop else 0

    plateau_data = plateau_mesh.data
    plateau_data.calc_loop_triangles()
    plateau_bvh = BVHTree.FromPolygons([vertex.co for vertex in plateau_data.vertices],
                                      [tuple(face.vertices) for face in plateau_data.loop_triangles],
                                      all_triangles=True)

    def sample_upper_bed(x, distance, level):
        # Probe slightly inside the last row so the ray stays within the terrain mesh.
        y = bank(x)+min(distance, UPPER_REACH_LENGTH-.006)
        hit = plateau_bvh.ray_cast((x, y, level+4), (0, 0, -1))[0]
        return hit.z if hit is not None else None

    @lru_cache(maxsize=None)
    def upper_section(distance):
        center, nominal_width, depth, level = upper_reach(distance)
        left = center-nominal_width*.5
        right = center+nominal_width*.5
        if distance > 0:
            bed_left, bed_right = section_shores(
                lambda x: sample_upper_bed(x, distance, level), center, nominal_width, level)
            weight = clamp(distance/.55)
            left += (bed_left-left)*weight
            right += (bed_right-right)*weight
        return left, right, depth, level

    bank_tint = plateau_data.color_attributes.new(name="Damp bank tint", type="FLOAT_COLOR",
                                                   domain="POINT")
    for index, vertex in enumerate(plateau_data.vertices):
        x, y, z = vertex.co
        distance = UPPER_REACH_LENGTH*PLATEAU_Y_STATIONS[index//(PLATEAU_COLUMNS+1)]
        left, right, _, level = upper_section(round(distance, 8))
        bank_distance = min(abs(x-left), abs(x-right))
        band = .76 + .16*sin(x*4.1+y*1.7) + .10*cos(y*5.2-x*3.2)
        wet = (1-clamp(bank_distance/band))*(1-clamp(max(0, z-level)/.42))
        wet = wet*wet*(3-2*wet)
        bank_tint.data[index].color = (1-.41*wet, 1-.36*wet, 1-.27*wet, 1)
    plateau_data.color_attributes.active_color = bank_tint

    for bank_material in plateau_data.materials:
        tint_surface(bank_material, bank_tint.name)

    rim = plateau_rim(plateau_mesh)
    lip_center, lip_width, _, lip_level = upper_reach(0)

    def lip_bank_edge(direction):
        shore = lip_center+direction*lip_width*.5
        # Extend across the wet shoreline and bury the edge in the rock.
        # Keep a little lateral overlap after the crown crosses the waterline.
        for step in range(1, 26):
            offset = LIP_BANK_OVERLAP_M*step/25
            x = shore+direction*offset
            if sample_rim(rim, x).z >= lip_level+.08:
                return shore+direction*max(.36, offset+.10)
        return shore+direction*LIP_BANK_OVERLAP_M

    lip_edges = (lip_bank_edge(-1), lip_bank_edge(1))

    @lru_cache(maxsize=None)
    def upper_mesh_section(distance):
        left, right, _, level = upper_section(distance)
        if distance == 0:
            return *lip_edges, level

        def buried_edge(shore, direction):
            best_x, best_height = shore, level
            for step in range(1, 25):
                x = shore+direction*UPPER_BANK_OVERLAP_M*step/24
                height = sample_upper_bed(x, distance, level)
                if height is not None and height > best_height:
                    best_x, best_height = x, height
                    if height >= level+.045:
                        break
            return best_x

        edges = (buried_edge(left, -1), buried_edge(right, 1))
        blend = clamp(distance/.70)
        blend = blend*blend*(3-2*blend)
        return (*(start+(end-start)*blend for start, end in zip(lip_edges, edges)), level)

    def falling_bank_offset(u, t):
        # Hold the overlap through the crest, then let it taper away downstream.
        left, right = lip_edges
        x = left+(right-left)*u
        nominal_x = lip_center+lip_width*(u-.5)
        fade = clamp((.55-t)/.44)
        return (x-nominal_x)*fade*fade*(3-2*fade)

    def approach(u, distance):
        left, right, level = upper_mesh_section(round(distance, 8))
        x = left+(right-left)*u
        return x, bank(x)+distance, level

    def depth_at(x, distance, level):
        sample = sample_upper_bed(x, distance, level)
        return max(0, level-sample) if sample is not None else 0

    def upper_water_tint(depth):
        deep = clamp(depth/1.45)
        shallow = 1-deep*deep*(3-2*deep)
        return (.018+.107*shallow, .075+.061*shallow, .076+.018*shallow)

    landing_y = bank(FALL_X) - 3.65
    fall_time = sqrt(2*(lip_level-.026)/GRAVITY)

    lip_bed = [sample_rim(rim, approach(i/columns, 0)[0]) for i in range(columns+1)]
    lip_depths = [max(0, lip_level-point.z) for point in lip_bed]
    cliff_surface = collider_tree(cliffs)

    def curtain_bow(u):
        return CURTAIN_BOW_M*upper_depth_fraction(2*u-1)

    def launch_speed_at(x, u):
        return (bank(x)-landing_y+curtain_bow(u))/fall_time

    lip_speeds = [launch_speed_at(point.x, i/columns) for i, point in enumerate(lip_bed)]

    def falling_thickness(column, t):
        # At the lip, the underside must match the measured rock cross-section.
        # In the free fall, widen the underside into the flanks so each side
        # spans the falling body instead of tapering immediately to a thin edge.
        toward_center = clamp(t/.14)
        toward_center = toward_center*toward_center*(3-2*toward_center)
        middle = columns/2
        across = (column-middle)/middle
        sample = column - across**7 * middle*.46*toward_center
        first = min(columns-1, int(sample))
        weight = sample-first
        depth = lip_depths[first]*(1-weight) + lip_depths[first+1]*weight
        # Approximate flow conservation along each strip as gravity increases speed.
        launch_speed = lip_speeds[column]
        speed = sqrt(launch_speed**2+(GRAVITY*fall_time*t)**2)
        return max(.018, depth*launch_speed/speed)

    def drop_back(column, point, inward, t):
        rock = lip_bed[column]
        if t <= 0:
            return Vector((point.x, rock.y, min(point.z-.018, rock.z)))
        thickness = falling_thickness(column, t)
        back = point+inward*thickness
        # Round the underside shoulders while keeping the visible front lip fixed.
        across = 2*column/columns-1
        back.x -= across**9*.12*clamp((thickness-.018)/.60)
        path = back-point
        # Stop against the actual cliff along the section, with a small overlap
        # so neither mesh can leave a visible slit where the surfaces meet.
        direction = path.normalized()
        hit, normal, _, distance = cliff_surface.ray_cast(point, direction, path.length)
        if hit is not None and normal.dot(direction) < 0 and distance+.012 < path.length:
            return hit+direction*.012
        return back

    def approach_back(point, distance):
        bed_z = sample_upper_bed(point.x, distance, point.z)
        burial = UPPER_BED_OVERLAP_M*clamp(distance/.70)
        underside = min(point.z-.018, bed_z-burial) if bed_z is not None else point.z-.018
        return Vector((point.x, point.y, underside))

    def feeder(u, v):
        row = v*(upper_rows+drop_rows)
        if row < drop_rows:
            _, lip_y, z = approach(u, 0)
            fraction = 1-row/drop_rows
            x = lip_center+lip_width*(u-.5)+falling_bank_offset(u, fraction)
            landing = landing_y-curtain_bow(u)
            return x, lip_y+(landing-lip_y)*fraction, z-.5*GRAVITY*(fall_time*fraction)**2
        distance = join_distance+(UPPER_REACH_LENGTH-join_distance)*(row-drop_rows)/upper_rows
        return approach(u, distance)

    feeder_water = water.copy()
    add_open_water_ripples(river, seed)
    feeder_shader = feeder_water.node_tree.nodes.get("Principled BSDF")
    upstream_tint = feeder_shader.inputs["Base Color"].links[0].from_node
    upstream_tint.layer_name = "Upper water depth tint"
    feeder_nodes, feeder_links = feeder_water.node_tree.nodes, feeder_water.node_tree.links
    depth = feeder_nodes.new("ShaderNodeAttribute")
    depth.attribute_name = "_WATER_DEPTH"
    ripple = feeder_nodes.new("ShaderNodeMapRange")
    ripple.interpolation_type = "SMOOTHSTEP"
    ripple.inputs["From Max"].default_value = .80
    ripple.inputs["To Min"].default_value = .065
    ripple.inputs["To Max"].default_value = .23
    bump = feeder_shader.inputs["Normal"].links[0].from_node
    feeder_links.new(depth.outputs["Fac"], ripple.inputs["Value"])
    feeder_links.new(ripple.outputs["Result"], bump.inputs["Strength"])

    upstream = surface("Fern Upper River", columns, upper_rows+drop_rows, feeder, (feeder_water,))
    upstream["nominal_width_m"] = UPPER_REACH_WIDTH
    upstream["nominal_depth_m"] = UPPER_REACH_DEPTH
    upstream["outlet_depth_m"] = THROAT_DEPTH
    upstream["flows_into"] = river.name if river_drop else "Waterfall curtain"
    upstream["direction_blender"] = [0.0, -1.0, 0.0]
    rng = Random(seed ^ 427)
    front_count = len(upstream.data.vertices)
    if river_drop:
        def back_at(row, column, point, inward):
            if row <= drop_rows:
                return drop_back(column, point, inward, 1-row/drop_rows)
            distance = UPPER_REACH_LENGTH*(row-drop_rows)/upper_rows
            return approach_back(point, distance)

        front_count = add_water_body(upstream, columns, back_at)
        upstream["drop_center_thickness_at_lip_m"] = lip_depths[columns//2]

    launch_speed = (bank(FALL_X)-landing_y+curtain_bow(.5))/fall_time
    # Depth and speed both use the parabolic profile, whose squared mean is 8/15.
    discharge_factor = 8/15
    discharge = launch_speed*discharge_factor*FALL_WIDTH*THROAT_DEPTH
    upstream.data.attributes.new(name="_FLOW_SPEED", type="FLOAT", domain="POINT")
    upstream.data.attributes.new(name="_WATER_DEPTH", type="FLOAT", domain="POINT")
    if not river_drop:
        upstream.data.attributes.new(name="_WATER_AERATION", type="FLOAT", domain="POINT")
        upstream.data.attributes.new(name="_WATER_CREST", type="FLOAT", domain="POINT")
    upper_colors = upstream.data.color_attributes.new(name="Upper water depth tint", type="FLOAT_COLOR",
                                                      domain="POINT")
    current = upstream.data.attributes["_FLOW_SPEED"]
    depth_field = upstream.data.attributes["_WATER_DEPTH"]
    for index, sample in enumerate(current.data):
        original = index % front_count
        row, column = divmod(original, columns+1)
        if row < drop_rows:
            depth = lip_depths[column]
            depth_field.data[index].value = depth
            sheet_depth = (upstream.data.vertices[original].co
                           - upstream.data.vertices[original+front_count].co).length
            upper_colors.data[index].color = (*upper_water_tint(depth), water_opacity(sheet_depth))
            # Open-air speed combines the horizontal launch and vertical acceleration.
            u = column/columns
            horizontal = (approach(u, 0)[1]-landing_y+curtain_bow(u))/fall_time
            elapsed = fall_time*(1-row/drop_rows)
            sample.value = sqrt(horizontal**2+(GRAVITY*elapsed)**2)
            continue
        distance = join_distance+(UPPER_REACH_LENGTH-join_distance)*(row-drop_rows)/upper_rows
        left, right, depth, level = upper_section(round(distance, 8))
        across = abs(2*column/columns-1)
        local_depth = depth_at(upstream.data.vertices[original].co.x, distance, level)
        depth_field.data[index].value = local_depth
        upper_colors.data[index].color = (*upper_water_tint(local_depth), water_opacity(local_depth))
        sample.value = discharge/(discharge_factor*(right-left)*depth)*upper_depth_fraction(across)*clamp(local_depth/.42)
    upstream.data.color_attributes.active_color = upper_colors
    upstream["flow_speed_units"] = "m/s"
    upstream["discharge_m3_s"] = discharge
    river["receives_from"] = upstream.name if river_drop else "Waterfall curtain"
    spray_sources = []
    for column in range(3, columns-2):
        u = column/columns
        point = approach(u, 0)
        speed = (point[1]-landing_y+curtain_bow(u))/fall_time
        spray_sources.append((point, speed))
    if river_drop:
        upstream["gravity_m_s2"] = GRAVITY
        upstream["fall_mode"] = "continuous river surface"
        return river, feeder_water, spray_sources

    def curtain(u, v):
        row = v*rows
        if row >= falling_rows:
            return approach(u, join_distance*(row-falling_rows)/approach_rows)
        t = 1-row/falling_rows
        swell = sin(pi*t)
        edge = abs(2*u-1)**5
        cross = (u-.5) * FALL_WIDTH * (1-.045*swell+.035*t)
        cross += edge*t*(.075*sin(33*t+8*u) + .045*sin(75*t-18*u))
        x = FALL_X + cross + falling_bank_offset(u, t)
        # A broad sheet accelerates from the lip, with uneven ridges in its face.
        ridge = .049*sin(43*u+7*t+2*sin(6*t+9*u))
        ridge += .025*sin(107*u-15*t+3*sin(19*u+t*4)) + .105*sin(16*u+8*t)
        lip_z = lip_level
        elapsed = fall_time*t
        lateral_speed = launch_speed_at(x, u)
        y = bank(x) - lateral_speed*elapsed + ridge*t
        z = lip_z - .5*GRAVITY*elapsed**2
        return x, y, z

    def curtain_back(row, column, point, inward):
        if row <= falling_rows:
            return drop_back(column, point, inward, 1-row/falling_rows)
        distance = join_distance*(row-falling_rows)/approach_rows
        return approach_back(point, distance)

    waterfall = surface("Waterfall curtain", columns, rows, curtain, (feeder_water,))
    curtain_front_count = add_water_body(waterfall, columns, curtain_back, open_upstream=True)
    waterfall["drop_center_thickness_at_lip_m"] = lip_depths[columns//2]
    waterfall["lip_width_m"] = FALL_WIDTH
    waterfall["curtain_bow_m"] = CURTAIN_BOW_M
    waterfall["upstream_approach_m"] = join_distance
    waterfall["gravity_m_s2"] = GRAVITY
    waterfall["receives_from"] = upstream.name
    waterfall["flows_into"] = river.name
    waterfall.data.attributes.new(name="_WATER_DEPTH", type="FLOAT", domain="POINT")
    waterfall.data.attributes.new(name="_WATER_AERATION", type="FLOAT", domain="POINT")
    waterfall.data.attributes.new(name="_WATER_CREST", type="FLOAT", domain="POINT")
    tint = waterfall.data.color_attributes.new(name="Upper water depth tint", type="FLOAT_COLOR",
                                               domain="POINT")
    curtain_depth = waterfall.data.attributes["_WATER_DEPTH"]
    curtain_aeration = waterfall.data.attributes["_WATER_AERATION"]
    curtain_crest = waterfall.data.attributes["_WATER_CREST"]
    for index, sample in enumerate(tint.data):
        original = index % curtain_front_count
        row, column = divmod(original, columns+1)
        u = column/columns
        t = max(0.0, 1-row/falling_rows)
        approach_blend = clamp((row-falling_rows)/approach_rows)
        surge = .16*sin(22*u+7*t) + .12*cos(54*u-3*t+sin(11*t))
        surge += .07*sin(107*u+16*t)
        air = clamp(.23 + .59*t + surge*(.35+.65*t) + .16*t**5)
        whitewater = (.16+.82*air, .29+.69*air, .32+.66*air)
        point = waterfall.data.vertices[original].co
        distance = approach_blend*join_distance
        depth = depth_at(point.x, distance, point.z) if approach_blend else lip_depths[column]
        curtain_depth.data[index].value = depth
        # Start aerating just past the crest so the level join remains clear water.
        fraction = clamp(t/.47)
        opacity = fraction*fraction*(3-2*fraction)
        curtain_aeration.data[index].value = opacity
        crest = clamp((1-approach_blend)*1.7)*(1-clamp(t/.40))
        curtain_crest.data[index].value = crest*crest*(3-2*crest)
        clearwater = upper_water_tint(depth)
        # The optical path thins with the same profile as the falling geometry.
        optical_depth = (point-waterfall.data.vertices[original+curtain_front_count].co).length if t else depth
        coverage = water_opacity(optical_depth)
        coverage += (1-coverage)*opacity*air*.72
        sample.color = (*(a+(b-a)*opacity for a,b in zip(clearwater, whitewater)), coverage)
    waterfall.data.color_attributes.active_color = tint

    foam = material("Scattered whitewater", (.72, .83, .80), .38)
    foam_nodes, foam_links = foam.node_tree.nodes, foam.node_tree.links
    foam_shader = foam_nodes.get("Principled BSDF")
    foam_tint = foam_nodes.new("ShaderNodeVertexColor")
    foam_tint.layer_name = "Foam coverage"
    foam_links.new(foam_tint.outputs["Color"], foam_shader.inputs["Base Color"])
    foam_links.new(foam_tint.outputs["Alpha"], foam_shader.inputs["Alpha"])
    for patch in range(91):
        downstream = rng.random()**2
        across = rng.uniform(-1.85, 1.85)
        x = FALL_X + across + 6.3*downstream
        y = landing_y-curtain_bow(.5+across/FALL_WIDTH) + rng.uniform(-1, 1)*(.48+.90*downstream) - .19*sin(downstream*pi)
        length = rng.uniform(.065, .56)*(1+.35*downstream)
        width = rng.uniform(.019, .16)*(1-.55*downstream)
        phase = rng.uniform(0, 2*pi)

        def fragment(u, v):
            angle = 2*pi*u
            rim = v*(1+.24*sin(3*angle+phase)+.16*sin(7*angle-phase))
            return (x+length*rim*cos(angle),
                    y+width*rim*sin(angle)+.16*rim*cos(angle)*sin(phase),
                    .026+.002*(patch % 7))

        wash = surface(f"Whitewater foam {patch+1:02}", 14, 3,
                       lambda u, v: fragment(u, 1-v*.99), (foam,))
        coverage = wash.data.color_attributes.new(name="Foam coverage", type="FLOAT_COLOR", domain="POINT")
        for index, sample in enumerate(coverage.data):
            row, column = divmod(index, 15)
            edge = (0, .66, .92, .78)[row]
            breakup = .67+.32*sin(column*.42*2*pi+phase)
            opacity = edge*breakup*(1-.63*downstream)
            sample.color = (.69+.21*breakup, .79+.13*breakup, .78+.14*breakup, opacity)
        wash.data.color_attributes.active_color = coverage
    return river, feeder_water, spray_sources


def animate_waterfall(material):
    """Advect fine whitewater down the surface in the Blender preview."""
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = nodes.get("Principled BSDF")
    color = shader.inputs["Base Color"].links[0].from_socket
    river_ripples = shader.inputs["Normal"].links[0].from_socket
    river_bump = river_ripples.node
    original_strength = river_bump.inputs["Strength"].links[0].from_socket
    crest = nodes.new("ShaderNodeAttribute")
    crest.attribute_name = "_WATER_CREST"
    smooth_water = nodes.new("ShaderNodeMath")
    smooth_water.operation = "MULTIPLY_ADD"
    smooth_water.inputs[1].default_value = -.56
    smooth_water.inputs[2].default_value = 1
    links.new(crest.outputs["Fac"], smooth_water.inputs[0])
    crest_ripples = nodes.new("ShaderNodeMath")
    crest_ripples.operation = "MULTIPLY"
    links.new(original_strength, crest_ripples.inputs[0])
    links.new(smooth_water.outputs[0], crest_ripples.inputs[1])
    links.new(crest_ripples.outputs[0], river_bump.inputs["Strength"])
    aeration_mask = nodes.new("ShaderNodeAttribute")
    aeration_mask.attribute_name = "_WATER_AERATION"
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
    foam_pattern = nodes.new("ShaderNodeMapRange")
    foam_pattern.label = "Clear runs between drifting foam"
    foam_pattern.interpolation_type = "SMOOTHSTEP"
    foam_pattern.inputs["From Min"].default_value = .37
    foam_pattern.inputs["From Max"].default_value = .68
    foam_pattern.inputs["To Max"].default_value = .84
    links.new(noise.outputs["Fac"], foam_pattern.inputs["Value"])
    foam = nodes.new("ShaderNodeMath")
    foam.operation = "MULTIPLY"
    links.new(foam_pattern.outputs["Result"], foam.inputs[0])
    links.new(aeration_mask.outputs["Fac"], foam.inputs[1])

    tint = nodes.new("ShaderNodeMixRGB")
    links.new(foam.outputs[0], tint.inputs[0])
    links.new(color, tint.inputs[1])
    tint.inputs[2].default_value = (.91, .96, .95, 1)
    links.new(tint.outputs[0], shader.inputs["Base Color"])

    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Distance"].default_value = .023
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(foam.outputs[0], bump.inputs["Strength"])
    links.new(river_ripples, bump.inputs["Normal"])
    links.new(bump.outputs["Normal"], shader.inputs["Normal"])

    # Start with river values on the approach and let aerated patches scatter light.
    for name, river_value, clear_bias, foam_bias in (
        ("Transmission Weight", .62, .16, -.65),
        ("Roughness", .18, -.125, .30),
    ):
        clear = nodes.new("ShaderNodeMath")
        clear.operation = "MULTIPLY_ADD"
        links.new(aeration_mask.outputs["Fac"], clear.inputs[0])
        clear.inputs[1].default_value = clear_bias
        clear.inputs[2].default_value = river_value
        scatter = nodes.new("ShaderNodeMath")
        scatter.operation = "MULTIPLY_ADD"
        links.new(foam.outputs[0], scatter.inputs[0])
        scatter.inputs[1].default_value = foam_bias
        links.new(clear.outputs[0], scatter.inputs[2])
        links.new(scatter.outputs[0], shader.inputs[name])

def mist():
    bpy.ops.mesh.primitive_cube_add(size=2, location=(FALL_X+.33, bank(FALL_X)-4.18, 1.14))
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


def dress(riverbed, seed):
    rng = Random(seed ^ 20261129)
    trees = [load_mesh(name) for name in (
        "deciduous/silver-birch/silver-birch.glb",
        "conifers/norway-spruce/norway-spruce.glb",
    )]
    stone = load_mesh("rocks/granite-rocks/granite-cobble.glb")
    slab = load_mesh("rocks/granite-rocks/granite-slab.glb")
    bank_grass = load_mesh("grasses/woodland-grass-cards/woodland-grass-bank.glb")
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
        if near_upper_water(x, y, .72) or (x < -3 and abs(y-trail_center(x)) < 1.9):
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
        instance("Waterworn cobble", stone, x, y, z-.061*size, (size*1.2, size, size*.65))

    talus = Random(seed ^ 1307)
    for center_x in (-28, -19, -11, 7.2, 12.4, 18.7, 27.6, 35):
        for _ in range(talus.randint(4, 9)):
            x = center_x+talus.uniform(-1.8, 1.8)
            y = bank(x)-talus.uniform(2.95, 4.25)
            z = riverbed((x+41)/82, 1+(y-bank(x))/(river_width(x)+16))[2]
            size = talus.uniform(.55, 1.65)
            instance("Fallen cliff slab", slab, x, y, z+.38, (size, size*.85, size*.76))

    for _ in range(460):
        x = rng.uniform(-37, 37)
        if rng.random() < .52:
            y = outer_bank(x)-rng.uniform(.7, 5.8)
            z = riverbed((x+41)/82, 1+(y-bank(x))/(river_width(x)+16))[2]
        else:
            y = bank(x)+rng.uniform(.45, 8)
            if near_upper_water(x, y, .58) or (x < -3 and abs(y-trail_center(x)) < 1.55):
                continue
            z = terrain_point((x+39)/78, (y-bank(x))/28)[2]
        patch = .56+.29*sin(x*.60+y*.92)*cos(x*.33-y*.53)
        if rng.random() > patch:
            continue
        size = rng.uniform(.55, 1.35)
        instance("Understory", grass if rng.random() < .72 else fern, x, y, z-.035, (size,)*3)

    edges = Random(seed ^ 0x4642)
    for center in (-29, -17, -9, 3.5, 9.8, 15.1, 23.2, 29.7):
        for _ in range(15):
            x = center+edges.uniform(-2.3, 2.3)
            y = outer_bank(x)-edges.uniform(.65, 2.6)
            z = riverbed((x+41)/82, 1+(y-bank(x))/(river_width(x)+16))[2]
            if z < .11:
                continue
            size = edges.uniform(.56, 1.26)
            instance("Shore grass patch", bank_grass, x, y, z-.033, (size, size, size))
    impact_rock = load_mesh("rocks/granite-rocks/granite-boulder.glb")
    bottom = min(v.co.z for v in impact_rock.vertices)
    rock_height = max(v.co.z for v in impact_rock.vertices)-bottom
    for x, distance, size in ((10.3, 2.35, 1.01), (10.0, 2.19, 1.24), (11.9, 2.08, 1.06),
                              (12.3, 1.96, 1.22), (11.88, 2.41, .91)):
        y = outer_bank(x)-distance
        z = riverbed((x+41)/82, 1+(y-bank(x))/(river_width(x)+16))[2]
        instance("Shore grass patch", bank_grass, x, y, z-.025, (size,)*3)

    for x, distance, size in ((-4.2, 2.82, 2.15), (1.12, 2.90, 1.95), (3.05, 3.14, 1.1),
                              (8.0, 1.28, 1.26), (10.1, 1.11, 1.15), (11.1, .73, .89)):
        y = bank(x)-distance if x < 4 else outer_bank(x)-distance
        z = riverbed((x+41)/82, 1+(y-bank(x))/(river_width(x)+16))[2]
        if x < 4:
            # Extend from the bed to the surface so only the crest breaks the water.
            stretch = (RIVER_SURFACE_Z+.18-z)/rock_height
            instance("Impact boulder", impact_rock, x, y, z-bottom*stretch-.035,
                     (size, size*.78, stretch))
        else:
            instance("Shore gravel slab", slab, x, y, z-.09*size, (size, size*.78, size*.84))


def setup_camera(name, location, target, lens):
    camera = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    bpy.context.collection.objects.link(camera)
    camera.location = location
    camera.rotation_euler = (Vector(target)-camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.lens = lens
    return camera


def build(output_dir, *, seed=0, glb=False, render=False, river_drop=False):
    """Generate Fern Falls in Blender and return the resulting scene.

    This resets the current Blender scene. The seed varies fractured rock,
    materials, vegetation, and spray within the authored river layout.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene["fern_falls_seed"] = str(seed)
    soil = material("Plateau meadow", (.067, .096, .030), .89, 2.1, (.24, .30, .09))
    path = material("Worn footpath", (.18, .134, .083), .92, 4.4, (.40, .32, .22))
    rock = material("Layered siltstone and exposed soil", (.13, .105, .076), .84)
    add_cliff_texture(rock, seed, waterfall_x=FALL_X)
    dark = material("Damp cave walls", (.039, .038, .033), .77, 2.3,
                    (.18, .16, .125), (.51, .74, 1.8))
    gravel = material("Shore and river gravel", (.11, .104, .079), .84, 6.9,
                      (.31, .28, .222))
    riverbed, bed, plateau_mesh, cliffs = build_terrain(soil, path, rock, dark, gravel, seed)
    river, feeder_water, spray_sources = build_water(seed, bed, plateau_mesh, cliffs, river_drop)
    pooled_water = material("Still pooled water", (.23, .35, .30), .12)
    pool_shader = pooled_water.node_tree.nodes.get("Principled BSDF")
    pool_shader.inputs["Transmission Weight"].default_value = .84
    pool_shader.inputs["IOR"].default_value = 1.333
    add_terrain_pools(plateau_mesh, lambda x, y: near_upper_water(x, y, 0),
                      pooled_water, "Plateau spill-level pools")
    add_terrain_pools(bed, lambda x, y: outer_bank(x) <= y <= bank(x),
                      pooled_water, "Riverbank spill-level pools")
    dress(riverbed, seed)
    add_cliff_vines(cliffs, bank, CAVE_FLOOR+2.35, seed)

    def bed_surface(x, y):
        return riverbed((x+41)/82, 1+(y-bank(x))/(river_width(x)+16))[2]

    river_plants = populate_river_plants(bed_surface, bank, river_width, FALL_X, RIVER_SURFACE_Z, seed)
    river["fern_falls_seed"] = str(seed)
    weld_cliff_to_plateau(plateau_mesh, [*cliffs, bpy.data.objects["Cave vault"]])
    if glb:
        bpy.ops.export_scene.gltf(filepath=str(output_dir/"fern-falls.glb"),
                                  export_format="GLB", export_extras=True, export_tangents=True,
                                  export_animations=False, export_vertex_color="ACTIVE",
                                  export_attributes=True)
    add_underwater_volume(river, bed_surface)
    if not river_drop:
        animate_waterfall(feeder_water)
        mist()
    configure_water_preview(river.data.materials[0])
    animate_open_water(river)
    configure_water_preview(feeder_water)
    solid_water_colliders = [plateau_mesh, bed, bpy.data.objects["Walkable ledge to cave"]]
    solid_water_colliders.extend(obj for obj in scene.objects
                                 if obj.name.startswith(("Fallen cliff slab", "Waterworn cobble", "Impact boulder"))
                                 and abs(obj.location.x-FALL_X) < 5)
    droplet_material = material("Sunlit spray droplets", (.76, .88, .88), .16)
    bake_collision_spray(spray_sources, river, solid_water_colliders, GRAVITY, droplet_material, seed)
    bpy.ops.object.light_add(type="SUN", location=(-16, -12, 12))
    sun = bpy.context.object
    sun.data.energy = 2.45
    sun.data.angle = .17
    sun.data.color = (1, .91, .77)
    sun.rotation_euler = (-sun.location).to_track_quat("-Z", "Y").to_euler()
    scene.world = bpy.data.worlds.new("Cloud-bright woodland sky")
    scene.world.use_nodes = True
    background = scene.world.node_tree.nodes.get("Background")
    sky = scene.world.node_tree.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "HOSEK_WILKIE"
    sky.sun_direction = sun.location.normalized()
    sky.turbidity = 3.75
    sky.ground_albedo = .26
    scene.world.node_tree.links.new(sky.outputs["Color"], background.inputs["Color"])
    background.inputs["Strength"].default_value = .82
    scene.camera = setup_camera("Riverbank overview", (15, -22, 8.0), (-5.6, 5.8, 4.1), 30)
    eye_x = 9.4
    eye_y = outer_bank(eye_x)-2.0
    eye_ground = bed_surface(eye_x, eye_y)
    view_x = 11.3
    view_y = outer_bank(view_x)-2.85
    setup_camera("Daylight across the shallows", (view_x, view_y, bed_surface(view_x, view_y)+1.7),
                 (-1.75, bank(0)-1.0, 4.15), 29)
    setup_camera("Cliff at player height", (eye_x, eye_y, eye_ground+1.70),
                 (-.8, bank(0), 4.8), 28)
    setup_camera("Fractured cliff close-up", (10, -13.35, 5.5), (.30, 4.5, 4.9), 43)
    setup_camera("Cliff and cave from the river", (10, -16.4, 5.4), (-1.0, 4.7, 4.55), 39)
    setup_camera("Fern River gravel shoreline", (13.2, -19.1, 9.8), (6.5, -7.5, 1.2), 29)
    setup_camera("Waterfall depth from the side", (7.4, -3.6, 10.1), (-1.4, 2.9, 4.9), 29)
    setup_camera("Upper bank contact", (2.9, 7.0, 10.8), (-.7, 9.5, 8.55), 27)
    setup_camera("Waterfall lip pools", (7.0, 1.0, 14.8), (-.65, 7.3, 8.3), 30)
    setup_camera("Connected rivers overview", (22, -21, 33), (-.5, 12, 4.6), 32)
    setup_camera("Trail overview", (2.7, -9.5, 17.8), (-16, 7, 4.7), 28)
    setup_camera("Sky reflection at the falls", (-4.7, -8.5, 2.15), (-1.6, 3, 6.2), 35)
    setup_camera("Through the falls from the river", (-5.35, -13.2, 4.45), (-1.2, 5.4, 3.3), 40)
    setup_camera("From behind the falls", (-1.14, bank(-1.14)+2.1, 2.93), (-1.55, -.3, 3.0), 24)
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
    bpy.ops.wm.save_as_mainfile(filepath=str(output_dir/"fern-falls.blend"), compress=True)
    if render:
        scene.render.filepath = str(output_dir/"fern-falls.png")
        bpy.ops.render.render(write_still=True)
    return scene


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=0, help="Deterministic scene variation")
    parser.add_argument("--render", action="store_true")
    parser.add_argument("--glb", action="store_true")
    parser.add_argument("--river-drop", action="store_true", help="Extend the upper river itself into the drop")
    options = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    build(options.output_dir, seed=options.seed, glb=options.glb, render=options.render,
          river_drop=options.river_drop)


if __name__ == "__main__":
    main()
