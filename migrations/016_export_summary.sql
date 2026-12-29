-- Nullable for existing complete packets; their immutable JSON bytes stay intact.
ALTER TABLE export_job ADD COLUMN summary_artifact jsonb;
ALTER TABLE export_job ADD CONSTRAINT export_summary_complete_only
 CHECK(summary_artifact IS NULL OR state='complete');
