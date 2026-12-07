#!/usr/bin/env python3
"""商品注文システム。標準ライブラリのみ。 使い方: python server.py PORT

- 在庫(items)とカート(cart_lines)は環境変数 DB_PATH の SQLite に持つ。
  カートはログインが無いため、サーバに1つだけ持つ(利用者ごとに分けない)。
- 注文確定直後の控えは Cookie に持つ。
"""
import html
import os
import re
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

# コード: (商品名, 単価, 初期在庫)  ※ 依頼文 R-001 / R-010
PRODUCTS = {
    "apple": ("りんご", 100, 50),
    "orange": ("みかん", 80, 30),
    "grape": ("ぶどう", 300, 10),
}
MIN_QTY, MAX_QTY = 1, 99          # R-003
TAX_PERCENT = 10                  # R-005
FREE_SHIPPING_FROM = 5000         # R-007
SHIPPING_FEE = 500                # R-008

DB_PATH = os.environ.get("DB_PATH") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "cart.db")

MSG_PRODUCT = "商品を選択してください"
MSG_EMPTY = "数量を入力してください"
MSG_BELOW = "数量は1以上で入力してください"
MSG_ABOVE = "数量は99以下で入力してください"
MSG_NOT_INT = "数量は整数で入力してください"
MSG_STOCK = "在庫を超える数量は入れられません"
MSG_ORDER_STOCK = "在庫が不足しているため注文を確定できません"


# ---------------------------------------------------------------- DB
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS items ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "name TEXT NOT NULL UNIQUE, stock INTEGER NOT NULL)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS cart_lines ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "name TEXT NOT NULL UNIQUE, qty INTEGER NOT NULL)")
    if conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0:
        for name, _price, stock in PRODUCTS.values():
            conn.execute("INSERT OR IGNORE INTO items (name, stock) VALUES (?, ?)",
                         (name, stock))
    return conn


def read_stock(conn):
    rows = dict(conn.execute("SELECT name, stock FROM items").fetchall())
    return {code: int(rows.get(v[0], 0)) for code, v in PRODUCTS.items()}


# ---------------------------------------------------------------- cart
CODE_BY_NAME = {v[0]: c for c, v in PRODUCTS.items()}


def read_cart(conn):
    """cart_lines -> {'apple': 2, ...}(入れた順。同じ商品は1行に合算)"""
    lines = {}
    for name, qty in conn.execute(
            "SELECT name, qty FROM cart_lines ORDER BY rowid").fetchall():
        code = CODE_BY_NAME.get(name)
        if code and int(qty) >= MIN_QTY:
            lines[code] = lines.get(code, 0) + int(qty)
    return lines


def parse_lines(raw):
    """'apple-2_orange-1' -> {'apple': 2, 'orange': 1}(不正な部分は捨てる)"""
    lines = {}
    for part in (raw or "").split("_"):
        m = re.fullmatch(r"([a-z]+)-([0-9]{1,3})", part)
        if not m or m.group(1) not in PRODUCTS:
            continue
        qty = int(m.group(2))
        if qty < MIN_QTY:
            continue
        lines[m.group(1)] = min(lines.get(m.group(1), 0) + qty, 999)
    return lines


def dump_lines(lines):
    return "_".join("%s-%d" % (c, q) for c, q in lines.items() if q > 0)


def totals(lines):
    subtotal = sum(PRODUCTS[c][1] * q for c, q in lines.items())
    total = subtotal * (100 + TAX_PERCENT) // 100       # 端数切り捨て
    shipping = 0 if total >= FREE_SHIPPING_FROM else SHIPPING_FEE
    return total, shipping, total + shipping


def yen(n):
    return "{:,}円".format(n)


# ---------------------------------------------------------------- html
def esc(s):
    return html.escape(str(s), quote=True)


def page(title, body):
    return ("""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s</title>
<style>
body{font-family:sans-serif;max-width:640px;margin:2rem auto;padding:0 1rem}
table{border-collapse:collapse;width:100%%;margin:.5rem 0 1rem}
th,td{border:1px solid #bbb;padding:.3rem .6rem;text-align:left}
.error{color:#b00020;display:block;min-height:1.2em}
label{display:block;margin-top:.5rem}
</style></head><body>
<h1>%s</h1>
%s
</body></html>""" % (esc(title), esc(title), body)).encode("utf-8")


def order_form_page(product="", qty="", err_product="", err_qty=""):
    opts = ['<option value=""%s>選択してください</option>'
            % (" selected" if product not in PRODUCTS else "")]
    for code, (name, price, _s) in PRODUCTS.items():
        opts.append('<option value="%s"%s>%s(%s)</option>' % (
            code, " selected" if code == product else "", esc(name), yen(price)))
    body = """<form method="post" action="/add" novalidate>
<label for="product">商品</label>
<select id="product" name="product" required>%s</select>
<span id="error-product" class="error" role="alert">%s</span>
<label for="qty">数量</label>
<input type="number" id="qty" name="qty" min="1" max="99" step="1" required value="%s">
<span id="error-qty" class="error" role="alert">%s</span>
<button type="submit" id="add">カートに入れる</button>
</form>""" % ("".join(opts), esc(err_product), esc(qty), esc(err_qty))
    return page("商品注文", body)


def lines_table(table_id, lines, with_delete):
    head = "<th>商品名</th><th>単価</th><th>数量</th><th>小計</th>"
    if with_delete:
        head += "<th>操作</th>"
    rows = []
    for code, qty in lines.items():
        name, price, _s = PRODUCTS[code]
        row = "<td>%s</td><td>%s</td><td>%d</td><td>%s</td>" % (
            esc(name), yen(price), qty, yen(price * qty))
        if with_delete:
            row += ('<td><form method="post" action="/delete">'
                    '<input type="hidden" name="product" value="%s">'
                    '<button type="submit" id="delete_%s">削除</button>'
                    '</form></td>' % (code, code))
        rows.append("<tr>%s</tr>" % row)
    return ('<table id="%s"><thead><tr>%s</tr></thead><tbody>%s</tbody></table>'
            % (table_id, head, "".join(rows)))


def summary_table(table_id, lines, payment_only):
    """カート: 合計金額・送料(R-005〜R-008)。注文確定: 支払総額のみ(R-014)。
    カートが空でも規則どおり再計算する(合計金額0円、5,000円未満なので送料500円)。"""
    total, shipping, payment = totals(lines)
    if payment_only:
        rows = [("支払総額", payment)]
    else:
        rows = [("合計金額", total), ("送料", shipping)]
    body = "".join("<tr><td>%s</td><td>%s</td></tr>" % (k, yen(v)) for k, v in rows)
    return ('<table id="%s"><thead><tr><th>項目</th><th>金額</th></tr></thead>'
            '<tbody>%s</tbody></table>' % (table_id, body))


def cart_page(lines, err_order=""):
    empty = "" if lines else '<p id="empty">カートは空です</p>'
    body = """%s
%s
%s
<span id="error-order" class="error" role="alert">%s</span>
<form method="post" action="/order">
<button type="submit" id="order">注文を確定する</button>
</form>""" % (empty, lines_table("cart", lines, True),
              summary_table("summary", lines, False), esc(err_order))
    return page("カート", body)


def complete_page(lines):
    body = "%s\n%s" % (lines_table("order_items", lines, False),
                       summary_table("order_summary", lines, True))
    return page("注文確定", body)


# ---------------------------------------------------------------- input
def validate_qty(raw):
    raw = raw.strip()
    if raw == "":
        return None, MSG_EMPTY
    if not re.fullmatch(r"-?[0-9]+", raw):
        return None, MSG_NOT_INT
    if len(raw) > 12:
        return None, (MSG_BELOW if raw.startswith("-") else MSG_ABOVE)
    n = int(raw)
    if n < MIN_QTY:
        return None, MSG_BELOW
    if n > MAX_QTY:
        return None, MSG_ABOVE
    return n, ""


# ---------------------------------------------------------------- http
class Handler(BaseHTTPRequestHandler):
    server_version = "CartServer/1.0"

    def log_message(self, fmt, *args):
        pass

    # -- helpers
    def cookie(self, name):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v
        return ""

    def send(self, status, body=b"", cookies=(), location=None):
        self.send_response(status)
        if location:
            self.send_header("Location", location)
        for c in cookies:
            self.send_header("Set-Cookie", c)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, location, cookies=()):
        self.send(303, b"", cookies, location)

    @staticmethod
    def set_cookie(name, value, max_age=None):
        c = "%s=%s; Path=/; HttpOnly; SameSite=Lax" % (name, value)
        if max_age is not None:
            c += "; Max-Age=%d" % max_age
        return c

    def form(self):
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 10000)
        except ValueError:
            n = 0
        data = parse_qs(self.rfile.read(n).decode("utf-8", "replace"),
                        keep_blank_values=True)
        return {k: v[0] for k, v in data.items()}

    # -- routes
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/":
            self.send(200, order_form_page())
        elif path == "/cart":
            conn = connect()
            try:
                lines = read_cart(conn)
            finally:
                conn.close()
            self.send(200, cart_page(lines))
        elif path == "/complete":
            lines = parse_lines(self.cookie("receipt"))
            if not lines:
                self.redirect("/")
            else:
                self.send(200, complete_page(lines))
        else:
            self.send(404, page("見つかりません", "<p>ページがありません</p>"))

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == "/add":
            self.add()
        elif path == "/delete":
            self.delete()
        elif path == "/order":
            self.order()
        else:
            self.send(404, page("見つかりません", "<p>ページがありません</p>"))

    def add(self):
        """R-011(依頼者決定): カート内の同一商品の累計が在庫を超えるときは入れない。
        拒否したときはカートを変えない。受け付けたときは同じ商品の行に合算する。"""
        f = self.form()
        product = f.get("product", "")
        raw_qty = f.get("qty", "")
        err_product = "" if product in PRODUCTS else MSG_PRODUCT
        qty, err_qty = validate_qty(raw_qty)
        if err_product or err_qty:
            self.send(200, order_form_page(product, raw_qty, err_product, err_qty))
            return
        name = PRODUCTS[product][0]
        conn = connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            in_cart = read_cart(conn).get(product, 0)
            if in_cart + qty > read_stock(conn)[product]:
                conn.execute("ROLLBACK")
                self.send(200, order_form_page(product, raw_qty, "", MSG_STOCK))
                return
            if conn.execute("SELECT COUNT(*) FROM cart_lines WHERE name = ?",
                            (name,)).fetchone()[0]:
                # 同一商品の行が複数あっても1行にまとめる
                conn.execute("DELETE FROM cart_lines WHERE name = ? AND rowid <> "
                             "(SELECT MIN(rowid) FROM cart_lines WHERE name = ?)",
                             (name, name))
                conn.execute("UPDATE cart_lines SET qty = ? WHERE name = ?",
                             (in_cart + qty, name))
            else:
                conn.execute("INSERT INTO cart_lines (name, qty) VALUES (?, ?)",
                             (name, qty))
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()
        self.redirect("/cart")

    def delete(self):
        product = self.form().get("product", "")
        if product in PRODUCTS:
            conn = connect()
            try:
                conn.execute("DELETE FROM cart_lines WHERE name = ?",
                             (PRODUCTS[product][0],))
            finally:
                conn.close()
        self.redirect("/cart")

    def order(self):
        conn = connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            lines = read_cart(conn)
            if not lines:
                conn.execute("ROLLBACK")
                self.redirect("/cart")
                return
            stock = read_stock(conn)
            if any(q > stock[c] for c, q in lines.items()):
                conn.execute("ROLLBACK")
                self.send(200, cart_page(lines, MSG_ORDER_STOCK))
                return
            for c, q in lines.items():
                conn.execute("UPDATE items SET stock = stock - ? WHERE name = ?",
                             (q, PRODUCTS[c][0]))
            conn.execute("DELETE FROM cart_lines")
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()
        self.redirect("/complete", [
            self.set_cookie("receipt", dump_lines(lines), 3600),
        ])


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    connect().close()
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
