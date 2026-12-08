"""用项目组的标注（gold）评估各环节的检出情况。用法：python eval/score.py projects/website"""
import json, sys, pathlib
P = pathlib.Path(sys.argv[1]) / "work"
E_ = pathlib.Path(__file__).parent
g = json.load(open(E_ / "gold_website.json", encoding="utf-8"))["web"]
gold = {}
for k, v in g["form"].items():
    for i in v: gold.setdefault(str(i), "form")
for c in ("expression", "semantic", "context"):
    for i in g[c]: gold.setdefault(str(i), c)
adj = json.load(open(E_ / "adjudication_extra.json", encoding="utf-8"))
valid, source, fp = (set(map(str, adj[k])) for k in ("valid", "source", "fp"))
allids = set(); unknown = set()
print(f"{'环节':<6}{'标出':>6}{'命中':>6}{'新有效':>7}{'原文问题':>8}{'误报':>6}{'未复核':>7}")
for role in ["rules", "bilingual", "reader", "context"]:
    ids = {str(x["id"]) for x in json.load(open(P / f"review_{role}.json", encoding="utf-8"))}
    allids |= ids
    rest = ids - set(gold)
    u = rest - valid - source - fp; unknown |= u
    print(f"{role:<10}{len(ids):>6}{len(ids & set(gold)):>6}{len(rest & valid):>7}{len(rest & source):>8}{len(rest & fp):>6}{len(u):>7}")
rest = allids - set(gold)
print(f"{'合计':<8}{len(allids):>6}{len(allids & set(gold)):>6}{len(rest & valid):>7}{len(rest & source):>8}{len(rest & fp):>6}{len(rest - valid - source - fp):>7}")
print(f"检出率 {len(allids & set(gold))}/{len(gold)} = {len(allids & set(gold))/len(gold):.1%}")
print("漏检：", sorted(set(gold) - allids, key=int))
print("未复核：", sorted(unknown, key=int))
