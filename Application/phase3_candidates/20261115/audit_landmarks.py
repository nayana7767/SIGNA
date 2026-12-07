import hashlib,json
from collections import Counter
from pathlib import Path
import h5py,numpy as np
here=Path(__file__).parent; inv=json.loads((here/'landmark_inventory.json').read_text(encoding='utf8'))
rows=[c for r in inv['rows'] for c in r['landmark_paths']]
shapes=Counter();fps=Counter();bad=[];slot_hist=Counter();frame_hist=Counter();samples=[]
for i,row in enumerate(rows,1):
 p=here/'data'/'landmarks'/row['signer']/Path(row['path']).name
 if not p.is_file():bad.append({'path':row['path'],'error':'missing'});continue
 b=p.read_bytes()
 if len(b)!=row['size'] or hashlib.sha256(b).hexdigest()!=row['oid']:
  bad.append({'path':row['path'],'error':'size_or_hash'});continue
 try:
  with h5py.File(p,'r') as f:
   if 'intermediate' not in f:raise ValueError('missing intermediate dataset')
   a=f['intermediate'][:];fps[float(f.attrs.get('target_fps',0))]+=1
   if a.ndim!=4 or a.shape[1:]!=(2,21,3):raise ValueError(f'unexpected shape {a.shape}')
   if a.dtype!=np.float32 or not np.isfinite(a).all():raise ValueError('dtype or non-finite data')
   shapes[str(a.shape)]+=1
   active=(np.abs(a).sum(axis=(2,3))>0)
   slot_hist[str(int(active.sum(axis=0)[0]>0))+str(int(active.sum(axis=0)[1]>0))]+=1
   frame_hist[int((active.any(axis=1)).sum())]+=1
   if i==1:samples=[float(a.min()),float(a.max()),float(a[...,0].min()),float(a[...,0].max()),float(a[...,1].min()),float(a[...,1].max()),float(a[...,2].min()),float(a[...,2].max())]
 except Exception as e:bad.append({'path':row['path'],'error':str(e)})
result={'files_expected':len(rows),'files_valid':len(rows)-len(bad),'issues':bad,'tensor_shapes':dict(shapes),'target_fps':dict(fps),'active_hand_slot_patterns':dict(slot_hist),'tracked_frame_count_distribution':dict(frame_hist),'first_sample_minmax_xyz':samples,'schema_note':'All sampled tensors are MediaPipe 2x21x3 hand coordinates; no handedness classes or pose/shoulder anchors appear in this H5 schema.'}
(here/'landmark_format_audit.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
print(json.dumps({k:v for k,v in result.items() if k not in ('issues',)},indent=2));print('issues',len(bad))
