-- Evolution API v2.3.7 creates Instance.token as varchar(255). Meta Cloud API
-- access tokens are longer than that, so /instance/create fails and Prisma
-- reports it as "Foreign key constraint violated on Setting_instanceId_fkey".
--
-- Run once after the first Evolution boot (Prisma creates the schema):
--   docker exec -i infer-evolution-postgres-1 psql -U evolution -d evolution < scripts/evolution_token_fix.sql
--
-- Re-run after `docker compose -f docker-compose.evolution.yml down -v`.
ALTER TABLE "Instance" ALTER COLUMN "token" TYPE TEXT;
