"""Run Time Tracking project and isolation checks as the non-owner Files database role."""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import base64
import json
import secrets
import time
from uuid import uuid4

import psycopg


def verify(database, start, reference, logo, *, catalog=False):
    checks = []
    timings = {}
    if database != 'webos_qa_time_native01' and not database.startswith('webos_qa_time_catalog'):
        raise ValueError('Use the isolated Time Tracking database')
    with psycopg.connect(dbname=database) as db:
        sql = db.execute
        sql("SET LOCAL statement_timeout='45s'")
        epochs = sql('SELECT t.epoch::text,a.epoch::text FROM webos_files.tree_authority t CROSS JOIN webos_files.admission_authority a').fetchone()

        def check(label, matched):
            assert matched, label
            checks.append(label)

        def account(preview):
            who, sid = 'user:'+str(uuid4()), str(uuid4())
            x, y = [secrets.token_urlsafe(32) for _ in range(2)]
            sql('INSERT INTO webos_identity.account(subject,username,password_hash,created) VALUES(%s,%s,%s,1)',
                (who,'qatime'+uuid4().hex[:12],'unusable'))
            sql('INSERT INTO webos_identity.registered_session VALUES(%s,%s,%s,0,%s,%s,%s)',
                (secrets.token_urlsafe(32),sid,who,int(time.time())+900,x,y))
            sql('INSERT INTO webos_teams.enrolled VALUES(%s)',(who,))
            if preview:
                sql("INSERT INTO webos_files.app_preview VALUES('time-tracking',%s)",(who,))
            return who,sid,x,y,*epochs

        @contextmanager
        def session(identity):
            with db.transaction():
                sql('SET LOCAL ROLE webos_live_files')
                assert sql('SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user').fetchone()==(False,False)
                for name,value in zip(('subject','session','key_x','key_y','tree_epoch','admission_epoch'),identity,strict=True):
                    sql('SELECT set_config(%s,%s,true)',('webos_files.'+name,value))
                if sql('SELECT webos_files.open_home()').fetchone()==('pending',):
                    sql("SELECT webos_files.finish_tree_home(ARRAY['Documents'])")
                yield
                sql('RESET ROLE')

        def save(name, project, prior=None):
            body = json.dumps(project,indent=2,ensure_ascii=False).encode()
            if catalog:
                item,_,accepted,digest,size=sql('SELECT * FROM webos_time.save_project(%s,%s,%s,%s)',
                    (prior[0] if prior else uuid4(),name,revision(prior) if prior else None,body)).fetchone()
                return item,int(accepted.rsplit('.',1)[1]),digest,size,True
            row = sql('SELECT * FROM webos_files.accept_transfer(%s,%s,%s,%s,%s)',([name],prior[2] if prior else None,
                body,sha256(body).hexdigest(),revision(prior) if prior else None)).fetchone()
            assert row[4] is True
            return row

        def revision(row):
            return f'{row[0]}.{row[1]}'

        def opened(name, row):
            if catalog:
                body, = sql('SELECT body FROM webos_time.open_project(%s,%s)',(row[0],revision(row))).fetchone()
            else:
                body, = sql('SELECT webos_files.open_generated(%s,%s,%s)',([name],*row[:2])).fetchone()
            assert sha256(body).hexdigest()==row[2] and len(body)==row[3]
            return json.loads(body)

        def reject(label, code, act):
            try:
                with db.transaction():
                    act()
            except psycopg.Error as exc:
                assert exc.sqlstate == code,(label,exc.sqlstate,str(exc))
            else:
                raise AssertionError(label)
            checks.append(label)

        manager, worker, outsider = [account(preview) for preview in (True,True,False)]
        filename = 'Carrier review.timesheet'

        def backup(doc):
            return doc['backup']

        def month(doc, label='2027-01'):
            return backup(doc)['entries'][label]

        rich = deepcopy(reference)
        b = backup(rich)
        logo_path = 'hourly-data/logo-1798763400000.png'
        b['settings'].update(locations=[
            dict(id='west',name='California',zone='America/Los_Angeles'),
            dict(id='london',name='London',zone='Europe/London'),
            dict(id='tokyo',name='Tokyo',zone='Asia/Tokyo'),
        ],businessLogo=logo_path)
        rich['attachments']=[dict(path=logo_path,size=len(logo),type='image/png')]
        rich['files']={logo_path:base64.b64encode(logo).decode()}
        usd=b['clients'][0]['id']
        claim=b['projects'][0]['id']
        b['projects'][0]['rate']=[{'from':None,'rate':100},{'from':'2027-01-01','rate':100}]
        for actor, currency, site, rate in [('uk','GBP','london',80),('jp','JPY','tokyo',8000)]:
            b['clients'].append(dict(id=actor,name=actor.upper(),currency=currency,slot=len(b['clients'])+1))
            b['projects'].append(dict(id=actor+'-project',clientId=actor,name=currency+' yard',locationId=site,rate=rate,billable=True))
            month(rich).append(dict(id=actor+'-entry',date='2027-01-01',projectId=actor+'-project',locationId=site,
                seconds=3600,billable=True,task='Regional service',notes='',invoicedAt=None))
        b['entries']['2027-02']=[]
        rich['timer']=dict(id='running-tokyo',startedAt=1798761600000,projectId='jp-project',locationId='tokyo',
            timeZone='Asia/Tokyo',task='Separate Tokyo timer',notes='',billable=True)
        changed=deepcopy(rich)
        month(changed)[0]['notes']='Second portion corrected against the signed timeslip.'
        issued=deepcopy(changed)
        covered=[*month(issued,'2026-12'),month(issued)[0]]
        for row in covered:
            row.update(invoicedAt=1798776000000,lockedRate=100,lockedRounding=0,lockedMinimum=0,lockedCurrency='USD')
        invoice=dict(id='INV-01',number=1,clientId=usd,issueDate='2027-01-01',dueDate='2027-01-31',currency='USD',
            entries=[dict(id=row['id'],date=row['date']) for row in covered],seconds=4500,
            lines=[dict(id='manual-1',kind='fee',label='Document review',quantity=1,unitAmount=10,taxable=False,amount=10)],
            subtotal=135,tax=0,total=135,taxRate=0,business=dict(logo=logo_path),notes='',terms='Fictional payment terms',
            payments=[dict(id='deposit-1',date='2027-01-01',amount=15,note='Partial local receipt')])
        backup(issued)['invoices']=[invoice]

        with session(manager):
            first=save(filename,start)
            check('The carrier story starter reconstructs',opened(filename,first)==start)
            if catalog:
                check('List confirms the saved timesheet ID and revision',
                    (first[0],filename,revision(first),first[2]) in [r[:4] for r in sql('SELECT * FROM webos_time.list_projects(NULL)')])
            second=save(filename,reference,first)
            check('Both corrected midnight portions regenerate in their own month',opened(filename,second)==reference)
            third=save(filename,rich,second)
            check('GBP, JPY, USD, timer, empty month, rates and original logo all regenerate',opened(filename,third)==rich)
            fourth=save(filename,changed,third)
            check('A note changes the accepted digest',opened(filename,fourth)==changed and fourth[2]!=third[2])
            reject('A stale save preserves the newer work','WF409',lambda:save(filename,rich,third))
            billed=save(filename,issued,fourth)
            check('The locked invoice, independent line, payment and original logo regenerate',opened(filename,billed)==issued)
            received=deepcopy(issued)
            backup(received)['invoices'][0]['payments'].append(dict(id='remainder-1',date='2027-01-04',amount=120,note='Final local receipt'))
            paid=save(filename,received,billed)
            check('A second local payment retains the original invoice and first payment',opened(filename,paid)==received)
            category=lambda d:backup(d)['invoices'][0]
            for label, alter in (
                ('Nonexistent civil date',lambda d:month(d)[1].update(date='2027-01-32')),
                ('A dated entry in the wrong month',lambda d:month(d)[1].update(date='2027-02-01')),
                ('Duplicate entry identifier across months',lambda d:month(d)[1].update(id=month(d,'2026-12')[0]['id'])),
                ('Missing project relationship',lambda d:month(d)[1].update(projectId='other-project')),
                ('Missing client relationship',lambda d:backup(d)['projects'][1].update(clientId='unknown')),
                ('Inconsistent running timer location',lambda d:d['timer'].update(timeZone='Europe/London')),
                ('Duplicate rate period',lambda d:backup(d)['projects'][0]['rate'].append({'from':'2027-01-01','rate':90})),
                ('Time allocation references some other month',lambda d:category(d)['entries'][0].update(date='2027-01-01')),
                ('Duplicate invoice allocation',lambda d:category(d)['entries'].append(category(d)['entries'][0])),
                ('Unrelated client invoice',lambda d:category(d).update(clientId='uk')),
                ('Forged billed hours',lambda d:category(d).update(seconds=7200)),
                ('Forged issued amount',lambda d:category(d).update(total=900)),
                ('Rewrite with consistently recomputed totals',lambda d:category(d).update(notes='Changed original issue')),
                ('Fraction of a minor unit in a stored payment',lambda d:category(d)['payments'][0].update(amount=15.001)),
                ('Unsafe minor amount',lambda d:category(d)['payments'][0].update(amount=90071992547410)),
                ('Logo metadata type differs',lambda d:d['attachments'][0].update(type='image/webp')),
                ('Missing original logo',lambda d:d['files'].clear()),
                ('Project intends to change scope',lambda d:d.update(projectId=str(uuid4()))),
                ('Wrong application type',lambda d:d.update(app='crm')),
                ('Non-integer duration',lambda d:month(d)[1].update(seconds=3600.5)),
            ):
                malformed=deepcopy(received)
                alter(malformed)
                reject(label,'22023',lambda:save(filename,malformed,paid))
            check('Rejected edits do not replace the accepted timesheet',opened(filename,paid)==received)
            reject('The Files role cannot query administrative tables','42501',lambda:sql('SELECT * FROM webos_time.field_fact LIMIT 1'))

            scale=deepcopy(rich)
            for index in range(1,251):
                month(scale).append(dict(id=f'work-{index}',date='2027-01-01',projectId=claim,
                    seconds=60*index,billable=True,task=f'Work {index}'))
            start_at=time.monotonic()
            large=save('Scale.timesheet',scale)
            timings['scaleSaveSeconds']=round(time.monotonic()-start_at,3)
            start_at=time.monotonic()
            check('250 additional entries retain their original order',opened('Scale.timesheet',large)==scale)
            timings['scaleReopenSeconds']=round(time.monotonic()-start_at,3)

        with session(worker):
            reject('Another enrolled account cannot use the manager revision ID',
                   'WF404' if catalog else 'WF409',lambda:opened(filename,paid))
            own=save(filename,reference)
            check('Copied filenames and document identifiers remain private to each account',own[0]!=first[0])
        with session(outsider):
            reject('Accounts outside the preview cannot upload a timesheet','42501',lambda:save(filename,start))

        check('The one-field edit changes one fact and no order rows',sql("""
            SELECT (SELECT count(*) FROM webos_time.field_fact WHERE subject=%s AND item=%s AND since=4),
                   (SELECT count(*) FROM webos_time.record_order WHERE subject=%s AND item=%s AND since=4)
            """,(manager[0],first[0],manager[0],first[0])).fetchone()==(1,0))
        quarters=sql("""
            SELECT e.work_day::text,s.seconds FROM webos_time.field_fact e JOIN webos_time.field_fact s USING(subject,item,native_key)
            WHERE e.subject=%s AND e.item=%s AND e.since<=2 AND (e.until IS NULL OR e.until>2)
                AND s.since<=2 AND (s.until IS NULL OR s.until>2) AND e.path=ARRAY['date']
                AND s.path=ARRAY['seconds'] ORDER BY e.work_day
            """,(manager[0],first[0])).fetchall()
        check('Independent date and duration facts reconcile 75 minutes',quarters==[('2026-12-31',1800),('2027-01-01',2700)])
        check('Manual invoice balance and both receipts use integer minor units',sql("""
            SELECT max(cents) FILTER(WHERE path=ARRAY['total']),
                   sum(cents) FILTER(WHERE path=ARRAY['amount'] AND starts_with(native_key,'payments:'))
            FROM webos_time.field_fact WHERE subject=%s AND item=%s AND until IS NULL
            """,(manager[0],first[0])).fetchone()==(13500,13500))
        check('The same original logo fans out through several references and keeps its bytes',sql("""
            SELECT bytes FROM webos_files.content WHERE digest=%s
            """,(sha256(logo).hexdigest(),)).fetchone()==(logo,))
        check('Generated timesheets keep no serialized administrative copies',sql("""
            SELECT count(*) FROM webos_files.revision r JOIN webos_files.content c USING(digest)
            WHERE r.codec='time-tracking/1-json-1'
            """).fetchone()==(0,))
        for edition,book in [(first,start),(second,reference),(billed,issued)]:
            body,=sql('SELECT webos_files.revision_bytes(%s,%s,%s)',(manager[0],*edition[:2])).fetchone()
            check(f'Historical edition {edition[1]} reconstructs its exact accepted digest',
                json.loads(body)==book and sha256(body).hexdigest()==edition[2])

        business=str(uuid4())
        name='Approval.timesheet'
        draft_name='Independent draft.timesheet'
        def review(team,path,row,confirm):
            if catalog:
                return sql('SELECT webos_time.review_catalog_work(%s,%s,%s,%s)',
                           (team,row[0],revision(row),confirm)).fetchone()[0]
            return sql('SELECT webos_time.review_work(%s,%s,%s,%s)',(team,[path],revision(row),confirm)).fetchone()[0]

        with session(manager):
            sql('SELECT webos_teams.create_business(%s,%s)',(business,'Synthetic carrier review'))
            sql('SELECT webos_teams.set_worker(%s,%s,true)',(business,worker[0]))
            accepted=save(name,reference)
            preview=review(business,name,accepted,False)
            check('Approval preview identifies the accepted 75 minutes and USD 125',
                [(x['workDay'],x['workedSeconds'],x['amountCents'],x['currency']) for x in preview['entries']]
                ==[('2026-12-31',1800,'5000','USD'),('2027-01-01',2700,'7500','USD')])
            check('Reading an approval preview creates no receipt', 'approvedAt' not in preview)
            receipt=review(business,name,accepted,True)
            check('Manager signs the exact accepted File revision and emits two events',
                receipt['approvedBy']==manager[0] and receipt['revision']==revision(accepted)
                and len({x['eventId'] for x in receipt['entries']})==2)
            check('An approval retry returns the identical receipt',review(business,name,accepted,True)==receipt)
            duplicate=save('Duplicate.timesheet',reference)
            reject('A Save As copy cannot create a new approval origin in this business','WF409',
                lambda:review(business,'Duplicate.timesheet',duplicate,True))
            corrected=deepcopy(reference)
            row=month(corrected)[0]
            row.update(seconds=3600,endedAt=row['startedAt']+3600000)
            newer=save(name,corrected,accepted)
            reject('A manager cannot approve against a stale source revision','WF409',
                lambda:review(business,name,accepted,True))
            correction=review(business,name,newer,True)
            check('A correction emits just the USD 25 arithmetic difference',
                [(x['amountCents'],x['deltaCents']) for x in correction['entries']]==[('10000','2500')])
            unchanged=deepcopy(corrected)
            month(unchanged)[0]['notes']='No financial terms changed.'
            noted=save(name,unchanged,newer)
            check('A note-only change publishes no billing event',review(business,name,noted,True)['entries']==[])
            removed=deepcopy(unchanged)
            month(removed).clear()
            ending=save(name,removed,noted)
            reversal=review(business,name,ending,True)
            check('Removing previously approved work keeps its history and posts a compensating event',
                [(x['amountCents'],x['deltaCents']) for x in reversal['entries']]==[('0','-10000')])
        with session(worker):
            entry=save(draft_name,reference)
            reject('An enrolled worker cannot approve a working file for the manager business','42501',
                lambda:review(business,draft_name,entry,True))
        check('Four approval events point to four distinct pending outbox rows',sql("""
            SELECT count(*),count(DISTINCT o.event_id) FROM webos_time.work_event e
            JOIN webos_time.billing_outbox o USING(event_id) WHERE e.owner_subject=%s AND e.item=%s
            """,(manager[0],accepted[0])).fetchone()==(4,4))
        sql('SET CONSTRAINTS ALL IMMEDIATE')
        db.rollback()
    return dict(checks=checks,timings=timings)
