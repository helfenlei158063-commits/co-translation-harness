"""多智能体协作翻译工作台（网页版）。
本地运行：pip install -r requirements.txt && streamlit run app.py
部署：见 DEPLOY.md（魔搭创空间 / Streamlit Community Cloud）。
"""
import contextlib, csv, io, json, pathlib, re, shutil, tempfile, tomllib, types, zipfile
import streamlit as st
import harness

ROOT = pathlib.Path(__file__).resolve().parent
CFG = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
ROLES = {"analyst": "① 原文分析", "translator": "② 初译", "bilingual": "④ 双语审校",
         "reader": "④ 目标读者（只读译文）", "context": "④ 语境核查"}
PROVIDERS = list(CFG["providers"])
DECISIONS = ["", "采纳", "退回", "委托方", "误报"]
LANGS = {"Chinese": ("Chinese", "zh"), "English": ("English", "en")}

st.set_page_config(page_title="多智能体协作翻译工作台", page_icon="🈯", layout="wide")
S = st.session_state
if "dir" not in S:
    S.dir = pathlib.Path(tempfile.mkdtemp(prefix="mat_"))
    S.log = ""

# ---------------- 工具函数 ----------------
def read_upload(f):
    name = f.name.lower(); data = f.getvalue()
    if name.endswith(".docx"):
        xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8")
        paras = re.findall(r"<w:p[ >].*?</w:p>", xml, re.S)
        return "\n".join("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)) for p in paras)
    if name.endswith(".pdf"):
        try:
            from pypdf import PdfReader
            return "\n".join(pg.extract_text() or "" for pg in PdfReader(io.BytesIO(data)).pages)
        except ImportError:
            st.error("读取 PDF 需要 pypdf：pip install pypdf"); return ""
    return data.decode("utf-8-sig", "ignore")

def segment(text, mode):
    """返回 [(原文片段, 所属段落)]。按句切分时保留段落编号，供语境核查智能体按段落阅读。"""
    paras = [l.strip() for l in text.splitlines() if l.strip()]
    if mode == "按段":
        return [(p, f"第 {k} 段") for k, p in enumerate(paras, 1)]
    out = []
    for k, p in enumerate(paras, 1):
        out += [(x.strip(), f"第 {k} 段") for x in re.split(r"(?<=[。！？!?；;])|(?<=[.!?])\s+(?=[A-Z“\"])", p) if x and x.strip()]
    return out

def project_dir():
    return S.dir / "project"

def write_project(segs, brief, terms, layout, preset, src, tgt, rules_cfg):
    p = project_dir(); work = p / "work"; p.mkdir(exist_ok=True); work.mkdir(exist_ok=True)
    with open(p / "segments.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n"); w.writerow(["id", "src", "tgt", "group"])
        for i, (s_, t_, g_) in enumerate(segs, 1): w.writerow([i, s_.replace("\t", " "), (t_ or "").replace("\t", " "), g_])
    (p / "brief.md").write_text(brief, encoding="utf-8")
    with open(p / "termbase.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f); w.writerow(["src", "tgt", "note"])
        for r in terms:
            if r.get("src"): w.writerow([r.get("src", ""), r.get("tgt", ""), r.get("note", "") or ""])
    if layout: (p / "layout.tsv").write_text(layout, encoding="utf-8")
    rl = "\n".join(f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in rules_cfg.items())
    (p / "project.toml").write_text(f'preset = "{preset}"\nsrc_lang = "{LANGS[src][0]}"\ntgt_lang = "{LANGS[tgt][0]}"\ntgt_code = "{LANGS[tgt][1]}"\nsrc_code = "{LANGS[src][1]}"\n\n[rules]\n{rl}\n', encoding="utf-8")

def load_P():
    P = harness.load_project(project_dir())
    P["roles"].update({k: v for k, v in S.roles.items()})
    P["api_keys"] = {k: v for k, v in S.apikeys.items() if v}
    return P

def call(fn, *extra, **kw):
    """调用 harness 的命令函数，并把它的输出显示在页面上。"""
    buf = io.StringIO(); res = None
    args = types.SimpleNamespace(replay=S.get("replay"), ids=kw.get("ids"))
    with contextlib.redirect_stdout(buf):
        try:
            res = fn(load_P(), args)
        except Exception as e:  # 显示给用户，不让页面崩溃
            print(f"出错：{e}")
    S.log += buf.getvalue(); return res

def read_work(name):
    f = project_dir() / "work" / name
    return f.read_text(encoding="utf-8") if f.exists() else None

# ---------------- 侧栏：模式、模型名单、API Key ----------------
with st.sidebar:
    st.header("模型名单")
    mode = st.radio("使用方式", ["我的项目", "演示一：纪录片解说词（通用文本，无需 API Key）",
                               "演示二：学院网站英文版（网页本地化，无需 API Key）"], key="mode")
    preset = st.selectbox("预设", list(CFG["presets"]), index=0,
                          help="zh2en 汉译英；en2zh 英译汉；domestic 只用国内可直连的服务")
    base = dict(CFG["presets"][preset]); base.setdefault("analyst", base["context"])
    S.roles = {}
    for r, label in ROLES.items():
        c1, c2 = st.columns([1, 1.4])
        prov = c1.selectbox(label, PROVIDERS, index=PROVIDERS.index(base[r]["provider"]), key=f"p_{r}_{preset}")
        model = c2.text_input("模型", base[r]["model"], key=f"m_{r}_{preset}", label_visibility="hidden")
        S.roles[r] = {**{k: v for k, v in base[r].items() if k not in ("provider", "model")}, "provider": prov, "model": model}
    t = S.roles["translator"]["provider"]
    same = [ROLES[r] for r in ("bilingual", "reader") if S.roles[r]["provider"] == t]
    if same: st.warning("、".join(same) + " 与初译同一厂商，建议换一家，以免同源偏差。")
    st.subheader("API Key（只保存在本次会话中）")
    up = st.file_uploader("或上传 models.csv（role,provider,model,api_key）", type=["csv"])
    S.apikeys = {}
    if up:
        for row in csv.DictReader(io.StringIO(up.getvalue().decode("utf-8-sig"))):
            if row.get("role") in S.roles:
                S.roles[row["role"]].update(provider=row["provider"], model=row["model"])
            if row.get("api_key"): S.apikeys[row["provider"]] = row["api_key"]
        st.success("模型名单已载入：" + "；".join(f"{ROLES[k]}={v['provider']}/{v['model']}" for k, v in S.roles.items()))
    used = sorted({v["provider"] for v in S.roles.values()})
    for p in used:
        S.apikeys[p] = st.text_input(p, S.apikeys.get(p, ""), type="password", key=f"k_{p}") or S.apikeys.get(p, "")

st.title("多智能体协作翻译工作台")
st.caption("① 任务简报 → ② 初译 → ③ 规则检查 → ④ 三个审校智能体并行 → ⑤ 人工裁决 → ⑥ 回写。智能体只负责标出问题，是否修改由译者决定。")

demo = mode.startswith("演示")
DEMO = {"演示一": ("documentary", "《永乐大典》纪录片解说词 7 段，GPT-6.1 Sol 初译。双语审校与目标观众两个智能体的意见为论文盲测时保存的输出。"),
        "演示二": ("website", "北京师范大学外国语言文学学院英文站 563 条终稿文本。三个审校智能体的意见为论文盲测时保存的输出。")}
demo_key = mode[:3] if demo else None
S.replay = str(ROOT / "replay" / DEMO[demo_key][0]) if demo else None
tabs = st.tabs(["① 原文与简报", "②③④ 初译与审校", "⑤ 人工裁决", "⑥ 定稿与回写"])

# ---------------- ① 原文与简报 ----------------
with tabs[0]:
    if demo:
        st.info("演示数据：" + DEMO[demo_key][1] + "回放保存的结果，不调用 API。")
        if st.button("载入演示项目", type="primary"):
            shutil.rmtree(project_dir(), ignore_errors=True)
            shutil.copytree(ROOT / "projects" / DEMO[demo_key][0], project_dir()); S.log = ""
            st.success("已载入，请到“②③④ 初译与审校”运行。")
    else:
        c0, c1, c2, c3 = st.columns(4)
        ttype = c0.selectbox("文本类型", ["通用文本（报告、论文、书籍、新闻）", "字幕与配音", "网页与软件界面"])
        src = c1.selectbox("原文语言", list(LANGS), index=0)
        tgt = c2.selectbox("译文语言", list(LANGS), index=1)
        segmode = c3.selectbox("分段方式", ["按句", "按段"], help="按句切分时保留段落编号，语境核查智能体按段落通读")
        f = st.file_uploader("上传原文（TXT、DOCX、PDF；或 TSV：id、src、tgt 三列，已有译文时直接审校）", type=["txt", "docx", "pdf", "tsv"])
        pasted = st.text_area("或粘贴原文", height=180)
        text = read_upload(f) if f else pasted
        segs = []
        if f and f.name.lower().endswith(".tsv"):
            rows = list(csv.DictReader(io.StringIO(text), delimiter="\t"))
            segs = [(r["src"], r.get("tgt", ""), r.get("group", "")) for r in rows]
        elif text.strip():
            segs = [(s_, "", g_) for s_, g_ in segment(text, segmode)]
        st.write(f"共 {len(segs)} 段")
        lay = None
        if ttype.startswith("网页"):
            lay = st.file_uploader("可选：页面结构 layout.tsv（group、id 两列），供语境核查智能体按页面阅读", type=["tsv"])
        if "brief" not in S: S.brief = ""
        if st.button("① 原文分析，生成任务简报草稿", disabled=not segs):
            write_project(segs, "", [], None, preset, src, tgt, {"target_lang": LANGS[tgt][1], "src_lang": LANGS[src][1]})
            S.brief = call(harness.cmd_analyze) or S.brief
        S.brief = st.text_area("任务简报（受众、用途、媒介条件、译名原则；请核改后再进入下一步）", S.brief, height=260)
        st.write("术语库")
        terms = st.data_editor([{"src": "", "tgt": "", "note": ""}], num_rows="dynamic", key="terms")
        with st.expander("规则参数（可不改）"):
            r1, r2, r3 = st.columns(3)
            variants = r1.text_input("变体词组，全文应统一", "Centre/Center; Programme/Program; organisation/organization")
            domains = r2.text_input("邮箱域名白名单（逗号分隔）", "")
            maxc = r3.number_input("每段译文长度上限（字幕与配音用；英文按词，中文按字；0 为不限）", 0, 1000,
                                   110 if ttype.startswith("字幕") else 0)
        if st.button("保存项目", type="primary", disabled=not (segs and S.brief.strip())):
            rules_cfg = {"target_lang": LANGS[tgt][1], "src_lang": LANGS[src][1],
                         "email_domains": [d.strip() for d in domains.split(",") if d.strip()],
                         "variant_groups": [[w.strip() for w in g.split("/")] for g in variants.split(";") if "/" in g]}
            if ttype.startswith("网页"): rules_cfg.update(breadcrumb_prefix="»", min_ratio=0.3)
            if maxc: rules_cfg["max_chars"] = int(maxc)
            write_project(segs, S.brief, terms, lay.getvalue().decode("utf-8") if lay else None,
                          preset, src, tgt, rules_cfg)
            st.success("项目已保存，请到“②③④ 初译与审校”运行。")

# ---------------- ②③④ ----------------
with tabs[1]:
    ready = (project_dir() / "segments.tsv").exists()
    if not ready:
        st.info("请先在第一页载入演示项目或保存自己的项目。")
    else:
        c1, c2 = st.columns(2)
        if c1.button("运行：初译（如需）→ 规则检查 → 并行审校 → 生成裁决表", type="primary"):
            with st.spinner("各智能体工作中……"):
                call(harness.cmd_run)
        if c2.button("只重跑规则检查与审校"):
            with st.spinner("审校中……"):
                call(harness.cmd_check); call(harness.cmd_review); call(harness.cmd_sheet)
        st.code(S.log or "尚未运行", language=None)
        tr = read_work("translations.json")
        if tr:
            with st.expander("查看初译"):
                st.dataframe([{"id": k, "译文": v} for k, v in json.loads(tr).items()], use_container_width=True)

# ---------------- ⑤ 人工裁决 ----------------
with tabs[2]:
    sheet = read_work("sheet.csv")
    if not sheet:
        st.info("运行审校后，这里会出现裁决表。")
    else:
        rows = list(csv.DictReader(io.StringIO(sheet.lstrip("﻿"))))
        K = "裁决(采纳/退回/委托方/误报)"
        st.write(f"待裁决 {len(rows)} 条，多个环节同时标出的排在前面。")
        edited = st.data_editor(rows, use_container_width=True, hide_index=True, key="sheet",
            column_config={K: st.column_config.SelectboxColumn("裁决", options=DECISIONS),
                           "问题": st.column_config.TextColumn(width="large"),
                           "修改建议": st.column_config.TextColumn(width="large")},
            disabled=["id", "原文", "当前译文", "标出环节数", "标出环节", "问题", "修改建议"])
        if st.button("保存裁决，生成定稿与报告", type="primary"):
            p = project_dir() / "work" / "sheet.csv"
            with open(p, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(edited)
            call(harness.cmd_apply); st.success("已生成，请到“⑥ 定稿与回写”下载。")

# ---------------- ⑥ 定稿与回写 ----------------
with tabs[3]:
    files = {"定稿 final.tsv": "work/final.tsv", "委托方报告 client_report.md": "work/client_report.md",
             "裁决表 sheet.csv": "work/sheet.csv", "裁决台账 ledger.jsonl": "work/ledger.jsonl",
             "术语库 termbase.csv（含回写）": "termbase.csv", "调用记录 usage.jsonl": "work/usage.jsonl"}
    any_ = False
    for label, rel in files.items():
        fp = project_dir() / rel
        if fp.exists():
            any_ = True; st.download_button(label, fp.read_bytes(), file_name=fp.name, key=rel)
    redo = read_work("retranslate.txt")
    if redo and redo.strip():
        st.write(f"退回重译 {len(redo.split())} 段")
        if st.button("带着审校意见重译退回段落，并重新审校", disabled=demo):
            call(harness.cmd_translate, ids=str(project_dir() / "work/retranslate.txt"))
            call(harness.cmd_check); call(harness.cmd_review); call(harness.cmd_sheet)
            st.success("已重译并生成新的裁决表。")
    if not any_: st.info("完成裁决后，这里提供下载。")
