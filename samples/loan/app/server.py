"""サンプル対象システム2: 備品貸出申請フォーム。プルダウン/コンボ/ラジオ/チェック/表示切替/活性切替/禁止文字/形式を含む。
BUG=カンマ区切り: radio_init,opt_missing,combo_missing,addr_always,agree_enabled,no_forbid,email_any,days_init,days_text,addr_optional,mail_dup"""
import os, sys, html, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

BUGS = set(filter(None, os.environ.get("BUG", "").split(",")))
E = html.escape


def form(err=None, v=None):
    err, v = err or {}, v or {}
    equips = [("notepc", "ノートPC"), ("monitor", "モニター"), ("projector", "プロジェクター")]
    if "opt_missing" in BUGS: equips = equips[:2]
    opts = '<option value="">選択してください</option>' + "".join(f'<option value="{a}"{" selected" if v.get("equip")==a else ""}>{b}</option>' for a, b in equips)
    dept_opts = "" if "combo_missing" in BUGS else "".join(f'<option value="{d}">' for d in ["総務", "開発", "営業"])
    recv = v.get("receive", "delivery" if "radio_init" in BUGS else "counter")
    days = v.get("days", "5" if "days_init" in BUGS else "7")
    dtype = "text" if "days_text" in BUGS else "number"
    e = lambda k: f'<div id="error-{k}">{E(err.get(k, ""))}</div>'
    return f"""<!doctype html><html lang=ja><meta charset=utf-8><title>備品貸出申請</title><body>
<h1>備品貸出申請</h1>
<form method=post action=/apply novalidate>
<label for=user_name>利用者名</label><input id=user_name name=user_name type=text maxlength=20 required value="{E(v.get('user_name',''))}">{e('user_name')}
<label for=email>メールアドレス</label><input id=email name=email type=text required value="{E(v.get('email',''))}">{e('email')}
<label for=equip>{"備品の種類" if "label_equip" in BUGS else "備品種別"}</label><select id=equip name=equip required>{opts}</select>{e('equip')}
<label for=days>貸出日数</label><input id=days name=days type={dtype} min=1 max=14 value="{E(days)}">{e('days')}
<fieldset id=receive_group><legend>受取方法</legend>
<input type=radio id=receive_counter name=receive value=counter{" checked" if recv=="counter" else ""}><label for=receive_counter>窓口</label>
<input type=radio id=receive_delivery name=receive value=delivery{" checked" if recv=="delivery" else ""}><label for=receive_delivery>配送</label></fieldset>
<div id=addr_box><label for=address>配送先住所</label><input id=address name=address type=text maxlength=100 value="{E(v.get('address',''))}">{e('address')}</div>
<fieldset id=acc_group><legend>付属品</legend>
<input type=checkbox id=acc_charger name=acc value=charger><label for=acc_charger>充電器</label>
<input type=checkbox id=acc_case name=acc value=case><label for=acc_case>ケース</label></fieldset>
<label for=dept>部署</label><input id=dept name=dept list=dept_list maxlength=30 value="{E(v.get('dept',''))}"><datalist id=dept_list>{dept_opts}</datalist>{e('dept')}
<input type=checkbox id=agree name=agree value=1><label for=agree>利用規約に同意する</label>
<button id=apply type=submit {"" if "agree_enabled" in BUGS else "disabled"}>申請</button>
</form>
<script>
const q=s=>document.querySelector(s);
function sync(){{
  {"" if "addr_always" in BUGS else "q('#addr_box').hidden = !q('#receive_delivery').checked;"}
  {"" if "agree_enabled" in BUGS else "q('#apply').disabled = !q('#agree').checked;"}
}}
document.addEventListener('change', sync); sync();
</script></body></html>""".encode()


def done(): return "<!doctype html><html lang=ja><meta charset=utf-8><title>申請完了</title><body><h1>申請完了</h1></body></html>".encode()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code=200, body=b"", headers=()):
        self.send_response(code)
        for k, v in headers: self.send_header(k, v)
        if code == 200: self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/apply": return self._send(200, form())
        if p == "/done": return self._send(200, done())
        self._send(404, b"not found")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        f = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode(), keep_blank_values=True).items()}
        if self.path != "/apply": return self._send(404, b"not found")
        e = {}
        u = f.get("user_name", "")
        if not u: e["user_name"] = "利用者名を入力してください"
        elif len(u) > 20: e["user_name"] = "利用者名は20文字以内で入力してください"
        elif ("<" in u or ">" in u) and "no_forbid" not in BUGS: e["user_name"] = "利用者名に「<」「>」は使用できません"
        m = f.get("email", "")
        if not m: e["email"] = "メールアドレスを入力してください"
        elif not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", m) and "email_any" not in BUGS: e["email"] = "メールアドレスの形式が正しくありません"
        if f.get("equip", "") not in ("notepc", "monitor", "projector"): e["equip"] = "備品種別を選択してください"
        d = f.get("days", "")
        if not d: e["days"] = "貸出日数を入力してください"
        else:
            try:
                if not 1 <= int(d) <= 14: raise ValueError
            except ValueError: e["days"] = "貸出日数は1〜14の整数で入力してください"
        if f.get("receive") == "delivery":
            a = f.get("address", "")
            if not a and "addr_optional" not in BUGS: e["address"] = "配送先住所を入力してください"
            elif len(a) > 100: e["address"] = "配送先住所は100文字以内で入力してください"
        if len(f.get("dept", "")) > 30: e["dept"] = "部署は30文字以内で入力してください"
        if e: return self._send(200, form(e, f))
        self._send(302, headers=[("Location", "/done")])


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
