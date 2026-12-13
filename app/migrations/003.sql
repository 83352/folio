ALTER TABLE items ADD COLUMN calendar_key TEXT;
ALTER TABLE items ADD COLUMN calendar_version INTEGER DEFAULT 0;
ALTER TABLE items ADD COLUMN calendar_confirmed INTEGER DEFAULT 0;
ALTER TABLE items ADD COLUMN calendar_retry REAL DEFAULT 0;
ALTER TABLE items ADD COLUMN calendar_error TEXT;
CREATE TRIGGER item_calendar_key AFTER INSERT ON items BEGIN UPDATE items SET calendar_key=lower(hex(randomblob(16))) WHERE id=new.id; END;
UPDATE items SET calendar_key=lower(hex(randomblob(16))) WHERE calendar_key IS NULL;
