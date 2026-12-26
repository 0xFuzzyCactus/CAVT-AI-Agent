\set ON_ERROR_STOP on
\getenv app_password CAVT_DB_PASSWORD
SELECT 'CREATE DATABASE cavt' WHERE NOT EXISTS (
    SELECT FROM pg_database WHERE datname = 'cavt'
) \gexec
\connect cavt
CREATE EXTENSION IF NOT EXISTS vector;

SELECT NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'cavt_app') AS create_role \gset
\if :create_role
    CREATE ROLE cavt_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_password';
\endif
GRANT CONNECT ON DATABASE cavt TO cavt_app;
GRANT USAGE ON SCHEMA public TO cavt_app;
