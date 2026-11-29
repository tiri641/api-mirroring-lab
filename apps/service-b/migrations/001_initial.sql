CREATE TABLE user_resource_versions (
  id text PRIMARY KEY, version bigint NOT NULL CHECK (version > 0),
  deleted boolean NOT NULL DEFAULT false, updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE users (
  id text PRIMARY KEY REFERENCES user_resource_versions(id), name text NOT NULL,
  email text NOT NULL, phone text NOT NULL, address text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE idempotency_keys (
  key text PRIMARY KEY, method text NOT NULL, route_template text NOT NULL,
  request_hash text NOT NULL, resource_id text NOT NULL, outcome_status integer,
  outcome_version bigint, correlation_id uuid NOT NULL, ingress_path text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(), completed_at timestamptz
);
