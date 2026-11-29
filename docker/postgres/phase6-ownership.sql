-- Apply once after the phase 5 bootstrap. Keep existing lore UUIDs and data
-- while assigning the integer collection/entry IDs used by the HTTP API.
BEGIN;
ALTER TABLE lore_collections RENAME COLUMN id TO legacy_uuid;
ALTER TABLE lore_collections ADD COLUMN id SERIAL UNIQUE NOT NULL;
ALTER TABLE lore_entries RENAME COLUMN id TO legacy_uuid;
ALTER TABLE lore_entries ADD COLUMN id SERIAL UNIQUE NOT NULL;

ALTER TABLE lore_entries RENAME COLUMN collection_id TO legacy_collection_uuid;
ALTER TABLE lore_entries ADD COLUMN lore_collection_id INTEGER REFERENCES lore_collections(id) ON DELETE CASCADE;
UPDATE lore_entries e SET lore_collection_id = c.id FROM lore_collections c
WHERE e.legacy_collection_uuid = c.legacy_uuid;
CREATE INDEX idx_lore_entries_api_collection ON lore_entries(lore_collection_id);

ALTER TABLE projects RENAME COLUMN lore_collection_id TO legacy_collection_uuid;
ALTER TABLE projects ADD COLUMN lore_collection_id INTEGER REFERENCES lore_collections(id) ON DELETE SET NULL;
UPDATE projects p SET lore_collection_id = c.id FROM lore_collections c
WHERE p.legacy_collection_uuid = c.legacy_uuid;
-- The new foreign key now maintains this relationship, including on deletion.
ALTER TABLE projects DROP COLUMN legacy_collection_uuid;
ALTER TABLE lore_entries DROP COLUMN legacy_collection_uuid;
ALTER TABLE projects ADD COLUMN workspace_path VARCHAR(500), ADD COLUMN stability_score FLOAT;
COMMIT;
