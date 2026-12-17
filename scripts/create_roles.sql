\set ON_ERROR_STOP on

-- Run this script as a PostgreSQL superuser. Passwords are assigned separately
-- with psql's \password command so plaintext secrets never enter this file.
DO $roles$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'evalforge_owner') THEN
        CREATE ROLE evalforge_owner NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'evalforge_provisioner') THEN
        CREATE ROLE evalforge_provisioner LOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'evalforge_migrator') THEN
        CREATE ROLE evalforge_migrator LOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'evalforge_app') THEN
        CREATE ROLE evalforge_app LOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'evalforge_run_claim_owner') THEN
        CREATE ROLE evalforge_run_claim_owner NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'evalforge_worker') THEN
        CREATE ROLE evalforge_worker LOGIN;
    END IF;
END
$roles$;

ALTER ROLE evalforge_owner
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE evalforge_provisioner
    LOGIN NOSUPERUSER CREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE evalforge_migrator
    LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE evalforge_app
    LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE evalforge_run_claim_owner
    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE evalforge_worker
    LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;

GRANT evalforge_owner TO evalforge_provisioner;
GRANT evalforge_owner TO evalforge_migrator;
GRANT evalforge_run_claim_owner TO evalforge_owner;
