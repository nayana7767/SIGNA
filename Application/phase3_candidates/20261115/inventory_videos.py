import json,re,time,urllib.request
from collections import defaultdict
from pathlib import Path
REV='bf1fc5a65ce5ccccdd25eba01f55558db2ccbf32'; BASE='https://huggingface.co/api/datasets/ISL500/ISL-DATA/tree/'
EXISTING='GO HELLO I SCHOOL THANK_YOU TOMORROW WHERE YOU DRINK EAT FOOD WATER HELP MOTHER FATHER YES NO MEDICINE PAIN'.split()
ADDITIONAL='PLEASE SORRY STOP WAIT COME SIT STAND UNDERSTAND DONT_UNDERSTAND NAME GOODBYE HUNGRY THIRSTY SLEEP REST WASH BATHROOM TOILET HOT COLD MORE FINISHED AGAIN DOCTOR NURSE HOSPITAL EMERGENCY FEVER COUGH HEADACHE STOMACHACHE INJURY BLOOD ALLERGY APPOINTMENT AMBULANCE SAFE DANGER STATION TRAIN BUS TAXI AUTO TICKET PLATFORM ARRIVE DEPART LEFT RIGHT ROAD BANK MONEY PAY CASH CARD ACCOUNT ATM DEPOSIT WITHDRAW PRICE POLICE FIRE LOST ADDRESS NEAR FAR OPEN CLOSE TODAY YESTERDAY MORNING AFTERNOON NIGHT NOW LATER EARLY LATE WORK HOME FAMILY FRIEND'.split()
TARGET=EXISTING+ADDITIONAL
assert len(TARGET)==100 and len(set(TARGET))==100
def norm(x):return re.sub('[^a-z0-9]','',x.casefold())
def listing(path):
 url=f'{BASE}{REV}/{path}?limit=1000'; items=[]
 for attempt in range(4):
  try:
   req=urllib.request.Request(url,headers={'User-Agent':'SIGNA research inventory/1.0'})
   with urllib.request.urlopen(req,timeout=60) as r: items=json.load(r)
   return items
  except Exception:
   if attempt==3:raise
   time.sleep(2**attempt)
videos=defaultdict(list)
for n in range(1,16):
 user=f'User{n:03d}'
 for x in listing(f'Videos/{user}'):
  if x.get('type')=='file' and x['path'].endswith('.mp4'):
   stem=Path(x['path']).stem.split('__',1)[0]
   videos[norm(stem)].append({'signer':user,'path':x['path'],'size':x['size']})
 print(user,len(videos) and sum(len(v) for v in videos.values()),flush=True)
rows=[]
for label in TARGET:
 items=videos.get(norm(label),[])
 rows.append({'sign':label,'group':'existing' if label in EXISTING else 'proposed addition','available_clips':len(items),'unique_signers':len({i['signer'] for i in items}),'status':'dataset_label_present' if items else 'unavailable','dataset_labels':sorted({Path(i['path']).stem.split('__',1)[0] for i in items}),'clips':items})
result={'dataset':'ISL500/ISL-DATA','revision':REV,'licence':'Research and academic use only per dataset card; commercial use requires contacting authors.','target_count':100,'videos_seen':sum(map(len,videos.values())),'dataset_labels_seen':len(videos),'rows':rows}
out=Path(__file__).with_name('video_inventory.json');out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
summary={'total_target_signs':100,'target_signs_with_video_labels':sum(bool(x['available_clips']) for x in rows),'unavailable':[x['sign'] for x in rows if not x['available_clips']],'counts':{x['sign']:x['available_clips'] for x in rows if x['available_clips']}}
Path(__file__).with_name('video_inventory_summary.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf8');print(json.dumps(summary,indent=2))
