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
        const r = (m[i] = m[i] || { by: [], issues: [], fixes: [] });
        if (!r.by.includes(LABEL[role])) r.by.push(LABEL[role]);
        r.issues.push(`[${LABEL[role]}/${it.category || ""}${it.severity ? "/" + it.severity : ""}] ${it.issue || ""}`);
        if (it.fix) r.fixes.push(`[${LABEL[role]}] ${it.fix}`);
      }
    }
    return Object.entries(m)
      .sort((a, b) => b[1].by.length - a[1].by.length || order.indexOf(a[0]) - order.indexOf(b[0]))
      .map(([i, r]) => ({ id: i, src: byId[i].src, tgt: byId[i].tgt, by: r.by, issues: r.issues, fixes: r.fixes,
        decision: "", reason: "", final: "", term: "" }));
  }

  // ---------------- 模型调用 ----------------
  const PROVIDERS = {
    deepseek: { label: "DeepSeek", base: "https://api.deepseek.com", kind: "openai", key: "https://platform.deepseek.com/api_keys" },
    openrouter: { label: "OpenRouter（一个 Key 调用 GPT、Gemini、Claude、千问等）", base: "https://openrouter.ai/api/v1", kind: "openai", key: "https://openrouter.ai/keys" },
    gemini: { label: "Google Gemini", base: "https://generativelanguage.googleapis.com/v1beta", kind: "gemini", key: "https://aistudio.google.com/apikey" },
    openai: { label: "OpenAI", base: "https://api.openai.com/v1", kind: "openai", key: "https://platform.openai.com/api-keys" },
    anthropic: { label: "Anthropic Claude", base: "https://api.anthropic.com", kind: "anthropic", key: "https://console.anthropic.com/settings/keys" },
    qwen: { label: "通义千问（阿里云百炼）", base: "https://dashscope.aliyuncs.com/compatible-mode/v1", kind: "openai", key: "https://bailian.console.aliyun.com/" },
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

  const api = { nums, checkRules, segment, fill, view, chunks, parseJSON, mergeSheet, callLLM, PROVIDERS, LABEL };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.MAT = api;
})(typeof window !== "undefined" ? window : globalThis);
