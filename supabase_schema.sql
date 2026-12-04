-- ScheduleFlow Free Supabase (PostgreSQL) Database Schema
-- Run this in your Supabase Dashboard -> SQL Editor

-- 1. Managers Table (3 Department Managers)
CREATE TABLE IF NOT EXISTS managers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    team_id TEXT NOT NULL,
    team_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    availability TEXT DEFAULT 'Available',
    completion_rate TEXT DEFAULT '95.0%',
    fill_rate TEXT DEFAULT '100%',
    sla_score TEXT DEFAULT '9.5/10',
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 2. Workers Table (Linked to Managers & Execution Nodes)
CREATE TABLE IF NOT EXISTS workers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    team_id TEXT NOT NULL,
    mgr_id TEXT REFERENCES managers(id) ON DELETE SET NULL,
    role TEXT NOT NULL,
    trust_score NUMERIC(4, 3) DEFAULT 0.900,
    mips INTEGER DEFAULT 12000,
    availability TEXT DEFAULT 'Available',
    phone TEXT NOT NULL,
    assigned_node INTEGER DEFAULT 1,
    execution_environment TEXT DEFAULT 'Cloud',
    is_active BOOLEAN DEFAULT TRUE,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 3. Workflow Tasks Table (Synced with Dynamic_Workflow_Scheduling_Dataset.csv)
CREATE TABLE IF NOT EXISTS workflow_tasks (
    task_record_id TEXT PRIMARY KEY,
    task_length_mi INTEGER NOT NULL,
    task_priority INTEGER NOT NULL,
    task_dependency_level INTEGER NOT NULL,
    task_arrival_time NUMERIC(10, 2) NOT NULL,
    cpu_utilization NUMERIC(6, 2) NOT NULL,
    memory_usage NUMERIC(6, 2) NOT NULL,
    queue_length INTEGER NOT NULL,
    node_trust_score NUMERIC(5, 3) NOT NULL,
    node_processing_speed_mips INTEGER NOT NULL,
    system_load_level TEXT NOT NULL,
    execution_environment TEXT NOT NULL,
    assigned_node INTEGER NOT NULL,
    assigned_worker_id TEXT REFERENCES workers(id) ON DELETE SET NULL,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 4. Manager Leave Requests (Approved/Rejected by Admin)
CREATE TABLE IF NOT EXISTS manager_leaves (
    id TEXT PRIMARY KEY,
    mgr_id TEXT REFERENCES managers(id) ON DELETE CASCADE,
    leave_type TEXT NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    reason TEXT,
    status TEXT DEFAULT 'Pending',
    notified BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 5. Worker Leave Requests (Approved/Rejected by Team Manager)
CREATE TABLE IF NOT EXISTS worker_leaves (
    id TEXT PRIMARY KEY,
    worker_id TEXT REFERENCES workers(id) ON DELETE CASCADE,
    mgr_id TEXT REFERENCES managers(id) ON DELETE CASCADE,
    leave_type TEXT NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    reason TEXT,
    status TEXT DEFAULT 'Pending',
    notified BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 6. Outbound SMS & Voice Notification Logs
CREATE TABLE IF NOT EXISTS message_logs (
    id TEXT PRIMARY KEY,
    recipient TEXT NOT NULL,
    message_text TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 7. Dataset Sync & Change Audit Trail
CREATE TABLE IF NOT EXISTS dataset_sync_audit (
    id TEXT PRIMARY KEY,
    actor_role TEXT NOT NULL,
    action_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    details TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Enable Row Level Security & Allow Public Demo Access via Anon Key
-- (For production, replace with authenticated JWT policies)
ALTER TABLE managers ENABLE ROW LEVEL SECURITY;
ALTER TABLE workers ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflow_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_leaves ENABLE ROW LEVEL SECURITY;
ALTER TABLE worker_leaves ENABLE ROW LEVEL SECURITY;
ALTER TABLE message_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE dataset_sync_audit ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Allow full demo access managers" ON managers;
DROP POLICY IF EXISTS "Allow full demo access workers" ON workers;
DROP POLICY IF EXISTS "Allow full demo access workflow_tasks" ON workflow_tasks;
DROP POLICY IF EXISTS "Allow full demo access manager_leaves" ON manager_leaves;
DROP POLICY IF EXISTS "Allow full demo access worker_leaves" ON worker_leaves;
DROP POLICY IF EXISTS "Allow full demo access message_logs" ON message_logs;
DROP POLICY IF EXISTS "Allow full demo access dataset_sync_audit" ON dataset_sync_audit;

CREATE POLICY "Allow full demo access managers" ON managers FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY "Allow full demo access workers" ON workers FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY "Allow full demo access workflow_tasks" ON workflow_tasks FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY "Allow full demo access manager_leaves" ON manager_leaves FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY "Allow full demo access worker_leaves" ON worker_leaves FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY "Allow full demo access message_logs" ON message_logs FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY "Allow full demo access dataset_sync_audit" ON dataset_sync_audit FOR ALL USING (true) WITH CHECK (true);

-- 8. Buffered High-Concurrency Atomic Metrics (YouTube-style Delta Counter)
CREATE TABLE IF NOT EXISTS system_metrics (
    metric_name TEXT PRIMARY KEY,
    counter_value BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

ALTER TABLE system_metrics ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Allow full demo access system_metrics" ON system_metrics;
CREATE POLICY "Allow full demo access system_metrics" ON system_metrics FOR ALL USING (true) WITH CHECK (true);

-- Atomic increment RPC: safely applies batched deltas (+N) without race conditions
CREATE OR REPLACE FUNCTION increment_metric(p_metric TEXT, p_delta BIGINT)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
BEGIN
    INSERT INTO system_metrics (metric_name, counter_value, updated_at)
    VALUES (p_metric, p_delta, NOW())
    ON CONFLICT (metric_name)
    DO UPDATE SET
        counter_value = system_metrics.counter_value + p_delta,
        updated_at = NOW();
END;
$$;

-- Grant table & function privileges for Supabase REST API (anon, authenticated, service_role)
GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
GRANT ALL ON ALL TABLES IN SCHEMA public TO anon, authenticated, service_role;
GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION increment_metric(TEXT, BIGINT) TO anon, authenticated, service_role;
