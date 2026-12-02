# Khayal trainee passes

A small standalone app: every trainee gets a QR code worth 4 sessions (8 for Madinaty 8). The coach scans it; each scan uses one session, at most one per day. After the last one the QR code is expired.

- `/dashboard/passes` (login): create passes, one trainee per line (`name, phone`); send by WhatsApp, copy link, print cards, undo a scan.
- `/dashboard/scan` (login): coach's camera scanner. Shows name and sessions left.
- `/p/<code>` (public): the trainee's page with their QR code and four boxes.

## Deploy on Railway

Service Settings → Source: repo `mhmdzahrann-source/docs`, **Root Directory** `/khayal-passes`.

Variables:
- `DASHBOARD_PASSWORD`: login password (username `admin`).
- `DATABASE_URL`: `sqlite:////app/data/passes.db`, with a volume mounted at `/app/data` so data survives redeploys.
- `PUBLIC_BASE_URL` (optional): the public https address used inside QR codes.

## Run locally

```
pip install -r requirements.txt
DASHBOARD_PASSWORD=secret uvicorn main:app --reload
```
