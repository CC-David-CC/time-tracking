# Time Tracking PostgreSQL storage

WebOS Files recognizes `.timesheet`. Each accepted save validates and stores the changed facts with the Files ordinal, and Open or Download reconstructs the native Hourly document. Original logo bytes use the shared SHA-256 content store. Routine edits store no serialized project copy.

## Keys and dependencies

- A Files subject and item identify one timesheet. Their ordinal chooses its portable project identity and every fact valid in that edition. Each client, project, work entry and location has a separate identity inside that Files item. Stable IDs can coincide in another account without granting access.
- The work entry determines its civil date and integer elapsed seconds. The civil date determines its month; an empty exported month has a presence record. A timer is independent of past entries. A period's position preserves the original effective-rate sequence and its `from` date fixes the point where the newer rate applies. Work locations and clients are separate scoped relationships.
- Invoice allocations, manual lines and local payments are separate lists with their own order. An allocation refers to the covered entry, which determines its exported date. The same entry cannot occur on two current invoices. The codec reconciles issued time, rates, rounding, lines, tax and totals and preserves an issued invoice's terms. A local void creates a newer working edition while historical invoices and receipts remain readable from their previous ordinals.
- Dates and durations use native PostgreSQL date and integer columns. Amounts use signed `bigint` hundredths in the existing editable format. Hourly rates use numeric fields. Currency remains associated with each client's work and invoice. Positive and negative approval changes carry exact integer strings through the browser API. Raw settings and ordered extension members are decomposed into scalar, object marker and array marker rows.
- A logo path identifies one use of exact bytes. The active settings and prior invoice branding can share a content digest. The codec validates size, encoding and media type.

## Signed work approval

The manager shares a saved file with a named worker through the normal Team projects controls. Read access allows a private copy. Edit access allows the worker to submit a saved revision against its source revision. Workers use current scoped grants. Revocation removes the sharing grant and preserves already delivered personal copies.

**Review work** previews the accepted file revision and its billable changes. PostgreSQL independently checks the authenticated manager, preview enrollment, business binding and exact Files revision. A work approval signs that edition and queues one pending event for each changed entry in the same transaction. Retries return the original receipt. Each event references its predecessor and carries the new worked seconds, billable seconds, rate and amount. A correction or removal produces the compensating difference. A note-only edit produces no financial event. A copied file with the same portable identity cannot create a second approval origin in the same business. An entry already on a local invoice cannot release a new initial billing event.

Migration 003 adds the Time Tracking catalog and keeps the same item, revision, approval origin and scoped working-copy rules. Invoicing can route a catalog or named timesheet to a destination book. It records a receipt for each event. Delivery retries from the durable queue after an interruption. A receiving draft awaits issuance in Invoicing.
