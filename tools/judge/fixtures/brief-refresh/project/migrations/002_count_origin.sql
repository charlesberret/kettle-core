-- Existing rows have no recorded count origin.
ALTER TABLE observations ADD COLUMN count_origin TEXT;
-- New scanners may send a count origin. Backfill policy is pending.
