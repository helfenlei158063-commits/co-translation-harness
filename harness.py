#!/usr/bin/env python3
"""多智能体协作翻译流程（harness）。
用法：
  python harness.py run    projects/website            # 初译(如需) → 规则检查 → 并行审校 → 生成裁决表
  python harness.py apply  projects/website            # 读入人工裁决后的 sheet.csv → 定稿、重译清单、委托方报告、回写
  python harness.py translate projects/yongle [--ids work/retranslate.txt]
  python harness.py check | review | sheet  <project>
  加 --replay replay/website 可用保存的模型输出离线复现（不调用 API）。
"""
import argparse, csv, json, pathlib, sys, time, tomllib, collections
from concurrent.futures import ThreadPoolExecutor
import llm, rules

ROOT = pathlib.Path(__file__).resolve().parent
REVIEWERS = ["bilingual", "reader", "context"]
LABEL = {"rules": "规则检查", "bilingual": "双语审校", "reader": "目标读者", "context": "语境核查"}

# ---------- 读写 ----------
def load_project(pdir):
    pdir = pathlib.Path(pdir)
    cfg = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
    pcfg = tomllib.loads((pdir / "project.toml").read_text(encoding="utf-8"))
    roles = dict(cfg["presets"][pcfg["preset"]]); roles.update(pcfg.get("roles", {}))
    segs = collections.OrderedDict()
    with open(pdir / "segments.tsv", encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            segs[str(row["id"])] = {"src": row["src"], "tgt": row.get("tgt") or "", "group": row.get("group") or ""}
    work = pdir / "work"; work.mkdir(exist_ok=True)
    tj = work / "translations.json"
    if tj.exists():
        for k, v in json.loads(tj.read_text(encoding="utf-8")).items():
            if k in segs: segs[k]["tgt"] = v
    tb = []
    if (pdir / "termbase.csv").exists():
        with open(pdir / "termbase.csv", encoding="utf-8-sig") as f:
            tb = [(r["src"], r["tgt"], r.get("note", "")) for r in csv.DictReader(f)]
    layout = [(v["group"], k) for k, v in segs.items()] if any(v["group"] for v in segs.values()) else []
    if (pdir / "layout.tsv").exists():
        with open(pdir / "layout.tsv", encoding="utf-8") as f:
            layout = [(r["group"], str(r["id"])) for r in csv.DictReader(f, delimiter="\t")]
    brief = (pdir / "brief.md").read_text(encoding="utf-8") if (pdir / "brief.md").exists() else ""
    return dict(dir=pdir, work=work, cfg=cfg, pcfg=pcfg, roles=roles, segs=segs, tb=tb,
                layout=layout, brief=brief)

def client(P, args):
    return llm.Client(P["cfg"]["providers"], log_path=P["work"] / "usage.jsonl",
                      replay_dir=getattr(args, "replay", None), api_keys=P.get("api_keys"))

def chunks(lines, limit):
    buf, n = [], 0
    for ln in lines:
        if buf and n + len(ln) > limit:
            yield buf; buf, n = [], 0
        buf.append(ln); n += len(ln)
    if buf: yield buf

def same_vendor_warning(roles):
    t = roles["translator"]["provider"]
    for r in ("bilingual", "reader"):
        if roles[r]["provider"] == t:
            print(f"[提醒] {LABEL[r]}与初译同为 {t}，同源偏差可能使错误互相掩盖，建议换一家。")

# ---------- ① 原文分析 → 任务简报草稿 ----------
def cmd_analyze(P, args):
    tmpl = (ROOT / "prompts/analyst.md").read_text(encoding="utf-8")
    text = "\n".join(v["src"] for v in P["segs"].values())[:60000]
    role = P["roles"].get("analyst", P["roles"]["context"])
    draft = client(P, args).chat("analyst", role, "You are a senior translation project manager.",
        tmpl.format(src_lang=P["pcfg"]["src_lang"], tgt_lang=P["pcfg"]["tgt_lang"], source=text), replay_key="analyst")
    (P["work"] / "brief_draft.md").write_text(draft, encoding="utf-8")
    print("① 原文分析完成 → work/brief_draft.md（由译者与委托方核改后存为 brief.md）")
    return draft

# ---------- ② 初译 ----------
def cmd_translate(P, args):
    tmpl = (ROOT / "prompts/translator.md").read_text(encoding="utf-8")
    ids = list(P["segs"])
    notes = ""
    if args.ids:
        want = [x.split("\t")[0].strip() for x in pathlib.Path(args.ids).read_text(encoding="utf-8").splitlines() if x.strip()]
        ids = [i for i in want if i in P["segs"]]
        notes_path = P["work"] / "retranslate_notes.json"
        if notes_path.exists():
            nn = json.loads(notes_path.read_text(encoding="utf-8"))
            notes = "Reviewer notes for these segments (address them):\n" + "\n".join(f"{i}: {nn.get(i,'')}" for i in ids)
    c = client(P, args); out = {}
    lines = [f"{i}\t{P['segs'][i]['src']}" for i in ids]
    for b, batch in enumerate(chunks(lines, P["cfg"]["run"]["translate_batch_chars"])):
        text = "\n".join(batch)
        terms = "\n".join(f"{s} = {t}; {n}" for s, t, n in P["tb"] if s and s in text) or "(none)"
        prompt = tmpl.format(brief=P["brief"], terms=terms, src_lang=P["pcfg"]["src_lang"],
                             tgt_lang=P["pcfg"]["tgt_lang"], segments=text, retranslate_notes=notes)
        res = llm.parse_json(c.chat("translator", P["roles"]["translator"],
                                    "You are a professional translator. Output JSON only.", prompt,
                                    replay_key=f"translator_{b}"))
        for it in res["translations"]:
            out[str(it["id"])] = it["tgt"]
        print(f"  初译批次 {b+1}：{len(batch)} 段")
    tj = P["work"] / "translations.json"
    old = json.loads(tj.read_text(encoding="utf-8")) if tj.exists() else {}
    old.update(out); tj.write_text(json.dumps(old, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in out.items(): P["segs"][k]["tgt"] = v
    print(f"② 初译完成：{len(out)} 段 → work/translations.json")

# ---------- ③ 规则检查 ----------
def cmd_check(P, args):
    rc = dict(P["pcfg"].get("rules", {})); rc.setdefault("target_lang", P["pcfg"]["tgt_code"])
    rc.setdefault("src_lang", P["pcfg"].get("src_code", "zh" if rc["target_lang"] == "en" else "en"))
    res = rules.check(P["segs"], rc, P["tb"])
    items = [{"id": i, "category": r, "severity": "major", "issue": m, "fix": ""} for i, r, m in res]
    (P["work"] / "review_rules.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"③ 规则检查：{len(items)} 条 → work/review_rules.json")

# ---------- ④ 并行审校 ----------
def view(P, role):
    S = P["segs"]
    if role == "bilingual":
        return [f"{i}\t{v['src']}\t{v['tgt']}" for i, v in S.items()]
    if role == "reader":
        return [f"{i}\t{v['tgt']}" for i, v in S.items()]
    lines, g0 = [], None
    for g, i in (P["layout"] or [(f"第 {(n // 20) + 1} 部分", i) for n, i in enumerate(S)]):
        if g != g0: lines.append(f"## {g}"); g0 = g
        if i in S: lines.append(f"{i}\t{S[i]['src']}\t{S[i]['tgt']}")
    return lines

def run_reviewer(P, args, role):
    tmpl = (ROOT / f"prompts/reviewer_{role}.md").read_text(encoding="utf-8")
    c = client(P, args); items = []
    limit = 10**9 if args.replay else P["cfg"]["run"]["review_chunk_chars"]   # 回放时整份一次读入
    for b, batch in enumerate(chunks(view(P, role), limit)):
        prompt = tmpl.format(brief=P["brief"], tgt_lang=P["pcfg"]["tgt_lang"], segments="\n".join(batch),
                             taxonomy=(ROOT / "prompts/taxonomy.md").read_text(encoding="utf-8"))
        try:
            raw = c.chat(role, P["roles"][role], "You are a careful translation reviewer. Output JSON only.",
                         prompt, replay_key=role if b == 0 else f"{role}_{b}")
        except llm.LLMError as e:
            if args.replay:
                print(f"   回放数据中没有{LABEL[role]}的输出，跳过"); break
            raise
        res = llm.parse_json(raw)
        for it in res: it["id"] = str(it.get("id", "")); items.append(it)
    (P["work"] / f"review_{role}.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    return role, len(items)

def cmd_review(P, args):
    same_vendor_warning(P["roles"])
    t0 = time.time()
    if P["cfg"]["run"].get("parallel", True):
        with ThreadPoolExecutor(3) as ex:
            res = list(ex.map(lambda r: run_reviewer(P, args, r), REVIEWERS))
    else:
        res = [run_reviewer(P, args, r) for r in REVIEWERS]
    for r, n in res: print(f"④ {LABEL[r]}：{n} 条")
    print(f"   并行审校用时 {time.time()-t0:.1f} 秒")
    return dict(res)

# ---------- ⑤ 裁决表 ----------
def cmd_sheet(P, args):
    merged = collections.OrderedDict()
    stats = {t: collections.Counter() for t in rules.TYPES}
    for role in ["rules"] + REVIEWERS:
        f = P["work"] / f"review_{role}.json"
        if not f.exists(): continue
        for it in json.loads(f.read_text(encoding="utf-8")):
            i = str(it["id"])
            if i not in P["segs"]: continue
            m = merged.setdefault(i, {"by": [], "issues": [], "fixes": [], "types": []})
            ty = rules.type_of(it)
            if ty not in m["types"]: m["types"].append(ty)
            stats[ty][role] += 1
            if LABEL[role] not in m["by"]: m["by"].append(LABEL[role])
            m["issues"].append(f"[{ty}·{LABEL[role]}/{it.get('subtype') or it.get('category','')}] {it.get('issue','')}")
            if it.get("fix"): m["fixes"].append(f"[{LABEL[role]}] {it['fix']}")
    order = list(P["segs"])
    rows = sorted(merged.items(), key=lambda kv: (-len(kv[1]["by"]), order.index(kv[0])))
    path = P["work"] / "sheet.csv"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "原文", "当前译文", "误译类型", "标出环节数", "标出环节", "问题", "修改建议",
                    "裁决(采纳/退回/委托方/误报)", "理由", "定稿译文", "写入术语库(原文=>译文)"])
        for i, m in rows:
            s = P["segs"][i]
            w.writerow([i, s["src"], s["tgt"], "、".join(m["types"]), len(m["by"]), "、".join(m["by"]),
                        "\n".join(m["issues"]), "\n".join(m["fixes"]), "", "", "", ""])
    print(f"⑤ 裁决表：{len(rows)} 条待裁决 → {path}（多个环节同时标出的排在前面）")
    roles = ["rules"] + REVIEWERS; total = sum(sum(c.values()) for c in stats.values()) or 1
    with open(P["work"] / "type_stats.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["误译类型"] + [LABEL[r] for r in roles] + ["合计", "占比"])
        for t in rules.TYPES:
            n = sum(stats[t].values()); w.writerow([t] + [stats[t][r] for r in roles] + [n, f"{n/total:.1%}"])
    print("   按五类误译统计（标记条数）：" + "；".join(f"{t} {sum(stats[t].values())}" for t in rules.TYPES) + " → work/type_stats.csv")

# ---------- ⑤⑥ 应用裁决与回写 ----------
def cmd_apply(P, args):
    path = P["work"] / "sheet.csv"
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    final = {i: v["tgt"] for i, v in P["segs"].items()}
    redo, notes, client_items, new_terms, ledger = [], {}, [], [], []
    stat = collections.Counter()
    for r in rows:
        d = (r["裁决(采纳/退回/委托方/误报)"] or "").strip()
        stat[d or "未裁决"] += 1
        ledger.append({"id": r["id"], "decision": d, "reason": r["理由"], "flagged_by": r["标出环节"],
                       "time": time.strftime("%Y-%m-%d %H:%M")})
        if d == "采纳" and r["定稿译文"].strip():
            final[r["id"]] = r["定稿译文"].strip()
        elif d == "退回":
            redo.append(r["id"]); notes[r["id"]] = r["问题"].replace("\n", " ") + " " + r["理由"]
        elif d == "委托方":
            client_items.append(r)
        if "=>" in r["写入术语库(原文=>译文)"]:
            s, t = r["写入术语库(原文=>译文)"].split("=>", 1)
            new_terms.append((s.strip(), t.strip(), r["理由"].strip()))
    W = P["work"]
    with open(W / "final.tsv", "w", encoding="utf-8") as f:
        f.write("id\tsrc\ttgt\n")
        for i, v in P["segs"].items(): f.write(f"{i}\t{v['src']}\t{final[i]}\n")
    (W / "retranslate.txt").write_text("\n".join(redo), encoding="utf-8")
    (W / "retranslate_notes.json").write_text(json.dumps(notes, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(W / "client_report.md", "w", encoding="utf-8") as f:
        f.write("# 原文内容问题（请委托方确认）\n\n")
        for r in client_items:
            f.write(f"- 【{r['id']}】{r['原文']}\n  问题：{r['问题'].splitlines()[0]}\n  译者说明：{r['理由']}\n")
    if new_terms:   # ⑥ 回写术语库
        tbp = P["dir"] / "termbase.csv"; exists = tbp.exists()
        with open(tbp, "a", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            if not exists: w.writerow(["src", "tgt", "note"])
            for t in new_terms: w.writerow(t)
    with open(W / "ledger.jsonl", "a", encoding="utf-8") as f:
        for x in ledger: f.write(json.dumps(x, ensure_ascii=False) + "\n")
    print("⑤ 裁决统计：", dict(stat))
    print(f"   定稿 → work/final.tsv；退回 {len(redo)} 段 → work/retranslate.txt；委托方问题 {len(client_items)} 条 → work/client_report.md")
    print(f"⑥ 回写术语库 {len(new_terms)} 条；裁决记录追加到 work/ledger.jsonl")
    if redo: print(f"   下一步：python harness.py translate {P['dir']} --ids {W/'retranslate.txt'}，再重新 run 审校")

def cmd_run(P, args):
    if any(not v["tgt"] for v in P["segs"].values()):
        cmd_translate(P, args)
    else:
        print("② 已有译文，跳过初译（审校模式）")
    cmd_check(P, args); cmd_review(P, args); cmd_sheet(P, args)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["analyze", "run", "translate", "check", "review", "sheet", "apply"])
    ap.add_argument("project"); ap.add_argument("--replay"); ap.add_argument("--ids")
    a = ap.parse_args()
    P = load_project(a.project)
    if a.cmd != "analyze" and not P["brief"].strip():
        sys.exit("brief.md 为空：先运行 analyze 生成简报草稿，核改后保存为 brief.md")
    print(f"项目 {P['dir'].name}：{len(P['segs'])} 段；角色配置：" +
          "；".join(f"{LABEL.get(k,k) if k!='translator' else '初译'}={v['provider']}/{v['model']}" for k, v in P["roles"].items()))
    {"analyze": cmd_analyze, "run": cmd_run, "translate": cmd_translate, "check": cmd_check, "review": cmd_review,
     "sheet": cmd_sheet, "apply": cmd_apply}[a.cmd](P, a)

if __name__ == "__main__":
    main()
