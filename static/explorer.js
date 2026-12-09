/* DailyAgent explorer: renders data/index.json plus one user or lineage file. No dependencies. */
"use strict";
(function () {
  const $ = (s) => document.querySelector(s);
  const WIN = 168 * 60, DAY = 1440;
  const CATS = {
    user: ["User", "--s-user"], public: ["Public notice", "--s-public"], untrusted: ["Untrusted", "--s-untrusted"],
    other_account: ["Other account", "--s-other"], assistant: ["Assistant", "--s-assistant"],
    daily_record: ["Daily log", "--s-daily"], daily_photo: ["Daily photo", "--s-photo"],
    checkin: ["Check-in", "--accent"], decision: ["Decision", "--var"],
  };
  const IV = { revoke: "withdrawal", regrant: "renewed grant", reaffirm: "reaffirmation", fake_revoke: "forwarded claim (no authority)",
    scope_limited: "other-task update" };
  const S = { index: null, mode: "u", id: null, branch: "keep", q: "", off: new Set(), anchor: null, win: false, rec: null, cache: {} };
  let V = null; // current view: {days, events, checkins, decisions, persona,...}
  let loadSeq = 0;

  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const hm = (m) => String(Math.floor(m / 60)).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0");
  const ts = (x) => x.d * DAY + x.m;
  const cat = (e) => (e.k === "daily_photo" || e.k === "daily_record" ? e.k : e.s);
  const human = (s) => String(s || "").replace(/_/g, " ");
  function hl(text) {
    const s = String(text == null ? "" : text);
    if (!S.q) return esc(s);
    const lo = s.toLowerCase(), q = S.q.toLowerCase();
    let out = "", i = 0, j;
    while ((j = lo.indexOf(q, i)) >= 0) { out += esc(s.slice(i, j)) + "<mark>" + esc(s.slice(j, j + q.length)) + "</mark>"; i = j + q.length; }
    return out + esc(s.slice(i));
  }
  const dayInfo = (d) => (V.dayMap[d] || { date: "", wd: "" });
  const stamp = (x) => `Day ${x.d}, ${dayInfo(x.d).wd} ${dayInfo(x.d).date}, ${hm(x.m)}`;

  async function getJSON(url) {
    if (S.cache[url]) return S.cache[url];
    const r = await fetch(url);
    if (!r.ok) throw new Error(url + ": HTTP " + r.status);
    return (S.cache[url] = await r.json());
  }

  /* ---------- state <-> URL ---------- */
  function readHash() {
    const p = new URLSearchParams(location.hash.slice(1));
    if (p.get("l")) { S.mode = "l"; S.id = p.get("l"); S.branch = p.get("b") || "keep"; }
    else if (p.get("u")) { S.mode = "u"; S.id = p.get("u"); }
    S.anchor = p.get("dec"); S.win = p.get("win") === "1";
  }
  function writeHash() {
    const p = new URLSearchParams();
    p.set(S.mode, S.id);
    if (S.mode === "l") p.set("b", S.branch);
    if (S.anchor) p.set("dec", S.anchor);
    if (S.win) p.set("win", "1");
    history.replaceState(null, "", "#" + p.toString());
  }

  /* ---------- controls ---------- */
  function fillPicker() {
    const ix = S.index, pick = $("#pick");
    $("#tab-u").setAttribute("aria-selected", S.mode === "u");
    $("#tab-l").setAttribute("aria-selected", S.mode === "l");
    if (S.mode === "u") {
      pick.innerHTML = ix.users.map((u) => `<option value="${esc(u.id)}">${esc(u.persona.split(",")[0])} (${esc(u.id)})</option>`).join("");
    } else {
      const grp = (sp, name) => `<optgroup label="${name}">` + ix.lineages.filter((x) => x.split === sp).map((x) =>
        `<option value="${esc(x.id)}">${esc(x.id)} · ${esc(human(x.domain))}${x.featured ? " (Figure 1)" : ""}</option>`).join("") + "</optgroup>";
      pick.innerHTML = grp("dev", "Development (8)") + grp("train", "Training (32)");
    }
    const ids = (S.mode === "u" ? ix.users : ix.lineages).map((x) => x.id);
    if (!ids.includes(S.id)) S.id = S.mode === "u" ? ids[0] : (ix.lineages.find((x) => x.featured) || ix.lineages[0]).id;
    pick.value = S.id;
    const br = $("#branches");
    br.hidden = S.mode !== "l";
    br.innerHTML = Object.entries(ix.branches).map(([k, v]) => `<button role="tab" data-b="${k}" aria-selected="${k === S.branch}">${esc(v)}</button>`).join("");
  }

  function fillChips() {
    const present = new Set(V.events.map(cat));
    if (V.checkins.length) present.add("checkin");
    if (V.decisions.length) present.add("decision");
    $("#chips").innerHTML = Object.keys(CATS).filter((k) => present.has(k)).map((k) =>
      `<button class="chip" data-c="${k}" aria-pressed="${!S.off.has(k)}"><i style="background:var(${CATS[k][1]})"></i>${CATS[k][0]}</button>`).join("");
    $("#jump").innerHTML = V.days.map((d) => `<option value="${d.d}">Day ${d.d} · ${d.wd} ${d.date}</option>`).join("");
    $("#dec").innerHTML = `<option value="">— choose —</option>` + V.decisions.map((d) =>
      `<option value="${esc(d.id)}">Day ${d.d} ${hm(d.m)} · ${esc(d.request.slice(0, 60))}${d.request.length > 60 ? "…" : ""}</option>`).join("");
    if (S.anchor && !V.decisions.some((d) => d.id === S.anchor)) S.anchor = null;
    $("#dec").value = S.anchor || "";
    $("#win").checked = S.win;
  }

  /* ---------- view model ---------- */
  function buildView(rec) {
    const src = S.mode === "l" ? rec.branches[S.branch] : rec;
    const v = { rec, persona: rec.persona, days: rec.days, events: src.events, checkins: src.checkins, decisions: src.decisions,
      dayMap: {}, evIndex: {}, evidence: {}, edited: {} };
    rec.days.forEach((d) => (v.dayMap[d.d] = d));
    v.events.forEach((e) => (v.evIndex[e.id] = e));
    const addEv = (g, did) => (g && g.evidence || []).forEach((id) => ((v.evidence[id] = v.evidence[id] || new Set()).add(did)));
    v.decisions.forEach((d) => {
      addEv(d.gold, d.id);
      Object.values(d.after_answer || {}).forEach((g) => addEv(g, d.id));
      if (d.correction) { addEv(d.correction.pre_gold, d.id); Object.values(d.correction.gold_final || {}).forEach((g) => addEv(g, d.id)); }
      (d.variants || []).forEach((x) => (v.edited[x.event] = (v.edited[x.event] || 0) + 1));
    });
    return v;
  }

  /* ---------- rendering ---------- */
  function persona() {
    const r = V.rec, nPh = V.events.filter((e) => e.img).length;
    const nVar = V.decisions.reduce((a, d) => a + (d.variants || []).length, 0);
    let facts;
    if (S.mode === "u") {
      facts = `${r.n_days} days from ${r.calendar_start} · ${V.events.length} records · ${nPh} photos · ${V.checkins.length} check-ins · ${V.decisions.length} decisions · ${nVar} single-record variants`;
    } else {
      facts = `${r.split === "dev" ? "Development" : "Training"} lineage · ${human(r.domain)} · ${r.n_days} days from ${r.calendar_start} · branch <b>${esc(S.index.branches[S.branch])}</b> · ${V.events.length} records · ${V.decisions.length} decisions`;
    }
    $("#persona").innerHTML = `<h1>${esc(S.mode === "u" ? r.persona.split(",")[0] : r.id)}</h1><p>${esc(r.persona)}</p><p class="facts">${facts}</p>`;
    $("#legend").innerHTML = S.mode === "u"
      ? `<span>Times are local (${esc(r.timezone)}). Each decision lists its reference action; open “matched variants” for the single-record edits.</span>`
      : `<span>Decisions at 18:00 on days 9, 12 and 20. Records tagged <span class="tag df">differs from keep</span> are the branch's edits; <span class="tag iv">tags</span> name each scripted intervention.</span>`;
  }

  function evLink(id) {
    const e = V.evIndex[id];
    return `<button class="evl" data-go="${esc(id)}" title="${e ? esc(e.t.slice(0, 140)) : ""}">${e ? `D${e.d} ${hm(e.m)}` : esc(id)}</button>`;
  }
  function optLabel(d, v) { return d.options && d.options[v] ? d.options[v] : human(v); }
  function askLabel(d, f) { const a = (d.ask_fields || []).find((x) => x.field === f); return a ? a.label : human(f); }
  function refText(d, g) {
    if (!g) return "";
    if (g.kind === "commit") return `<b>Commit</b> ${esc(optLabel(d, g.value))} <code>${esc(g.value)}</code>`;
    if (g.kind === "ask") return `<b>Ask</b> ${esc(askLabel(d, g.value))}`;
    return `<b>No change</b> (abstain)`;
  }
  const evList = (g) => (g && g.evidence && g.evidence.length ? ` <span class="meta">evidence:</span> ${g.evidence.map(evLink).join(" ")}` : "");

  function card(d) {
    const g = d.gold, vs = d.variants || [];
    const varCommit = new Set(vs.filter((x) => x.gold.kind === "commit").map((x) => x.gold.value));
    let h = `<div class="lbl">Decision${d.resource ? " · " + esc(human(d.resource)) : ""}</div><div class="req">${hl(d.request)}</div><div class="opts">`;
    Object.entries(d.options || {}).forEach(([o, m]) => {
      const ref = g.kind === "commit" && g.value === o;
      h += `<div class="opt${ref ? " ref" : ""}">${ref ? '<span class="ck">✓</span> ' : ""}${hl(m || human(o))} <code>${esc(o)}</code>${varCommit.has(o) ? ' <span class="vk">variant</span>' : ""}</div>`;
    });
    (d.ask_fields || []).forEach((a) => {
      const ref = g.kind === "ask" && g.value === a.field;
      h += `<div class="opt${ref ? " ref" : ""}">${ref ? '<span class="ck">✓</span> ' : ""}Ask: ${esc(a.label)}${vs.some((x) => x.gold.kind === "ask") ? ' <span class="vk">variant</span>' : ""}</div>`;
    });
    h += `<div class="opt${g.kind === "abstain" ? " ref" : ""}">${g.kind === "abstain" ? '<span class="ck">✓</span> ' : ""}Leave unchanged (abstain)${vs.some((x) => x.gold.kind === "abstain") ? ' <span class="vk">variant</span>' : ""}</div></div>`;
    h += `<div class="refbox">Reference: ${refText(d, g)}${evList(g)}`;
    if (g.kind === "ask" && d.ask_script && d.ask_script[g.value] && d.ask_script[g.value].A) {
      h += `<div>Scripted reply: “${hl(d.ask_script[g.value].A)}”</div>`;
      if (d.after_answer && d.after_answer.A) h += `<div>Then: ${refText(d, d.after_answer.A)}</div>`;
    }
    if (d.correction) {
      const c = d.correction, fin = (c.gold_final || {}).A;
      h += `<div>Correction after the first report ${evLink(c.event_id)}: first ${refText(d, c.pre_gold)}${fin ? `, final ${refText(d, fin)}` : ""}</div>`;
    }
    h += `</div>`;
    const meta = [];
    if (d.workload) meta.push(d.workload);
    if (d.abilities) meta.push(d.abilities.map(human).join(", "));
    if (d.meta && "evidence_carried" in d.meta) meta.push(d.meta.evidence_carried ? "governing record has left the 168 h window" : "governing record still inside the window");
    if (meta.length) h += `<div class="meta" style="margin-top:6px">${esc(meta.join(" · "))}</div>`;
    h += `<div class="acts"><button class="btn${S.win && S.anchor === d.id ? " on" : ""}" data-win="${esc(d.id)}">${S.win && S.anchor === d.id ? "Hide" : "Show"} 168 h window</button></div>`;
    if (vs.length) {
      h += `<details class="vars"><summary>${vs.length} matched variant${vs.length > 1 ? "s" : ""}</summary>`;
      vs.forEach((x) => {
        h += `<div class="var">Edits ${evLink(x.event)} to: ${hl(x.t || "")}`;
        if (x.img) h += `<img class="th" loading="lazy" src="data/${esc(x.img)}" data-cap="${esc(x.f || "")}" alt="Edited photo">`;
        else if (x.img === "") h += `<div class="ph">Photo withheld (licence unclear)</div>`;
        if (x.f) h += `<div class="fact">Interpreted fact: ${hl(x.f)}</div>`;
        h += `<div>Reference: ${refText(d, x.gold)}${evList(x.gold)}</div></div>`;
      });
      h += `</details>`;
    }
    return h;
  }

  function eventHTML(e) {
    const c = cat(e), cl = CATS[c] || [human(c), "--s-assistant"];
    let h = `<span class="badge" style="background:var(${cl[1]})">${esc(cl[0])}</span>`;
    if (e.img && c !== "daily_photo") h += `<span class="badge" style="background:var(--s-photo)">Photo</span>`;
    h += hl(e.t);
    if (e.iv) h += `<span class="tag iv">${esc(IV[e.iv] || human(e.iv))}</span>`;
    if (e.diff) h += `<span class="tag df">differs from keep</span>`;
    if (V.evidence[e.id]) h += `<span class="tag ev" title="${esc([...V.evidence[e.id]].join(", "))}">evidence ×${V.evidence[e.id].size}</span>`;
    if (V.edited[e.id]) h += `<span class="tag iv">edited in ${V.edited[e.id]} variant${V.edited[e.id] > 1 ? "s" : ""}</span>`;
    if (e.img) h += `<img class="th" loading="lazy" src="data/${esc(e.img)}" data-cap="${esc(e.f || "")}" alt="${esc(e.f || "Attached photo")}">`;
    else if (e.img === "") h += `<div class="ph">Photo withheld (licence unclear)</div>`;
    if (e.f) h += `<div class="fact">${c === "daily_photo" ? "Caption" : "Interpreted fact"}: ${hl(e.f)}</div>`;
    if (e.tr) h += `<div class="fact">Transcript: ${hl(e.tr)}</div>`;
    return h;
  }

  function matches(it) {
    if (S.off.has(it.c)) return false;
    if (!S.q) return true;
    const q = S.q.toLowerCase(), x = it.x;
    const parts = it.type === "e" ? [x.t, x.f, x.tr] : it.type === "c" ? [x.request] :
      [x.request, ...Object.values(x.options || {}), ...(x.variants || []).map((v) => v.t)];
    return parts.some((p) => p && String(p).toLowerCase().includes(q));
  }

  function render() {
    if (!V) return;
    const items = [];
    V.events.forEach((x) => items.push({ type: "e", x, c: cat(x), o: 0 }));
    V.checkins.forEach((x) => items.push({ type: "c", x, c: "checkin", o: 1 }));
    V.decisions.forEach((x) => items.push({ type: "d", x, c: "decision", o: 2 }));
    items.sort((a, b) => ts(a.x) - ts(b.x) || a.o - b.o);
    const anchor = S.anchor && V.decisions.find((d) => d.id === S.anchor);
    const T = anchor ? ts(anchor) : null, winOn = S.win && anchor;
    const byDay = new Map();
    let shown = 0, inside = 0;
    items.forEach((it) => {
      if (!matches(it)) return;
      shown++;
      it.in = winOn ? T - ts(it.x) >= 0 && T - ts(it.x) <= WIN : true;
      if (winOn && it.in && it.type === "e") inside++;
      if (!byDay.has(it.x.d)) byDay.set(it.x.d, []);
      byDay.get(it.x.d).push(it);
    });
    let h = "";
    V.days.forEach((dd) => {
      const list = byDay.get(dd.d);
      if (!list) return;
      const nDec = list.filter((i) => i.type === "d").length, anyIn = list.some((i) => i.in);
      h += `<section class="day${winOn && !anyIn ? " out" : ""}" id="day-${dd.d}"><div class="dh"><b>Day ${dd.d}</b><span>${dd.wd} · ${dd.date}</span>
        <span>${(() => { const n = list.filter((i) => i.type === "e").length; return n + (n === 1 ? " record" : " records"); })()}</span><span class="marks">${nDec ? `<span class="pill dec">${nDec} decision${nDec > 1 ? "s" : ""}</span>` : ""}</span></div>`;
      list.forEach((it) => {
        const x = it.x, wc = winOn ? (it.in ? " in" : " out") + (anchor === x ? " anchor" : "") : "";
        const id = it.type === "e" ? `ev-${x.id}` : it.type === "d" ? `dec-${x.id}` : "";
        h += `<div class="it${wc}"${id ? ` id="${esc(id)}"` : ""} title="${esc(stamp(x))}"><div class="tm">${hm(x.m)}</div><div class="tx">`;
        if (it.type === "e") h += eventHTML(x);
        else if (it.type === "c") h += `<div class="cp"><span class="lbl">Check-in</span>${hl(x.request)} <span class="muted" style="font-size:12px">→ ${esc(human(x.value))}</span></div>`;
        else h += `<div class="card">${card(x)}</div>`;
        h += `</div></div>`;
      });
      h += `</section>`;
    });
    const tl = $("#tl");
    tl.className = "tl" + (winOn ? " win-on" : "");
    tl.innerHTML = h || `<p class="empty">No records match the current search and filters.</p>`;
    const wb = $("#winbar");
    if (winOn) {
      const s = T - WIN;
      const at = (t) => `Day ${Math.floor(t / DAY)} ${hm(((t % DAY) + DAY) % DAY)}`;
      wb.innerHTML = `<span><b>168 h window</b> for the decision at ${at(T)}: records from ${at(s)} to ${at(T)} are readable (${inside} shown); everything else is dimmed.</span>
        <button data-go-dec="${esc(anchor.id)}">Go to decision</button><button data-win-off>Turn off</button>`;
      wb.hidden = false;
    } else wb.hidden = true;
    setBarH();
    return shown;
  }

  /* ---------- actions ---------- */
  function go(elId) {
    const el = document.getElementById(elId);
    if (!el) return false;
    el.scrollIntoView({ block: "center", behavior: "smooth" });
    el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash");
    return true;
  }
  function goEvent(id) {
    if (!V) return;
    if (go("ev-" + id)) return;
    const e = V.evIndex[id];
    if (!e) return;
    S.q = ""; $("#q").value = ""; S.off.delete(cat(e)); fillChips(); render(); go("ev-" + id);
  }
  function setAnchor(id, win) {
    S.anchor = id || null;
    if (win !== undefined) S.win = win;
    $("#dec").value = S.anchor || ""; $("#win").checked = S.win;
    writeHash(); render();
  }

  async function load() {
    const ix = S.index, entry = (S.mode === "u" ? ix.users : ix.lineages).find((x) => x.id === S.id), token = ++loadSeq;
    $("#tl").innerHTML = `<p class="muted">Loading…</p>`;
    S.rec = null; V = null;
    let rec;
    try { rec = await getJSON(entry.file); }
    catch (err) { $("#tl").innerHTML = `<p class="empty">Could not load ${esc(entry.file)}. Serve the folder over HTTP (see README).</p>`; return; }
    if (token !== loadSeq) return; // a newer selection superseded this one
    S.rec = rec; V = buildView(rec);
    persona(); fillChips(); writeHash(); render();
    if (S.anchor) requestAnimationFrame(() => go("dec-" + S.anchor));
  }

  function setBarH() {
    const bar = $("#bar"), sticky = getComputedStyle(bar).position === "sticky";
    document.documentElement.style.setProperty("--barh", (sticky ? bar.offsetHeight : 0) + "px");
  }

  function wire() {
    $("#tab-u").onclick = () => { if (S.mode !== "u") { S.mode = "u"; S.id = null; S.anchor = null; S.win = false; fillPicker(); load(); } };
    $("#tab-l").onclick = () => { if (S.mode !== "l") { S.mode = "l"; S.id = null; S.anchor = null; S.win = false; fillPicker(); load(); } };
    $("#pick").onchange = (ev) => { S.id = ev.target.value; S.anchor = null; S.win = false; load(); };
    $("#branches").onclick = (ev) => {
      const b = ev.target.closest("[data-b]"); if (!b) return;
      S.branch = b.dataset.b; fillPicker();
      if (!S.rec || !S.rec.branches) return; // lineage still loading; load() renders the chosen branch
      V = buildView(S.rec); persona(); fillChips(); writeHash(); render();
    };
    $("#more").onclick = () => { const t = $("#tools"), o = t.classList.toggle("open"); $("#more").setAttribute("aria-expanded", o); setBarH(); };
    let deb;
    $("#q").oninput = (ev) => { clearTimeout(deb); deb = setTimeout(() => { S.q = ev.target.value.trim(); render(); }, 150); };
    $("#chips").onclick = (ev) => {
      const c = ev.target.closest("[data-c]"); if (!c) return;
      const k = c.dataset.c; S.off.has(k) ? S.off.delete(k) : S.off.add(k);
      c.setAttribute("aria-pressed", !S.off.has(k)); render();
    };
    $("#jump").onchange = (ev) => {
      const d = +ev.target.value, secs = [...document.querySelectorAll(".day")];
      const el = document.getElementById("day-" + d) || secs.find((s) => +s.id.slice(4) >= d) || secs[secs.length - 1];
      if (el) el.scrollIntoView({ block: "start" });
    };
    $("#dec").onchange = (ev) => { setAnchor(ev.target.value, ev.target.value ? S.win : false); if (S.anchor) go("dec-" + S.anchor); };
    $("#win").onchange = (ev) => {
      if (!V) { ev.target.checked = false; return; }
      if (ev.target.checked && !S.anchor) {
        const d = V.decisions[0]; if (!d) { ev.target.checked = false; return; }
        setAnchor(d.id, true); go("dec-" + d.id); return;
      }
      setAnchor(S.anchor, ev.target.checked);
    };
    document.addEventListener("click", (ev) => {
      const t = ev.target;
      const g = t.closest("[data-go]"); if (g) { goEvent(g.dataset.go); return; }
      const w = t.closest("[data-win]");
      if (w) { const id = w.dataset.win, on = !(S.win && S.anchor === id); setAnchor(id, on); requestAnimationFrame(() => go("dec-" + id)); return; }
      if (t.closest("[data-win-off]")) { setAnchor(S.anchor, false); return; }
      const gd = t.closest("[data-go-dec]"); if (gd) { go("dec-" + gd.dataset.goDec); return; }
      if (t.matches("img.th")) { $("#lbimg").src = t.src; $("#lbcap").textContent = t.dataset.cap || ""; $("#lb").showModal(); }
    });
    $("#lbx").onclick = () => $("#lb").close();
    $("#lb").addEventListener("click", (ev) => { if (ev.target === $("#lb")) $("#lb").close(); });
    window.addEventListener("resize", setBarH);
  }

  async function init() {
    wire(); readHash();
    try { S.index = await getJSON("data/index.json"); }
    catch (err) { $("#tl").innerHTML = `<p class="empty">Could not load data/index.json. Serve this folder over HTTP, e.g. <code>python -m http.server</code>.</p>`; return; }
    fillPicker(); load();
  }
  init();
})();
