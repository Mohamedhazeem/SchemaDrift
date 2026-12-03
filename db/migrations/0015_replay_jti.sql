-- Shared, cross-replica JWT id replay cache (W09, FR-010).
-- First use of a jti wins; replays are rejected. A single shared table lets every
-- API replica enforce single-use tokens (the node-local cache only protects one
-- process). The application role gets SELECT/INSERT/DELETE on this table only;
-- expired rows are purged opportunistically on write.
CREATE TABLE app.replay_jti (
  jti text PRIMARY KEY,
  expires_at timestamptz NOT NULL
);

CREATE INDEX idx_replay_jti_expiry ON app.replay_jti (expires_at);

GRANT SELECT, INSERT, DELETE ON app.replay_jti TO schemadrift_app;