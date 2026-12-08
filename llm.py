"""模型调用层：只用 Python 标准库，支持 OpenAI 兼容接口（OpenAI、DeepSeek、Gemini、通义千问）
和 Anthropic 接口；另有 replay 模式，用保存的输出离线复现流程。"""
import json, os, time, urllib.request, urllib.error, pathlib

class LLMError(RuntimeError):
    pass

def _post(url, headers, body, timeout=600, retries=3):
    data = json.dumps(body).encode("utf-8")
    for k in range(retries):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "ignore")[:500]
            if e.code in (429, 500, 502, 503, 529) and k < retries - 1:
                time.sleep(5 * (k + 1)); continue
            raise LLMError(f"HTTP {e.code} {url}: {msg}")
        except urllib.error.URLError as e:
            if k < retries - 1:
                time.sleep(5 * (k + 1)); continue
            raise LLMError(f"无法连接 {url}: {e.reason}")

class Client:
    """providers 来自 config.toml 的 [providers.*]；role 来自 [roles.*]。"""
    def __init__(self, providers, log_path=None, replay_dir=None, api_keys=None):
        self.providers = providers
        self.api_keys = api_keys or {}   # 网页版按会话传入，不写入环境变量，避免多用户之间串用
        self.log_path = log_path
        self.replay_dir = pathlib.Path(replay_dir) if replay_dir else None

    def chat(self, role_name, role, system, user, replay_key=None):
        t0 = time.time()
        if self.replay_dir is not None:
            f = self.replay_dir / f"{replay_key or role_name}.json"
            if not f.exists():
                raise LLMError(f"replay 模式缺少文件 {f}")
            text, usage = f.read_text(encoding="utf-8"), {}
        else:
            p = self.providers[role["provider"]]
            key = self.api_keys.get(role["provider"]) or os.environ.get(p["api_key_env"], "")
            if not key:
                raise LLMError(f"未设置环境变量 {p['api_key_env']}（{role['provider']} 的 API Key）")
            if p.get("format", "openai") == "anthropic":
                body = {"model": role["model"], "max_tokens": role.get("max_tokens", 16000),
                        "system": system, "messages": [{"role": "user", "content": user}]}
                if "temperature" in role: body["temperature"] = role["temperature"]
                res = _post(p["base_url"].rstrip("/") + "/v1/messages",
                            {"x-api-key": key, "anthropic-version": "2023-06-01",
                             "content-type": "application/json"}, body)
                text = "".join(b.get("text", "") for b in res.get("content", []))
                u = res.get("usage", {})
                usage = {"input": u.get("input_tokens"), "output": u.get("output_tokens")}
            else:
                body = {"model": role["model"],
                        "messages": [{"role": "system", "content": system},
                                     {"role": "user", "content": user}]}
                for k in ("temperature", "max_tokens", "reasoning_effort"):
                    if k in role: body[k] = role[k]
                if role.get("json_mode"): body["response_format"] = {"type": "json_object"}
                res = _post(p["base_url"].rstrip("/") + "/chat/completions",
                            {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, body)
                text = res["choices"][0]["message"]["content"] or ""
                u = res.get("usage", {})
                usage = {"input": u.get("prompt_tokens"), "output": u.get("completion_tokens")}
        rec = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "role": role_name,
               "provider": role.get("provider"), "model": role.get("model"),
               "seconds": round(time.time() - t0, 1), **usage}
        if self.log_path:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return text

def parse_json(text):
    """从模型输出中取出 JSON（容忍 ```json 包裹和前后说明文字）。"""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1].rsplit("```", 1)[0]
    pairs = [("[", "]"), ("{", "}")]
    pairs.sort(key=lambda p: t.find(p[0]) if t.find(p[0]) != -1 else 10**9)
    for opener, closer in pairs:
        i, j = t.find(opener), t.rfind(closer)
        if i != -1 and j > i:
            try:
                return json.loads(t[i:j + 1])
            except json.JSONDecodeError:
                pass
    raise LLMError("模型输出不是合法 JSON：" + text[:300])
