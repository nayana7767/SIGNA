from pathlib import Path
p=Path(__file__).resolve().with_name("build_inventory_report.py")
s=p.read_text(encoding='utf8')
s=s.replace("landsummary=json.loads((here/'landmark_inventory_summary.json').read_text(encoding='utf8'))", "landsummary=json.loads((here/'landmark_inventory_summary.json').read_text(encoding='utf8'))\naudit=json.loads((here/'landmark_format_audit.json').read_text(encoding='utf8'))")
lines=s.splitlines()
for i,line in enumerate(lines):
 if "'- The sampled MediaPipe H5 file" in line:
  lines[i] = ' f"- All {audit[\'files_valid\']} downloaded H5 files passed size, SHA-256, finite-value, dtype, and tensor checks. Every tensor is float32 `(frames, 2, 21, 3)` at 30 fps, with 55-328 frames. Tensors contain two hands by 21 XYZ points, but no pose/shoulder data or handedness labels. Slot occupancy: both slots in 268 clips, slot 1 only in 337 clips, and slot 0 only in 25 clips; a single-hand slot is not a dependable left/right field.",' 
  break
else: raise SystemExit('Report line not found')
p.write_text('\n'.join(lines)+'\n',encoding='utf8')
