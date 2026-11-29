**LearnTrack Pro** is standardized on **PostgreSQL 19.0** (released November 2026, supported through November 2031\) as its sole persistence, binary vault, session, and asynchronous queue engine, deployed as a multi-tenant Python web platform with a **Streamlit** UI, **FastAPI** backend, **OAuth 2.1 / OIDC** authorization, and strict **one-process-per-container** isolation.

### **1\. Functional Requirements**

* **FR-1: Multi-Tenant Workspaces & Role-Based Access Control (RBAC)**  
  * Isolate corporate team tenants and personal single-learner workspaces within a shared deployment.  
  * Enforce four tenant-scoped roles: **Platform Admin** (global catalog and tenant lifecycle), **Tenant Admin** (OAuth2 domain mapping, base currency, cost centers, member roles), **Manager / Auditor** (team skill matrices, budget summaries, and audit package exports), and **Learner** (roadmap, transcripts, CPE claims, and evidence vault).  
* **FR-2: Learning Roadmap, Delivery & Multi-Currency Cost Tracking**  
  * Manage activities (exam, refresh, course, esi-course, blended-course, workshop, webinar, conference, book, assessment) across standardized states (planned, prepare, paid, it-happens-now, done, postponed, failed-rework, failed-abandon, abandon) and priorities (0-Urgent to 5-Abandon).  
  * Classify items by delivery method (Online Self-Paced, Adaptive Online Self-Paced, Online Instructor-Led, In-Person), proficiency level (Foundational, Intermediate, Advanced), knowledge area (Strategy, Compliance, Operations, AI, Security), and multi-course certificate pathways linked to Credly badges.  
  * Record costs in original currencies (PLN, EUR, USD), normalize totals into the tenant's base currency via PostgreSQL exchange-rate tables, and track funding attribution across employer budgets, subscriptions, personal funds, and trainer discounts.  
* **FR-3: External Transcript & Catalog Synchronization**  
  * Ingest public learning transcripts (such as Microsoft Learn) to import active and historical certifications (with credential numbers and earn/expiration dates), applied skills, learning paths, and completed modules (capturing durations in hours/minutes and module assessment pass dates).  
  * Parse uploaded PDF course catalogs to populate structured courseware, webinar series (such as Knowledge Vault, Security Briefings, and Think Tank), domain mappings, and Group A CPE credit values (0.5 to 40 CPEs).  
* **FR-4: CPE Compliance Engine & PostgreSQL Binary Audit Vault**  
  * Track 3-year member and 1-year associate recertification cycles, Annual Maintenance Fees (AMF), 90-day grace periods, and 6-month Group A excess credit rollovers.  
  * Enforce fractional increments (0.25 / 0.50), per-entry caps (including the 10-CPE cap on unique work-experience projects, self-study book/magazine/whitepaper caps, and 40-CPE single-activity maximum), duplicate submission blocks, and exclusions against retaking previously passed exams.  
  * Store all audit-supporting files (PDF viewing/completion certificates, transcripts, receipts) and structured $\leq 250$\-word project summaries directly in PostgreSQL with retention locks extending 12 months past cycle expiration.

### **2\. Non-Functional Requirements (PostgreSQL 19 Native Capabilities)**

#### **NFR-1: 100% PostgreSQL 19 Unified Data, Blob & Queue Engine**

* **Zero External S3 or Redis Dependencies:** Relational records, binary audit documents (BYTEA), encrypted OAuth2 user sessions, and background job queues reside exclusively in PostgreSQL 19\.  
* **Native lz4 TOAST \+ Auto-Scaled Asynchronous I/O (AIO):** Binary payloads live in a dedicated evidence\_blobs table separated from metadata (evidence\_files). PostgreSQL 19 applies lz4 TOAST compression by default and leverages its **auto-scaled Asynchronous I/O (AIO) subsystem** to prefetch and stream multi-megabyte PDF chunks with minimal CPU wait and zero Streamlit memory bloat.  
* **Single-Roundtrip Deduplication via ON CONFLICT DO SELECT:** File uploads and transcript syncs use PostgreSQL 19's INSERT ... ON CONFLICT DO SELECT ... RETURNING clause to return existing SHA-256 deduplicated blob\_ids or catalog records atomically without dummy DO UPDATE writes that cause WAL amplification and dead tuples.  
* **Online Bloat Reclamation via Core REPACK (CONCURRENTLY):** High-churn tables (background\_jobs and auth\_sessions) leverage **parallel index autovacuum** alongside scheduled PostgreSQL 19 REPACK (CONCURRENTLY) maintenance jobs to reclaim disk space online without locking reads or writes.  
* **Multi-Channel LISTEN / NOTIFY Queue:** Background jobs rely on FOR UPDATE SKIP LOCKED paired with PostgreSQL 19's high-throughput multi-channel LISTEN / NOTIFY subsystem for sub-millisecond worker wakeups across tenants.

#### **NFR-2: Multi-Tenancy, Time-Ordered Keys & Plan Stability**

* **Native uuidv7() Primary Keys:** Every table uses PostgreSQL's built-in uuidv7() generator (DEFAULT uuidv7()) instead of random UUIDv4, ensuring strictly time-ordered B-tree inserts, minimal index fragmentation, and high shared-buffer hit ratios on composite (tenant\_id, id) indexes.  
* **Database-Enforced Row-Level Security (RLS):** Every tenant-scoped table enables FORCE ROW LEVEL SECURITY bound to transaction-local SET LOCAL app.current\_tenant\_id.  
* **Skew-Resistant Query Plans:** Preload PostgreSQL 19's core pg\_plan\_advice and pg\_stash\_advice modules so composite tenant index scans remain locked and predictable even when an enterprise tenant holds 100,000+ transcript rows alongside 20-row personal tenants.

#### **NFR-3: End-to-End OAuth 2.1 / OIDC Security**

* **User Authentication (OIDC \+ PKCE):** Implement OAuth 2.1 Authorization Code Flow with PKCE for Microsoft Entra ID, Google Workspace, GitHub, and Okta. Access and Refresh tokens are AES-256-GCM encrypted and stored in a PostgreSQL UNLOGGED session table (auth\_sessions), exposing only an HttpOnly, Secure, SameSite=Lax session ID cookie to the browser.  
* **Database-Layer Auth Hardening:** Enforce scram-sha-256 (eliminating deprecated MD5) or PostgreSQL's native **OAuth 2.0 connection authentication** (oauth method in pg\_hba.conf via oauth\_validator\_libraries) for service-to-database credentials, plus RETURNING OLD.\*, NEW.\* triggers/queries to write tamper-evident JSON diffs into audit\_events.

#### **NFR-4: Python / Streamlit UI & Container Isolation**

* **Stateless Python 3.13 \+ Streamlit (\>=1.42) UI:** Streamlit acts strictly as a presentation client (st.navigation, st.data\_editor, Plotly), delegating all business logic, RBAC, and streaming downloads to FastAPI over internal HTTP to maintain \< 500 ms (p95) UI interactions.  
* **Strict Container-Per-Component Isolation:** Every runtime component runs in its own non-root (UID 10001), read-only (read\_only: true) OCI container segmented across frontend\_net, backend\_net (internal: true), and egress\_net.  
* **Incremental Binary-Aware Backups:** Enable PostgreSQL WAL summarization (summarize\_wal \= on) so the dedicated db-backup container executes fast block-level **incremental backups** (pg\_basebackup \--incremental \+ pg\_combinebackup) rather than re-copying gigabytes of unchanged BYTEA PDF certificates daily.

### **3\. Containerized System Architecture**

#### **Dedicated Container Inventory (9 Containers)**

| Container | Runtime Stack | Single Responsibility | Network Scope |
| :---- | :---- | :---- | :---- |
| reverse-proxy | Traefik v3.3 | TLS 1.3 termination, WAF headers, rate limiting, routing /\* (WSS) to streamlit-ui and /api/\* to backend-api | public, frontend\_net |
| streamlit-ui | Python 3.13 \+ Streamlit | Multipage web UI, inline roadmap grid editor, CPE/budget charts, OIDC redirect initiation (zero DB credentials) | frontend\_net |
| backend-api | Python 3.13 \+ FastAPI | OAuth2 PKCE callback, RBAC guard, CPE rule engine, streaming BYTEA file I/O, RLS transaction binding | frontend\_net, backend\_net |
| worker-sync | Python 3.13 \+ AsyncPG Worker | Consumes background\_jobs via PG 19 LISTEN/NOTIFY \+ SKIP LOCKED to sync MS Learn transcripts and parse PDF catalogs | backend\_net, egress\_net |
| scheduler | Python 3.13 \+ APScheduler | Enqueues periodic jobs (daily ECB/NBP FX sync, 90/60/30-day expiry alerts, weekly online REPACK (CONCURRENTLY)) | backend\_net |
| db-migrator | Python 3.13 \+ Alembic | Ephemeral startup job applying PostgreSQL 19 DDL, RLS policies, and pg\_stash\_advice rules before app containers start | backend\_net |
| pgbouncer | PgBouncer (transaction mode) | Multiplexes async connections from API, worker, and scheduler while preserving transaction-scoped SET LOCAL RLS state | backend\_net |
| postgres-db | **PostgreSQL 19.0** (postgres:19.0-alpine) | Unified ACID store: relational tables, lz4 TOAST BYTEA blobs, UNLOGGED OAuth sessions, and SKIP LOCKED queues | backend\_net |
| db-backup | PG 19 Client (pg\_basebackup) | Runs scheduled encrypted full \+ block-level \--incremental backups and WAL archiving (pg\_receivewal) to backup volume | backend\_net |

#### **Architecture & Data Flow Diagram**

Plaintext  
                        \[ User Browser (HTTPS / WSS) \]  
                                      \|  
                                      v  
\+-----------------------------------------------------------------------------+  
\| \[1. reverse-proxy\]  Traefik v3 (TLS 1.3, Rate Limiting, Security Headers)   \|  
\+----------------------+-------------------------------------+----------------+  
                       \| (/\* WebSockets)                     \| (/api/v1/\*, /auth/\*)  
                       v                                     v  
\+--------------------------------------+   \+----------------------------------+  
\| \[2. streamlit-ui\]                    \|   \| \[External OAuth 2.1 / OIDC IdP\]  \|  
\| \- Stateless Python/Streamlit Web UI  \|   \| \- Entra ID / Google / Okta       \|  
\+----------------------+---------------+   \+-----------------+----------------+  
                       \| Internal HTTP (Session Cookie/Token)\| (OIDC \+ PKCE)  
                       v                                     v  
\+-----------------------------------------------------------------------------+  
\| \[3. backend-api\]  FastAPI \+ Pydantic v2 \+ SQLAlchemy 2.0 (asyncpg)          \|  
\| \- OAuth2 Token Vaulting & RBAC         \- CPE Cap, Share & Rollover Engine   \|  
\| \- Streaming BYTEA Upload/Download      \- Enqueues Jobs into PostgreSQL 19   \|  
\+-------------------------------------+---------------------------------------+  
                                      \|  
         \+----------------------------+----------------------------+  
         \|                            \|                            \|  
         v                            v                            v  
\+--------------------+   \+-------------------------+   \+----------------------+  
\| \[4. worker-sync\]   \|   \| \[7. pgbouncer\]          \|   \| \[5. scheduler\]       \|  
\| \- MS Learn Sync    \|--\>\| \- Transaction Pooling   \|\<--\| \- FX & Expiry Crons  \|  
\| \- PDF Catalog Parse\|   \| \- Preserves SET LOCAL   \|   \| \- Triggers Online    \|  
\+--------------------+   \+------------+------------+   \|   REPACK CONCURRENTLY\|  
                                      \|                \+----------------------+  
         \+----------------------------+----------------------------+  
         \|                            \|                            \|  
         v                            v                            v  
\+--------------------+   \+-------------------------+   \+----------------------+  
\| \[6. db-migrator\]   \|--\>\| \[8. postgres-db (PG 19)\]\|\<--\| \[9. db-backup\]       \|  
\| \- Ephemeral Init   \|   \| \- uuidv7() \+ Force RLS  \|   \| \- Block Incremental  \|  
\|   Alembic \+ RLS    \|   \| \- Default lz4 BYTEA     \|   \|   pg\_basebackup \+    \|  
\+--------------------+   \| \- Auto-Scaled Async I/O \|   \|   Encrypted WAL      \|  
                         \| \- ON CONFLICT DO SELECT \|   \+----------------------+  
                         \+-------------------------+

### **4\. PostgreSQL 19 Unified Schema & Modern SQL Patterns**

PostgreSQL 19 features simplify application code while keeping binary storage, audit trails, and multi-tenant isolation inside the database engine:

SQL  
\-- 1\. Core Tenant-Scoped Table using PG 18/19 native uuidv7() & Virtual Generated Columns  
CREATE TABLE learning\_activities (  
    id                UUID PRIMARY KEY DEFAULT uuidv7(),  
    tenant\_id         UUID NOT NULL REFERENCES tenants(id),  
    user\_id           UUID NOT NULL REFERENCES users(id),  
    code              VARCHAR(64) NOT NULL,  
    title             TEXT NOT NULL,  
    activity\_type     VARCHAR(32) NOT NULL,  
    delivery\_method   VARCHAR(64),  
    status            VARCHAR(32) NOT NULL DEFAULT 'planned',  
    priority          SMALLINT NOT NULL DEFAULT 2,  
    duration\_minutes  INTEGER CHECK (duration\_minutes \>= 0),  
    \-- Zero-disk-overhead virtual column (default in PG 18/19)  
    baseline\_cpe      NUMERIC(5,2) GENERATED ALWAYS AS (  
                          ROUND((COALESCE(duration\_minutes, 0) / 60.0) \* 4, 0) / 4.0  
                      ) VIRTUAL,  
    cost\_amount       NUMERIC(12,2),  
    cost\_currency     CHAR(3) DEFAULT 'PLN',  
    funding\_source    TEXT,  
    start\_date        DATE,  
    end\_date          DATE,  
    exam\_date         DATE,  
    replaces\_id       UUID REFERENCES learning\_activities(id),  
    created\_at        TIMESTAMPTZ NOT NULL DEFAULT now()  
);

CREATE INDEX idx\_activities\_tenant\_id ON learning\_activities (tenant\_id, id);

ALTER TABLE learning\_activities ENABLE ROW LEVEL SECURITY;  
ALTER TABLE learning\_activities FORCE ROW LEVEL SECURITY;  
CREATE POLICY tenant\_isolation\_policy ON learning\_activities  
    USING (tenant\_id \= current\_setting('app.current\_tenant\_id', true)::uuid)  
    WITH CHECK (tenant\_id \= current\_setting('app.current\_tenant\_id', true)::uuid);

\-- 2\. Binary Vault Split (Metadata vs. Default LZ4-Compressed TOAST BYTEA)  
CREATE TABLE evidence\_blobs (  
    id           UUID PRIMARY KEY DEFAULT uuidv7(),  
    tenant\_id    UUID NOT NULL REFERENCES tenants(id),  
    sha256\_hash  CHAR(64) NOT NULL,  
    payload      BYTEA NOT NULL STORAGE EXTENDED, \-- Default LZ4 compressed in PG 19  
    UNIQUE (tenant\_id, sha256\_hash)  
);

ALTER TABLE evidence\_blobs ENABLE ROW LEVEL SECURITY;  
ALTER TABLE evidence\_blobs FORCE ROW LEVEL SECURITY;  
CREATE POLICY blob\_tenant\_isolation ON evidence\_blobs  
    USING (tenant\_id \= current\_setting('app.current\_tenant\_id', true)::uuid);

\-- 3\. PG 19 Atomic Deduplicated Blob Upsert (Zero dead tuples on conflict\!)  
INSERT INTO evidence\_blobs (tenant\_id, sha256\_hash, payload)  
VALUES (\$1, \$2, \$3)  
ON CONFLICT (tenant\_id, sha256\_hash) DO SELECT  
RETURNING id;

\-- 4\. PG 18/19 Single-Statement Audit Diff Capture via RETURNING OLD / NEW  
UPDATE cpe\_allocations  
SET credits \= \$1, audit\_status \= \$2  
WHERE id \= \$3  
RETURNING id, to\_jsonb(OLD) AS before\_state, to\_jsonb(NEW) AS after\_state;

### **5\. Reference Container Topology (docker-compose.yml for PostgreSQL 19\)**

Note that official PostgreSQL 18+ and **19** container images mount persistent storage at /var/lib/postgresql (storing versioned cluster data in /var/lib/postgresql/19/docker) to support clean in-place pg\_upgrade \--link lifecycles:

YAML  
services:  
  reverse-proxy:  
    image: traefik:v3.3  
    ports: \["443:443", "80:80"\]  
    read\_only: true  
    networks: \[frontend\_net\]  
    depends\_on: \[streamlit-ui, backend-api\]

  streamlit-ui:  
    build: ./containers/streamlit-ui  
    user: "10001:10001"  
    read\_only: true  
    tmpfs: \["/tmp"\]  
    environment:  
      API\_INTERNAL\_URL: "http\://backend-api:8000"  
    networks: \[frontend\_net\]  
    depends\_on:  
      backend-api:  
        condition: service\_healthy

  backend-api:  
    build: ./containers/backend-api  
    user: "10001:10001"  
    read\_only: true  
    tmpfs: \["/tmp"\]  
    environment:  
      DATABASE\_URL: "postgresql+asyncpg://app\_user:\${DB\_PASS}@pgbouncer:6432/learntrack"  
      OIDC\_ISSUER\_URL: "\${OIDC\_ISSUER\_URL}"  
      OIDC\_CLIENT\_ID: "\${OIDC\_CLIENT\_ID}"  
      OIDC\_CLIENT\_SECRET: "\${OIDC\_CLIENT\_SECRET}"  
      SESSION\_ENCRYPTION\_KEY: "\${SESSION\_ENC\_KEY}"  
    networks: \[frontend\_net, backend\_net\]  
    depends\_on:  
      db-migrator:  
        condition: service\_completed\_successfully  
      pgbouncer:  
        condition: service\_healthy

  worker-sync:  
    build: ./containers/worker-sync  
    user: "10001:10001"  
    read\_only: true  
    tmpfs: \["/tmp"\]  
    environment:  
      \# Direct PG 19 connection for multi-channel LISTEN/NOTIFY; pooled for writes  
      DIRECT\_DATABASE\_URL: "postgresql://app\_user:\${DB\_PASS}@postgres-db:5432/learntrack"  
      POOL\_DATABASE\_URL: "postgresql+asyncpg://app\_user:\${DB\_PASS}@pgbouncer:6432/learntrack"  
    networks: \[backend\_net, egress\_net\]  
    depends\_on:  
      db-migrator:  
        condition: service\_completed\_successfully

  scheduler:  
    build: ./containers/scheduler  
    user: "10001:10001"  
    read\_only: true  
    tmpfs: \["/tmp"\]  
    environment:  
      DATABASE\_URL: "postgresql+asyncpg://app\_user:\${DB\_PASS}@pgbouncer:6432/learntrack"  
      DIRECT\_MAINTENANCE\_URL: "postgresql://maint\_user:\${MAINT\_PASS}@postgres-db:5432/learntrack"  
    networks: \[backend\_net\]  
    depends\_on:  
      db-migrator:  
        condition: service\_completed\_successfully

  db-migrator:  
    build: ./containers/db-migrator  
    user: "10001:10001"  
    read\_only: true  
    tmpfs: \["/tmp"\]  
    environment:  
      DATABASE\_URL: "postgresql://migrator\_admin:\${MIGRATOR\_PASS}@postgres-db:5432/learntrack"  
    networks: \[backend\_net\]  
    depends\_on:  
      postgres-db:  
        condition: service\_healthy

  pgbouncer:  
    image: edoburu/pgbouncer:latest  
    environment:  
      DATABASE\_URL: "postgres://app\_user:\${DB\_PASS}@postgres-db:5432/learntrack"  
      AUTH\_TYPE: "scram-sha-256"  
      POOL\_MODE: "transaction"  
      MAX\_CLIENT\_CONN: "500"  
      DEFAULT\_POOL\_SIZE: "30"  
    networks: \[backend\_net\]  
    depends\_on:  
      postgres-db:  
        condition: service\_healthy

  postgres-db:  
    image: postgres:19.0-alpine  
    command:  
      \- "postgres"  
      \- "-c"  
      \- "shared\_preload\_libraries=pg\_stash\_advice"  
      \- "-c"  
      \- "wal\_level=replica"  
      \- "-c"  
      \- "summarize\_wal=on"  
      \- "-c"  
      \- "password\_encryption=scram-sha-256"  
    environment:  
      POSTGRES\_DB: "learntrack"  
      POSTGRES\_USER: "migrator\_admin"  
      POSTGRES\_PASSWORD: "\${MIGRATOR\_PASS}"  
      POSTGRES\_INITDB\_ARGS: "--data-checksums \--auth-host=scram-sha-256"  
    volumes:  
      \# PG 18+/19 versioned cluster layout (/var/lib/postgresql/19/docker)  
      \- pg\_data:/var/lib/postgresql  
    networks: \[backend\_net\]  
    healthcheck:  
      test: \["CMD-SHELL", "pg\_isready \-U migrator\_admin \-d learntrack"\]  
      interval: 5s  
      timeout: 3s  
      retries: 5

  db-backup:  
    build: ./containers/db-backup  
    user: "10001:10001"  
    read\_only: true  
    tmpfs: \["/tmp"\]  
    environment:  
      PGHOST: "postgres-db"  
      PGUSER: "backup\_replicator"  
      PGPASSWORD: "\${BACKUP\_PASS}"  
      BACKUP\_ENCRYPTION\_KEY: "\${BACKUP\_ENC\_KEY}"  
    volumes:  
      \- pg\_backups:/backups  
    networks: \[backend\_net\]  
    depends\_on:  
      postgres-db:  
        condition: service\_healthy

networks:  
  frontend\_net: {}  
  backend\_net:  
    internal: true  
  egress\_net: {}

volumes:  
  pg\_data: {}  
  pg\_backups: {}

