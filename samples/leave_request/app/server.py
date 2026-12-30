#!/usr/bin/env python3
"""休暇申請システム。標準ライブラリのみ。 使い方: python server.py PORT

- 申請は環境変数 DB_PATH の SQLite に持つ。
- ログインが無いため、「自分の申請」は Cookie の値で見分ける(ブラウザ単位)。
"""
import datetime
import html
import os
import re
import secrets
import sqlite3
import sys
import unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

TYPES = {"annual": "年次休暇", "special": "特別休暇", "absence": "欠勤"}  # R-002
ANNUAL_DAYS = 20        # R-005(R-006 の決定: 毎年4月に20日に戻る)
FISCAL_START_MONTH = 4  # R-006: 年度は4月1日から翌年3月31日
REASON_MAX = 100        # R-009
STATUS_PENDING = "申請中"  # R-010
MAX_BODY = 65536

DB_PATH = os.environ.get("DB_PATH") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "leave.db")

MSG_EMP_NO = "社員番号を入力してください"
MSG_NAME = "氏名を入力してください"
MSG_TYPE = "休暇の種類を選択してください"
MSG_START = "開始日を入力してください"
MSG_END = "終了日を入力してください"
MSG_DATE_FORMAT = "正しい日付を入力してください"
MSG_ORDER = "終了日は開始日以後の日付にしてください"
MSG_BALANCE = "年次休暇の残日数を超えています"
MSG_REASON = "理由を入力してください"
MSG_REASON_LONG = "理由は100文字以内で入力してください"


# ---------------------------------------------------------------- DB
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS applications ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "emp_no TEXT NOT NULL, name TEXT NOT NULL, leave_type TEXT NOT NULL, "
        "start_date TEXT NOT NULL, end_date TEXT NOT NULL, "
        "reason TEXT NOT NULL DEFAULT '', "
        "status TEXT NOT NULL DEFAULT '申請中', "
        "owner TEXT NOT NULL DEFAULT '')")
    return conn


# ---------------------------------------------------------------- rules
def weekdays(start, end):
    """start〜end(両端を含む)の土日を除く日数(R-007)。"""
    weeks, rest = divmod((end - start).days + 1, 7)
    return weeks * 5 + sum((start.weekday() + i) % 7 < 5 for i in range(rest))


def parse_date(raw):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
        return None
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        return None


def fiscal_year(d):
    """4月1日〜翌年3月31日を1年度とする。年度は始まる年で表す(R-006)。"""
    return d.year if d.month >= FISCAL_START_MONTH else d.year - 1


def days_by_fiscal_year(start, end):
    """start〜end の土日を除く日数を、休暇日ごとに属する年度へ振り分ける(R-006, R-007)。"""
    result = {}
    cur = start
    while cur <= end:
        boundary = datetime.date(fiscal_year(cur) + 1, FISCAL_START_MONTH, 1)
        part_end = min(end, boundary - datetime.timedelta(days=1))
        n = weekdays(cur, part_end)
        if n:
            result[fiscal_year(cur)] = result.get(fiscal_year(cur), 0) + n
        cur = boundary
    return result


def used_annual_days(conn, emp_no):
    """同じ社員番号の申請中の年次休暇の日数を、年度ごとに数える。"""
    rows = conn.execute(
        "SELECT start_date, end_date FROM applications "
        "WHERE emp_no = ? AND leave_type = 'annual' AND status = ?",
        (emp_no, STATUS_PENDING)).fetchall()
    used = {}
    for s, e in rows:
        for fy, n in days_by_fiscal_year(datetime.date.fromisoformat(s),
                                         datetime.date.fromisoformat(e)).items():
            used[fy] = used.get(fy, 0) + n
    return used


def clean(form):
    """入力値を整える。社員番号は全角・半角や空白の違いで別人扱いにしない。"""
    values = {k: form.get(k, "").strip() for k in
              ("name", "leave_type", "start_date", "end_date", "reason")}
    values["emp_no"] = "".join(
        unicodedata.normalize("NFKC", form.get("emp_no", "")).split())
    if values["leave_type"] != "special":
        values["reason"] = ""      # 理由は特別休暇のときだけ(R-008)
    return values


def validate(v):
    errors = {}
    if not v["emp_no"]:
        errors["emp_no"] = MSG_EMP_NO
    if not v["name"]:
        errors["name"] = MSG_NAME
    if v["leave_type"] not in TYPES:
        errors["leave_type"] = MSG_TYPE
    dates = {}
    for key, empty in (("start_date", MSG_START), ("end_date", MSG_END)):
        if not v[key]:
            errors[key] = empty
            continue
        dates[key] = parse_date(v[key])
        if dates[key] is None:
            errors[key] = MSG_DATE_FORMAT
    start, end = dates.get("start_date"), dates.get("end_date")
    if start and end and end < start:
        errors["end_date"] = MSG_ORDER
    if v["leave_type"] == "special":
        if not v["reason"]:
            errors["reason"] = MSG_REASON
        elif len(v["reason"]) > REASON_MAX:
            errors["reason"] = MSG_REASON_LONG
    return errors


# ---------------------------------------------------------------- html
def esc(s):
    return html.escape(str(s), quote=True)


def page(title, body):
    return ("""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s</title>
<style>
body{font-family:sans-serif;max-width:760px;margin:2rem auto;padding:0 1rem}
table{border-collapse:collapse;width:100%%;margin:.5rem 0 1rem}
th,td{border:1px solid #bbb;padding:.3rem .6rem;text-align:left}
.error{color:#b00020;display:block;min-height:1.2em}
label{display:block;margin-top:.5rem}
</style></head><body>
<h1>%s</h1>
%s
</body></html>""" % (esc(title), esc(title), body)).encode("utf-8")


def form_page(values=None, errors=None):
    v = values or {}
    errors = errors or {}

    def error(key):
        return ('<span id="error-%s" class="error" role="alert">%s</span>'
                % (key, esc(errors.get(key, ""))))

    def field(key, label, kind):
        return ('<label for="%s">%s</label>\n'
                '<input type="%s" id="%s" name="%s" required value="%s">\n%s'
                % (key, label, kind, key, key, esc(v.get(key, "")), error(key)))

    selected = v.get("leave_type", "")
    options = ['<option value="">選択してください</option>']
    for code, label in TYPES.items():
        options.append('<option value="%s"%s>%s</option>' % (
            code, " selected" if code == selected else "", label))
    special = selected == "special"

    body = """<form method="post" action="/apply" novalidate>
%s
%s
<label for="leave_type">休暇の種類</label>
<select id="leave_type" name="leave_type" required>%s</select>
%s
%s
%s
<div id="reason_group"%s>
<label for="reason">理由</label>
<input type="text" id="reason" name="reason" maxlength="100" required value="%s"%s>
%s
</div>
<button type="submit" id="apply">申請する</button>
</form>
<script>
(function () {
  var type = document.getElementById("leave_type");
  function update() {
    var special = type.value === "special";
    document.getElementById("reason_group").hidden = !special;
    document.getElementById("reason").disabled = !special;
  }
  type.addEventListener("change", update);
  update();
})();
</script>""" % (
        field("emp_no", "社員番号", "text"), field("name", "氏名", "text"),
        "".join(options), error("leave_type"),
        field("start_date", "開始日", "date"), field("end_date", "終了日", "date"),
        "" if special else " hidden", esc(v.get("reason", "")),
        "" if special else " disabled", error("reason"))
    return page("休暇申請", body)


def list_page(rows):
    head = "".join("<th>%s</th>" % c for c in (
        "社員番号", "氏名", "休暇の種類", "開始日", "終了日", "状態", "操作"))
    out = []
    for app_id, emp_no, name, leave_type, start, end, status in rows:
        cells = "".join("<td>%s</td>" % esc(c) for c in (
            emp_no, name, TYPES.get(leave_type, leave_type), start, end, status))
        cells += ('<td><form method="post" action="/withdraw">'
                  '<input type="hidden" name="id" value="%d">'
                  '<button type="submit" id="withdraw_%d">取り下げる</button>'
                  '</form></td>' % (app_id, app_id))
        out.append("<tr>%s</tr>" % cells)
    body = ('<table id="list"><thead><tr>%s</tr></thead><tbody>%s</tbody></table>'
            % (head, "".join(out)))
    return page("申請一覧", body)


# ---------------------------------------------------------------- http
class Handler(BaseHTTPRequestHandler):
    server_version = "LeaveServer/1.0"

    def log_message(self, fmt, *args):
        pass

    def owner(self):
        """Cookie の値。形式が違うときは空(どの申請にも一致させない)。"""
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "applicant" and re.fullmatch(r"[0-9a-f]{32}", v):
                return v
        return ""

    def send(self, status, body=b"", cookie=None, location=None):
        self.send_response(status)
        if location:
            self.send_header("Location", location)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def not_found(self):
        self.send(404, page("見つかりません", "<p>ページがありません</p>"))

    def form(self):
        """フォームの内容。大きすぎる・長さが不正なときは None。"""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if not 0 <= n <= MAX_BODY:
            return None
        data = parse_qs(self.rfile.read(n).decode("utf-8", "replace"),
                        keep_blank_values=True)
        return {k: v[0] for k, v in data.items()}

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/":
            self.send(200, form_page())
        elif path == "/list":
            rows, owner = [], self.owner()
            if owner:
                conn = connect()
                try:
                    rows = conn.execute(
                        "SELECT id, emp_no, name, leave_type, start_date, "
                        "end_date, status FROM applications "
                        "WHERE owner = ? ORDER BY id", (owner,)).fetchall()
                finally:
                    conn.close()
            self.send(200, list_page(rows))
        else:
            self.not_found()

    def do_POST(self):
        path = urlsplit(self.path).path
        if path not in ("/apply", "/withdraw"):
            self.not_found()
            return
        form = self.form()
        if form is None:
            self.send(413, page("送信できません", "<p>送信内容が大きすぎます</p>"))
        elif path == "/apply":
            self.apply(form)
        else:
            self.withdraw(form)

    def apply(self, form):
        v = clean(form)
        errors = validate(v)
        if errors:
            self.send(200, form_page(v, errors))
            return
        owner = self.owner() or secrets.token_hex(16)
        conn = connect()
        try:
            # 残日数の確認と登録の間に、ほかの申請が割り込まないようにする
            conn.execute("BEGIN IMMEDIATE")
            if v["leave_type"] == "annual":
                new = days_by_fiscal_year(parse_date(v["start_date"]),
                                          parse_date(v["end_date"]))
                used = used_annual_days(conn, v["emp_no"])
                if any(used.get(fy, 0) + n > ANNUAL_DAYS for fy, n in new.items()):
                    conn.execute("ROLLBACK")
                    self.send(200, form_page(v, {"end_date": MSG_BALANCE}))
                    return
            conn.execute(
                "INSERT INTO applications (emp_no, name, leave_type, start_date, "
                "end_date, reason, status, owner) VALUES (?,?,?,?,?,?,?,?)",
                (v["emp_no"], v["name"], v["leave_type"], v["start_date"],
                 v["end_date"], v["reason"], STATUS_PENDING, owner))
            conn.execute("COMMIT")
        finally:
            conn.close()   # 未確定の変更は閉じるときに取り消される
        self.send(303, location="/list", cookie=(
            "applicant=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=31536000" % owner))

    def withdraw(self, form):
        """R-011: 自分の申請だけを取り下げる(一覧から消し、残日数に戻る)。"""
        app_id, owner = form.get("id", ""), self.owner()
        if owner and re.fullmatch(r"[0-9]{1,18}", app_id):
            conn = connect()
            try:
                conn.execute(
                    "DELETE FROM applications WHERE id = ? AND owner = ? AND status = ?",
                    (int(app_id), owner, STATUS_PENDING))
            finally:
                conn.close()
        self.send(303, location="/list")


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    connect().close()
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
