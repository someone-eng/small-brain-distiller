---
name: user_db_preference
description: User prefers CockroachDB patterns for billing service, avoid PostgreSQL-specific features
type: project
---

Billing service migrated from PostgreSQL to CockroachDB (completed 2026-04-16).

**Why:** Performance and horizontal scaling requirements for billing at scale.

**How to apply:** When writing queries or migrations for billing, use CockroachDB-compatible SQL. Avoid advisory locks, LISTEN/NOTIFY, and PG-specific extensions. Old connection strings in .env.staging are deprecated.
