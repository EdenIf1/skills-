# Troubleshooting

| Symptom (log) | Meaning | Fix |
|---|---|---|
| `map` step: "No good initial image pair found" or very few images registered | COLMAP could not link the photos: too little overlap, blur, or a textureless subject | Reshoot with more overlap; remove blurry photos; try `--quality high` (more features); for small objects add a textured background |
| Several separate models in `sparse/` (0, 1, 2…) | The set split into groups that don't overlap | The pipeline uses the largest one. Add photos bridging the gap |
| `densify` killed / "bad allocation" / very slow | Out of memory | `--quality low` or `--max-images 100`; close other apps |
| Dense cloud empty or tiny | Photos too small or too blurry, or wrong undistortion | Check `check_photos.py`; use original full-size images, not screenshots/WhatsApp copies |
| Mesh full of blobs / floating bits | Background clutter, sky, moving things | Expected to some degree; delete loose parts in Blender (Edit mode → select linked → delete) |
| Texture blurry or patchy | Mixed lighting or low resolution | Shoot in even light; `--quality high` for small sets |
| Model upside down or tilted in Blender | Levelling uses camera positions and can fail for top-down drone sets | Rotate object `Scan` in Blender; for drone sets this is usually already right |
| `InterfaceCOLMAP` fails to find images | Undistort step incomplete | Re-run with `--from undistort` |
| Tool not found | `tools.json` paths wrong | Re-run `install_tools.ps1`, or fix the paths in `scripts/tools.json` |

COLMAP docs: https://colmap.github.io/ · OpenMVS wiki: https://github.com/cdcseacave/openMVS/wiki
