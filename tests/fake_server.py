"""本地假 API 服务：模拟 OpenAI 兼容接口和 Anthropic 接口，用来在没有网络时检查调用代码是否正确。"""
import json, http.server, threading, re
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        user = body["messages"][-1]["content"]
        if "TRANSLATOR" in user:
            segs = re.findall(r"^(\d+)\t(.*)$", user.split("<segments>")[1], re.M)
            out = json.dumps({"translations": [{"id": i, "tgt": f"[EN] {s}"} for i, s in segs]}, ensure_ascii=False)
        else:
            out = json.dumps([{"id": "1", "category": "fluency", "severity": "minor", "issue": f"test from {body['model']}", "fix": ""}])
        if self.path.endswith("/v1/messages"):
            res = {"content": [{"type": "text", "text": out}], "usage": {"input_tokens": 10, "output_tokens": 5}}
        else:
            res = {"choices": [{"message": {"content": out}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
        b = json.dumps(res).encode(); self.send_response(200)
        self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
def start(port=8765):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=s.serve_forever, daemon=True).start(); return s
