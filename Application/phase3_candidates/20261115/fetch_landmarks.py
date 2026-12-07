import hashlib,json,time,urllib.request
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
from urllib.parse import quote
HERE=Path(__file__).parent; DATA=HERE/'data'/'landmarks'; REV='bf1fc5a65ce5ccccdd25eba01f55558db2ccbf32'; REPO='https://huggingface.co/datasets/ISL500/ISL-DATA/resolve/'+REV+'/'
manifest=json.loads((HERE/'landmark_inventory.json').read_text(encoding='utf8'))
clips=[c for r in manifest['rows'] for c in r['landmark_paths']]
def fetch(row):
 target=DATA/row['signer']/(Path(row['path']).name)
 target.parent.mkdir(parents=True,exist_ok=True)
 if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest()==row['oid']:return 'cached'
 tmp=target.with_suffix('.h5.part')
 err=None
 for attempt in range(4):
  try:
   req=urllib.request.Request(REPO+quote(row['path'],safe='/'),headers={'User-Agent':'SIGNA research prototype'})
   with urllib.request.urlopen(req,timeout=90) as r: content=r.read()
   if len(content)!=row['size'] or hashlib.sha256(content).hexdigest()!=row['oid']:
    raise ValueError('Downloaded landmark size or SHA-256 mismatch: '+row['path'])
   tmp.write_bytes(content);tmp.replace(target);return 'downloaded'
  except Exception as exc:
   err=exc;tmp.unlink(missing_ok=True);time.sleep(2**attempt)
 raise err
counts={'downloaded':0,'cached':0}
with ThreadPoolExecutor(max_workers=8) as pool:
 fs=[pool.submit(fetch,c) for c in clips]
 for i,f in enumerate(as_completed(fs),1):
  counts[f.result()]+=1
  if i%100==0:print(f'{i}/{len(fs)} landmarks checked',flush=True)
print(json.dumps({'clips':len(clips),**counts,'folder':str(DATA)},indent=2))
