ALTER TABLE messages ADD COLUMN quoted_text TEXT DEFAULT '';
ALTER TABLE messages ADD COLUMN group_name TEXT;
UPDATE messages SET group_name=(SELECT name FROM groups WHERE jid=messages.grp);
CREATE TABLE service_log(id INTEGER PRIMARY KEY, at REAL NOT NULL,event TEXT NOT NULL,details TEXT NOT NULL);
