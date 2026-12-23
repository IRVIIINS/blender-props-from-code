import bpy
import math
from mathutils import Vector

# TEXTURED TRAILHEAD KIOSK
# Front/user-facing side is -Y. The display canvas is intentionally blank.
# Run this script in Blender. It creates and saves a native .blend project.

bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)

# ---------- Procedural materials / textures ----------
def make_wood(name, base, dark, light, scale=3.0, roughness=0.82):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*base, 1)
    mat.use_nodes = True
    n = mat.node_tree.nodes
    l = mat.node_tree.links
    bsdf = n.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = roughness

    tex = n.new("ShaderNodeTexNoise")
    tex.inputs["Scale"].default_value = scale
    tex.inputs["Detail"].default_value = 4.0
    tex.inputs["Roughness"].default_value = 0.72

    ramp = n.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.22
    ramp.color_ramp.elements[0].color = (*dark, 1)
    ramp.color_ramp.elements[1].position = 0.78
    ramp.color_ramp.elements[1].color = (*light, 1)

    bump = n.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.22
    bump.inputs["Distance"].default_value = 0.075

    l.new(tex.outputs["Fac"], ramp.inputs["Fac"])
    l.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    l.new(tex.outputs["Fac"], bump.inputs["Height"])
    l.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat

def make_roof(name, base, metallic=0.55):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*base, 1)
    mat.use_nodes = True
    n, l = mat.node_tree.nodes, mat.node_tree.links
    bsdf = n.get("Principled BSDF")
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = 0.42
    noise = n.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 38
    noise.inputs["Detail"].default_value = 2
    ramp = n.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (0.055, 0.035, 0.025, 1)
    ramp.color_ramp.elements[1].color = (0.19, 0.12, 0.075, 1)
    bump = n.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.12
    bump.inputs["Distance"].default_value = 0.025
    l.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    l.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    l.new(noise.outputs["Fac"], bump.inputs["Height"])
    l.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat

cedar = make_wood("Textured weathered cedar", (0.27,0.15,0.08),
                  (0.10,0.045,0.018), (0.42,0.25,0.13), 3.5)
cedar_trim = make_wood("Textured cedar trim", (0.34,0.21,0.12),
                       (0.13,0.065,0.025), (0.52,0.33,0.18), 4.5)
dark_wood = make_wood("Dark stained wood", (0.12,0.065,0.035),
                      (0.045,0.02,0.01), (0.22,0.12,0.06), 5.0)
roof_mat = make_roof("Aged dark bronze metal roofing", (0.12,0.075,0.045))
canvas_mat = bpy.data.materials.new("Plain blank matte canvas")
canvas_mat.diffuse_color = (0.82,0.82,0.76,1)
canvas_mat.use_nodes = True
canvas_bsdf = canvas_mat.node_tree.nodes.get("Principled BSDF")
canvas_bsdf.inputs["Base Color"].default_value = (0.82,0.82,0.76,1)
canvas_bsdf.inputs["Roughness"].default_value = 0.95

metal = bpy.data.materials.new("Brushed dark steel hardware")
metal.diffuse_color = (0.19,0.21,0.21,1)
metal.use_nodes = True
mb = metal.node_tree.nodes.get("Principled BSDF")
mb.inputs["Base Color"].default_value = (0.19,0.21,0.21,1)
mb.inputs["Metallic"].default_value = 0.78
mb.inputs["Roughness"].default_value = 0.34

paper = bpy.data.materials.new("Blank brochure paper")
paper.diffuse_color = (0.92,0.90,0.82,1)
paper.use_nodes = True
pb = paper.node_tree.nodes.get("Principled BSDF")
pb.inputs["Base Color"].default_value = (0.92,0.90,0.82,1)
pb.inputs["Roughness"].default_value = 0.88

ground = make_wood("Subtle earth texture", (0.18,0.20,0.14),
                   (0.08,0.10,0.055), (0.28,0.29,0.19), 1.8, 1.0)

def cube(name, loc, dims, mat, bevel=0.025):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    o.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if mat:
        o.data.materials.append(mat)
    if bevel:
        mod = o.modifiers.new("Soft timber edges", 'BEVEL')
        mod.width = bevel
        mod.segments = 3
        o.modifiers.new("Weighted corner normals", 'WEIGHTED_NORMAL')
    return o

def beam(name, a, b, width, depth, mat, bevel=0.02):
    a, b = Vector(a), Vector(b)
    d = b-a
    o = cube(name, (a+b)/2, (width, depth, d.length), mat, bevel)
    o.rotation_mode = 'QUATERNION'
    o.rotation_quaternion = Vector((0,0,1)).rotation_difference(d)
    return o

def bolt(name, loc, radius=0.025, depth=0.025):
    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=radius, depth=depth, location=loc)
    o=bpy.context.object
    o.name=name
    o.data.materials.append(metal)
    return o

# ---------- Structure: extra-thick posts ----------
post_x = 1.72
post_w = 0.48          # substantially thicker than previous version
post_d = 0.48
post_h = 3.20

for x, label in [(-post_x,"Left"),(post_x,"Right")]:
    cube(label+" extra-thick cedar post", (x,0,post_h/2),
         (post_w,post_d,post_h), cedar, 0.045)
    cube(label+" steel base plate", (x,0,0.07), (0.62,0.62,0.14), metal, 0.02)
    for dx in (-0.22,0.22):
        for dy in (-0.22,0.22):
            bolt(label+" base anchor bolt",(x+dx,dy,0.15),0.027,0.035)

# Cross beams
cube("Heavy upper header", (0,0.02,3.05), (3.92,0.50,0.32), cedar_trim, 0.04)
cube("Lower display support", (0,0.04,1.42), (3.45,0.30,0.18), cedar, 0.025)

# Blank sign/map surface - completely plain, no map, text, graphics, or seams.
cube("BLANK MAP CANVAS", (0,-0.265,2.23), (3.18,0.10,1.42), canvas_mat, 0.012)
# slim perimeter trim
cube("Canvas upper metal trim",(0,-0.33,2.965),(3.28,0.045,0.045),metal,0.006)
cube("Canvas lower metal trim",(0,-0.33,1.495),(3.28,0.045,0.045),metal,0.006)
cube("Canvas left metal trim",(-1.62,-0.33,2.23),(0.045,0.045,1.51),metal,0.006)
cube("Canvas right metal trim",(1.62,-0.33,2.23),(0.045,0.045,1.51),metal,0.006)

# ---------- Roof: pitched gable, rafters and braces ----------
ridge_z, eave_z = 4.38, 3.52
half_w = 2.35
y_front, y_back = -1.12, 1.12

def roof_plane(name, verts):
    mesh=bpy.data.meshes.new(name+" mesh")
    mesh.from_pydata(verts,[],[(0,1,2,3)])
    mesh.materials.append(roof_mat)
    obj=bpy.data.objects.new(name,mesh)
    bpy.context.collection.objects.link(obj)
    solid=obj.modifiers.new("Roof sheet thickness",'SOLIDIFY')
    solid.thickness=0.075
    bevel=obj.modifiers.new("Roof edge bevel",'BEVEL')
    bevel.width=0.015
    bevel.segments=2
    return obj

roof_plane("Left pitched roof", [(-half_w,y_front,eave_z),(0,y_front,ridge_z),
                                  (0,y_back,ridge_z),(-half_w,y_back,eave_z)])
roof_plane("Right pitched roof",[(0,y_front,ridge_z),(half_w,y_front,eave_z),
                                  (half_w,y_back,eave_z),(0,y_back,ridge_z)])

# Exposed rafters under the roof
for y in (-0.92,0,0.92):
    beam("Left exposed rafter",(-2.20,y,3.55),(0,y,4.39),0.16,0.18,cedar_trim)
    beam("Right exposed rafter",(0,y,4.39),(2.20,y,3.55),0.16,0.18,cedar_trim)

# Front and rear trusses, with substantial tie beams and web braces
for y,label in [(-0.98,"Front"),(0.98,"Rear")]:
    beam(label+" gable tie beam",(-2.05,y,3.55),(2.05,y,3.55),0.20,0.20,cedar_trim)
    beam(label+" king post",(0,y,3.58),(0,y,4.32),0.16,0.18,cedar_trim)
    beam(label+" left truss web",(-1.35,y,3.57),(-0.42,y,4.08),0.13,0.15,cedar_trim)
    beam(label+" right truss web",(1.35,y,3.57),(0.42,y,4.08),0.13,0.15,cedar_trim)

# Fascia and roof battens
beam("Front left fascia",(-2.40,-1.15,3.48),(0,-1.15,4.42),0.13,0.14,dark_wood)
beam("Front right fascia",(0,-1.15,4.42),(2.40,-1.15,3.48),0.13,0.14,dark_wood)
beam("Rear left fascia",(-2.40,1.15,3.48),(0,1.15,4.42),0.13,0.14,dark_wood)
beam("Rear right fascia",(0,1.15,4.42),(2.40,1.15,3.48),0.13,0.14,dark_wood)
for y in [-1.00,-0.70,-0.40,-0.10,0.20,0.50,0.80,1.00]:
    beam("Left roof seam",(-2.25,y,3.56),(0,y,4.42),0.035,0.045,metal,0.006)
    beam("Right roof seam",(0,y,4.42),(2.25,y,3.56),0.035,0.045,metal,0.006)

# Knee braces
for x,label in [(-post_x,"Left"),(post_x,"Right")]:
    beam(label+" front knee brace",(x,-0.04,2.78),(x*1.27,-0.04,3.52),0.19,0.20,cedar_trim)
    beam(label+" rear knee brace",(x,0.08,2.78),(x*1.27,0.08,3.52),0.19,0.20,cedar_trim)

# ---------- Brochure holder: OUTSIDE left post, not over the map ----------
# Rack faces forward (-Y), mounted on the outward/left side of the thick post.
# Its right edge aligns with the post's outer edge, leaving the blank canvas unobstructed.
rack_w = 0.48
rack_h = 1.22
rack_x = -post_x - post_w/2 - rack_w/2 + 0.015
rack_z = 1.95

# Rack backboard and cheeks
cube("Brochure rack backboard",(rack_x,-0.285,rack_z),(rack_w,0.12,rack_h),dark_wood,0.018)
cube("Brochure rack left cheek",(rack_x-rack_w/2+0.025,-0.48,rack_z),(0.055,0.36,rack_h),cedar_trim,0.012)
cube("Brochure rack right cheek",(rack_x+rack_w/2-0.025,-0.48,rack_z),(0.055,0.36,rack_h),cedar_trim,0.012)

# Three open pockets with blank brochure sheets
for i in range(3):
    z = rack_z - 0.37 + i*0.37
    cube("Brochure pocket floor "+str(i+1),(rack_x,-0.50,z),(rack_w-0.10,0.34,0.045),dark_wood,0.01)
    cube("Brochure pocket front lip "+str(i+1),(rack_x,-0.66,z+0.12),(rack_w-0.10,0.055,0.23),cedar_trim,0.01)
    sheet=cube("Blank brochure sheet "+str(i+1),(rack_x,-0.46,z+0.20),
               (rack_w-0.16,0.025,0.30),paper,0.005)
    sheet.rotation_euler[0]=math.radians(-8)

# Mounting plates connect rack to the OUTER side of the left post.
post_outer_x = -post_x-post_w/2
rack_inner_x = rack_x+rack_w/2
for z in (rack_z-0.47,rack_z+0.47):
    cube("Brochure rack side mounting plate",
         ((post_outer_x+rack_inner_x)/2,-0.29,z),
         (abs(rack_inner_x-post_outer_x)+0.10,0.14,0.10),metal,0.008)

# ---------- Ground, camera, lights ----------
cube("Ground plane",(0,0,-0.14),(200,200,0.22),ground,0)

bpy.ops.object.camera_add(location=(6.0,-10.5,5.4))
cam=bpy.context.object
cam.name="Front three-quarter camera"
target=Vector((-0.15,-0.05,2.25))
cam.rotation_euler=(target-cam.location).to_track_quat('-Z','Y').to_euler()
cam.data.lens=48
bpy.context.scene.camera=cam

bpy.ops.object.light_add(type='AREA',location=(1.0,-6.5,8.0))
key=bpy.context.object
key.name="Large softbox"
key.data.energy=2200
key.data.shape='DISK'
key.data.size=6
key.rotation_euler=(Vector((0,0,2.1))-key.location).to_track_quat('-Z','Y').to_euler()

bpy.ops.object.light_add(type='AREA',location=(-5.0,2.0,6.0))
fill=bpy.context.object
fill.name="Warm side fill"
fill.data.energy=1200
fill.data.size=5
fill.rotation_euler=(Vector((0,0,2.0))-fill.location).to_track_quat('-Z','Y').to_euler()

scene=bpy.context.scene
scene.render.engine='BLENDER_EEVEE_NEXT'
scene.render.resolution_x=1600
scene.render.resolution_y=1200
scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG'
scene.world.color=(0.12,0.12,0.12)

# Camera view in viewport
for area in bpy.context.screen.areas:
    if area.type=='VIEW_3D':
        area.spaces.active.region_3d.view_perspective='CAMERA'

# Save native project beside this script
blend_path=bpy.path.abspath("//Trailhead_Kiosk_Textured_Blank_Map.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
print("Saved:",blend_path)
