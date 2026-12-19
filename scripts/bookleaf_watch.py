import os, sys, time, subprocess as sp, socket, sqlite3, json, re, msvcrt
from pathlib import Path
from urllib.request import build_opener, ProxyHandler
from datetime import datetime, timezone, timedelta

root = Path(__file__).resolve().parents[1]
os.chdir(root)
state = root / ".mail-state" / "startup"
state.mkdir(parents=True, exist_ok=True)
env = os.environ.copy()
env.update(PYTHONPATH=str(root), PYTHONUTF8="1", GRADIO_ANALYTICS_ENABLED="False",
           OLLAMA_HOST="127.0.0.1:11434", OLLAMA_NOPRUNE="true",
           N8N_LISTEN_ADDRESS="127.0.0.1", N8N_HOST="localhost",
           N8N_DIAGNOSTICS_ENABLED="false", N8N_VERSION_NOTIFICATIONS_ENABLED="false",
           N8N_TEMPLATES_ENABLED="false")
models = Path(r"D:\.ollama\models")
if (models/"manifests/registry.ollama.ai/library/mistral/7b-instruct").exists():
    env["OLLAMA_MODELS"] = str(models)
py = [sys.executable, "-B"]
services = {
    11434: ("Ollama", [str(Path(env["LOCALAPPDATA"])/"Programs/Ollama/ollama.exe"), "serve"]),
    8000: ("BookLeaf API", py+["-m","uvicorn","workflows.intake_pipeline:app","--host","127.0.0.1","--port","8000"]),
    7860: ("Gradio UI", py+["ui/app.py"]),
    5678: ("n8n", [r"C:\Program Files\nodejs\node.exe",str(Path(env["APPDATA"])/"npm/node_modules/n8n/bin/n8n"),"start"])
}
http = build_opener(ProxyHandler({}))
def get(port,path):
    with http.open(f"http://127.0.0.1:{port}{path}",timeout=8) as r:
        if path == "/author":
            return r.status == 200 and valid_portal(r.read(250000))
        return json.load(r) if path != "/" else b"gradio" in r.read(100000).lower()

PORTAL = "http://localhost:8000/author"
LINKS = {
    "Author portal": PORTAL,
    "Internal Gradio": "http://localhost:7860/",
    "API health": "http://127.0.0.1:8000/health",
    "Ollama models": "http://127.0.0.1:11434/api/ps",
    "n8n": "http://localhost:5678/",
}

def valid_portal(body):
    return all(marker in body for marker in
               (b"BookLeaf", b'<form id="entry"', b"/author/submit"))

def portal_ready():
    try:
        return get(8000, "/author") is True
    except Exception:
        return False

def open_portal():
    deadline = time.monotonic() + 240
    while not portal_ready():
        if time.monotonic() >= deadline:
            print("Portal did not become ready:", PORTAL)
            return False
        time.sleep(3)
    for key in ("ProgramFiles", "LOCALAPPDATA", "ProgramFiles(x86)"):
        if key not in os.environ:
            continue
        chrome = Path(os.environ[key]) / "Google/Chrome/Application/chrome.exe"
        if chrome.is_file():
            try:
                sp.Popen([str(chrome), "--new-tab", PORTAL])
                log("Opened Author Submission Portal in Chrome")
                return True
            except OSError:
                continue
    print("Chrome unavailable. Open", PORTAL)
    return False

def listening(port):
    with socket.socket() as s:
        s.settimeout(.4)
        return s.connect_ex(("127.0.0.1",port)) == 0

def now():
    return datetime.now(timezone(timedelta(hours=5,minutes=30))).strftime("%Y-%m-%d %H:%M:%S IST")

def log(msg):
    with (state/"watch.log").open("a") as f:
        print(now(),msg,file=f)

def supervise():
    with (state/"watch.lock").open("a+b") as lock:
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            return
        log(f"Monitor started PID {os.getpid()}")
        children, retry = {}, {}
        while True:
            (state/"heartbeat").touch()
            for port,(name,args) in services.items():
                if listening(port) or time.time()<retry.get(port,0):
                    continue
                if port in children and children[port].poll() is None:
                    continue
                if port==5678 and not listening(8000):
                    continue
                retry[port]=time.time()+60
                try:
                    with (state/f"{port}.log").open("ab") as out:
                        children[port]=sp.Popen(args,env=env,stdin=sp.DEVNULL,stdout=out,stderr=out,
                                                creationflags=sp.CREATE_NO_WINDOW)
                    log(f"Started {name} PID {children[port].pid}")
                except OSError as e:
                    log(f"{name} launch error {e}")
            time.sleep(10)

def workflows():
    uri=(Path.home()/".n8n/database.sqlite").as_uri()+"?mode=ro"
    db=sqlite3.connect(uri,uri=True,timeout=2)
    try:
        return db.execute("""select w.id,w.name,w.active and w.activeVersionId is not null,
        (select status from execution_entity where workflowId=w.id and deletedAt is null order by id desc limit 1)
        from workflow_entity w where w.isArchived=0 order by w.active desc,w.name""").fetchall()
    finally:
        db.close()

REQUIRED = {
    "BookLeafIntake01": "Lead intake",
    "BookLeafGmail001": "Gmail intake and replies",
    "BookLeafRemind01": "Daily Slack reminders",
}

def unavailable(rows):
    active = {key for key, _, enabled, _ in rows if enabled}
    return [name for key, name in REQUIRED.items() if key not in active]

def report(dashboard=False):
    beat=state/"heartbeat"
    watched=beat.exists() and time.time()-beat.stat().st_mtime<35
    lines=["BOOKLEAF   "+now()+"   |   Monitor "+("ON" if watched else "OFF"),
           "", "SERVER           PORT    HEALTH"]
    ready=False
    good=watched
    for p,(name,_) in services.items():
        try:
            if p==8000:
                data=get(p,"/health")
                ok=data["status"]=="ok"
                detail="   Airtable %s   AI %s"%tuple("OK" if data[k] else "FAIL" for k in ("airtable","ollama"))
            elif p==5678:
                ready=ok=get(p,"/healthz/readiness")["status"]=="ok"
                detail=""
            elif p==11434:
                ok=any(m["name"]=="mistral:7b-instruct" for m in get(p,"/api/tags")["models"])
                detail="   mistral:7b-instruct "+("available" if ok else "missing")
            else:
                ok=get(p,"/")
                detail=""
            status=("OK" if ok else "DEGRADED")+detail
        except Exception as e:
            ok=False
            status="UNREADY "+type(e).__name__ if listening(p) else "OFFLINE / STARTING"
        good &= ok
        lines.append(f"{name:16} {p:<7} {status}")
    portal = portal_ready()
    good = good and portal
    lines.append("Author Portal    8000    " + ("OK" if portal else "UNAVAILABLE / STARTING"))
    lines+=["","BOOKLEAF WORKFLOW                            STATE         LAST EXECUTION"]
    try:
        rows = [row for row in workflows() if row[0] in REQUIRED]
        for key,name,active,last in rows:
            status=("ACTIVE" if ready else "UNAVAILABLE") if active else "INACTIVE"
            lines.append(f"{re.sub('[^ -~]','?',name)[:43]:44} {status:13} {last or '-'}")
        missing = unavailable(rows)
        if missing:
            good = False
            lines.append("Missing or inactive: " + ", ".join(missing))
    except Exception as e:
        good=False
        lines.append("Database unavailable "+type(e).__name__)
    lines.extend(["", "APPLICATIONS    Ctrl+click in Windows Terminal"])
    lines.extend(f"{label:18} {url}" for label,url in LINKS.items())
    print("\n".join(lines))
    if dashboard:
        tmp = state / f"dashboard-{os.getpid()}.tmp"
        try:
            header = f"Dashboard PID {os.getpid()} | {'READY' if good else 'CHECK REQUIRED'}"
            tmp.write_text("\n".join([header, *lines]), encoding="utf-8")
            tmp.replace(state / "dashboard.txt")
        except OSError as exc:
            print("Dashboard snapshot unavailable", exc)
    return good

if __name__=="__main__":
    if "--watch" in sys.argv:
        supervise()
    elif "--open-portal" in sys.argv:
        sys.exit(0 if open_portal() else 1)
    elif "--status" in sys.argv:
        sys.exit(0 if report() else 1)
    else:
        sp.Popen([sys.executable,"-B",__file__,"--watch"],env=env,creationflags=sp.CREATE_NO_WINDOW,
                 stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
        dashboard_lock = (state / "dashboard.lock").open("a+b")
        try:
            msvcrt.locking(dashboard_lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            sys.exit(0)
        if "--dashboard-only" not in sys.argv:
            import threading
            threading.Thread(target=open_portal, daemon=True).start()
        print("Starting BookLeaf ...")
        time.sleep(2)
        while True:
            os.system("cls")
            report(dashboard=True)
            print("\nRefresh every 20 seconds. Close this window to leave services running.")
            time.sleep(20)
