import app, re, subprocess, csv, io, os, shutil, ipaddress, secrets, threading, datetime as dt
from urllib.parse import urlsplit, parse_qs, quote
from app import q, E, both, form, inp

DEFAULTS = {"start":"08:30","grace":"15","lunch":"60","days":"Mon,Tue,Wed,Thu,Fri","url":""}
def cfg(k):
    r = q("select v from settings where k=?", k); return r[0]["v"] if r else DEFAULTS.get(k,"")
def save(k,v): q("insert or replace into settings values(?,?)", k, v)
def init():
    app.init()
    for s in ["settings(k text primary key,v text)","devices(user int primary key,token text unique)",
      "punches(user int,day text,tin text,tout text,primary key(user,day))",
      "leaves(id integer primary key,user int,start text,end text,reason text,status text default 'Pending')",
      "audit(at text,who text,what text)","sessions(token text primary key,user int)","locations(project int primary key,path text)"]:
        q("create table if not exists "+s)
    q("create table if not exists pins(project int primary key,msg int)")
    if "reply" not in [c["name"] for c in q("pragma table_info(messages)")]: q("alter table messages add column reply int")
    q("create table if not exists letters(id integer primary key,no text unique,dir text,date text,other text,subject text,ref text,content text,remark text,status text,due text,reply int,project int,scan text)")
    q("create table if not exists fin(id integer primary key,date text,kind text,project int,category text,amount int,party text,note text,method text,ref text,paid int,due text,file text,void int)")
    q("create table if not exists finproj(project int primary key,client text,contract int,budget int,progress int,start text,end text)")
    if not cfg("key"): save("key", secrets.token_urlsafe(12))
def log(u,what): q("insert into audit values(?,?,?)", f"{dt.datetime.now():%Y-%m-%d %H:%M}", u["name"], what)

class Sessions:
    def get(self,t,d=0):
        r=q("select user from sessions where token=?",t); return r[0]["user"] if r else d
    def __setitem__(self,t,u): q("insert into sessions values(?,?)",t,u)
app.SESSIONS=Sessions()
auto_folder, auto_backup = app.folder, app.backup
def folder(pid):
    r=q("select path from locations where project=?",pid); return r[0]["path"] if r else auto_folder(pid)
def backup():
    auto_backup()
    for r in q("select * from locations"):
        if os.path.isdir(r["path"]): shutil.copytree(r["path"], os.path.join(app.BACKUP_DIR,"Located",f"project-{r['project']}"), dirs_exist_ok=True)
app.folder, app.backup = folder, backup
def location(p):
    p=p.strip().strip('"')
    if not p: return ""
    root=os.path.normcase(os.path.dirname(app.FILES_DIR)).rstrip(os.sep); n=os.path.normpath(p)
    return n if os.path.isdir(n) and (os.path.normcase(n)+os.sep).startswith(root+os.sep) else None

def greg(y,m,d): return dt.date.fromordinal(1723856+365+365*(y-1)+y//4+30*m+d-31-1721425)
def ethmonth(d):
    y=d.year-7 if d>=greg(d.year-7,1,1) else d.year-8
    return y,(d-greg(y,1,1)).days//30+1
MONTHS="Meskerem Tikimt Hidar Tahsas Tir Yekatit Megabit Miazia Ginbot Sene Hamle Nehase Pagume".split()
def report(y,m):
    count=30 if m<13 else (6 if y%4==3 else 5)
    days=[greg(y,m,i+1) for i in range(count)]; today=dt.date.today()
    h,mi=map(int,cfg("start").split(":")); limit=h*60+mi+int(cfg("grace"))
    mins=lambda t:int(t[:2])*60+int(t[3:5])
    rows=[["Name"]+[str(i+1) for i in range(count)]+["Days","Hours","Late","Leave","No record"]]
    for x in q("select * from users where admin=0 order by name"):
        p={r["day"]:r for r in q("select * from punches where user=?",x["id"])}
        leave=q("select start,end from leaves where user=? and status='Approved'",x["id"])
        cells=[];present=late=off=none=0;total=0
        for d in days:
            k=d.isoformat(); r=p.get(k); work=f"{d:%a}" in cfg("days"); c=""
            if r:
                present+=1; is_late=work and mins(r["tin"])>limit; late+=is_late
                if r["tout"]:
                    span=mins(r["tout"])-mins(r["tin"]); worked=max(0,span-(int(cfg("lunch")) if span>300 else 0))
                    total+=worked; c=f"{worked/60:.1f}"
                elif d==today: c="in"
                else: w=min(240,1439-mins(r["tin"])); total+=w; c=f"{w/60:.1f}?"
                c+="*" if is_late else ""
            elif work and any(l["start"]<=k<=l["end"] for l in leave): c="LV"; off+=1
            elif work and d<today: c="-"; none+=1
            cells.append(c)
        rows.append([x["name"]]+cells+[present,round(total/60,1),late,off,none])
    return rows

def two(s):
    d=dt.date.fromisoformat(s[:10]); return f"{app.ethiopian(d)}{s[10:]}<br><small>{d:%a %d %b %Y}</small>"
app.both=both=two

def sheet(x,y,m,base):
    count=30 if m<13 else (6 if y%4==3 else 5)
    h,mi=map(int,cfg("start").split(":")); limit=h*60+mi+int(cfg("grace"))
    mins=lambda t:int(t[:2])*60+int(t[3:5])
    p={r["day"]:r for r in q("select * from punches where user=?",x["id"])}
    leave=q("select start,end from leaves where user=? and status='Approved'",x["id"])
    rows="";present=late=off=none=total=0
    for i in range(count):
        d=greg(y,m,i+1); k=d.isoformat(); r=p.get(k); work=f"{d:%a}" in cfg("days")
        tin=tout=hrs="";note="" if work else "Weekend"
        if r:
            present+=1; tin=r["tin"]; tout=r["tout"] or ""
            if work and mins(tin)>limit: late+=1; note="Late"
            if tout:
                span=mins(tout)-mins(tin); w=max(0,span-(int(cfg("lunch")) if span>300 else 0)); total+=w; hrs=f"{w//60}:{w%60:02}"
            elif d<dt.date.today():
                w=min(240,1439-mins(tin)); end=mins(tin)+w; total+=w; hrs=f"{w//60}:{w%60:02}"
                tout=f"{end//60:02}:{end%60:02} (auto)"; note="No sign out: half day"
        elif work and any(l["start"]<=k<=l["end"] for l in leave): note="Leave"; off+=1
        elif work and d<dt.date.today(): note="No record"; none+=1
        rows+=f'<tr{"" if work else " class=off"}><td>{two(k)}</td><td>{tin}</td><td>{tout}</td><td>{hrs}</td><td>{note}</td></tr>'
    py,pm=(y,m-1) if m>1 else (y-1,13); ny,nm=(y,m+1) if m<13 else (y+1,1)
    return (f'<p><a href="{base}y={py}&m={pm}">◀ Previous</a> &nbsp; <strong>{MONTHS[m-1]} {y}</strong> &nbsp; <a href="{base}y={ny}&m={nm}">Next ▶</a></p>'
      f'<div class=row><strong>{E(x["name"])}</strong>: {present} days, {total//60}:{total%60:02} hours, {late} late, {off} leave, {none} no record</div>'
      '<style>.sheet{width:100%;border-collapse:collapse;background:#fff}.sheet td,.sheet th{border:1px solid #d5e0dd;padding:6px;text-align:left}.off{background:#e8eeec}</style>'
      f'<div style="overflow-x:auto"><table class=sheet><tr><th>Date<th>Sign in<th>Sign out<th>Hours<th>Note</tr>{rows}<tr><th colspan=3>Total working hours this month<th colspan=2>{total//60}:{total%60:02}</tr></table></div>')

SAFE="pdf doc docx xls xlsx ppt pptx txt csv rtf odt ods odp jpg jpeg png gif bmp tif tiff webp dwg dxf rvt rfa skp pln ifc mp3 mp4 zip rar 7z".split()
DIRECT="""<p><label><input type=checkbox id=direct> Open files from the server on this PC</label></p><script>(()=>{const c=document.getElementById('direct');
c.checked=localStorage.direct==='1';c.onchange=()=>localStorage.direct=c.checked?'1':'0';
document.addEventListener('click',e=>{const a=e.target.closest('a[href^="/file/PID?"]');if(!a||!c.checked)return;e.preventDefault();
const rel=new URL(a.href).searchParams.get('path');location.href='nqfolder:?p='+encodeURIComponent(c.closest('aside').dataset.root+String.fromCharCode(92)+rel.split('/').join(String.fromCharCode(92)))})})()</script>"""
def tree(pid,path,rel="",depth=0,left=None):
    left=[300] if left is None else left; out=""
    try: items=sorted(os.scandir(path),key=lambda e:(not e.is_dir(),e.name.lower()))
    except OSError: return "<p>Folder not reachable.</p>"
    for e in items:
        if e.name.startswith((".","~$")) or e.name.lower() in ("thumbs.db","desktop.ini"): continue
        if left[0]<=0: return out+"<p>More items: open the folder.</p>"
        left[0]-=1; r=rel+e.name
        if e.is_dir(follow_symlinks=False):
            sub=tree(pid,e.path,r+"/",depth+1,left) if depth<3 else ""
            out+=f'<details><summary>📁 {E(e.name)}</summary><a href="nqfolder:?p={quote(e.path)}">Open folder</a>{sub}</details>'
        else: out+=(f'<div class=f>📄 <a href="/file/{pid}?path={quote(r)}">{E(e.name)}</a><span class=acts>'
              f'<button type=button class=share data-file="{E(r)}">Add to chat</button>'
              f'<a href="nqfolder:?p={quote(os.path.dirname(e.path))}" title="Open containing folder">📂</a></span></div>')
    return out

class App(app.App):
    def page(self, title, body, u=None):
        if u and title=="Projects":
            body=body.replace('aria-label="Project name" required>','aria-label="Project name" required> <input name=loc size=45 placeholder="Folder path (optional)">')
        if u and title=="Project files":
            pid=int(urlsplit(self.path).path.split("/")[2]); p=folder(pid)
            extra=f'<p><a href="nqfolder:?p={quote(p)}">📂 Open folder on this PC</a></p>'
            if u["admin"]: extra+=form(f"/location/{pid}", f'<input name=loc size=45 value="{E(p)}">', "Change folder")
            body=extra+body
        route=urlsplit(self.path).path.split("/")
        if u and len(route)==3 and route[1]=="p" and route[2]!="0" and "<h2>Tasks</h2>" in body:
            pid=int(route[2]); root=folder(pid)
            up=f'<form method=post action="/upload/{pid}" enctype="multipart/form-data"><input type=file name=file required> <input name=body placeholder="Note (optional)"> <button>Attach</button></form>'
            admin=("<hr><small>Project folder location</small>"+form(f"/location/{pid}", f'<input name=loc size=28 value="{E(root)}">', "Change folder")) if u["admin"] else ""
            body=body.replace(f'<p><a href="/file/{pid}">Open project files</a></p>',"")
            if "moved=1" in urlsplit(self.path).query: body=f'<p style="background:#d8f3dc;padding:12px">✅ Project folder is now {E(root)}</p>'+body
            side=f'<aside data-root="{E(root)}"><h2>Files</h2>{DIRECT.replace("PID",str(pid))}<a href="nqfolder:?p={quote(root)}">Open project folder</a>{tree(pid,root)}{admin}</aside>'
            body=f'<style>main{{max-width:1150px}}.cols{{display:flex;gap:16px;flex-wrap:wrap;align-items:flex-start}}.cols>div{{flex:2 1 420px}}aside{{flex:1 1 260px;background:#fff;padding:12px;max-height:80vh;overflow:auto;overflow-wrap:anywhere}}details>*:not(summary){{margin-left:14px}}.acts{{visibility:hidden;margin-left:8px}}.f:hover .acts,.f:focus-within .acts{{visibility:visible}}.acts form{{display:inline}}.acts button{{font-size:.75rem;padding:1px 6px}}@media(hover:none){{.acts{{visibility:visible}}}}</style><div class=cols><div>{body}</div>{side}</div>'
        super().page(title, body, u)
    def linkify(self, text):
        out=""
        for n,part in enumerate(re.split(r'(https?://[^\s<>"]+)', text)):
            if not n%2: out+=E(part); continue
            x=urlsplit(part); name=parse_qs(x.query).get("path",[""])[0]
            if re.fullmatch(r"/file/\d+",x.path) and name: out+=f'<a href="{E(x.path+"?"+x.query)}">📄 {E(name)}</a>'
            else: out+=f'<a href="{E(part)}" target=_blank rel="noopener noreferrer">{E(part)}</a>'
        return out
    def messages(self, pid):
        out=""
        for m in reversed(q("select m.*,u.name from messages m join users u on u.id=m.user where project=? order by m.id desc limit 100", pid)):
            link=f'<br><a href="/file/{pid}?path={quote(m["file"])}">📄 {E(m["file"])}</a>' if m["file"] else ""
            out+=f'<div class=row><strong>{E(m["name"])}</strong> <small>{both(m["at"])}</small><br>{self.linkify(m["body"])}{link}</div>'
        return out or "<p>No messages yet.</p>"
    def upload(self, pid):
        from email.parser import BytesParser
        from email.policy import default
        u=self.user(); n=int(self.headers.get("Content-Length",0))
        if not u: return self.go("/")
        if n>50_000_000: self.close_connection=True; return self.page("Too large","<p>The limit is 50 MB. Copy big files into the folder directly.</p>",u)
        if pid and not q("select 1 from projects where id=?",pid): return self.send(b"Not found",404)
        if not pid and not u["admin"]: return self.send(b"Admin only",403)
        msg=BytesParser(policy=default).parsebytes(b"Content-Type: "+self.headers["Content-Type"].encode()+b"\r\n\r\n"+self.rfile.read(n))
        parts={p.get_param("name",header="content-disposition"):p for p in msg.iter_parts()}
        text=lambda k: parts[k].get_payload(decode=True).decode("utf-8","replace").strip() if k in parts else ""
        name=((parts["file"].get_filename() if "file" in parts else "") or "").replace("\\","/").split("/")[-1]
        name="".join(c for c in name if c not in '<>:"|?*' and ord(c)>31).strip(". ")
        path=text("share"); note=text("body")
        if name and pid:
            try:
                d=os.path.join(folder(pid),"uploads"); os.makedirs(d,exist_ok=True)
                stem,ext=os.path.splitext(name); i=1
                while os.path.exists(os.path.join(d,name)): i+=1; name=f"{stem} ({i}){ext}"
                with open(os.path.join(d,name),"xb") as f: f.write(parts["file"].get_payload(decode=True))
            except OSError: return self.page("Upload failed","<p>The file could not be saved.</p>",u)
            path="uploads/"+name
        if note or path:
            reply=text("reply")
            q("insert into messages(project,user,body,file,at,reply) values(?,?,?,?,?,?)",pid,u["id"],note,path,f"{dt.datetime.now():%Y-%m-%d %H:%M}",int(reply) if reply.isdigit() else None)
        self.go(f"/p/{pid}")
    def send(self, body, code=200, headers={}, ctype="text/html; charset=utf-8"):
        super().send(body.replace(b">Sign out</a></nav>",b">Log out</a></nav>").replace(b'<a href="/p/0">',b'<a href="/attendance">Attendance and leave</a><a href="/p/0">') if ctype.startswith("text/html") else body, code, headers, ctype)
    def go(self, to, cookie=None):
        h = {"Location": to}
        if cookie and cookie.startswith("s=") and "Max-Age" not in cookie:
            cookie+="; Max-Age=15552000"
            ref=urlsplit(self.headers.get("Referer",""))
            if ref.path=="/punch": h["Location"]="/punch?"+ref.query
        if cookie: h["Set-Cookie"] = cookie+"; HttpOnly; SameSite=Lax; Path=/"
        self.send(b"", 303, h)
    def cookie(self, name):
        return dict(x.strip().split("=",1) for x in self.headers.get("Cookie","").split(";") if "=" in x).get(name)
    def at_server(self):
        return self.client_address[0] in ("127.0.0.1", self.connection.getsockname()[0])
    def in_office(self):
        a = ipaddress.ip_address(self.client_address[0]); return a.is_private

    def do_GET(self):
        url = urlsplit(self.path); args = {k:v[0] for k,v in parse_qs(url.query).items()}
        if url.path=="/logout": q("delete from sessions where token=?", self.cookie("s"))
        u = self.user()
        m=re.fullmatch(r"/file/(\d+)",url.path)
        if u and m and os.name=="nt" and self.at_server() and "img" not in args:
            try:
                root=folder(int(m[1])); rel=args.get("path",""); app.inside(root,rel)
                f=os.path.normpath(os.path.join(root,rel))
                if rel and os.path.isfile(f):
                    if os.path.splitext(f)[1].lower().lstrip(".") in SAFE: os.startfile(f)
                    else: subprocess.Popen(f'explorer /select,"{f}"')
                    self.send_response(204); return self.end_headers()
            except (OSError,ValueError): pass
        if url.path not in ("/punch","/attendance","/report") or not u: return super().do_GET()
        today = dt.date.today().isoformat()
        if url.path == "/punch":
            r = q("select * from punches where user=? and day=?", u["id"], today)
            done=args.get("done"); body=""
            big=lambda t:f'<p style="background:#d8f3dc;padding:24px;font-size:1.4rem">✅ {t}</p>'
            if done and r: body=big(f'Signed in at {r[0]["tin"]}' if done=="in" else f'Signed out at {r[0]["tout"]}')
            elif r and r[0]["tout"]: body=big(f'Done for today: {r[0]["tin"]} to {r[0]["tout"]}')
            else:
                act="out" if r else "in"
                body=(f'<p>You signed in at {r[0]["tin"]}.</p>' if r else "<p>You have not signed in today.</p>")+form("/punch", f'<input type=hidden name=k value="{E(args.get("k",""))}"><input type=hidden name=act value={act}>', f"Sign {act} for work")
                body+="<style>main form button{width:100%;padding:24px;font-size:1.4rem}</style>"
            return self.page(u["name"], body, u)
        if url.path == "/report":
            if not u["admin"]: return self.send(b"Admin only",403)
            try:
                cy,cm=ethmonth(dt.date.today()); y=int(args.get("y",cy)); m=int(args.get("m",cm))
                if not 1<=m<=13: raise ValueError
                rows=report(y,m)
            except (ValueError,OverflowError): return self.send(b"Bad month",400)
            if "csv" in args:
                out=io.StringIO(); w=csv.writer(out); w.writerow([f"{MONTHS[m-1]} {y}"])
                w.writerows([["'"+c if str(c)[:1] in "=+@" else c for c in r] for r in rows])
                return self.send(out.getvalue().encode("utf-8-sig"), headers={"Content-Disposition":f"attachment; filename=attendance-{y}-{m:02}.csv"}, ctype="text/csv")
            opts="".join(f'<option value={i+1}{" selected" if i+1==m else ""}>{n}</option>' for i,n in enumerate(MONTHS))
            body=f'<form action="/report"><select name=m>{opts}</select> <input type=number name=y value={y}> <button>Show</button></form>'
            body+=f'<p><a href="/report?y={y}&m={m}&csv=1">Download for Excel</a></p><p><small>Number = hours, * late, ? no sign out (counted as half day), LV leave, - no record</small></p><div style="overflow-x:auto"><table border=1 cellpadding=4 style="border-collapse:collapse">'+"".join("<tr>"+"".join(f"<td>{E(c)}</td>" for c in r)+"</tr>" for r in rows)+"</table></div>"+f"<p><strong>Total working hours, all staff: {round(sum(r[-4] for r in rows[1:]),1)}</strong></p>"
            return self.page(f"{MONTHS[m-1]} {y}", body, u)
        where, a = ("", ()) if u["admin"] else (" where p.user=?", (u["id"],))
        try:
            cy,cm=ethmonth(dt.date.today()); y=int(args.get("y",cy)); m=int(args.get("m",cm)); greg(y,m,1)
            if not 1<=m<=13: raise ValueError
        except (ValueError,OverflowError): return self.send(b"Bad month",400)
        if u["admin"]:
            staff=q("select * from users where admin=0 order by name")
            who=next((x for x in staff if str(x["id"])==args.get("user")), staff[0] if staff else None)
            opts="".join(f'<option value={x["id"]}{" selected" if who and x["id"]==who["id"] else ""}>{E(x["name"])}</option>' for x in staff)
            body=f'<p><a href="/report">All staff summary</a></p><form action="/attendance"><label>Staff <select name=user onchange="this.form.submit()">{opts}</select></label><input type=hidden name=y value={y}><input type=hidden name=m value={m}> <button>Show</button></form>'
            body+=sheet(who,y,m,f"/attendance?user={who['id']}&") if who else "<p>Add team members first.</p>"
        else:
            body='<div class=row><strong>To sign in or out:</strong> connect to the office Wi-Fi, open your phone camera, point it at the entrance QR code and tap the link.</div>'+sheet(u,y,m,"/attendance?")
        body += "<h2>Leave</h2>"
        for l in q("select p.*,n.name from leaves p join users n on n.id=p.user"+where+" order by p.id desc limit 30", *a):
            btn = "".join(form(f"/leave/{l['id']}", f"<input type=hidden name=status value={s}>", t) for s,t in (("Approved","Approve"),("Rejected","Reject"))) if u["admin"] and l["status"]=="Pending" else ""
            body += f'<div class=row>{E(l["name"])}: {both(l["start"])} to {both(l["end"])}<br>{E(l["reason"])} <strong>{l["status"]}</strong>{btn}</div>'
        if not u["admin"]:
            body += form("/request", "From "+inp("start","From","date")+" To "+inp("end","To","date")+inp("reason","Reason"), "Request leave")
            return self.page("Attendance and leave", body, u)
        people = q("select * from users where admin=0 order by name")
        opts = "".join(f'<option value={p["id"]}>{E(p["name"])}</option>' for p in people)
        body += '<p><a href="/report">Monthly report</a></p><h2>Correct a punch</h2>'+form("/fix", f"<select name=user>{opts}</select>"+inp("day","Date","date")+" In "+inp("tin","In","time")+" Out <input type=time name=tout> "+inp("reason","Reason"), "Save correction")
        body += "<h2>Registered phones</h2>"+"".join(f'<div class=row>{E(d["name"])}{form("/unbind/"+str(d["id"]), "", "Reset phone")}</div>' for d in q("select n.id,n.name from devices d join users n on n.id=d.user"))
        body += "<h2>Working hours</h2>"+form("/settings", "".join(f'<label>{t} <input name={k} value="{E(cfg(k))}"></label><br>' for k,t in (("start","Start time (HH:MM, 24-hour)"),("grace","Grace minutes"),("lunch","Lunch minutes"),("days","Working days"),("url","Office address, e.g. http://192.168.1.10:8080"))), "Save")
        if cfg("url"):
            link = f'{cfg("url").rstrip("/")}/punch?k={cfg("key")}'
            body += f'<h2>Entrance QR code</h2><div id=qr></div><p>{E(link)}</p><script src="https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js"></script><script>new QRCode(qr,document.querySelector("#qr+p").textContent)</script><style>@media print{{main>*:not(#qr){{display:none}}nav{{display:none}}}}</style>'
        self.page("Attendance and leave", body, u)

    def do_POST(self):
        parts = self.path.strip("/").split("/"); act = parts[0]
        if act=="upload":
            o=self.headers.get("Origin")
            if o and urlsplit(o).netloc!=self.headers.get("Host"): return self.send(b"Blocked",403)
            return self.upload(int(parts[1]))
        if act not in ("punch","request","leave","fix","unbind","settings","newproject","location"):
            if act=="reset" and self.user() and self.user()["admin"]: q("delete from sessions where user=?", int(parts[1]))
            return super().do_POST()
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != self.headers.get("Host"): return self.send(b"Blocked",403)
        n = int(self.headers.get("Content-Length",0))
        if n > 20000: return self.send(b"Too large",413)
        f = {k:v[0].strip() for k,v in parse_qs(self.rfile.read(n).decode()).items()}
        u = self.user()
        if not u: return self.go("/")
        def fail(m): self.page("That didn't work", f"<p>{m}</p>", u)
        if act in ("leave","fix","unbind","settings","newproject","location") and not u["admin"]: return self.send(b"Admin only",403)
        i = int(parts[1]) if len(parts)>1 else 0
        now = dt.datetime.now(); day = now.date().isoformat()
        try:
            if act in ("newproject","location"):
                p=location(f.get("loc",""))
                if p is None:
                    typed=f.get("loc","")
                    why="The server cannot find that folder." if not os.path.isdir(typed.strip().strip('"')) else "It is outside the niqu project share."
                    return fail(f"Folder NOT changed. {why} You entered: {E(typed)}<br>Use a path starting with {E(os.path.dirname(app.FILES_DIR))} (not a drive letter such as Z:).")
                if act=="newproject":
                    i=q("insert into projects(name) values(?)", f["name"])
                    if not p: folder(i)
                if p: q("insert or replace into locations values(?,?)", i, p)
                elif act=="location": q("delete from locations where project=?", i)
                return self.go("/" if act=="newproject" else f"/p/{i}?moved=1")
            if act == "punch":
                cookie = None
                if not self.at_server():
                    if not self.in_office() or f.get("k") != cfg("key"): return fail("Connect to the office Wi-Fi and scan the entrance QR code.")
                    mine = q("select token from devices where user=?", u["id"]); d = self.cookie("d")
                    if mine and mine[0]["token"] != d: return fail("This is not your registered phone. Ask the admin to reset it.")
                    if not mine:
                        if d and q("select 1 from devices where token=?", d): return fail("This phone is registered to someone else.")
                        d = secrets.token_urlsafe(24); q("insert into devices values(?,?)", u["id"], d)
                        cookie = f"d={d}; Max-Age=34560000; HttpOnly; SameSite=Lax; Path=/"
                if f.get("act") == "in": q("insert or ignore into punches values(?,?,?,null)", u["id"], day, f"{now:%H:%M}")
                else: q("update punches set tout=? where user=? and day=? and tout is null", f"{now:%H:%M}", u["id"], day)
                return self.send(b"", 303, {"Location":f"/punch?k={quote(f.get('k',''))}&done={'in' if f.get('act')=='in' else 'out'}", **({"Set-Cookie":cookie} if cookie else {})})
            if act == "request":
                a, b = dt.date.fromisoformat(f["start"]), dt.date.fromisoformat(f["end"])
                if b < a: return fail("The end date is before the start date.")
                q("insert into leaves(user,start,end,reason) values(?,?,?,?)", u["id"], str(a), str(b), f.get("reason",""))
            elif act == "leave" and f.get("status") in ("Approved","Rejected"):
                q("update leaves set status=? where id=?", f["status"], i); log(u, f"leave {i} {f['status']}")
            elif act == "fix":
                d = str(dt.date.fromisoformat(f["day"])); tout = f.get("tout") or None
                if tout and tout < f["tin"]: return fail("Punch out is before punch in.")
                old = q("select tin,tout from punches where user=? and day=?", int(f["user"]), d)
                q("insert or replace into punches values(?,?,?,?)", int(f["user"]), d, f["tin"], tout)
                log(u, f"punch user {f['user']} {d}: {tuple(old[0]) if old else None} to {(f['tin'],tout)}; {f.get('reason')}")
            elif act == "unbind": q("delete from devices where user=?", i); log(u, f"reset phone of user {i}")
            elif act == "settings":
                dt.time.fromisoformat(f["start"]); int(f["grace"]); int(f["lunch"])
                for k in DEFAULTS: save(k, f.get(k,""))
        except (ValueError, KeyError): return fail("Check the dates, times and numbers.")
        self.go("/attendance")

CHAT_CSS="""<style>#chat{height:65vh;overflow-y:auto;background:#d9e8d4;padding:10px;display:flex;flex-direction:column;gap:6px}
.b{background:#fff;border-radius:12px;padding:6px 10px;max-width:80%;align-self:flex-start;white-space:pre-wrap;overflow-wrap:anywhere}.me{align-self:flex-end;background:#e3fdd0}
.day{align-self:center;background:#0005;color:#fff;border-radius:12px;padding:0 10px;font-size:.8rem}.pin{position:sticky;top:-10px;background:#fff;padding:6px;border-left:3px solid #2481cc}
.q{border-left:3px solid #2481cc;padding-left:6px;color:#456;font-size:.85rem}.b img{display:block;max-width:100%;max-height:220px}
.tools{font-size:.75rem;text-align:right;color:#567}.tools button{background:none;color:#2481cc;border:0;padding:0 4px}
#send{display:flex;gap:6px;align-items:flex-end;background:#fff;padding:6px}#send textarea{flex:1;resize:none}#clip{cursor:pointer;font-size:1.5rem}dialog textarea{width:100%}</style>"""
JS="""<script>(()=>{const P=PID,$=i=>document.getElementById(i);let last='';
const down=()=>chat.scrollTop=chat.scrollHeight;
async function load(force){let r=await fetch('/messages/'+P);if(!r.ok||r.redirected)return;let t=await r.text();if(t===last)return;
 let end=force||chat.scrollHeight-chat.scrollTop-chat.clientHeight<80;last=t;chat.innerHTML=t;find();if(end)down()}
function find(){let v=$('find').value.toLowerCase();chat.querySelectorAll('.b').forEach(b=>b.hidden=v&&!b.textContent.toLowerCase().includes(v))}
async function post(url,d){let r=await fetch(url,{method:'POST',body:d});if(!r.ok||!r.redirected){alert('Not sent. Check your connection and file size.');return false}await load(true);return true}
const send=$('send'),file=$('file'),box=$('text'),reply=$('reply'),dlg=$('dlg');
const clear=()=>{send.reset();reply.value='';$('info').textContent=''};
const info=()=>{$('info').textContent=(reply.value?'↩ Replying. ':'')+(file&&file.files[0]?'📎 '+file.files[0].name:'')};
if(send){let busy=false;
 send.onsubmit=async e=>{e.preventDefault();if(busy)return;busy=true;if(await post('/upload/'+P,new FormData(send)))clear();busy=false};
 box.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send.requestSubmit()}};
 $('cancel').onclick=clear;
 if(file){file.onchange=info;
  chat.ondragover=e=>e.preventDefault();chat.ondrop=e=>{e.preventDefault();file.files=e.dataTransfer.files;info()};
  box.onpaste=e=>{if(e.clipboardData.files.length){file.files=e.clipboardData.files;info()}}}}
document.addEventListener('click',e=>{let t=e.target,d=new URLSearchParams();
 if(t.matches('.share')){$('dfile').value=t.dataset.file;$('dname').textContent=t.dataset.file;dlg.showModal()}
 if(t.id==='dno')dlg.close();
 if(t.dataset.reply&&send){reply.value=t.dataset.reply;info();box.focus()}
 if(t.dataset.act){if(t.dataset.act==='del'&&!confirm('Delete this message?'))return;d.set('act',t.dataset.act);post('/msg/'+t.dataset.id,d)}});
if(dlg)$('dform').onsubmit=async e=>{e.preventDefault();if(await post('/upload/'+P,new FormData(e.target))){e.target.reset();dlg.close()}};
$('find').oninput=find;load(true);setInterval(load,4000)})()</script>"""

class Chat(App):
    def messages(self, pid):
        me=self.user(); out=""; day=""
        pin=q("select m.body,m.file from pins p join messages m on m.id=p.msg where p.project=?",pid)
        if pin: out=f'<div class=pin>📌 {E((pin[0]["body"] or pin[0]["file"])[:80])}</div>'
        rows=q("select m.*,u.name,r.body rbody,r.file rfile,ru.name rname from messages m join users u on u.id=m.user left join messages r on r.id=m.reply left join users ru on ru.id=r.user where m.project=? order by m.id desc limit 200",pid)
        for m in reversed(rows):
            if m["at"][:10]!=day: day=m["at"][:10]; out+=f'<div class=day>{app.ethiopian(dt.date.fromisoformat(day))}</div>'
            mine=m["user"]==me["id"]
            text="" if mine else f'<strong style="color:hsl({m["user"]*67%360},60%,35%)">{E(m["name"])}</strong><br>'
            if m["rname"]: text+=f'<div class=q>{E(m["rname"])}: {E((m["rbody"] or m["rfile"])[:60])}</div>'
            if m["file"]:
                link=f'/file/{pid}?path={quote(m["file"])}'
                if m["file"].lower().endswith((".png",".jpg",".jpeg",".gif",".webp")): text+=f'<img src="{link}&img=1" alt="">'
                text+=f'<a href="{link}">📄 {E(m["file"].split("/")[-1])}</a><br>'
            text+=self.linkify(m["body"])
            tools=f'<button data-reply={m["id"]}>Reply</button><button data-act=pin data-id={m["id"]}>Pin</button>'
            if mine or me["admin"]: tools+=f'<button data-act=del data-id={m["id"]}>Delete</button>'
            out+=f'<div class="b{" me" if mine else ""}">{text}<div class=tools>{tools} {m["at"][11:]}</div></div>'
        if me: q("insert or replace into seen values(?,?,coalesce((select max(id) from messages where project=?),0))",me["id"],pid,pid)
        return out or "<div class=day>No messages yet</div>"
    def page(self, title, body, u=None):
        route=urlsplit(self.path).path
        if u and re.fullmatch(r"/p/\d+",route) and "<div id=chat>" in body:
            pid=int(route[3:]); w=CHAT_CSS+'<input id=find type=search placeholder="Search messages" style="width:100%"><div id=chat></div>'
            if pid or u["admin"]:
                clip='<label id=clip title="Attach a file">📎<input type=file id=file name=file hidden></label>' if pid else ""
                w+=f'<small id=info></small><form id=send>{clip}<input type=hidden name=reply id=reply><textarea id=text name=body rows=1 placeholder="Message"></textarea><button type=button id=cancel title="Clear">✕</button><button title="Send">➤</button></form>'
            w+='<dialog id=dlg><form id=dform><p id=dname></p><input type=hidden name=share id=dfile><textarea name=body placeholder="Add a note (optional)"></textarea><button>Send</button> <button type=button id=dno>Cancel</button></form></dialog>'
            w+=JS.replace("PID",str(pid))
            body=re.sub(r"<div id=chat>.*</script>",lambda m:w,body,flags=re.S)
        if u and title=="Projects":
            rows=""
            for p in q("select p.id,p.name,m.body,m.file,m.at from projects p left join messages m on m.id=(select max(id) from messages where project=p.id) order by m.at desc,p.name"):
                rows+=f'<a class=row style="display:flex;gap:12px;text-decoration:none" href="/p/{p["id"]}"><b style="width:44px;height:44px;flex:none;border-radius:50%;background:hsl({p["id"]*67%360},55%,45%);color:#fff;text-align:center;line-height:44px">{E(p["name"][:1].upper())}</b><span><strong>{E(p["name"])}</strong>{self.badge(u,p["id"])}<br><small>{E((p["body"] or p["file"] or "No messages yet")[:60])}</small></span></a>'
            body=re.sub(r'(<div class=row><a href="/p/\d+">.*?</div>)+',lambda m:rows,body)
        super().page(title, body, u)
    def do_POST(self):
        parts=self.path.strip("/").split("/")
        if parts[0]!="msg": return super().do_POST()
        o=self.headers.get("Origin"); u=self.user()
        if not u or (o and urlsplit(o).netloc!=self.headers.get("Host")): return self.send(b"Blocked",403)
        f=parse_qs(self.rfile.read(min(int(self.headers.get("Content-Length",0)),1000)).decode())
        m=q("select * from messages where id=?",int(parts[1]))
        if not m: return self.send(b"Not found",404)
        m=m[0]; act=f.get("act",[""])[0]
        if act=="pin": q("insert or replace into pins values(?,?)",m["project"],m["id"])
        elif act=="del" and (u["admin"] or u["id"]==m["user"]): q("delete from messages where id=?",m["id"])
        self.go(f'/p/{m["project"]}')

STATUS=["Draft","Under review","Pending","Sent","Received","Replied","Closed","Cancelled"]
def sel(name,items,cur):
    return f"<select name={name}>"+"".join(f'<option value="{E(v)}"{" selected" if str(v)==str(cur) else ""}>{E(t)}</option>' for v,t in items)+"</select>"
LETTERS = r"\\Niqu-server\niqu project\Admin\letter" if os.name=="nt" else os.path.join(app.BASE,"letter")
def scans():
    os.makedirs(LETTERS,exist_ok=True)
    for old in (os.path.join(app.BASE,"letters"), os.path.join(app.FILES_DIR,"Letters")):
        for r in q("select scan from letters where scan!=''"):
            a,b=os.path.join(old,r["scan"]),os.path.join(LETTERS,r["scan"])
            if os.path.isfile(a) and not os.path.exists(b): shutil.move(a,b)
    return LETTERS
def ltable(rows):
    nos={r["id"]:r["no"] for r in q("select id,no from letters")}
    replied={}
    for r in q("select id,no,reply from letters where reply is not null"): replied.setdefault(r["reply"],[]).append(r)
    link=lambda i,t:f'<a href="/letters/{i}">{E(t)}</a>'
    return table(["Number","In / Out","Date","From / To","Subject","Status","Replies to","Replied by","Remark","Scan"],
      [[link(r["id"],r["no"]),"In" if r["dir"]=="IN" else "Out",f'<span style="white-space:nowrap">{r["date"]}</span>',E(r["other"]),E(r["subject"]),r["status"],
        link(r["reply"],nos[r["reply"]]) if r["reply"] in nos else "",", ".join(link(x["id"],x["no"]) for x in replied.get(r["id"],[])),E(r["remark"]),
        f'<a href="/letterscan/{r["id"]}?view=1" target=_blank>📎 View</a>' if r["scan"] else ""] for r in rows])

VIEW={".pdf":"application/pdf",".png":"image/png",".jpg":"image/jpeg",".jpeg":"image/jpeg",".gif":"image/gif",".webp":"image/webp"}
def preview(l):
    if not l.get("scan"): return "<p><small>No scanned copy attached.</small></p>"
    u=f'/letterscan/{l["id"]}'; kind=VIEW.get(os.path.splitext(l["scan"])[1].lower(),"")
    show=f'<img src="{u}?view=1" alt="Scanned letter" style="max-width:100%">' if kind.startswith("image") else f'<iframe src="{u}?view=1" title="Scanned letter" style="width:100%;height:600px;border:1px solid #9bb3ac"></iframe>' if kind else ""
    return f'<h2>Scanned copy</h2><p>📎 {E(l["scan"])} · <a href="{u}">Download / open folder</a></p>{show}'
PROGRESS="""<progress id=prog max=100 value=0 hidden style="width:100%"></progress><p id=stat></p><script>(()=>{const f=document.getElementById('lform');
const file=f.querySelector('[name=scan]'),btn=f.querySelector('button');
file.onchange=()=>{const x=file.files[0];stat.textContent=x?'Selected: '+x.name+' ('+(x.size/1048576).toFixed(1)+' MB)':''};
f.onsubmit=e=>{e.preventDefault();const x=new XMLHttpRequest();btn.disabled=true;prog.hidden=false;stat.textContent='Saving...';
const fail=m=>{btn.disabled=false;prog.hidden=true;stat.textContent=m};
x.upload.onprogress=v=>{if(v.lengthComputable){const p=Math.round(100*v.loaded/v.total);prog.value=p;stat.textContent=p<100?'Uploading '+p+'%':'Saving to the server...'}};
x.onload=()=>{if(x.status===200&&/[/]letters[/][0-9]+$/.test(x.responseURL))location.href=x.responseURL+'?saved=1';
else{const d=new DOMParser().parseFromString(x.responseText,'text/html');const m=d.querySelector('main p');fail('NOT SAVED. '+(m?m.textContent:x.responseText.slice(0,100)))}};
x.onerror=()=>fail('NOT SAVED. Connection lost or file too large.');
x.open('POST',f.action);x.send(new FormData(f))}})()</script>"""

class Letters(Chat):
    def letter_form(self, l, i):
        v=lambda k:E(l.get(k) or "")
        others=[("","(none)")]+[(x["id"],f'{x["no"]} {x["subject"][:40]}') for x in q("select * from letters where id!=? order by id desc",i)]
        return (f'<form id=lform method=post action="/letter/{i}" enctype="multipart/form-data"><style>form input,form select{{width:100%}}</style>'
          f'<p>In / Out {sel("dir",[("IN","Incoming"),("OUT","Outgoing")],l.get("dir","IN"))}</p>'
          f'<p>Letter number (blank = automatic)<input name=no value="{v("no")}"></p>'
          f'<p>Date<input type=date name=date value="{l.get("date") or dt.date.today()}" required></p>'
          f'<p>From / To<input name=other value="{v("other")}" required></p><p>Subject<input name=subject value="{v("subject")}" required></p>'
          f'<p>Status {sel("status",[(x,x) for x in STATUS],l.get("status","Received"))}</p>'
          f'<p>Reply to letter {sel("reply",others,l.get("reply") or "")}</p>'
          f'<p>Remark<input name=remark value="{v("remark")}"></p><p>Scanned copy<input type=file name=scan></p><button>Save letter</button></form>'+PROGRESS)

    def do_GET(self):
        url=urlsplit(self.path); p=url.path; u=self.user(); a={k:v[0] for k,v in parse_qs(url.query).items()}
        if not u or not (p=="/letters" or p.startswith(("/letters/","/letterscan/"))): return super().do_GET()
        if not u["admin"]: return self.send(b"Admin only",403)
        tail=p.split("/")[-1]; found=q("select * from letters where id=?",int(tail)) if tail.isdigit() else []
        if p.startswith("/letterscan/"):
            f=os.path.join(scans(),found[0]["scan"]) if found and found[0]["scan"] else ""
            if not os.path.isfile(f): return self.send(b"Not found",404)
            kind=VIEW.get(os.path.splitext(f)[1].lower())
            if "view" in a and kind:
                with open(f,"rb") as h: return self.send(h.read(),headers={"X-Content-Type-Options":"nosniff","Content-Disposition":"inline"},ctype=kind)
            if os.name=="nt" and self.at_server():
                subprocess.Popen(f'explorer /select,"{os.path.normpath(f)}"'); self.send_response(204); return self.end_headers()
            with open(f,"rb") as h: data=h.read()
            return self.send(data,headers={"Content-Disposition":"attachment; filename*=UTF-8\'\'"+quote(found[0]["scan"])},ctype="application/octet-stream")
        if tail=="new":
            o=q("select * from letters where id=?",a.get("reply",0))
            seed={"reply":o[0]["id"],"dir":"OUT" if o[0]["dir"]=="IN" else "IN","other":o[0]["other"],"subject":"Re: "+o[0]["subject"],"status":"Draft" if o[0]["dir"]=="IN" else "Received"} if o else {}
            return self.page("Register a letter (new form)",self.letter_form(seed,0),u)
        if found:
            l=dict(found[0])
            body=ltable([l])
            if "saved" in a: body=f'<p style="background:#d8f3dc;padding:16px">✅ Letter {E(l["no"])} saved{" with its scanned copy" if l["scan"] else ""}.</p>'+body
            body+=preview(l)
            body+=f'<p><a href="/letters/new?reply={l["id"]}">↩ Register a reply</a></p>'
            for title,rows in (("Replies to",q("select * from letters where id=?",l["reply"])),("Replied by",q("select * from letters where reply=?",l["id"]))):
                if rows: body+=f"<h2>{title}</h2>"+ltable(rows)
            body+="<details><summary>Edit this letter</summary>"+self.letter_form(l,l["id"])+"</details><h2>History</h2>"
            body+="".join(f'<small>{E(h["at"])} {E(h["who"])}: {E(h["what"])}</small><br>' for h in q("select * from audit where what like ?",f'letter #{l["id"]} %'))
            return self.page(l["no"],body,u)
        if p!="/letters": return self.send(b"Not found",404)
        rows=q("select * from letters order by date desc,id desc"); find=a.get("find","").lower(); d=a.get("dir",""); st=a.get("status","")
        rows=[r for r in rows if (not d or r["dir"]==d) and (not st or r["status"]==st) and find in " ".join(str(r[k]) for k in ("no","other","subject","remark")).lower()]
        if "csv" in a:
            out=io.StringIO(); w=csv.writer(out); w.writerow(["Number","In/Out","Date","From/To","Subject","Status","Replies to","Remark"])
            nos={r["id"]:r["no"] for r in q("select id,no from letters")}
            for r in rows:
                c=[r["no"],r["dir"],r["date"],r["other"],r["subject"],r["status"],nos.get(r["reply"],""),r["remark"]]
                w.writerow(["'"+x if str(x)[:1] in ("=","+","-","@") else x for x in c])
            return self.send(out.getvalue().encode("utf-8-sig"),headers={"Content-Disposition":"attachment; filename=letters.csv"},ctype="text/csv")
        body=(f'<p><a href="/letters/new">➕ Register a letter</a> · <a href="/letters?{E(url.query)}&csv=1">Download for Excel</a></p><form action="/letters"><input name=find placeholder="Search" value="{E(find)}"> '
          +sel("dir",[("","In and out"),("IN","Incoming"),("OUT","Outgoing")],d)+" "+sel("status",[("","Any status")]+[(x,x) for x in STATUS],st)+" <button>Filter</button></form>")
        self.page("Letters","<style>main{max-width:1200px}</style>"+body+(ltable(rows) if rows else "<p>No letters found.</p>"),u)

    def do_POST(self):
        parts=self.path.strip("/").split("/")
        if parts[0]!="letter": return super().do_POST()
        from email.parser import BytesParser
        from email.policy import default
        u=self.user(); o=self.headers.get("Origin"); n=int(self.headers.get("Content-Length",0))
        if not u or not u["admin"] or (o and urlsplit(o).netloc!=self.headers.get("Host")) or n>30_000_000: self.close_connection=True; return self.send(b"Not allowed (sign in; 30 MB limit)",403)
        msg=BytesParser(policy=default).parsebytes(b"Content-Type: "+self.headers["Content-Type"].encode()+b"\r\n\r\n"+self.rfile.read(n))
        P={x.get_param("name",header="content-disposition"):x for x in msg.iter_parts()}
        f=lambda k:P[k].get_payload(decode=True).decode("utf-8","replace").strip() if k in P else ""
        i=int(parts[1]); old=q("select * from letters where id=?",i)
        fail=lambda m:self.page("Not saved",f"<p>{m} Use your browser\'s Back button.</p>",u)
        try: d=dt.date.fromisoformat(f("date"))
        except ValueError: return fail("Check the date.")
        kind="OUT" if f("dir")=="OUT" else "IN"; no=f("no")
        if not no:
            stem=f"{kind}-{d.year}-"; k=1
            while q("select 1 from letters where no=?",f"{stem}{k:03}"): k+=1
            no=f"{stem}{k:03}"
        if q("select 1 from letters where no=? and id!=?",no,i): return fail("That letter number is already used.")
        if not f("other") or not f("subject"): return fail("From/To and subject are required.")
        scan=old[0]["scan"] if old else ""
        name=((P["scan"].get_filename() if "scan" in P else "") or "").replace("\\","/").split("/")[-1]
        if name:
            ext=re.sub(r"[^.A-Za-z0-9]","",os.path.splitext(name)[1])[:6]
            scan=re.sub(r"[^\w-]","_",no)+"_"+secrets.token_hex(3)+ext
            try:
                with open(os.path.join(scans(),scan),"xb") as h: h.write(P["scan"].get_payload(decode=True))
            except OSError: return fail("The scan could not be saved to the Admin letter folder on the server.")
        reply=int(f("reply")) if f("reply").isdigit() else None; status=f("status") if f("status") in STATUS else "Pending"
        keep=lambda k:old[0][k] if old else None
        vals=(no,kind,str(d),f("other"),f("subject"),keep("ref"),keep("content"),f("remark"),status,keep("due"),reply,keep("project"),scan)
        cols="no,dir,date,other,subject,ref,content,remark,status,due,reply,project,scan"
        if old: q("update letters set "+",".join(c+"=?" for c in cols.split(","))+" where id=?",*vals,i)
        else: i=q(f"insert into letters({cols}) values({','.join('?'*13)})",*vals)
        if reply and status in ("Sent","Received","Closed"): q("update letters set status='Replied' where id=? and dir!=?",reply,kind)
        log(u,f"letter #{i} {'edited' if old else 'registered'}: {no}, {status}")
        self.go(f"/letters/{i}")

from decimal import Decimal
CATS=["Client payment","Materials","Labour","Salaries","Subcontractor","Transport","Equipment","Rent","Utilities","Tax and fees","Office supplies","Other"]
RECEIPTS=os.path.join(app.BASE,"receipts")
prev_backup=app.backup
def fin_backup():
    prev_backup()
    shutil.copytree(scans(),os.path.join(app.BACKUP_DIR,"letters"),dirs_exist_ok=True)
    if os.path.isdir(RECEIPTS): shutil.copytree(RECEIPTS,os.path.join(app.BACKUP_DIR,"receipts"),dirs_exist_ok=True)
app.backup=fin_backup
birr=lambda c:f"{c/100:,.2f}"
def cents(t):
    v=int((Decimal(t.replace(",","") or "0")*100).to_integral_value())
    if not 0<=v<10**15: raise ValueError
    return v
def bar(label,value,top,color="#14463c",text=None):
    w=min(100,100*value/top) if top else 0
    return f'<div><small>{E(label)}: {text or birr(value)}</small><div style="background:#e2e9e7"><div style="width:{w:.1f}%;height:10px;background:{color}"></div></div></div>'
def table(head,rows):
    return '<div style="overflow-x:auto"><table border=1 cellpadding=5 style="border-collapse:collapse;background:#fff;width:100%"><tr>'+"".join(f"<th>{h}" for h in head)+"".join("<tr>"+"".join(f"<td>{c}" for c in r) for r in rows)+"</table></div>"
def summary():
    today=dt.date.today().isoformat(); basis=cfg("basis") or "contract"; target=int(cfg("margin") or 15)
    E_=q("select * from fin where void=0")
    P={p["id"]:dict({"client":"","contract":0,"budget":0,"progress":0,"start":"","end":""},**{k:v for k,v in dict(p).items() if v is not None}) for p in q("select p.id,p.name,f.client,f.contract,f.budget,f.progress,f.start,f.end from projects p left join finproj f on f.project=p.id")}
    for p in P.values(): p.update(cost=0,got=0,owed=0,topay=0,share=0,overdue=0)
    for e in E_:
        p=P.get(e["project"])
        if p:
            if e["kind"]=="Income": p["got" if e["paid"] else "owed"]+=e["amount"]
            else:
                p["cost"]+=e["amount"]; p["topay"]+=0 if e["paid"] else e["amount"]
            if e["kind"]=="Income" and not e["paid"] and e["due"] and e["due"]<today: p["overdue"]+=e["amount"]
        elif e["kind"]=="Expense":
            on=[x for x in P.values() if (not x["start"] or x["start"]<=e["date"]) and (not x["end"] or e["date"]<=x["end"])]
            w=[1 if basis=="equal" else x[basis] for x in on]
            if not sum(w): w=[1]*len(on)
            for x,n in zip(on,w): x["share"]+=e["amount"]*n//sum(w)
    for p in P.values():
        c=p["contract"]; used=100*p["cost"]/p["budget"] if p["budget"] else 0
        p["profit"]=p["got"]-p["cost"]-p["share"]
        red=[];amber=[]
        if p["profit"]<0: red.append("Expenses are more than money received: collect payments or limit spending.")
        if p["budget"] and p["cost"]>p["budget"]: red.append("Over budget: approve any further spending yourself.")
        if p["got"] and 0<=p["profit"]<p["got"]*target/100: amber.append(f"Margin below {target}%: check the largest cost categories.")
        if p["budget"] and used>p["progress"]+10: amber.append(f"Spent {used:.0f}% of budget at {p['progress']}% progress.")
        if p["overdue"]: amber.append(f"Client payment overdue ({birr(p['overdue'])}): follow up.")
        p["used"]=used; p["why"]=red+amber
        p["flag"]="🔴" if red else "🟠" if amber else "🟢" if c or p["got"] else "⚪"
    return P,E_

class Finance(Letters):
    def send(self, body, code=200, headers={}, ctype="text/html; charset=utf-8"):
        if ctype.startswith("text/html") and b"<nav>" in body:
            u=self.user()
            if u and u["admin"]: body=body.replace(b'<a href="/p/0">',b'<a href="/letters">Letters</a><a href="/finance">Finance</a><a href="/p/0">',1)
        try: super().send(body,code,headers,ctype)
        except ConnectionError: self.close_connection=True  # browser closed early: harmless
    def entry_form(self,e,i):
        d=dt.date.fromisoformat(e["date"]) if e.get("date") else dt.date.today(); y,m=ethmonth(d)
        v=lambda k:E(e.get(k) or "")
        pr=[(0,"General expense / company")]+[(x["id"],x["name"]) for x in q("select * from projects order by name")]
        return (f'<form method=post action="/fin/entry/{i}" enctype="multipart/form-data">'
          f'<p>{sel("kind",[("Expense","Expense"),("Income","Income")],e.get("kind","Expense"))} {sel("project",pr,e.get("project",0))} {sel("category",[(c,c) for c in CATS],e.get("category","Materials"))}</p>'
          f'<p>Amount (Birr) <input name=amount inputmode=decimal required value="{e["amount"]/100 if e.get("amount") else ""}"></p>'
          f'<p>Date (Ethiopian) <input type=number name=ed value={(d-greg(y,m,1)).days+1} style="width:5em"> {sel("em",list(enumerate(MONTHS,1)),m)} <input type=number name=ey value={y} style="width:6em"> or Gregorian <input type=date name=gd></p>'
          f'<p>{sel("paid",[(1,"Paid / received"),(0,"Not yet paid")],e.get("paid",1))} Due date <input type=date name=due value="{v("due")}"></p>'
          f'<p><input name=party placeholder="Paid to / received from" value="{v("party")}"> {sel("method",[(x,x) for x in ("Bank","Cash","Cheque","Mobile money")],e.get("method","Bank"))} <input name=ref placeholder="Receipt / invoice no." value="{v("ref")}"></p>'
          f'<p><input name=note size=50 placeholder="Description" value="{v("note")}"></p><p>Receipt scan <input type=file name=file></p>'
          +(f'<p><label><input type=checkbox name=void value=1{" checked" if e.get("void") else ""}> Void this entry</label></p>' if i else "")+"<button>Save</button></form>")
    def rows(self,E_):
        n={x["id"]:x["name"] for x in q("select * from projects")}
        return table(["Date","Type","Project","Category","Amount","Party / note",""],[[two(e["date"]),e["kind"]+("" if e["paid"] else " (unpaid)")+(" VOID" if e["void"] else ""),E(n.get(e["project"],"General")),E(e["category"]),birr(e["amount"]),E(f'{e["party"]} {e["note"]} {e["ref"]}')+(f' <a href="/finance/receipt/{e["id"]}">📎</a>' if e["file"] else ""),f'<a href="/finance/entry/{e["id"]}">Edit</a>'] for e in E_])

    def do_GET(self):
        url=urlsplit(self.path); p=url.path; u=self.user(); a={k:v[0] for k,v in parse_qs(url.query).items()}
        if not (p=="/finance" or p.startswith("/finance/")) or not u: return super().do_GET()
        if not u["admin"]: return self.send(b"Admin only",403)
        parts=p.strip("/").split("/"); i=int(parts[2]) if len(parts)>2 and parts[2].isdigit() else 0
        menu='<p><a href="/finance">Dashboard</a> · <a href="/finance/entry/0">➕ Add income or expense</a> · <a href="/finance/entries">All entries</a></p>'
        kind=parts[1] if len(parts)>1 else ""
        one=q("select * from fin where id=?",i)
        if kind=="receipt":
            f=os.path.join(RECEIPTS,one[0]["file"]) if one and one[0]["file"] else ""
            if not os.path.isfile(f): return self.send(b"Not found",404)
            with open(f,"rb") as h: return self.send(h.read(),headers={"Content-Disposition":"attachment; filename="+one[0]["file"]},ctype="application/octet-stream")
        if kind=="entry":
            seed=dict(one[0]) if one else {"project":int(a["project"])} if a.get("project","").isdigit() else {}
            hist="".join(f'<small>{E(h["at"])}: {E(h["what"])}</small><br>' for h in q("select * from audit where what like ?",f"finance #{i} %"))
            return self.page("Edit entry" if i else "New entry",menu+self.entry_form(seed,i)+hist,u)
        P,E_=summary()
        if kind=="entries":
            find=a.get("find","").lower(); names={k:v["name"] for k,v in P.items()}
            all_=[e for e in q("select * from fin order by date desc,id desc") if find in f'{names.get(e["project"],"General")} {e["kind"]} {e["category"]} {e["party"]} {e["note"]} {e["ref"]} {"" if e["paid"] else "unpaid"}'.lower()]
            if "csv" in a:
                out=io.StringIO(); w=csv.writer(out); w.writerow(["Gregorian","Ethiopian","Type","Project","Category","Amount","Paid","Party","Note","Ref","Void"])
                safe=lambda t:"'"+t if t[:1] in ("=","+","-","@") else t
                for e in all_: w.writerow([e["date"],app.ethiopian(dt.date.fromisoformat(e["date"])),e["kind"],safe(names.get(e["project"],"General")),e["category"],e["amount"]/100,"yes" if e["paid"] else "no",safe(e["party"]),safe(e["note"]),safe(e["ref"]),"yes" if e["void"] else ""])
                return self.send(out.getvalue().encode("utf-8-sig"),headers={"Content-Disposition":"attachment; filename=finance.csv"},ctype="text/csv")
            return self.page("All entries",menu+f'<form><input name=find value="{E(find)}" placeholder="Search project, category, unpaid..."> <button>Search</button></form><p><a href="/finance/entries?{E(url.query)}&csv=1">Download for Excel</a></p>'+self.rows(all_),u)
        if kind=="p" and i in P:
            x=P[i]
            body=menu+f'<p><a href="/finance/entry/0?project={i}">➕ Add entry for this project</a></p><div class=row>{x["flag"]} Received {birr(x["got"])} · Client owes {birr(x["owed"])} · Direct cost {birr(x["cost"])} · Unpaid bills {birr(x["topay"])} · General share {birr(x["share"])} · <strong>Profit {birr(x["profit"])}</strong></div>'
            body+="".join(f"<p class=warn>{E(w)}</p>" for w in x["why"])
            body+=bar("Budget used",x["cost"],x["budget"],"#c2410c",f'{x["used"]:.0f}%')+bar("Work progress",x["progress"],100,text=f'{x["progress"]}%')+bar("Contract collected",x["got"],x["contract"])
            cats={}
            for e in E_:
                if e["project"]==i and e["kind"]=="Expense": cats[e["category"]]=cats.get(e["category"],0)+e["amount"]
            body+="<h2>Costs by category</h2>"+"".join(bar(k,v,max(cats.values())) for k,v in sorted(cats.items(),key=lambda t:-t[1]))
            body+=f'<h2>Project details</h2><form method=post action="/fin/project/{i}">'+"".join(f'<p>{t} <input name={k} type={ty} value="{E(val)}"></p>' for k,t,ty,val in (("client","Client","text",x["client"]),("contract","Contract amount","text",x["contract"]/100),("budget","Cost budget","text",x["budget"]/100),("progress","Work progress %","number",x["progress"]),("start","Start date","date",x["start"]),("end","End date","date",x["end"])))+"<button>Save details</button></form>"
            body+="<h2>Entries</h2>"+self.rows(sorted([e for e in E_ if e["project"]==i],key=lambda e:e["date"],reverse=True))
            return self.page(x["name"],body,u)
        tot=lambda k,paid=None:sum(e["amount"] for e in E_ if e["kind"]==k and (paid is None or e["paid"]==paid))
        general=sum(e["amount"] for e in E_ if e["kind"]=="Expense" and e["project"] not in P)
        body=menu+"".join(f'<div class=row>{k}: <strong>{birr(v)}</strong></div>' for k,v in (("Cash position (received less paid)",tot("Income",1)-tot("Expense",1)),("Total income, incl. unpaid",tot("Income")),("Total expenses",tot("Expense")),("of which general expenses",general),("Profit (received less all expenses)",tot("Income",1)-tot("Expense")),("Clients owe you",tot("Income",0)),("You owe",tot("Expense",0))))
        body+="<h2>Projects</h2>"+table(["","Project","Contract","Received","Direct cost","General share","Profit","Needs attention"],[[x["flag"],f'<a href="/finance/p/{k}">{E(x["name"])}</a>',birr(x["contract"]),birr(x["got"]),birr(x["cost"]),birr(x["share"]),birr(x["profit"]),E(" ".join(x["why"]) or ("" if x["contract"] else "Add contract details"))] for k,x in sorted(P.items(),key=lambda t:"🔴🟠🟢⚪".index(t[1]["flag"]))])
        months={}
        for e in E_:
            if e["paid"]:
                k=ethmonth(dt.date.fromisoformat(e["date"])); months.setdefault(k,[0,0])[e["kind"]=="Expense"]+=e["amount"]
        top=max([max(v) for v in months.values()] or [0])
        body+="<h2>Monthly cash flow</h2>"+"".join(f"<p><strong>{MONTHS[m-1]} {y}</strong></p>"+bar("In",v[0],top,"#15803d")+bar("Out",v[1],top,"#b91c1c") for (y,m),v in sorted(months.items())[-12:])
        body+=f'<h2>Rules</h2><form method=post action="/fin/rules/0">Share general expenses {sel("basis",[("contract","by contract value"),("budget","by cost budget"),("equal","equally")],cfg("basis") or "contract")} Target margin % <input type=number name=margin value="{E(cfg("margin") or 15)}"> <button>Save</button></form>'
        self.page("Finance",body,u)

    def do_POST(self):
        parts=self.path.strip("/").split("/")
        if parts[0]!="fin": return super().do_POST()
        u=self.user(); o=self.headers.get("Origin"); n=int(self.headers.get("Content-Length",0))
        if not u or not u["admin"] or (o and urlsplit(o).netloc!=self.headers.get("Host")) or n>20_000_000: self.close_connection=True; return self.send(b"Not allowed",403)
        raw=self.rfile.read(n); ctype=self.headers.get("Content-Type",""); upload=None
        if ctype.startswith("multipart"):
            from email.parser import BytesParser
            from email.policy import default
            F={}
            for x in BytesParser(policy=default).parsebytes(b"Content-Type: "+ctype.encode()+b"\r\n\r\n"+raw).iter_parts():
                k=x.get_param("name",header="content-disposition"); data=x.get_payload(decode=True)
                if k=="file": upload=(x.get_filename(),data)
                else: F[k]=data.decode("utf-8","replace").strip()
        else: F={k:v[0].strip() for k,v in parse_qs(raw.decode()).items()}
        f=lambda k:F.get(k,""); kind=parts[1]; i=int(parts[2])
        try:
            if kind=="rules":
                save("basis",f("basis") if f("basis") in ("contract","budget","equal") else "contract"); save("margin",str(int(f("margin")))); log(u,"finance rules changed"); return self.go("/finance")
            if kind=="project":
                old=q("select * from finproj where project=?",i)
                new=(i,f("client"),cents(f("contract")),cents(f("budget")),max(0,min(100,int(f("progress") or 0))),f("start"),f("end"))
                q("insert or replace into finproj values(?,?,?,?,?,?,?)",*new); log(u,f"finance project {i}: {tuple(old[0]) if old else None} to {new}"); return self.go(f"/finance/p/{i}")
            if f("gd"): d=dt.date.fromisoformat(f("gd"))
            else:
                y,m,day=int(f("ey")),int(f("em")),int(f("ed"))
                if not (1<=m<=13 and 1<=day<=(30 if m<13 else 6 if y%4==3 else 5)): raise ValueError
                d=greg(y,m,day)
            amount=cents(f("amount"))
            if not amount: raise ValueError
            old=q("select * from fin where id=?",i); file=old[0]["file"] if old else ""
            if upload and upload[0]:
                os.makedirs(RECEIPTS,exist_ok=True)
                file=secrets.token_hex(8)+re.sub(r"[^.A-Za-z0-9]","",os.path.splitext(upload[0])[1])[:6]
                with open(os.path.join(RECEIPTS,file),"wb") as h: h.write(upload[1])
            vals=(str(d),"Income" if f("kind")=="Income" else "Expense",int(f("project")),f("category"),amount,f("party"),f("note"),f("method"),f("ref"),int(f("paid")=="1"),f("due"),file,int(f("void")=="1"))
            if old:
                q("update fin set date=?,kind=?,project=?,category=?,amount=?,party=?,note=?,method=?,ref=?,paid=?,due=?,file=?,void=? where id=?",*vals,i)
            else: i=q("insert into fin values(null,?,?,?,?,?,?,?,?,?,?,?,?,?)",*vals)
            log(u,f"finance #{i} saved: {vals[1]} {birr(amount)} {vals[0]} paid={vals[9]} void={vals[12]}"+(f" (was {birr(old[0]['amount'])} {old[0]['date']})" if old else ""))
        except (ValueError,ArithmeticError): return self.page("Not saved","<p>Check the amount, date and numbers, then go back and try again.</p>",u)
        self.go("/finance/entries")

import json
UI=r'''<!doctype html><meta charset=utf-8><title>Niqu Office</title><style>
:root{--bg:#fff;--fg:#17212b;--mu:#7a8894;--ln:#e4e8ec;--chat:#dfe8d8;--me:#e6fdd4;--in:#fff;--ac:#2a8bd0}
.dark{--bg:#17212b;--fg:#eef2f5;--mu:#8696a5;--ln:#0e1621;--chat:#0e1621;--me:#2b5278;--in:#182533;--ac:#5eb5f7}
*{box-sizing:border-box}body{margin:0;height:100vh;display:grid;grid-template-columns:64px 300px 1fr 290px;grid-template-rows:100vh;background:var(--bg);color:var(--fg);font:14px 'Segoe UI',Nyala,sans-serif}
#rail{background:#17212b;display:flex;flex-direction:column;align-items:center;gap:6px;padding-top:10px}#rail a{font-size:22px;padding:8px;cursor:pointer;text-decoration:none}
section{display:flex;flex-direction:column;min-width:0;min-height:0;border-right:1px solid var(--ln)}
input,textarea,select{font:inherit;background:var(--bg);color:var(--fg);border:1px solid var(--ln);border-radius:16px;padding:8px 12px;max-width:100%}button{font:inherit;border:0;border-radius:8px;background:var(--ac);color:#fff;padding:7px 12px;cursor:pointer}
.scroll{overflow:auto;flex:1}.chat{display:flex;gap:10px;padding:8px 10px;cursor:pointer}.chat.on{background:var(--ac);color:#fff}.av{width:44px;height:44px;border-radius:50%;color:#fff;display:grid;place-items:center;flex:none;font-weight:600}
.cut{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.grow{flex:1;min-width:0}.badge{background:#8aa0b0;color:#fff;border-radius:10px;padding:0 7px;align-self:center}
header{padding:9px 14px;border-bottom:1px solid var(--ln);font-weight:600}#msgs{background:var(--chat);padding:12px 8%;display:flex;flex-direction:column;gap:5px}
.b{background:var(--in);border-radius:12px;padding:6px 10px;max-width:75%;align-self:flex-start;white-space:pre-wrap;overflow-wrap:anywhere}.b.me{align-self:flex-end;background:var(--me)}
.t{font-size:11px;color:var(--mu);text-align:right}.q{border-left:3px solid var(--ac);padding-left:6px;color:var(--mu)}.day{align-self:center;background:#0006;color:#fff;border-radius:12px;padding:1px 10px;font-size:12px}
.file{color:var(--ac);cursor:pointer}#send{display:flex;gap:8px;padding:8px;align-items:center}#send textarea{flex:1;resize:none}
#side{padding:8px;overflow:auto}details>*:not(summary){margin-left:14px}summary,.f{cursor:pointer;padding:3px;overflow-wrap:anywhere}
#menu{position:fixed;background:var(--bg);border:1px solid var(--ln);box-shadow:0 6px 24px #0005;border-radius:10px;padding:5px;z-index:9}#menu div{padding:7px 18px;cursor:pointer;border-radius:6px}#menu div:hover{background:var(--ac);color:#fff}
@media(max-width:1000px){body{grid-template-columns:56px 230px 1fr}#side{display:none}}
</style>
<nav id=rail></nav>
<section><div style="padding:8px;display:flex;gap:6px"><input id=find placeholder=Search class=grow><button id=new title="New project">＋</button></div><div id=list class=scroll></div></section>
<section><header id=title></header><div id=pin style="padding:4px 14px;color:var(--ac)"></div><div id=msgs class=scroll></div><small id=info style="padding:0 14px"></small>
<form id=send><label title=Attach style="font-size:22px;cursor:pointer">📎<input type=file name=file id=file hidden></label><textarea name=body id=text rows=1 placeholder="Write a message..."></textarea><button>➤</button></form></section>
<aside id=side><b>Files</b><div id=files></div><hr><b>Tasks</b><div id=tasks></div></aside>
<div id=menu hidden></div>
<script>
const $=i=>document.getElementById(i),el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
let pid=+localStorage.pid||0,S,last='',reply='',root='';
const api=()=>window.pywebview&&window.pywebview.api;
async function post(url,data){const d=data instanceof FormData?data:new URLSearchParams(data);const r=await fetch(url,{method:'POST',body:d});if(!r.ok||!r.redirected){alert('That did not work. Check the details and your permission.');return false}await load(true);return true}
const up=o=>{const d=new FormData();for(const k in o)d.append(k,o[k]);return post('/upload/'+pid,d)};
function openPath(path,rel){if(api())api().open(path).then(m=>m&&alert(m));else if(rel)location.href='/file/'+pid+'?path='+encodeURIComponent(rel)}
function menu(e,items){e.preventDefault();e.stopPropagation();const m=$('menu');m.textContent='';for(const [t,f] of items){const d=el('div','',t);d.onclick=()=>{m.hidden=true;f()};m.append(d)}
m.hidden=false;m.style.left=Math.min(e.clientX,innerWidth-200)+'px';m.style.top=Math.min(e.clientY,innerHeight-m.offsetHeight-8)+'px'}
onclick=()=>$('menu').hidden=true;oncontextmenu=e=>{if(!e.target.matches('input,textarea'))e.preventDefault()};
const copy=t=>navigator.clipboard?navigator.clipboard.writeText(t):prompt('Copy:',t);
const folderChange=c=>{const p=prompt('Folder on the server for '+c.name,c.root);if(p)post('/location/'+c.id,{loc:p})};
function list(){const v=$('find').value.toLowerCase(),L=$('list');L.textContent='';for(const c of S.chats){if(!c.name.toLowerCase().includes(v))continue;
const r=el('div','chat'+(c.id===pid?' on':'')),a=el('div','av',c.id?c.name[0].toUpperCase():'📢'),m=el('div','grow');a.style.background=`hsl(${c.id*67%360},55%,48%)`;m.append(el('div','cut',c.name),el('div','cut',c.last));r.append(a,m);if(c.unread)r.append(el('span','badge',c.unread));
r.onclick=()=>pick(c.id);r.oncontextmenu=e=>{const it=[['Open chat',()=>pick(c.id)]];if(c.id){it.push(['Open project folder',()=>openPath(c.root)]);if(S.admin)it.push(['Change folder…',()=>folderChange(c)])}menu(e,it)};L.append(r)}}
function msgs(){const M=$('msgs'),end=M.scrollHeight-M.scrollTop-M.clientHeight<90;M.textContent='';let day='';for(const m of S.msgs){if(m.day!==day){day=m.day;M.append(el('div','day',day))}
const b=el('div','b'+(m.mine?' me':''));if(!m.mine){const n=el('b','',m.name);n.style.color=`hsl(${m.uid*67%360},60%,45%)`;b.append(n,el('br'))}
if(m.quote)b.append(el('div','q',m.quote));if(m.file){const f=el('div','file','📄 '+m.file.split('/').pop());f.ondblclick=f.onclick=()=>openPath(m.path,m.file);b.append(f)}
b.append(el('span','',m.text),el('div','t',m.time));
b.oncontextmenu=e=>{const it=[['↩ Reply',()=>{reply=m.id;info();$('text').focus()}],['📌 Pin',()=>post('/msg/'+m.id,{act:'pin'})],['Copy text',()=>copy(m.text||m.file)]];if(m.file)it.push(['Open file',()=>openPath(m.path,m.file)]);if(m.mine||S.admin)it.push(['🗑 Delete',()=>confirm('Delete this message?')&&post('/msg/'+m.id,{act:'del'})]);menu(e,it)};M.append(b)}
if(end)M.scrollTop=M.scrollHeight}
function tree(nodes,box){for(const n of nodes){const items=[['Open',()=>openPath(n.path,n.dir?'':n.rel)],['Open containing folder',()=>openPath(n.parent)],['Copy path',()=>copy(n.path)]];
if(n.dir){const d=el('details'),s=el('summary','','📁 '+n.name);s.oncontextmenu=e=>menu(e,items);d.append(s);tree(n.items,d);box.append(d)}else{const f=el('div','f','📄 '+n.name);f.ondblclick=()=>openPath(n.path,n.rel);
items.splice(2,0,['Add to chat…',()=>{const t=prompt('Note (optional) for '+n.name,'');if(t!==null)up({share:n.rel,body:t})}]);f.oncontextmenu=e=>menu(e,items);box.append(f)}}}
async function files(){const F=$('files'),T=$('tasks');if(!pid){F.textContent=T.textContent='';return}const want=pid,r=await(await fetch('/api/files/'+pid)).json();if(want!==pid)return;
const open=new Set([...F.querySelectorAll('details[open]>summary')].map(s=>s.textContent));F.textContent='';tree(r.files,F);F.querySelectorAll('summary').forEach(s=>s.parentNode.open=open.has(s.textContent))}
function tasks(){const T=$('tasks');if(T.contains(document.activeElement))return;T.textContent='';if(!pid)return;for(const t of S.tasks){const l=el('label','f'),c=el('input');c.type='checkbox';c.checked=!!t.done;c.onchange=()=>post('/done/'+t.id,{});l.append(c,' '+t.title+' · '+t.who+' · '+t.due);T.append(l,el('br'))}
const f=el('form'),n=el('input'),o=el('select'),d=el('input');n.placeholder='New task';n.required=d.required=true;d.type='date';for(const p of S.people){const x=el('option','',p.name);x.value=p.id;o.append(x)}
f.append(n,o,d,el('button','','Add'));f.onsubmit=async e=>{e.preventDefault();if(await post('/task/'+pid,{title:n.value,owner:o.value,due:d.value})){document.activeElement.blur();tasks()}};T.append(f)}
async function load(force){const want=pid,r=await fetch('/api/state/'+pid);if(r.status===401){location.reload();return}const t=await r.text();if(want!==pid||(t===last&&!force))return;last=t;S=JSON.parse(t);
const c=S.chats.find(c=>c.id===pid);if(!c){pid=0;return load(true)}$('title').textContent=c.name;$('pin').textContent=S.pin?'📌 '+S.pin:'';$('send').hidden=!pid&&!S.admin;$('new').hidden=!S.admin;list();msgs();tasks();rail()}
function rail(){const R=$('rail');if(R.children.length)return;const add=(i,t,f)=>{const a=el('a','',i);a.title=t;a.onclick=f;R.append(a)};
add('💬','Chats',()=>pick(0));add('🕘','Attendance and leave',()=>location.href='/attendance');if(S.admin){add('✉️','Letters',()=>location.href='/letters');add('💰','Finance',()=>location.href='/finance')}
add('🌓','Light or dark',()=>localStorage.dark=document.documentElement.classList.toggle('dark')?'1':'');add('⚙️','Account and team',()=>location.href='/account')}
const info=()=>$('info').textContent=(reply?'↩ Replying (Esc to cancel) ':'')+($('file').files[0]?'📎 '+$('file').files[0].name:'');
function pick(id){pid=id;localStorage.pid=id;reply='';$('send').reset();info();load(true).then(()=>{$('msgs').scrollTop=1e9});files()}
let busy=false;$('send').onsubmit=async e=>{e.preventDefault();if(busy)return;busy=true;const d=new FormData($('send'));d.append('reply',reply);if(await post('/upload/'+pid,d)){$('send').reset();reply='';info();$('msgs').scrollTop=1e9;files()}busy=false};
$('text').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();$('send').requestSubmit()}if(e.key==='Escape'){reply='';$('file').value='';info()}};
$('file').onchange=info;$('msgs').ondragover=e=>e.preventDefault();$('msgs').ondrop=e=>{e.preventDefault();$('file').files=e.dataTransfer.files;info()};
$('find').oninput=list;$('new').onclick=()=>{const n=prompt('New project name');if(n)post('/newproject',{name:n})};
if(localStorage.dark)document.documentElement.classList.add('dark');pick(pid);setInterval(load,4000);setInterval(files,30000);
</script>
'''
def nodes(path,base,left,depth=0):
    out=[]
    try: items=sorted(os.scandir(path),key=lambda e:(not e.is_dir(),e.name.lower()))
    except OSError: return out
    for e in items:
        if e.name.startswith((".","~$")) or left[0]<=0: continue
        left[0]-=1; d=e.is_dir(follow_symlinks=False)
        out.append({"name":e.name,"dir":d,"path":e.path,"parent":path,"rel":os.path.relpath(e.path,base).replace("\\","/"),"items":nodes(e.path,base,left,depth+1) if d and depth<3 else []})
    return out

class Desk(Finance):
    def data(self,o): self.send(json.dumps(o).encode(),ctype="application/json")
    def send(self,body,code=200,headers={},ctype="text/html; charset=utf-8"):
        if ctype.startswith("text/html") and b"<nav>" in body: body=body.replace(b"<nav>",b'<nav><a href="/app">Chats</a>',1)
        super().send(body,code,headers,ctype)
    def do_GET(self):
        p=urlsplit(self.path).path; u=self.user()
        if p=="/" and urlsplit(self.headers.get("Referer","")).path=="/app": return self.go("/app")
        if p.startswith("/api/") and not u: return self.send(b"Sign in",401)
        if u and p=="/app": return self.send(UI.encode())
        m=re.fullmatch(r"/api/(state|files)/(\d+)",p)
        if not m: return super().do_GET()
        pid=int(m[2])
        if pid and not q("select 1 from projects where id=?",pid): pid=0
        if m[1]=="files": return self.data({"files":nodes(folder(pid),folder(pid),[500]) if pid else []})
        chats=[]
        for c in [{"id":0,"name":"Announcements"}]+[dict(x) for x in q("select * from projects order by name")]:
            last=q("select body,file,at from messages where project=? order by id desc limit 1",c["id"])
            unread=0 if c["id"]==pid else q("select count(*) n from messages where project=? and id>coalesce((select last from seen where user=? and project=?),0)",c["id"],u["id"],c["id"])[0]["n"]
            chats.append(dict(c,last=(last[0]["body"] or last[0]["file"])[:60] if last else "",at=last[0]["at"] if last else "",unread=unread,root=folder(c["id"]) if c["id"] else ""))
        chats.sort(key=lambda c:c["at"],reverse=True); chats.sort(key=lambda c:c["id"]!=0)
        msgs=[]
        for r in reversed(q("select m.*,u.name,r.body rb,r.file rf,ru.name rn from messages m join users u on u.id=m.user left join messages r on r.id=m.reply left join users ru on ru.id=r.user where m.project=? order by m.id desc limit 200",pid)):
            msgs.append({"id":r["id"],"mine":r["user"]==u["id"],"uid":r["user"],"name":r["name"],"text":r["body"],"file":r["file"] or "","path":os.path.join(folder(pid),*r["file"].split("/")) if pid and r["file"] else "","quote":f'{r["rn"]}: {(r["rb"] or r["rf"])[:60]}' if r["rn"] else "","day":app.ethiopian(dt.date.fromisoformat(r["at"][:10])),"time":r["at"][11:]})
        q("insert or replace into seen values(?,?,coalesce((select max(id) from messages where project=?),0))",u["id"],pid,pid)
        pin=q("select m.body,m.file from pins p join messages m on m.id=p.msg where p.project=?",pid)
        self.data({"admin":bool(u["admin"]),"chats":chats,"msgs":msgs,"pin":(pin[0]["body"] or pin[0]["file"])[:80] if pin else "",
          "tasks":[dict(t) for t in q("select t.id,t.title,t.due,t.done,u.name who from tasks t join users u on u.id=t.owner where project=? order by done,due",pid)],
          "people":[dict(x) for x in q("select id,name from users where active=1")]})

if __name__ == "__main__":
    init()
    threading.Thread(target=app.backup_loop, daemon=True).start()
    app.ThreadingHTTPServer(("0.0.0.0", app.PORT), Desk).serve_forever()
