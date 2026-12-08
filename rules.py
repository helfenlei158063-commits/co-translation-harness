"""规则检查：能用规则判断的问题不交给模型。每条规则返回 (id, rule, 说明)。"""
import re, collections

CJK = re.compile(r"[一-鿿]")

_W = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_W.update({w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())})
_ORD = {"first": 1, "second": 2, "third": 3, "fifth": 5, "eighth": 8, "ninth": 9, "twelfth": 12}
_MULT = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9, "万": 10**4, "亿": 10**8}

_CN = {c: i for i, c in enumerate("零一二三四五六七八九")}; _CN["两"] = 2

def _cn2int(t):
    total, cur = 0, 0
    for ch in t:
        if ch in _CN: cur = _CN[ch]
        elif ch in "十百千":
            total += (cur or 1) * {"十": 10, "百": 100, "千": 1000}[ch]; cur = 0
    return total + cur

def _word2int(w):
    w = w.lower()
    parts = w.split("-")
    if len(parts) == 2 and parts[0] in _W:
        last = parts[1]
        last = last[:-2] if last.endswith("th") and last[:-2] in _W else last
        last = {"first": "one", "second": "two", "third": "three", "fifth": "five", "eighth": "eight", "ninth": "nine"}.get(last, last)
        if last in _W: return _W[parts[0]] + _W[last]
    if w in _ORD: return _ORD[w]
    if w in ("decade", "decades"): return 10
    if w == "dozen": return 12
    b = w[:-2] if w.endswith("th") and w[:-2] in _W else w
    b = {"twentie": "twenty", "thirtie": "thirty", "fortie": "forty", "fiftie": "fifty", "sixtie": "sixty"}.get(b, b)
    if b in _W and w not in ("one", "second"): return _W[b]
    return None

def _nums(s):
    """把阿拉伯数字、中文数字（带量词）、英文数词和序数词、万/亿/thousand/million 统一换算成数值后比较。"""
    s = s.replace(",", "")
    s = re.sub(r"([一二三四五六七八九])[、\s]([一二三四五六七八九])([千万])", r"\1\3 \2\3", s)
    s = re.sub(r"[零一二两三四五六七八九]+[十百千][零一二两三四五六七八九十百千]*|十[一二三四五六七八九]?(?=年|卷|册|人|种|届|讲|次|岁|世纪|个|位|多)",
               lambda m: str(_cn2int(m.group(0))), s)
    s = re.sub(r"[一二三](?=等奖)", lambda m: str(_CN[m.group(0)]), s)
    s = re.sub(r"(?<=[之第])[一二三四五六七八九](?![十百千])", lambda m: str(_CN[m.group(0)]), s)
    s = re.sub(r"[零一二两三四五六七八九]{2,}(?=年|卷|册|人|种|届|讲|次|岁|万|亿|世纪)|[二三四五六七八九](?=年|卷|册|人|种|届|讲|次|岁|万|亿|世纪)",
               lambda m: str(_cn2int(m.group(0))), s)
    s = re.sub(r"[A-Za-z]+(?:-[A-Za-z]+)?", lambda m: str(_word2int(m.group(0))) if _word2int(m.group(0)) is not None else m.group(0), s)
    s = re.sub(r"(\d+)\s+(?:to|or)\s+(\d+)\s+(thousand|million)", r"\1 \3 to \2 \3", s)
    s = re.sub(r"(\d+(?:\.\d+)?)\s*(万|亿|hundred|thousand|million|billion)",
               lambda m: str(int(round(float(m.group(1)) * _MULT[m.group(2)]))), s)
    return sorted(set(float(x) for x in re.findall(r"\d+(?:\.\d+)?", s)))

SUP = "⁰¹²³⁴⁵⁶⁷⁸⁹"
PAIRS = [("“", "”"), ("（", "）"), ("《", "》"), ("(", ")"), ("[", "]")]

def _ratio(s, t, src_lang, tgt_lang):
    """译文长度 / 原文长度：中文按字符、英文按词，换算成可比单位（1 个英文词约合 1.6 个汉字）。"""
    def units(x, lang):
        return len(CJK.findall(x)) / 1.6 if lang == "zh" else len(re.findall(r"[A-Za-z]+", x))
    a, b = units(s, src_lang), units(t, tgt_lang)
    return (b / a) if a >= 8 else None

def check(segs, cfg, termbase):
    """通用规则检查。segs: {id: {"src","tgt"}}；cfg 为 project.toml 的 [rules]：
    src_lang / target_lang（zh 或 en）、min_ratio / max_ratio、email_domains、variant_groups、
    breadcrumb_prefix（网页项目才设）、max_chars（字幕：每段译文的最大字符数，英文按词计）。"""
    out = []
    tl = cfg.get("target_lang", "en"); sl = cfg.get("src_lang", "zh" if tl == "en" else "en")
    src2tgt = {v["src"].strip(): v["tgt"].strip() for v in segs.values()}
    ok_domains = set(cfg.get("email_domains", []))
    bc = cfg.get("breadcrumb_prefix", "")
    for i, v in segs.items():
        s, t = v["src"], v["tgt"]
        if not t.strip():
            out.append((i, "empty", "译文为空")); continue
        if t.strip() == s.strip() and (CJK.search(s) if sl == "zh" else re.search(r"[A-Za-z]{3,}", s)):
            out.append((i, "untranslated", "译文与原文相同，可能未翻译"))
        # 网页项目：面包屑“» X”须与栏目 X 的译文一致
        if bc and s.startswith(bc):
            x = s.lstrip(bc + " ").strip()
            if x in src2tgt and t.lstrip(bc + " ").strip() != src2tgt[x]:
                out.append((i, "breadcrumb", f"“{s}”的译文应与栏目“{x}”的译文 {src2tgt[x]} 一致"))
        # 数字（中文数字、英文数词、万/亿/million 已换算）
        if cfg.get("numbers", True) and not re.search(cfg.get("number_skip", r"^第\s*\d+\s*页$"), s):
            ns, nt = _nums(s), _nums(t)
            if ns and ns != nt:
                out.append((i, "number", f"数字不一致：原文 {ns}，译文 {nt}"))
        # 注号：英文句末数字或上标数字
        marks = re.findall(r"(?<=[a-z\.\)\]\"”])(\d{1,3})(?=\s|$)", s) + [c for c in s if c in SUP]
        for m in marks:
            if m not in t and m.translate(str.maketrans("0123456789", SUP)) not in t:
                out.append((i, "footnote", f"注号 {m} 在译文中缺失"))
        # 网址与邮箱原样保留
        for u in re.findall(r"https?://\S+|[\w.\-]+@[\w.\-]+", s):
            if u.rstrip(".,;)") not in t:
                out.append((i, "url_email", f"网址或邮箱 {u} 未原样保留"))
        for d in re.findall(r"@([\w.\-]+)", t):
            if ok_domains and d not in ok_domains:
                out.append((i, "email", f"邮箱域名 {d} 不在白名单中，请核对原文"))
        # 表层编辑错误
        if re.search(r"\b(\w{3,}) \1\b", t, re.I):
            out.append((i, "duplicate", "译文有重复词"))
        if tl == "en" and re.search(r"[A-Za-z][:;,][A-Za-z]", t) and "@" not in t and "http" not in t:
            out.append((i, "spacing", "标点后缺空格"))
        if tl == "en" and CJK.search(t):
            out.append((i, "residue", "英文译文中残留中文字符"))
        if tl == "zh" and re.search(r"[\u4e00-\u9fff][,;:?!][\u4e00-\u9fff]|[\u4e00-\u9fff]\s*\.\s*$", t):
            out.append((i, "punctuation", "中文译文中使用了半角标点"))
        for a, b in PAIRS:
            if t.count(a) != t.count(b) and s.count(a) == s.count(b):
                out.append((i, "brackets", f"译文中 {a}{b} 不成对")); break
        # 长度比异常
        r = _ratio(s, t, sl, tl)
        if r is not None and r < cfg.get("min_ratio", 0.45):
            out.append((i, "too_short", f"译文明显偏短（长度比 {r:.2f}），可能漏译"))
        if r is not None and r > cfg.get("max_ratio", 2.2):
            out.append((i, "too_long", f"译文明显偏长（长度比 {r:.2f}），可能增译"))
        # 字幕或配音：每段长度上限
        mx = cfg.get("max_chars")
        if mx:
            n = len(t.split()) if tl == "en" else len(CJK.findall(t))
            if n > mx:
                out.append((i, "too_long_to_voice", f"本段 {n} {'词' if tl == 'en' else '字'}，超过上限 {mx}"))
        # 术语库
        for ts, tt, note in termbase:
            if ts and ts in s and tt and tt.lower() not in t.lower():
                out.append((i, "termbase", f"术语“{ts}”应译为 {tt}（{note}）" if note else f"术语“{ts}”应译为 {tt}"))
    # 同一原文、不同译文
    by_src = collections.defaultdict(set)
    for v in segs.values():
        if v["tgt"].strip(): by_src[v["src"].strip()].add(v["tgt"].strip())
    for i, v in segs.items():
        if len(by_src[v["src"].strip()]) > 1:
            out.append((i, "inconsistent", "同一原文在不同位置译法不同"))
    # 术语库中的词在全文译法是否统一（同一术语出现多种译法时提示）
    # 变体用词一致性（如 Center/Centre、programme/program）
    for group in cfg.get("variant_groups", []):
        cnt = collections.Counter()
        for v in segs.values():
            for w in group:
                if re.search(r"\b" + re.escape(w) + r"\b", v["tgt"]): cnt[w] += 1
        if len(cnt) > 1:
            major = cnt.most_common(1)[0][0]
            for i, v in segs.items():
                for w in group:
                    if w != major and re.search(r"\b" + re.escape(w) + r"\b", v["tgt"]):
                        out.append((i, "variant", f"全文多用 {major}，此处用 {w}"))
    return out
