"""KST collection slots; do not confuse a delayed run with the next report."""
import json,os
from datetime import datetime,time,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
KST=ZoneInfo('Asia/Seoul')
CRONS={'17 20 * * *':('morning','primary'), '43 21 * * *':('morning','backup'),
       '13 22 * * *':('morning','pre_report_recovery'), '13 0 * * *':('morning','late_recovery'),
       '17 6 * * *':('evening','primary'), '43 7 * * *':('evening','backup'),
       '13 8 * * *':('evening','pre_report_recovery'), '13 10 * * *':('evening','late_recovery')}
WINDOWS={'morning':(time(5,17),time(12)), 'evening':(time(15,17),time(23))}
def decide(event,cron,requested,now,data):
    local=now.astimezone(KST)
    mode,trigger=CRONS.get(cron,('manual','unknown_schedule')) if event=='schedule' else ((requested,'dispatch') if event=='workflow_dispatch' and requested in WINDOWS else ('manual',event))
    if event=='schedule' and mode=='manual':return {'run':False,'mode':mode,'reason':'unknown_schedule','trigger':trigger,'slot_date':''}
    if mode=='manual':return {'run':True,'mode':mode,'reason':'manual','trigger':trigger,'slot_date':''}
    start,end=WINDOWS[mode]
    # A delayed old invocation must never label itself as the other slot.
    if not start<=local.time()<end:return {'run':False,'mode':mode,'reason':'outside_slot_window','trigger':trigger,'slot_date':local.date().isoformat()}
    fresh=False
    try:
        made=datetime.fromisoformat(data['generated_at']).astimezone(KST)
        began=datetime.fromisoformat(data['started_at']).astimezone(KST)
        fresh=(data.get('mode')==mode and bool(data.get('run_id')) and bool(data.get('code_sha')) and
               began.date()==made.date()==local.date() and start<=began.time() and began<=made<=local and
               data.get('collection_status')=='partial' and data.get('list_sources_with_items',0)>0 and
               data.get('slot_date',local.date().isoformat())==local.date().isoformat())
    except (ValueError,TypeError,KeyError,AttributeError):pass
    return {'run':not fresh or trigger=='dispatch','mode':mode,'reason':'already_saved' if fresh and trigger!='dispatch' else 'collect','trigger':trigger,'slot_date':local.date().isoformat()}

def main():
    event=os.environ.get('EVENT_NAME','push');cron=os.environ.get('EVENT_CRON','');requested=os.environ.get('REQUESTED_MODE','manual')
    mode=CRONS.get(cron,('manual',''))[0] if event=='schedule' else requested
    data={}
    if mode in WINDOWS:
        try:data=json.loads(Path('data',f'report_{mode}.json').read_text())
        except (OSError,ValueError):pass
    d=decide(event,cron,requested,datetime.now(KST),data)
    with open(os.environ['GITHUB_OUTPUT'],'a') as out:
        for k,v in d.items():out.write(f'{k}={str(v).lower() if isinstance(v,bool) else v}\n')
    print(json.dumps(d))
if __name__=='__main__':main()
