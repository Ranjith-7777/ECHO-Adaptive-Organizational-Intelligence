CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
  id text PRIMARY KEY,
  title text NOT NULL,
  team text NOT NULL,
  project text NOT NULL,
  doc_type text NOT NULL,
  content_hash text,
  uploaded_at timestamptz NOT NULL,
  doc_date timestamptz NOT NULL,
  access_roles text[] NOT NULL DEFAULT ARRAY['member']::text[]
);

CREATE TABLE IF NOT EXISTS chunks (
  id text PRIMARY KEY,
  document_id text NOT NULL REFERENCES documents(id),
  locator text NOT NULL,
  text text NOT NULL,
  embedding vector(1536),
  search tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED
);
CREATE INDEX IF NOT EXISTS chunks_embedding_idx ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS chunks_search_idx ON chunks USING gin (search);

CREATE TABLE IF NOT EXISTS premise_revisions (
  id text PRIMARY KEY,
  key text NOT NULL,
  operator text NOT NULL,
  value jsonb NOT NULL,
  unit text,
  scope jsonb NOT NULL,
  evidence jsonb,
  valid_from timestamptz NOT NULL,
  valid_to timestamptz,
  known_at timestamptz NOT NULL,
  supersedes_id text REFERENCES premise_revisions(id),
  is_registry_key boolean NOT NULL DEFAULT true
);
CREATE INDEX IF NOT EXISTS premise_asof_idx ON premise_revisions(key, known_at, valid_from, valid_to);

CREATE TABLE IF NOT EXISTS experiences (
  id text PRIMARY KEY,
  document_id text REFERENCES documents(id),
  project text NOT NULL,
  service text NOT NULL,
  event_date timestamptz,
  known_at timestamptz NOT NULL,
  payload jsonb NOT NULL,
  embedding vector(1536)
);

CREATE TABLE IF NOT EXISTS evaluations (
  id text PRIMARY KEY,
  created_at timestamptz NOT NULL,
  verdict text NOT NULL CHECK (verdict IN ('BLOCK','VERIFY','PREMISE_CHANGED','CLEAR','SILENT')),
  request jsonb NOT NULL,
  result jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS intelligence_items (
  id text PRIMARY KEY,
  payload jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS rejected_alternatives (
  id text PRIMARY KEY,
  payload jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS dependencies (
  source_key text NOT NULL,
  target_id text NOT NULL,
  target_kind text NOT NULL,
  payload jsonb NOT NULL,
  PRIMARY KEY (source_key, target_id, target_kind)
);

ALTER TABLE experiences ALTER COLUMN event_date DROP NOT NULL;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS metadata jsonb NOT NULL DEFAULT '{}';
CREATE INDEX IF NOT EXISTS documents_content_hash_idx ON documents(content_hash);
CREATE TABLE IF NOT EXISTS semantic_embeddings (
  document_id text NOT NULL REFERENCES documents(id),
  representation text NOT NULL CHECK (representation IN ('problem', 'action')),
  model text NOT NULL,
  dimensions integer NOT NULL CHECK (dimensions > 0),
  embedding vector NOT NULL CHECK (vector_dims(embedding) = dimensions),
  PRIMARY KEY (document_id, representation, model)
);
CREATE INDEX IF NOT EXISTS semantic_embeddings_model_idx
  ON semantic_embeddings(model, dimensions, representation, document_id);

