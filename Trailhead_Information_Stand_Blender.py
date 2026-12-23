import bpy
import math
from mathutils import Vector

# Trailhead information stand
# Run this script in Blender's Scripting workspace.
# Front/user-facing side is toward negative Y.

bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)

# ---------- Materials ----------
def wood(name, color, roughness=0.78):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Roughness"].default_value = roughness
    return mat

cedar = wood("Warm weathered cedar", (0.28, 0.16, 0.085))
cedar_light = wood("Cedar highlights", (0.40, 0.25, 0.13))
dark_wood = wood("Dark stained wood", (0.12, 0.075, 0.045))
roof_mat = wood("Aged dark bronze roof", (0.12, 0.14, 0.13), 0.42)
canvas_mat = wood("Blank warm-white information canvas", (0.88, 0.87, 0.80), 0.95)
pocket_mat = wood("Brochure pocket wood", (0.24, 0.13, 0.07))
ground_mat = wood("Forest ground", (0.16, 0.20, 0.12))

def cube(name, loc, scale, material, bevel=0.035):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if material:
        obj.data.materials.append(material)
    if bevel:
        mod = obj.modifiers.new("Soft timber edges", 'BEVEL')
        mod.width = bevel
        mod.segments = 3
        obj.modifiers.new("Weighted corner normals", 'WEIGHTED_NORMAL')
    return obj

# ---------- Main timber frame ----------
# Broad, thick side posts
cube("Left structural post", (-2.15, 0, 1.95), (0.42, 0.48, 3.9), cedar, 0.045)
cube("Right structural post", ( 2.15, 0, 1.95), (0.42, 0.48, 3.9), cedar, 0.045)

# Heavy top and bottom rails surrounding the blank canvas
cube("Upper frame beam", (0, 0.02, 3.72), (4.55, 0.50, 0.38), cedar_light, 0.045)
cube("Lower frame beam", (0, 0.02, 0.43), (4.55, 0.50, 0.42), cedar_light, 0.045)
cube("Left inner frame trim", (-1.91, -0.265, 2.08), (0.12, 0.12, 2.82), dark_wood, 0.018)
cube("Right inner frame trim", (1.91, -0.265, 2.08), (0.12, 0.12, 2.82), dark_wood, 0.018)

# Blank, uninterrupted information canvas
cube("BLANK CANVAS - no map or lettering", (0, -0.12, 2.08), (3.68, 0.10, 2.78), canvas_mat, 0.012)

# Subtle rear backing board
cube("Canvas backing", (0, 0.10, 2.08), (3.76, 0.10, 2.86), dark_wood, 0.015)

# ---------- Roof canopy ----------
# Roof made as two broad sloping panels, pitched toward a ridge running front-to-back.
# Ridge is centered across the stand; roof extends well beyond the frame.
def roof_panel(name, verts, material):
    mesh = bpy.data.meshes.new(name + " mesh")
    mesh.from_pydata(verts, [], [(0, 1, 2, 3)])
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    solid = obj.modifiers.new("Roof thickness", 'SOLIDIFY')
    solid.thickness = 0.10
    bevel = obj.modifiers.new("Roof edge softness", 'BEVEL')
    bevel.width = 0.025
    bevel.segments = 2
    return obj

# X is width, Y is depth. Ridge runs along Y.
roof_panel("Left sloping roof plane",
    [(-2.75, -1.15, 4.42), (0, -1.15, 4.82),
     (0, 1.10, 4.82), (-2.75, 1.10, 4.42)], roof_mat)
roof_panel("Right sloping roof plane",
    [(0, -1.15, 4.82), (2.75, -1.15, 4.42),
     (2.75, 1.10, 4.42), (0, 1.10, 4.82)], roof_mat)

# Roof fascia along front and back edges
cube("Front roof fascia", (0, -1.13, 4.55), (5.55, 0.14, 0.20), dark_wood, 0.025)
cube("Back roof fascia", (0, 1.08, 4.55), (5.55, 0.14, 0.20), dark_wood, 0.025)

# Large angled braces from posts to roof beams
def beam_between(name, a, b, width, depth, material):
    mid = (Vector(a) + Vector(b)) / 2
    vec = Vector(b) - Vector(a)
    obj = cube(name, mid, (width, depth, vec.length), material, 0.025)
    obj.rotation_mode = 'QUATERNION'
    obj.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(vec)
    return obj

beam_between("Left roof support brace", (-2.12, 0.0, 3.25), (-2.42, 0.0, 4.40), 0.22, 0.24, cedar_light)
beam_between("Right roof support brace", (2.12, 0.0, 3.25), (2.42, 0.0, 4.40), 0.22, 0.24, cedar_light)

# ---------- Brochure rack attached to front of left post ----------
# Rack faces toward the viewer at negative Y and is mounted on the front face of the left post.
rack_x = -2.15
rack_y = -0.34
rack_z = 1.90
rack_w = 0.62
rack_h = 1.78

# Back panel and side cheeks
cube("Brochure rack back panel", (rack_x, rack_y, rack_z), (rack_w, 0.12, rack_h), dark_wood, 0.025)
cube("Brochure rack left cheek", (rack_x-rack_w/2+0.035, rack_y-0.08, rack_z), (0.07, 0.22, rack_h), cedar_light, 0.02)
cube("Brochure rack right cheek", (rack_x+rack_w/2-0.035, rack_y-0.08, rack_z), (0.07, 0.22, rack_h), cedar_light, 0.02)

# Four open-front horizontal brochure pockets, with slanted front lips.
for j in range(4):
    z = rack_z - 0.66 + j*0.43
    cube(f"Brochure pocket {j+1} floor", (rack_x, rack_y-0.16, z), (rack_w-0.10, 0.25, 0.055), pocket_mat, 0.015)
    cube(f"Brochure pocket {j+1} front lip", (rack_x, rack_y-0.28, z+0.12), (rack_w-0.10, 0.07, 0.25), cedar_light, 0.018)
    # Small side dividers keep each pocket visually distinct
    for sx in (-1, 1):
        cube(f"Pocket {j+1} side {sx}", (rack_x+sx*(rack_w/2-0.085), rack_y-0.15, z+0.14),
             (0.045, 0.20, 0.28), pocket_mat, 0.012)

# Small mounting cleats visually connecting the rack to the post
cube("Rack upper mounting cleat", (rack_x, -0.265, rack_z+0.72), (0.48, 0.12, 0.10), cedar_light, 0.015)
cube("Rack lower mounting cleat", (rack_x, -0.265, rack_z-0.72), (0.48, 0.12, 0.10), cedar_light, 0.015)

# ---------- Ground and scene ----------
cube("Ground", (0, 0, -0.18), (200, 200, 0.25), ground_mat, 0)

# Camera: front-left three-quarter view so the front-facing rack is visible.
bpy.ops.object.camera_add(location=(7.8, -11.5, 6.0))
camera = bpy.context.object
camera.name = "Presentation Camera"
target = Vector((0, 0, 2.25))
direction = target - camera.location
camera.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
camera.data.lens = 48
bpy.context.scene.camera = camera

# Lighting
bpy.ops.object.light_add(type='AREA', location=(1, -7, 9))
key = bpy.context.object
key.name = "Large softbox"
key.data.energy = 1500
key.data.shape = 'DISK'
key.data.size = 7
key.rotation_euler = (math.radians(25), 0, math.radians(-10))

bpy.ops.object.light_add(type='AREA', location=(-6, 1, 6))
fill = bpy.context.object
fill.name = "Side fill"
fill.data.energy = 850
fill.data.size = 5
fill.rotation_euler = (math.radians(35), 0, math.radians(-35))

scene = bpy.context.scene
scene.render.engine = 'BLENDER_EEVEE_NEXT'
scene.render.resolution_x = 1500
scene.render.resolution_y = 1200
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.world.color = (0.12, 0.12, 0.12)

# Set a useful viewport angle and select the whole model.
for area in bpy.context.screen.areas:
    if area.type == 'VIEW_3D':
        area.spaces.active.region_3d.view_perspective = 'CAMERA'

# Save native Blender project next to this script when run.
blend_path = bpy.path.abspath("//Trailhead_Information_Stand.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print("Created and saved:", blend_path)
