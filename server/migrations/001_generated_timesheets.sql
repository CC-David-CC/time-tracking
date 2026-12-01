BEGIN;
CREATE SCHEMA webos_time;

CREATE TABLE webos_time.sheet_edition (
    subject text, item uuid, since bigint, until bigint, document_key text,
    PRIMARY KEY(subject,item,since),
    FOREIGN KEY(subject,item,since) REFERENCES webos_files.revision(subject,id,ordinal) DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY(subject,item,until) REFERENCES webos_files.revision(subject,id,ordinal) DEFERRABLE INITIALLY DEFERRED,
    CHECK(until>since),
    CHECK(document_key ~ '^[A-Za-z0-9_-]{1,128}$')
);
CREATE UNIQUE INDEX time_current_sheet ON webos_time.sheet_edition(subject,item) WHERE until IS NULL;

CREATE TABLE webos_time.record_key (
    subject text, item uuid, native_key text CHECK(octet_length(native_key)<=280),
    PRIMARY KEY(subject,item,native_key),
    FOREIGN KEY(subject,item) REFERENCES webos_files.item
);
CREATE TABLE webos_time.record_order (
    subject text, item uuid, native_key text, since bigint, until bigint, slot integer NOT NULL CHECK(slot>=0),
    PRIMARY KEY(subject,item,native_key,since),
    FOREIGN KEY(subject,item,native_key) REFERENCES webos_time.record_key,
    FOREIGN KEY(subject,item,since) REFERENCES webos_files.revision(subject,id,ordinal) DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY(subject,item,until) REFERENCES webos_files.revision(subject,id,ordinal) DEFERRABLE INITIALLY DEFERRED,
    CHECK(until>since)
);
CREATE UNIQUE INDEX time_current_order ON webos_time.record_order(subject,item,native_key) WHERE until IS NULL;

CREATE TABLE webos_time.field_fact (
    subject text, item uuid, native_key text, path text[] CHECK(cardinality(path)<=24 AND octet_length(path::text)<=1050),
    since bigint, until bigint, kind text NOT NULL
        CHECK(kind IN ('object','array','scalar','link','money','day','duration','rate')),
    value jsonb, cents bigint, work_day date, seconds bigint, rate numeric,
    PRIMARY KEY(subject,item,native_key,path,since),
    FOREIGN KEY(subject,item,native_key) REFERENCES webos_time.record_key,
    FOREIGN KEY(subject,item,since) REFERENCES webos_files.revision(subject,id,ordinal) DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY(subject,item,until) REFERENCES webos_files.revision(subject,id,ordinal) DEFERRABLE INITIALLY DEFERRED,
    CHECK(until>since),
    CHECK(CASE WHEN kind='scalar' THEN value IS NOT NULL AND jsonb_typeof(value) IN ('null','number','boolean','string')
        ELSE value IS NULL END),
    CHECK((kind='money')=(cents IS NOT NULL) AND cents BETWEEN -9007199254740991 AND 9007199254740991),
    CHECK((kind='day')=(work_day IS NOT NULL)),
    CHECK((kind='duration')=(seconds IS NOT NULL) AND seconds BETWEEN 0 AND 9007199254740991),
    CHECK((kind='rate')=(rate IS NOT NULL) AND rate BETWEEN 0 AND 90071992547409.91)
);
CREATE UNIQUE INDEX time_current_fact ON webos_time.field_fact(subject,item,native_key,path) WHERE until IS NULL;

CREATE TABLE webos_time.record_link (
    subject text, item uuid, native_key text, path text[], since bigint, until bigint,
    target text NOT NULL,
    PRIMARY KEY(subject,item,native_key,path,since),
    FOREIGN KEY(subject,item,native_key) REFERENCES webos_time.record_key,
    FOREIGN KEY(subject,item,target) REFERENCES webos_time.record_key,
    FOREIGN KEY(subject,item,since) REFERENCES webos_files.revision(subject,id,ordinal) DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY(subject,item,until) REFERENCES webos_files.revision(subject,id,ordinal) DEFERRABLE INITIALLY DEFERRED,
    CHECK(until>since)
);
CREATE UNIQUE INDEX time_current_link ON webos_time.record_link(subject,item,native_key,path) WHERE until IS NULL;

CREATE TABLE webos_time.logo_path (
    subject text, item uuid, path text CHECK(path ~ '^hourly-data/logo-[0-9]+[.](png|jpg|webp)$'),
    since bigint, until bigint, digest text NOT NULL REFERENCES webos_files.content,
    PRIMARY KEY(subject,item,path,since),
    FOREIGN KEY(subject,item) REFERENCES webos_files.item,
    FOREIGN KEY(subject,item,since) REFERENCES webos_files.revision(subject,id,ordinal) DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY(subject,item,until) REFERENCES webos_files.revision(subject,id,ordinal) DEFERRABLE INITIALLY DEFERRED,
    CHECK(until>since)
);
CREATE UNIQUE INDEX time_current_logo ON webos_time.logo_path(subject,item,path) WHERE until IS NULL;

ALTER TABLE webos_time.sheet_edition ENABLE ROW LEVEL SECURITY;
ALTER TABLE webos_time.record_key ENABLE ROW LEVEL SECURITY;
ALTER TABLE webos_time.record_order ENABLE ROW LEVEL SECURITY;
ALTER TABLE webos_time.field_fact ENABLE ROW LEVEL SECURITY;
ALTER TABLE webos_time.record_link ENABLE ROW LEVEL SECURITY;
ALTER TABLE webos_time.logo_path ENABLE ROW LEVEL SECURITY;

CREATE FUNCTION webos_time.civil_day(raw text) RETURNS date
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE outcome date;
BEGIN
    IF raw IS NULL OR raw !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN RAISE EXCEPTION 'Invalid timesheet calendar day'; END IF;
    outcome:=raw::date;
    IF to_char(outcome,'YYYY-MM-DD')<>raw THEN RAISE EXCEPTION 'Invalid timesheet calendar day'; END IF;
    RETURN outcome;
END;
$$;

CREATE FUNCTION webos_time.input_records(doc jsonb) RETURNS TABLE(native_key text,slot integer,body jsonb)
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
    SELECT '@backup',0,(doc->'backup')-ARRAY['app','version','settings','clients','projects','entries','invoices']
    UNION ALL SELECT '@settings',0,
        CASE WHEN (doc#>'{backup,settings}') ? 'locations'
            THEN (doc#>'{backup,settings}')||'{"locations":[]}' ELSE doc#>'{backup,settings}' END
    UNION ALL SELECT '@timer',0,doc->'timer'
    UNION ALL
    SELECT 'months:'||key,0,'{}' FROM jsonb_each(doc#>'{backup,entries}')
    UNION ALL
    SELECT 'entries:'||(rec->>'id'),n::integer,rec-'id'
        FROM jsonb_each(doc#>'{backup,entries}') m
        CROSS JOIN LATERAL jsonb_array_elements(m.value) WITH ORDINALITY r(rec,n)
    UNION ALL
    SELECT c.name||':'||(rec->>'id'),n::integer,
        CASE WHEN c.name='invoices' THEN rec-ARRAY['id','entries','lines','payments']
            ||CASE WHEN rec ? 'lines' THEN '{"lines":[]}'::jsonb ELSE '{}'::jsonb END
            ||CASE WHEN rec ? 'payments' THEN '{"payments":[]}'::jsonb ELSE '{}'::jsonb END
        ELSE rec-'id' END
    FROM (VALUES('clients'),('projects'),('invoices')) c(name)
    CROSS JOIN LATERAL jsonb_array_elements(doc#>ARRAY['backup',c.name]) WITH ORDINALITY r(rec,n)
    UNION ALL
    SELECT 'locations:'||(rec->>'id'),n::integer,rec-'id'
        FROM jsonb_array_elements(doc#>'{backup,settings,locations}') WITH ORDINALITY r(rec,n)
    UNION ALL
    SELECT c.name||':'||(invoice->>'id')||':'||(rec->>'id'),n::integer,
        CASE WHEN c.name='allocations' THEN '{}' ELSE rec-'id' END
    FROM jsonb_array_elements(doc#>'{backup,invoices}') invoice
    CROSS JOIN (VALUES('entries','allocations'),('lines','lines'),('payments','payments')) c(wire,name)
    CROSS JOIN LATERAL jsonb_array_elements(invoice->c.wire) WITH ORDINALITY source(rec,n)
    UNION ALL
    SELECT 'logos:'||(a->>'path'),n::integer,a-'path'
        FROM jsonb_array_elements(doc->'attachments') WITH ORDINALITY attachments(a,n)
$$;

CREATE FUNCTION webos_time.input_links(doc jsonb) RETURNS TABLE(native_key text,path text[],target text)
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
    WITH records AS MATERIALIZED(SELECT * FROM webos_time.input_records(doc))
    SELECT r.native_key,ARRAY[x.field],x.target||':'||(r.body->>x.field)
    FROM records r JOIN (
        VALUES('projects','clientId','clients'),('invoices','clientId','clients'),
          ('entries','projectId','projects'),('@timer','projectId','projects'),
          ('projects','locationId','locations'),('entries','locationId','locations'),('@timer','locationId','locations')
    ) x(kind,field,target) ON x.kind=split_part(r.native_key,':',1)
    WHERE r.body->>x.field IS NOT NULL
    UNION ALL SELECT r.native_key,ARRAY[]::text[],'entries:'||split_part(r.native_key,':',3)
    FROM records r WHERE starts_with(r.native_key,'allocations:')
$$;

CREATE FUNCTION webos_time.flatten(datum jsonb)
RETURNS TABLE(path text[],kind text,value jsonb) LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
    WITH RECURSIVE tree(path,data) AS (
        SELECT ARRAY[]::text[],datum
        UNION ALL
        SELECT t.path||c.key,c.value FROM tree t
        CROSS JOIN LATERAL (
            SELECT * FROM jsonb_each(CASE WHEN jsonb_typeof(t.data)='object' THEN t.data ELSE '{}' END)
            UNION ALL SELECT (n-1)::text,v FROM jsonb_array_elements(
                CASE WHEN jsonb_typeof(t.data)='array' THEN t.data ELSE '[]' END) WITH ORDINALITY e(v,n)
        ) c
    )
    SELECT t.path,CASE WHEN jsonb_typeof(t.data) IN ('array','object') THEN jsonb_typeof(t.data) ELSE 'scalar' END,
        CASE WHEN jsonb_typeof(t.data) NOT IN ('array','object') THEN t.data END
    FROM tree t
$$;

CREATE FUNCTION webos_time.rebuild(nodes jsonb,max_depth integer) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE depth integer; layer jsonb:='{}';
BEGIN
    FOR depth IN REVERSE max_depth..0 LOOP
        WITH entries AS MATERIALIZED (SELECT * FROM jsonb_to_recordset(nodes) f(path text[],kind text,value jsonb)),
        child AS (
            SELECT f.path[1:depth] AS parent, f.path[depth+1] AS name, layer->f.path::text AS datum
            FROM entries f WHERE cardinality(f.path)=depth+1
        ), grouped AS (
            SELECT child.parent,
                jsonb_object_agg(child.name,child.datum) AS object_members,
                jsonb_agg(child.datum ORDER BY length(child.name),child.name COLLATE "C") AS array_members
            FROM child GROUP BY child.parent
        )
        SELECT coalesce(jsonb_object_agg(f.path::text,
            CASE f.kind
                WHEN 'scalar' THEN f.value
                WHEN 'object' THEN coalesce(g.object_members,'{}')
                WHEN 'array' THEN coalesce(g.array_members,'[]')
            END),'{}') INTO layer FROM entries f LEFT JOIN grouped g ON f.path=g.parent
        WHERE cardinality(f.path)=depth;
    END LOOP;
    RETURN layer->'{}';
END;
$$;


CREATE FUNCTION webos_time.rate_at(value jsonb,day date) RETURNS numeric
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
    SELECT CASE jsonb_typeof(value)
      WHEN 'number' THEN (value#>>'{}')::numeric
      WHEN 'array' THEN (SELECT (r->>'rate')::numeric FROM jsonb_array_elements(value) r
          WHERE r->>'from' IS NULL OR webos_time.civil_day(r->>'from')<=day
          ORDER BY (r->>'from') COLLATE "C" DESC NULLS LAST LIMIT 1)
    END
$$;

CREATE FUNCTION webos_time.money_round(value numeric) RETURNS numeric
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
    SELECT floor(value*100+0.5)/100
$$;

CREATE FUNCTION webos_time.terms(entry jsonb,project jsonb,client jsonb,settings jsonb,
    frozen boolean DEFAULT false)
RETURNS TABLE(currency text,rate numeric,billable_seconds bigint,amount numeric)
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
    WITH selected AS (
        SELECT coalesce(CASE WHEN frozen THEN entry->>'lockedCurrency' END,client->>'currency',settings->>'currency','USD') AS currency,
            coalesce(CASE WHEN frozen THEN (entry->>'lockedRate')::numeric END,(entry->>'rate')::numeric,
                webos_time.rate_at(project->'rate',webos_time.civil_day(entry->>'date')),
                webos_time.rate_at(client->'rate',webos_time.civil_day(entry->>'date')),
                webos_time.rate_at(settings->'defaultRate',webos_time.civil_day(entry->>'date')),0) AS price,
            coalesce(CASE WHEN frozen THEN (entry->>'lockedRounding')::numeric END,(client->>'rounding')::numeric,
                (settings->>'rounding')::numeric,0)*60 AS increment,
            (CASE WHEN frozen THEN coalesce((entry->>'lockedMinimum')::numeric,0)
                ELSE coalesce((client->>'minimumMinutes')::numeric,0) END)*60 AS minimum,
            coalesce((entry->>'timerOffsetSeconds')::numeric,0) AS carry,(entry->>'seconds')::numeric AS worked
    ), calculated AS (
        SELECT s.currency,s.price,CASE WHEN s.worked=0 OR entry->'billable'<>'true' THEN 0 ELSE
            greatest(CASE WHEN s.increment>0 THEN ceil((s.carry+s.worked)/s.increment)*s.increment ELSE s.carry+s.worked END,s.minimum)
            -CASE WHEN s.carry>0 THEN greatest(CASE WHEN s.increment>0 THEN ceil(s.carry/s.increment)*s.increment ELSE s.carry END,s.minimum)
                ELSE 0 END END AS charged
        FROM selected s
    )
    SELECT c.currency,c.price,c.charged::bigint,webos_time.money_round(round(c.charged/3600,4)*c.price) FROM calculated c
$$;

CREATE FUNCTION webos_time.check_book(doc jsonb) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE b jsonb:=doc->'backup'; settings jsonb:=b->'settings'; members jsonb; clients jsonb; projects jsonb;
    entries jsonb; invoice jsonb; part jsonb; entry jsonb; seen jsonb:='{}'; item record; kind text;
    time_amount numeric; tax_amount numeric; subtotal numeric; taxable numeric; manual numeric; charged bigint; terms record;
BEGIN
    IF jsonb_typeof(doc) IS DISTINCT FROM 'object' OR doc->>'app' IS DISTINCT FROM 'time-tracking'
        OR doc->'version' IS DISTINCT FROM '1'::jsonb OR doc-ARRAY['app','version','projectId','backup','timer','attachments','files']<>'{}'
        OR NOT (doc ? 'timer') OR jsonb_typeof(doc->'attachments') IS DISTINCT FROM 'array'
        OR jsonb_typeof(doc->'files') IS DISTINCT FROM 'object'
        OR b->>'app' IS DISTINCT FROM 'hourly' OR b->'version' IS DISTINCT FROM '1'::jsonb
        OR b-ARRAY['app','version','exportedAt','settings','clients','projects','entries','invoices']<>'{}'
        OR jsonb_typeof(settings) IS DISTINCT FROM 'object'
        OR jsonb_typeof(settings->'currency') IS DISTINCT FROM 'string' OR settings->>'currency' !~ '^[A-Z]{3}$'
        OR jsonb_typeof(b->'entries') IS DISTINCT FROM 'object'
        OR (settings ? 'locations' AND jsonb_typeof(settings->'locations') IS DISTINCT FROM 'array') THEN
        RAISE EXCEPTION 'Invalid timesheet envelope';
    END IF;
    IF NOT (doc->'timer'='null' OR (jsonb_typeof(doc->'timer')='object'
        AND jsonb_typeof(doc#>'{timer,startedAt}')='number' AND (doc#>>'{timer,startedAt}')::numeric>0
        AND jsonb_typeof(doc#>'{timer,task}')='string' AND jsonb_typeof(doc#>'{timer,notes}')='string'
        AND jsonb_typeof(doc#>'{timer,billable}')='boolean' AND jsonb_typeof(doc#>'{timer,projectId}')='string')) THEN
        RAISE EXCEPTION 'Invalid running timer';
    END IF;
    FOREACH kind IN ARRAY ARRAY['clients','projects','invoices'] LOOP
        IF jsonb_typeof(b->kind) IS DISTINCT FROM 'array' THEN RAISE EXCEPTION 'Invalid timesheet collection'; END IF;
    END LOOP;
    IF EXISTS(SELECT FROM jsonb_each(b->'entries') m WHERE m.key !~ '^[0-9]{4}-(0[1-9]|1[0-2])$'
        OR jsonb_typeof(m.value) IS DISTINCT FROM 'array') THEN RAISE EXCEPTION 'Invalid timesheet month'; END IF;

    IF EXISTS(SELECT FROM webos_time.input_records(doc) r WHERE r.native_key IS NULL
            OR r.native_key !~ '^(@(backup|settings|timer)|months:[0-9]{4}-[0-9]{2}|(entries|clients|projects|invoices|locations):[A-Za-z0-9_-]{1,128}|(allocations|lines|payments):[A-Za-z0-9_-]{1,128}:[A-Za-z0-9_-]{1,128}|logos:hourly-data/logo-[0-9]+[.](png|jpg|webp))$'
            OR (r.native_key<>'@timer' AND jsonb_typeof(r.body) IS DISTINCT FROM 'object'))
        OR EXISTS(SELECT FROM webos_time.input_records(doc) r GROUP BY r.native_key HAVING count(*)>1) THEN
        RAISE EXCEPTION 'Invalid or duplicate timesheet record identifier';
    END IF;
    SELECT jsonb_object_agg(r.native_key,r.body) INTO members FROM webos_time.input_records(doc) r;
    IF EXISTS(SELECT FROM webos_time.input_links(doc) l WHERE NOT (members ? l.target)
        OR (cardinality(l.path)>0 AND jsonb_typeof((members->l.native_key)#>l.path) IS DISTINCT FROM 'string')) THEN
        RAISE EXCEPTION 'Timesheet links must resolve in their accepted project';
    END IF;
    IF EXISTS(SELECT FROM jsonb_array_elements(settings->'locations') l WHERE
            jsonb_typeof(l->'name') IS DISTINCT FROM 'string' OR length(btrim(l->>'name')) NOT BETWEEN 1 AND 80
            OR btrim(l->>'name')<>l->>'name' OR jsonb_typeof(l->'zone') IS DISTINCT FROM 'string'
            OR NOT EXISTS(SELECT FROM pg_timezone_names z WHERE z.name=l->>'zone'))
        OR EXISTS(SELECT FROM jsonb_array_elements(settings->'locations') l GROUP BY lower(l->>'name') HAVING count(*)>1)
        OR EXISTS(SELECT FROM jsonb_each(members) r WHERE (starts_with(r.key,'projects:') OR starts_with(r.key,'entries:') OR r.key='@timer')
            AND r.value->>'timeZone' IS NOT NULL AND r.value->>'timeZone' IS DISTINCT FROM members#>>ARRAY['locations:'||(r.value->>'locationId'),'zone']) THEN
        RAISE EXCEPTION 'Unknown work location or inconsistent time zone';
    END IF;
    FOR item IN SELECT m.key AS month,e AS entry FROM jsonb_each(b->'entries') m CROSS JOIN LATERAL jsonb_array_elements(m.value) e LOOP
        entry:=item.entry;
        PERFORM webos_time.civil_day(entry->>'date');
        IF jsonb_typeof(entry->'id') IS DISTINCT FROM 'string' OR jsonb_typeof(entry->'projectId') IS DISTINCT FROM 'string'
            OR NOT starts_with(entry->>'date',item.month||'-') OR jsonb_typeof(entry->'seconds') IS DISTINCT FROM 'number'
            OR jsonb_typeof(entry->'billable') IS DISTINCT FROM 'boolean'
            OR EXISTS(SELECT FROM unnest(ARRAY['startedAt','endedAt','invoicedAt']) field
                WHERE entry->field IS NOT NULL AND entry->field<>'null' AND
                    (jsonb_typeof(entry->field) IS DISTINCT FROM 'number' OR (entry->>field)::numeric NOT BETWEEN 0 AND 9007199254740991))
            OR ((entry->>'startedAt')::numeric>(entry->>'endedAt')::numeric) THEN
            RAISE EXCEPTION 'Invalid dated time entry';
        END IF;
    END LOOP;
    IF EXISTS(SELECT FROM jsonb_array_elements(b->'projects') p WHERE jsonb_typeof(p->'clientId') IS DISTINCT FROM 'string')
        OR EXISTS(SELECT FROM jsonb_array_elements(b->'invoices') i GROUP BY i->>'number' HAVING count(*)>1) THEN
        RAISE EXCEPTION 'Invalid project client or repeated invoice number';
    END IF;
    SELECT coalesce(jsonb_object_agg(key,value),'{}') INTO entries FROM jsonb_each(members) WHERE starts_with(key,'entries:');
    SELECT coalesce(jsonb_object_agg(key,value),'{}') INTO projects FROM jsonb_each(members) WHERE starts_with(key,'projects:');
    SELECT coalesce(jsonb_object_agg(key,value),'{}') INTO clients FROM jsonb_each(members) WHERE starts_with(key,'clients:');
    FOR invoice IN SELECT * FROM jsonb_array_elements(b->'invoices') LOOP
        IF jsonb_typeof(invoice->'clientId') IS DISTINCT FROM 'string' OR jsonb_typeof(invoice->'entries') IS DISTINCT FROM 'array'
            OR jsonb_typeof(invoice->'number') IS DISTINCT FROM 'number' OR invoice->>'number' !~ '^[1-9][0-9]*$'
            OR (invoice->>'number')::numeric>9007199254740991
            OR jsonb_typeof(invoice->'currency') IS DISTINCT FROM 'string' OR invoice->>'currency' !~ '^[A-Z]{3}$'
            OR (invoice ? 'lines' AND jsonb_typeof(invoice->'lines') IS DISTINCT FROM 'array')
            OR (invoice ? 'payments' AND jsonb_typeof(invoice->'payments') IS DISTINCT FROM 'array') THEN
            RAISE EXCEPTION 'Invalid timesheet invoice';
        END IF;
        PERFORM webos_time.civil_day(invoice->>'issueDate');
        IF invoice->>'dueDate' IS NOT NULL THEN PERFORM webos_time.civil_day(invoice->>'dueDate'); END IF;
        time_amount:=0; charged:=0; manual:=0; taxable:=0;
        FOR part IN SELECT * FROM jsonb_array_elements(invoice->'entries') LOOP
            entry:=entries->('entries:'||(part->>'id'));
            IF jsonb_typeof(part->'id') IS DISTINCT FROM 'string' OR part-ARRAY['id','date']<>'{}'
                OR entry IS NULL OR entry->>'invoicedAt' IS NULL OR entry->'billable' IS DISTINCT FROM 'true'::jsonb
                OR entry->>'date' IS DISTINCT FROM part->>'date' OR seen ? (part->>'id')
                OR projects#>>ARRAY['projects:'||(entry->>'projectId'),'clientId'] IS DISTINCT FROM invoice->>'clientId' THEN
                RAISE EXCEPTION 'Invoice allocation must identify locked work for the same client';
            END IF;
            seen:=jsonb_set(seen,ARRAY[part->>'id'],'true');
            SELECT * INTO terms FROM webos_time.terms(entry,projects->('projects:'||(entry->>'projectId')),
                clients->('clients:'||(invoice->>'clientId')),settings,true);
            IF terms.currency IS DISTINCT FROM invoice->>'currency' THEN RAISE EXCEPTION 'Mixed invoice currencies'; END IF;
            time_amount:=time_amount+terms.amount; charged:=charged+terms.billable_seconds;
        END LOOP;
        FOR part IN SELECT * FROM jsonb_array_elements(invoice->'lines') LOOP
            IF jsonb_typeof(part->'amount') IS DISTINCT FROM 'number' OR jsonb_typeof(part->'taxable') IS DISTINCT FROM 'boolean'
                OR jsonb_typeof(part->'quantity') IS DISTINCT FROM 'number' OR (part->>'quantity')::numeric<=0
                OR jsonb_typeof(part->'unitAmount') IS DISTINCT FROM 'number'
                OR (part->>'amount')::numeric<>webos_time.money_round((part->>'quantity')::numeric*(part->>'unitAmount')::numeric) THEN
                RAISE EXCEPTION 'Manual timesheet invoice line amount differs from quantity and price';
            END IF;
            manual:=manual+(part->>'amount')::numeric;
            IF part->'taxable'='true' THEN taxable:=taxable+(part->>'amount')::numeric; END IF;
        END LOOP;
        taxable:=greatest(0,taxable+time_amount);
        subtotal:=time_amount+manual;
        tax_amount:=webos_time.money_round(taxable*coalesce((invoice->>'taxRate')::numeric,0)/100);
        IF (invoice->>'seconds')::numeric IS DISTINCT FROM charged::numeric
            OR (invoice->>'subtotal')::numeric IS DISTINCT FROM subtotal
            OR (invoice->>'tax')::numeric IS DISTINCT FROM tax_amount
            OR (invoice->>'total')::numeric IS DISTINCT FROM subtotal+tax_amount OR subtotal+tax_amount<0 THEN
            RAISE EXCEPTION 'Timesheet invoice totals do not reconcile';
        END IF;
        FOR part IN SELECT * FROM jsonb_array_elements(invoice->'payments') LOOP
            PERFORM webos_time.civil_day(part->>'date');
            IF jsonb_typeof(part->'amount') IS DISTINCT FROM 'number' OR (part->>'amount')::numeric<=0 THEN
                RAISE EXCEPTION 'Invalid timesheet payment amount';
            END IF;
        END LOOP;
    END LOOP;

    FOR item IN SELECT key,value FROM jsonb_each(members) WHERE key='@settings' OR starts_with(key,'clients:') OR starts_with(key,'projects:') LOOP
        part:=CASE WHEN item.key='@settings' THEN item.value->'defaultRate' ELSE item.value->'rate' END;
        IF (part IS NOT NULL AND jsonb_typeof(part) NOT IN ('null','number','array'))
            OR (jsonb_typeof(part)='array' AND EXISTS(SELECT FROM jsonb_array_elements(part) p
                WHERE jsonb_typeof(p) IS DISTINCT FROM 'object' OR p-ARRAY['from','rate']<>'{}'
                    OR NOT (p ? 'from' AND p ? 'rate') OR jsonb_typeof(p->'from') NOT IN ('string','null')
                    OR jsonb_typeof(p->'rate') NOT IN ('number','null')))
            OR (jsonb_typeof(part)='array' AND EXISTS(SELECT FROM jsonb_array_elements(part) p GROUP BY p->>'from' HAVING count(*)>1)) THEN
            RAISE EXCEPTION 'Invalid or duplicate effective rate period';
        END IF;
    END LOOP;
END;
$$;

CREATE FUNCTION webos_time.fact_kind(key text,path text[],kind text,value jsonb) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
    SELECT CASE
        WHEN value='null' THEN kind
        WHEN cardinality(path)=1 AND path[1] IN ('amount','unitAmount','subtotal','tax','total')
            AND split_part(key,':',1) IN ('invoices','lines','payments') THEN 'money'
        WHEN (cardinality(path)=1 AND path[1] IN ('date','issueDate','dueDate','periodFrom','periodTo')
            AND split_part(key,':',1) IN ('entries','invoices','payments'))
            OR (cardinality(path)=3 AND path[1] IN ('rate','defaultRate') AND path[3]='from') THEN 'day'
        WHEN cardinality(path)=1 AND path[1] IN ('seconds','timerOffsetSeconds')
            AND split_part(key,':',1) IN ('entries','invoices') THEN 'duration'
        WHEN (cardinality(path)=1 AND path[1] IN ('rate','defaultRate','lockedRate') AND kind<>'array')
            OR (cardinality(path)=3 AND path[1] IN ('rate','defaultRate') AND path[3]='rate') THEN 'rate'
        ELSE kind END
$$;

CREATE FUNCTION webos_time.apply_records(who text,file_id uuid,edition bigint,doc jsonb)
RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE records jsonb; links jsonb; fields jsonb;
BEGIN
    SELECT jsonb_agg(to_jsonb(r)) INTO records FROM webos_time.input_records(doc) r;
    SELECT coalesce(jsonb_agg(to_jsonb(l)),'[]') INTO links FROM webos_time.input_links(doc) l;
    INSERT INTO webos_time.record_key
    SELECT who,file_id,r.native_key FROM jsonb_to_recordset(records) r(native_key text) ON CONFLICT DO NOTHING;
    UPDATE webos_time.record_order p SET until=edition
    WHERE (p.subject,p.item)=(who,file_id) AND p.until IS NULL AND NOT EXISTS(
        SELECT FROM jsonb_to_recordset(records) r(native_key text,slot integer) WHERE (r.native_key,r.slot)=(p.native_key,p.slot));
    INSERT INTO webos_time.record_order(subject,item,native_key,since,slot)
    SELECT who,file_id,r.native_key,edition,r.slot FROM jsonb_to_recordset(records) r(native_key text,slot integer)
        WHERE NOT EXISTS(SELECT FROM webos_time.record_order p
            WHERE (p.subject,p.item,p.native_key)=(who,file_id,r.native_key) AND p.until IS NULL);
    WITH nodes AS (
        SELECT r.native_key,f.path,CASE WHEN l.target IS NOT NULL THEN 'link'
            ELSE webos_time.fact_kind(r.native_key,f.path,f.kind,f.value) END AS kind,f.value
        FROM jsonb_to_recordset(records) r(native_key text,body jsonb)
        CROSS JOIN LATERAL webos_time.flatten(r.body) f
        LEFT JOIN jsonb_to_recordset(links) l(native_key text,path text[],target text)
            ON (l.native_key,l.path)=(r.native_key,f.path)
    )
    SELECT jsonb_agg(to_jsonb(n)) INTO fields FROM nodes n;
    IF EXISTS(SELECT FROM jsonb_to_recordset(fields) f(kind text,value jsonb)
        WHERE (f.kind IN ('money','duration','rate') AND jsonb_typeof(f.value) IS DISTINCT FROM 'number')
            OR (f.kind='day' AND jsonb_typeof(f.value) IS DISTINCT FROM 'string')
            OR (f.kind='money' AND trunc((f.value#>>'{}')::numeric*100)<>(f.value#>>'{}')::numeric*100)
            OR (f.kind='duration' AND trunc((f.value#>>'{}')::numeric)<>(f.value#>>'{}')::numeric)) THEN
        RAISE EXCEPTION 'Time requires whole seconds and amounts require whole minor units';
    END IF;
    WITH incoming AS MATERIALIZED (
        SELECT f.native_key,f.path,f.kind,CASE WHEN f.kind='scalar' THEN coalesce(f.value,'null') END AS value,
            CASE WHEN f.kind='money' THEN ((f.value#>>'{}')::numeric*100)::bigint END AS cents,
            CASE WHEN f.kind='day' THEN webos_time.civil_day(f.value#>>'{}') END AS work_day,
            CASE WHEN f.kind='duration' THEN (f.value#>>'{}')::bigint END AS seconds,
            CASE WHEN f.kind='rate' THEN (f.value#>>'{}')::numeric END AS rate
        FROM jsonb_to_recordset(fields) f(native_key text,path text[],kind text,value jsonb)
    )
    UPDATE webos_time.field_fact f SET until=edition
        WHERE (f.subject,f.item)=(who,file_id) AND f.until IS NULL AND NOT EXISTS(
          SELECT FROM incoming n WHERE (f.native_key,f.path,f.kind)=(n.native_key,n.path,n.kind)
            AND (f.value,f.cents,f.work_day,f.seconds,f.rate) IS NOT DISTINCT FROM (n.value,n.cents,n.work_day,n.seconds,n.rate));
    INSERT INTO webos_time.field_fact(subject,item,native_key,path,since,kind,value,cents,work_day,seconds,rate)
    SELECT who,file_id,n.native_key,n.path,edition,n.kind,CASE WHEN n.kind='scalar' THEN coalesce(n.value,'null') END,
        CASE WHEN n.kind='money' THEN ((n.value#>>'{}')::numeric*100)::bigint END,
        CASE WHEN n.kind='day' THEN webos_time.civil_day(n.value#>>'{}') END,
        CASE WHEN n.kind='duration' THEN ((n.value#>>'{}')::numeric)::bigint END,
        CASE WHEN n.kind='rate' THEN (n.value#>>'{}')::numeric END
    FROM jsonb_to_recordset(fields) n(native_key text,path text[],kind text,value jsonb)
    WHERE NOT EXISTS(SELECT FROM webos_time.field_fact f
        WHERE (f.subject,f.item,f.native_key,f.path)=(who,file_id,n.native_key,n.path) AND f.until IS NULL);
    UPDATE webos_time.record_link r SET until=edition
    WHERE (r.subject,r.item)=(who,file_id) AND r.until IS NULL AND NOT EXISTS(
        SELECT FROM jsonb_to_recordset(links) l(native_key text,path text[],target text)
        WHERE (r.native_key,r.path,r.target)=(l.native_key,l.path,l.target));
    INSERT INTO webos_time.record_link(subject,item,native_key,path,since,target)
    SELECT who,file_id,l.native_key,l.path,edition,l.target FROM jsonb_to_recordset(links) l(native_key text,path text[],target text)
    WHERE NOT EXISTS(SELECT FROM webos_time.record_link r
        WHERE (r.subject,r.item,r.native_key,r.path)=(who,file_id,l.native_key,l.path) AND r.until IS NULL);
END;
$$;

CREATE FUNCTION webos_time.apply_logos(who text,file_id uuid,edition bigint,doc jsonb)
RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE entry record; raw bytea; checksum text; digests jsonb:='{}';
BEGIN
    FOR entry IN
        WITH used AS (
            SELECT DISTINCT path FROM (
                SELECT doc#>>'{backup,settings,businessLogo}' AS path
                UNION ALL SELECT i#>>'{business,logo}' FROM jsonb_array_elements(doc#>'{backup,invoices}') i
            ) x WHERE coalesce(path,'')<>''
        ), meta AS (
            SELECT a->>'path' AS path,a->'size' AS size,a->>'type' AS mime
            FROM jsonb_array_elements(doc->'attachments') a
        ), payload AS (
            SELECT key AS path,value AS encoded FROM jsonb_each(doc->'files')
        )
        SELECT u.path,m.size,m.mime,f.encoded FROM used u FULL JOIN meta m USING(path) FULL JOIN payload f USING(path)
    LOOP
        IF entry.path IS NULL OR entry.size IS NULL OR jsonb_typeof(entry.encoded) IS DISTINCT FROM 'string'
            OR entry.path !~ '^hourly-data/logo-[0-9]+[.](png|jpg|webp)$' THEN
            RAISE EXCEPTION 'Missing or unreferenced timesheet logo';
        END IF;
        raw:=decode(entry.encoded#>>'{}','base64');
        IF octet_length(raw)>2097152 OR entry.size IS DISTINCT FROM to_jsonb(octet_length(raw))
            OR replace(encode(raw,'base64'),chr(10),'') IS DISTINCT FROM entry.encoded#>>'{}'
            OR NOT (CASE
               WHEN entry.mime='image/png' AND right(entry.path,4)='.png' THEN substring(raw,1,8)=decode('89504e470d0a1a0a','hex')
               WHEN entry.mime='image/jpeg' AND right(entry.path,4)='.jpg' THEN substring(raw,1,3)=decode('ffd8ff','hex')
               WHEN entry.mime='image/webp' AND right(entry.path,5)='.webp' THEN substring(raw,1,4)='RIFF'::bytea
                    AND substring(raw,9,4)='WEBP'::bytea
               ELSE false END) THEN RAISE EXCEPTION 'Timesheet logo bytes differ from their metadata';
        END IF;
        checksum:=encode(sha256(raw),'hex');
        INSERT INTO webos_files.content(bytes) VALUES(raw) ON CONFLICT(digest) DO NOTHING;
        IF NOT EXISTS(SELECT FROM webos_files.content c WHERE c.digest=checksum AND c.bytes=raw) THEN
            RAISE EXCEPTION 'Timesheet logo digest does not identify these bytes';
        END IF;
        digests:=jsonb_set(digests,ARRAY[entry.path],to_jsonb(checksum));
    END LOOP;
    UPDATE webos_time.logo_path p SET until=edition
    WHERE (p.subject,p.item)=(who,file_id) AND p.until IS NULL AND p.digest IS DISTINCT FROM digests->>p.path;
    INSERT INTO webos_time.logo_path(subject,item,path,since,digest)
    SELECT who,file_id,k,edition,v FROM jsonb_each_text(digests) f(k,v)
    WHERE NOT EXISTS(SELECT FROM webos_time.logo_path p WHERE (p.subject,p.item,p.path)=(who,file_id,k) AND p.until IS NULL);
END;
$$;

CREATE FUNCTION webos_time.read_native(who text,file_id uuid,edition bigint)
RETURNS jsonb LANGUAGE plpgsql STABLE SET search_path=pg_catalog SET jit=off AS $$
DECLARE document_id text; output jsonb;
BEGIN
    SELECT e.document_key INTO STRICT document_id FROM webos_time.sheet_edition e WHERE (e.subject,e.item)=(who,file_id)
        AND e.since<=edition AND (e.until IS NULL OR e.until>edition);
    WITH edges AS MATERIALIZED (
        SELECT * FROM webos_time.record_link l WHERE (l.subject,l.item)=(who,file_id)
            AND l.since<=edition AND (l.until IS NULL OR l.until>edition)
    ), facts AS MATERIALIZED (
        SELECT f.native_key,max(cardinality(f.path)) AS depth,
            jsonb_agg(jsonb_build_object('path',f.path,
                'kind',CASE WHEN f.kind IN ('link','day','money','duration','rate') THEN 'scalar' ELSE f.kind END,
                'value',CASE f.kind WHEN 'link' THEN to_jsonb(split_part(e.target,':',2))
                    WHEN 'day' THEN to_jsonb(to_char(f.work_day,'YYYY-MM-DD'))
                    WHEN 'money' THEN to_jsonb(f.cents::numeric/100)
                    WHEN 'duration' THEN to_jsonb(f.seconds) WHEN 'rate' THEN to_jsonb(f.rate) ELSE f.value END)) AS nodes
        FROM webos_time.field_fact f LEFT JOIN edges e USING(native_key,path)
        WHERE (f.subject,f.item)=(who,file_id) AND f.since<=edition AND (f.until IS NULL OR f.until>edition)
        GROUP BY f.native_key
    ), ordered AS MATERIALIZED (
        SELECT f.native_key,split_part(f.native_key,':',1) AS collection,p.slot,
            webos_time.rebuild(f.nodes,f.depth) AS body
        FROM facts f JOIN webos_time.record_order p USING(native_key)
        WHERE (p.subject,p.item)=(who,file_id) AND p.since<=edition AND (p.until IS NULL OR p.until>edition)
    ), detail AS MATERIALIZED (
        SELECT o.native_key,o.collection,o.slot,CASE
          WHEN o.collection IN ('clients','projects','entries','locations','invoices') THEN o.body||jsonb_build_object('id',split_part(o.native_key,':',2))
          WHEN o.collection IN ('payments','lines') THEN o.body||jsonb_build_object('id',split_part(o.native_key,':',3))
          WHEN o.collection='logos' THEN o.body||jsonb_build_object('path',split_part(o.native_key,':',2))
          ELSE o.body END AS body FROM ordered o
    ), months AS MATERIALIZED (
        SELECT split_part(m.native_key,':',2) AS month,
          coalesce(jsonb_agg(e.body ORDER BY e.slot) FILTER(WHERE e.native_key IS NOT NULL),'[]') AS entries
        FROM detail m LEFT JOIN detail e ON e.collection='entries' AND left(e.body->>'date',7)=split_part(m.native_key,':',2)
        WHERE m.collection='months' GROUP BY m.native_key
    ), children AS MATERIALIZED (
        SELECT split_part(d.native_key,':',2) AS invoice,d.collection,
            jsonb_agg(CASE WHEN d.collection='allocations'
                THEN jsonb_build_object('id',e.body->'id','date',e.body->'date') ELSE d.body END ORDER BY d.slot) AS records
        FROM detail d LEFT JOIN detail e ON d.collection='allocations' AND e.native_key='entries:'||split_part(d.native_key,':',3)
        WHERE d.collection IN ('allocations','lines','payments') GROUP BY 1,2
    ), list AS MATERIALIZED (
        SELECT d.collection,jsonb_agg(d.body ORDER BY d.slot) AS records FROM detail d
        WHERE d.collection IN ('clients','projects','locations','logos') GROUP BY d.collection
    ), rendered AS (
        SELECT d.body||jsonb_build_object('entries',coalesce(alloc.records,'[]'))
            ||CASE WHEN d.body ? 'lines' THEN jsonb_build_object('lines',coalesce(line.records,'[]')) ELSE '{}' END
            ||CASE WHEN d.body ? 'payments' THEN jsonb_build_object('payments',coalesce(pay.records,'[]')) ELSE '{}' END AS body,d.slot
        FROM detail d
        LEFT JOIN children alloc ON alloc.invoice=d.body->>'id' AND alloc.collection='allocations'
        LEFT JOIN children line ON line.invoice=d.body->>'id' AND line.collection='lines'
        LEFT JOIN children pay ON pay.invoice=d.body->>'id' AND pay.collection='payments'
        WHERE d.collection='invoices'
    ), config AS (
        SELECT CASE WHEN d.body ? 'locations' THEN d.body||jsonb_build_object('locations',
            coalesce((SELECT records FROM list WHERE collection='locations'),'[]')) ELSE d.body END AS body
        FROM detail d WHERE d.native_key='@settings'
    )
    SELECT jsonb_build_object('app','time-tracking','version',1,'timer',(SELECT body FROM detail WHERE native_key='@timer'),
        'attachments',coalesce((SELECT records FROM list WHERE collection='logos'),'[]'),
        'files',coalesce((SELECT jsonb_object_agg(p.path,replace(encode(c.bytes,'base64'),chr(10),''))
            FROM webos_time.logo_path p JOIN webos_files.content c USING(digest)
            WHERE (p.subject,p.item)=(who,file_id) AND p.since<=edition AND (p.until IS NULL OR p.until>edition)),'{}'),
        'backup',(SELECT body FROM detail WHERE native_key='@backup')||jsonb_build_object('app','hourly','version',1,
            'settings',(SELECT body FROM config),
            'clients',coalesce((SELECT records FROM list WHERE collection='clients'),'[]'),
            'projects',coalesce((SELECT records FROM list WHERE collection='projects'),'[]'),
            'invoices',coalesce((SELECT jsonb_agg(body ORDER BY slot) FROM rendered),'[]'),
            'entries',coalesce((SELECT jsonb_object_agg(month,entries) FROM months),'{}')))
    INTO output;
    RETURN output||CASE WHEN document_id IS NULL THEN '{}' ELSE jsonb_build_object('projectId',document_id) END;
END;
$$;

CREATE FUNCTION webos_time.check_invoice_history(old_doc jsonb,new_doc jsonb) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE prior jsonb; revised jsonb; link jsonb; previous_entry jsonb; current_entry jsonb;
    earlier jsonb; present jsonb;
BEGIN
    IF jsonb_array_length(old_doc#>'{backup,invoices}')=0 THEN RETURN; END IF;
    SELECT coalesce(jsonb_object_agg(r.native_key,r.body),'{}') INTO earlier
        FROM webos_time.input_records(old_doc) r WHERE starts_with(r.native_key,'entries:');
    SELECT coalesce(jsonb_object_agg(r.native_key,r.body),'{}') INTO present
        FROM webos_time.input_records(new_doc) r WHERE starts_with(r.native_key,'entries:');
    FOR prior IN SELECT * FROM jsonb_array_elements(old_doc#>'{backup,invoices}') LOOP
        SELECT value INTO revised FROM jsonb_array_elements(new_doc#>'{backup,invoices}')
            WHERE value->>'id'=prior->>'id';
        -- A deliberate void can remove the current local invoice. Its accepted
        -- amounts, lock facts and receipts keep their historical revision.
        IF revised IS NULL THEN CONTINUE; END IF;
        IF revised-ARRAY['payments','updatedAt'] IS DISTINCT FROM prior-ARRAY['payments','updatedAt'] THEN
            RAISE EXCEPTION 'An issued local time invoice keeps its original lines and terms';
        END IF;
        FOR link IN SELECT * FROM jsonb_array_elements(prior->'entries') LOOP
            previous_entry:=earlier->('entries:'||(link->>'id'));
            current_entry:=present->('entries:'||(link->>'id'));
            IF current_entry-'updatedAt' IS DISTINCT FROM previous_entry-'updatedAt' THEN
                RAISE EXCEPTION 'An issued time invoice keeps the entries it locked';
            END IF;
        END LOOP;
    END LOOP;
END;
$$;

CREATE FUNCTION webos_time.write_native(who text,file_id uuid,edition bigint,doc jsonb)
RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog SET jit=off AS $$
DECLARE document_id text:=doc->>'projectId'; last webos_time.sheet_edition;
BEGIN
    IF doc ? 'projectId' AND (jsonb_typeof(doc->'projectId') IS DISTINCT FROM 'string'
        OR document_id !~ '^[A-Za-z0-9_-]{1,128}$') THEN RAISE EXCEPTION 'Invalid timesheet project identifier'; END IF;
    PERFORM webos_time.check_book(doc);
    SELECT * INTO last FROM webos_time.sheet_edition e WHERE (e.subject,e.item)=(who,file_id) AND e.until IS NULL;
    IF last.document_key IS NOT NULL AND last.document_key IS DISTINCT FROM document_id THEN
        RAISE EXCEPTION 'The accepted timesheet identifier cannot change';
    END IF;
    IF last.subject IS NOT NULL AND EXISTS(SELECT FROM webos_time.record_order r
            WHERE (r.subject,r.item)=(who,file_id) AND r.until IS NULL AND starts_with(r.native_key,'invoices:')) THEN
        PERFORM webos_time.check_invoice_history(webos_time.read_native(who,file_id,edition-1),doc);
    END IF;
    IF last.subject IS NULL OR last.document_key IS DISTINCT FROM document_id THEN
        UPDATE webos_time.sheet_edition e SET until=edition WHERE (e.subject,e.item)=(who,file_id) AND e.until IS NULL;
        INSERT INTO webos_time.sheet_edition(subject,item,since,document_key) VALUES(who,file_id,edition,document_id);
    END IF;
    PERFORM webos_time.apply_records(who,file_id,edition,doc);
    PERFORM webos_time.apply_logos(who,file_id,edition,doc);
EXCEPTION WHEN data_exception OR integrity_constraint_violation OR raise_exception THEN
    RAISE EXCEPTION 'Invalid Time Tracking project (%).',SQLERRM USING ERRCODE='22023';
END;
$$;

CREATE VIEW webos_time.native_editions AS
    SELECT r.subject AS owner_subject,r.id AS item,r.ordinal,e.document_key
    FROM webos_files.revision r JOIN webos_time.sheet_edition e ON e.subject=r.subject AND e.item=r.id
        AND e.since<=r.ordinal AND (e.until IS NULL OR e.until>r.ordinal)
    WHERE r.codec='time-tracking/1-json-1';

INSERT INTO webos_files.project_codec VALUES('time-tracking/1-json-1','time-tracking','webos_time','write_native','read_native');
INSERT INTO webos_files.project_extension VALUES('.timesheet','time-tracking/1-json-1');
INSERT INTO webos_teams.document_format VALUES('time-tracking','.timesheet','webos_time.native_editions'::regclass);
INSERT INTO webos_teams.command VALUES('time-tracking','time-tracking.read-project'),('time-tracking','time-tracking.edit-project');
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA webos_time FROM PUBLIC;
COMMIT;
