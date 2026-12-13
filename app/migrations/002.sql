ALTER TABLE deliveries ADD COLUMN created REAL DEFAULT 0;
CREATE TRIGGER stamp_delivery AFTER INSERT ON deliveries BEGIN UPDATE deliveries SET created=unixepoch() WHERE id=new.id; END;
