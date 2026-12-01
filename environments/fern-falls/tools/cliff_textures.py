"""Build an exportable cross-section of weathered stone and exposed soil."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
import numpy as np

ASSETS = Path(__file__).resolve().parents[3] / "assets"
sys.path.insert(0, str(ASSETS / "conifers" / "pine" / "tools"))
from build_pine import write_png

ROCK_UV = "Cliff cross section"
WIDTH_M = 80
HEIGHT_M = 12
BOTTOM_M = -1.5
STRATA_BEDS = ((.30, .115), (1.20, .25), (2.10, .115), (3.30, .28),
               (4.78, .17), (5.52, .30), (6.68, .11), (7.48, .22), (8.57, .28))
# Position, dip, and vertical displacement of the larger fractures.
FAULTS = ((-23.3, -.18, .34), (-14.1, .17, -.43), (-8.35, -.15, .36),
          (-4.85, .19, -.26), (4.6, -.24, .47), (8.45, .22, -.38),
          (13.25, -.19, .39), (19.8, .14, -.51), (28.5, -.23, .35))


def bed_height(x, elevation):
    """Dip and weathering shared by the cliff profile and its texture."""
    dip = .24*np.sin(x*.14) + .095*np.sin(x*.59)
    for center, slope, throw in FAULTS:
        dip += throw*.5*(1+np.tanh((x-center-slope*(elevation-4))/.24))
    return elevation + dip


def blend(a, b, t):
    return np.asarray(a) + (np.asarray(b) - a) * t[..., None]


def texture_maps(seed, waterfall_x=None):
    width, height = 3072, 640
    x = (np.arange(width)[None, :] + .5)*WIDTH_M/width - WIDTH_M/2
    z = (np.arange(height)[:, None] + .5)*HEIGHT_M/height + BOTTOM_M
    rng = np.random.default_rng((seed ^ 291) % (2**64))

    def noise(px, pz):
        """Smooth a seeded lattice in physical meters."""
        gx, gz = px - px.min(), pz - pz.min()
        i, j = gx.astype(int), gz.astype(int)
        lattice = rng.random((j.max()+2, i.max()+2))
        u, v = gx-i, gz-j
        u, v = u*u*(3-2*u), v*v*(3-2*v)
        low = lattice[j, i]*(1-u) + lattice[j, i+1]*u
        high = lattice[j+1, i]*(1-u) + lattice[j+1, i+1]*u
        return low*(1-v) + high*v

    mottling = noise(x*.58, z*1.65)
    grit = noise(x*12, z*13)
    flecks = noise(x*31, z*39)
    erosion = noise(x*.36, z*.94)
    shoulder_grit = noise(x*3.6,z*5.3)
    eroded_height = z + .24*(mottling-.5) + .076*(shoulder_grit-.5)
    soil = np.zeros_like(mottling)
    exposed = np.clip((erosion-.25)/.44, 0, 1)
    for elevation, thickness in STRATA_BEDS:
        seam = abs(eroded_height - bed_height(x, elevation))
        radius = thickness*(.28+1.02*mottling)
        band = np.clip((radius+.15-seam)/.30, 0, 1)
        band = band*band*(3-2*band)
        soil = np.maximum(soil, band*exposed)

    # Weathered fines collect at the foot of the wall and thin away unevenly.
    talus_height = 1.58+.42*(2*erosion-1) + .22*(2*mottling-1)
    apron = np.exp(-((z-talus_height)/(.48+.40*erosion))**2)
    soil = np.maximum(soil, apron*(.24+.47*erosion))
    blend_margin = 4*soil*(1-soil)
    chips = blend_margin*np.clip((shoulder_grit-.58)/.35, 0, 1)*(.56+.44*grit)
    soil *= 1-.51*chips

    rock_field = noise(x*.31 + .19*z, z*.73)
    cool_stone = blend((.23, .24, .22), (.55, .53, .48),
                       .48*rock_field+.22*mottling+.22*grit+.08*flecks)
    dirt = blend((.24, .163, .112), (.44, .35, .249), .46*mottling+.34*grit+.20*flecks)
    joints = noise(x*1.9 + .6*np.sin(z*.41), z*.52)
    cracks = np.clip(1-abs(joints-.57)*28, 0, 1) * (1-soil)
    fracture = np.zeros_like(mottling)
    for center, slope, _ in FAULTS:
        fault_x = center+slope*(z-4)+.071*np.sin(z*1.8)
        fracture = np.maximum(fracture, np.clip(1-abs(x-fault_x)/.14, 0, 1))
    fracture *= .4+.6*erosion
    bedding = .5+.5*np.sin((z - bed_height(x, 0))*24)
    # Mineral fines tint the exposed stone next to the seams and apron.
    shared_dust = blend(dirt, cool_stone, .33+.26*shoulder_grit)
    weathered_stone = blend(cool_stone, shared_dust, .56*blend_margin)
    color = blend(weathered_stone, dirt, soil)
    color *= 1-.27*cracks[..., None]-.24*fracture[..., None]
    color *= (.95+.05*bedding)[..., None]
    moss_field = noise(x*.68, z*1.8)
    damp_base = np.exp(-((z-.34)/1.62)**2)
    moss = np.clip((moss_field-.56)*2.8, 0, 1)*(.55*damp_base + .35*soil)
    mineral = noise(x*1.3 + .26*np.sin(z*1.1), z*.38)
    lichen = np.clip((mineral-.65)*2.4, 0, 1)*(.43+.57*grit)*(1-soil)
    color = blend(color, (.61, .58, .43), .41*lichen)
    color = blend(color, (.21, .32, .13), moss)
    if waterfall_x is not None:
        spray = np.exp(-((x-waterfall_x+.21*np.sin(z*1.4))/(2.8+.8*erosion))**2)
        wet = np.maximum(damp_base, spray*(.40+.55*erosion))
    else:
        wet = damp_base
    color *= (1-.34*wet*(.55+.45*mottling))[..., None]
    relief = .022*mottling + .010*grit + .003*flecks - .034*soil - .015*cracks
    relief += .006*bedding*(1-soil) - .029*fracture + .006*lichen + .019*chips
    dz, dx = np.gradient(relief, HEIGHT_M/height, WIDTH_M/width)
    normals = np.stack((-dx, -dz, np.ones_like(dx)), axis=-1)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)
    roughness = (.71 + .19*soil + .07*grit - .26*wet + .08*moss + .038*blend_margin).clip(0, 1)
    orm = np.stack((np.ones_like(roughness), roughness, np.zeros_like(roughness)), axis=-1)
    return (("cliff-dirt-rock-color", color, "sRGB"),
            ("cliff-dirt-rock-normal", normals*.5+.5, "Non-Color"),
            ("cliff-dirt-rock-orm", orm, "Non-Color"))


def add_cliff_texture(material, seed=0, waterfall_x=None):
    material["cross_section_uv"] = ROCK_UV
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = nodes.get("Principled BSDF")
    uv = nodes.new("ShaderNodeUVMap")
    uv.uv_map = ROCK_UV
    textures = []
    with TemporaryDirectory(prefix="fern-cliff-") as scratch:
        for name, pixels, colorspace in texture_maps(seed, waterfall_x):
            path = Path(scratch) / (name + ".png")
            write_png(path, pixels[::-1])
            node = nodes.new("ShaderNodeTexImage")
            node.image = bpy.data.images.load(str(path))
            node.image.colorspace_settings.name = colorspace
            node.image.pack()
            node.image.filepath = "//" + path.name
            node.extension = "EXTEND"
            links.new(uv.outputs["UV"], node.inputs["Vector"])
            textures.append(node)
    color, normal, orm = textures
    links.new(color.outputs["Color"], shader.inputs["Base Color"])
    tangent = nodes.new("ShaderNodeNormalMap")
    tangent.uv_map = ROCK_UV
    links.new(normal.outputs["Color"], tangent.inputs["Color"])
    links.new(tangent.outputs["Normal"], shader.inputs["Normal"])
    channels = nodes.new("ShaderNodeSeparateColor")
    links.new(orm.outputs["Color"], channels.inputs["Color"])
    links.new(channels.outputs["Green"], shader.inputs["Roughness"])
    links.new(channels.outputs["Blue"], shader.inputs["Metallic"])


def project_cliff_uv(mesh):
    """Use a common cliff plane, tilted slightly to cover horizontal ledges."""
    uv = mesh.uv_layers.new(name=ROCK_UV)
    for polygon in mesh.polygons:
        for loop_index in polygon.loop_indices:
            vertex = mesh.vertices[mesh.loops[loop_index].vertex_index]
            x, y, z = vertex.co
            if abs(polygon.normal.x) > .95:
                x += y - 4.6
            uv.data[loop_index].uv = (x/WIDTH_M+.5, (z+.32*(y-4.6)-BOTTOM_M)/HEIGHT_M)
