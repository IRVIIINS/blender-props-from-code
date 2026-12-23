import bpy
import math
from mathutils import Vector

# Trailhead kiosk inspired by the supplied reference.
# Front/user side faces -Y. The map panel is intentionally BLANK.
# Run in Blender; the script builds the scene and saves a .blend file.

# Clear scene
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)

# ---------- Materials ----------
def material(name, color, roughness=0.78, metallic=0.0):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color, 1)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    return m

wood = material("Weathered cedar", (0.25, 0.135, 0.075))
wood_light = material("Cedar beam edges", (0.36, 0.22, 0.12))
wood_dark = material("Dark stained cedar", (0.105, 0.060, 0.035))
roof_mat = material("Dark brown standing seam roof", (0.105, 0.065, 0.045), 0.48)
blank = material("Blank matte ivory map panel", (0.82, 0.82, 0.76), 0.9)
metal = material("Dark galvanized mounting hardware", (0.22, 0.23, 0.22), 0.38, 0.72)
paper = material("Plain brochure paper", (0.91, 0.89, 0.80), 0.9)
ground_mat = material("Ground", (0.19, 0.22, 0.16), 0.95)

def cube(name, loc, dims, mat, bevel=0.025):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    o.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if mat:
        o.data.materials.append(mat)
    if bevel:
        b = o.modifiers.new("Small softened timber edges", 'BEVEL')
        b.width = bevel
        b.segments = 2
        o.modifiers.new("Weighted normals", 'WEIGHTED_NORMAL')
    return o

def beam(name, a, b, width, depth, mat, bevel=0.02):
    a, b = Vector(a), Vector(b)
    mid = (a + b) / 2
    direction = b - a
    o = cube(name, mid, (width, depth, direction.length), mat, bevel)
    o.rotation_mode = 'QUATERNION'
    o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(direction)
    return o

def cylinder_between(name, a, b, radius, mat):
    a, b = Vector(a), Vector(b)
    mid = (a + b) / 2
    d = b - a
    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=radius, depth=d.length, location=mid)
    o = bpy.context.object
    o.name = name
    o.rotation_mode = 'QUATERNION'
    o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(d)
    o.data.materials.append(mat)
    return o

# ---------- Main posts and sign frame ----------
# Overall proportions: roughly 3.5 m wide, 3.6 m tall to the eaves.
post_x = 1.55
post_y = 0.0
post_w = 0.28
post_d = 0.32
post_h = 3.15

for x, side in [(-post_x, "Left"), (post_x, "Right")]:
    cube(side + " heavy cedar post", (x, post_y, post_h/2), (post_w, post_d, post_h), wood, 0.035)
    # Foot plate and visible anchor bolts
    cube(side + " steel post base", (x, 0, 0.055), (0.48, 0.50, 0.11), metal, 0.018)
    for dx in (-0.15, 0.15):
        for dy in (-0.15, 0.15):
            cylinder_between(side + " base anchor", (x+dx, dy, 0.11), (x+dx, dy, 0.16), 0.025, metal)

# Top header and lower cross member behind the blank display
cube("Heavy top sign header", (0, 0.02, 3.02), (3.42, 0.34, 0.28), wood_light, 0.03)
cube("Lower sign support rail", (0, 0.02, 1.42), (3.15, 0.22, 0.16), wood, 0.02)

# Blank display/map board: no map, labels, lettering, pins, or graphics.
cube("BLANK MAP DISPLAY PANEL", (0, -0.12, 2.22), (2.92, 0.12, 1.45), blank, 0.018)
# Simple dark border around panel
cube("Display top trim", (0, -0.205, 2.97), (3.02, 0.08, 0.055), metal, 0.008)
cube("Display bottom trim", (0, -0.205, 1.47), (3.02, 0.08, 0.055), metal, 0.008)
cube("Display left trim", (-1.49, -0.205, 2.22), (0.055, 0.08, 1.55), metal, 0.008)
cube("Display right trim", (1.49, -0.205, 2.22), (0.055, 0.08, 1.55), metal, 0.008)

# ---------- Gabled roof and timber trusses ----------
# Roof ridge runs front-to-back. The two slopes form a classic shelter roof.
ridge_z = 4.28
eave_z = 3.48
half_roof_w = 2.18
front_y, back_y = -1.00, 1.00

# Roof panels as solidified mesh surfaces
def roof_plane(name, verts):
    mesh = bpy.data.meshes.new(name + " mesh")
    mesh.from_pydata(verts, [], [(0, 1, 2, 3)])
    mesh.materials.append(roof_mat)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    solid = obj.modifiers.new("Roof sheet thickness", 'SOLIDIFY')
    solid.thickness = 0.07
    bevel = obj.modifiers.new("Roof edge bevel", 'BEVEL')
    bevel.width = 0.018
    bevel.segments = 2
    return obj

roof_plane("Left roof slope", [
    (-half_roof_w, front_y, eave_z), (0, front_y, ridge_z),
    (0, back_y, ridge_z), (-half_roof_w, back_y, eave_z)])
roof_plane("Right roof slope", [
    (0, front_y, ridge_z), (half_roof_w, front_y, eave_z),
    (half_roof_w, back_y, eave_z), (0, back_y, ridge_z)])

# Rafters visible under the eaves
for y in (-0.82, 0.0, 0.82):
    beam("Left roof rafter", (-2.05, y, 3.52), (0, y, 4.30), 0.13, 0.14, wood_light)
    beam("Right roof rafter", (0, y, 4.30), (2.05, y, 3.52), 0.13, 0.14, wood_light)

# Front and rear gable truss: tie beam, king post, diagonal web braces
for y, label in [(-0.88, "Front"), (0.88, "Rear")]:
    beam(label + " gable tie beam", (-1.92, y, 3.52), (1.92, y, 3.52), 0.16, 0.16, wood_light)
    beam(label + " king post", (0, y, 3.55), (0, y, 4.24), 0.14, 0.14, wood_light)
    beam(label + " left web brace", (-1.28, y, 3.55), (-0.42, y, 4.05), 0.11, 0.12, wood_light)
    beam(label + " right web brace", (1.28, y, 3.55), (0.42, y, 4.05), 0.11, 0.12, wood_light)

# Roof fascia boards
beam("Front left fascia", (-2.20, -1.02, 3.46), (0, -1.02, 4.32), 0.12, 0.13, wood_dark)
beam("Front right fascia", (0, -1.02, 4.32), (2.20, -1.02, 3.46), 0.12, 0.13, wood_dark)
beam("Rear left fascia", (-2.20, 1.02, 3.46), (0, 1.02, 4.32), 0.12, 0.13, wood_dark)
beam("Rear right fascia", (0, 1.02, 4.32), (2.20, 1.02, 3.46), 0.12, 0.13, wood_dark)

# Horizontal roof battens/ribs, repeated across the depth for a shingled/metal-panel look.
for y in [-0.92, -0.62, -0.32, -0.02, 0.28, 0.58, 0.88]:
    beam("Left roof rib", (-2.10, y, 3.53), (0, y, 4.34), 0.045, 0.045, wood_dark, 0.008)
    beam("Right roof rib", (0, y, 4.34), (2.10, y, 3.53), 0.045, 0.045, wood_dark, 0.008)

# Large knee braces from posts to the roof/header
for x, side in [(-post_x, "Left"), (post_x, "Right")]:
    beam(side + " front knee brace", (x, -0.02, 2.78), (x*1.28, -0.02, 3.48), 0.16, 0.18, wood_light)
    beam(side + " rear knee brace", (x, 0.02, 2.78), (x*1.28, 0.02, 3.48), 0.16, 0.18, wood_light)

# Small steel connection plates on the front face of the truss
for x in (-1.85, 0, 1.85):
    cube("Gable steel connector plate", (x, -0.985, 3.53 if x else 4.17),
         (0.18, 0.035, 0.20), metal, 0.012)

# ---------- Brochure holder fixed to front of LEFT post ----------
# It is on the outward/front face of the left post and opens toward the viewer (-Y).
rack_x = -post_x
rack_front_y = -0.48
rack_center_z = 1.95
rack_w = 0.43
rack_h = 1.18

# Backboard sits just forward of the post; pockets project farther toward the viewer.
cube("Brochure holder backboard", (rack_x, -0.205, rack_center_z),
     (rack_w, 0.075, rack_h), wood_dark, 0.018)
cube("Brochure holder left side", (rack_x-rack_w/2+0.025, rack_front_y, rack_center_z),
     (0.055, 0.42, rack_h), wood_light, 0.012)
cube("Brochure holder right side", (rack_x+rack_w/2-0.025, rack_front_y, rack_center_z),
     (0.055, 0.42, rack_h), wood_light, 0.012)

# Three distinct open-top pockets. The plain paper inserts are blank.
for i in range(3):
    z = rack_center_z - 0.36 + i*0.36
    cube("Brochure pocket floor " + str(i+1), (rack_x, -0.49, z),
         (rack_w-0.10, 0.34, 0.045), wood_dark, 0.01)
    cube("Brochure pocket front lip " + str(i+1), (rack_x, -0.66, z+0.12),
         (rack_w-0.10, 0.055, 0.23), wood_light, 0.012)
    # Blank brochure sheet visible inside each pocket, leaning slightly backward.
    sheet = cube("Blank brochure insert " + str(i+1), (rack_x, -0.47, z+0.19),
                 (rack_w-0.15, 0.025, 0.30), paper, 0.006)
    sheet.rotation_euler[0] = math.radians(-8)

# Mounting brackets visibly attach rack to the post
for z in (rack_center_z-0.48, rack_center_z+0.48):
    cube("Brochure rack mounting bracket", (rack_x, -0.255, z),
         (0.30, 0.10, 0.07), metal, 0.008)

# ---------- Ground, camera, and lighting ----------
cube("Ground plane", (0, 0, -0.13), (200, 200, 0.20), ground_mat, 0)

bpy.ops.object.camera_add(location=(6.2, -9.5, 5.2))
camera = bpy.context.object
camera.name = "Front three-quarter presentation camera"
target = Vector((0, -0.05, 2.25))
camera.rotation_euler = (target - camera.location).to_track_quat('-Z', 'Y').to_euler()
camera.data.lens = 48
bpy.context.scene.camera = camera

bpy.ops.object.light_add(type='AREA', location=(1.5, -6.0, 8.0))
key = bpy.context.object
key.name = "Large soft key light"
key.data.energy = 1800
key.data.shape = 'DISK'
key.data.size = 6
key.rotation_euler = (Vector((0, 0, 2.0)) - key.location).to_track_quat('-Z', 'Y').to_euler()

bpy.ops.object.light_add(type='AREA', location=(-5.0, 2.5, 5.5))
fill = bpy.context.object
fill.name = "Soft side fill"
fill.data.energy = 1000
fill.data.size = 5
fill.rotation_euler = (Vector((0, 0, 2.0)) - fill.location).to_track_quat('-Z', 'Y').to_euler()

scene = bpy.context.scene
scene.render.engine = 'BLENDER_EEVEE_NEXT'
scene.render.resolution_x = 1500
scene.render.resolution_y = 1200
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.world.color = (0.12, 0.12, 0.12)

# Set camera view in the viewport where possible
for area in bpy.context.screen.areas:
    if area.type == 'VIEW_3D':
        area.spaces.active.region_3d.view_perspective = 'CAMERA'

# Save the native project beside this script.
blend_path = bpy.path.abspath("//Trailhead_Kiosk_Blank_Map.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print("Saved Blender project:", blend_path)
