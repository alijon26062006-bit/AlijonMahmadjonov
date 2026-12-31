-- Итоги без тесного предела: было до триллиона.
ALTER TABLE revisions ALTER COLUMN total TYPE NUMERIC(20,2);
ALTER TABLE revision_users ALTER COLUMN total TYPE NUMERIC(20,2);
ALTER TABLE operations ALTER COLUMN amount TYPE NUMERIC(20,2), ALTER COLUMN total_before TYPE NUMERIC(20,2), ALTER COLUMN total_after TYPE NUMERIC(20,2);
