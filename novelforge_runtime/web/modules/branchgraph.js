// modules/branchgraph.js — Phase 8.5 graphs.
//
// Branch Graph (sixth writing view): branches form a tree through
// parent_branch_uid -> branch_uid. Own preorder layout (each node gets
// x/y) rendered as pure SVG edges + focusable HTML <button> nodes on top
// (click -> Inspector via selectBranch, keyboard works out of the box,
// theme colors through CSS variables). No graph library: the data is a
// tree and static SVG is enough at current scale (see Plan.md 8.5).
//
// Knowledge Graph (Checks panel): Ledger + known_by character graph from
// GET /api/knowledge-graph (read-only, ACL inside the adapter). Nodes are
// characters, edges point knower -> owner. Clicking a node opens the
// existing entity quick-look (entities.show) — no new popover. Both
// graphs render user text only via textContent / SVG text nodes.

const SVGNS = "http://www.w3.org/2000/svg";

export function createBranchGraphFeature(deps) {
  const { $, api, state, captureNavigationContext, isNavigationContextCurrent } = deps;

  const t = (key, fallback, params) => {
    const text = window.NF_I18N?.t?.(key, params);
    return text && text !== key ? text : fallback;
  };

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function svgEl(tag, attrs) {
    const node = document.createElementNS(SVGNS, tag);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, String(v));
    return node;
  }

  function setStatus(msg, bad = false) {
    const holder = $("branchGraphStatus");
    if (holder) {
      holder.textContent = msg;
      holder.classList.toggle("bad", bad);
      holder.classList.toggle("good", !bad);
    }
  }

  // --- Branch Graph ------------------------------------------------------
  // Preorder layout: depth -> x, preorder index -> y. Orphans (parent not
  // in the list) and cycles render as roots so nothing silently vanishes.
  function layoutBranches(branches) {
    const byUid = new Map();
    for (const b of branches) if (b.branch_uid) byUid.set(b.branch_uid, b);
    const children = new Map();
    const roots = [];
    for (const b of branches) {
      const parent = b.parent_branch_uid;
      if (parent && parent !== b.branch_uid && byUid.has(parent)) {
        if (!children.has(parent)) children.set(parent, []);
        children.get(parent).push(b);
      } else {
        roots.push(b);
      }
    }
    const order = [];
    const seen = new Set();
    const visit = (node, depth) => {
      if (!node || seen.has(node.branch_uid)) return;
      seen.add(node.branch_uid);
      order.push({ branch: node, depth, index: order.length });
      for (const child of children.get(node.branch_uid) || []) visit(child, depth + 1);
    };
    for (const root of roots) visit(root, 0);
    for (const b of branches) if (!seen.has(b.branch_uid)) visit(b, 0);
    return order;
  }

  function renderBranchGraph(container, branches) {
    container.replaceChildren();
    if (!branches.length) {
      container.append(el("div", "empty",
        t("app.writingViews.branchgraph.empty", "No branches yet.")));
      return;
    }
    const layout = layoutBranches(branches);
    const NODE_W = 150, NODE_H = 34, GAP_X = 36, GAP_Y = 14, PAD = 8;
    const maxDepth = Math.max(...layout.map(n => n.depth));
    const width = PAD * 2 + (maxDepth + 1) * NODE_W + maxDepth * GAP_X;
    const height = PAD * 2 + layout.length * NODE_H + (layout.length - 1) * GAP_Y;
    const pos = new Map();
    for (const n of layout) {
      pos.set(n.branch.branch_uid, {
        x: PAD + n.depth * (NODE_W + GAP_X),
        y: PAD + n.index * (NODE_H + GAP_Y),
      });
    }
    const wrap = el("div", "branchgraph-scroll");
    wrap.tabIndex = 0;
    wrap.setAttribute("role", "region");
    wrap.setAttribute("aria-label",
      t("app.writingViews.branchgraph.graphLabel", "Branch graph"));
    const svg = svgEl("svg", {
      width,
      height,
      viewBox: "0 0 " + width + " " + height,
      "class": "branchgraph-svg",
      role: "img",
      "aria-hidden": "true",
      focusable: "false",
    });
    for (const n of layout) {
      const parent = n.branch.parent_branch_uid;
      if (!parent || !pos.has(parent)) continue;
      const p = pos.get(parent);
      const c = pos.get(n.branch.branch_uid);
      const x1 = p.x + NODE_W, y1 = p.y + NODE_H / 2;
      const x2 = c.x, y2 = c.y + NODE_H / 2;
      const mid = Math.max(x1 + 12, (x1 + x2) / 2);
      svg.append(svgEl("path", {
        d: "M " + x1 + " " + y1 + " C " + mid + " " + y1 + ", " + mid + " " + y2 + ", " + x2 + " " + y2,
        "class": "branchgraph-edge", fill: "none",
      }));
    }
    wrap.append(svg);
    const activeUid = state.branch || "";
    for (const n of layout) {
      const p = pos.get(n.branch.branch_uid);
      const btn = el("button", "secondary branchgraph-node");
      btn.type = "button";
      btn.dataset.branchOpen = n.branch.branch_uid;
      btn.style.setProperty("--branchgraph-x", p.x + "px");
      btn.style.setProperty("--branchgraph-y", p.y + "px");
      btn.style.setProperty("--branchgraph-w", NODE_W + "px");
      btn.style.setProperty("--branchgraph-h", NODE_H + "px");
      const isActive = n.branch.branch_uid === activeUid;
      if (isActive) btn.classList.add("branchgraph-node-active");
      btn.setAttribute("aria-current", String(isActive));
      const ver = n.branch.state_version != null ? " · v" + n.branch.state_version : "";
      btn.textContent = (n.branch.branch_uid || "") + ver;
      btn.title = n.branch.branch_uid || "";
      wrap.append(btn);
    }
    wrap.querySelectorAll("[data-branch-open]").forEach(btn => {
      btn.addEventListener("click", () => {
        const uid = btn.dataset.branchOpen;
        if (!uid || uid === state.branch) return;
        if (typeof deps.selectBranch === "function") void deps.selectBranch(uid);
      });
    });
    container.append(wrap);
  }

  async function loadBranchGraph() {
    const container = $("branchGraphCanvas");
    if (!container) return;
    const context = captureNavigationContext(state);
    try {
      const data = await api("/api/branches");
      if (!isNavigationContextCurrent(state, context)) return;
      const branches = Array.isArray(data?.branches) ? data.branches : [];
      renderBranchGraph(container, branches);
      setStatus(t("app.writingViews.branchgraph.statusLine",
        "{count} branch(es) · open a node to switch", { count: branches.length }));
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) {
        container.replaceChildren(el("div", "empty", e.message));
        setStatus(e.message, true);
      }
    }
  }

  // --- Knowledge Graph (Checks) ------------------------------------------
  function layoutKnowledge(nodes, edges) {
    const ids = nodes.map(n => n.id);
    const byId = new Map(nodes.map(n => [n.id, n]));
    const degree = new Map(ids.map(id => [id, 0]));
    for (const e of edges) {
      if (degree.has(e.from)) degree.set(e.from, degree.get(e.from) + 1);
      if (degree.has(e.to)) degree.set(e.to, degree.get(e.to) + 1);
    }
    // Deterministic concentric layout: high-degree characters in the
    // centre, the rest on rings around them. Small graphs stay readable;
    // no force simulation (Plan.md 8.5: static SVG suffices).
    const sorted = [...ids].sort((a, b) => {
      const d = (degree.get(b) || 0) - (degree.get(a) || 0);
      return d !== 0 ? d : String(a).localeCompare(String(b));
    });
    const pos = new Map();
    const CX = 360, CY = 180;
    sorted.forEach((id, i) => {
      if (i === 0) { pos.set(id, { x: CX, y: CY }); return; }
      const ring = Math.ceil(i / 6);
      const slot = (i - 1) % 6;
      const angle = (slot / 6) * Math.PI * 2 + ring * 0.5;
      pos.set(id, {
        x: CX + Math.cos(angle) * (90 + ring * 70),
        y: CY + Math.sin(angle) * (70 + ring * 55),
      });
    });
    return { pos, byId };
  }

  function renderKnowledgeGraph(container, graph) {
    container.replaceChildren();
    const nodes = Array.isArray(graph?.nodes) ? graph.nodes : [];
    const edges = Array.isArray(graph?.edges) ? graph.edges : [];
    if (!nodes.length) {
      container.append(el("div", "empty",
        t("knowledgeGraph.empty", "No character knowledge records yet.")));
      return;
    }
    const { pos, byId } = layoutKnowledge(nodes, edges);
    const W = 720, H = 360;
    const svg = svgEl("svg", {
      viewBox: "0 0 " + W + " " + H,
      "class": "knowledge-graph-svg",
      role: "img",
      "aria-label": t("knowledgeGraph.graphLabel", "Character knowledge graph"),
    });
    const title = svgEl("title");
    title.textContent = t("knowledgeGraph.graphLabel", "Character knowledge graph");
    svg.append(title);
    for (const edge of edges) {
      const a = pos.get(edge.from);
      const b = pos.get(edge.to);
      if (!a || !b) continue;
      const line = svgEl("line", {
        x1: a.x.toFixed(1), y1: a.y.toFixed(1),
        x2: b.x.toFixed(1), y2: b.y.toFixed(1),
        "class": "knowledge-edge knowledge-edge-" + (edge.rec_type || "secret"),
      });
      const edgeTitle = svgEl("title");
      const fromLabel = byId.get(edge.from)?.label || edge.from || "";
      const toLabel = byId.get(edge.to)?.label || edge.to || "";
      edgeTitle.textContent = t("knowledgeGraph.edgeLabel", "{from} knows about {to}",
        { from: fromLabel, to: toLabel });
      line.append(edgeTitle);
      svg.append(line);
    }
    for (const node of nodes) {
      const p = pos.get(node.id);
      if (!p) continue;
      const g = svgEl("g", { "class": "knowledge-node" });
      const nodeTitle = svgEl("title");
      nodeTitle.textContent = node.label || node.id || "";
      g.append(nodeTitle);
      g.append(svgEl("circle", {
        cx: p.x.toFixed(1), cy: p.y.toFixed(1), r: "10",
        "class": "knowledge-node-dot",
      }));
      const text = svgEl("text", {
        x: p.x.toFixed(1), y: (p.y + 20).toFixed(1),
        "class": "knowledge-node-label", "text-anchor": "middle",
      });
      text.textContent = node.label || node.id || "";
      g.append(text);
      svg.append(g);
    }
    container.append(svg);
    const list = el("ul", "knowledge-graph-list");
    for (const node of nodes) {
      const li = el("li", "knowledge-graph-item");
      const btn = el("button", "secondary knowledge-graph-node-btn");
      btn.type = "button";
      btn.dataset.knowledgeOpen = node.id;
      btn.textContent = node.label || node.id || "";
      const knows = edges.filter(e => e.from === node.id).length;
      const knownBy = edges.filter(e => e.to === node.id).length;
      btn.title = t("knowledgeGraph.nodeHint", "{knows} known secret(s) · known by {knownBy}",
        { knows, knownBy });
      li.append(btn);
      list.append(li);
    }
    container.append(list);
    container.querySelectorAll("[data-knowledge-open]").forEach(btn => {
      btn.addEventListener("click", () => {
        const id = btn.dataset.knowledgeOpen;
        const item = nodes.find(n => n.id === id);
        if (!item || typeof deps.showEntity !== "function") return;
        const rect = btn.getBoundingClientRect();
        deps.showEntity(
          { id: item.id, label: item.label, kind: item.kind || "character", source_refs: [] },
          rect.left, rect.bottom + 6);
      });
    });
  }

  async function loadKnowledgeGraph() {
    const container = $("knowledgeGraph");
    if (!container) return;
    const context = captureNavigationContext(state);
    if (!context.branch) {
      container.replaceChildren(el("div", "empty",
        t("knowledgeGraph.selectBranch", "Select a branch to view its knowledge graph.")));
      return;
    }
    try {
      const data = await api("/api/knowledge-graph?branch_uid=" + encodeURIComponent(context.branch));
      if (!isNavigationContextCurrent(state, context)) return;
      renderKnowledgeGraph(container, data?.graph || {});
      const holder = $("knowledgeGraphStatus");
      if (holder) {
        const g = data?.graph || {};
        holder.textContent = t("knowledgeGraph.statusLine",
          "{nodes} character(s) · {edges} knowledge edge(s)",
          { nodes: g.node_count ?? 0, edges: g.edge_count ?? 0 });
      }
    } catch (e) {
      if (isNavigationContextCurrent(state, context)) {
        container.replaceChildren(el("div", "empty", e.message));
      }
    }
  }

  function bind() {
    const refresh = $("refreshBranchGraph");
    if (refresh) refresh.addEventListener("click", () => { void loadBranchGraph(); });
    const kgRefresh = $("refreshKnowledgeGraph");
    if (kgRefresh) kgRefresh.addEventListener("click", () => { void loadKnowledgeGraph(); });
  }

  return { bind, loadBranchGraph, loadKnowledgeGraph };
}

