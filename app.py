import os, sqlite3, secrets, hashlib, html, shutil, threading, time, datetime as dt
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs, quote

# ---- SETTINGS (edit these) ----
FILES_DIR  = r"\\Niqu-server\niqu project\Projects"
BACKUP_DIR = r"D:\OfficeAppBackup"
PORT = 8080
# -------------------------------
BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "office.db")
if os.name != "nt": FILES_DIR, BACKUP_DIR = os.path.join(BASE,"Projects"), os.path.join(BASE,"Backup")
SESSIONS, backup_error = {}, ""
E = lambda s: html.escape(str(s))

def q(sql, *a):
    c = sqlite3.connect(DB, timeout=20); c.row_factory = sqlite3.Row
    try:
        with c:
            cur = c.execute(sql, a)
            return cur.fetchall() if cur.description else cur.lastrowid
    finally: c.close()

def init():
    for s in ["users(id integer primary key,name text unique,pw text,admin int,active int default 1)",
      "projects(id integer primary key,name text)",
      "messages(id integer primary key,project int,user int,body text,file text,at text)",
      "tasks(id integer primary key,project int,title text,owner int,due text,done int default 0)",
      "seen(user int,project int,last int,primary key(user,project))"]:
        q("create table if not exists " + s)
    os.makedirs(FILES_DIR, exist_ok=True)

def hashpw(p, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", p.encode(), salt.encode(), 200000).hex()

def ethiopian(d):
    n = d.toordinal() + 1721425 - 1723856
    r = n % 1461; k = r % 365 + 365 * (r // 1460)
    y = 4 * (n // 1461) + r // 365 - r // 1460
    months = "Meskerem Tikimt Hidar Tahsas Tir Yekatit Megabit Miazia Ginbot Sene Hamle Nehase Pagume".split()
    return f"{months[k//30]} {k%30+1}, {y}"

def both(s):
    d = dt.date.fromisoformat(s[:10])
    return f"{d:%d %b %Y} / {ethiopian(d)}" + s[10:]

def folder(pid):
    p = os.path.join(FILES_DIR, f"project-{pid}")
    for f in os.listdir(FILES_DIR):
        if f.split(" ")[0] == f"project-{pid}": p = os.path.join(FILES_DIR, f)
    os.makedirs(p, exist_ok=True); return p

def inside(root, rel):
    p = os.path.realpath(os.path.join(root, rel)); r = os.path.realpath(root)
    if p != r and not p.startswith(r + os.sep): raise ValueError("Bad path")
    return p

def backup():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    day = dt.date.today().isoformat()
    a, b = sqlite3.connect(DB), sqlite3.connect(os.path.join(BACKUP_DIR, f"office-{day}.db"))
    a.backup(b); a.close(); b.close()
    def newer(s, d):
        if not os.path.exists(d) or os.path.getmtime(s) > os.path.getmtime(d): shutil.copy2(s, d)
    shutil.copytree(FILES_DIR, os.path.join(BACKUP_DIR, "Projects"), dirs_exist_ok=True, copy_function=newer)

def backup_loop():
    global backup_error
    while True:
        try:
            backup(); backup_error = ""; wait = 86400
        except Exception as e:
            backup_error = str(e); wait = 3600
        time.sleep(wait)

CSS = """*{box-sizing:border-box}body{margin:0;font:16px/1.5 'Segoe UI',Nyala,sans-serif;background:#f3f6f5;color:#17302b}
nav{background:#14463c;padding:12px 16px;display:flex;gap:16px;flex-wrap:wrap}nav a{color:#fff}
main{max-width:760px;margin:auto;padding:16px}a{color:#0b6b57}h1{font-size:1.5rem}
input,select,textarea,button{font:inherit;padding:8px;margin:3px 0;border:1px solid #9bb3ac;border-radius:4px;max-width:100%}
button{background:#14463c;color:#fff;cursor:pointer}.row{background:#fff;border-bottom:1px solid #d5e0dd;padding:10px;overflow-wrap:anywhere}
small{color:#566b66}.warn{background:#fff0c2;padding:10px}b.new{background:#c2410c;color:#fff;padding:0 7px;border-radius:9px}"""

def form(action, inner, label):
    return f'<form method=post action="{action}">{inner} <button>{label}</button></form>'
def inp(name, hint, kind="text"):
    return f'<input name={name} type={kind} placeholder="{hint}" aria-label="{hint}" required>'

class App(BaseHTTPRequestHandler):
    def send(self, body, code=200, headers={}, ctype="text/html; charset=utf-8"):
        self.send_response(code)
        for k, v in {"Content-Type": ctype, "Content-Length": len(body), **headers}.items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    def go(self, to, cookie=None):
        h = {"Location": to}
        if cookie: h["Set-Cookie"] = cookie + "; HttpOnly; SameSite=Strict; Path=/"
        self.send(b"", 303, h)
    def user(self):
        t = dict(x.strip().split("=",1) for x in self.headers.get("Cookie","").split(";") if "=" in x).get("s")
        r = q("select * from users where id=? and active=1", SESSIONS.get(t, 0))
        return r[0] if r else None
    def page(self, title, body, u=None):
        nav = ""
        if u:
            nav = f'<nav><a href="/">Projects</a><a href="/p/0">Announcements{self.badge(u,0)}</a><a href="/account">{"Team and account" if u["admin"] else "My account"}</a><a href="/logout">Sign out</a></nav>'
        self.send(f'<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>{E(title)}</title><style>{CSS}</style>{nav}<main><h1>{E(title)}</h1><small>{both(dt.date.today().isoformat())}</small>{body}</main>'.encode())
    def badge(self, u, pid):
        n = q("select count(*) n from messages where project=? and id>coalesce((select last from seen where user=? and project=?),0)", pid, u["id"], pid)[0]["n"]
        return f' <b class=new>{n}</b>' if n else ""
    def messages(self, pid):
        out = ""
        for m in reversed(q("select m.*,u.name from messages m join users u on u.id=m.user where project=? order by m.id desc limit 100", pid)):
            link = f'<br><a href="/file/{pid}?path={quote(m["file"])}">{E(m["file"])}</a>' if m["file"] else ""
            out += f'<div class=row><strong>{E(m["name"])}</strong> <small>{both(m["at"])}</small><br>{E(m["body"])}{link}</div>'
        return out or "<p>No messages yet.</p>"

    def do_GET(self):
        url = urlsplit(self.path); path = url.path; arg = parse_qs(url.query).get("path",[""])[0]
        u = self.user()
        if not q("select 1 from users"):
            if self.client_address[0] != "127.0.0.1": return self.page("Setup needed", "<p>Open http://localhost:8080 on the server PC.</p>")
            return self.page("Create the admin account", form("/setup", inp("name","Your name")+inp("pw","Password (8+ characters)","password"), "Create account"))
        if path == "/logout": return self.go("/login", "s=; Max-Age=0")
        if not u:
            return self.page("Sign in", form("/login", inp("name","Name")+inp("pw","Password","password"), "Sign in"))
        parts = path.strip("/").split("/")
        if path == "/":
            body = f'<p class=warn>Backup is not working: {E(backup_error)}</p>' if backup_error and u["admin"] else ""
            body += "".join(f'<div class=row><a href="/p/{p["id"]}">{E(p["name"])}</a>{self.badge(u,p["id"])}</div>' for p in q("select * from projects order by name")) or "<p>No projects yet.</p>"
            if u["admin"]: body += "<h2>New project</h2>" + form("/newproject", inp("name","Project name"), "Create project")
            return self.page("Projects", body, u)
        if path == "/account":
            body = "<h2>Change my password</h2>" + form("/password", inp("pw","New password (8+)","password"), "Change password")
            if u["admin"]:
                body += "<h2>Add a team member</h2>" + form("/adduser", inp("name","Name")+inp("pw","Temporary password (8+)","password"), "Add member") + "<h2>Team</h2>"
                for x in q("select * from users where admin=0"):
                    body += f'<div class=row>{E(x["name"])} {"" if x["active"] else "(disabled)"}{form("/toggle/"+str(x["id"]), "", "Disable" if x["active"] else "Enable")}{form("/reset/"+str(x["id"]), inp("pw","New password","password"), "Reset password")}</div>'
            return self.page("Account", body, u)
        if len(parts) < 2 or not parts[1].isdigit(): return self.send(b"Not found", 404)
        pid = int(parts[1]); pr = q("select * from projects where id=?", pid)
        if pid and not pr: return self.send(b"Not found", 404)
        if parts[0] == "messages": return self.send(self.messages(pid).encode())
        if parts[0] == "file":
            try:
                f = inside(folder(pid), arg)
                if os.path.isfile(f):
                    with open(f,"rb") as fh: data = fh.read()
                    return self.send(data, headers={"Content-Disposition": "attachment; filename*=UTF-8''"+quote(os.path.basename(f))}, ctype="application/octet-stream")
                body = f'<p><a href="/p/{pid}">Back to chat</a></p><p>Server folder (copy into File Explorer):<br><input readonly size=60 value="{E(f)}" onclick="this.select()"></p>'
                for n in sorted(os.listdir(f)):
                    rel = os.path.relpath(os.path.join(f,n), folder(pid)).replace("\\","/")
                    share = form(f"/share/{pid}", f'<input type=hidden name=file value="{E(rel)}">', "Share in chat")
                    body += f'<div class=row><a href="/file/{pid}?path={quote(rel)}">{E(n)}</a>{share}</div>'
                return self.page("Project files", body, u)
            except (OSError, ValueError): return self.send(b"File not found", 404)
        q("insert or replace into seen values(?,?,coalesce((select max(id) from messages where project=?),0))", u["id"], pid, pid)
        box = f'<div id=chat>{self.messages(pid)}</div>'
        if pid or u["admin"]: box += form(f"/post/{pid}", inp("body","Write a message"), "Send")
        box += f'<script>setInterval(async()=>{{let r=await fetch("/messages/{pid}");if(r.ok&&!r.redirected)chat.innerHTML=await r.text()}},5000)</script>'
        if not pid: return self.page("Announcements", box, u)
        people = q("select id,name from users where active=1")
        tasks = ""
        for t in q("select t.*,u.name from tasks t join users u on u.id=t.owner where project=? order by done,due", pid):
            late = " (overdue)" if not t["done"] and t["due"] < dt.date.today().isoformat() else ""
            tasks += f'<div class=row>{"Done: " if t["done"] else ""}{E(t["title"])}<br><small>{E(t["name"])}, due {both(t["due"])}{late}</small>{form("/done/"+str(t["id"]), "", "Reopen" if t["done"] else "Mark done")}</div>'
        opts = "".join(f'<option value={p["id"]}>{E(p["name"])}</option>' for p in people)
        add = form(f"/task/{pid}", inp("title","Task")+f"<select name=owner aria-label=Owner>{opts}</select>"+inp("due","Due date","date"), "Add task")
        self.page(pr[0]["name"], f'<p><a href="/file/{pid}">Open project files</a></p><h2>Chat</h2>{box}<h2>Tasks</h2>{tasks}{add}', u)

    def do_POST(self):
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != self.headers.get("Host"): return self.send(b"Blocked", 403)
        n = int(self.headers.get("Content-Length",0))
        if n > 100000: return self.send(b"Too large", 413)
        f = {k: v[0].strip() for k, v in parse_qs(self.rfile.read(n).decode()).items()}
        parts = self.path.strip("/").split("/"); act = parts[0]; i = int(parts[1]) if len(parts) > 1 else 0
        u = self.user(); name, pw = f.get("name",""), f.get("pw","")
        def fail(msg): self.page("That didn't work", f'<p>{msg}</p><a href="/">Go back</a>', u)
        if act in ("setup","password","adduser","reset") and len(pw) < 8: return fail("Use at least 8 characters for the password.")
        if act == "setup":
            if not q("select 1 from users") and self.client_address[0] == "127.0.0.1":
                q("insert into users(name,pw,admin) values(?,?,1)", name, hashpw(pw))
            return self.go("/")
        if act == "login":
            r = q("select * from users where name=? and active=1", name)
            if r and secrets.compare_digest(hashpw(pw, r[0]["pw"].split("$")[0]), r[0]["pw"]):
                t = secrets.token_urlsafe(32); SESSIONS[t] = r[0]["id"]; return self.go("/", "s="+t)
            time.sleep(1); return fail("Wrong name or password.")
        if not u: return self.go("/")
        if act in ("newproject","adduser","toggle","reset") or (act=="post" and i==0):
            if not u["admin"]: return self.send(b"Admin only", 403)
        if act == "newproject": folder(q("insert into projects(name) values(?)", name))
        elif act == "adduser":
            try: q("insert into users(name,pw,admin) values(?,?,0)", name, hashpw(pw))
            except sqlite3.IntegrityError: return fail("That name is already used.")
        elif act == "toggle": q("update users set active=1-active where id=? and admin=0", i)
        elif act == "reset": q("update users set pw=? where id=? and admin=0", hashpw(pw), i)
        elif act == "password": q("update users set pw=? where id=?", hashpw(pw), u["id"])
        elif act in ("post","share"):
            q("insert into messages(project,user,body,file,at) values(?,?,?,?,?)", i, u["id"], f.get("body","Shared a file"), f.get("file",""), f"{dt.datetime.now():%Y-%m-%d %H:%M}")
        elif act == "task":
            q("insert into tasks(project,title,owner,due) values(?,?,?,?)", i, f["title"], int(f["owner"]), dt.date.fromisoformat(f["due"]).isoformat())
        elif act == "done": q("update tasks set done=1-done where id=?", i)
        back = urlsplit(self.headers.get("Referer","/")).path
        self.go(f"/p/{i}" if act in ("post","share","task") else back)

    def log_message(self, *a): pass

if __name__ == "__main__":
    init()
    threading.Thread(target=backup_loop, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), App).serve_forever()
