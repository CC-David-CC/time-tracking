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


def verify(database, start, reference, logo, *, catalog=False, retirement=False, migrations=(), billing_fixture=None):
    checks = []
    timings = {}
    if retirement:
        expected,count = ('webos_qa_retired_shifts_package01',231) if migrations else ('webos_qa_retired_time_package01',234)
        if database!=expected or billing_fixture is None:
            raise ValueError('Use the isolated Time Tracking retirement restore and billing fixture')
    elif database != 'webos_qa_time_native01' and not database.startswith('webos_qa_time_catalog'):
        raise ValueError('Use the isolated Time Tracking database')
    with psycopg.connect(dbname=database) as db:
        sql = db.execute
        sql("SET LOCAL statement_timeout='45s'")
        if retirement:
            assert sql('SELECT count(*) FROM webos_release.migration').fetchone()==(count,)
            if migrations:
                sql('SET LOCAL ROLE webos_live_migrator')
                for migration in migrations:
                    sql(migration)
                sql('RESET ROLE')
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
        def session(identity, ready=True):
            with db.transaction():
                sql('SET LOCAL ROLE webos_live_files')
                assert sql('SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user').fetchone()==(False,False)
                for name,value in zip(('subject','session','key_x','key_y','tree_epoch','admission_epoch'),identity,strict=True):
                    sql('SELECT set_config(%s,%s,true)',('webos_files.'+name,value))
                if ready and sql('SELECT webos_files.open_home()').fetchone()==('pending',):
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
        if retirement:
            sql("DELETE FROM webos_files.released_app WHERE app='time-tracking'")
        with session(outsider):
            reject('Accounts outside the preview cannot upload a timesheet','42501',lambda:save(filename,start))
        if retirement:
            sql("INSERT INTO webos_files.released_app VALUES('time-tracking')")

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
        if retirement:
            def one(query,*params):
                return sql(query,params).fetchone()[0]

            def purge():
                with db.transaction():
                    sql('SET LOCAL ROLE webos_live_renewal')
                    assert sql('SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user').fetchone()==(False,False)
                    result=one('SELECT webos_credit.purge_retired_files(%s)',manager[0])
                    sql('RESET ROLE')
                    return result

            def revisions(row):
                return [r[0] for r in sql('SELECT ordinal FROM webos_files.revision '
                    'WHERE (subject,id)=(%s,%s) ORDER BY ordinal',(manager[0],row[0]))]

            book_name='Retirement billing.invoicebook'
            book_id=uuid4()
            invoice_json=json.dumps(billing_fixture,ensure_ascii=False).encode()
            customer=billing_fixture['backup']['clients'][0]['id']
            work=reference['backup']['projects'][0]['id']

            def invoice_row(row):
                return row[0],int(row[1].split('.')[1]),row[2],row[3]

            def latest_invoice():
                if catalog:
                    return invoice_row(sql('SELECT id,revision,digest,size FROM webos_invoice.open_project(%s,NULL)',(book_id,)).fetchone())
                return sql('SELECT id,ordinal,digest,size FROM webos_files.file_info(%s)',([book_name],)).fetchone()

            def route(source,source_name,destination):
                if catalog:
                    return one('SELECT webos_invoice.route_timesheet_project(%s,%s,%s,%s,NULL,%s,%s,%s,%s)',
                               business,source[0],revision(source),work,book_id,revision(destination),customer,'USD')
                return one('SELECT webos_invoice.route_time(%s,%s,%s,%s,%s,%s,%s,%s)',
                           business,[source_name],revision(source),work,[book_name],revision(destination),customer,'USD')

            def take(project,title):
                if catalog:
                    return one("SELECT webos_teams.take_app_document('time-tracking',%s,%s,%s,%s)",business,project,title,uuid4())
                return one("SELECT webos_teams.take_document('time-tracking',%s,%s,%s,%s)",business,project,title,uuid4())

            with session(manager):
                if catalog:
                    dest=invoice_row(sql('SELECT id,revision,digest,size FROM webos_invoice.save_project(%s,%s,NULL,%s)',
                        (book_id,book_name,invoice_json)).fetchone())
                else:
                    dest=sql('SELECT * FROM webos_files.accept_transfer(%s,NULL,%s,%s,NULL)',
                             ([book_name],invoice_json,sha256(invoice_json).hexdigest())).fetchone()
                route_id=route(ending,name,dest)
                check('The normal billing consumer delivers the original approval once',one('SELECT webos_invoice.advance_time()')==0)
                invoice_original=latest_invoice()
                check('The normal billing consumer delivers the positive correction separately',one('SELECT webos_invoice.advance_time()')==0)
                invoice_adjusted=latest_invoice()
                assert invoice_original[1]==dest[1]+1 and invoice_adjusted[1]==dest[1]+2
                dormant_name='Unapproved but routed.timesheet'
                dormant=save(dormant_name,reference)
                dormant_route=route(dormant,dormant_name,invoice_adjusted)

                unshared=deepcopy(removed)
                private_logo=logo+uuid4().bytes
                private_logo_path='hourly-data/logo-1798763400001.png'
                backup(unshared)['settings']['businessLogo']=private_logo_path
                unshared['attachments']=[dict(path=private_logo_path,size=len(private_logo),type='image/png')]
                unshared['files']={private_logo_path:base64.b64encode(private_logo).decode()}
                backup(unshared)['clients'].append(dict(id='draft-client',name='Unissued work',currency='USD'))
                late=save(name,unshared,ending)
                reject('Files cannot call the private Time Tracking cleanup','42501',lambda:one(
                       'SELECT webos_time.purge_private_project(%s,%s)',manager[0],late[0]))

                after_void=deepcopy(received)
                backup(after_void)['invoices'].clear()
                for row in (month(after_void,'2026-12')[0],month(after_void)[0]):
                    for lock in ('invoicedAt','lockedRate','lockedRounding','lockedMinimum','lockedCurrency'):
                        row.pop(lock,None)
                voided=save(filename,after_void,paid)
                check('Voiding a local invoice creates a separate accepted edition',opened(filename,voided)==after_void)

                shared_name='Shared consulting.timesheet'
                initial=save(shared_name,start)
                latest_shared=save(shared_name,reference,initial)
                change=(latest_shared[0],) if catalog else ([shared_name],)
                command='share_app_document' if catalog else 'share_document'
                shared_project=one(f"SELECT webos_teams.{command}('time-tracking',%s,%s,%s,%s,'read')",
                                   business,*change,revision(latest_shared),worker[0])
            reject('Renewal cannot remove an active timesheet owner’s drafts','42501',purge)

            delivery_ids=[entry['eventId'] for outcome in (receipt,correction) for entry in outcome['entries']]
            pending_id=reversal['entries'][0]['eventId']
            charge_id=str(uuid4())
            one('SELECT webos_credit.finish_signup(%s)',manager[0])
            one("SELECT webos_ledger.reserve_charge(%s,%s,9801,'Synthetic prior charge')",charge_id,manager[0])
            one("SELECT webos_ledger.finish_charge(%s,%s,'posted')",charge_id,manager[0])
            due=one('UPDATE webos_credit.account_lifetime SET paid_through='
                    'floor(extract(epoch FROM clock_timestamp()))-60 WHERE subject=%s RETURNING paid_through',manager[0])
            with db.transaction():
                sql('SET LOCAL ROLE webos_live_renewal')
                assert one('SELECT webos_credit.process_due(%s,%s)',manager[0],due)=='retiring'
                assert one('SELECT webos_credit.process_due(%s,%s)',manager[0],due)=='skipped'
                sql('RESET ROLE')
            archives=sql("SELECT id,ordinal FROM webos_teams.retired_project_entry WHERE subject=%s AND kind='time-tracking'",
                         (manager[0],)).fetchall()
            check('Only the explicitly shared timesheet gets a team archive',archives==[latest_shared[:2]])
            swept=purge()
            assert (swept['removed'],swept['preserved'],swept['deferred'])==(3,4,0),swept
            sql('SET CONSTRAINTS ALL IMMEDIATE')
            sql('SET CONSTRAINTS ALL DEFERRED')
            check('Unapproved routing, private copies and unused days are removed with their facts',
                not revisions(dormant) and not revisions(duplicate) and not revisions(large)
                and not one('SELECT EXISTS(SELECT FROM webos_invoice.time_route WHERE route=%s)',dormant_route)
                and not one("SELECT EXISTS(SELECT FROM webos_time.record_key WHERE subject=%s AND native_key='clients:draft-client')",manager[0]))
            check('Pure draft revisions are pruned while exact approved and native issued editions stay',
                revisions(late)==[accepted[1],newer[1],ending[1]] and revisions(paid)==[billed[1],paid[1],voided[1]]
                and revisions(latest_shared)==[latest_shared[1]])
            for row in (accepted,newer,ending,billed,paid,voided,latest_shared,invoice_original,invoice_adjusted):
                binary=one('SELECT webos_files.revision_bytes(%s,%s,%s)',manager[0],*row[:2])
                assert (sha256(binary).hexdigest(),len(binary))==row[2:4],row
            checks.append('All retained time and invoice decisions reconstruct their accepted hashes and lengths')
            check('The approved hours, positive correction and negative reversal retain their exact signed facts',sql("""
                SELECT e.approved_edition,e.worked_seconds,e.amount_cents,a.approved_by
                FROM webos_time.work_event e JOIN webos_time.approval a
                    ON (a.owner_subject,a.item,a.ordinal)=(e.owner_subject,e.item,e.approved_edition)
                WHERE (e.owner_subject,e.item)=(%s,%s) ORDER BY e.approved_edition,e.work_day
                """,(manager[0],accepted[0])).fetchall()==[
                      (accepted[1],1800,5000,manager[0]),(accepted[1],2700,7500,manager[0]),
                      (newer[1],3600,10000,manager[0]),(ending[1],0,0,manager[0])])
            delivered=sql('SELECT d.event::text,d.ordinal,d.invoice_id FROM webos_invoice.time_delivery d WHERE d.route=%s',
                          (route_id,)).fetchall()
            check('Previously delivered events still have one posted invoice receipt each',
                {event for event,_,_ in delivered}==set(delivery_ids)
                and {ordinal for _,ordinal,_ in delivered}=={invoice_original[1],invoice_adjusted[1]}
                and len({bill for *_,bill in delivered})==2)
            check('The signed reversal remains in the outbox without a false delivery receipt',sql("""
                SELECT o.event_id::text,d.event FROM webos_time.billing_outbox o LEFT JOIN webos_invoice.time_delivery d
                  ON d.event=o.event_id WHERE o.event_id=%s
                """,(pending_id,)).fetchone()==(pending_id,None))
            check('Retirement removes the draft logo and preserves the original for both local payments',
                not one('SELECT EXISTS(SELECT FROM webos_files.content WHERE digest=%s)',sha256(private_logo).hexdigest())
                and one('SELECT bytes FROM webos_files.content WHERE digest=%s',sha256(logo).hexdigest())==logo)
            check('Repeated sweep leaves all recorded work and billing receipts unchanged',purge()==dict(
                removed=0,directories=0,content=0,preserved=swept['preserved'],deferred=0))
            with session(manager,ready=False):
                reject('The original manager session is denied after retirement','42501',lambda:one('SELECT webos_files.open_home()'))
            with session(worker):
                clone_name='Read only archive.timesheet'
                recovery=take(shared_project,clone_name)
                if catalog:
                    row=sql('SELECT id,revision,digest,size FROM webos_time.open_project(%s,NULL)',(recovery,)).fetchone()
                    after=invoice_row(row)
                else:
                    after=sql('SELECT id,ordinal,digest,size FROM webos_files.file_info(%s)',([clone_name],)).fetchone()
                check('A current reader can copy the exact shared timesheet after retirement',
                      after[2]==latest_shared[2] and opened(clone_name,after)==reference)
                reject('Current team membership grants no access to unrelated approved work','WF404' if catalog else 'WF409',
                       lambda:opened(filename,paid))
                check('A team reader cannot deliver pending billing for the retired manager',one('SELECT webos_invoice.advance_time()') is None)
            with session(outsider):
                reject('The unrelated account cannot recover the retired shared project','42501',
                       lambda:take(shared_project,'Unrelated recovery.timesheet'))
            sql('DELETE FROM webos_teams.member WHERE (business,subject)=(%s,%s)',(business,worker[0]))
            with session(worker):
                reject('Removing membership revokes archived access','42501',lambda:take(shared_project,'After revocation.timesheet'))
                check('The copy already taken still belongs to the worker',opened(clone_name,after)==reference)
        sql('SET CONSTRAINTS ALL IMMEDIATE')
        db.rollback()
    return dict(checks=checks,timings=timings)
