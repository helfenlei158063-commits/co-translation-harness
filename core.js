/* 多智能体协作翻译流程：浏览器端核心逻辑（与 Python 版 harness 的规则和提示词一致）。
   本文件不含界面代码，也可在 Node 中加载测试。 */
(function (root) {
  "use strict";
  const CJK = /[一-鿿]/g;
  const cjkCount = (s) => (s.match(CJK) || []).length;

  // ---------------- 数字归一 ----------------
  const W = {};
  "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen"
    .split(" ").forEach((w, i) => (W[w] = i));
  "twenty thirty forty fifty sixty seventy eighty ninety".split(" ").forEach((w, i) => (W[w] = 10 * (i + 2)));
  const ORD = { first: 1, second: 2, third: 3, fifth: 5, eighth: 8, ninth: 9, twelfth: 12 };
  const MULT = { hundred: 100, thousand: 1e3, million: 1e6, billion: 1e9, "万": 1e4, "亿": 1e8 };
  const CN = { "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "两": 2 };
  const ORDFIX = { first: "one", second: "two", third: "three", fifth: "five", eighth: "eight", ninth: "nine" };

  function cn2int(t) {
    let total = 0, cur = 0;
    for (const ch of t) {
      if (ch in CN) cur = CN[ch];
      else if ("十百千".includes(ch)) { total += (cur || 1) * { "十": 10, "百": 100, "千": 1000 }[ch]; cur = 0; }
    }
    return total + cur;
  }
  function stripTh(w) {
    let b = w.endsWith("th") && W[w.slice(0, -2)] !== undefined ? w.slice(0, -2) : w;
    return { twentie: "twenty", thirtie: "thirty", fortie: "forty", fiftie: "fifty", sixtie: "sixty" }[b] || b;
  }
  function word2int(w0) {
    const w = w0.toLowerCase(), parts = w.split("-");
    if (parts.length === 2 && W[parts[0]] !== undefined) {
      let last = stripTh(parts[1]); last = ORDFIX[last] || last;
      if (W[last] !== undefined) return W[parts[0]] + W[last];
    }
    if (ORD[w] !== undefined) return ORD[w];
    if (w === "decade" || w === "decades") return 10;
    if (w === "dozen") return 12;
    const b = stripTh(w);
    if (W[b] !== undefined && w !== "one" && w !== "second") return W[b];
    return null;
  }
  function nums(s) {
    s = s.replace(/,/g, "");
    s = s.replace(/([一二三四五六七八九])[、\s]([一二三四五六七八九])([千万])/g, "$1$3 $2$3");
    s = s.replace(/[一二三四五六七八九零两]+[十百千][零一二两三四五六七八九十百千]*|十[一二三四五六七八九]?(?=年|卷|册|人|种|届|讲|次|岁|世纪|个|位|多)/g, (m) => String(cn2int(m)));
    s = s.replace(/[一二三](?=等奖)/g, (m) => String(CN[m]));
    s = s.replace(/(?<=[之第])[一二三四五六七八九](?![十百千])/g, (m) => String(CN[m]));
    s = s.replace(/([零一二两三四五六七八九]{2,}|[二三四五六七八九])(?=年|卷|册|人|种|届|讲|次|岁|万|亿|世纪)/g, (m) => String(cn2int(m)));
    s = s.replace(/[A-Za-z]+(?:-[A-Za-z]+)?/g, (m) => { const v = word2int(m); return v === null ? m : String(v); });
    s = s.replace(/(\d+)\s+(?:to|or)\s+(\d+)\s+(thousand|million)/g, "$1 $3 to $2 $3");
    s = s.replace(/(\d+(?:\.\d+)?)\s*(万|亿|hundred|thousand|million|billion)/g, (m, a, b) => String(Math.round(parseFloat(a) * MULT[b])));
    const v = [...new Set((s.match(/\d+(?:\.\d+)?/g) || []).map(Number))];
    return v.sort((a, b) => a - b);
  }

  // ---------------- 五类误译（论文第 2 节） ----------------
  const TYPES = ["形式", "表达", "语义与术语", "语境与事实", "功能"];
  const TYPE_OF = {};
  const _T = {
    "形式": "empty untranslated footnote number url_email email duplicate spacing residue punctuation brackets too_short too_long breadcrumb question_count omission addition mismatch format fragment layout omission_repetition",
    "表达": "fluency unidiomatic de_stacking passive run_on unclear",
    "语义与术语": "accuracy terminology consistency inconsistent variant termbase term_consistency misleading_term parallel_terms term_culture",
    "语境与事实": "logic_or_fact contradiction source_fact number_date cross_reference timeline_logic cross_group_inconsistency contact fact added_source misleading",
    "功能": "too_long_to_voice number_density unexplained unexplained_transliteration name_or_term audience",
  };
  for (const [t, cs] of Object.entries(_T)) cs.split(" ").forEach((c) => (TYPE_OF[c] = t));
  const typeOf = (it) => (TYPES.includes((it.type || "").trim()) ? it.type.trim() : TYPE_OF[it.category] || "表达");

  // ---------------- 规则检查 ----------------
  const SUP = "⁰¹²³⁴⁵⁶⁷⁸⁹";
  const PAIRS = [["“", "”"], ["（", "）"], ["《", "》"], ["(", ")"], ["[", "]"]];
  const cnt = (s, ch) => s.split(ch).length - 1;
  const esc = (x) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  function ratio(s, t, sl, tl) {
    const u = (x, l) => (l === "zh" ? cjkCount(x) / 1.6 : (x.match(/[A-Za-z]+/g) || []).length);
    const a = u(s, sl), b = u(t, tl);
    return a >= 8 ? b / a : null;
  }

  function checkRules(segs, cfg, termbase) {
    const out = [], tl = cfg.target_lang || "en", sl = cfg.src_lang || (tl === "en" ? "zh" : "en");
    const add = (id, category, issue) => out.push({ id, category, severity: "major", issue, fix: "" });
    const src2tgt = {}; segs.forEach((v) => (src2tgt[v.src.trim()] = (v.tgt || "").trim()));
    const okDom = new Set(cfg.email_domains || []), bc = cfg.breadcrumb_prefix || "";
    for (const v of segs) {
      const s = v.src, t = v.tgt || "", i = v.id;
      if (!t.trim()) { add(i, "empty", "译文为空"); continue; }
      if (t.trim() === s.trim() && (sl === "zh" ? /[一-鿿]/.test(s) : /[A-Za-z]{3,}/.test(s))) add(i, "untranslated", "译文与原文相同，可能未翻译");
      if (bc && s.startsWith(bc)) {
        const x = s.replace(new RegExp("^[" + esc(bc) + "\\s]+"), "").trim();
        if (x in src2tgt && t.replace(new RegExp("^[" + esc(bc) + "\\s]+"), "").trim() !== src2tgt[x]) add(i, "breadcrumb", `“${s}”的译文应与栏目“${x}”的译文 ${src2tgt[x]} 一致`);
      }
      if (cfg.numbers !== false && !/^第\s*\d+\s*页$/.test(s)) {
        const ns = nums(s), nt = nums(t);
        if (ns.length && ns.join() !== nt.join()) add(i, "number", `数字不一致：原文 [${ns}]，译文 [${nt}]`);
      }
      const marks = (s.match(/(?<=[a-z.)\]"”])(\d{1,3})(?=\s|$)/g) || []).concat([...s].filter((c) => SUP.includes(c)));
      for (const m of marks) {
        const sup = m.replace(/\d/g, (d) => SUP[d]);
        if (!t.includes(m) && !t.includes(sup)) add(i, "footnote", `注号 ${m} 在译文中缺失`);
      }
      for (const u of s.match(/https?:\/\/\S+|[\w.\-]+@[\w.\-]+/g) || []) {
        if (!t.includes(u.replace(/[.,;)]+$/, ""))) add(i, "url_email", `网址或邮箱 ${u} 未原样保留`);
      }
      for (const m of t.matchAll(/@([\w.\-]+)/g)) if (okDom.size && !okDom.has(m[1])) add(i, "email", `邮箱域名 ${m[1]} 不在白名单中，请核对原文`);
      if (/\b(\w{3,}) \1\b/i.test(t)) add(i, "duplicate", "译文有重复词");
      if (tl === "en" && /[A-Za-z][:;,][A-Za-z]/.test(t) && !t.includes("@") && !t.includes("http")) add(i, "spacing", "标点后缺空格");
      if (tl === "en" && /[一-鿿]/.test(t)) add(i, "residue", "英文译文中残留中文字符");
      if (tl === "zh" && /[一-鿿][,;:?!][一-鿿]|[一-鿿]\s*\.\s*$/.test(t)) add(i, "punctuation", "中文译文中使用了半角标点");
      for (const [a, b] of PAIRS) if (cnt(t, a) !== cnt(t, b) && cnt(s, a) === cnt(s, b)) { add(i, "brackets", `译文中 ${a}${b} 不成对`); break; }
      const qs = (s.match(/[?？]/g) || []).length, qt = (t.match(/[?？]/g) || []).length;
      if (qs !== qt) add(i, "question_count", `问句数量不一致（原文 ${qs}，译文 ${qt}），可能漏译或增译`);
      const LAB = /(?:来源|資料來源|Source)\s*[:：|｜](.*)/i, sl_ = s.match(LAB), tl_ = t.match(LAB);
      if (tl_ && !sl_) add(i, "added_source", "译文增加了原文没有的来源标注，请核对原报告");
      else if (tl_ && sl_) { const acr = sl_[1].match(/\b[A-Z]{2,6}\b/g) || [];
        if (acr.length && !acr.some((a) => tl_[1].includes(a))) add(i, "added_source", `译文的来源标注与原文（${acr.join("、")}）不符`); }
      if (tl === "zh") {
        for (const cl of t.split(/[，。；！？]/)) { const k = cnt(cl, "的"); if (k >= 3) { add(i, "de_stacking", `定语堆叠：一个分句中有 ${k} 个“的”`); break; } }
        if (t.includes("被") && !/\b(is|are|was|were|be|been|being)\s+\w+(ed|en)\b/.test(s)) add(i, "passive", "原文不是被动结构，译文用了“被”，可能是被动翻译腔");
        for (const se of t.split(/[。！？]/)) { const k = cnt(se, "，"); if (k >= 6 || (k >= 4 && se.length >= 60)) { add(i, "run_on", `长句一逗到底（一句中有 ${k} 个逗号）`); break; } }
        const m = t.match(/([\u4e00-\u9fff]{2,4})（([\u4e00-\u9fff]{2,6})）/);
        if (m && !s.includes(m[2])) add(i, "parallel_terms", `“${m[0]}”括号内并列两个译名，需择一统一`);
      }
      if (tl === "en") {
        for (const se of t.split(/(?<=[.!?])\s+/)) { const k = se.split(/\s+/).filter(Boolean).length; if (k > (cfg.max_sentence_words || 45)) { add(i, "run_on", `句子过长（${k} 词），可考虑拆分`); break; } }
      }
      const r = ratio(s, t, sl, tl);
      if (r !== null && r < (cfg.min_ratio ?? 0.45)) add(i, "too_short", `译文明显偏短（长度比 ${r.toFixed(2)}），可能漏译`);
      if (r !== null && r > (cfg.max_ratio ?? 2.2)) add(i, "too_long", `译文明显偏长（长度比 ${r.toFixed(2)}），可能增译`);
      if (cfg.max_chars) {
        const n = tl === "en" ? t.split(/\s+/).filter(Boolean).length : cjkCount(t);
        if (n > cfg.max_chars) add(i, "too_long_to_voice", `本段 ${n} ${tl === "en" ? "词" : "字"}，超过上限 ${cfg.max_chars}`);
      }
      for (const tb of termbase) {
        if (tb.src && s.includes(tb.src) && tb.tgt && !t.toLowerCase().includes(tb.tgt.toLowerCase()))
          add(i, "termbase", `术语“${tb.src}”应译为 ${tb.tgt}` + (tb.note ? `（${tb.note}）` : ""));
      }
    }
    const bySrc = {};
    segs.forEach((v) => { if ((v.tgt || "").trim()) (bySrc[v.src.trim()] = bySrc[v.src.trim()] || new Set()).add(v.tgt.trim()); });
    segs.forEach((v) => { if (bySrc[v.src.trim()] && bySrc[v.src.trim()].size > 1) add(v.id, "inconsistent", "同一原文在不同位置译法不同"); });
    for (const group of cfg.variant_groups || []) {
      const c = {};
      segs.forEach((v) => group.forEach((w) => { if (new RegExp("\\b" + esc(w) + "\\b").test(v.tgt || "")) c[w] = (c[w] || 0) + 1; }));
      const keys = Object.keys(c);
      if (keys.length > 1) {
        const major = keys.sort((a, b) => c[b] - c[a])[0];
        segs.forEach((v) => group.forEach((w) => {
          if (w !== major && new RegExp("\\b" + esc(w) + "\\b").test(v.tgt || "")) add(v.id, "variant", `全文多用 ${major}，此处用 ${w}`);
        }));
      }
    }
    return out;
  }

  // ---------------- 分段 ----------------
  function segment(text, mode) {
    const paras = text.split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
    if (mode === "para") return paras.map((p, k) => ({ src: p, group: `第 ${k + 1} 段` }));
    const out = [];
    paras.forEach((p, k) => {
      p.split(/(?<=[。！？!?；;])|(?<=[.!?])\s+(?=[A-Z“"])/).map((x) => x && x.trim()).filter(Boolean)
        .forEach((x) => out.push({ src: x, group: `第 ${k + 1} 段` }));
    });
    return out;
  }

  // ---------------- 提示词与视图 ----------------
  function fill(tmpl, vars) {
    return tmpl.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m)).replace(/\{\{/g, "{").replace(/\}\}/g, "}");
  }
  function view(segs, role, layout) {
    if (role === "bilingual") return segs.map((v) => `${v.id}\t${v.src}\t${v.tgt}`);
    if (role === "reader") return segs.map((v) => `${v.id}\t${v.tgt}`);
    const byId = Object.fromEntries(segs.map((v) => [v.id, v]));
    let order = layout && layout.length ? layout
      : segs.some((v) => v.group) ? segs.map((v) => [v.group, v.id]) : segs.map((v, n) => [`第 ${Math.floor(n / 20) + 1} 部分`, v.id]);
    const lines = []; let g0 = null;
    for (const [g, i] of order) {
      if (g !== g0) { lines.push(`## ${g}`); g0 = g; }
      if (byId[i]) lines.push(`${i}\t${byId[i].src}\t${byId[i].tgt}`);
    }
    return lines;
  }
  function chunks(lines, limit) {
    const out = []; let buf = [], n = 0;
    for (const l of lines) { if (buf.length && n + l.length > limit) { out.push(buf); buf = []; n = 0; } buf.push(l); n += l.length; }
    if (buf.length) out.push(buf);
    return out;
  }
  function parseJSON(text) {
    let t = text.trim();
    if (t.startsWith("```")) t = t.split("\n").slice(1).join("\n").replace(/```\s*$/, "");
    const pairs = [["[", "]"], ["{", "}"]].sort((a, b) => {
      const ia = t.indexOf(a[0]), ib = t.indexOf(b[0]);
      return (ia < 0 ? 1e9 : ia) - (ib < 0 ? 1e9 : ib);
    });
    for (const [o, c] of pairs) {
      const i = t.indexOf(o), j = t.lastIndexOf(c);
      if (i >= 0 && j > i) { try { return JSON.parse(t.slice(i, j + 1)); } catch (e) { /* try next */ } }
    }
    throw new Error("模型输出不是合法 JSON：" + text.slice(0, 200));
  }

  // ---------------- 裁决表 ----------------
  const LABEL = { rules: "规则检查", bilingual: "双语审校", reader: "目标读者", context: "语境核查" };
  function mergeSheet(segs, reviews) {
    const order = segs.map((v) => v.id), byId = Object.fromEntries(segs.map((v) => [v.id, v])), m = {};
    for (const role of ["rules", "bilingual", "reader", "context"]) {
      for (const it of reviews[role] || []) {
        const i = String(it.id); if (!byId[i]) continue;
        const r = (m[i] = m[i] || { by: [], issues: [], fixes: [], types: [] }), ty = typeOf(it);
        if (!r.types.includes(ty)) r.types.push(ty);
        if (!r.by.includes(LABEL[role])) r.by.push(LABEL[role]);
        r.issues.push(`[${ty}·${LABEL[role]}/${it.subtype || it.category || ""}] ${it.issue || ""}`);
        if (it.fix) r.fixes.push(`[${LABEL[role]}] ${it.fix}`);
      }
    }
    return Object.entries(m)
      .sort((a, b) => b[1].by.length - a[1].by.length || order.indexOf(a[0]) - order.indexOf(b[0]))
      .map(([i, r]) => ({ id: i, src: byId[i].src, tgt: byId[i].tgt, by: r.by, types: r.types, issues: r.issues, fixes: r.fixes,
        decision: "", reason: "", final: "", term: "" }));
  }

  function typeStats(reviews) {
    const roles = ["rules", "bilingual", "reader", "context"], st = {};
    TYPES.forEach((t) => (st[t] = Object.fromEntries(roles.map((r) => [r, 0]))));
    roles.forEach((r) => (reviews[r] || []).forEach((it) => st[typeOf(it)][r]++));
    return st;
  }

  // ---------------- 模型调用 ----------------
  const PROVIDERS = {
    deepseek: { label: "DeepSeek", base: "https://api.deepseek.com", kind: "openai", key: "https://platform.deepseek.com/api_keys" },
    openrouter: { label: "OpenRouter（一个 Key 调用 GPT、Gemini、Claude、千问等）", base: "https://openrouter.ai/api/v1", kind: "openai", key: "https://openrouter.ai/keys" },
    gemini: { label: "Google Gemini", base: "https://generativelanguage.googleapis.com/v1beta", kind: "gemini", key: "https://aistudio.google.com/apikey" },
    openai: { label: "OpenAI", base: "https://api.openai.com/v1", kind: "openai", key: "https://platform.openai.com/api-keys" },
    anthropic: { label: "Anthropic Claude", base: "https://api.anthropic.com", kind: "anthropic", key: "https://console.anthropic.com/settings/keys" },
    qwen: { label: "通义千问（阿里云百炼）", base: "https://dashscope.aliyuncs.com/compatible-mode/v1", kind: "openai", key: "https://bailian.console.aliyun.com/" },
    kimi: { label: "Kimi（月之暗面）", base: "https://api.moonshot.cn/v1", kind: "openai", key: "https://platform.moonshot.cn/console/api-keys" },
    zhipu: { label: "智谱 GLM", base: "https://open.bigmodel.cn/api/paas/v4", kind: "openai", key: "https://open.bigmodel.cn/usercenter/apikeys" },
    doubao: { label: "豆包（火山方舟，模型名填推理接入点 ID）", base: "https://ark.cn-beijing.volces.com/api/v3", kind: "openai", key: "https://console.volcengine.com/ark" },
    minimax: { label: "MiniMax", base: "https://api.minimax.chat/v1", kind: "openai", key: "https://platform.minimaxi.com/user-center/basic-information/interface-key" },
    siliconflow: { label: "硅基流动 SiliconFlow（一个 Key 调用多家开源模型）", base: "https://api.siliconflow.cn/v1", kind: "openai", key: "https://cloud.siliconflow.cn/account/ak" },
    mistral: { label: "Mistral", base: "https://api.mistral.ai/v1", kind: "openai", key: "https://console.mistral.ai/api-keys" },
    xai: { label: "xAI Grok", base: "https://api.x.ai/v1", kind: "openai", key: "https://console.x.ai/" },
    custom: { label: "其他 OpenAI 兼容接口（自填地址）", base: "", kind: "openai", key: "" },
  };

  async function callLLM(role, system, user, keys, fetchImpl) {
    const f = fetchImpl || root.fetch.bind(root);
    const p = PROVIDERS[role.provider], key = keys[role.provider];
    if (!key) throw new Error(`没有填写 ${p.label} 的 API Key`);
    const base = (role.provider === "custom" ? keys.custom_base : p.base || "").replace(/\/$/, "");
    let res, data, text, usage = {};
    const t0 = Date.now();
    try {
      if (p.kind === "gemini") {
        res = await f(`${base}/models/${encodeURIComponent(role.model)}:generateContent?key=${encodeURIComponent(key)}`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ systemInstruction: { parts: [{ text: system }] }, contents: [{ role: "user", parts: [{ text: user }] }],
            generationConfig: { temperature: role.temperature ?? 0.2, responseMimeType: "application/json" } }) });
        data = await res.json();
        if (!res.ok) throw new Error(data.error ? data.error.message : res.status);
        text = (data.candidates?.[0]?.content?.parts || []).map((x) => x.text || "").join("");
        usage = { input: data.usageMetadata?.promptTokenCount, output: data.usageMetadata?.candidatesTokenCount };
      } else if (p.kind === "anthropic") {
        res = await f(`${base}/v1/messages`, { method: "POST",
          headers: { "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json", "anthropic-dangerous-direct-browser-access": "true" },
          body: JSON.stringify({ model: role.model, max_tokens: 16000, system, messages: [{ role: "user", content: user }] }) });
        data = await res.json();
        if (!res.ok) throw new Error(data.error ? data.error.message : res.status);
        text = (data.content || []).map((b) => b.text || "").join("");
        usage = { input: data.usage?.input_tokens, output: data.usage?.output_tokens };
      } else {
        const body = { model: role.model, messages: [{ role: "system", content: system }, { role: "user", content: user }] };
        if (role.temperature !== undefined) body.temperature = role.temperature;
        res = await f(`${base}/chat/completions`, { method: "POST",
          headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" }, body: JSON.stringify(body) });
        data = await res.json();
        if (!res.ok) throw new Error(data.error ? (data.error.message || JSON.stringify(data.error)) : res.status);
        text = data.choices[0].message.content || "";
        usage = { input: data.usage?.prompt_tokens, output: data.usage?.completion_tokens };
      }
    } catch (e) {
      if (e instanceof TypeError) throw new Error(`${p.label} 无法从浏览器直接访问（网络或跨域限制）。可改用 OpenRouter，或换一家厂商。`);
      throw new Error(`${p.label}：${e.message}`);
    }
    return { text, usage: { ...usage, seconds: (Date.now() - t0) / 1000, provider: role.provider, model: role.model } };
  }


  // ---------------- 按文本信息推荐模型 ----------------
  // 经验规则：依据术语表实验（Gemini 改动克制、ChatGPT 善于按说明重组句式、Kimi 自由重译时改写幅度大、
  // DeepSeek 上下文长且单价低）和项目实践。推荐只是起点，模型名请以各厂商当前列表为准。
  const GENRES = { political: "时政文献与官方文件", academic: "学术论文与研究报告", news: "新闻报道", literary: "文学与典籍",
    marketing: "宣传与营销文案", av: "字幕与配音", web: "网页与软件界面", legal: "法律与合同", tech: "技术说明与操作手册", general: "其他通用文本" };
  const STYLES = { formal: "正式庄重", plain: "平实说明", colloquial: "口语生动", literary: "文学修辞" };
  const TARGETS = { norm: "规范优先：贴近原文，严守既定译名和表述口径", natural: "自然优先：符合译入语读者的阅读习惯",
    concise: "简洁口语：适合字幕、配音和界面短句", localize: "本地化改写：可调整结构和表达，以传播效果为准" };
  const M = { dsf: ["deepseek", "deepseek-flash"], dsp: ["deepseek", "deepseek-v4-pro"], gem: ["gemini", "gemini-4-argon"],
    gpt: ["openrouter", "openai/gpt-6.1-sol"], qwen: ["qwen", "qwen4-max"], cla: ["anthropic", "claude-sonnet-5-5"] };
  const OR = { "deepseek-flash": "deepseek/deepseek-v4-flash", "deepseek-v4-pro": "deepseek/deepseek-v4-pro", "gemini-4-argon": "google/gemini-4-argon", "qwen4-max": "qwen/qwen4-max" };
  const WHY = {
    gem_tr: "改动克制，按术语表套用译名时较少连带改写其他句子，适合规范优先的文本",
    gpt_tr: "善于按说明重组句式，语篇衔接和译入语表达较强，适合自然优先或需要改写的文本",
    dsp_tr: "中文表达规范，长文本单价低",
    qwen_tr: "中文表达自然，适合面向中文读者的改写",
    bi: "和初译来自不同厂商，避免同源模型的盲点前后互相掩盖",
    rd: "只读译文、模拟目标读者，选第三家厂商，和初译、双语审校都不同源",
    cla_rd: "英文写作能力强，只读译文、模拟英语读者检查是否自然；和初译、双语审校分属三家厂商",
    ctx: "上下文长、单价低，可一次通读全文核查前后一致",
    an: "原文分析和起草任务简报，任务简单，选低价模型即可",
  };

  function recommend(info) {
    const zh2en = info.dir !== "en2zh";
    const free = ["natural", "localize", "concise"].includes(info.target) || ["literary", "marketing", "av", "news"].includes(info.genre);
    let tr, trWhy;
    if (zh2en) { [tr, trWhy] = free ? ["gpt", "gpt_tr"] : ["gem", "gem_tr"]; }
    else { [tr, trWhy] = free ? ["qwen", "qwen_tr"] : ["dsp", "dsp_tr"]; }
    const bi = tr === "gem" ? "dsp" : "gem";
    const rd = zh2en ? (tr === "gpt" ? "cla" : "gpt") : (tr === "qwen" ? "dsp" : "qwen");
    const pick = { analyst: ["dsf", "an"], translator: [tr, trWhy], bilingual: [bi, "bi"], reader: [rd, rd === "cla" ? "cla_rd" : "rd"], context: ["dsf", "ctx"] };
    const roles = {}, why = {};
    for (const [r, [k, w]] of Object.entries(pick)) {
      let [p, m] = M[k];
      if (info.keys === "openrouter") { if (p !== "openrouter" && !OR[m]) [p, m] = M.dsp; m = p === "openrouter" ? m : OR[m]; p = "openrouter"; }
      if (info.keys === "deepseek") { [p, m] = r === "translator" || r === "bilingual" ? M.dsp : M.dsf; }
      roles[r] = { provider: p, model: m, temperature: r === "translator" ? (free ? 0.4 : 0.2) : 0.1 };
      why[r] = WHY[w];
    }
    const notes = [];
    if (info.keys === "deepseek") notes.push("只用一家厂商时，初译和审校同源，同一模型的盲点可能互相掩盖，人工裁决时要格外留意双语审校没有标出的段落。");
    if (info.termbase === "strict") {
      notes.push("有必须严格执行的术语表：回写术语时要求模型只替换术语并逐条列出改动，不要让它借机重译全文。");
      notes.push("术语表中来自整句意译或改变句子关系的条目，先单独标注，交译者人工处理，不纳入模型的自动替换。");
      if (free) notes.push("译入语风格偏自然，和术语规范之间容易冲突：可先由改动克制的模型套用术语，再把术语嵌入生硬的段落交给擅长重组句式的模型润色，并要求它不得改动已确认的术语。");
    }
    if (info.length === "long") notes.push("篇幅较长：语境核查一次读入全文，初译和审校按批次运行，注意查看各批次之间的译名是否一致。");
    if (info.genre === "av") notes.push("字幕与配音：第 2 步已打开每段长度上限，请按画面时长核改。");
    const step2 = { ttype: info.genre === "av" ? "av" : info.genre === "web" ? "web" : "general", sl: zh2en ? "zh" : "en", tl: zh2en ? "en" : "zh",
      seg: ["political", "literary", "academic"].includes(info.genre) ? "para" : "sent" };
    const brief = [`文本类型：${GENRES[info.genre] || ""}`, `原文文风：${STYLES[info.style] || ""}`, `译入语风格：${TARGETS[info.target] || ""}`,
      `术语要求：${{ strict: "有核定术语表，必须严格执行", ref: "有术语表，供参考", none: "暂无术语表" }[info.termbase] || ""}`].join("\n");
    return { roles, why, notes, step2, brief };
  }

  function inferInfo(text) {
    const t = String(text || ""), cjk = (t.match(/[\u4e00-\u9fff]/g) || []).length, lat = (t.match(/[A-Za-z]+/g) || []).length;
    const zh = cjk > lat * 1.5, why = [];
    const has = (re) => (t.match(re) || []).length;
    const lines = t.split(/\n+/).filter((x) => x.trim()), avgLine = lines.length ? t.replace(/\n/g, "").length / lines.length : 0;
    let genre = "general";
    const tests = [
      ["av", has(/\d{1,2}:\d{2}:\d{2}|-->|【画外音】|旁白|解说/g) >= 2 || (lines.length > 15 && avgLine < (zh ? 22 : 45)), "有时间码、旁白标记或大量短行"],
      ["political", has(/习近平|中国共产党|党中央|总书记|新时代|中国式现代化|社会主义|人民代表大会|国务院|Communist Party|CPC|socialism/g) >= 2, "出现党政文献的常用表述"],
      ["legal", has(/甲方|乙方|本合同|本协议|条款|违约|shall|hereby|herein|Article \d/g) >= 2, "出现合同条款用语"],
      ["web", has(/首页|联系我们|关于我们|版权所有|登录|注册|Home|Contact us|About us|Sign in|©/g) >= 2, "出现网站导航和界面用语"],
      ["academic", has(/摘要|关键词|参考文献|研究表明|本文|Abstract|Keywords|et al\.|In this study/g) >= 2, "出现论文的结构用语"],
      ["news", has(/记者|日电|据.{0,10}报道|新华社|reported|according to|said on/g) >= 2, "出现新闻报道的消息来源用语"],
      ["marketing", has(/立即|限时|优惠|全新|！|Buy now|exclusive|limited|discover/gi) >= 3, "出现宣传促销用语"],
      ["tech", has(/安装|步骤|配置|参数|点击|设置|install|click|settings|configure|step \d/gi) >= 3, "出现操作说明用语"],
      ["literary", has(/曰|兮|之乎|“[^”]{2,40}”他|她说|poem|chapter/g) >= 3, "出现文学或古典表述"],
    ];
    for (const [g, ok, w] of tests) if (ok) { genre = g; why.push(w); break; }
    if (genre === "general") why.push("没有明显的体裁特征，按通用文本处理");
    const sents = t.split(zh ? /[。！？!?]/ : /[.!?]\s/).filter((x) => x.trim()), avgS = sents.length ? t.length / sents.length : 0;
    let style = "plain";
    if (["political", "legal"].includes(genre) || avgS > (zh ? 60 : 160)) style = "formal";
    else if (genre === "literary") style = "literary";
    else if (["av", "marketing"].includes(genre) || has(/吧|呢|啊|咱|！|gonna|you'll/g) >= 3) style = "colloquial";
    const target = { political: "norm", legal: "norm", academic: "norm", tech: "norm", av: "concise", marketing: "localize", web: "localize" }[genre] || "natural";
    const size = zh ? cjk : lat, length = size > (zh ? 30000 : 20000) ? "long" : size > (zh ? 3000 : 2000) ? "mid" : "short";
    why.push(`平均句长约 ${Math.round(avgS)} 字符，判为“${STYLES[style]}”`);
    return { info: { dir: zh ? "zh2en" : "en2zh", genre, style, target, length }, why };
  }

  const api = { TYPES, typeOf, typeStats, nums, checkRules, segment, fill, view, chunks, parseJSON, mergeSheet, callLLM, PROVIDERS, LABEL, recommend, inferInfo, GENRES, STYLES, TARGETS };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.MAT = api;
})(typeof window !== "undefined" ? window : globalThis);
