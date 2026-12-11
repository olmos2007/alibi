// CONTRANEXIS live case explorer: the bundled case graph rebuilt in Relate WebAssembly, in this tab.
// Findings were produced by the native rules and stored in the case; this page reads them, their cited
// source lines, and connects entities with the same Steiner connector as `python -m alibi evidence-tree`.
// Relate is imported dynamically so a missing generated file gives a message instead of a blank page.
let RelateDb;

const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const SEV = {critical:["#e5484d",0], high:["#f2a600",1], medium:["#3e9bdc",2], low:["#7c8a9c",3]};
const STYLE = {Person:["#338ced","dot"], Organization:["#e76624","box"], Account:["#00a888","diamond"], Device:["#d28e05","triangle"],
               Location:["#e24d8b","square"], File:["#0aac23","star"], Contract:["#9887ef","hexagon"]};
const MAX_TERMINALS = 16;
let db, parity, edges, docs = new Map(), entities = [], byId = new Map(), selected = new Set();

const setStatus = html => { $("#status").innerHTML = html; };
const nextFrame = () => new Promise(r => setTimeout(r, 0));
const mb = n => (n / 1048576).toFixed(1);

async function download(url, onProgress) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url} is missing (HTTP ${res.status})`);
  // A compressed response gives its compressed length, while the reader counts unpacked bytes.
  const encoding = (res.headers.get("content-encoding") || "identity").toLowerCase();
  const total = encoding === "identity" ? Number(res.headers.get("content-length")) || 0 : 0;
  if (!res.body || !res.body.getReader) return new Uint8Array(await res.arrayBuffer());
  const reader = res.body.getReader(), parts = [];
  let got = 0, last = 0;
  for (;;) {
    const {done, value} = await reader.read();
    if (done) break;
    parts.push(value); got += value.length;
    if (got - last > 262144) { last = got; onProgress(got, total >= got ? total : 0); }
  }
  const out = new Uint8Array(got);
  let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
}

function q(query, params = {}) {
  const r = JSON.parse(db.execute(query, JSON.stringify(params)));
  if (r.error) throw new Error(typeof r.error === "string" ? r.error : JSON.stringify(r.error));
  return r.rows;
}

// ---- Steiner connector: a line-for-line port of alibi/evidence_tree.py:connecting_edges ----
const cmp = (a, b) => a < b ? -1 : a > b ? 1 : 0;
function cmpEdge(x, y) {
  return cmp(x.source, y.source) || cmp(x.target, y.target) || cmp(x.relation, y.relation)
      || cmp(x.document, y.document) || (x.line - y.line) || cmp(x.quote, y.quote);
}
export function connectingEdges(terminals, all) {
  const remaining = new Set(terminals);
  if (remaining.size < 2 || remaining.size > MAX_TERMINALS) throw new Error(`Choose 2 to ${MAX_TERMINALS} distinct entity IDs`);
  const adj = new Map();
  const add = (k, v) => { if (!adj.has(k)) adj.set(k, []); adj.get(k).push(v); };
  for (const e of [...all].sort(cmpEdge)) { add(e.source, [e.target, e]); add(e.target, [e.source, e]); }
  const missing = [...remaining].filter(t => !adj.has(t)).sort(cmp);
  if (missing.length) throw new Error("No supported evidence edges for: " + missing.join(", "));
  const nb = n => adj.get(n) || [];
  if (remaining.size === 3) {
    const bfs = start => {
      const queue = [start], parent = new Map(), dist = new Map([[start, 0]]);
      while (queue.length) {
        const node = queue.shift();
        for (const [n, e] of nb(node)) if (!dist.has(n)) { parent.set(n, [node, e]); dist.set(n, dist.get(node) + 1); queue.push(n); }
      }
      return {parent, dist};
    };
    const paths = [...remaining].sort(cmp).map(bfs);
    const shared = [...paths[0].dist.keys()].filter(v => paths.every(p => p.dist.has(v)));
    if (!shared.length) throw new Error("No connected evidence tree for these entities");
    let junction = null, best = Infinity;
    for (const v of shared) {
      const s = paths.reduce((a, p) => a + p.dist.get(v), 0);
      if (s < best || (s === best && cmp(v, junction) < 0)) { best = s; junction = v; }
    }
    const out = [];
    for (const {parent} of paths) { let node = junction; while (parent.has(node)) { const [p, e] = parent.get(node); out.push(e); node = p; } }
    return out;
  }
  const first = [...remaining].sort(cmp)[0];
  const tree = new Set([first]); remaining.delete(first);
  const out = [];
  while (remaining.size) {
    const queue = [...tree].sort(cmp), seen = new Set(tree), parent = new Map();
    let found = null;
    while (queue.length) {
      const node = queue.shift();
      if (remaining.has(node)) { found = node; break; }
      for (const [n, e] of nb(node)) if (!seen.has(n)) { seen.add(n); parent.set(n, [node, e]); queue.push(n); }
    }
    if (found === null) throw new Error("No connected evidence tree for these entities");
    remaining.delete(found);
    let node = found;
    while (!tree.has(node)) { tree.add(node); const [p, e] = parent.get(node); out.push(e); node = p; }
  }
  return out;
}

const norm = s => String(s ?? "").replace(/\s+/g, " ").trim().toLowerCase();
function quoteOnLine(e) {
  const lines = docs.get(e.document) || [];
  return Number.isInteger(e.line) && e.line >= 1 && e.line <= lines.length && norm(e.quote) && norm(lines[e.line - 1]).includes(norm(e.quote));
}

function describe(ids) {
  const rows = q("MATCH (n) WHERE n.id IN $ids RETURN n.id AS id, labels(n)[0] AS label, coalesce(n.name, n.id) AS name, " +
                 "[(o)-[:HOLDS]->(n) | o.name] AS holders", {ids: [...ids].sort(cmp)});
  const out = new Map();
  for (const r of rows) {
    const holders = [...new Set((r.holders || []).filter(Boolean))].sort(cmp);
    out.set(r.id, {label: r.label, name: r.label === "Account" && holders.length ? `${holders.join(", ")} account ${r.name}` : r.name});
  }
  return out;
}

// Levels for drawing: each node's distance from one root, so every node has exactly one parent and
// no edges cross. Short trees start from an end of their longest path and read left to right like a
// sentence; longer ones start from their centre to stay compact. Arrows keep their recorded direction.
function treeLevels(result) {
  const adj = new Map();
  for (const e of result) for (const [a, b] of [[e.source, e.target], [e.target, e.source]]) {
    if (!adj.has(a)) adj.set(a, []);
    adj.get(a).push(b);
  }
  const ids = [...adj.keys()].sort();
  const bfs = start => {
    const dist = new Map([[start, 0]]), queue = [start];
    for (let i = 0; i < queue.length; i++)
      for (const n of adj.get(queue[i])) if (!dist.has(n)) { dist.set(n, dist.get(queue[i]) + 1); queue.push(n); }
    return dist;
  };
  const ecc = new Map(ids.map(id => [id, Math.max(...bfs(id).values())]));
  const diameter = Math.max(...ecc.values()), radius = Math.min(...ecc.values());
  const candidates = ids.filter(id => ecc.get(id) === (diameter <= 4 ? diameter : radius));
  let root = candidates[0], most = -1;
  for (const id of candidates) {  // prefer the root from which most arrows point left to right
    const d = bfs(id), forward = result.filter(e => d.get(e.source) < d.get(e.target)).length;
    if (forward > most) { most = forward; root = id; }
  }
  return bfs(root);
}

function drawTree(container, result, names, chosen) {
  if (container._net) { container._net.destroy(); container._net = null; }
  container.innerHTML = "";
  if (typeof vis === "undefined") {
    container.innerHTML = `<p class="note" style="padding:12px">The drawing library (vis-network.min.js) is missing; the relationships are listed below.</p>`;
    container.style.height = "auto";
    return;
  }
  const levels = treeLevels(result);
  const nodes = new vis.DataSet([...names].map(([id, info]) => {
    const [color, shape] = STYLE[info.label] || ["#9c9c9c", "dot"], pick = chosen.has(id);
    return {id, label: info.name.length > 34 ? info.name.slice(0, 33) + "…" : info.name, shape, size: pick ? 18 : 12,
            title: `${info.label} · ${info.name}${pick ? " (selected)" : " (connects)"}`, borderWidth: pick ? 4 : 1,
            color: {background: color, border: pick ? "#fbb315" : color, highlight: {background: color, border: "#ffffff"}},
            font: {color: "#e9eef5", size: 13}, level: levels.get(id) ?? 0};
  }));
  const links = new vis.DataSet(result.map((e, i) => ({id: i, from: e.source, to: e.target, label: e.relation, arrows: "to",
    title: `${e.document} · line ${e.line}: ${e.quote}`, color: "#b89cff", width: 2, font: {color: "#e8dcff", size: 11, strokeWidth: 0, background: "#121a27"}})));
  const net = new vis.Network(container, {nodes, edges: links}, {
    layout: {hierarchical: {direction: "LR", levelSeparation: 270, nodeSpacing: 100, treeSpacing: 140}},
    physics: false, edges: {smooth: {type: "cubicBezier", forceDirection: "horizontal", roundness: 0.4}},
    interaction: {hover: true}});
  net.once("afterDrawing", () => net.fit());
  container._net = net;
}

function renderTree(target, ids, intro = "") {
  const chosen = new Set(ids);
  let result;
  try { result = connectingEdges([...chosen], edges); }
  catch (err) { target.innerHTML = `<p class="note">${esc(err.message)}. A missing connection is not proof that none exists; the documents may not record it.</p>`; return; }
  const names = describe(new Set([...result.flatMap(e => [e.source, e.target]), ...chosen]));
  const extra = names.size - chosen.size, method = chosen.size <= 3 ? "exact Steiner tree" : "nearest-terminal Steiner heuristic";
  const checked = result.filter(quoteOnLine).length;
  target.innerHTML = `${intro}<p><b>${result.length}</b> source-cited relationship(s) connect the ${chosen.size} selected entities` +
    (extra ? ` through ${extra} other entit${extra === 1 ? "y" : "ies"}` : "") + ` · ${method} · ` +
    `<span class="${checked === result.length ? "ok" : "bad"}">${checked}/${result.length} quotes found on their cited line</span></p>` +
    `<div class="graph"></div>` + result.map(e => `<div class="edge"><b>${esc(names.get(e.source)?.name)}</b> —${esc(e.relation)}→ ` +
    `<b>${esc(names.get(e.target)?.name)}</b><div class="src">${esc(e.document)} · line ${e.line}</div>` +
    `<div class="quote">${esc(e.quote)}</div></div>`).join("");
  drawTree(target.querySelector(".graph"), result, names, chosen);
}

function showFinding(f, scroll = true) {
  document.querySelectorAll("#findings li").forEach(li => li.setAttribute("aria-selected", li.dataset.id === f.id));
  const evidence = q("MATCH (:Finding {id:$f})-[:EVIDENCE]->(e:Event) OPTIONAL MATCH (e)-[s:SOURCED_FROM]->(d:Document) " +
                     "WITH e, collect({doc:d.id, line:s.line, quote:s.quote}) AS sources " +
                     "RETURN e.kind AS kind, e.at AS at, e.summary AS summary, e.basis AS basis, sources ORDER BY at", {f: f.id});
  const parties = q("MATCH (:Finding {id:$f})-[:IMPLICATES]->(x) RETURN x.id AS id", {f: f.id}).map(r => r.id).filter(id => byId.has(id));
  const d = $("#detail");
  d.innerHTML = `<span class="pill" style="background:${SEV[f.severity]?.[0] || "#888"}">${esc(f.severity)}</span>` +
    `<span class="rule">${esc(f.rule)} · ${esc(f.rule_name)}</span><h2 style="margin-top:8px">${esc(f.title)}</h2>` +
    `<p class="note">Rule question: ${esc(f.question)}</p><p>${esc(f.explanation)}</p>` +
    `<h3>How the parties are connected</h3><div id="ftree"></div>` +
    `<h3>Evidence: ${evidence.length} event(s), each with its source line</h3>` +
    evidence.map(e => `<div class="ev"><b>${esc((e.kind || "").replaceAll("_", " ").toLowerCase())}</b> · ${esc(e.at)} ` +
      `<span class="src">${e.basis === "record" ? "recorded event" : "statement, not established fact"}</span>` +
      `<div class="src">${esc(e.summary)}</div>` + (e.sources || []).filter(s => s.doc).map(s =>
      `<div class="src">Source: ${esc(s.doc)} · line ${s.line}</div><div class="quote">${esc(s.quote)}</div>`).join("") + `</div>`).join("") +
    `<p class="note">An investigative lead, not proof of wrongdoing or source authenticity.</p>`;
  if (parties.length >= 2) renderTree($("#ftree"), parties);
  else $("#ftree").innerHTML = `<p class="note">This finding names ${parties.length ? "one entity" : "no entity"} with source-cited relationships; ` +
    `its evidence is the events below.</p>`;
  if (scroll && innerWidth < 900) d.scrollIntoView({behavior: "smooth"});
}

function renderChips() {
  $("#chips").innerHTML = entities.map(e => `<button data-id="${esc(e.id)}" aria-pressed="${selected.has(e.id)}" title="${esc(e.id)}">` +
    `${esc(e.name)} <span class="src">${esc(e.label)}</span></button>`).join("");
  $("#chips").querySelectorAll("button").forEach(b => b.onclick = () => {
    const id = b.dataset.id;
    if (selected.has(id)) selected.delete(id); else if (selected.size < MAX_TERMINALS) selected.add(id);
    renderChips();
  });
  if (selected.size >= 2) renderTree($("#tree"), [...selected]);
  else $("#tree").innerHTML = `<p class="note">Choose at least two entities.</p>`;
}

const EXAMPLES = {
  "Money flow between accounts": "MATCH (a:Account)-[p:PAID]->(b:Account)\nRETURN coalesce([(o)-[:HOLDS]->(a) | o.name][0], a.id) AS sender,\n       coalesce([(o)-[:HOLDS]->(b) | o.name][0], b.id) AS recipient,\n       p.amount AS amount, p.currency AS currency, p.at AS at ORDER BY at",
  "Who is connected to Rustam Aliev": "MATCH (p:Person {id:'person:rustam_aliev'})-[r]-(x)\nWHERE type(r) IN ['RELATED_TO','EMPLOYED_BY','DIRECTOR_OF','OWNS','HOLDS','ISSUED_TO']\nRETURN type(r) AS relation, coalesce(x.name, x.id) AS other, r.doc AS document, r.line AS line, r.quote AS quote",
  "Statements by Rustam Aliev": "MATCH (e:Event)-[:CLAIMED_BY]->(:Person {id:'person:rustam_aliev'})\nMATCH (e)-[s:SOURCED_FROM]->(d)\nRETURN e.kind AS kind, e.at AS at, s.quote AS quote, d.id AS doc ORDER BY at",
  "Evidence events per finding": "MATCH (f:Finding)-[:EVIDENCE]->(e:Event)\nRETURN f.rule AS rule, f.severity AS severity, f.title AS title, count(e) AS events\nORDER BY events DESC",
};

function runQuery() {
  const t = performance.now();
  try {
    const rows = q($("#cypher").value);
    const cols = [...new Set(rows.flatMap(r => Object.keys(r)))];
    $("#qresult").innerHTML = `<div class="tablewrap"><table><tr>${cols.map(c => `<th>${esc(c)}</th>`).join("")}</tr>` + rows.slice(0, 200).map(r =>
      `<tr>${cols.map(c => `<td>${esc(typeof r[c] === "object" ? JSON.stringify(r[c]) : r[c])}</td>`).join("")}</tr>`).join("") + "</table></div>";
    $("#qstatus").textContent = ` ${rows.length} row(s) in ${(performance.now() - t).toFixed(1)} ms` + (rows.length > 200 ? " (first 200 shown)" : "");
  } catch (err) { $("#qresult").innerHTML = ""; $("#qstatus").textContent = " Error: " + err.message; }
}

export function parityCheck() {
  const pick = e => [e.source, e.target, e.relation, e.document, e.line, e.quote];
  let agree = 0, mismatches = [];
  for (const c of parity.cases) {
    let got;
    try { got = connectingEdges(c.terminals, edges).map(pick); } catch (err) { got = {error: err.message}; }
    const want = Array.isArray(c.expected) ? c.expected.map(pick) : {error: c.expected.error};
    if (JSON.stringify(got) === JSON.stringify(want)) agree++; else mismatches.push(c.terminals);
  }
  return {selections: parity.cases.length, agree, mismatches: mismatches.slice(0, 5), passed: agree === parity.cases.length};
}

try {
  window.contranexisStarted = true;
  if (location.protocol === "file:") throw new Error("Browsers block WebAssembly modules on pages opened from a file (file://).");
  setStatus("Loading Relate WebAssembly…");
  let relate;
  try { relate = await import("./relate/relate.js"); }
  catch { throw new Error("relate/relate.js is missing: the demo's generated files were not built."); }
  const casePromise = Promise.all(["./full-fixture.json", "./explorer-expected.json"].map(async u => {
    const r = await fetch(u); if (!r.ok) throw new Error(`${u} is missing: the demo's generated files were not built.`); return r.json(); }));
  casePromise.catch(() => {});
  const wasm = await download("./relate/relate_bg.wasm",
    (got, total) => setStatus(`Downloading Relate WebAssembly… ${mb(got)}${total ? ` of ${mb(total)}` : ""} MB`));
  setStatus("Starting Relate WebAssembly…");
  await nextFrame();
  await relate.default({module_or_path: wasm});
  RelateDb = relate.RelateDb;
  const [fixture, expected] = await casePromise;
  if (fixture.format !== "contranexis-wasm-graph/1" || expected.format !== "contranexis-steiner-parity/1") throw new Error("Unsupported fixture");
  parity = expected;
  setStatus("Rebuilding the case graph in Relate WebAssembly…");
  await nextFrame();
  db = new RelateDb();
  const t0 = performance.now();
  for (const s of fixture.setup) q(s.query, s.params);
  const buildMs = performance.now() - t0;
  const counts = Object.fromEntries(q("MATCH (n) RETURN labels(n)[0] AS l, count(*) AS c").map(r => [r.l, r.c]));
  const rels = q("MATCH ()-[r]->() RETURN count(r) AS c")[0].c;
  for (const d of q("MATCH (d:Document) RETURN d.id AS id, d.text AS text")) docs.set(d.id, (d.text || "").split(/\r?\n/));
  edges = q(expected.eligible_query, {relations: expected.relations, limit: expected.limit});
  const ids = new Set(edges.flatMap(e => [e.source, e.target]));
  const names = describe(ids);
  entities = [...ids].map(id => ({id, ...names.get(id)})).sort((a, b) => cmp(a.name.toLowerCase(), b.name.toLowerCase()) || cmp(a.id, b.id));
  entities.forEach(e => byId.set(e.id, e));
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  $("#status").innerHTML = `<b>Ready.</b> Rebuilt ${total} nodes and ${rels} relationships in Relate WebAssembly in ${buildMs.toFixed(0)} ms.`;
  $("#stats").innerHTML = [["Documents", counts.Document], ["Events", counts.Event], ["People", counts.Person],
    ["Companies", counts.Organization], ["Accounts", counts.Account], ["Findings", counts.Finding]]
    .map(([k, v]) => `<div><b>${v ?? 0}</b>${k}</div>`).join("");
  const findings = q("MATCH (f:Finding) RETURN f.id AS id, f.rule AS rule, f.rule_name AS rule_name, f.severity AS severity, " +
                     "f.title AS title, f.explanation AS explanation, f.question AS question")
    .sort((a, b) => (SEV[a.severity]?.[1] ?? 9) - (SEV[b.severity]?.[1] ?? 9) || cmp(a.rule, b.rule) || cmp(a.title, b.title));
  $("#findings").innerHTML = findings.map(f => `<li data-id="${esc(f.id)}" tabindex="0" aria-selected="false">` +
    `<span class="pill" style="background:${SEV[f.severity]?.[0]}">${esc(f.severity)}</span><span class="rule">${esc(f.rule)}</span>${esc(f.title)}</li>`).join("");
  const open = (f, scroll = true) => { try { showFinding(f, scroll); } catch (err) { $("#detail").innerHTML = `<p class="bad">Could not show this finding: ${esc(err.message)}</p>`; } };
  $("#findings").querySelectorAll("li").forEach((li, i) => {
    li.onclick = () => open(findings[i]);
    li.onkeydown = ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); open(findings[i]); } };
  });
  open(findings[0], false);
  ["person:rustam_aliev", "org:kestrel_supply", "org:ostrava_trading_fze"].filter(id => byId.has(id)).forEach(id => selected.add(id));
  renderChips();
  $("#examples").innerHTML = Object.keys(EXAMPLES).map(k => `<option>${esc(k)}</option>`).join("");
  $("#examples").onchange = () => { $("#cypher").value = EXAMPLES[$("#examples").value]; runQuery(); };
  $("#cypher").value = EXAMPLES[Object.keys(EXAMPLES)[0]];
  $("#runq").onclick = runQuery;
  runQuery();
  $("#parity").onclick = () => {
    const r = parityCheck();
    $("#pstatus").innerHTML = r.passed ? ` <span class="ok">PASS: ${r.agree}/${r.selections} selections identical to the native connector</span>`
      : ` <span class="bad">FAIL: ${r.agree}/${r.selections} identical; first mismatches ${esc(JSON.stringify(r.mismatches))}</span>`;
  };
  window.contranexis = {parityCheck, connectingEdges, ready: true};
} catch (err) {
  window.contranexis = {ready: false, error: String(err)};
  if (window.contranexisLoadFailed) window.contranexisLoadFailed(esc(err.message));
  else $("#status").textContent = "Could not start: " + err.message;
}
