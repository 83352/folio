CREATE INDEX IF NOT EXISTS sources_msg ON sources(msg);
CREATE INDEX IF NOT EXISTS deliveries_queue ON deliveries(state,retry);
CREATE INDEX IF NOT EXISTS messages_blob ON messages(blob);
