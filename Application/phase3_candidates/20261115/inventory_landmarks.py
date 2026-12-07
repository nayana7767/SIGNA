import json,re,time,urllib.request,urllib.error
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
REV='bf1fc5a65ce5ccccdd25eba01f55558db2ccbf32'; BASE='https://huggingface.co/api/datasets/ISL500/ISL-DATA/tree/'
root=Path(__file__).parent
videos=json.loads((root/'video_inventory.json').read_text(encoding='utf8'))
targets={r['sign'] for r in videos['rows']}
canonical={}
for row in videos['rows']:
 for clip in row['clips']:canonical.setdefault(clip['signer'],{})[Path(clip['path']).stem]=row['sign']
def worker(n):
 user=f'User{n:03d}'; path=f'Landmarks/MediaPipe/ISL_DATA_{user.upper()}'; url=f'{BASE}{REV}/{path}?limit=1000'; found=[];pages=0;items=0
 while url:
  err=None
  for attempt in range(5):
   try:
    req=urllib.request.Request(url,headers={'User-Agent':'SIGNA research inventory/1.0'})
    with urllib.request.urlopen(req,timeout=60) as r: batch=json.load(r); link=r.headers.get('Link','')
    err=None;break
   except Exception as e:
    err=e; time.sleep(min(10,2**attempt))
  if err:raise err
  pages+=1;items+=len(batch)
  for x in batch:
   base=Path(x.get('path','')).stem
   if base in canonical.get(user,{}):
    found.append({'sign':canonical[user][base],'signer':user,'path':x['path'],'size':x.get('size',0),'oid':x.get('lfs',{}).get('oid'),'stem':base})
  m=re.search(r'<([^>]+)>;\s*rel="next"',link);url=m.group(1) if m else None
 return user,{'pages':pages,'metadata_entries':items,'matching_canonical_clips':found}
results={}
with ThreadPoolExecutor(max_workers=5) as pool:
 futures=[pool.submit(worker,n) for n in range(1,16)]
 for f in as_completed(futures):
  user,row=f.result();results[user]=row;print(user,row['pages'],'pages',len(row['matching_canonical_clips']),'target landmarks',flush=True)
clips=[clip for r in results.values() for clip in r['matching_canonical_clips']]
by_sign={label:[c for c in clips if c['sign']==label] for label in sorted(targets)}
rows=[]
for old in videos['rows']:
 ms=by_sign[old['sign']]
 rows.append({'sign':old['sign'],'group':old['group'],'available_clips':old['available_clips'],'unique_video_signers':old['unique_signers'],'landmark_clips':len(ms),'landmark_signers':len({c['signer'] for c in ms}),'status':'matching_landmarks' if ms else ('video_only' if old['available_clips'] else 'unavailable'),'landmark_paths':ms})
out={'dataset':'ISL500/ISL-DATA','revision':REV,'inventory_scope':'exact same filename stem as canonical Videos clip','users':results,'video_files_seen':videos['videos_seen'],'labels_seen':videos['dataset_labels_seen'],'matched_target_landmark_files':len(clips),'target_class_count':100,'rows':rows}
(root/'landmark_inventory.json').write_text(json.dumps(out,indent=2)+'\n',encoding='utf8')
summary={'classes_with_videos':sum(r['available_clips']>0 for r in rows),'classes_with_matching_landmarks':sum(r['landmark_clips']>0 for r in rows),'classes_all_15_signers':sum(r['landmark_signers']==15 for r in rows),'matching_landmark_clip_count':len(clips),'matching_landmark_total_bytes':sum(c['size'] for c in clips),'missing_class_landmarks':[r['sign'] for r in rows if not r['landmark_clips']],'per_signer_matching_landmarks':{u:len(r['matching_canonical_clips']) for u,r in results.items()}}
(root/'landmark_inventory_summary.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf8');print(json.dumps(summary,indent=2))
