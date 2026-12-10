CREATE INDEX IF NOT EXISTS license_company ON license (company_id);
CREATE INDEX IF NOT EXISTS document_project ON document (project_id);
CREATE INDEX IF NOT EXISTS participant_project ON participant (project_id);
CREATE INDEX IF NOT EXISTS listing_source ON listing (source_id);
