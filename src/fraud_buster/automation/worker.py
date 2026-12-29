"""Operator-owned file only. Credentials and private results stay out of Dagster."""
import json
import os
from pathlib import Path
import psycopg
from dagster import Definitions, ScheduleDefinition, job, op
from fraud_buster.automation.surveillance import poll


def tick(connection, actor, settings):
    if settings.get("mode") == "oig":
        from fraud_buster.oig.release import watch
        return watch(connection,actor,settings)
    from fraud_buster.automation.intake import consume
    if settings.get('person_authority_file'):
        from fraud_buster.cases.independent import FilePersonAuthority
        settings=settings|dict(person_authority=FilePersonAuthority(settings['person_authority_file']))
    result = poll(connection, actor, settings=settings)
    if result['status']=='complete':
        result['intake']=consume(connection,result['event_id'],actor)
        from fraud_buster.automation.preparation import dispatch
        result['prepared']=dispatch(connection,result['event_id'],actor,settings)
    if settings.get('mode')=='live':
        from fraud_buster.automation import reassessment
        # A withdrawal can arrive after closure or on a day with no new alerts.
        # observe() deduplicates source sequences and never reopens cases itself.
        for cid,editions in settings.get('editions',{}).items():
            reassessment.observe(connection,cid,actor,editions,settings=settings)
        from fraud_buster.automation.deadlines import tick as check_deadlines
        result['deadlines']=check_deadlines(connection,actor,settings=settings)
    return result


def main():
    config = json.loads(Path(os.environ['FRAUD_BUSTER_WATCH_FILE']).read_text())
    with psycopg.connect(os.environ['FRAUD_BUSTER_DATABASE_URL'],autocommit=True) as connection:
        result = tick(connection,config['actor'],config['settings'])
    print(json.dumps(result,sort_keys=True))
    if result['status'] in {'blocked','retry','exhausted','partial'}:
        raise RuntimeError('Inspect surveillance_run and resolve the reported exception')


@op
def watch_release():
    main()


@job
def watch_job():
    watch_release()


defs = Definitions(schedules=[ScheduleDefinition(job=watch_job,cron_schedule='*/15 * * * *')])

if __name__=='__main__':
    main()
