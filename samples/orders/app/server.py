"""サンプル対象システム(受発注管理の最小版)。AIDDで作られた実装の代役。
環境変数 BUG=maxlen,required,redirect,quantity,label で不具合を仕込める(実機検品の検出力確認用)。"""
import os, sys, html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

BUGS = set(filter(None, os.environ.get("BUG", "").split(",")))
ORDERS = []
USER, PW = "staff", "pass123"


def page(body, title=""):
    return f"<!doctype html><html lang=ja><meta charset=utf-8><title>{title}</title><body>{body}</body></html>".encode()


def login_page(err=""):
    return page(f"""<h1>ログイン</h1><form method=post action=/login novalidate>
<label for=user_id>ユーザーID</label><input id=user_id name=user_id type=text maxlength=20 required>
<label for=password>パスワード</label><input id=password name=password type=password required>
<button id=login type=submit>ログイン</button><div id=error>{html.escape(err)}</div></form>""", "ログイン")


def new_page(errs=None, vals=None):
    errs, vals = errs or {}, vals or {}
    ml = "" if "maxlen" in BUGS else "maxlength=30"
    lab = "お客様名" if "label" in BUGS else "顧客名"
    req = "" if "required" in BUGS else "required"
    return page(f"""<h1>新規注文登録</h1><form method=post action=/orders/new novalidate>
<label for=customer_name>{lab}</label><input id=customer_name name=customer_name type=text {ml} {req} value="{html.escape(vals.get('customer_name',''))}">
<div id=error-customer_name>{html.escape(errs.get('customer_name',''))}</div>
<label for=quantity>数量</label><input id=quantity name=quantity type=number {req} value="{html.escape(vals.get('quantity',''))}">
<div id=error-quantity>{html.escape(errs.get('quantity',''))}</div>
<button id=register type=submit>登録</button></form>""", "新規注文登録")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code=200, body=b"", headers=()):
        self.send_response(code)
        for k, v in headers: self.send_header(k, v)
        if code == 200: self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers(); self.wfile.write(body)

    def _auth(self): return "sid=ok" in (self.headers.get("Cookie") or "")

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/login": return self._send(200, login_page())
        if p == "/orders":
            if not self._auth() and "redirect" not in BUGS:
                return self._send(302, headers=[("Location", "/login")])
            rows = "".join(f"<tr><td class=name>{html.escape(n)}</td><td class=qty>{q}</td></tr>" for n, q in ORDERS)
            return self._send(200, page(f"<h1>注文一覧</h1><a id=new href=/orders/new>新規登録</a><table id=orders><tbody>{rows}</tbody></table>", "注文一覧"))
        if p == "/orders/new":
            if not self._auth(): return self._send(302, headers=[("Location", "/login")])
            return self._send(200, new_page())
        self._send(404, page("not found"))

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        f = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode()).items()}
        p = self.path
        if p == "/login":
            if f.get("user_id") == USER and f.get("password") == PW:
                return self._send(302, headers=[("Location", "/orders"), ("Set-Cookie", "sid=ok; Path=/")])
            return self._send(200, login_page("IDまたはパスワードが違います"))
        if p == "/orders/new":
            if not self._auth(): return self._send(302, headers=[("Location", "/login")])
            e, name, q = {}, f.get("customer_name", ""), f.get("quantity", "")
            if not name: e["customer_name"] = "顧客名を入力してください"
            elif len(name) > 30 and "maxlen" not in BUGS: e["customer_name"] = "顧客名は30文字以内で入力してください"
            if not q: e["quantity"] = "数量を入力してください"
            else:
                try:
                    v = int(q); hi = 99 if "quantity" in BUGS else 999
                    if not 1 <= v <= hi: e["quantity"] = "数量は1〜999の整数で入力してください"
                except ValueError:
                    e["quantity"] = "数量は1〜999の整数で入力してください"
            if "required" in BUGS: e.pop("customer_name", None) if not name else None
            if e: return self._send(200, new_page(e, f))
            ORDERS.append((name, q))
            return self._send(302, headers=[("Location", "/orders")])
        self._send(404, page("not found"))


if __name__ == "__main__":
    port = int(sys.argv[1])
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
