CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pg_trgm;

DO $$
BEGIN
    RAISE NOTICE 'DataAgent-Cleaner database initialized successfully.';
END $$;
