---
name: photos-to-3d
description: Turn a folder of photos (phone, camera or drone) into a textured 3D model opened in Blender, using free photogrammetry (COLMAP + OpenMVS) that runs on the CPU, so it works on Windows laptops without an NVIDIA card. Use this whenever the user wants to make a 3D model, scan, mesh or "digital twin" of a real object, room, building, street or area from their own pictures or video frames, says things like "turn my photos into 3D", "scan this chair", "make a model from the drone shots", or "צילמתי, תהפוך לתלת־ממד", even if they don't say photogrammetry. Not for importing ready-made map data such as Google 3D Tiles or OpenStreetMap (that is Blosm's job).
---

# Photos to 3D (photogrammetry → Blender)

Pipeline: photos → **COLMAP** (find camera positions, sparse points) → **OpenMVS** (dense points, mesh, texture) → **Blender** (import, centre, level, light, save `.blend` + preview PNG).

Everything runs on the CPU. That is slower than CUDA but works on integrated AMD/Intel graphics. Rough times on a 16 GB laptop: 40 photos ≈ 10–25 min, 100 photos ≈ 30–90 min. Tell the user the estimate before starting, and run long steps in the background.

## 1. Set up once

Check `scripts/tools.json` (written by the installer). If it is missing or a path in it no longer exists, set the tools up:

```powershell
powershell -ExecutionPolicy Bypass -File "<skill>/scripts/install_tools.ps1"
```

The installer downloads the official Windows builds from GitHub (COLMAP ≈ 80 MB, OpenMVS ≈ 40 MB) into `%LOCALAPPDATA%\photos-to-3d\` and writes `tools.json`. Downloading is the user's call: before running it, tell them what will be downloaded, from where and how big, and run it only after they agree. Blender is found automatically under `C:\Program Files\Blender Foundation\`; if it is elsewhere, edit `blender` in `tools.json`.

## 2. Check the photos before spending an hour

```bash
python "<skill>/scripts/check_photos.py" "<photo folder>"
```

It reports the count, resolution, mixed cameras/zoom, very dark or blurry shots, and prints a verdict. Act on it:
- Fewer than ~20 photos, or many blurry ones → ask for a reshoot rather than producing a bad model.
- More than ~150 photos on a 16 GB machine → suggest `--max-images 150` (the pipeline then picks an even spread) or split the area.
- Video instead of photos → extract frames first (2 frames/second is plenty), e.g. with ffmpeg: `ffmpeg -i clip.mp4 -vf fps=2 -q:v 2 frames/%04d.jpg`.

If the user asks how to shoot, read `references/shooting-guide.md` and give them the short version in their language.

## 3. Run the pipeline

```bash
python "<skill>/scripts/pipeline.py" "<photo folder>" --out "<work folder>" [--quality low|medium|high] [--max-images N]
```

- `--quality medium` is the default and right for most cases. Use `low` for a fast first look (half-size images, coarser mesh), `high` only for small sets (<60 photos) where detail matters.
- The work folder defaults to `<photo folder>_3d`. The script resumes: re-running skips steps whose outputs already exist, so after a crash just run it again. `--from <step>` forces a restart from a step (`features`, `match`, `map`, `undistort`, `densify`, `mesh`, `texture`, `blender`).
- Each step logs to `<work>/logs/<step>.log`. On failure the script prints the last lines of that log. Read `references/troubleshooting.md` for what the common failures mean (too few registered images, out of memory, empty dense cloud).

Run it with `run_in_background` and wait for the completion notification; don't poll.

## 4. What comes out

In the work folder:
- `model/model.obj` (+ `.mtl` and texture images): the textured mesh, usable in any 3D app.
- `model.blend`: Blender scene with the model centred at the origin, roughly levelled using the camera positions, a sun + sky, and a camera framing it.
- `preview.png`: a render from that camera.

Look at `preview.png` yourself before reporting back, and send it to the user. Say honestly what is weak (holes, blurry areas, floating bits) and what would fix it (more overlap, shots from higher/lower, avoid shiny surfaces). Scale is arbitrary in photogrammetry: if the user needs real sizes, ask for one known measurement and scale the object in Blender (`model.blend`, object `Scan`).

## Notes

- Shiny, transparent, plain white or moving things (glass, cars, people, trees in wind) reconstruct badly. That is a limit of the method, not a bug.
- Drone photos of places: check local drone rules before encouraging flights; near borders and airports flying is often restricted.
- The model belongs to whoever took the photos, so unlike Google 3D Tiles it can be published, shared and embedded freely.
