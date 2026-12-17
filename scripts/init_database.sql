\set ON_ERROR_STOP on

\if :{?database_name}
\else
\set database_name evalforge
\endif

-- CREATE DATABASE has no IF NOT EXISTS form. Generate the statement only when
-- the requested database is absent so this script is safe to run repeatedly.
SELECT format('CREATE DATABASE %I OWNER evalforge_owner', :'database_name')
WHERE NOT EXISTS (
    SELECT FROM pg_database WHERE datname = :'database_name'
) \gexec

\connect :database_name

SET ROLE evalforge_owner;

REVOKE CONNECT, CREATE, TEMPORARY
    ON DATABASE :"database_name" FROM PUBLIC;
GRANT CONNECT
    ON DATABASE :"database_name"
    TO evalforge_provisioner, evalforge_migrator, evalforge_app,
       evalforge_run_claim_owner, evalforge_worker;

CREATE SCHEMA IF NOT EXISTS evalforge AUTHORIZATION evalforge_owner;
REVOKE ALL ON SCHEMA evalforge FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

GRANT USAGE ON SCHEMA evalforge TO evalforge_app;
GRANT USAGE ON SCHEMA evalforge TO evalforge_run_claim_owner, evalforge_worker;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON ALL TABLES IN SCHEMA evalforge TO evalforge_app;
GRANT USAGE, SELECT
    ON ALL SEQUENCES IN SCHEMA evalforge TO evalforge_app;

ALTER DEFAULT PRIVILEGES FOR ROLE evalforge_owner IN SCHEMA evalforge
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO evalforge_app;
ALTER DEFAULT PRIVILEGES FOR ROLE evalforge_owner IN SCHEMA evalforge
    GRANT USAGE, SELECT ON SEQUENCES TO evalforge_app;

ALTER DATABASE :"database_name" SET search_path = evalforge, public;

RESET ROLE;
