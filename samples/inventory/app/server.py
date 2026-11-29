"""サンプル対象システム3: 在庫管理(SQLite)。テーブル初期表示・DB初期データ・DB反映・論理チェック・ボタン・Tab順を持つ。
BUG: register_invalid,off_by_one,no_db_update,low_wrong,sort_wrong,seed_wrong,extra_button,btn_label,tab_order"""
import os, sys, html, sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

BUGS = set(filter(None, os.environ.get("BUG", "").split(",")))
DB = os.environ["DB_PATH"]
E = html.escape
NAMES = {"bolt": "ボルト", "nut": "ナット", "washer": "ワッシャー"}


def db():
    return sqlite3.connect(DB)


def init():
    con = db()
    con.execute("CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, code TEXT, name TEXT, stock INTEGER, unit TEXT)")
    if not con.execute("SELECT count(*) FROM items").fetchone()[0]:
        bolt = 90 if "seed_wrong" in BUGS else 100
        con.executemany("INSERT INTO items(code,name,stock,unit) VALUES(?,?,?,?)",
                        [("bolt", "ボルト", bolt, "個"), ("nut", "ナット", 50, "個"), ("washer", "ワッシャー", 5, "個")])
    con.commit(); con.close()


def head(title): return f"<!doctype html><html lang=ja><meta charset=utf-8><title>{title}</title><body><h1>{title}</h1>"


def list_page():
    con = db(); order = "stock" if "sort_wrong" in BUGS else "name"
    rows = con.execute(f"SELECT name,stock,unit FROM items ORDER BY {order}").fetchall(); con.close()
    th = 10 if "low_wrong" in BUGS else 10
    low = (lambda n: n < th) if "low_wrong" in BUGS else (lambda n: n <= th)
    tr = "".join(f"<tr><td>{E(n)}</td><td>{s}</td><td>{E(u)}</td><td>{'要発注' if low(s) else ''}</td></tr>" for n, s, u in rows)
    extra = '<button id=del type=button>削除</button>' if "extra_button" in BUGS else ""
    lab = "入出庫" if "btn_label" in BUGS else "入出庫登録"
    return (head("在庫一覧") + f"""<table id=stock><thead><tr><th>品名</th><th>在庫数</th><th>単位</th><th>状態</th></tr></thead><tbody>{tr}</tbody></table>
<form method=get action=/move><button id=to_move type=submit>{lab}</button>{extra}</form></body></html>""").encode()


def move_page(err=None, v=None):
    err, v = err or {}, v or {}
    opts = '<option value="">選択してください</option>' + "".join(f'<option value="{c}"{" selected" if v.get("item")==c else ""}>{n}</option>' for c, n in NAMES.items())
    t = v.get("type", "in"); e = lambda k: f'<div id="error-{k}">{E(err.get(k, ""))}</div>'
    cancel = '<a id=cancel href=/items>キャンセル</a>' if "tab_order" not in BUGS else ''
    reg = '<button id=register type=submit>登録</button>'
    btns = (f'{cancel}{reg}' if "tab_order" in BUGS else f'{reg}{cancel}')
    return (head("入出庫登録") + f"""<form method=post action=/move novalidate>
<label for=item>品名</label><select id=item name=item autofocus>{opts}</select>{e('item')}
<fieldset id=type_group><legend>区分</legend>
<input type=radio id=type_in name=type value=in{" checked" if t=="in" else ""}><label for=type_in>入庫</label>
<input type=radio id=type_out name=type value=out{" checked" if t=="out" else ""}><label for=type_out>出庫</label></fieldset>
<label for=quantity>数量</label><input id=quantity name=quantity type=number value="{E(v.get('quantity',''))}">{e('quantity')}
{btns}
</form></body></html>""").encode()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code=200, body=b"", headers=()):
        self.send_response(code)
        for k, v in headers: self.send_header(k, v)
        if code == 200: self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/items": return self._send(200, list_page())
        if p == "/move": return self._send(200, move_page())
        self._send(404, b"nf")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        f = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode(), keep_blank_values=True).items()}
        if self.path != "/move": return self._send(404, b"nf")
        e, code, q = {}, f.get("item", ""), f.get("quantity", "")
        if code not in NAMES: e["item"] = "品名を選択してください"
        qty = None
        if not q: e["quantity"] = "数量を入力してください"
        else:
            try:
                qty = int(q)
                if not 1 <= qty <= 9999: raise ValueError
            except ValueError: e["quantity"] = "数量は1〜9999の整数で入力してください"; qty = None
        con = db()
        if not e:
            stock = con.execute("SELECT stock FROM items WHERE code=?", (code,)).fetchone()[0]
            if f.get("type") == "out":
                bad = qty >= stock if "off_by_one" in BUGS else qty > stock
                if bad: e["quantity"] = "在庫が不足しています"
        if e and "register_invalid" in BUGS and code in NAMES and q.lstrip("-").isdigit():
            con.execute("UPDATE items SET stock=stock+? WHERE code=?", (int(q), code)); con.commit()   # 不具合: エラー表示しつつ登録してしまう
        if e: con.close(); return self._send(200, move_page(e, f))
        if "no_db_update" not in BUGS:
            sign = -1 if f.get("type") == "out" else 1
            con.execute("UPDATE items SET stock=stock+? WHERE code=?", (sign * qty, code)); con.commit()
        con.close(); self._send(302, headers=[("Location", "/items")])


if __name__ == "__main__":
    init(); ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
