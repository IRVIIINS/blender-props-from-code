"""
Strip mall -> "CICELY PLAZA"  —  unfinished / abandoned construction site
(Blender 3.x / 4.x / 5.x)
-----------------------------------------------------------------------
Run:  Scripting workspace -> Open/paste -> Run Script.
      Then switch the viewport to Material Preview (or Rendered) to see textures.
      Headless: blender -b -P strip_mall.py

Same construction as the town's hospital / welcome-center scripts:
  * 1 Blender unit = 1 metre, the shop fronts face -Y.
  * Low-poly boxes/prisms merged into ONE object per material
    (SM_stucco, SM_densglass, SM_rubble, ...), UVs in metres, procedural materials.
  * Lettering (signs, graffiti tags) is converted to mesh so the glTF export carries it.

SITE_STATE = "construction" (default) gives:
    [ grocery (gutted) ][ pharmacy (boarded) ][ laundromat (smashed) ][ framed ][ framed ][ half-demolished ]
  * finished-but-dead units: broken storefront glass + shards on the sidewalk, plywood, graffiti
  * two unfinished bays: blue steel columns, yellow gypsum sheathing, OSB patch, bare bar joists,
    partial roof deck, a stalled scissor lift, pallets of block, a slab trench with exposed plumbing
  * end bay half torn down: roof caved in, hanging joists, rubble mounds, twisted steel, rebar
  * in the lot: a burst-main excavation (benched pit, broken PVC / cast-iron / copper lines, standing
    water) with an abandoned excavator nosed into it, orange safety mesh, jersey barriers, spoil pile,
    chain-link fence with a fallen panel, porta-potty, roll-off dumpster, a fallen light pole, cracks,
    weeds and stains.
  NOTE: the pit goes PIT_DEPTH below ground (z < 0). If your Godot terrain sits at y=0 under the lot,
  cut / lower the terrain there or the ground will cover the hole.
"""
import bpy, bmesh, math, random
from mathutils import Vector, Matrix

# =============================== CONFIG ===============================
CLEAR_SCENE   = True
SITE_STATE    = "construction"   # "open" | "abandoned" | "construction"
SEED          = 7                # change for a different scatter of rubble / shards / graffiti
MALL_NAME     = "CICELY PLAZA"
# (sign text, unit width m, sign colour, lit inside?, awning colour or None)
TENANTS = [
    ("GROCERY",    24.0, (1.00, 0.08, 0.05), True,  None),
    ("PHARMACY",   10.0, (0.95, 0.95, 0.95), True,  None),
    ("LAUNDROMAT",  9.0, (0.15, 0.55, 1.00), True,  (0.10, 0.18, 0.40)),
    ("PIZZA",       8.0, (1.00, 0.70, 0.10), True,  (0.45, 0.06, 0.05)),
    ("FOR LEASE",   8.0, (0.60, 0.60, 0.60), False, None),
    ("HARDWARE",   12.0, (1.00, 0.30, 0.05), True,  (0.08, 0.26, 0.12)),
]
# per unit when SITE_STATE == "construction":  "shell" (finished, trashed) | "framed" | "demo"
UNIT_STATES   = ["shell", "shell", "shell", "framed", "framed", "demo"]
DEPTH         = 20.0     # building depth (front wall y=0 -> back wall y=DEPTH)
ROOF_Z        = 5.4      # flat roof height
PARAPET_Z     = 7.0      # normal front parapet top
ANCHOR_PARAPET_Z = 9.2   # tall parapet over the first (anchor) unit
CANOPY_Z      = 3.9      # underside of the covered walkway
CANOPY_D      = 3.2      # walkway depth
SIDEWALK_D    = 5.0      # sidewalk depth in front of the building (canopy sits over it)
ADD_PARKING_LOT = True
LOT_ROWS      = 2        # double-loaded rows of stalls (each row = 2 facing stall lines)
STALL_W, STALL_L, AISLE_W = 2.7, 5.5, 7.2
LOT_LIGHT_H   = 9.0
ADD_PYLON_SIGN = True
PIT_DEPTH     = 2.4      # plumbing excavation depth (construction only)
GRAFFITI_TAGS = ["ANARCHY", "NO EXIT", "WAKE UP", "RIP", "LOST", "CICELY", "RUN", "404", "HELP"]
EXPORT_GLB    = ""       # e.g. "//strip_mall.glb" (relative to the .blend) -> exports when set

CONSTRUCTION = SITE_STATE == "construction"
ABANDONED = SITE_STATE in ("abandoned", "construction")


# ============================ HELPERS ================================
def clear_scene():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for blk in (bpy.data.meshes, bpy.data.materials, bpy.data.curves,
                bpy.data.cameras, bpy.data.lights):
        for b in list(blk):
            if b.users == 0:
                blk.remove(b)
    old = bpy.data.collections.get('StripMall')
    if old:
        bpy.data.collections.remove(old)


def set_in(node, names, value):
    for n in names:
        if n in node.inputs:
            node.inputs[n].default_value = value
            return True
    return False


def new_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    out.location = (900, 0)
    b = nt.nodes.new('ShaderNodeBsdfPrincipled')
    b.location = (600, 0)
    nt.links.new(b.outputs['BSDF'], out.inputs['Surface'])
    return m, nt, b


def uv_vector(nt):
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    nt.links.new(tc.outputs['UV'], mp.inputs['Vector'])
    return mp.outputs['Vector']


def plain_mat(name, color, rough=0.6, metal=0.0):
    m, nt, b = new_mat(name)
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    return m


def set_alpha(m, alpha):
    b = m.node_tree.nodes.get('Principled BSDF')
    set_in(b, ['Alpha'], alpha)
    for attr, val in (('blend_method', 'BLEND'), ('surface_render_method', 'BLENDED')):
        try:
            setattr(m, attr, val)
        except Exception:
            pass
    return m


def emission_mat(name, color, strength):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    em = nt.nodes.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*color, 1)
    em.inputs['Strength'].default_value = strength
    nt.links.new(em.outputs['Emission'], out.inputs['Surface'])
    return m


def glow_mat(name, color, strength, rough=0.35):
    """Principled + emission: survives glTF export as base colour + emissive."""
    m = plain_mat(name, color, rough)
    b = m.node_tree.nodes.get('Principled BSDF')
    set_in(b, ['Emission Color', 'Emission'], (*color, 1))
    set_in(b, ['Emission Strength'], strength)
    return m


def noise_mat(name, color, var=0.15, scale=3.0, bump=0.1, bump_scale=60.0, rough=0.8, metal=0.0):
    """Colour variation + fine bump from 3D noise (object space)."""
    m, nt, b = new_mat(name)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    n1 = nt.nodes.new('ShaderNodeTexNoise')
    n1.inputs['Scale'].default_value = scale
    n2 = nt.nodes.new('ShaderNodeTexNoise')
    n2.inputs['Scale'].default_value = bump_scale
    nt.links.new(tc.outputs['Object'], n1.inputs['Vector'])
    nt.links.new(tc.outputs['Object'], n2.inputs['Vector'])
    ma = nt.nodes.new('ShaderNodeMath')
    ma.operation = 'MULTIPLY_ADD'
    nt.links.new(n1.outputs['Fac'], ma.inputs[0])
    ma.inputs[1].default_value = 2 * var
    ma.inputs[2].default_value = 1 - var
    mix = nt.nodes.new('ShaderNodeMixRGB')
    mix.blend_type = 'MULTIPLY'
    mix.inputs['Fac'].default_value = 1.0
    mix.inputs['Color1'].default_value = (*color, 1)
    nt.links.new(ma.outputs['Value'], mix.inputs['Color2'])
    nt.links.new(mix.outputs['Color'], b.inputs['Base Color'])
    bp = nt.nodes.new('ShaderNodeBump')
    bp.inputs['Strength'].default_value = bump
    bp.inputs['Distance'].default_value = 0.02
    nt.links.new(n2.outputs['Fac'], bp.inputs['Height'])
    nt.links.new(bp.outputs['Normal'], b.inputs['Normal'])
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    return m


def brick_mat(name, c1, c2, mortar, bw, rh, ms, bump):
    """Real-scale brick/block coursing (UVs are in metres)."""
    m, nt, b = new_mat(name)
    vec = uv_vector(nt)
    br = nt.nodes.new('ShaderNodeTexBrick')
    br.inputs['Color1'].default_value = (*c1, 1)
    br.inputs['Color2'].default_value = (*c2, 1)
    br.inputs['Mortar'].default_value = (*mortar, 1)
    br.inputs['Scale'].default_value = 1.0
    br.inputs['Mortar Size'].default_value = ms
    br.inputs['Mortar Smooth'].default_value = 0.1
    br.inputs['Brick Width'].default_value = bw
    br.inputs['Row Height'].default_value = rh
    nt.links.new(vec, br.inputs['Vector'])
    nz = nt.nodes.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 1.2
    tc = nt.nodes.new('ShaderNodeTexCoord')
    nt.links.new(tc.outputs['Object'], nz.inputs['Vector'])
    ma = nt.nodes.new('ShaderNodeMath')
    ma.operation = 'MULTIPLY_ADD'
    nt.links.new(nz.outputs['Fac'], ma.inputs[0])
    ma.inputs[1].default_value = 0.5
    ma.inputs[2].default_value = 0.75
    mix = nt.nodes.new('ShaderNodeMixRGB')
    mix.blend_type = 'MULTIPLY'
    mix.inputs['Fac'].default_value = 1.0
    nt.links.new(br.outputs['Color'], mix.inputs['Color1'])
    nt.links.new(ma.outputs['Value'], mix.inputs['Color2'])
    nt.links.new(mix.outputs['Color'], b.inputs['Base Color'])
    bp = nt.nodes.new('ShaderNodeBump')
    bp.inputs['Strength'].default_value = bump
    bp.inputs['Distance'].default_value = 0.02
    nt.links.new(br.outputs['Fac'], bp.inputs['Height'])
    nt.links.new(bp.outputs['Normal'], b.inputs['Normal'])
    b.inputs['Roughness'].default_value = 0.85
    return m


MATS = {}
GRAFFITI_COLS = {
    'g_pink': (0.95, 0.15, 0.50), 'g_cyan': (0.05, 0.60, 0.90), 'g_lime': (0.45, 0.90, 0.10),
    'g_red': (0.85, 0.04, 0.04), 'g_orange': (1.00, 0.45, 0.05), 'g_purple': (0.45, 0.15, 0.85),
    'g_white': (0.92, 0.92, 0.90), 'g_yellow': (1.00, 0.85, 0.10),
}


def build_materials():
    dead = ABANDONED
    MATS['brick'] = brick_mat('RedBrick', (0.42, 0.10, 0.06), (0.32, 0.07, 0.045),
                              (0.55, 0.53, 0.50), 0.225, 0.075, 0.010, 0.6)
    MATS['block'] = brick_mat('SplitFaceBlock', (0.52, 0.47, 0.40), (0.47, 0.42, 0.36),
                              (0.40, 0.38, 0.34), 0.4, 0.2, 0.008, 0.3)
    MATS['cmu'] = brick_mat('GreyCMU', (0.50, 0.50, 0.48), (0.45, 0.45, 0.43),
                            (0.36, 0.36, 0.34), 0.4, 0.2, 0.01, 0.4)
    MATS['stucco'] = noise_mat('TanStucco', (0.58, 0.47, 0.34), 0.12, 3, 0.25, 140)
    MATS['stucco_light'] = noise_mat('CreamStucco', (0.70, 0.63, 0.50), 0.10, 3, 0.25, 140)
    MATS['coping'] = noise_mat('Coping', (0.75, 0.72, 0.66), 0.08, 4, 0.05, 80)
    MATS['roof'] = noise_mat('WhiteRoof', (0.86, 0.87, 0.86), 0.05, 4, 0.1, 100, 0.7)
    MATS['concrete'] = noise_mat('Concrete', (0.50, 0.50, 0.48), 0.12, 8, 0.05, 80, 0.85)
    MATS['asphalt'] = noise_mat('Asphalt', (0.07, 0.07, 0.075), 0.20, 6, 0.15, 120, 0.92)
    MATS['frame'] = plain_mat('DarkBronze', (0.05, 0.045, 0.04), 0.4, 0.6)
    MATS['glass'] = plain_mat('DarkGlass', (0.015, 0.04, 0.065), 0.04, 0.65)
    MATS['shop_glow'] = (plain_mat('DarkGlass', (0.015, 0.04, 0.065), 0.04, 0.65) if dead
                         else glow_mat('ShopGlow', (0.95, 0.62, 0.32), 0.9, 0.1))
    MATS['metal'] = plain_mat('Metal', (0.6, 0.62, 0.65), 0.4, 0.8)
    MATS['canopy'] = plain_mat('CanopyGrey', (0.30, 0.30, 0.32), 0.5, 0.5)
    MATS['door_metal'] = plain_mat('ServiceDoor', (0.33, 0.35, 0.36), 0.55, 0.4)
    MATS['sign_cabinet'] = plain_mat('SignCabinet', (0.01, 0.01, 0.012), 0.35, 0.2)
    MATS['pylon_face'] = (plain_mat('PylonFaceDead', (0.35, 0.35, 0.33), 0.6) if dead
                          else glow_mat('PylonFace', (0.92, 0.90, 0.82), 1.2))
    MATS['text_black'] = plain_mat('TextBlack', (0.02, 0.02, 0.02), 0.4)
    MATS['lamp'] = (plain_mat('LampDead', (0.25, 0.25, 0.22), 0.3) if dead
                    else emission_mat('LampGlow', (1.0, 0.88, 0.65), 6.0))
    MATS['paint_white'] = plain_mat('PaintWhite', (0.55, 0.55, 0.52) if dead else (0.85, 0.85, 0.82), 0.8)
    MATS['paint_yellow'] = plain_mat('PaintYellow', (0.85, 0.62, 0.06), 0.6)
    MATS['plywood'] = noise_mat('Plywood', (0.55, 0.42, 0.26), 0.15, 5, 0.2, 90, 0.9)
    MATS['dumpster'] = plain_mat('DumpsterGreen', (0.08, 0.22, 0.12), 0.6, 0.3)
    # --- construction / ruin set ---
    MATS['densglass'] = noise_mat('YellowSheathing', (0.80, 0.62, 0.03), 0.10, 4, 0.08, 60, 0.75)
    MATS['osb'] = noise_mat('OSB', (0.62, 0.44, 0.24), 0.25, 18, 0.3, 140, 0.9)
    MATS['steel_blue'] = plain_mat('BluePrimedSteel', (0.12, 0.28, 0.50), 0.55, 0.4)
    MATS['joist'] = noise_mat('PrimerGreySteel', (0.36, 0.37, 0.38), 0.10, 5, 0.05, 80, 0.6, 0.5)
    MATS['metal_deck'] = noise_mat('GalvDeck', (0.55, 0.57, 0.58), 0.08, 3, 0.05, 40, 0.5, 0.7)
    MATS['rust'] = noise_mat('RustySteel', (0.33, 0.14, 0.06), 0.30, 6, 0.3, 120, 0.8, 0.3)
    MATS['rubble'] = noise_mat('Rubble', (0.40, 0.39, 0.36), 0.30, 9, 0.6, 50, 0.95)
    MATS['dirt'] = noise_mat('Dirt', (0.27, 0.18, 0.10), 0.25, 4, 0.4, 60, 0.95)
    MATS['mud'] = noise_mat('Mud', (0.15, 0.11, 0.07), 0.20, 5, 0.2, 40, 0.45)
    MATS['gravel'] = noise_mat('Gravel', (0.42, 0.41, 0.39), 0.30, 25, 0.6, 200, 0.95)
    MATS['water'] = plain_mat('MurkyWater', (0.03, 0.04, 0.035), 0.03, 0.0)
    MATS['lumber'] = noise_mat('Lumber', (0.66, 0.50, 0.30), 0.15, 8, 0.1, 100, 0.85)
    MATS['pvc'] = plain_mat('WhitePVC', (0.82, 0.82, 0.78), 0.45)
    MATS['cast_iron'] = noise_mat('CastIron', (0.08, 0.075, 0.07), 0.3, 6, 0.2, 80, 0.7, 0.5)
    MATS['copper'] = plain_mat('Copper', (0.55, 0.27, 0.12), 0.35, 0.9)
    MATS['machine_yellow'] = noise_mat('MachineYellow', (0.80, 0.52, 0.04), 0.18, 3, 0.1, 60, 0.55, 0.1)
    MATS['machine_dark'] = noise_mat('MachineDark', (0.05, 0.05, 0.05), 0.2, 4, 0.2, 60, 0.7, 0.3)
    MATS['lift_orange'] = noise_mat('LiftOrange', (0.85, 0.22, 0.04), 0.12, 3, 0.1, 60, 0.6)
    MATS['potty'] = plain_mat('PortaPotty', (0.12, 0.30, 0.16), 0.6)
    MATS['interior_dark'] = plain_mat('InteriorDark', (0.02, 0.02, 0.02), 0.9)
    MATS['glass_shard'] = plain_mat('GlassShard', (0.60, 0.70, 0.74), 0.04, 0.6)
    MATS['banner'] = plain_mat('VinylBanner', (0.80, 0.80, 0.76), 0.6)
    MATS['crack'] = plain_mat('Crack', (0.015, 0.015, 0.015), 0.95)
    MATS['stain'] = set_alpha(plain_mat('Stain', (0.04, 0.035, 0.03), 0.9), 0.55)
    MATS['weeds'] = noise_mat('Weeds', (0.22, 0.30, 0.08), 0.3, 10, 0.2, 60, 0.9)
    MATS['chainlink'] = set_alpha(plain_mat('ChainLink', (0.22, 0.23, 0.24), 0.5, 0.8), 0.3)
    MATS['safety_mesh'] = set_alpha(plain_mat('SafetyMesh', (1.0, 0.35, 0.04), 0.7), 0.75)
    MATS['g_black'] = plain_mat('GraffitiBlack', (0.02, 0.02, 0.02), 0.6)
    for k, c in GRAFFITI_COLS.items():
        MATS[k] = plain_mat('Graffiti_' + k[2:], c, 0.55)
    for i, t in enumerate(TENANTS):
        name, _w, col, lit, awning = t
        if ABANDONED or not lit:
            MATS['sign%d' % i] = plain_mat('SignDead%d' % i, tuple(c * 0.25 for c in col), 0.5)
        else:
            MATS['sign%d' % i] = glow_mat('SignText%d' % i, col, 4.0)
        if awning:
            MATS['awning%d' % i] = noise_mat('Awning%d' % i, awning, 0.10, 6, 0.1, 200, 0.9)


# =========================== GEOMETRY BUILDER =========================
def _cone(bm, segs, r1, r2, depth, M):
    try:
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                              radius1=r1, radius2=r2, depth=depth, matrix=M)
    except TypeError:
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                              diameter1=r1, diameter2=r2, depth=depth, matrix=M)


class Builder:
    """Collects geometry per material (world space) and creates one object per material.
    push()/pop() a transform to build props (excavator, lift...) in their own local space."""
    BOX_FACES = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (1, 2, 6, 5), (3, 0, 4, 7)]
    BOX_NORMALS = [(0, 0, -1), (0, 0, 1), (0, -1, 0), (0, 1, 0), (1, 0, 0), (-1, 0, 0)]

    def __init__(self):
        self.bms = {}
        self.stack = [Matrix.Identity(4)]
        self.single_sided = set()          # decal-type keys: keep winding, no normal recalc

    @property
    def xf(self):
        return self.stack[-1]

    def push(self, m):
        self.stack.append(self.xf @ m)

    def pop(self):
        self.stack.pop()

    def bm(self, key):
        if key not in self.bms:
            bm = bmesh.new()
            bm.loops.layers.uv.new('UVMap')
            self.bms[key] = bm
        return self.bms[key]

    def box(self, key, center, dims, rot_z=0.0, rot_x=0.0, rot=None):
        bm = self.bm(key)
        uv = bm.loops.layers.uv.active
        w, d, h = dims
        hx, hy, hz = w / 2, d / 2, h / 2
        cx, cy, cz = center
        corners = [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
                   (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]
        r = rot if rot is not None else Matrix.Rotation(rot_z, 3, 'Z') @ Matrix.Rotation(rot_x, 3, 'X')
        M = self.xf
        vs = [bm.verts.new(M @ (r @ Vector(c) + Vector((cx, cy, cz)))) for c in corners]
        for fi, idx in enumerate(self.BOX_FACES):
            f = bm.faces.new([vs[i] for i in idx])
            n = self.BOX_NORMALS[fi]
            for loop, i in zip(f.loops, idx):
                x, y, z = corners[i]
                if abs(n[2]) > 0.5:
                    loop[uv].uv = (x + cx, y + cy)
                elif abs(n[1]) > 0.5:
                    loop[uv].uv = (x + cx, z + cz)
                else:
                    loop[uv].uv = (y + cy, z + cz)

    def span(self, key, x0, x1, y0, y1, z0, z1):
        """Axis-aligned box from min/max corners (easier for layouts)."""
        self.box(key, ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2),
                 (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)))

    def beam(self, key, p0, p1, w, h):
        """Rectangular member from p0 to p1 (steel, lumber, boom arms)."""
        p0, p1 = Vector(p0), Vector(p1)
        d = p1 - p0
        if d.length < 1e-5:
            return
        rot = d.to_track_quat('X', 'Z').to_matrix()
        self.box(key, (p0 + p1) / 2, (d.length, w, h), rot=rot)

    def prism(self, key, pts, z0, z1):
        bm = self.bm(key)
        uv = bm.loops.layers.uv.active
        M = self.xf
        lo = [bm.verts.new(M @ Vector((x, y, z0))) for x, y in pts]
        hi = [bm.verts.new(M @ Vector((x, y, z1))) for x, y in pts]
        for verts, zz in ((lo[::-1], z0), (hi, z1)):
            f = bm.faces.new(verts)
            for l, (x, y) in zip(f.loops, (pts[::-1] if zz == z0 else pts)):
                l[uv].uv = (x, y)
        n = len(pts)
        for i in range(n):
            j = (i + 1) % n
            f = bm.faces.new((lo[i], lo[j], hi[j], hi[i]))
            dx, dy = pts[j][0] - pts[i][0], pts[j][1] - pts[i][1]
            L = math.hypot(dx, dy) or 1.0
            s0 = pts[i][0] * dx / L + pts[i][1] * dy / L
            for l, (s, z) in zip(f.loops, ((s0, z0), (s0 + L, z0), (s0 + L, z1), (s0, z1))):
                l[uv].uv = (s, z)

    def cyl(self, key, c, r1, r2, h, segs=12, scale=None):
        M = self.xf @ Matrix.Translation(c)
        if scale:
            M = M @ Matrix.Diagonal((*scale, 1.0))
        _cone(self.bm(key), segs, r1, r2, h, M)

    def tube(self, key, p0, p1, r, segs=8, r2=None):
        """Round member from p0 to p1 (pipes, poles, rebar, hydraulic rams)."""
        p0, p1 = Vector(p0), Vector(p1)
        d = p1 - p0
        if d.length < 1e-5:
            return
        q = d.to_track_quat('Z', 'Y').to_matrix().to_4x4()
        M = self.xf @ Matrix.Translation((p0 + p1) / 2) @ q
        _cone(self.bm(key), segs, r, r if r2 is None else r2, d.length, M)

    def face(self, key, pts):
        """Single-sided flat polygon (decals: graffiti, shards, stains, puddles, cracks).
        Winding is counter-clockwise around the side that should be visible."""
        bm = self.bm(key)
        uv = bm.loops.layers.uv.active
        self.single_sided.add(key)
        vs = [bm.verts.new(self.xf @ Vector(p)) for p in pts]
        try:
            f = bm.faces.new(vs)
        except ValueError:
            return
        n = f.normal
        ax = max(range(3), key=lambda a: abs(n[a]))
        a, b = [(1, 2), (0, 2), (0, 1)][ax]
        for l in f.loops:
            l[uv].uv = (l.vert.co[a], l.vert.co[b])

    def finish(self, coll):
        for key, bm in self.bms.items():
            if key not in self.single_sided:
                bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
            me = bpy.data.meshes.new(key)
            bm.to_mesh(me)
            bm.free()
            me.materials.append(MATS[key])
            ob = bpy.data.objects.new('SM_' + key, me)
            coll.objects.link(ob)


TEXTS = []


def add_text(coll, body, loc, size, mat, rot=(math.pi / 2, 0, 0), extrude=0.06, bold=0.02):
    cu = bpy.data.curves.new('txt_' + body[:8], 'FONT')
    cu.body = body
    cu.size = size
    cu.align_x = 'CENTER'
    cu.align_y = 'CENTER'
    cu.extrude = extrude
    cu.offset = bold
    ob = bpy.data.objects.new('Text_' + body[:8].replace(' ', '_'), cu)
    ob.location = loc
    ob.rotation_euler = rot
    ob.data.materials.append(mat)
    coll.objects.link(ob)
    TEXTS.append(ob)
    return ob


def fit_text(coll, body, cx, y, zc, max_w, max_h, mat):
    """Sign lettering sized to fit a sign band (Blender's font is ~0.62 em wide per glyph)."""
    if ABANDONED:   # a few letters have fallen off
        body = ''.join(' ' if (k * 7 + len(body)) % 5 == 0 and ch != ' ' else ch
                       for k, ch in enumerate(body))
    size = min(max_h, max_w / max(1, len(body)) / 0.62)
    return add_text(coll, body, (cx, y, zc), size, mat, extrude=0.08, bold=0.01)


def texts_to_mesh(coll):
    """Bake FONT curves into mesh so the glTF export keeps the lettering."""
    dg = bpy.context.evaluated_depsgraph_get()
    for ob in TEXTS:
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
        name, mw = ob.name, ob.matrix_world.copy()
        cu = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        bpy.data.curves.remove(cu)
        me.name = name
        mo = bpy.data.objects.new(name, me)
        mo.matrix_world = mw
        coll.objects.link(mo)


# ======================= DECALS: GRAFFITI / GROUND =====================
WALL_FRONT = (Vector((1, 0, 0)), Vector((0, -1, 0)))    # (u along wall, outward normal)
WALL_BACK = (Vector((-1, 0, 0)), Vector((0, 1, 0)))
WALL_RIGHT = (Vector((0, 1, 0)), Vector((1, 0, 0)))


def blob(B, key, origin, u, v, n, rx, ry, off, rng, segs=14):
    pts = []
    for k in range(segs):
        a = 2 * math.pi * k / segs
        j = rng.uniform(0.82, 1.12)
        pts.append(origin + u * (math.cos(a) * rx * j) + v * (math.sin(a) * ry * j) + n * off)
    B.face(key, pts)


TAG_STATE = [list(GRAFFITI_TAGS), 0]


def graffiti(B, coll, rng, center, wall, w, h, tag=None, mural=False):
    """Spray-paint piece on a wall: outlined bubble blobs, a tag word with black outline, drips."""
    u, n = wall
    v = Vector((0, 0, 1))
    o = Vector(center)
    cols = list(GRAFFITI_COLS)
    rng.shuffle(cols)
    fill, ink = cols[0], cols[1]
    nblobs = rng.randint(2, 4) if mural else rng.randint(0, 2)
    for k in range(nblobs):
        c = o + u * rng.uniform(-w * 0.35, w * 0.35) + v * rng.uniform(-h * 0.15, h * 0.15)
        rx, ry = rng.uniform(w * 0.12, w * 0.3), rng.uniform(h * 0.25, h * 0.45)
        blob(B, 'g_black', c, u, v, n, rx * 1.08, ry * 1.1, 0.010, rng)
        key = cols[(k + 2) % len(cols)] if mural else fill
        blob(B, key, c, u, v, n, rx, ry, 0.014, rng)
        for d in range(rng.randint(1, 3)):              # paint drips
            x = rng.uniform(-rx * 0.6, rx * 0.6)
            L = rng.uniform(0.15, 0.6)
            b0 = c + u * x - v * (ry * 0.8) + n * 0.016
            B.face(key, [b0 - u * 0.02 - v * L, b0 + u * 0.02 - v * L, b0 + u * 0.025, b0 - u * 0.025])
    TAG_STATE[1] += 1
    body = tag or TAG_STATE[0][TAG_STATE[1] % len(TAG_STATE[0])]
    size = min(h * 0.55, w / max(1, len(body)) / 0.62)
    rot = Matrix((u, v, n)).transposed() @ Matrix.Rotation(rng.uniform(-0.12, 0.12), 3, 'Z')
    eul = rot.to_euler()
    add_text(coll, body, o + n * 0.018, size, MATS['g_black'], rot=eul, extrude=0.0, bold=size * 0.07)
    add_text(coll, body, o + n * 0.022, size, MATS[ink], rot=eul, extrude=0.0, bold=0.0)


def ground_blob(B, key, x, y, z, rx, ry, rng, segs=12):
    blob(B, key, Vector((x, y, z)), Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1)),
         rx, ry, 0.0, rng, segs)


def crack(B, rng, x, y, z, length, ang):
    """Zig-zag crack strip lying on a ground surface."""
    p = Vector((x, y, z))
    for k in range(rng.randint(4, 8)):
        ang += rng.uniform(-0.6, 0.6)
        step = length / 6
        q = p + Vector((math.cos(ang), math.sin(ang), 0)) * step
        d = (q - p).normalized()
        side = Vector((-d.y, d.x, 0)) * rng.uniform(0.02, 0.05)
        B.face('crack', [p - side, q - side, q + side, p + side])
        if rng.random() < 0.3:                                  # weeds growing in it
            B.cyl('weeds', (q.x, q.y, z + 0.12), 0.1, 0.0, 0.25, 4)
        p = q


def weeds(B, rng, x, y, z, n=5, spread=0.4):
    for _ in range(n):
        h = rng.uniform(0.2, 0.6)
        B.cyl('weeds', (x + rng.uniform(-spread, spread), y + rng.uniform(-spread, spread), z + h / 2),
              rng.uniform(0.06, 0.14), 0.0, h, 4)


# ============================ PIECES ==================================
def broken_pane(B, rng, xa, xb, za, zb, y, ground_z=0.15):
    """Smashed glazing: shards still stuck in the frame + broken glass on the ground."""
    r = rng.random()
    if r < 0.15:
        B.span('glass', xa, xb, y - 0.03, y + 0.03, za, zb)
        return
    W, H = xb - xa, zb - za
    yf = y - 0.035
    P = lambda x, z: Vector((x, yf, z))
    corners = [P(xa, za), P(xb, za), P(xb, zb), P(xa, zb)]
    inward = [Vector((0, 0, 1)), Vector((-1, 0, 0)), Vector((0, 0, -1)), Vector((1, 0, 0))]
    edges = [0] if r < 0.5 else [0, 1, 2, 3]
    for e in edges:
        a, b = corners[e], corners[(e + 1) % 4]
        nseg = rng.randint(2, 4)
        for k in range(nseg):
            pa, pb = a.lerp(b, k / nseg), a.lerp(b, (k + 1) / nseg)
            depth = rng.uniform(0.08, 0.38) * min(W, H)
            tip = pa.lerp(pb, rng.uniform(0.2, 0.8)) + inward[e] * depth
            B.face('glass_shard', [pa, pb, tip])         # CCW in (x,z) -> faces -Y
    for _ in range(rng.randint(4, 10)):                   # glass on the ground
        cx, cy = rng.uniform(xa, xb), y - rng.uniform(0.2, 1.8)
        s = rng.uniform(0.05, 0.2)
        a0 = rng.uniform(0, 6.28)
        pts = [Vector((cx + math.cos(a0 + t) * s * rng.uniform(0.5, 1.2),
                       cy + math.sin(a0 + t) * s * rng.uniform(0.5, 1.2), ground_z + 0.004))
               for t in (0, 2.2, 4.1)]
        B.face('glass_shard', pts)


def storefront(B, i, x0, x1, lit, boarded, broken=False, rng=None):
    """Glass shopfront with kneewall, mullions, centred double door and transom."""
    t = 0.09
    pier = 0.45
    gx0, gx1 = x0 + pier, x1 - pier
    W = gx1 - gx0
    z_knee, z_head = 0.45, 3.1
    glass = 'shop_glow' if lit else 'glass'
    B.span('block', gx0, gx1, -0.10, 0.0, 0.0, z_knee)                     # kneewall
    B.span('frame', gx0, gx1, -0.14, -0.04, z_head - t, z_head)            # head
    B.span('frame', gx0, gx1, -0.14, -0.04, z_knee, z_knee + t)            # sill
    B.span('frame', gx0, gx1, -0.14, -0.04, z_head + 0.45, z_head + 0.45 + t)
    n = max(2, round(W / 1.6))
    dc, dw = (gx0 + gx1) / 2, 1.9
    for k in range(n):                                                     # panes
        xa, xb = gx0 + k * W / n, gx0 + (k + 1) * W / n
        if broken:
            broken_pane(B, rng, xa + t / 2, xb - t / 2, z_knee + t, z_head - t, -0.03)
            broken_pane(B, rng, xa + t / 2, xb - t / 2, z_head, z_head + 0.45, -0.03)
        else:
            B.span(glass, xa, xb, -0.06, 0.0, z_knee, z_head)
            B.span('glass', xa, xb, -0.06, 0.0, z_head, z_head + 0.45)
    for k in range(n + 1):
        x = gx0 + k * W / n
        B.span('frame', x - t / 2, x + t / 2, -0.14, -0.04, z_knee, z_head + 0.45)
    # door: notched into the kneewall, metal push bars
    B.span('frame', dc - dw / 2 - t, dc + dw / 2 + t, -0.16, -0.04, 0.0, 2.35)
    if broken:
        broken_pane(B, rng, dc - dw / 2, dc, 0.1, 2.25, -0.15)
        broken_pane(B, rng, dc, dc + dw / 2, 0.1, 2.25, -0.15)
    else:
        B.span(glass, dc - dw / 2, dc + dw / 2, -0.18, -0.12, 0.08, 2.25)
    B.span('frame', dc - t / 2, dc + t / 2, -0.20, -0.10, 0.0, 2.35)
    for s in (-1, 1):
        B.span('metal', dc + s * 0.55 - 0.3, dc + s * 0.55 + 0.3, -0.26, -0.20, 1.0, 1.06)
    if boarded:
        # plywood sheets over the glass, a few left missing
        x = gx0
        k = 0
        while x < gx1 - 0.2:
            w = min(1.22, gx1 - x)
            if (k + i) % 5 != 3:
                B.span('plywood', x + 0.02, x + w - 0.02, -0.24, -0.20, 0.3, 2.74)
            x += 1.22
            k += 1


def awning(B, key, x0, x1, z_top, torn=False):
    """Sloped fabric awning with a front valance (low-poly). torn -> frame only on one half."""
    d, drop = 1.5, 0.7
    ang = math.atan2(drop, d)
    L = math.hypot(d, drop)
    xm = (x0 + x1) / 2 if torn else x1
    B.box(key, ((x0 + xm) / 2, -d / 2 - 0.1, z_top - drop / 2), (xm - x0, L, 0.05), rot_x=ang)
    B.span(key, x0, xm, -d - 0.15, -d - 0.1, z_top - drop - 0.3, z_top - drop)
    if torn:   # bare frame + a hanging flap
        B.beam('metal', (xm, -d - 0.1, z_top - drop), (x1, -d - 0.1, z_top - drop), 0.04, 0.04)
        B.beam('metal', (xm, -0.1, z_top), (x1, -0.1, z_top), 0.04, 0.04)
        B.box(key, (xm + 0.4, -d - 0.12, z_top - drop - 0.6), (0.7, 0.03, 1.2), rot_z=0.2)
    for x in (x0, x1):
        B.box('metal' if torn else key, (x, -d / 2 - 0.1, z_top - drop / 2), (0.05, L, 0.05), rot_x=ang)


def lot_light(B, x, y, h, state="ok"):
    B.cyl('concrete', (x, y, 0.4), 0.35, 0.35, 0.8, 10)
    if state == "fallen":           # snapped at the base, lying across the stalls
        B.tube('metal', (x, y, 0.8), (x, y, 1.3), 0.11, 8)
        tip = Vector((x + h * 0.95, y + 1.2, 0.16))
        B.tube('metal', (x + 0.4, y + 0.05, 0.14), tip, 0.1, 8)
        B.box('metal', tip + Vector((0.3, 0.1, 0.05)), (0.7, 0.5, 0.25), rot_z=0.3)
        return
    B.cyl('metal', (x, y, 0.8 + h / 2), 0.11, 0.08, h, 8)
    for s in (-1, 1):                                      # twin shoebox heads
        if state == "headless" and s == 1:
            B.beam('metal', (x, y, h + 0.6), (x + 0.5, y, h + 0.3), 0.08, 0.08)   # bent bracket
            continue
        hx = x + s * 0.9
        B.span('metal', min(x, hx), max(x, hx), y - 0.06, y + 0.06, h + 0.55, h + 0.65)
        B.span('metal', hx - 0.35, hx + 0.35, y - 0.25, y + 0.25, h + 0.5, h + 0.75)
        B.span('lamp', hx - 0.3, hx + 0.3, y - 0.2, y + 0.2, h + 0.48, h + 0.5)


def bollard(B, x, y):
    B.cyl('paint_yellow', (x, y, 0.6), 0.11, 0.11, 1.0, 10)        # LotBollard + cap like the gas station
    B.cyl('paint_yellow', (x, y, 1.13), 0.11, 0.04, 0.06, 10)


def bar_joist(B, key, x, y0, y1, z_top, depth=0.7):
    """Open-web steel joist spanning along Y."""
    zb = z_top - depth
    B.span(key, x - 0.05, x + 0.05, y0, y1, z_top - 0.08, z_top)
    B.span(key, x - 0.04, x + 0.04, y0 + 0.4, y1 - 0.4, zb, zb + 0.07)
    n = max(2, int((y1 - y0 - 0.8) / 0.9))
    step = (y1 - y0 - 0.8) / n
    for k in range(n):
        ya, yb = y0 + 0.4 + k * step, y0 + 0.4 + (k + 1) * step
        if k % 2 == 0:
            B.beam(key, (x, ya, zb + 0.04), (x, yb, z_top - 0.04), 0.035, 0.035)
        else:
            B.beam(key, (x, ya, z_top - 0.04), (x, yb, zb + 0.04), 0.035, 0.035)


def rubble_mound(B, rng, x, y, r, h, keys=('rubble',)):
    B.cyl(rng.choice(keys), (x, y, h / 2), r, r * 0.25, h, 7, scale=(1.0, rng.uniform(0.6, 1.0), 1.0))
    for _ in range(int(r * 6)):                            # chunks on and around it
        a, d = rng.uniform(0, 6.28), rng.uniform(0.2, 1.3) * r
        cx, cy = x + math.cos(a) * d, y + math.sin(a) * d
        cz = max(0.1, h * (1 - d / r) * 0.9)
        s = rng.uniform(0.15, 0.6)
        B.box(rng.choice(('rubble', 'rubble', 'cmu', 'concrete', 'stucco')),
              (cx, cy, cz), (s, s * rng.uniform(0.5, 1), s * rng.uniform(0.3, 0.8)),
              rot_z=rng.uniform(0, 3), rot_x=rng.uniform(-0.6, 0.6))


def steel_heap(B, rng, x, y, n=22, L=(2.0, 6.5)):
    """Pile of twisted/torn steel members (like the demolition photos)."""
    for _ in range(n):
        a = rng.uniform(0, math.pi)
        l = rng.uniform(*L)
        c = Vector((x + rng.uniform(-1.5, 1.5), y + rng.uniform(-1.5, 1.5), rng.uniform(0.1, 1.3)))
        d = Vector((math.cos(a), math.sin(a), rng.uniform(-0.35, 0.35))).normalized() * l / 2
        key = rng.choice(('rust', 'rust', 'joist', 'metal_deck'))
        if rng.random() < 0.35:                            # bent member = two pieces with a kink
            kink = c + Vector((rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5), rng.uniform(0.2, 0.8)))
            B.beam(key, c - d, kink, 0.12, 0.12)
            B.beam(key, kink, c + d, 0.12, 0.12)
        else:
            B.beam(key, c - d, c + d, rng.uniform(0.06, 0.18), rng.uniform(0.06, 0.25))


def rebar_bundle(B, rng, x, y, ang, L=6.0, n=9):
    d = Vector((math.cos(ang), math.sin(ang), 0))
    for k in range(n):
        off = Vector((-d.y, d.x, 0)) * rng.uniform(-0.25, 0.25)
        z = 0.08 + rng.uniform(0, 0.15)
        p0 = Vector((x, y, z)) + off - d * L / 2
        p1 = Vector((x, y, z)) + off + d * L / 2 + Vector((0, 0, rng.uniform(0, 0.4)))
        B.tube('rust', p0, p1, 0.012, 4)


def pallet(B, x, y, rot=0.0, load='cmu', layers=3):
    B.push(Matrix.Translation((x, y, 0)) @ Matrix.Rotation(rot, 4, 'Z'))
    for k in range(3):
        B.span('lumber', -0.6, 0.6, -0.5 + k * 0.45, -0.4 + k * 0.45, 0.0, 0.1)
    for k in range(5):
        B.span('lumber', -0.6 + k * 0.28, -0.5 + k * 0.28, -0.5, 0.5, 0.1, 0.14)
    if load == 'cmu':
        for lz in range(layers):
            for ix in range(3):
                for iy in range(2):
                    B.span('cmu', -0.6 + ix * 0.4 + 0.01, -0.2 + ix * 0.4 - 0.01,
                           -0.4 + iy * 0.4 + 0.01, iy * 0.4 - 0.01, 0.14 + lz * 0.2, 0.33 + lz * 0.2)
    B.pop()


def lumber_pile(B, rng, x, y, rot=0.0):
    B.push(Matrix.Translation((x, y, 0)) @ Matrix.Rotation(rot, 4, 'Z'))
    for lz in range(4):
        for ix in range(5 - lz):
            B.box('lumber', (-0.5 + ix * 0.22 + lz * 0.1, rng.uniform(-0.2, 0.2), 0.05 + lz * 0.1),
                  (0.09, 4.8, 0.09), rot_z=rng.uniform(-0.03, 0.03))
    B.pop()


def porta_potty(B, x, y, rot=0.0):
    B.push(Matrix.Translation((x, y, 0)) @ Matrix.Rotation(rot, 4, 'Z'))
    B.span('potty', -0.55, 0.55, -0.55, 0.55, 0.0, 2.2)
    B.span('pvc', -0.62, 0.62, -0.62, 0.62, 2.2, 2.32)
    B.span('pvc', -0.4, 0.4, -0.58, -0.55, 0.1, 2.0)          # door panel
    B.span('frame', -0.3, -0.2, -0.6, -0.58, 1.0, 1.1)        # latch
    B.tube('pvc', (0.35, 0.35, 2.3), (0.35, 0.35, 2.6), 0.05, 6)
    B.pop()


def rolloff(B, x, y, rot=0.0, L=6.0, W=2.4, H=1.6):
    B.push(Matrix.Translation((x, y, 0)) @ Matrix.Rotation(rot, 4, 'Z'))
    B.span('dumpster', -L / 2, L / 2, -W / 2, W / 2, 0.15, 0.3)
    for s in (-1, 1):
        B.span('dumpster', -L / 2, L / 2, s * W / 2 - 0.05, s * W / 2 + 0.05, 0.15, H)
        B.span('dumpster', s * L / 2 - 0.05, s * L / 2 + 0.05, -W / 2, W / 2, 0.15, H)
        B.span('rust', -L / 2, L / 2, s * 0.6 - 0.08, s * 0.6 + 0.08, 0.0, 0.15)   # skids
    for k in range(5):
        xx = -L / 2 + 0.6 + k * (L - 1.2) / 4
        for s in (-1, 1):
            B.span('dumpster', xx - 0.06, xx + 0.06, s * (W / 2 + 0.05) - 0.04, s * (W / 2 + 0.05) + 0.04, 0.2, H)
    B.span('rubble', -L / 2 + 0.1, L / 2 - 0.1, -W / 2 + 0.1, W / 2 - 0.1, 0.3, H - 0.3)  # full of junk
    B.pop()


def excavator(B):
    """Low-poly hydraulic excavator in local space: tracks along +X, origin at track bottom centre."""
    Y, D = 'machine_yellow', 'machine_dark'
    for s in (-1, 1):
        B.box(D, (0, s * 1.15, 0.42), (3.9, 0.62, 0.62))
        for x in (-1.95, 1.95):
            B.tube(D, (x, s * 1.15 - 0.31, 0.42), (x, s * 1.15 + 0.31, 0.42), 0.42, 10)
        for k in range(14):                                 # grouser plates on top run
            x = -1.8 + k * 0.28
            B.span(D, x - 0.05, x + 0.05, s * 1.15 - 0.33, s * 1.15 + 0.33, 0.72, 0.8)
    B.box(D, (0, 0, 0.75), (2.6, 1.5, 0.45))
    B.cyl(D, (0, 0, 1.08), 0.9, 0.9, 0.2, 12)
    B.push(Matrix.Translation((0, 0, 0)) @ Matrix.Rotation(math.radians(-14), 4, 'Z'))   # house slewed
    B.box(Y, (-0.35, 0, 1.75), (2.9, 2.4, 1.1))
    B.box(Y, (-1.95, 0, 1.62), (0.55, 2.4, 1.0))               # counterweight
    B.box(D, (-0.95, -0.45, 2.34), (1.5, 1.2, 0.08))           # engine grille
    B.tube(D, (-1.2, -0.85, 2.3), (-1.2, -0.85, 3.0), 0.07, 6)  # exhaust stack
    # cab (front-left) with smashed glass
    B.box(Y, (0.55, 0.72, 2.95), (1.05, 0.9, 1.3))
    B.box('glass', (1.09, 0.72, 3.0), (0.03, 0.78, 1.0))
    B.box('glass_shard', (0.5, 1.18, 3.15), (0.85, 0.03, 0.5))
    B.box(Y, (0.55, 0.72, 3.64), (1.15, 1.0, 0.08))
    # boom / stick / bucket
    P0, P1 = Vector((0.9, -0.3, 1.9)), Vector((3.3, -0.3, 3.5))
    P2, P3 = Vector((5.2, -0.3, 2.6)), Vector((5.7, -0.3, 1.0))
    B.beam(Y, P0, P1, 0.45, 0.6)
    B.beam(Y, P1, P2, 0.42, 0.55)
    B.beam(Y, P2, P3, 0.32, 0.45)
    for a, b in ((P0 + Vector((0.1, 0, -0.55)), P0.lerp(P1, 0.62) + Vector((0, 0, -0.38))),
                 (P1 + Vector((-0.2, 0, 0.42)), P2 + Vector((0.05, 0, 0.35)))):
        m = a.lerp(b, 0.55)
        B.tube(D, a, m, 0.13, 8)                           # cylinder barrel
        B.tube('metal', m, b, 0.065, 8)                    # chrome rod
    B.tube(D, P0 + Vector((0, 0.25, 0.3)), P1 + Vector((0, 0.25, 0.32)), 0.03, 4)   # hoses
    B.tube(D, P1 + Vector((0, 0.25, 0.32)), P2 + Vector((0, 0.22, 0.25)), 0.03, 4)
    d = (P3 - P2).normalized()
    B.push(Matrix.Translation(P3) @ d.to_track_quat('X', 'Z').to_matrix().to_4x4())
    B.box(D, (0.35, 0, -0.25), (0.9, 1.05, 0.7))
    for k in range(5):
        B.box(D, (0.85, -0.42 + k * 0.21, -0.45), (0.2, 0.09, 0.09))
    B.pop()
    B.pop()


def scissor_lift(B, lift_h=1.9):
    O, D = 'lift_orange', 'machine_dark'
    B.box(O, (0, 0, 0.45), (2.3, 1.1, 0.5))
    B.box(D, (0, 0, 0.16), (2.0, 0.9, 0.12))
    for x in (-0.8, 0.8):
        for s in (-1, 1):
            B.tube(D, (x, s * 0.5, 0.22), (x, s * 0.64, 0.22), 0.22, 10)
    stages = 3
    seg = (lift_h - 0.72) / stages
    for y in (-0.48, 0.48):
        for k in range(stages):
            z0 = 0.72 + k * seg
            B.beam(O, (-0.9, y, z0), (0.9, y, z0 + seg), 0.06, 0.1)
            B.beam(O, (0.9, y, z0), (-0.9, y, z0 + seg), 0.06, 0.1)
    B.box(O, (0, 0, lift_h + 0.07), (2.4, 1.15, 0.14))
    for x in (-1.15, 0.0, 1.15):
        for s in (-1, 1):
            B.tube(O, (x, s * 0.55, lift_h + 0.14), (x, s * 0.55, lift_h + 1.2), 0.025, 6)
    for z in (lift_h + 0.65, lift_h + 1.2):
        for s in (-1, 1):
            B.beam(O, (-1.15, s * 0.55, z), (1.15, s * 0.55, z), 0.05, 0.05)
        for x in (-1.15, 1.15):
            B.beam(O, (x, -0.55, z), (x, 0.55, z), 0.05, 0.05)
    B.box(D, (1.0, 0.45, lift_h + 1.0), (0.18, 0.12, 0.25))           # control box


def jersey_barrier(B, x, y, rot=0.0, L=3.0):
    B.push(Matrix.Translation((x, y, 0)) @ Matrix.Rotation(rot, 4, 'Z') @ Matrix.Rotation(math.pi / 2, 4, 'X'))
    B.prism('concrete', [(-0.3, 0), (0.3, 0), (0.3, 0.08), (0.11, 0.3), (0.08, 0.81),
                         (-0.08, 0.81), (-0.11, 0.3), (-0.3, 0.08)], -L / 2, L / 2)
    B.pop()


def fence_run(B, coll, rng, pts, fallen=(), sign_at=None, h=1.9, panel=3.0):
    """Temporary chain-link fence on stands. 'fallen' = panel indices lying on the ground."""
    idx = 0
    for a, b in zip(pts[:-1], pts[1:]):
        a, b = Vector((*a, 0)), Vector((*b, 0))
        d = b - a
        n = max(1, round(d.length / panel))
        u = d.normalized()
        for k in range(n):
            p0, p1 = a + d * (k / n), a + d * ((k + 1) / n)
            if idx in fallen:
                c = (p0 + p1) / 2 + Vector((-u.y, u.x, 0)) * 1.0
                ang = math.atan2(u.y, u.x)
                B.box('chainlink', c + Vector((0, 0, 0.04)), (d.length / n, h, 0.03), rot_z=ang)
                B.box('metal', c + Vector((0, 0, 0.06)), (d.length / n, 0.05, 0.05), rot_z=ang)
            else:
                lean = Vector((-u.y, u.x, 0)) * rng.uniform(-0.12, 0.12)
                B.tube('metal', p0 + Vector((0, 0, 0.1)), p0 + Vector((0, 0, h)) + lean, 0.03, 6)
                B.tube('metal', p0 + Vector((0, 0, h)) + lean, p1 + Vector((0, 0, h)) + lean, 0.02, 6)
                mid = (p0 + p1) / 2 + Vector((0, 0, h / 2 + 0.05)) + lean / 2
                B.box('chainlink', mid, (d.length / n, 0.02, h - 0.1), rot_z=math.atan2(u.y, u.x))
                B.box('concrete', p0 + Vector((0, 0, 0.07)), (0.6, 0.25, 0.14), rot_z=math.atan2(u.y, u.x) + 1.57)
                if sign_at == idx:
                    c = mid + Vector((-u.y, u.x, 0)) * -0.04
                    ang = math.atan2(u.y, u.x)
                    B.box('banner', c + Vector((0, 0, 0.2)), (1.2, 0.02, 0.6), rot_z=ang)
                    nrm = Vector((u.y, -u.x, 0))
                    rot = Matrix((u, Vector((0, 0, 1)), nrm)).transposed().to_euler()
                    add_text(coll, "NO TRESPASSING", c + Vector((0, 0, 0.2)) + nrm * 0.02, 0.13,
                             MATS['sign0'], rot=rot, extrude=0.0, bold=0.004)
            idx += 1
        B.tube('metal', b + Vector((0, 0, 0.1)), b + Vector((0, 0, h)), 0.03, 6)


def safety_mesh_ring(B, rng, x0, x1, y0, y1, h=1.1, gap_side=None):
    """Orange plastic barrier mesh on wooden stakes around the excavation; one side knocked down."""
    sides = [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
    for si, (a, b) in enumerate(sides):
        a, b = Vector((*a, 0)), Vector((*b, 0))
        d = b - a
        u = d.normalized()
        n = max(1, round(d.length / 2.0))
        for k in range(n):
            p0, p1 = a + d * (k / n), a + d * ((k + 1) / n)
            ang = math.atan2(u.y, u.x)
            if si == gap_side and k % 2 == 0:
                c = (p0 + p1) / 2 + Vector((-u.y, u.x, 0)) * 0.6
                B.box('safety_mesh', c + Vector((0, 0, 0.03)), (d.length / n, h * 0.9, 0.02), rot_z=ang)
                B.beam('lumber', p0 + Vector((0, 0, 0.05)), p0 + Vector((-u.y * 1.0, u.x * 1.0, 0.1)), 0.05, 0.05)
                continue
            tilt = rng.uniform(-0.25, 0.25)
            B.beam('lumber', p0, p0 + Vector((-u.y * tilt, u.x * tilt, h + 0.15)), 0.05, 0.05)
            sag = rng.uniform(0.0, 0.25)
            mid = (p0 + p1) / 2 + Vector((-u.y * tilt / 2, u.x * tilt / 2, h / 2 + 0.1 - sag / 2))
            B.box('safety_mesh', mid, (d.length / n, 0.02, h - sag),
                  rot=Matrix.Rotation(ang, 3, 'Z') @ Matrix.Rotation(-tilt / h, 3, 'X'))


# ============================ UNIT BUILDERS ===========================
def framed_unit(B, coll, rng, i, x0, x1, top, deck_frac, open_left, open_right, props):
    """Unfinished bay: steel frame, yellow sheathing, OSB patch, bare joists, partial roof deck,
    trench in the slab with exposed plumbing."""
    w = x1 - x0
    cx = (x0 + x1) / 2
    # slab with a plumbing trench
    tx0, tx1 = x0 + 1.6, x0 + 2.5
    ty0, ty1 = 3.0, DEPTH - 4.0
    B.span('concrete', x0, tx0, 0.0, DEPTH, 0.0, 0.1)
    B.span('concrete', tx1, x1, 0.0, DEPTH, 0.0, 0.1)
    B.span('concrete', tx0, tx1, 0.0, ty0, 0.0, 0.1)
    B.span('concrete', tx0, tx1, ty1, DEPTH, 0.0, 0.1)
    tz = -0.9
    B.span('dirt', tx0 - 0.1, tx0, ty0, ty1, tz, 0.0)
    B.span('dirt', tx1, tx1 + 0.1, ty0, ty1, tz, 0.0)
    B.span('dirt', tx0, tx1, ty0 - 0.1, ty0, tz, 0.0)
    B.span('dirt', tx0, tx1, ty1, ty1 + 0.1, tz, 0.0)
    B.span('mud', tx0, tx1, ty0, ty1, tz - 0.05, tz)
    B.tube('pvc', (tx0 + 0.3, ty0 - 0.5, -0.55), (tx0 + 0.3, ty1 + 0.5, -0.62), 0.08, 8)     # waste line
    B.tube('cast_iron', (tx1 - 0.25, ty0 - 0.5, -0.7), (tx1 - 0.25, ty1 + 0.5, -0.7), 0.1, 8)
    for yy in (ty0 + 2.0, ty0 + 5.5, ty1 - 1.5):                                           # stub-ups
        B.tube('pvc', (tx0 + 0.3, yy, -0.58), (tx0 + 0.3, yy, 0.55), 0.06, 8)
        B.cyl('pvc', (tx0 + 0.3, yy, 0.58), 0.075, 0.075, 0.08, 8)
    B.tube('copper', (tx0 + 0.55, ty0 - 0.3, -0.3), (tx0 + 0.55, ty1, -0.3), 0.02, 5)
    for k in range(4):                                                                     # copper stubs at back wall
        B.tube('copper', (x0 + 3.0 + k * 0.5, DEPTH - 0.45, 0.1), (x0 + 3.0 + k * 0.5, DEPTH - 0.45, 1.1), 0.015, 5)
    B.span('dirt', tx1 + 0.2, tx1 + 1.2, ty0 + 1, ty0 + 4, 0.1, 0.4)                      # dug-out spoil
    # CMU back wall, stud side walls with partial sheathing
    B.span('cmu', x0, x1, DEPTH - 0.3, DEPTH, 0.0, ROOF_Z)
    for xw, side in ((x0, open_left), (x1, open_right)):
        if not side:
            continue
        B.span('joist', xw - 0.05, xw + 0.05, 0.0, DEPTH - 0.3, 0.1, 0.16)
        B.span('joist', xw - 0.05, xw + 0.05, 0.0, DEPTH - 0.3, ROOF_Z - 0.85, ROOF_Z - 0.79)
        y = 0.4
        while y < DEPTH - 0.4:
            B.span('joist', xw - 0.05, xw + 0.05, y - 0.02, y + 0.02, 0.16, ROOF_Z - 0.85)
            y += 0.8
        y_sheath = DEPTH * rng.uniform(0.35, 0.6)
        B.span('densglass', xw - 0.07, xw - 0.05, y_sheath, DEPTH - 0.3, 0.16, ROOF_Z - 0.8)
    # blue steel columns + front header
    for xx in (x0 + 0.25, x1 - 0.25):
        for yy in (-0.15, DEPTH / 2):
            B.span('steel_blue', xx - 0.15, xx + 0.15, yy - 0.15, yy + 0.15, 0.1, ROOF_Z)
    B.span('steel_blue', x0, x1, -0.35, -0.05, CANOPY_Z - 0.4, CANOPY_Z)
    B.span('steel_blue', x0, x1, DEPTH / 2 - 0.15, DEPTH / 2 + 0.15, ROOF_Z - 0.9, ROOF_Z - 0.7)
    # sheathed facade above the walkway + OSB patch + steel cap
    B.span('densglass', x0, x1, -0.05, 0.1, CANOPY_Z + 0.35, top)
    pw, ph = w * rng.uniform(0.35, 0.55), (top - CANOPY_Z - 0.35) * 0.6
    px = cx + rng.uniform(-0.15, 0.15) * w
    B.span('osb', px - pw / 2, px + pw / 2, -0.09, -0.05, top - ph - 0.3, top - 0.3)
    B.span('steel_blue', x0, x1, -0.08, 0.13, top, top + 0.06)
    # sheathed pilasters at the bay edges, open storefront between
    B.span('densglass', x0, x0 + 1.1, -0.14, 0.0, 0.1, CANOPY_Z - 0.4)
    B.span('densglass', x1 - 1.1, x1, -0.14, 0.0, 0.1, CANOPY_Z - 0.4)
    B.span('joist', x0 + 1.1, x1 - 1.1, -0.12, -0.02, 0.1, 0.16)                         # sill track
    for k in range(rng.randint(2, 4)):                                                   # odd studs set
        xx = rng.uniform(x0 + 1.4, x1 - 1.4)
        B.span('joist', xx - 0.02, xx + 0.02, -0.12, -0.02, 0.16, CANOPY_Z - 0.4)
    for k in range(3):                                                                   # studs leaning
        xx = rng.uniform(x0 + 1.5, x1 - 1.5)
        B.beam('joist', (xx, 0.9, 0.1), (xx + rng.uniform(-0.4, 0.4), 0.05, 2.9), 0.04, 0.09)
    # roof: bare joists, deck only on the back part
    x = x0 + 0.9
    while x < x1 - 0.4:
        bar_joist(B, 'joist', x, 0.0, DEPTH, ROOF_Z)
        x += 1.8
    if deck_frac > 0:
        B.span('metal_deck', x0, x1, DEPTH * (1 - deck_frac), DEPTH, ROOF_Z, ROOF_Z + 0.06)
        for k in range(3):                                                               # deck bundles
            B.span('metal_deck', x0 + 1 + k * 1.3, x0 + 2.1 + k * 1.3, DEPTH * (1 - deck_frac) + 0.5,
                   DEPTH * (1 - deck_frac) + 3.5, ROOF_Z + 0.06, ROOF_Z + 0.3)
    # banner nobody took down
    sw = min(w - 1.6, 6.0)
    bz = (CANOPY_Z + 0.35 + top) / 2 - 0.4
    B.span('banner', cx - sw / 2, cx + sw / 2, -0.14, -0.1, bz - 0.5, bz + 0.5)
    for s in (-1, 1):
        B.tube('pvc', (cx + s * sw / 2, -0.12, bz + 0.5), (cx + s * (sw / 2 + 0.3), -0.06, bz + 0.9), 0.01, 4)
    add_text(coll, "COMING SOON", (cx, -0.15, bz), min(0.55, (sw - 0.6) / 11 / 0.62),
             MATS['text_black'], extrude=0.0, bold=0.01)
    # props
    if 'lift' in props:
        B.push(Matrix.Translation((cx - 0.5, 2.6, 0.1)) @ Matrix.Rotation(0.15, 4, 'Z'))
        scissor_lift(B)
        B.pop()
    if 'pallets' in props:
        pallet(B, x1 - 1.6, DEPTH - 2.5, 0.1)
        pallet(B, x1 - 1.6, DEPTH - 4.0, -0.05, layers=2)
        pallet(B, x1 - 3.0, DEPTH - 2.6, 0.3, layers=4)
        lumber_pile(B, rng, cx + 0.5, DEPTH * 0.45, 0.05)
        for k in range(4):                                                               # buckets
            B.cyl('pvc', (x1 - 2.2 + k * 0.35, 4.0 + (k % 2) * 0.3, 0.3), 0.15, 0.13, 0.4, 8)
    # dust & stains on slab
    for _ in range(4):
        ground_blob(B, 'stain', rng.uniform(x0 + 1, x1 - 1), rng.uniform(1, DEPTH - 2), 0.104,
                    rng.uniform(0.5, 1.5), rng.uniform(0.4, 1.2), rng)


def demo_unit(B, rng, i, x0, x1, top, is_end):
    """Half-demolished bay: roof caved in, hanging joists, rubble mounds, twisted steel."""
    w = x1 - x0
    cx = (x0 + x1) / 2
    B.span('concrete', x0, x1, 0.0, DEPTH, 0.0, 0.1)
    # back wall: broken top
    x = x0
    while x < x1 - 0.01:
        seg = min(rng.uniform(0.8, 1.6), x1 - x)
        hgt = ROOF_Z * rng.uniform(0.35, 1.0) if x > x0 + w * 0.4 else ROOF_Z
        B.span('cmu', x, x + seg, DEPTH - 0.3, DEPTH, 0.0, hgt)
        x += seg
    # end wall (stucco on block) torn down progressively toward the front
    if is_end:
        y = 0.0
        while y < DEPTH - 0.01:
            seg = min(rng.uniform(1.0, 2.2), DEPTH - y)
            hgt = ROOF_Z * min(1.0, 0.2 + y / DEPTH + rng.uniform(-0.15, 0.15))
            B.span('stucco', x1 - 0.3, x1, y, y + seg, 0.0, max(0.6, hgt))
            B.span('block', x1 - 0.32, x1 + 0.03, y, y + seg, 0.0, 0.6)
            y += seg
    # remaining roof at the back, jagged edge
    y_edge = DEPTH * 0.62
    x = x0
    while x < x1 - 0.01:
        seg = min(1.8, x1 - x)
        ye = y_edge + rng.uniform(-1.0, 1.5)
        B.span('roof', x, x + seg, ye, DEPTH, ROOF_Z, ROOF_Z + 0.12)
        B.span('metal_deck', x, x + seg, ye - rng.uniform(0.2, 1.2), DEPTH, ROOF_Z - 0.06, ROOF_Z)
        x += seg
    # joists: back part still spanning, front halves collapsed to the floor
    x = x0 + 0.9
    k = 0
    while x < x1 - 0.4:
        bar_joist(B, 'joist', x, y_edge, DEPTH, ROOF_Z)
        foot = Vector((x + rng.uniform(-0.8, 0.8), y_edge - rng.uniform(4.0, 7.0), 0.25))
        head = Vector((x, y_edge, ROOF_Z - 0.1))
        key = 'rust' if k % 2 else 'joist'
        B.beam(key, head, foot, 0.08, 0.08)
        B.beam(key, head - Vector((0, 0, 0.65)), foot + Vector((0, 0.3, 0.05)), 0.07, 0.07)
        x += 1.8
        k += 1
    # one column standing, one buckled; scrap of parapet hanging off the neighbour
    B.span('steel_blue', x0 + 0.1, x0 + 0.4, -0.3, 0.0, 0.1, ROOF_Z)
    B.beam('steel_blue', (x1 - 0.4, -0.15, 0.1), (x1 - 0.9, 0.2, 2.2), 0.3, 0.3)
    B.beam('steel_blue', (x1 - 0.9, 0.2, 2.2), (x1 - 2.2, 1.2, 3.4), 0.3, 0.3)
    B.span('steel_blue', x0, x0 + 2.8, -0.3, 0.0, CANOPY_Z, CANOPY_Z + 0.35)          # header still up
    for k in range(4):                                                                # jagged parapet remnant
        B.span('stucco_light', x0 + k * 0.65, x0 + (k + 1) * 0.65, -0.05, 0.4, CANOPY_Z + 0.35,
               top - k * (top - CANOPY_Z - 0.6) / 4 - rng.uniform(0, 0.4))
    B.box('stucco_light', (x0 + 3.6, -1.2, 0.75), (2.6, 0.45, 1.6),            # fallen parapet chunk
          rot=Matrix.Rotation(0.25, 3, 'Z') @ Matrix.Rotation(-1.2, 3, 'X'))
    B.box('coping', (x0 + 3.6, -1.9, 0.35), (2.7, 0.6, 0.2), rot_z=0.25)
    # rubble, steel, rebar
    rubble_mound(B, rng, cx - 1.0, DEPTH * 0.35, 3.0, 1.8)
    rubble_mound(B, rng, cx + 3.0, DEPTH * 0.55, 2.2, 1.2, ('rubble', 'cmu'))
    rubble_mound(B, rng, x1 - 1.5, DEPTH * 0.15, 2.0, 1.0, ('stucco', 'rubble'))
    steel_heap(B, rng, cx + 1.5, DEPTH * 0.28)
    rebar_bundle(B, rng, cx - 2.0, DEPTH * 0.7, 0.3)
    for _ in range(25):                                   # spill onto the sidewalk
        s = rng.uniform(0.1, 0.5)
        B.box(rng.choice(('rubble', 'stucco', 'cmu', 'osb')),
              (rng.uniform(x0, x1), rng.uniform(-3.5, 0.0), 0.15 + s * 0.2),
              (s, s * 0.8, s * 0.4), rot_z=rng.uniform(0, 3), rot_x=rng.uniform(-0.4, 0.4))
    weeds(B, rng, x0 + 1.0, DEPTH - 1.0, 0.1, 8, 0.8)


def plumbing_pit(B, rng, pcx, pcy, L=8.0, W=5.0, D=PIT_DEPTH):
    """Benched excavation exposing broken utility lines. Returns the top-opening rect."""
    ix0, ix1, iy0, iy1 = pcx - L / 2, pcx + L / 2, pcy - W / 2, pcy + W / 2
    b = 0.8                                                      # bench width
    ox0, ox1, oy0, oy1 = ix0 - b, ix1 + b, iy0 - b, iy1 + b
    zb = -1.0                                                    # bench level
    t = 0.4
    # upper walls
    B.span('dirt', ox0 - t, ox1 + t, oy0 - t, oy0, zb, 0.0)
    B.span('dirt', ox0 - t, ox1 + t, oy1, oy1 + t, zb, 0.0)
    B.span('dirt', ox0 - t, ox0, oy0, oy1, zb, 0.0)
    B.span('dirt', ox1, ox1 + t, oy0, oy1, zb, 0.0)
    # bench ring
    B.span('dirt', ox0, ox1, oy0, iy0, zb - 0.1, zb)
    B.span('dirt', ox0, ox1, iy1, oy1, zb - 0.1, zb)
    B.span('dirt', ox0, ix0, iy0, iy1, zb - 0.1, zb)
    B.span('dirt', ix1, ox1, iy0, iy1, zb - 0.1, zb)
    # lower walls + floor
    B.span('dirt', ix0 - t, ix1 + t, iy0 - t, iy0, -D, zb - 0.1)
    B.span('dirt', ix0 - t, ix1 + t, iy1, iy1 + t, -D, zb - 0.1)
    B.span('dirt', ix0 - t, ix0, iy0, iy1, -D, zb - 0.1)
    B.span('dirt', ix1, ix1 + t, iy0, iy1, -D, zb - 0.1)
    B.span('mud', ix0, ix1, iy0, iy1, -D - 0.1, -D)
    B.face('water', [Vector((ix0 + 0.2, iy0 + 0.3, -D + 0.25)), Vector((ix1 - 1.5, iy0 + 0.2, -D + 0.25)),
                     Vector((ix1 - 0.4, iy1 - 0.6, -D + 0.25)), Vector((ix0 + 0.5, iy1 - 0.3, -D + 0.25))])
    for _ in range(18):                                          # stones in the pit
        s = rng.uniform(0.15, 0.45)
        B.box('gravel', (rng.uniform(ix0, ix1), rng.uniform(iy0, iy1), -D + s * 0.3),
              (s, s * 0.8, s * 0.6), rot_z=rng.uniform(0, 3), rot_x=rng.uniform(-0.5, 0.5))
    # --- exposed plumbing ---
    zp = -1.7
    gap = rng.uniform(-1.0, 1.0)                                 # burst main: two pieces, offset ends
    B.tube('pvc', (ix0 - t - 0.2, pcy + 0.6, zp), (pcx + gap - 0.4, pcy + 0.6, zp), 0.22, 10)
    B.tube('pvc', (pcx + gap + 0.3, pcy + 0.8, zp - 0.25), (ix1 + t + 0.2, pcy + 0.6, zp), 0.22, 10)
    B.tube('pvc', (pcx + gap - 0.4, pcy + 0.6, zp), (pcx + gap - 0.15, pcy + 0.5, zp - 0.15), 0.22, 10)
    B.tube('pvc', (pcx + gap - 1.75, pcy + 0.6, zp), (pcx + gap - 1.45, pcy + 0.6, zp), 0.27, 10)   # coupling
    B.tube('cast_iron', (pcx - 1.2, iy0 - t - 0.2, -2.05), (pcx - 1.4, iy1 + t + 0.2, -2.05), 0.16, 8)
    B.tube('copper', (ix0 - t, pcy - 1.4, -1.25), (ix1 + t, pcy - 1.3, -1.2), 0.035, 6)
    B.tube('copper', (pcx + 1.6, pcy - 1.35, -1.22), (pcx + 1.9, pcy - 1.0, 0.3), 0.035, 6)  # bent up
    B.tube('pvc', (ix1 - 0.6, iy1 - 0.5, -1.7), (ix1 - 0.6, iy1 - 0.5, 0.45), 0.1, 8)         # cleanout riser
    B.cyl('cast_iron', (ix1 - 0.6, iy1 - 0.5, 0.48), 0.12, 0.12, 0.06, 8)
    B.span('gravel', ix0 - 0.2, ix1 + 0.2, pcy + 0.2, pcy + 1.0, zp - 0.4, zp - 0.2)          # bedding
    # spoil pile + gravel stockpile beside the pit
    B.cyl('dirt', (ox1 + 4.0, pcy, 0.9), 3.0, 0.6, 1.8, 8, scale=(1.0, 0.7, 1.0))
    B.cyl('gravel', (ox1 + 4.5, pcy - 4.5, 0.5), 1.8, 0.3, 1.0, 8)
    for _ in range(10):
        s = rng.uniform(0.2, 0.6)
        B.box('dirt', (ox1 + rng.uniform(0.5, 6), pcy + rng.uniform(-3, 3), 0.1), (s, s, 0.2),
              rot_z=rng.uniform(0, 3))
    # puddles from the burst main
    ground_blob(B, 'water', ox0 - 2.0, pcy - 1.0, 0.004, 1.6, 1.0, rng)
    ground_blob(B, 'water', pcx + 2.0, oy0 - 1.5, 0.004, 1.2, 0.7, rng)
    return ox0, ox1, oy0, oy1


# ============================== SCENE =================================
def build():
    if CLEAR_SCENE:
        clear_scene()
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = 1.0
    build_materials()
    coll = bpy.data.collections.new('StripMall')
    scene.collection.children.link(coll)
    B = Builder()
    rng = random.Random(SEED)
    TAG_STATE[0], TAG_STATE[1] = rng.sample(GRAFFITI_TAGS, len(GRAFFITI_TAGS)), 0
    TEXTS.clear()

    total_w = sum(t[1] for t in TENANTS)
    xs = [0.0]
    for t in TENANTS:
        xs.append(xs[-1] + t[1])
    states = [UNIT_STATES[i] if CONSTRUCTION and i < len(UNIT_STATES) else "shell"
              for i in range(len(TENANTS))]
    inset = 0.8 if CONSTRUCTION else 0.0            # shell set back so smashed glass shows a dark room

    # ---------- covered walkway ----------
    for i in range(len(TENANTS)):
        x0, x1 = xs[i], xs[i + 1]
        e0 = -0.4 if i == 0 else x0
        e1 = total_w + 0.4 if i == len(TENANTS) - 1 else x1
        if states[i] == "demo":
            # canopy slab torn loose, one end on the ground
            B.box('canopy', ((x0 + x1) / 2 - 1.5, -CANOPY_D / 2 - 0.4, CANOPY_Z / 2 + 0.2),
                  (4.5, CANOPY_D, 0.3), rot=Matrix.Rotation(0.35, 3, 'Y') @ Matrix.Rotation(0.15, 3, 'X'))
            continue
        B.span('canopy', e0, e1, -CANOPY_D, 0.0, CANOPY_Z, CANOPY_Z + 0.35)
        B.span('densglass' if states[i] == "framed" else 'coping', e0 - 0.05 * (i == 0), e1,
               -CANOPY_D - 0.1, -CANOPY_D + 0.15, CANOPY_Z - 0.2, CANOPY_Z + 0.75)
        if states[i] == "shell":
            for k in range(int((x1 - x0) / 4)):                # canopy downlights
                x = x0 + 2.0 + k * 4.0
                B.span('lamp', x - 0.2, x + 0.2, -CANOPY_D / 2 - 0.2, -CANOPY_D / 2 + 0.2,
                       CANOPY_Z - 0.02, CANOPY_Z)
    col_x = [0.0]
    for x in xs[1:]:
        while x - col_x[-1] > 7.0:                       # keep column spacing <= ~7 m
            col_x.append(col_x[-1] + (x - col_x[-1]) / math.ceil((x - col_x[-1]) / 7.0))
        col_x.append(x)
    col_y = -CANOPY_D + 0.4
    for x in col_x:
        cx = min(max(x, 0.3), total_w - 0.3)
        hit = [j for j in range(len(TENANTS)) if xs[j] - 0.01 <= cx <= xs[j + 1] + 0.01]
        if all(states[j] == "demo" for j in hit):
            continue
        if any(states[j] == "framed" for j in hit):
            B.span('steel_blue', cx - 0.15, cx + 0.15, col_y - 0.15, col_y + 0.15, 0.15, CANOPY_Z)
        else:
            B.span('brick', cx - 0.3, cx + 0.3, col_y - 0.3, col_y + 0.3, 0.15, CANOPY_Z)
            B.span('coping', cx - 0.36, cx + 0.36, col_y - 0.36, col_y + 0.36, 0.15, 0.45)

    # ---------- units ----------
    for i, (name, w, col, lit, awn) in enumerate(TENANTS):
        x0, x1 = xs[i], xs[i + 1]
        cx = (x0 + x1) / 2
        anchor = i == 0
        st = states[i]
        top = ANCHOR_PARAPET_Z if anchor else PARAPET_Z + (0.5 if i % 2 == 0 else 0.0)
        left_open = i == 0 or states[i - 1] != "shell"
        right_open = i == len(TENANTS) - 1 or states[i + 1] != "shell"
        if st == "framed":
            framed_unit(B, coll, rng, i, x0, x1, top, deck_frac=0.85 if i % 2 else 0.4,
                        open_left=left_open, open_right=right_open,
                        props=('lift',) if i % 2 else ('pallets',))
            graffiti(B, coll, rng, (x0 + 0.55, -0.15, 1.6), WALL_FRONT, 1.0, 1.8)
            graffiti(B, coll, rng, (cx, DEPTH + 0.0, 1.8), WALL_BACK, w * 0.7, 2.2, mural=True)
            continue
        if st == "demo":
            demo_unit(B, rng, i, x0, x1, top, is_end=i == len(TENANTS) - 1)
            graffiti(B, coll, rng, (x0 + w * 0.3, DEPTH, 1.4), WALL_BACK, w * 0.4, 1.6)
            continue

        # ----- finished shell (trashed when ABANDONED/CONSTRUCTION) -----
        lit_now = lit and not ABANDONED
        boarded = ABANDONED and (i % 3 != 1) or (not lit and not anchor)
        broken = CONSTRUCTION and i % 3 != 1
        if CONSTRUCTION:
            boarded = i % 3 == 1
        B.span('stucco', x0, x1, inset, DEPTH, 0.0, ROOF_Z)
        if inset:
            B.span('interior_dark', x0 + 0.3, x1 - 0.3, inset - 0.02, inset, 0.0, 3.6)
            B.span('stucco', x0, x1, 0.0, inset, 3.55, ROOF_Z)
            for xx in (x0, x1):
                B.span('stucco', xx - 0.15, xx + 0.15, 0.0, inset, 0.0, 3.55)
        B.span('roof', x0, x1, 0.0, DEPTH, ROOF_Z, ROOF_Z + 0.12)
        B.span('block', x0 - 0.05 * (i == 0), x1 + 0.05 * (i == len(TENANTS) - 1),
               inset - 0.05 if inset else -0.05, DEPTH + 0.05, 0.0, 0.6)
        B.span('stucco', x0, x1, DEPTH - 0.35, DEPTH, ROOF_Z, ROOF_Z + 0.8)              # back parapet
        B.span('coping', x0, x1, DEPTH - 0.4, DEPTH + 0.05, ROOF_Z + 0.8, ROOF_Z + 0.95)
        for xe, cond in ((x0, i == 0), (x1 - 0.35, i == len(TENANTS) - 1)):            # end parapets
            if cond:
                B.span('stucco', xe, xe + 0.35, 0, DEPTH, ROOF_Z, ROOF_Z + 0.8)
                B.span('coping', xe - 0.05, xe + 0.4, -0.05, DEPTH + 0.05, ROOF_Z + 0.8, ROOF_Z + 0.95)
        if CONSTRUCTION and right_open and i < len(TENANTS) - 1:                          # exposed side wall
            B.span('cmu', x1 - 0.3, x1, inset, DEPTH, 0.0, ROOF_Z)
        # demising piers at the unit edges (shared edges only once)
        for x in ((x0, x1) if i == len(TENANTS) - 1 else (x0,)):
            B.span('stucco_light', x - 0.3, x + 0.3, -0.25, 0.0, 0.0, CANOPY_Z)
        if right_open and not i == len(TENANTS) - 1:
            B.span('stucco_light', x1 - 0.3, x1, -0.25, 0.0, 0.0, CANOPY_Z)
        storefront(B, i, x0, x1, lit_now, boarded, broken, rng)
        if awn:
            awning(B, 'awning%d' % i, x0 + 0.5, x1 - 0.5, CANOPY_Z - 0.35, torn=CONSTRUCTION)
        face = 'stucco_light' if anchor or i % 2 == 0 else 'stucco'
        B.span(face, x0, x1, -0.05, 0.4, CANOPY_Z + 0.35, top)
        B.span('coping', x0 - 0.08, x1 + 0.08, -0.2, 0.5, top, top + 0.22)
        B.span('coping', x0, x1, -0.15, 0.0, top - 0.7, top - 0.5)        # cornice band
        band_z0, band_z1 = CANOPY_Z + 0.95, top - 0.9
        sw = min(w - 1.6, 14.0)
        if not anchor:
            B.span('sign_cabinet', cx - sw / 2, cx + sw / 2, -0.35, -0.05, band_z0, band_z1)
            fit_text(coll, name, cx, -0.36, (band_z0 + band_z1) / 2, sw - 0.8,
                     (band_z1 - band_z0) * 0.62, MATS['sign%d' % i])
        else:
            B.span('stucco_light', cx - 4.0, cx + 4.0, -1.2, 0.4, CANOPY_Z + 0.35, top + 1.2)
            B.span('coping', cx - 4.15, cx + 4.15, -1.35, 0.55, top + 1.2, top + 1.45)
            B.span('brick', cx - 4.0, cx + 4.0, -1.25, -1.2, CANOPY_Z + 0.35, CANOPY_Z + 1.1)
            sz0, sz1 = band_z0 + 0.7, band_z1 + 1.0
            B.span('sign_cabinet', cx - 3.6, cx + 3.6, -1.55, -1.2, sz0, sz1)
            fit_text(coll, name, cx, -1.56, (sz0 + sz1) / 2, 6.6, (sz1 - sz0) * 0.6,
                     MATS['sign%d' % i])
            for s in (-1, 1):                              # cart-corral bollards
                for k in range(3):
                    if CONSTRUCTION and (k + s) % 3 == 0:  # one knocked flat
                        B.tube('paint_yellow', (cx + s * (1.6 + k * 0.9), -CANOPY_D + 1.3, 0.25),
                               (cx + s * (1.6 + k * 0.9) + 0.9, -CANOPY_D + 0.9, 0.27), 0.11, 10)
                        continue
                    bollard(B, cx + s * (1.6 + k * 0.9), -CANOPY_D + 1.3)
        # rear: service door, lamp, rooftop unit
        dx = x0 + min(3.0, w / 3)
        B.span('door_metal', dx - 0.5, dx + 0.5, DEPTH, DEPTH + 0.06, 0.0, 2.2)
        B.span('frame', dx - 0.58, dx + 0.58, DEPTH, DEPTH + 0.04, 2.2, 2.3)
        B.span('metal', dx - 0.2, dx + 0.2, DEPTH, DEPTH + 0.2, 2.6, 2.8)
        B.span('lamp', dx - 0.15, dx + 0.15, DEPTH + 0.05, DEPTH + 0.18, 2.58, 2.6)
        rx, ry = cx, DEPTH * (0.45 if i % 2 else 0.65)
        B.span('metal', rx - 1.2, rx + 1.2, ry - 0.8, ry + 0.8, ROOF_Z + 0.12, ROOF_Z + 1.3)
        B.cyl('metal', (rx + 2.0, ry, ROOF_Z + 0.6), 0.25, 0.25, 1.0, 8)
        if anchor:
            B.span('metal', rx - 3.0, rx + 3.0, ry + 3.0, ry + 4.6, ROOF_Z + 0.12, ROOF_Z + 1.7)
        if CONSTRUCTION:
            # graffiti: piers, plywood, back wall mural
            graffiti(B, coll, rng, (cx, DEPTH, 1.7), WALL_BACK, min(w - 2, 9.0), 2.4, mural=True)
            for x in (x0 + 0.01, ):
                graffiti(B, coll, rng, (x, -0.26, 1.5 + rng.uniform(-0.3, 0.4)), WALL_FRONT, 0.6, 1.6)
            if boarded:
                graffiti(B, coll, rng, (cx, -0.25, 1.5), WALL_FRONT, w * 0.6, 1.6, mural=True)
            else:
                graffiti(B, coll, rng, (cx + w * 0.25, -0.11, 0.25), WALL_FRONT, w * 0.35, 0.35)
            graffiti(B, coll, rng, (cx, -0.06, (CANOPY_Z + 0.35 + band_z0) / 2 + 0.05),
                     WALL_FRONT, min(4.0, w * 0.5), 0.5)

    # ---------- sidewalk, curb, back pad, dumpster ----------
    B.span('concrete', -2.0, total_w + 2.0, -SIDEWALK_D, 0.0, 0.0, 0.15)
    B.span('paint_yellow', -2.0, total_w + 2.0, -SIDEWALK_D - 0.02, -SIDEWALK_D + 0.0, 0.0, 0.15)
    B.span('concrete', -2.0, total_w + 2.0, DEPTH, DEPTH + 8.0, -0.05, 0.05)
    dmx = xs[1] + 1.0
    B.span('dumpster', dmx, dmx + 2.0, DEPTH + 3.0, DEPTH + 4.4, 0.25, 1.5)
    B.box('dumpster', (dmx + 1.0, DEPTH + 3.7, 1.6), (2.05, 1.5, 0.06), rot_x=math.radians(-6))
    for x in (dmx + 0.2, dmx + 1.8):
        for y in (DEPTH + 3.15, DEPTH + 4.25):
            B.span('metal', x - 0.08, x + 0.08, y - 0.08, y + 0.08, 0.05, 0.25)

    # ---------- parking lot ----------
    lot_y1 = -SIDEWALK_D
    hole = None
    if CONSTRUCTION:
        fi = next((j for j, s in enumerate(states) if s == "framed"), len(TENANTS) - 2)
        pcx = xs[fi] + 2.0 + 4.0
        pcy = lot_y1 - 6.0
        hole = plumbing_pit(B, rng, pcx, pcy)
        ox0, ox1, oy0, oy1 = hole
        # excavator nosed into the pit from the west, rear tracks hung on the edge
        pitch, roll = math.radians(30), math.radians(9)
        M = (Matrix.Translation((ox0, pcy + 0.4, 0.0)) @ Matrix.Rotation(math.radians(-4), 4, 'Z')
             @ Matrix.Rotation(pitch, 4, 'Y') @ Matrix.Rotation(roll, 4, 'X')
             @ Matrix.Translation((2.0, 0.0, 0.0)))
        B.push(M)
        excavator(B)
        B.pop()
        safety_mesh_ring(B, rng, ox0 - 1.2, ox1 + 1.2, oy0 - 1.2, oy1 + 1.2, gap_side=3)
        for k in range(3):
            jersey_barrier(B, ox1 + 1.8, oy1 - 0.2 - k * 3.1, rot=rng.uniform(-0.08, 0.08))
        jersey_barrier(B, ox0 + 2.0, oy0 - 2.0, rot=1.4)
    if ADD_PARKING_LOT:
        drive = 7.0                                       # fire lane in front of the curb
        module = 2 * STALL_L + AISLE_W
        lot_d = drive + LOT_ROWS * module + 2.0
        lot_y0 = lot_y1 - lot_d
        lx0, lx1 = -6.0, total_w + 6.0
        if hole:
            ox0, ox1, oy0, oy1 = hole
            B.span('asphalt', lx0, ox0, lot_y0, lot_y1, -0.06, 0.0)
            B.span('asphalt', ox1, lx1, lot_y0, lot_y1, -0.06, 0.0)
            B.span('asphalt', ox0, ox1, lot_y0, oy0, -0.06, 0.0)
            B.span('asphalt', ox0, ox1, oy1, lot_y1, -0.06, 0.0)
        else:
            B.span('asphalt', lx0, lx1, lot_y0, lot_y1, -0.06, 0.0)
        n_st = int((total_w + 4.0) // STALL_W)
        sx0 = (total_w - n_st * STALL_W) / 2
        for r in range(LOT_ROWS):
            ya = lot_y1 - drive - AISLE_W - r * module   # aisle bottom edge of this module
            for side in (0, 1):                          # two stall lines back to back
                y_in = ya - (0 if side == 0 else STALL_L)
                y_out = y_in - STALL_L
                for k in range(n_st + 1):
                    x = sx0 + k * STALL_W
                    if CONSTRUCTION and rng.random() < 0.25:
                        continue                         # worn-off stripes
                    B.span('paint_white', x - 0.06, x + 0.06, y_out, y_in, 0.0, 0.01)
                if side == 0:
                    for k in range(n_st):                # wheel stops
                        x = sx0 + (k + 0.5) * STALL_W
                        if CONSTRUCTION and rng.random() < 0.3:
                            B.box('concrete', (x + rng.uniform(-1, 1), y_in - STALL_L + 0.9, 0.07),
                                  (1.8, 0.2, 0.14), rot_z=rng.uniform(-0.6, 0.6))
                            continue
                        B.span('concrete', x - 0.9, x + 0.9, y_in - STALL_L + 0.5,
                               y_in - STALL_L + 0.7, 0.0, 0.14)
            # centre line between the two stall lines + light poles on it
            ym = ya - STALL_L
            B.span('paint_white', sx0, sx0 + n_st * STALL_W, ym - 0.06, ym + 0.06, 0.0, 0.01)
            for k in range(1, 4):
                state = "ok"
                if CONSTRUCTION:
                    state = "fallen" if (r, k) == (0, 3) else ("headless" if (r + k) % 2 else "ok")
                lot_light(B, total_w * k / 4, ym, LOT_LIGHT_H, state)
        # fire lane stripe + "NO PARKING" hatch by the anchor
        B.span('paint_yellow', -2, total_w + 2, lot_y1 - 0.3, lot_y1 - 0.15, 0.0, 0.01)
        for k in range(8):
            x = xs[0] + TENANTS[0][1] / 2 - 3.5 + k
            B.box('paint_yellow', (x, lot_y1 - drive / 2, 0.005), (0.15, drive * 0.7, 0.01),
                  rot_z=math.radians(35))
        sign_y = lot_y0 + 2.5
        if CONSTRUCTION:
            for _ in range(26):                                  # cracks, stains, weeds
                x, y = rng.uniform(lx0 + 2, lx1 - 2), rng.uniform(lot_y0 + 1, lot_y1 - 1)
                if hole and hole[0] - 2 < x < hole[1] + 2 and hole[2] - 2 < y < hole[3] + 2:
                    continue
                crack(B, rng, x, y, 0.012, rng.uniform(2, 7), rng.uniform(0, 6.28))
            for _ in range(14):
                ground_blob(B, 'stain', rng.uniform(lx0 + 2, lx1 - 2), rng.uniform(lot_y0 + 1, lot_y1 - 1),
                            0.008, rng.uniform(0.6, 2.2), rng.uniform(0.4, 1.4), rng)
            for k in range(30):                                  # weeds along the curb
                weeds(B, rng, rng.uniform(-2, total_w + 2), lot_y1 - 0.05, 0.0, 3, 0.15)
    else:
        sign_y = lot_y1 - 4.0

    # ---------- construction yard extras ----------
    if CONSTRUCTION:
        fi = next((j for j, s in enumerate(states) if s == "framed"), 3)
        fx0 = xs[fi] - 1.0
        fy = lot_y1 - 16.0
        fence_run(B, coll, rng, [(fx0, lot_y1 - 0.6), (fx0, fy), (total_w + 5.0, fy),
                                 (total_w + 5.0, DEPTH + 4.0)], fallen=(3, 4), sign_at=1)
        porta_potty(B, xs[fi + 1] + 1.2, lot_y1 - 1.6, 0.2)
        porta_potty(B, xs[fi + 1] + 2.6, lot_y1 - 1.4, -0.1)
        rolloff(B, total_w + 1.5, lot_y1 - 8.5, 1.5708)
        pallet(B, total_w - 3.0, lot_y1 - 12.5, 0.6, layers=2)
        rebar_bundle(B, rng, xs[fi] + 3.0, lot_y1 - 13.5, 0.1)
        lumber_pile(B, rng, total_w - 6.0, lot_y1 - 13.0, 1.4)
        for k in range(6):                                       # loose pipe sections
            B.tube('pvc', (total_w - 10 + k * 0.3, lot_y1 - 14.5, 0.12),
                   (total_w - 10 + k * 0.3 + 0.2, lot_y1 - 8.5, 0.12), 0.11, 8)
        graffiti(B, coll, rng, (total_w + 2.0, sign_y - 0.36, 3.0) if ADD_PYLON_SIGN else (0, 0, 0),
                 WALL_FRONT, 3.2, 1.2, mural=True)

    # ---------- pylon sign at the road ----------
    if ADD_PYLON_SIGN:
        px = total_w + 2.0
        H, Wp = 8.5, 4.0
        for s in (-1, 1):
            B.span('brick', px + s * (Wp / 2) - 0.35, px + s * (Wp / 2) + 0.35,
                   sign_y - 0.35, sign_y + 0.35, 0.0, H)
        B.span('block', px - Wp / 2 - 0.5, px + Wp / 2 + 0.5, sign_y - 0.5, sign_y + 0.5, 0.0, 0.8)
        B.span('stucco_light', px - Wp / 2 - 0.6, px + Wp / 2 + 0.6, sign_y - 0.45, sign_y + 0.45,
               H, H + 1.6)
        B.span('coping', px - Wp / 2 - 0.75, px + Wp / 2 + 0.75, sign_y - 0.6, sign_y + 0.6,
               H + 1.6, H + 1.85)
        fit_text(coll, MALL_NAME, px, sign_y - 0.46, H + 0.8, Wp + 0.8, 0.9, MATS['sign0'])
        names = [t[0] for t in TENANTS if t[0] != "FOR LEASE"][:5]
        ph, gap = 0.75, 0.12
        z = H - 0.3
        for k, nm in enumerate(names):
            B.span('sign_cabinet', px - Wp / 2 + 0.35, px + Wp / 2 - 0.35,
                   sign_y - 0.25, sign_y + 0.25, z - ph, z)
            if not (CONSTRUCTION and k in (1, 3, 4)):            # missing panels -> empty cabinet
                B.span('pylon_face', px - Wp / 2 + 0.45, px + Wp / 2 - 0.45,
                       sign_y - 0.27, sign_y - 0.25, z - ph + 0.08, z - 0.08)
                fit_text(coll, nm, px, sign_y - 0.3, z - ph / 2, Wp - 1.4, ph * 0.55, MATS['text_black'])
            z -= ph + gap

    B.finish(coll)
    texts_to_mesh(coll)
    setup_camera_light_world(scene, coll, total_w, xs, states)
    if EXPORT_GLB:
        bpy.ops.object.select_all(action='DESELECT')
        bpy.ops.export_scene.gltf(filepath=bpy.path.abspath(EXPORT_GLB), export_format='GLB',
                                  export_apply=True, use_visible=True)


def setup_camera_light_world(scene, coll, total_w, xs, states):
    for eng in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE', 'CYCLES'):
        try:
            scene.render.engine = eng
            break
        except TypeError:
            continue
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080

    ld = bpy.data.lights.new('Sun', 'SUN')
    ld.energy = 3.0
    sun = bpy.data.objects.new('Sun', ld)
    sun.rotation_euler = (math.radians(55), 0, math.radians(28))
    coll.objects.link(sun)

    cd = bpy.data.cameras.new('Camera')
    cd.lens = 28
    cd.clip_end = 1000
    cam = bpy.data.objects.new('Camera', cd)
    tgt = bpy.data.objects.new('CamTarget', None)
    if CONSTRUCTION:
        fi = next((j for j, s in enumerate(states) if s == "framed"), 3)
        cam.location = (xs[fi] - 3.0, -34.0, 14.0)
        tgt.location = (xs[fi] + 11.0, -5.0, 0.0)
    else:
        cam.location = (total_w * 0.95, -48, 16)
        tgt.location = (total_w * 0.42, -2, 3)
    coll.objects.link(cam)
    coll.objects.link(tgt)
    con = cam.constraints.new('TRACK_TO')
    con.target = tgt
    con.track_axis = 'TRACK_NEGATIVE_Z'
    con.up_axis = 'UP_Y'
    scene.camera = cam

    w = bpy.data.worlds.new('Sky')
    w.use_nodes = True
    scene.world = w
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputWorld')
    bg = nt.nodes.new('ShaderNodeBackground')
    nt.links.new(bg.outputs['Background'], out.inputs['Surface'])
    bg.inputs['Color'].default_value = (0.45, 0.62, 0.9, 1)
    bg.inputs['Strength'].default_value = 0.25
    sky = nt.nodes.new('ShaderNodeTexSky')
    for st in ('NISHITA', 'MULTIPLE_SCATTERING', 'SINGLE_SCATTERING'):   # name differs by version
        try:
            sky.sky_type = st
            sky.sun_elevation = math.radians(40)
            sky.sun_disc = False
            nt.links.new(sky.outputs['Color'], bg.inputs['Color'])
            break
        except Exception:
            continue

    try:   # show textures in the viewport
        for area in bpy.context.screen.areas:
            if area.type == 'VIEW_3D':
                for sp in area.spaces:
                    if sp.type == 'VIEW_3D':
                        sp.shading.type = 'MATERIAL'
    except Exception:
        pass


build()
