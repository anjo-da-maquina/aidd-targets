"""サンプル対象システム4: 会員登録ウィザード(入力→確認→完了)。キー制御・フォーカス・Tab順・戻る時の状態復元・日付の論理チェック。
BUG: no_restore,no_escape,no_enter,focus_wrong,err_focus,tab_order,period_off,confirm_wrong,end_equal"""
import os, sys, html, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

BUGS = set(filter(None, os.environ.get("BUG", "").split(",")))
STATE, E = {}, html.escape


def head(t): return f"<!doctype html><html lang=ja><meta charset=utf-8><title>{t}</title><body><h1>{t}</h1>"


def entry(err=None, v=None):
    err, v = err or {}, v or {}
    first = next((k for k in ("name", "start", "end") if k in err), None)
    af = lambda k: " autofocus" if (k == first and "err_focus" not in BUGS) or (first is None and k == "name" and "focus_wrong" not in BUGS) else ""
    e = lambda k: f'<div id="error-{k}">{E(err.get(k, ""))}</div>'
    nxt, rst = '<button id=next type=submit>次へ</button>', '<button id=reset type=reset>クリア</button>'
    btns = rst + nxt if "tab_order" in BUGS else nxt + rst
    js = ("" if "no_escape" in BUGS else "document.getElementById('name').addEventListener('keydown',e=>{if(e.key==='Escape')e.target.value=''});") + \
         ("document.getElementById('name').addEventListener('keydown',e=>{if(e.key==='Enter')e.preventDefault()});" if "no_enter" in BUGS else "")
    return (head("会員登録") + f"""<form method=post action=/entry novalidate>
<label for=name>氏名</label><input id=name name=name type=text maxlength=20 required{af('name')} value="{E(v.get('name',''))}">{e('name')}
<label for=start>利用開始日</label><input id=start name=start type=date required{af('start')} value="{E(v.get('start',''))}">{e('start')}
<label for=end>利用終了日</label><input id=end name=end type=date required{af('end')} value="{E(v.get('end',''))}">{e('end')}
{btns}</form><script>{js}</script></body></html>""").encode()


def confirm():
    v = dict(STATE)
    if "confirm_wrong" in BUGS: v["end"] = v.get("start", "")
    return (head("入力内容の確認") + f"""<p>氏名: <span id=c_name>{E(v.get('name',''))}</span></p>
<p>開始日: <span id=c_start>{E(v.get('start',''))}</span></p><p>終了日: <span id=c_end>{E(v.get('end',''))}</span></p>
<form method=get action=/entry><input type=hidden name=restore value=1><button id=back type=submit>戻る</button></form>
<form method=post action=/commit><button id=commit type=submit>登録</button></form></body></html>""").encode()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code=200, body=b"", headers=()):
        self.send_response(code)
        for k, v in headers: self.send_header(k, v)
        if code == 200: self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        p, _, q = self.path.partition("?")
        if p == "/entry":
            return self._send(200, entry(v=STATE if "restore=1" in q and "no_restore" not in BUGS else None))
        if p == "/confirm": return self._send(200, confirm())
        if p == "/complete": return self._send(200, (head("登録完了") + "</body></html>").encode())
        self._send(404, b"nf")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        f = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode(), keep_blank_values=True).items()}
        if self.path == "/commit": return self._send(302, headers=[("Location", "/complete")])
        if self.path != "/entry": return self._send(404, b"nf")
        e = {}
        if not f.get("name"): e["name"] = "氏名を入力してください"
        elif len(f["name"]) > 20: e["name"] = "氏名は20文字以内で入力してください"
        if not f.get("start"): e["start"] = "開始日を入力してください"
        if not f.get("end"): e["end"] = "終了日を入力してください"
        if "start" not in e and "end" not in e:
            s, t = (datetime.date.fromisoformat(f[k]) for k in ("start", "end"))
            if t < s or (t == s and "end_equal" in BUGS): e["end"] = "終了日は開始日以後にしてください"
            elif (t - s).days > (30 if "period_off" in BUGS else 29): e["end"] = "期間は30日以内にしてください"
        if e: return self._send(200, entry(e, f))
        STATE.clear(); STATE.update(f)
        self._send(302, headers=[("Location", "/confirm")])


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
