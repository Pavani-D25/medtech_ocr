"""The project's own PostgreSQL server (PG_BIN / PG_DATA in .env), the same setup as regulatory_intelligence.

PostgreSQL 16 + pgvector from conda-forge in D:\\pgsql (used read-only); this project's data folder is
D:\\medtech_ocr\\data\\pg (port 5434; 5432 is regulatory_intelligence, 5433 is D:\\pgdata\\medtech).

    python localdb.py status     is it running?
    python localdb.py start      start it (returns once it accepts connections)
    python localdb.py stop
    python localdb.py createdb   create the database named in DATABASE_URL (first time only)
"""
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "data" / "pglog" / "postgres.log"


def env():
    values = {}
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
    values.update({k: v for k, v in os.environ.items() if k in ("PG_BIN", "PG_DATA", "DATABASE_URL")})
    return values


def tool(name):
    pg_bin = env().get("PG_BIN")
    if not pg_bin:
        sys.exit("PG_BIN is not set in .env (the folder with pg_ctl.exe, e.g. D:\\pgsql\\Library\\bin)")
    return str(Path(pg_bin) / (name + (".exe" if os.name == "nt" else "")))


def data_dir():
    d = env().get("PG_DATA")
    if not d:
        sys.exit("PG_DATA is not set in .env (the folder created by initdb)")
    return d


def status():
    return subprocess.run([tool("pg_ctl"), "-D", data_dir(), "status"], capture_output=True).returncode == 0


def start():
    if status():
        return f"already running ({data_dir()})"
    LOG.parent.mkdir(parents=True, exist_ok=True)
    # Windows: no console window and its own process group, so the server outlives this terminal
    flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
    r = subprocess.run([tool("pg_ctl"), "-D", data_dir(), "-l", str(LOG), "-w", "-t", "60", "start"],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    if r.returncode != 0 or not status():
        sys.exit(f"the database did not start; see {LOG}")
    return f"started ({data_dir()}), log {LOG}"


def stop():
    if not status():
        return "not running"
    subprocess.run([tool("pg_ctl"), "-D", data_dir(), "-m", "fast", "-w", "stop"], check=True, capture_output=True)
    return "stopped"


def createdb():
    u = urlparse(env()["DATABASE_URL"])
    r = subprocess.run([tool("createdb"), "-h", u.hostname, "-p", str(u.port or 5432), "-U", u.username, u.path.lstrip("/")],
                       env=dict(os.environ, PGPASSWORD=u.password or ""), capture_output=True, text=True)
    if r.returncode != 0 and "already exists" not in r.stderr:
        sys.exit(r.stderr.strip())
    return f"database {u.path.lstrip('/')} ready"


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    actions = {"start": start, "stop": stop, "createdb": createdb,
               "status": lambda: "running" if status() else "not running"}
    if cmd not in actions:
        sys.exit(__doc__)
    print(actions[cmd]())
