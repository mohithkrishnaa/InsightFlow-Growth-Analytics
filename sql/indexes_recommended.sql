-- ============================================================================
-- InsightFlow Recommended Performance Indexes (Optional Migration)
-- ============================================================================
-- Do NOT apply automatically; evaluate against Neon free-tier 0.5 GB cap.
-- Existing 11 indexes in sql/indexes.sql remain unchanged.
-- ============================================================================

-- 1. Speeds up Executive Overview daily trend range scans on app_events(timestamp)
--    and enables index-only scans for ('Signup', 'App Open') user counts.
CREATE INDEX IF NOT EXISTS idx_app_timestamp_event_user
    ON app_events (timestamp, event_name, user_id);

-- 2. Enables index-only scans for Funnel Analytics distinct user counts per event_name
--    across 674K+ rows without touching the heap.
CREATE INDEX IF NOT EXISTS idx_app_event_user
    ON app_events (event_name, user_id);

-- 3. Compact partial covering index (~6% of loan_events rows) for Marketing Attribution
--    and revenue queries that filter on approval_status = 'Disbursed'.
CREATE INDEX IF NOT EXISTS idx_loan_disbursed_cover
    ON loan_events (user_id)
    INCLUDE (loan_amount, interest_rate)
    WHERE approval_status = 'Disbursed';
