"""用论文第 2 节的例子检验规则模块：每个例子的初译都应被规则标出。"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import rules
CASES = [
    ("例[1] 注号丢失", "capable of evolving in tandem with threats they are designed to mitigate and not just react once the harm is done.68", "……而不是在伤害发生后才做出反应。", "footnote"),
    ("例[2] 信息单元遗漏", "Am I building capabilities that will matter beyond the classroom (reasoning, collaboration, persistence) or am I taking shortcuts that feel productive now but weaken my capacity over time?", "", "empty"),
    ("例[4] 定语堆叠", "This includes clear protocols for responsible data use, transparent consent systems with specific safeguards for children…", "这包括负责任的数据使用的清晰规程、带有儿童专项保障的透明同意体系……", "de_stacking"),
    ("例[5] 被动翻译腔", "This shift raises a fundamental question: are learners safe in these environments?", "这一转变被提出了一个根本性问题：学习者是否安全？", "passive"),
    ("例[6] 一逗到底", "However, in an educational setting, a structural tension persists since academic institutions remain accountable for learner protection, even if they often lack full visibility and control over third-party technologies and AI systems.", "然而，在教育环境中，一种结构性张力持续存在，因为学术机构仍须对学习者保护负责，即使它们往往缺乏对第三方技术和 AI 系统的全面可见性和控制。", "run_on"),
    ("例[10] 译名并列", "the risks associated with AI, such as cognitive offloading, misinformation…", "与 AI 相关的风险，如认知外包（认知卸载）、虚假信息……", "parallel_terms"),
    ("例[15] 来源误标", "FIGURE 5 Global PISA scores, 2000-2022…Source: Organisation for Economic Co-operation and Development (OECD).", "图 5 ｜ 全球 PISA 成绩，2000—2022 年　来源：世界经济论坛（WEF）", "added_source"),
]
ok = 0
for name, s, t, want in CASES:
    got = {r for _, r, _ in rules.check({"1": {"src": s, "tgt": t}}, {"target_lang": "zh", "src_lang": "en"}, [])}
    hit = want in got; ok += hit
    print(("✓" if hit else "✗"), name, "→", rules.TYPE_OF[want], sorted(got))
print(f"{ok}/{len(CASES)} 个论文例子被规则标出"); sys.exit(0 if ok == len(CASES) else 1)
