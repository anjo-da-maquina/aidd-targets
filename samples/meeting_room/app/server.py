"""会議室予約アプリ(標準ライブラリのみ)。python server.py PORT / DB_PATH でSQLiteファイル指定。"""
import os, sys, html, sqlite3, datetime, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse, quote

E = html.escape
DB_PATH = os.environ.get("DB_PATH", "meeting_room.db")
ROOMS = ["A", "B", "C"]
TIMES = [f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 30)]
DURATIONS = [30, 60, 90, 120]


def db():
    c = sqlite3.connect(DB_PATH)
    c.execute("CREATE TABLE IF NOT EXISTS reservations (id INTEGER PRIMARY KEY AUTOINCREMENT, emp_no TEXT, name TEXT, room TEXT, date TEXT, start_time TEXT, duration INTEGER)")
    return c


def today():
    return datetime.date.fromisoformat(os.environ["TODAY"]) if os.environ.get("TODAY") else datetime.date.today()


def head(t): return f"<!doctype html><html lang=ja><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{t}</title><body><h1>{t}</h1>"


def minutes(date_s, time_s):
    return datetime.date.fromisoformat(date_s).toordinal() * 1440 + int(time_s[:2]) * 60 + int(time_s[3:])


def sel(name, opts, cur, label_of=lambda x: x):
    o = '<option value="">選択してください</option>' + "".join(
        f'<option value="{E(str(v))}"{" selected" if str(v) == cur else ""}>{E(str(label_of(v)))}</option>' for v in opts)
    return f'<select id={name} name={name} required>{o}</select>'


def reserve_page(err=None, v=None):
    err, v = err or {}, v or {}
    e = lambda k: f'<div id="error-{k}" class=error>{E(err.get(k, ""))}</div>'
    g = lambda k: E(v.get(k, ""))
    return (head("会議室予約") + f"""<p><a id=to_list href="/list">予約一覧へ</a></p>
<form method=post action=/reserve novalidate>
<p><label for=emp_no>社員番号</label><br><input id=emp_no name=emp_no type=text required value="{g('emp_no')}">{e('emp_no')}</p>
<p><label for=name>氏名</label><br><input id=name name=name type=text required value="{g('name')}">{e('name')}</p>
<p><label for=room>会議室</label><br>{sel('room', ROOMS, v.get('room', ''))}{e('room')}</p>
<p><label for=date>日付</label><br><input id=date name=date type=date required value="{g('date')}">{e('date')}</p>
<p><label for=start_time>開始時刻</label><br>{sel('start_time', TIMES, v.get('start_time', ''))}{e('start_time')}</p>
<p><label for=duration>利用時間</label><br>{sel('duration', DURATIONS, v.get('duration', ''), lambda x: f'{x}分')}{e('duration')}</p>
<button id=reserve type=submit>予約する</button></form></body></html>""").encode()


def list_page(emp="", err=None, cancel_val=""):
    err = err or {}
    c = db()
    if emp:
        rows = c.execute("SELECT id,emp_no,name,room,date,start_time,duration FROM reservations WHERE emp_no=? ORDER BY date,start_time,id", (emp,)).fetchall()
    else:
        rows = c.execute("SELECT id,emp_no,name,room,date,start_time,duration FROM reservations ORDER BY date,start_time,id").fetchall()
    c.close()
    body = "".join("<tr>" + "".join(f"<td>{E(str(x))}</td>" for x in r[:6]) + f"<td>{r[6]}分</td></tr>" for r in rows)
    return (head("予約一覧") + f"""<p><a id=to_reserve href="/reserve">会議室を予約する</a></p>
<form method=get action=/list><p><label for=filter_emp>社員番号</label><br>
<input id=filter_emp name=emp type=text value="{E(emp)}"> <button id=search type=submit>表示</button></p></form>
<table id=reservations border=1><thead><tr><th>予約番号</th><th>社員番号</th><th>氏名</th><th>会議室</th><th>日付</th><th>開始時刻</th><th>利用時間</th></tr></thead>
<tbody>{body}</tbody></table>
<form method=post action=/list novalidate><input type=hidden name=emp value="{E(emp)}">
<p><label for=cancel_id>予約番号</label><br><input id=cancel_id name=cancel_id type=text required value="{E(cancel_val)}">
<div id="error-cancel_id" class=error>{E(err.get('cancel_id', ''))}</div></p>
<button id=cancel type=submit>取り消す</button></form></body></html>""").encode()


def validate(f):
    e = {}
    if not f.get("emp_no", "").strip(): e["emp_no"] = "社員番号を入力してください"
    if not f.get("name", "").strip(): e["name"] = "氏名を入力してください"
    if f.get("room") not in ROOMS: e["room"] = "会議室を選択してください"
    d = f.get("date", "")
    if not d: e["date"] = "日付を入力してください"
    else:
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d): raise ValueError
            datetime.date.fromisoformat(d)
        except ValueError:
            e["date"] = "日付を正しく入力してください"
    t = f.get("start_time", "")
    if not t: e["start_time"] = "開始時刻を選択してください"
    elif t not in TIMES: e["start_time"] = "開始時刻は30分単位で選択してください"
    du = f.get("duration", "")
    if not du: e["duration"] = "利用時間を選択してください"
    elif not re.fullmatch(r"\d+", du) or int(du) < 30 or int(du) % 30: e["duration"] = "利用時間は30分単位で選択してください"
    elif int(du) > 120: e["duration"] = "利用時間は最大120分(2時間)までです"
    return e


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code=200, body=b"", headers=()):
        self.send_response(code)
        for k, v in headers: self.send_header(k, v)
        if code == 200: self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        if u.path in ("/", "/reserve"): return self._send(200, reserve_page())
        if u.path == "/list": return self._send(200, list_page(q.get("emp", "").strip()))
        self._send(404, b"nf")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        f = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode(), keep_blank_values=True).items()}
        if self.path == "/reserve": return self.reserve(f)
        if self.path == "/list": return self.cancel(f)
        self._send(404, b"nf")

    def reserve(self, f):
        f = {k: v.strip() for k, v in f.items()}
        e = validate(f)
        if not e:
            s = minutes(f["date"], f["start_time"]); en = s + int(f["duration"])
            c = db()
            try:
                c.execute("BEGIN IMMEDIATE")
                for d, st, du in c.execute("SELECT date,start_time,duration FROM reservations WHERE room=?", (f["room"],)).fetchall():
                    s2 = minutes(d, st)
                    if s < s2 + du and s2 < en:
                        e["start_time"] = "その時間帯は既に予約されています"; break
                if not e:
                    c.execute("INSERT INTO reservations (emp_no,name,room,date,start_time,duration) VALUES (?,?,?,?,?,?)",
                              (f["emp_no"], f["name"], f["room"], f["date"], f["start_time"], int(f["duration"])))
                c.commit()
            finally:
                c.close()
        if e: return self._send(200, reserve_page(e, f))
        self._send(302, headers=[("Location", "/list?emp=" + quote(f["emp_no"]))])

    def cancel(self, f):
        emp, cid = f.get("emp", "").strip(), f.get("cancel_id", "").strip()
        if not cid: return self._send(200, list_page(emp, {"cancel_id": "予約番号を入力してください"}, cid))
        if not re.fullmatch(r"\d+", cid): return self._send(200, list_page(emp, {"cancel_id": "予約番号は数字で入力してください"}, cid))
        c = db()
        try:
            r = c.execute("SELECT date FROM reservations WHERE id=?", (int(cid),)).fetchone()
            if not r: msg = "該当する予約がありません"
            elif today() >= datetime.date.fromisoformat(r[0]): msg = "開始日の前日までしか取り消せません"
            else:
                c.execute("DELETE FROM reservations WHERE id=?", (int(cid),)); c.commit(); msg = None
        finally:
            c.close()
        if msg: return self._send(200, list_page(emp, {"cancel_id": msg}, cid))
        self._send(302, headers=[("Location", "/list" + ("?emp=" + quote(emp) if emp else ""))])


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
