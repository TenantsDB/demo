#!/usr/bin/env python3
"""
TenantsDB - Multi-Tenant Demo (v2, current API)
===============================================
One API. Four engines. Five tenants. Twenty isolated databases.

Requirements: none to install by hand. The script checks its own
dependencies on startup and installs anything missing for your Python.

Usage:
  TDB_API_KEY=tdb_sk_...  python demo_v2.py

Any API key from your account works (the one from signup is fine).
The demo creates its own throwaway project, runs everything inside it,
and deletes the whole project at the end. Your own projects are untouched.
Runs on the free tier: 5 tenants (free limit). TDB_TENANTS to change.
"""

import os
import sys
import ssl
import time
import random
import string
from urllib.parse import urlsplit, unquote

# ── Dependency bootstrap ─────────────────────────────────────────────────────
# Ensures the right wheels for THIS interpreter/arch (Apple Silicon included).
def _ensure_deps():
    import importlib, subprocess
    need = {
        "requests": "requests",
        "psycopg2": "psycopg2-binary",
        "pymysql": "pymysql",
        "pymongo": "pymongo",
        "redis": "redis",
    }
    missing = []
    for mod, pkg in need.items():
        try:
            importlib.import_module(mod)
        except Exception:
            missing.append(pkg)
    if not missing:
        return
    print(f"Installing dependencies for this Python: {', '.join(missing)}")
    # --force-reinstall + --no-cache-dir guarantees a wheel matching THIS
    # interpreter's architecture, fixing an x86_64 wheel left over on an
    # arm64 (Apple Silicon) machine where the import fails with an
    # "incompatible architecture" error.
    rc = subprocess.call([sys.executable, "-m", "pip", "install",
                          "--force-reinstall", "--no-cache-dir",
                          "--quiet", *missing])
    if rc != 0:
        sys.exit("Could not install dependencies. Run manually:\n"
                 f"  {sys.executable} -m pip install {' '.join(missing)}")
    for mod in list(sys.modules):
        if mod.split(".")[0] in need:
            del sys.modules[mod]

_ensure_deps()
import requests

# ── Config ───────────────────────────────────────────────────────────────────

API_URL = "https://api.tenantsdb.com"
API_KEY = os.environ.get("TDB_API_KEY", "")
if not API_KEY:
    sys.exit("TDB_API_KEY environment variable required.\n"
             "Usage: TDB_API_KEY=tdb_sk_... python demo_v2.py")
HEADERS = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}
DEMO_PROJECT_ID = ""

TENANT_COUNT = int(os.environ.get("TDB_TENANTS", "5"))  # free tier: 5

# ── Naming ───────────────────────────────────────────────────────────────────

RUN_ID = ''.join(random.choices(string.ascii_lowercase + string.digits, k=3))

BP_PG    = f"fintech_{RUN_ID}"
BP_MYSQL = f"orders_{RUN_ID}"
BP_MONGO = f"catalog_{RUN_ID}"
BP_REDIS = f"cache_{RUN_ID}"
ALL_BLUEPRINTS = [(BP_PG, "PostgreSQL"), (BP_MYSQL, "MySQL"),
                  (BP_MONGO, "MongoDB"), (BP_REDIS, "Redis")]

TENANTS = [f"t{RUN_ID}_{i:02d}" for i in range(1, TENANT_COUNT + 1)]

# per-tenant, per-blueprint connection strings, captured at tenant creation
CONNS = {}   # CONNS[tenant_id][blueprint] = connection_string

# ── Formatting ───────────────────────────────────────────────────────────────

BOLD = "\033[1m"; DIM = "\033[2m"; RST = "\033[0m"
OK = "\033[92m"; FAILC = "\033[91m"; CYAN = "\033[96m"

def header(text):
    print(f"\n{BOLD}{CYAN}━━ {text} " + "━" * max(0, 58 - len(text)) + RST)

def section(text):
    print(f"\n  {BOLD}{text}{RST}")

def arrow(text, elapsed=None):
    t = f" {DIM}({elapsed:.1f}s){RST}" if elapsed is not None else ""
    print(f"    → {text}{t}")

def check(text):
    print(f"    {OK}✓{RST} {text}")

def fail(text):
    print(f"    {FAILC}✗{RST} {text}")

def dim(text):
    print(f"    {DIM}{text}{RST}")

# ── API helpers ──────────────────────────────────────────────────────────────

def api(method, path, body=None, timeout=60):
    r = requests.request(method, f"{API_URL}{path}", headers=HEADERS,
                         json=body, timeout=timeout)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {"error": r.text}

def must(status, resp, what):
    if status not in (200, 201):
        fail(f"{what}: HTTP {status}: {resp.get('error', resp)}")
        raise RuntimeError(what)
    return resp

def create_demo_project():
    """Create a throwaway project; switch all further calls to its admin key."""
    global HEADERS, DEMO_PROJECT_ID
    st, resp = api("POST", "/projects", {"name": f"demo_{RUN_ID}"})
    must(st, resp, "create demo project")
    DEMO_PROJECT_ID = resp["project_id"]
    HEADERS = {"Authorization": f"Bearer {resp['api_key']}",
               "Content-Type": "application/json"}
    return DEMO_PROJECT_ID

# ── Wire helpers (parse connection strings returned by the API) ──────────────

def parse_uri(uri):
    u = urlsplit(uri)
    return {
        "user": unquote(u.username or ""),
        "password": unquote(u.password or ""),
        "host": u.hostname,
        "port": u.port,
        "db": (u.path or "/").lstrip("/"),
    }

def pg_exec(conn_str, query, fetch=True):
    import psycopg2
    conn = psycopg2.connect(conn_str)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(query)
    rows = cur.fetchall() if fetch else None
    cur.close(); conn.close()
    return rows

def mysql_exec(conn_str, query, fetch=True):
    import pymysql
    p = parse_uri(conn_str)
    ctx = ssl.create_default_context()
    conn = pymysql.connect(host=p["host"], port=p["port"] or 3306,
                           user=p["user"], password=p["password"],
                           database=p["db"], ssl=ctx,
                           connect_timeout=10, read_timeout=30, write_timeout=30,
                           autocommit=True)
    cur = conn.cursor()
    cur.execute(query)
    rows = cur.fetchall() if fetch else None
    cur.close(); conn.close()
    return rows

def mongo_client(conn_str):
    from pymongo import MongoClient
    return MongoClient(conn_str, serverSelectionTimeoutMS=10000)

def redis_client(conn_str):
    import redis as redislib
    return redislib.from_url(conn_str, socket_timeout=10)

def timed(fn, *a, **kw):
    t0 = time.time()
    out = fn(*a, **kw)
    return out, time.time() - t0

# ── Steps ────────────────────────────────────────────────────────────────────

def step_workspaces():
    header("1 · Workspaces + Schema")
    for bp, db in ALL_BLUEPRINTS:
        st, resp = api("POST", "/workspaces",
                       {"name": bp, "database": db, "mode": "tenant"})
        must(st, resp, f"create workspace {bp}")
        check(f"workspace {bp} ({db})")

    section("Schema (DDL runs in the workspace, becomes a blueprint version)")
    st, resp = api("POST", f"/workspaces/{BP_PG}/queries", {"query":
        "CREATE TABLE accounts (id SERIAL PRIMARY KEY, name TEXT NOT NULL, "
        "email TEXT NOT NULL, status TEXT NOT NULL, balance INT NOT NULL)"})
    must(st, resp, "pg schema")
    check(f"{BP_PG}: accounts table  (blueprint v{resp.get('version','?')})")

    st, resp = api("POST", f"/workspaces/{BP_MYSQL}/queries", {"query":
        "CREATE TABLE orders (id INT AUTO_INCREMENT PRIMARY KEY, "
        "sku VARCHAR(64) NOT NULL, qty INT NOT NULL, total INT NOT NULL)"})
    must(st, resp, "mysql schema")
    check(f"{BP_MYSQL}: orders table  (blueprint v{resp.get('version','?')})")

    st, resp = api("POST", f"/workspaces/{BP_MONGO}/queries",
                   {"query": 'db.createCollection("products")'})
    must(st, resp, "mongo schema")
    check(f"{BP_MONGO}: products collection  (blueprint v{resp.get('version','?')})")

    check(f"{BP_REDIS}: schemaless, blueprint ready")

def step_tenants():
    header(f"2 · Provision {TENANT_COUNT} tenants × 4 engines")
    dim("One API call per tenant creates all four databases together.")
    for tid in TENANTS:
        body = {"tenant_id": tid, "databases": [
            {"blueprint": bp, "isolation_level": 1} for bp, _ in ALL_BLUEPRINTS
        ]}
        (st, resp), el = timed(api, "POST", "/tenants", body)
        must(st, resp, f"create tenant {tid}")
        CONNS[tid] = {}
        for d in resp.get("databases", []):
            CONNS[tid][d["blueprint"]] = d["connection"]["connection_string"]
        arrow(f"{tid}: 4 isolated databases, 4 unique credentials", el)
    check(f"{TENANT_COUNT * 4} databases provisioned, each with its own password")

def step_data_and_isolation():
    header("3 · Different data per tenant, then prove isolation")
    dim("Tenant N gets N rows/keys. If counts come back exact, no data bleed.")

    section("PostgreSQL")
    for i, tid in enumerate(TENANTS, 1):
        cs = CONNS[tid][BP_PG]
        for r in range(i):
            pg_exec(cs, f"INSERT INTO accounts (name,email,status,balance) "
                        f"VALUES ('user{r}','user{r}@{tid}.demo','active',{1000*(r+1)})",
                    fetch=False)
    ok = True
    for i, tid in enumerate(TENANTS, 1):
        n = pg_exec(CONNS[tid][BP_PG], "SELECT count(*) FROM accounts")[0][0]
        ok &= (n == i)
    check("row counts exact per tenant") if ok else fail("count mismatch")

    section("MySQL")
    for i, tid in enumerate(TENANTS, 1):
        cs = CONNS[tid][BP_MYSQL]
        for r in range(i):
            mysql_exec(cs, f"INSERT INTO orders (sku,qty,total) "
                           f"VALUES ('SKU-{tid}-{r}',{r+1},{500*(r+1)})", fetch=False)
    ok = True
    for i, tid in enumerate(TENANTS, 1):
        n = mysql_exec(CONNS[tid][BP_MYSQL], "SELECT count(*) FROM orders")[0][0]
        ok &= (n == i)
    check("row counts exact per tenant") if ok else fail("count mismatch")

    section("MongoDB")
    for i, tid in enumerate(TENANTS, 1):
        p = parse_uri(CONNS[tid][BP_MONGO])
        cli = mongo_client(CONNS[tid][BP_MONGO])
        col = cli[p["db"]]["products"]
        col.insert_many([{"sku": f"P-{tid}-{r}", "price": 10 * (r + 1)} for r in range(i)])
        cli.close()
    ok = True
    for i, tid in enumerate(TENANTS, 1):
        p = parse_uri(CONNS[tid][BP_MONGO])
        cli = mongo_client(CONNS[tid][BP_MONGO])
        n = cli[p["db"]]["products"].count_documents({})
        cli.close()
        ok &= (n == i)
    check("document counts exact per tenant") if ok else fail("count mismatch")

    section("Redis")
    for i, tid in enumerate(TENANTS, 1):
        c = redis_client(CONNS[tid][BP_REDIS])
        for r in range(i):
            c.set(f"session:{r}", f"data-{tid}-{r}")
        c.close()
    ok = True
    for i, tid in enumerate(TENANTS, 1):
        c = redis_client(CONNS[tid][BP_REDIS])
        ok &= (c.dbsize() == i)
        c.close()
    check("key counts exact per tenant") if ok else fail("count mismatch")

    section("Cross-tenant access with the wrong credential")
    dim("Every tenant has its own password. Use tenant 1's password against")
    dim("tenant 2's database. The proxy must refuse at the handshake.")
    t1, t2 = TENANTS[0], TENANTS[1]
    p1 = parse_uri(CONNS[t1][BP_PG])
    wrong = (f"postgresql://{p1['user']}:{p1['password']}"
             f"@{p1['host']}:{p1['port']}/{BP_PG}__{t2}?sslmode=require")
    try:
        pg_exec(wrong, "SELECT 1")
        fail("cross-tenant connection was ACCEPTED (this is a bug)")
        return False
    except Exception as e:
        check(f"rejected at handshake: {str(e).strip().splitlines()[0][:70]}")
    return True

def step_ddl_block():
    header("4 · DDL is blocked on tenant connections")
    dim("Schema changes must come from the workspace. No app bug can drift a tenant.")
    try:
        pg_exec(CONNS[TENANTS[0]][BP_PG], "CREATE TABLE should_fail (id INT)", fetch=False)
        fail("DDL was allowed on a tenant (this is a bug)")
        return False
    except Exception as e:
        check(f"refused: {str(e).strip().splitlines()[0][:70]}")
    return True

def step_migration():
    header("5 · One schema change, deployed to every tenant")
    st, resp = api("POST", f"/workspaces/{BP_PG}/queries",
                   {"query": "ALTER TABLE accounts ADD COLUMN risk_score INT DEFAULT 0"})
    must(st, resp, "alter in workspace")
    check(f"workspace change captured as blueprint v{resp.get('version','?')}")

    st, resp = api("POST", "/deployments", {"blueprint_name": BP_PG})
    must(st, resp, "start deployment")
    job = resp["deployment"]["job_id"]
    arrow(f"deployment job {job} running across {TENANT_COUNT} tenants")

    t0 = time.time()
    while True:
        st, resp = api("GET", f"/deployments/{job}")
        must(st, resp, "poll deployment")
        if resp["status"] in ("completed", "failed"):
            break
        if time.time() - t0 > 180:
            fail("deployment did not finish in 180s")
            return False
        time.sleep(1)
    if resp["status"] != "completed" or resp.get("failed_tenants", 0):
        fail(f"deployment status={resp['status']} failed={resp.get('failed_tenants')}")
        return False
    check(f"deployed to {resp['completed_tenants']}/{resp['total_tenants']} tenants "
          f"in {time.time()-t0:.1f}s")

    rows = pg_exec(CONNS[TENANTS[-1]][BP_PG],
                   "SELECT risk_score FROM accounts LIMIT 1")
    check(f"new column live on tenant {TENANTS[-1]} (risk_score={rows[0][0]})")
    return True

def cleanup():
    header("6 · Cleanup")
    if not DEMO_PROJECT_ID:
        dim("nothing to clean")
        return
    st, resp = api("DELETE", f"/projects/{DEMO_PROJECT_ID}")
    if st == 200:
        check(f"demo project {DEMO_PROJECT_ID} deleted with everything in it")
        return
    fail(f"project delete failed (HTTP {st}); removing resources one by one")
    for tid in TENANTS:
        api("DELETE", f"/tenants/{tid}?hard=true")
    for bp, _ in ALL_BLUEPRINTS:
        api("DELETE", f"/workspaces/{bp}")
    dim(f"if anything remains, delete project demo_{RUN_ID} in the dashboard")

# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    print(f"\n{BOLD}TenantsDB Demo{RST}")
    print(f"{DIM}One API. Four engines. {TENANT_COUNT} tenants. Full isolation.{RST}")

    pid = create_demo_project()
    print(f"{DIM}Demo project: demo_{RUN_ID} ({pid}) — created now, deleted at the end{RST}")

    passed = True
    t_start = time.time()
    try:
        step_workspaces()
        step_tenants()
        passed &= step_data_and_isolation()
        passed &= step_ddl_block()
        passed &= step_migration()
    except Exception as e:
        passed = False
        fail(f"aborted: {e}")
    finally:
        try:
            cleanup()
        except Exception as e:
            fail(f"cleanup issue: {e} (rerun cleanup or remove t{RUN_ID}_* in dashboard)")

    total = time.time() - t_start
    header("Results")
    if passed:
        n = TENANT_COUNT * 4
        bw = 56
        def line(t=""):
            return f"    {CYAN}║{RST}  {t}{' ' * max(0, bw - 2 - len(t))}{CYAN}║{RST}"
        print(f"    {CYAN}╔{'═'*bw}╗{RST}")
        print(line())
        print(line(f"{n} isolated databases across 4 engines in {total:.0f}s."))
        print(line())
        print(line("Provisioning, per-tenant credentials, isolation,"))
        print(line("DDL protection, fleet-wide schema migration:"))
        print(line("all demonstrated live, then cleaned up."))
        print(line())
        print(f"    {CYAN}╚{'═'*bw}╝{RST}")
        dim("Docs: docs.tenantsdb.com   ·   Dashboard: tenantsdb.com")
    else:
        fail(f"Some checks failed. Total time {total:.0f}s. See output above.")
        sys.exit(1)

if __name__ == "__main__":
    main()
