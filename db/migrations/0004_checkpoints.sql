-- LangGraph checkpoint tables pinned to langgraph-checkpoint-postgres 3.2.1
-- (architecture.md §5.8). thread_id is <tenant_uuid>:<analysis_uuid>.
CREATE TABLE agent_state.checkpoint_migrations (
  v integer PRIMARY KEY
);

CREATE TABLE agent_state.checkpoints (
  thread_id text NOT NULL,
  checkpoint_ns text NOT NULL DEFAULT '',
  checkpoint_id text NOT NULL,
  parent_checkpoint_id text,
  type text,
  checkpoint jsonb NOT NULL,
  metadata jsonb NOT NULL DEFAULT '{}',
  PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
);

CREATE TABLE agent_state.checkpoint_blobs (
  thread_id text NOT NULL,
  checkpoint_ns text NOT NULL DEFAULT '',
  channel text NOT NULL,
  version text NOT NULL,
  type text NOT NULL,
  blob bytea,
  PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
);

CREATE TABLE agent_state.checkpoint_writes (
  thread_id text NOT NULL,
  checkpoint_ns text NOT NULL DEFAULT '',
  checkpoint_id text NOT NULL,
  task_id text NOT NULL,
  idx integer NOT NULL,
  channel text NOT NULL,
  type text,
  blob bytea NOT NULL,
  task_path text NOT NULL DEFAULT '',
  PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
);

ALTER TABLE agent_state.checkpoints ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_state.checkpoints FORCE ROW LEVEL SECURITY;
CREATE POLICY checkpoints_tenant_isolation ON agent_state.checkpoints
  USING (split_part(thread_id, ':', 1) = current_setting('app.tenant_id', true))
  WITH CHECK (split_part(thread_id, ':', 1) = current_setting('app.tenant_id', true));

ALTER TABLE agent_state.checkpoint_blobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_state.checkpoint_blobs FORCE ROW LEVEL SECURITY;
CREATE POLICY checkpoint_blobs_tenant_isolation ON agent_state.checkpoint_blobs
  USING (split_part(thread_id, ':', 1) = current_setting('app.tenant_id', true))
  WITH CHECK (split_part(thread_id, ':', 1) = current_setting('app.tenant_id', true));

ALTER TABLE agent_state.checkpoint_writes ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_state.checkpoint_writes FORCE ROW LEVEL SECURITY;
CREATE POLICY checkpoint_writes_tenant_isolation ON agent_state.checkpoint_writes
  USING (split_part(thread_id, ':', 1) = current_setting('app.tenant_id', true))
  WITH CHECK (split_part(thread_id, ':', 1) = current_setting('app.tenant_id', true));
