"""Photos -> textured mesh -> Blender scene, with COLMAP + OpenMVS on the CPU.

Usage:
  python pipeline.py <photo folder> [--out WORK] [--quality low|medium|high]
                     [--max-images N] [--from STEP]

Steps (each is skipped when its output already exists, so re-running resumes):
  features, match, map, undistort, densify, mesh, texture, blender
Tool paths come from tools.json beside this script (written by install_tools.ps1).
"""
import argparse, json, math, os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
STEPS = ["features", "match", "map", "undistort", "densify", "mesh", "texture", "blender"]
EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
QUALITY = {  # max image size for COLMAP, OpenMVS resolution level
    "low": dict(colmap_size=1600, level=2, tex_level=1),
    "medium": dict(colmap_size=3200, level=1, tex_level=0),
    "high": dict(colmap_size=4800, level=0, tex_level=0),
}


def load_tools():
    p = os.path.join(HERE, "tools.json")
    if not os.path.exists(p):
        sys.exit("tools.json not found: run install_tools.ps1 first (after the user agrees to the download).")
    with open(p, encoding="utf-8-sig") as f:
        t = json.load(f)
    for k in ("colmap", "openmvs"):
        if not t.get(k) or not os.path.exists(t[k]):
            sys.exit(f"tools.json: '{k}' path missing or wrong: {t.get(k)!r}")
    if not t.get("blender") or not os.path.exists(t["blender"]):
        found = shutil.which("blender")
        t["blender"] = found or ""
    return t


class Runner:
    def __init__(self, work):
        self.logs = os.path.join(work, "logs")
        os.makedirs(self.logs, exist_ok=True)

    def run(self, step, cmd, cwd=None):
        log = os.path.join(self.logs, f"{step}.log")
        print(f"[{time.strftime('%H:%M:%S')}] {step}: {os.path.basename(cmd[0])} …", flush=True)
        t0 = time.time()
        with open(log, "a", encoding="utf-8", errors="replace") as f:
            f.write("\n$ " + " ".join(f'"{c}"' if " " in str(c) else str(c) for c in cmd) + "\n")
            f.flush()
            p = subprocess.run([str(c) for c in cmd], cwd=cwd, stdout=f, stderr=subprocess.STDOUT)
        if p.returncode != 0:
            with open(log, encoding="utf-8", errors="replace") as f:
                tail = f.readlines()[-25:]
            print("".join(tail))
            # OpenMVS writes its messages to <tool>-*.log in its working folder, not stdout
            if cwd and os.path.isdir(cwd):
                logs = sorted((os.path.join(cwd, f) for f in os.listdir(cwd) if f.endswith(".log")),
                              key=os.path.getmtime)
                if logs:
                    with open(logs[-1], encoding="utf-8", errors="replace") as f:
                        print(f"--- {logs[-1]} ---\n" + "".join(f.readlines()[-25:]))
            sys.exit(f"Step '{step}' failed (exit {p.returncode}). Full log: {log}")
        print(f"    done in {(time.time() - t0) / 60:.1f} min", flush=True)


def colmap_help(colmap, sub):
    try:
        out = subprocess.run([colmap, sub, "-h"], capture_output=True, text=True, timeout=60)
        return out.stdout + out.stderr
    except Exception:
        return ""


def pick_opt(help_text, *names):
    """COLMAP renamed options between versions (SiftExtraction.* -> FeatureExtraction.* ...)."""
    for n in names:
        if n in help_text:
            return n
    return None


def select_images(src, work, max_images):
    files = sorted(f for f in os.listdir(src) if os.path.splitext(f)[1].lower() in EXTS)
    if not files:
        sys.exit(f"No JPG/PNG/TIFF images in {src} (convert HEIC to JPG first).")
    if not max_images or len(files) <= max_images:
        return src, files
    step = len(files) / max_images
    chosen = [files[int(i * step)] for i in range(max_images)]
    dst = os.path.join(work, "images_subset")
    os.makedirs(dst, exist_ok=True)
    for f in chosen:
        if not os.path.exists(os.path.join(dst, f)):
            shutil.copy2(os.path.join(src, f), dst)
    print(f"Using {len(chosen)} of {len(files)} photos (even spread).")
    return dst, chosen


def same_size(folder, files):
    try:
        from PIL import Image
        sizes = set()
        for f in files[:: max(1, len(files) // 20)]:
            with Image.open(os.path.join(folder, f)) as im:
                sizes.add(im.size)
        return len(sizes) == 1
    except Exception:
        return False


def largest_model(sparse):
    best, best_n = None, -1
    for d in sorted(os.listdir(sparse)):
        p = os.path.join(sparse, d, "images.bin")
        if os.path.exists(p) and os.path.getsize(p) > best_n:
            best, best_n = os.path.join(sparse, d), os.path.getsize(p)
    return best


def quat_to_R(qw, qx, qy, qz):
    return [
        [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
        [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
        [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
    ]


def export_cameras(colmap, model_dir, work, runner):
    """Camera centres + 'up' vectors (world space) for levelling the model in Blender."""
    txt = os.path.join(work, "sparse_txt")
    os.makedirs(txt, exist_ok=True)
    runner.run("cameras", [colmap, "model_converter", "--input_path", model_dir,
                           "--output_path", txt, "--output_type", "TXT"])
    cams = []
    with open(os.path.join(txt, "images.txt"), encoding="utf-8") as f:
        lines = [l for l in f if not l.startswith("#")]
    for line in lines[0::2]:
        v = line.split()
        if len(v) < 10:
            continue
        qw, qx, qy, qz, tx, ty, tz = map(float, v[1:8])
        R = quat_to_R(qw, qx, qy, qz)
        Rt = [[R[j][i] for j in range(3)] for i in range(3)]  # transpose
        c = [-sum(Rt[i][k] * (tx, ty, tz)[k] for k in range(3)) for i in range(3)]
        up = [-Rt[i][1] for i in range(3)]      # camera -Y is up
        view = [Rt[i][2] for i in range(3)]     # camera +Z looks forward
        cams.append(dict(c=c, up=up, view=view))
    with open(os.path.join(work, "cameras.json"), "w") as f:
        json.dump(cams, f)
    return len(cams)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("photos")
    ap.add_argument("--out")
    ap.add_argument("--quality", choices=QUALITY, default="medium")
    ap.add_argument("--max-images", type=int)
    ap.add_argument("--from", dest="start", choices=STEPS)
    a = ap.parse_args()

    photos = os.path.abspath(a.photos)
    work = os.path.abspath(a.out or photos.rstrip("\\/") + "_3d")
    os.makedirs(work, exist_ok=True)
    q = QUALITY[a.quality]
    t = load_tools()
    colmap, mvs = t["colmap"], t["openmvs"]
    exe = lambda name: os.path.join(mvs, name + (".exe" if os.name == "nt" else ""))
    r = Runner(work)
    force = set(STEPS[STEPS.index(a.start):]) if a.start else set()
    T0 = time.time()

    db = os.path.join(work, "database.db")
    sparse = os.path.join(work, "sparse")
    dense = os.path.join(work, "dense")
    mvsdir = os.path.join(work, "mvs")
    model = os.path.join(work, "model")
    for d in (sparse, mvsdir, model):
        os.makedirs(d, exist_ok=True)

    imgdir, files = select_images(photos, work, a.max_images)
    print(f"Photos: {len(files)} | quality: {a.quality} | work folder: {work}")

    def todo(step, done_marker):
        if step in force and os.path.exists(done_marker):
            if os.path.isdir(done_marker):
                shutil.rmtree(done_marker)
            else:
                os.remove(done_marker)
        return not os.path.exists(done_marker)

    # 1. features
    if todo("features", db):
        h = colmap_help(colmap, "feature_extractor")
        gpu = pick_opt(h, "--FeatureExtraction.use_gpu", "--SiftExtraction.use_gpu")
        size = pick_opt(h, "--FeatureExtraction.max_image_size", "--SiftExtraction.max_image_size")
        cmd = [colmap, "feature_extractor", "--database_path", db, "--image_path", imgdir]
        if gpu: cmd += [gpu, "0"]
        if size: cmd += [size, str(q["colmap_size"])]
        if same_size(imgdir, files):
            cmd += ["--ImageReader.single_camera", "1"]
        r.run("features", cmd)

    # 2. match
    marker = os.path.join(work, ".matched")
    if todo("match", marker):
        matcher = "exhaustive_matcher" if len(files) <= 200 else "sequential_matcher"
        h = colmap_help(colmap, matcher)
        gpu = pick_opt(h, "--FeatureMatching.use_gpu", "--SiftMatching.use_gpu")
        cmd = [colmap, matcher, "--database_path", db]
        if gpu: cmd += [gpu, "0"]
        r.run("match", cmd)
        open(marker, "w").close()

    # 3. map (structure from motion)
    if todo("map", os.path.join(sparse, "0")):
        r.run("map", [colmap, "mapper", "--database_path", db, "--image_path", imgdir, "--output_path", sparse])
    best = largest_model(sparse)
    if not best:
        sys.exit("COLMAP could not reconstruct any cameras: see references/troubleshooting.md (overlap/blur).")
    ncam = export_cameras(colmap, best, work, r)
    print(f"    registered {ncam} of {len(files)} photos (model {os.path.basename(best)})")
    if ncam < max(8, len(files) * 0.4):
        print("    ! fewer than 40% of photos registered: expect holes. Consider more overlap.")

    # 4. undistort
    if todo("undistort", os.path.join(dense, "sparse")):
        if os.path.exists(dense):
            shutil.rmtree(dense)
        r.run("undistort", [colmap, "image_undistorter", "--image_path", imgdir, "--input_path", best,
                            "--output_path", dense, "--output_type", "COLMAP",
                            "--max_image_size", str(q["colmap_size"])])

    # 5. OpenMVS: import + densify
    scene = os.path.join(mvsdir, "scene.mvs")
    scene_dense = os.path.join(mvsdir, "scene_dense.mvs")
    if todo("densify", scene_dense):
        r.run("densify", [exe("InterfaceCOLMAP"), "-i", dense, "-o", scene,
                          "--image-folder", os.path.join(dense, "images"), "-w", mvsdir], cwd=mvsdir)
        r.run("densify", [exe("DensifyPointCloud"), scene, "-o", scene_dense,
                          "--resolution-level", str(q["level"]), "-w", mvsdir], cwd=mvsdir)

    # 6. mesh
    mesh = os.path.join(mvsdir, "scene_dense_mesh.ply")
    if todo("mesh", mesh):
        r.run("mesh", [exe("ReconstructMesh"), scene_dense, "-o", mesh, "-w", mvsdir], cwd=mvsdir)

    # 7. texture -> OBJ
    obj = os.path.join(model, "model.obj")
    if todo("texture", obj):
        r.run("texture", [exe("TextureMesh"), scene_dense, "-m", mesh, "-o", os.path.join(mvsdir, "model.mvs"),
                          "--export-type", "obj", "--resolution-level", str(q["tex_level"]),
                          "-w", mvsdir], cwd=mvsdir)
        for f in os.listdir(mvsdir):
            if f.startswith("model") and os.path.splitext(f)[1].lower() in (".obj", ".mtl", ".png", ".jpg"):
                shutil.copy2(os.path.join(mvsdir, f), model)
        if not os.path.exists(obj):
            sys.exit(f"TextureMesh finished but {obj} was not written; see logs/texture.log")

    # 8. Blender scene + preview
    blend = os.path.join(work, "model.blend")
    if todo("blender", blend):
        if not t["blender"]:
            print("Blender not found: skipping the .blend step (set 'blender' in tools.json).")
        else:
            r.run("blender", [t["blender"], "-b", "--factory-startup", "--python",
                              os.path.join(HERE, "blender_setup.py"), "--", obj,
                              os.path.join(work, "cameras.json"), blend, os.path.join(work, "preview.png")])

    print(f"\nFinished in {(time.time() - T0) / 60:.1f} min")
    print(f"  mesh:    {obj}")
    print(f"  blender: {blend}")
    print(f"  preview: {os.path.join(work, 'preview.png')}")


if __name__ == "__main__":
    main()
