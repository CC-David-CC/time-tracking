BEGIN;

CREATE VIEW webos_time.receipt_editions AS
    SELECT owner_subject AS subject,item,ordinal FROM webos_time.approval
    UNION
    -- Local issued invoices and individual receipts predate the billing
    -- outbox. Preserve their accepted boundaries, including a later void.
    SELECT o.subject,o.item,b.ordinal FROM webos_time.record_order o
    CROSS JOIN LATERAL unnest(ARRAY[o.since,o.until]) AS b(ordinal)
    WHERE split_part(o.native_key,':',1) IN ('invoices','payments','lines','allocations') AND b.ordinal IS NOT NULL
    UNION
    SELECT f.subject,f.item,b.ordinal FROM webos_time.field_fact f
    CROSS JOIN LATERAL unnest(ARRAY[f.since,f.until]) AS b(ordinal)
    WHERE split_part(f.native_key,':',1) IN ('invoices','payments','lines','allocations')
      AND f.path<>ARRAY['updatedAt'] AND b.ordinal IS NOT NULL;
REVOKE ALL ON webos_time.receipt_editions FROM PUBLIC;

CREATE FUNCTION webos_time.purge_unreferenced_editions(who text,file_id uuid,protected bigint[])
RETURNS TABLE(ordinals bigint[],attachments text[],pending boolean)
LANGUAGE plpgsql SET search_path=pg_catalog SET jit=off AS $$
DECLARE previous_logos text[];
BEGIN
    SELECT array_agg(r.ordinal ORDER BY r.ordinal) INTO ordinals FROM webos_files.revision r
    WHERE (r.subject,r.id)=(who,file_id) AND NOT r.ordinal=ANY(protected);
    pending:=false;
    IF ordinals IS NULL THEN RETURN NEXT; RETURN; END IF;

    SELECT array_agg(DISTINCT l.digest) INTO previous_logos FROM webos_time.logo_path l WHERE (l.subject,l.item)=(who,file_id);
    PERFORM webos_files.prune_temporal_periods('webos_time.logo_path',who,file_id,protected);
    PERFORM webos_files.prune_temporal_periods('webos_time.sheet_edition',who,file_id,protected);
    PERFORM webos_files.prune_temporal_periods('webos_time.field_fact',who,file_id,protected);
    PERFORM webos_files.prune_temporal_periods('webos_time.record_order',who,file_id,protected);
    PERFORM webos_files.prune_temporal_periods('webos_time.record_link',who,file_id,protected);

    DELETE FROM webos_time.record_key k WHERE (k.subject,k.item)=(who,file_id)
      AND NOT EXISTS(SELECT FROM webos_time.record_order o WHERE (o.subject,o.item,o.native_key)=(who,file_id,k.native_key))
      AND NOT EXISTS(SELECT FROM webos_time.field_fact f WHERE (f.subject,f.item,f.native_key)=(who,file_id,k.native_key))
      AND NOT EXISTS(SELECT FROM webos_time.record_link l WHERE (l.subject,l.item)=(who,file_id) AND k.native_key IN (l.native_key,l.target))
      AND NOT EXISTS(SELECT FROM webos_time.work_event e WHERE (e.owner_subject,e.item)=(who,file_id)
                     AND k.native_key IN (e.entry_key,e.project_key,e.client_key));

    SELECT array_agg(d.digest) INTO attachments FROM unnest(previous_logos) d(digest)
    WHERE NOT EXISTS(SELECT FROM webos_time.logo_path l WHERE (l.subject,l.item,l.digest)=(who,file_id,d.digest));
    RETURN NEXT;
END;
$$;

CREATE FUNCTION webos_time.purge_private_project(who text,file_id uuid) RETURNS text[]
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF EXISTS(SELECT FROM webos_time.receipt_editions d WHERE (d.subject,d.item)=(who,file_id)) THEN
        RAISE EXCEPTION 'Signed work approvals must be retained' USING ERRCODE='23503';
    END IF;
    RETURN (SELECT r.attachments FROM webos_time.purge_unreferenced_editions(who,file_id,'{}') r);
END;
$$;

REVOKE ALL ON FUNCTION webos_time.purge_private_project(text,uuid),
    webos_time.purge_unreferenced_editions(text,uuid,bigint[]) FROM PUBLIC;
INSERT INTO webos_files.private_project_cleanup(app,function_schema,function_name,edition_function,receipt_editions,capture_full_project)
VALUES('time-tracking','webos_time','purge_private_project','purge_unreferenced_editions','webos_time.receipt_editions',false);

COMMIT;
