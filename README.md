# FactoryFlow

Manufacturing workflow orchestration: six Python (FastAPI) services and an nginx frontend/gateway.

| Component  | Responsibility                                      | Data |
|------------|-----------------------------------------------------|------|
| product    | Product specs: bill of materials and stage routing  | own SQLite |
| inventory  | Stock; reserve, consume, release                    | own SQLite |
| machine    | Allocation, breakdown, repair                       | own SQLite |
| quality    | Simulated inspection, first-pass yield              | own SQLite |
| scheduling | Priority / due-date sequencing and timeline         | stateless |
| production | Orders and workflow orchestration                   | own SQLite |
| frontend   | Dashboard UI and `/api/<service>/` gateway          | – |

## Run locally

    docker compose up -d --build --wait
    # open http://localhost:8080
    docker compose down          # add -v to wipe data

Tests (Python 3.12+): `pip install -r requirements-dev.txt && ruff check . && pytest -v`

## Try the business flow
1. Create an order, then press **Step simulation** (or Auto-run). Each stage goes queued -> running -> inspection.
2. At "inspection" press **Fail QC**: only the defective units are reworked. Fail three times to scrap units.
3. Order 40 Electric Motors: it waits for material. Restock copper and bearings, then step again.
4. **Break** a machine that is in use: the order moves to another machine, or waits.
5. `docker compose stop machine`: orders stay unchanged and errors are reported. `start` it and continue.

## Rules
- Material is reserved when the order is created and consumed when the first stage starts.
- A lot passes if its defect rate is at most 5% (`ACCEPT_LIMIT`); accepted-lot defects are scrapped.
- A failed lot gets up to 2 rework attempts (`MAX_REWORK`), then the defective units are scrapped.
- Stage durations drive the projected schedule only; execution advances one transition per step.

## CI/CD and free public hosting

    pull request:  test -> integration
    push to main:  test -> integration -> publish (GHCR) -> deploy (Render) -> verify or roll back

No server needed. Use a **public** GitHub repository and Render's free web services.

### 1. Push to GitHub
The contents of this folder must be the repository root.

    git init -b main
    git add --chmod=+x scripts/*.sh
    git add .
    git commit -m "FactoryFlow"
    git remote add origin https://github.com/<you>/factoryflow.git
    git push -u origin main

Keep the repository name `factoryflow` (image paths depend on it). In the Actions tab wait for
`test`, `integration` and `publish` to pass. `deploy` is skipped for now.

### 2. Make the images public
Your GitHub profile -> Packages -> each of the 7 `factoryflow/...` packages -> Package settings ->
Change visibility -> Public.

### 3. Create the services on Render
1. In `render.yaml` replace `OWNER` with your GitHub username (lowercase) and `PREFIX` with something
   unique. Commit and push.
2. Sign up at render.com with GitHub. New -> Blueprint -> pick the repository -> Apply.
3. Check that all 7 services say **Free**. Their URLs should be `https://PREFIX-<name>.onrender.com`.
   If Render added a suffix to a URL, correct the matching `*_URL` values in the dashboard.

Render normally needs no card for free services but can ask for one as an anti-abuse check.

### 4. Connect the pipeline
In each Render service: Settings -> Deploy Hook -> copy. In GitHub: Settings -> Secrets and variables -> Actions.

| Kind     | Name | Value |
|----------|------|-------|
| secret   | `RENDER_HOOK_PRODUCT`, `_INVENTORY`, `_MACHINE`, `_QUALITY`, `_SCHEDULING`, `_PRODUCTION`, `_FRONTEND` | that service's deploy hook |
| variable | `PUBLIC_URL` | `https://PREFIX-frontend.onrender.com` |
| variable | `DEPLOY_ENABLED` | `true` |

### 5. Deploy
Actions -> latest run -> Re-run all jobs (or push a commit). Your app is at `PUBLIC_URL`.

### 6. Protect main and show it working
- Settings -> Rules: require a pull request and the `test` and `integration` checks.
- A PR that sets the `MAX_REWORK` default to 0 fails `test`.
- Changing only `services/machine/app.py` rebuilds only `machine`.

## What free hosting means
- Services sleep after 15 minutes without traffic. The first visit can take a minute or two.
- 750 instance hours a month are shared by all services: about 107 hours with all 7 awake.
  Do **not** add a keep-alive pinger; it would use them up within days.
- There is no disk: orders and stock reset when a service sleeps or redeploys.
- Each service has its own public URL. A generated `INTERNAL_KEY` rejects direct calls (except `/health`),
  but the dashboard itself has **no login**: anyone with its link can use it.

## Known limits
`production` must run as a single replica; synchronous REST (no message broker); CI tests images built from
the same commit, not the exact published bytes; unchanged services keep their old base image.
