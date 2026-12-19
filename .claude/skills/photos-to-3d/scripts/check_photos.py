"""Quick sanity check of a photo set before photogrammetry.

Usage: python check_photos.py <folder>
Reports count, resolutions, cameras/focal lengths, dark and blurry images, and a verdict.
Needs Pillow (pip install pillow). Blur is estimated from edge energy on a downscaled copy,
so treat it as a hint, not a measurement.
"""
import sys, os, statistics
from collections import Counter

try:
    from PIL import Image, ImageFilter, ImageStat, ExifTags
except ImportError:
    sys.exit("Pillow is missing: pip install pillow")

EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".webp"}
TAGS = {v: k for k, v in ExifTags.TAGS.items()}


def analyse(path):
    with Image.open(path) as im:
        w, h = im.size
        exif = im.getexif() if hasattr(im, "getexif") else {}
        ifd = exif.get_ifd(0x8769) if hasattr(exif, "get_ifd") else {}
        model = str(exif.get(TAGS.get("Model"), "") or "").strip()
        focal = ifd.get(TAGS.get("FocalLength")) or exif.get(TAGS.get("FocalLength"))
        try:
            focal = round(float(focal), 1) if focal else None
        except (TypeError, ValueError):
            focal = None
        g = im.convert("L")
        g.thumbnail((800, 800))
        brightness = ImageStat.Stat(g).mean[0]
        edges = g.filter(ImageFilter.FIND_EDGES)
        sharp = ImageStat.Stat(edges).var[0]
    return dict(w=w, h=h, model=model, focal=focal, bright=brightness, sharp=sharp)


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    folder = sys.argv[1]
    files = sorted(f for f in os.listdir(folder) if os.path.splitext(f)[1].lower() in EXTS)
    if not files:
        sys.exit(f"No images found in {folder}")
    heic = [f for f in files if f.lower().endswith(".heic")]
    rows = {}
    for f in files:
        if f in heic:
            continue
        try:
            rows[f] = analyse(os.path.join(folder, f))
        except Exception as e:  # unreadable file
            print(f"  ! cannot read {f}: {e}")
    n = len(rows)
    print(f"Images: {len(files)} ({n} readable)")
    if heic:
        print(f"  ! {len(heic)} HEIC files: COLMAP cannot read HEIC. Convert to JPG first (or set the phone to 'Most compatible').")
    if not n:
        return
    sizes = Counter((r["w"], r["h"]) for r in rows.values())
    print("Resolutions:", ", ".join(f"{w}x{h} ×{c}" for (w, h), c in sizes.most_common(4)))
    models = Counter(r["model"] or "unknown" for r in rows.values())
    focals = Counter(r["focal"] for r in rows.values())
    print("Cameras:", ", ".join(f"{m} ×{c}" for m, c in models.most_common(3)))
    print("Focal lengths:", ", ".join(f"{f}mm ×{c}" if f else f"unknown ×{c}" for f, c in focals.most_common(4)))

    sharp_vals = [r["sharp"] for r in rows.values()]
    med = statistics.median(sharp_vals)
    blurry = sorted(f for f, r in rows.items() if r["sharp"] < med * 0.35)
    dark = sorted(f for f, r in rows.items() if r["bright"] < 35)
    if blurry:
        print(f"Possibly blurry ({len(blurry)}): {', '.join(blurry[:15])}{' …' if len(blurry) > 15 else ''}")
    if dark:
        print(f"Very dark ({len(dark)}): {', '.join(dark[:15])}{' …' if len(dark) > 15 else ''}")

    problems = []
    if n < 20:
        problems.append("fewer than 20 photos: likely to fail or leave holes; shoot more with overlap")
    if len(focals) > 2 or len(models) > 1:
        problems.append("mixed cameras or zoom levels: works, but one lens/zoom gives better results")
    if len(blurry) > n * 0.2:
        problems.append("many blurry photos: delete or reshoot them")
    min_side = min(min(w, h) for (w, h) in sizes)
    if min_side < 1000:
        problems.append("low resolution (<1000 px): use original photos, not messaging-app copies")
    if n > 150:
        problems.append(f"{n} photos is heavy for 16 GB RAM: consider --max-images 150")

    print("\nVerdict:", "OK to run" if not problems else "run with caution")
    for p in problems:
        print("  -", p)
    est = max(5, round(n * 0.35)), max(10, round(n * 0.9))
    print(f"Estimated time on CPU (medium): ~{est[0]}–{est[1]} min")


if __name__ == "__main__":
    main()
