CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY,created REAL NOT NULL,expires REAL NOT NULL,agent TEXT);
INSERT OR IGNORE INTO sessions(hash,created,expires,agent) SELECT h.value,0,coalesce((SELECT CAST(value AS REAL) FROM settings WHERE key='session_expires'),0),'carried over' FROM settings h WHERE h.key='session_hash' AND h.value!='!';
DELETE FROM settings WHERE key IN ('session_hash','session_expires','bad_login','login_at');
CREATE TABLE IF NOT EXISTS logins(ip TEXT PRIMARY KEY,fails INTEGER NOT NULL,at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS messages_grp ON messages(grp,id);
CREATE VIRTUAL TABLE IF NOT EXISTS blobs_fts USING fts5(hash UNINDEXED,extracted,tokenize='trigram');
INSERT INTO blobs_fts(hash,extracted) SELECT hash,extracted FROM blobs WHERE extracted IS NOT NULL;
CREATE TRIGGER IF NOT EXISTS blobs_fts_add AFTER INSERT ON blobs WHEN new.extracted IS NOT NULL BEGIN
  INSERT INTO blobs_fts(hash,extracted) VALUES(new.hash,new.extracted);
END;
CREATE TRIGGER IF NOT EXISTS blobs_fts_drop AFTER DELETE ON blobs BEGIN
  DELETE FROM blobs_fts WHERE hash=old.hash;
END;
CREATE TRIGGER IF NOT EXISTS blobs_fts_edit AFTER UPDATE OF extracted ON blobs BEGIN
  DELETE FROM blobs_fts WHERE hash=old.hash;
  INSERT INTO blobs_fts(hash,extracted) SELECT new.hash,new.extracted WHERE new.extracted IS NOT NULL;
END;
