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
WINDOWS={'morning':(time(5,17),time(15,17)), 'evening':(time(15,17),time.max)}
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

def reconcile_schedule(event,cron,requested,now,reports):
    """A delayed known cron is a wake-up signal, not proof of its original slot.
    Collect only the current eligible slot with missing same-day data.
    Never overwrite a valid slot or label a historical snapshot as current.
    """
    local=now.astimezone(KST)
    original=CRONS.get(cron,('manual','unknown_schedule'))[0] if event=='schedule' else requested
    active=next((mode for mode,(start,end) in WINDOWS.items() if start<=local.time()<end),None)
    # A deployment is another opportunity to actually collect a missing slot.
    # This is a fresh collection, not promotion of an old manual snapshot.
    # Keep explicit manual dispatch and normal pushes with a saved slot manual.
    if event=='push' and active:
        primary=next(key for key,value in CRONS.items() if value==(active,'primary'))
        recovery=decide('schedule',primary,'manual',now,reports.get(active,{}))
        if recovery['run']:
            return recovery|{'trigger':'deployment_recovery','original_slot':'manual'}
    if event!='schedule' or cron not in CRONS:
        return decide(event,cron,requested,now,reports.get(original,{}))
    if active is None:
        return decide(event,cron,requested,now,reports.get(original,{}))
    if active==original:
        return decide(event,cron,requested,now,reports.get(active,{}))
    recovery_cron=next(key for key,value in CRONS.items() if value==(active,'primary'))
    decision=decide(event,recovery_cron,requested,now,reports.get(active,{}))
    return decision|{'trigger':'cross_slot_recovery','original_slot':original,
                     'original_cron':cron}

def main():
    event=os.environ.get('EVENT_NAME','push');cron=os.environ.get('EVENT_CRON','');requested=os.environ.get('REQUESTED_MODE','manual')
    reports={}
    for mode in WINDOWS:
        try:reports[mode]=json.loads(Path('data',f'report_{mode}.json').read_text())
        except (OSError,ValueError):reports[mode]={}
    d=reconcile_schedule(event,cron,requested,datetime.now(KST),reports)
    with open(os.environ['GITHUB_OUTPUT'],'a') as out:
        for k,v in d.items():out.write(f'{k}={str(v).lower() if isinstance(v,bool) else v}\n')
    print(json.dumps(d))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as out:
            out.write(f"### Slot gate: {d['mode']} / {d['slot_date']}\n\n")
            out.write(f"- Decision: {d['reason']}\n- Trigger: {d['trigger']}\n- Collection requested: {d['run']}\n")
            if not d['run']:out.write("- No new snapshot produced by this invocation.\n")
if __name__=='__main__':main()
