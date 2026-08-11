# TenantsDB demo

One Python file. Four database engines. Isolated tenants, provisioned and torn down in about a minute.

The demo runs against the live [TenantsDB](https://tenantsdb.com) API using your own account. It creates a throwaway project, provisions tenants across PostgreSQL, MySQL, MongoDB and Redis, proves isolation with real queries, and deletes everything it created when it finishes.

## Run it

**1. Get an API key.** Sign up at [app.tenantsdb.com](https://app.tenantsdb.com/#/signup), then generate a key from the dashboard (API Keys → Generate key). Any key from your account works. The free tier is enough.

**2. Run the demo.**

```bash
git clone https://github.com/TenantsDB/demo.git
cd demo
TDB_API_KEY=tdb_sk_your_key python demo.py
```

Python 3.8 or newer. Dependencies (`requests`, `psycopg2-binary`, `pymysql`, `pymongo`, `redis`) install themselves on first run if they are missing.

## What it does

| Step | What you see |
| --- | --- |
| Workspaces and schema | Four workspaces created, one per engine. DDL runs in the workspace and is captured as a versioned blueprint. |
| Provisioning | Five tenants, each with four isolated databases. One API call per tenant. Every tenant gets its own credentials. |
| Isolation | Each tenant is given a different number of rows, then queried back. Counts come out exact: no data bleed. |
| Cross-tenant check | Tenant A's credential is used against tenant B's database. The proxy refuses at the handshake, before any query runs. |
| DDL protection | `CREATE TABLE` on a tenant connection is refused. Schema changes only come from the workspace, so tenants cannot drift. |
| Fleet migration | One `ALTER TABLE` in the workspace, deployed to all five tenants in a single call. |
| Cleanup | The throwaway project is deleted with everything inside it. Your own projects are untouched. |

Twenty isolated databases, created and removed, with no infrastructure work on your side.

## Options

| Variable | Default | Description |
| --- | --- | --- |
| `TDB_API_KEY` | required | Your API key. |
| `TDB_TENANTS` | `5` | Tenants to create. The free tier allows 5. |

## Notes

No credentials are stored in this repository. The key stays in your shell environment and belongs to your account.

If the demo is interrupted, the throwaway project may survive. It is named `demo_xxx` and can be deleted from the dashboard.

Docs: [docs.tenantsdb.com](https://docs.tenantsdb.com) · Questions: bl@binaryleap.eu

MIT licensed.
