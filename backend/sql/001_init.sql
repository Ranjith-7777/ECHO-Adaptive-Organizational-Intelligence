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

CREATE TABLE IF NOT EXISTS intelligence_feedback (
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
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'semantic_embeddings_representation_v2' AND conrelid = 'semantic_embeddings'::regclass
  ) THEN
    ALTER TABLE semantic_embeddings DROP CONSTRAINT IF EXISTS semantic_embeddings_representation_check;
    ALTER TABLE semantic_embeddings ADD CONSTRAINT semantic_embeddings_representation_v2
      CHECK (representation IN ('problem', 'action', 'mechanism'));
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS organizations (
  id text PRIMARY KEY, name text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS departments (
  id text PRIMARY KEY, organization_id text NOT NULL REFERENCES organizations(id),
  name text NOT NULL, description text NOT NULL, UNIQUE (organization_id, id)
);
CREATE TABLE IF NOT EXISTS organization_users (
  id text PRIMARY KEY, google_subject text NOT NULL UNIQUE, email text NOT NULL,
  display_name text NOT NULL, avatar_url text, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS memberships (
  user_id text NOT NULL REFERENCES organization_users(id),
  organization_id text NOT NULL REFERENCES organizations(id), department_id text NOT NULL,
  role text NOT NULL CHECK (role IN ('organization_admin','department_member')),
  status text NOT NULL CHECK (status IN ('active','disabled')),
  PRIMARY KEY (user_id, organization_id),
  FOREIGN KEY (organization_id, department_id) REFERENCES departments(organization_id, id)
);
CREATE TABLE IF NOT EXISTS organization_sessions (
  token_hash text PRIMARY KEY, user_id text NOT NULL, organization_id text NOT NULL,
  expires_at timestamptz NOT NULL,
  FOREIGN KEY (user_id, organization_id) REFERENCES memberships(user_id, organization_id)
);
CREATE INDEX IF NOT EXISTS organization_sessions_expiry_idx ON organization_sessions(expires_at);
CREATE TABLE IF NOT EXISTS google_login_challenges (
  nonce_hash text PRIMARY KEY, expires_at timestamptz NOT NULL
);
INSERT INTO organizations(id, name) VALUES ('nexus-technologies','Nexus Technologies'),
  ('legacy-demo','ECHO Development Demo') ON CONFLICT DO NOTHING;
INSERT INTO departments(id, organization_id, name, description) VALUES
  ('engineering','nexus-technologies','Engineering','Systems design and technical operations'),
  ('finance','nexus-technologies','Finance','Budgets and financial planning'),
  ('security','nexus-technologies','Security & Compliance','Security controls and organizational policies'),
  ('product','nexus-technologies','Product & Operations','Product planning and operations'),
  ('legacy-department','legacy-demo','Development Demo','Isolated legacy and synthetic material')
ON CONFLICT DO NOTHING;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS organization_id text NOT NULL DEFAULT 'legacy-demo' REFERENCES organizations(id);
ALTER TABLE documents ADD COLUMN IF NOT EXISTS department_id text REFERENCES departments(id);
ALTER TABLE documents ADD COLUMN IF NOT EXISTS owner_user_id text REFERENCES organization_users(id);
ALTER TABLE documents ADD COLUMN IF NOT EXISTS visibility text NOT NULL DEFAULT 'PRIVATE'
  CHECK (visibility IN ('PRIVATE','DEPARTMENT','ORGANIZATION'));
CREATE INDEX IF NOT EXISTS documents_organization_idx ON documents(organization_id, department_id, owner_user_id);
ALTER TABLE premise_revisions ADD COLUMN IF NOT EXISTS organization_id text NOT NULL DEFAULT 'legacy-demo' REFERENCES organizations(id);
ALTER TABLE premise_revisions ADD COLUMN IF NOT EXISTS department_id text REFERENCES departments(id);
ALTER TABLE premise_revisions ADD COLUMN IF NOT EXISTS owner_user_id text REFERENCES organization_users(id);

CREATE TABLE IF NOT EXISTS shadow_observations (
    id text PRIMARY KEY,
    organization_id text NOT NULL,
    document_id text NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    payload jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS shadow_observations_organization_idx
    ON shadow_observations (organization_id);

CREATE TABLE IF NOT EXISTS shadow_corrections (
    id text PRIMARY KEY,
    observation_id text NOT NULL REFERENCES shadow_observations(id) ON DELETE CASCADE,
    organization_id text NOT NULL,
    payload jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS shadow_corrections_organization_idx
    ON shadow_corrections (organization_id);
