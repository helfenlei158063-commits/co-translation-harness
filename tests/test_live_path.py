"""不联网测试真实调用路径：把所有 provider 指向本地假服务，跑一遍 run。"""
import os, sys, shutil, pathlib, tomllib, json, subprocess
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests")); import fake_server
fake_server.start()
tmp = pathlib.Path("/tmp/harness_live_test"); shutil.rmtree(tmp, ignore_errors=True)
shutil.copytree(ROOT, tmp, ignore=shutil.ignore_patterns("work"))
cfg = (tmp / "config.toml").read_text(encoding="utf-8")
import re
cfg = re.sub(r'base_url = "https://[^"]+"', 'base_url = "http://127.0.0.1:8765/v1"', cfg)
cfg = cfg.replace('base_url = "http://127.0.0.1:8765/v1"\napi_key_env = "ANTHROPIC_API_KEY"', 'base_url = "http://127.0.0.1:8765"\napi_key_env = "ANTHROPIC_API_KEY"')
(tmp / "config.toml").write_text(cfg, encoding="utf-8")
env = dict(os.environ, **{k: "test" for k in ["OPENAI_API_KEY", "DEEPSEEK_API_KEY", "GEMINI_API_KEY", "DASHSCOPE_API_KEY", "ANTHROPIC_API_KEY"]})
sys.path.insert(0, str(tmp)); os.chdir(tmp)
import harness
sys.argv = ["harness.py", "run", "projects/yongle"]; os.environ.update(env); harness.main()
print("usage log:", (tmp / "projects/yongle/work/usage.jsonl").read_text(encoding="utf-8").strip().splitlines()[:4])
# 再测 Anthropic 接口与项目级角色覆盖
p = tmp / "projects/yongle/project.toml"
p.write_text(p.read_text(encoding="utf-8") + '\n[roles.reader]\nprovider = "anthropic"\nmodel = "claude-opus-5-5"\nmax_tokens = 8000\n', encoding="utf-8")
sys.argv = ["harness.py", "review", "projects/yongle"]; harness.main()
print(json.loads((tmp / "projects/yongle/work/review_reader.json").read_text(encoding="utf-8")))
