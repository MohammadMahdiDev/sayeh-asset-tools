# Blender 4.2 + MPFB 2.0.18 (headless): builds Sayeh's people from CC0 MakeHuman assets, retargets
# Arash's walk/run clips onto each one, and exports one glTF folder per person.
#   blender -b -P tools/make_people.py -- people.json src/arash/arash.gltf out/
import bpy, sys, os, json, math
from mathutils import Matrix, Vector, Quaternion

argv = sys.argv[sys.argv.index("--") + 1:]
SPEC, SRC_GLTF, OUT = argv[0], argv[1], argv[2]
PREVIEW = len(argv) > 3 and argv[3] == "preview"

from bl_ext.user_default.mpfb.services.humanservice import HumanService

# MPFB mixamo rig name -> Arash's bone names (the game finds bones by these names)
def game_name(n):
    n = n.replace("mixamorig:", "")
    return {"Spine1": "Spine01", "Spine2": "Spine02", "Neck": "neck"}.get(n, n)

def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    for a in list(bpy.data.actions):
        bpy.data.actions.remove(a)
    for coll in (bpy.data.meshes, bpy.data.armatures, bpy.data.materials, bpy.data.images):
        for x in list(coll):
            if x.users == 0:
                coll.remove(x)

def world_rot(obj, mat):
    return (obj.matrix_world @ mat).to_quaternion()

def update():
    bpy.context.view_layer.update()

def ordered(arm):
    out = []
    def walk(b):
        out.append(b.name)
        for c in b.children:
            walk(c)
    for b in arm.data.bones:
        if b.parent is None:
            walk(b)
    return out

def import_source():
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=SRC_GLTF)
    objs = [o for o in bpy.data.objects if o not in before]
    src = [o for o in objs if o.type == "ARMATURE"][0]
    acts = {}
    for a in bpy.data.actions:
        for key in ("walk", "run"):
            if a.name.lower().startswith(key):
                acts[key] = a
    if src.animation_data is None:
        src.animation_data_create()
    for t in list(src.animation_data.nla_tracks):
        src.animation_data.nla_tracks.remove(t)
    return src, objs, acts

def build_human(p):
    info = HumanService._create_default_human_info_dict()
    info["phenotype"].update(p["phenotype"])
    info["proxy"] = p["proxy"]
    info["rig"] = "mixamo"
    info["eyes"] = "low-poly/low-poly.mhclo"
    info["eyebrows"] = p.get("eyebrows", "eyebrow001/eyebrow001.mhclo")
    info["eyelashes"] = "eyelashes01/eyelashes01.mhclo"
    info["hair"] = p.get("hair", "")
    info["clothes"] = p.get("clothes", [])
    info["skin_mhmat"] = p["skin"]
    info["skin_material_type"] = "GAMEENGINE"
    info["eyes_material_type"] = "MAKESKIN"
    info["clothes_material_type"] = "MAKESKIN"
    info["alternative_materials"] = {}
    info["name"] = p["name"]
    s = HumanService.get_default_deserialization_settings()
    s["subdiv_levels"] = 0
    s["override_skin_model"] = "GAMEENGINE"
    basemesh = HumanService.deserialize_from_dict(info, s)
    rig = basemesh.parent if basemesh.parent and basemesh.parent.type == "ARMATURE" else None
    if rig is None:
        rig = [o for o in bpy.data.objects if o.type == "ARMATURE" and o.name.startswith(p["name"])][0]
    return basemesh, rig

def bake_mesh_rest(rig):
    """Applies the rig's current pose to every skinned mesh and makes it the new rest pose."""
    for o in [c for c in bpy.data.objects if c.type == "MESH" and c.find_armature() == rig]:
        bpy.context.view_layer.objects.active = o
        o.select_set(True)
        if o.data.shape_keys:
            o.shape_key_add(name="__mix", from_mix=True)
            keys = o.data.shape_keys.key_blocks
            for k in list(keys):
                if k.name != "__mix":
                    o.shape_key_remove(k)
            o.shape_key_remove(o.data.shape_keys.key_blocks["__mix"])
        for m in list(o.modifiers):
            if m.type == "ARMATURE":
                name = m.name
                bpy.ops.object.modifier_apply(modifier=name)
                nm = o.modifiers.new(name, "ARMATURE")
                nm.object = rig
                break
        o.select_set(False)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="POSE")
    bpy.ops.pose.armature_apply(selected=False)
    bpy.ops.object.mode_set(mode="OBJECT")

def align_rest(rig, src, mapping):
    """Turns each mapped bone so its direction matches Arash's rest pose (T vs A pose), then bakes it."""
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="POSE")
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
    for bn in ordered(rig):
        sn = mapping.get(bn)
        if sn is None or sn not in src.data.bones:
            continue
        # only the limbs differ between the two rest poses (T vs A); spine, neck and head keep their own
        if bn in ("Hips", "Spine", "Spine01", "Spine02", "neck", "Head") or "Hand" in bn and bn not in ("LeftHand", "RightHand"):
            continue
        pb = rig.pose.bones[bn]
        sb = src.data.bones[sn]
        dt = (rig.matrix_world @ pb.tail) - (rig.matrix_world @ pb.head)
        ds = (src.matrix_world @ sb.tail_local) - (src.matrix_world @ sb.head_local)
        if dt.length < 1e-6 or ds.length < 1e-6:
            continue
        q = dt.normalized().rotation_difference(ds.normalized())
        wm = rig.matrix_world @ pb.matrix
        head = wm.translation.copy()
        nw = Matrix.Translation(head) @ q.to_matrix().to_4x4() @ Matrix.Translation(-head) @ wm
        pb.matrix = rig.matrix_world.inverted() @ nw
        update()
    bpy.ops.object.mode_set(mode="OBJECT")
    bake_mesh_rest(rig)

def retarget(rig, src, mapping, act, name):
    src.animation_data.action = act
    f0, f1 = int(act.frame_range[0]), int(act.frame_range[1])
    names = [b for b in ordered(rig) if b in mapping and mapping[b] in src.data.bones]
    rs_rest = {b: (src.matrix_world @ src.data.bones[mapping[b]].matrix_local).to_quaternion() for b in names}
    rt_rest = {b: (rig.matrix_world @ rig.data.bones[b].matrix_local).to_quaternion() for b in names}
    h_src = (src.matrix_world @ src.data.bones[mapping["Hips"]].head_local)
    h_tgt = (rig.matrix_world @ rig.data.bones["Hips"].head_local)
    ratio = h_tgt.z / max(h_src.z, 1e-4)
    if rig.animation_data is None:
        rig.animation_data_create()
    new = bpy.data.actions.new(name)
    rig.animation_data.action = new
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="POSE")
    for f in range(f0, f1 + 1):
        bpy.context.scene.frame_set(f)
        for pb in rig.pose.bones:
            pb.matrix_basis = Matrix.Identity(4)
        update()
        for b in names:
            pb = rig.pose.bones[b]
            sp = src.pose.bones[mapping[b]]
            rs = (src.matrix_world @ sp.matrix).to_quaternion()
            want = rs @ rs_rest[b].inverted() @ rt_rest[b]
            wm = rig.matrix_world @ pb.matrix
            loc = wm.translation.copy()
            if b == "Hips":
                hs = (src.matrix_world @ sp.matrix).translation
                loc = Vector((h_tgt.x + (hs.x - h_src.x) * ratio, h_tgt.y + (hs.y - h_src.y) * ratio, h_tgt.z + (hs.z - h_src.z) * ratio))
            nw = Matrix.LocRotScale(loc, want, wm.to_scale())
            pb.matrix = rig.matrix_world.inverted() @ nw
            update()
        for b in names:
            pb = rig.pose.bones[b]
            pb.keyframe_insert("rotation_quaternion", frame=f)
            if b == "Hips":
                pb.keyframe_insert("location", frame=f)
    bpy.ops.object.mode_set(mode="OBJECT")
    new.use_fake_user = True
    tr = rig.animation_data.nla_tracks.new()
    tr.name = name
    tr.strips.new(name, f0, new)
    rig.animation_data.action = None
    return new

def shrink_images(maxpx):
    for img in bpy.data.images:
        if img.size[0] > maxpx or img.size[1] > maxpx:
            img.scale(maxpx, maxpx)

def render_preview(rig, path):
    scn = bpy.context.scene
    scn.render.engine = "CYCLES"
    scn.cycles.samples = 12
    scn.cycles.device = "CPU"
    scn.render.resolution_x, scn.render.resolution_y = 520, 720
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scn.collection.objects.link(cam)
    cam.location = (0.6, -3.6, 1.1)
    cam.rotation_euler = (math.radians(88), 0, math.radians(9))
    scn.camera = cam
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 3.5
    sun.rotation_euler = (math.radians(50), 0, math.radians(30))
    scn.collection.objects.link(sun)
    scn.world = scn.world or bpy.data.worlds.new("w")
    scn.world.color = (0.55, 0.6, 0.7)
    scn.render.filepath = path
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam)
    bpy.data.objects.remove(sun)

def main():
    spec = json.load(open(SPEC))
    report = []
    for p in spec["people"]:
        clear_scene()
        src, src_objs, acts = import_source()
        for o in src_objs:
            if o.type == "MESH":
                o.hide_render = True
        basemesh, rig = build_human(p)
        bpy.ops.object.mode_set(mode="OBJECT") if bpy.context.object and bpy.context.object.mode != "OBJECT" else None
        # rename the rig's bones to the game's names
        for b in rig.data.bones:
            b.name = game_name(b.name)
        src_names = {b.name for b in src.data.bones}
        mapping = {b.name: b.name for b in rig.data.bones if b.name in src_names}
        align_rest(rig, src, mapping)
        made = []
        for key in ("walk", "run"):
            if key in acts:
                made.append(retarget(rig, src, mapping, acts[key], key))
        # drop the source and the hidden base mesh
        src.animation_data.action = None
        for o in src_objs:
            bpy.data.objects.remove(o, do_unlink=True)
        for a in list(bpy.data.actions):
            if a not in made:
                bpy.data.actions.remove(a)
        bpy.data.objects.remove(basemesh, do_unlink=True)
        shrink_images(int(p.get("tex", 512)))
        if PREVIEW:
            rig.animation_data.action = made[0]
            bpy.context.scene.frame_set(int(made[0].frame_range[0]) + 8)
            render_preview(rig, os.path.join(OUT, "preview_%s.png" % p["name"]))
            rig.animation_data.action = None
        tris = 0
        for o in bpy.data.objects:
            if o.type == "MESH":
                o.data.calc_loop_triangles()
                tris += len(o.data.loop_triangles)
        d = os.path.join(OUT, p["name"])
        os.makedirs(d, exist_ok=True)
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.export_scene.gltf(filepath=os.path.join(d, p["name"] + ".gltf"), export_format="GLTF_SEPARATE",
            export_animations=True, export_animation_mode="NLA_TRACKS", export_apply=True, export_yup=True,
            export_image_format="JPEG", export_jpeg_quality=85, export_def_bones=True, export_extras=False)
        report.append({"name": p["name"], "tris": tris, "bones": len(rig.data.bones), "anims": [a.name for a in made]})
        print("PERSON", json.dumps(report[-1]))
    json.dump(report, open(os.path.join(OUT, "report.json"), "w"), indent=1)

main()
