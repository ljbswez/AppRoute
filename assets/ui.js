const $ = (s) => document.querySelector(s),
  esc = (v) =>
    String(v ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
const token = location.hash.slice(1) || sessionStorage.getItem("app-token");
if (location.hash) {
  sessionStorage.setItem("app-token", token);
  history.replaceState(null, "", "/");
}
const COUNTRY_HINTS = [
  ["JP", "日本"],
  ["US", "美国"],
  ["SG", "新加坡"],
  ["HK", "香港"],
  ["TW", "台湾"],
  ["KR", "韩国"],
  ["GB", "英国"],
  ["DE", "德国"],
  ["FR", "法国"],
  ["CA", "加拿大"],
  ["AU", "澳大利亚"],
  ["NL", "荷兰"],
];
let state,
  page = "overview",
  chosen = new Set(),
  q = "",
  country = "",
  source = "",
  proto = "",
  tag = "",
  fav = false,
  verifiedOnly = false,
  sortBy = "latency",
  diagResult = null,
  toastTimer,
  busy = false;
const titles = {
  overview: "概览",
  nodes: "节点与分组",
  sources: "订阅",
  diagnostics: "诊断",
};
function applyTheme(mode) {
  const root = document.documentElement;
  if (mode === "light" || mode === "dark") {
    root.dataset.theme = mode;
    localStorage.setItem("approute-theme", mode);
  } else {
    delete root.dataset.theme;
    localStorage.removeItem("approute-theme");
  }
}
function currentTheme() {
  const saved = localStorage.getItem("approute-theme");
  return saved === "light" || saved === "dark" ? saved : "system";
}
applyTheme(currentTheme());

function notify(t) {
  const e = $("#toast");
  e.textContent = t;
  e.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (e.hidden = true), 6000);
}
async function copyText(text, label) {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const box = document.createElement("textarea");
      box.value = text;
      document.body.appendChild(box);
      box.select();
      document.execCommand("copy");
      box.remove();
    }
    notify(label || "已复制到剪贴板");
  } catch {
    notify("无法写入剪贴板，请手动复制");
  }
}
async function request(url, body) {
  const r = await fetch(url, {
    method: body ? "POST" : "GET",
    headers: { "X-AppRoute": token || "", "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const d = await r.json();
  if (!r.ok) throw Error(d.error || "请求失败");
  return d;
}
async function cmd(op, opts = {}) {
  return request("/api/command", { op, ...opts });
}
async function refresh() {
  state = await request("/api/state");
  const validIds = new Set(state.nodes.map((n) => n.id));
  for (const id of [...chosen]) {
    if (!validIds.has(id)) chosen.delete(id);
  }
  render();
}
function btn(id, label, kind = "") {
  return (
    '<button class="' +
    kind +
    '" data-act="' +
    id +
    '">' +
    esc(label) +
    "</button>"
  );
}
function chip(t, style = "") {
  return '<span class="chip ' + style + '">' + esc(t) + "</span>";
}
function options(items, v) {
  return items
    .map(
      ([k, n]) =>
        '<option value="' +
        esc(k) +
        '" ' +
        (k === v ? "selected" : "") +
        ">" +
        esc(n) +
        "</option>",
    )
    .join("");
}
function groups(v, blank = false) {
  const rows = Object.entries(state.groups).map(([k, g]) => [
    k,
    g.name + (g.country ? " (" + g.country + ")" : ""),
  ]);
  return options(blank ? [["", "跟随默认组"], ...rows] : rows, v);
}
function matchGroup(n, g) {
  if (!g) return false;
  return (
    (g.members === null || (g.members || []).includes(n.id)) &&
    (!g.favorite || n.favourite) &&
    (!g.tag || (n.tags || []).includes(g.tag)) &&
    (!g.source || (n.sources || []).includes(g.source)) &&
    (!g.protocol || g.protocol === n.protocol)
  );
}
function shortPath(p) {
  const parts = String(p || "")
    .replace(/[\\/]+$/, "")
    .split(/[\\/]/);
  return parts.length > 2 ? "…\\" + parts.slice(-2).join("\\") : p;
}
function modal(title, html) {
  $("#dialogTitle").textContent = title;
  $("#dialogBody").innerHTML = html;
  if (!$("#dialog").open) $("#dialog").showModal();
}
function close() {
  if ($("#dialog").open) $("#dialog").close();
}
$("#dismiss").onclick = close;
function status(a) {
  return !a.enabled
    ? "未启用"
    : !state.started
      ? "已暂停"
      : a.ready
        ? "已验证 · " + a.country
        : state.checking
          ? "检测中"
          : "没有可用出口";
}
const when = (x) => (x ? new Date(x * 1000).toLocaleString() : "未记录");
function latencyText(ms) {
  return ms ? ms + " ms" : "—";
}
function sortNodes(list) {
  return [...list].sort((a, b) => {
    if (sortBy === "name") return a.name.localeCompare(b.name, "zh-CN");
    if (sortBy === "protocol")
      return (
        a.protocol.localeCompare(b.protocol) ||
        (a.ms || 999999) - (b.ms || 999999)
      );
    if (sortBy === "verified")
      return (
        Number(Boolean(b.country)) - Number(Boolean(a.country)) ||
        (a.ms || 999999) - (b.ms || 999999)
      );
    return (
      Number(Boolean(b.country)) - Number(Boolean(a.country)) ||
      (a.ms || 999999) - (b.ms || 999999) ||
      a.name.localeCompare(b.name, "zh-CN")
    );
  });
}
async function browserTabState() {
  const link = $("#browserTab"),
    info = $("#browserNetwork");
  if (
    !link ||
    !state.handoff ||
    !state.started ||
    !state.apps.find((a) => a.id === "web")?.enabled
  )
    return;
  const url = link.href;
  link.removeAttribute("href");
  info.textContent = "正在确认此浏览器配置的代理…";
  try {
    const reply = await chrome.runtime.sendMessage(
      "obijjglojadaeochcbplkokehcpelkel",
      { action: "status" },
    );
    if (
      !reply?.active ||
      !reply.ready ||
      reply.port !== state.apps.find((a) => a.id === "web").port
    )
      throw Error(reply?.message || "尚无可用的浏览器代理出口。");
    link.href = url;
    info.textContent =
      "此配置的 Gemini 及相关 Google 域名已使用所选出口，保留已有登录。";
  } catch (error) {
    info.textContent = error.message?.includes("。")
      ? error.message
      : "请在当前 Chrome 加载 AppRoute 扩展，或在设置中关闭浏览器分流以沿用现有网络。";
  }
}
function render() {
  if (!state) return;
  if ($("#appVersion") && state.version) {
    $("#appVersion").textContent = "v" + state.version;
  }
  document
    .querySelectorAll("[data-page]")
    .forEach((b) => b.classList.toggle("active", b.dataset.page === page));
  $("#title").textContent = titles[page];
  const c = $("#content"),
    t = $("#tools");
  if (page === "overview") {
    const readyCount = state.apps.filter((a) => a.ready).length;
    const enabledCount = state.apps.filter((a) => a.enabled).length;
    const verifiedNodes = state.nodes.filter((n) => n.country).length;
    t.innerHTML =
      btn("scan", state.checking ? "检测中…" : "重新检测") +
      btn("master", state.started ? "暂停全部" : "恢复代理");
    const onboardingHtml = !state.nodes.length
      ? '<section class="onboarding"><div class="onboardingHead"><div><h2>快速开始使用 AppRoute</h2><p class="dim">三步为本机 AI 工具分配独立、可验证的回环代理出口。</p></div>' +
        btn("import", "导入节点", "primary") +
        '</div><div class="steps"><div class="stepItem"><b>1. 导入节点来源</b>支持 Clash 订阅链接、本地 YAML、分享链接或旧配置迁移。</div><div class="stepItem"><b>2. 开启应用代理</b>打开下方卡片右上角开关，等待状态变为「已验证」。</div><div class="stepItem"><b>3. 从卡片启动客户端</b>PowerShell / IDE 将自动注入该应用的独立回环端口。</div></div></section>'
      : "";
    c.innerHTML =
      onboardingHtml +
      '<div class="summary"><div><div class="caption">默认出口分组</div><b>' +
      esc(state.groups[state.defaultGroup]?.name) +
      '</b><div class="summaryStats"><span>' +
      readyCount +
      "/" +
      enabledCount +
      " 个已启用应用就绪</span><span>·</span><span>节点库 " +
      verifiedNodes +
      "/" +
      state.nodes.length +
      " 已实测</span>" +
      (state.checking ? "<span>·</span><span>后台检测中…</span>" : "") +
      '</div></div><div class="summaryActions">' +
      btn("default", "更改分组") +
      (!state.nodes.length ? "" : btn("import", "导入节点")) +
      '</div></div><h2>应用</h2><div class="cards">' +
      state.apps
        .map((a) => {
          const canRotate =
            state.started && a.enabled && !a.pin && a.candidates > 1;
          const recentHtml =
            ["gemini", "agy"].includes(a.id) &&
            a.found &&
            (state.recentDirs || []).length
              ? '<div class="recentRow"><small>最近目录：</small>' +
                state.recentDirs
                  .slice(0, 3)
                  .map(
                    (dir, idx) =>
                      '<button class="recentBtn" title="' +
                      esc(dir) +
                      '" data-act="launchRecent:' +
                      a.id +
                      ":" +
                      idx +
                      '">' +
                      esc(shortPath(dir)) +
                      "</button>",
                  )
                  .join("") +
                "</div>"
              : "";
          return (
            '<article class="card"><div class="cardHead"><div class="appTitle"><span aria-hidden="true" class="appIcon icon-' +
            a.id +
            '">' +
            { gemini: "✦", agy: "›_", ide: "Λ", web: "◎" }[a.id] +
            "</span><h3>" +
            esc(a.name) +
            '</h3></div><label class="switch"><input type="checkbox" data-enable="' +
            a.id +
            '" ' +
            (a.enabled ? "checked" : "") +
            '>代理</label></div><div class="state">' +
            chip(status(a), a.ready ? "good" : a.enabled ? "warn" : "") +
            (a.ready && a.ms ? chip(a.ms + " ms") : "") +
            (a.pin
              ? chip("已固定节点")
              : a.group
                ? chip("分组 · " + (a.groupName || "自定义"))
                : "") +
            '</div><div class="nodeName">' +
            esc(a.node || state.groups[a.group || state.defaultGroup]?.name) +
            " · " +
            (a.found ? "已检测到客户端" : "未检测到客户端") +
            '</div><div class="metaRow"><span class="mono">127.0.0.1:' +
            a.port +
            "</span>" +
            btn("copyProxy:" + a.id, "复制代理", "link") +
            '</div><div class="actions">' +
            (a.id === "web"
              ? '<a class="browserLink" id="browserTab" href="https://gemini.google.com/app" target="_blank" rel="noopener noreferrer">在当前浏览器打开</a>'
              : !a.found
                ? btn("path:" + a.id, "选择本机程序")
                : ["gemini", "agy"].includes(a.id)
                  ? btn("launch:" + a.id, "在 PowerShell 打开") +
                    btn("launchFolder:" + a.id, "选择工作目录…")
                  : btn("launch:" + a.id, "打开")) +
            btn("route:" + a.id, "出口设置") +
            (canRotate ? btn("rotate:" + a.id, "换节点") : "") +
            "</div>" +
            recentHtml +
            (a.id === "web"
              ? '<small id="browserNetwork">新标签页沿用当前浏览器的 Google 登录和网络。</small>'
              : a.googleRegion
                ? "<small>Google 匿名地区 · " + esc(a.googleRegion) + "</small>"
                : "") +
            (a.bypass
              ? "<small>检测到其他代理设置的 agy 进程，请从此卡片打开新会话。</small>"
              : "") +
            "</article>"
          );
        })
        .join("") +
      "</div>" +
      (state.lan
        ? '<p class="notice warn">Gemini 当前连接本地或内网网关。外出使用 Pro 订阅时，在 CC Switch 的 Gemini「直连」中选择 Google Official。</p>'
        : "");
    browserTabState();
  } else if (page === "nodes") {
    t.innerHTML =
      btn("import", "导入节点", "primary") + btn("scan", "检测全部节点");
    const sel = (id, label, values, cur) =>
      '<select id="' +
      id +
      '" aria-label="' +
      label +
      '">' +
      options([["", label], ...values.map((k) => [k, k])], cur) +
      "</select>";
    const hasFilter = Boolean(
      q || country || proto || tag || source || fav || verifiedOnly,
    );
    const groupUsage = (gid) => {
      const used = [];
      if (state.defaultGroup === gid) used.push("默认组");
      for (const a of state.apps) {
        if (a.group === gid) used.push(a.name);
      }
      return used;
    };
    c.innerHTML =
      '<div class="filters"><input id="search" placeholder="搜索节点名称" aria-label="搜索节点" value="' +
      esc(q) +
      '">' +
      sel(
        "country",
        "全部国家",
        [...new Set(state.nodes.map((n) => n.country || n.hint || "待验证"))],
        country,
      ) +
      sel(
        "proto",
        "全部协议",
        [...new Set(state.nodes.map((n) => n.protocol))],
        proto,
      ) +
      sel(
        "tag",
        "全部标签",
        [...new Set(state.nodes.flatMap((n) => n.tags))],
        tag,
      ) +
      '<select id="source" aria-label="来源">' +
      options(
        [["", "全部来源"], ...state.sources.map((s) => [s.id, s.name])],
        source,
      ) +
      '</select><select id="sortBy" aria-label="排序方式">' +
      options(
        [
          ["latency", "按延迟排序"],
          ["verified", "已实测优先"],
          ["name", "按名称排序"],
          ["protocol", "按协议排序"],
        ],
        sortBy,
      ) +
      '</select><label class="switch"><input id="verifiedOnly" type="checkbox" ' +
      (verifiedOnly ? "checked" : "") +
      '>仅已实测</label><label class="switch"><input id="fav" type="checkbox" ' +
      (fav ? "checked" : "") +
      ">仅收藏</label>" +
      (hasFilter ? btn("resetFilters", "重置筛选", "smallBtn") : "") +
      '</div><div class="sheet"><div class="row"><b id="selection"></b><div class="barTools">' +
      btn("favorite", "收藏", "smallBtn") +
      btn("unfavorite", "取消收藏", "smallBtn") +
      btn("tags", "标签", "smallBtn") +
      btn("deleteNodes", "删除所选", "smallBtn danger") +
      '</div></div><div id="table"></div></div><div class="row sectionTitle"><h2>分组</h2>' +
      btn("group:", "创建分组") +
      '</div><div class="sheet">' +
      Object.entries(state.groups)
        .map(([k, g]) => {
          const matched = state.nodes.filter((n) => matchGroup(n, g));
          const verified = matched.filter(
            (n) => n.country && (!g.country || n.country === g.country),
          ).length;
          const used = groupUsage(k);
          return (
            '<div class="row groupRow"><div class="groupMeta"><strong>' +
            esc(g.name) +
            "</strong>" +
            chip(g.country || "不限国家") +
            chip(
              (g.members === null ? "自动筛选" : "手动成员") +
                " · " +
                verified +
                "/" +
                matched.length +
                " 可用",
              verified ? "good" : "",
            ) +
            (used.length ? chip("使用中：" + used.join("、")) : "") +
            "</div>" +
            btn("group:" + k, "编辑", "link") +
            "</div>"
          );
        })
        .join("") +
      "</div>";
    table();
    $("#search").oninput = (e) => {
      q = e.target.value;
      table();
    };
    for (const [id, fn] of [
      ["country", (v) => (country = v)],
      ["proto", (v) => (proto = v)],
      ["tag", (v) => (tag = v)],
      ["source", (v) => (source = v)],
      ["sortBy", (v) => (sortBy = v)],
    ])
      $("#" + id).onchange = (e) => {
        fn(e.target.value);
        render();
      };
    $("#fav").onchange = (e) => {
      fav = e.target.checked;
      render();
    };
    $("#verifiedOnly").onchange = (e) => {
      verifiedOnly = e.target.checked;
      render();
    };
  } else if (page === "sources") {
    t.innerHTML = btn("import", "添加来源", "primary");
    c.innerHTML = state.sources.length
      ? '<div class="sheet"><table><tr><th>来源</th><th>节点（已实测/总数）</th><th>上次更新</th><th>每日刷新</th><th>操作</th></tr>' +
        state.sources
          .map((s) => {
            const own = state.nodes.filter((n) => n.sources.includes(s.id));
            const verified = own.filter((n) => n.country).length;
            return (
              "<tr><td><strong>" +
              esc(s.name) +
              "</strong>" +
              (s.error
                ? '<div>' + chip(s.error, "bad") + "</div>"
                : '<div class="dim">' +
                  esc(
                    {
                      url: "订阅链接",
                      file: "本地 YAML",
                      paste: "粘贴节点",
                      legacy: "8765 迁移",
                    }[s.kind] || s.kind,
                  ) +
                  "</div>") +
              "</td><td>" +
              verified +
              " / " +
              own.length +
              "</td><td>" +
              when(s.updated) +
              "</td><td>" +
              (s.kind === "url"
                ? '<input type="checkbox" aria-label="每日刷新" data-auto="' +
                  s.id +
                  '" ' +
                  (s.auto ? "checked" : "") +
                  ">"
                : "—") +
              "</td><td>" +
              (s.kind !== "paste"
                ? btn("refresh:" + s.id, "刷新", "link")
                : "") +
              btn("remove:" + s.id, "移除", "link linkDanger") +
              "</td></tr>"
            );
          })
          .join("") +
        "</table></div>"
      : '<div class="sheet empty">还没有订阅或本地来源。' +
        btn("import", "添加来源", "primary") +
        "</div>";
  } else {
    t.innerHTML =
      btn("copyDiag", "复制脱敏诊断摘要") + btn("scan", "重新检测");
    const diagHtml = diagResult
      ? '<div class="diagCard ' +
        (diagResult.ok ? "diagOk" : "diagFail") +
        '"><div class="row"><strong>' +
        esc(diagResult.name) +
        " · 自检结果：" +
        esc(diagResult.summary) +
        "</strong>" +
        btn("closeDiag", "收起", "link") +
        '</div><div class="diagSteps">' +
        chip("本机端口 127.0.0.1:" + diagResult.port) +
        chip(
          "分组 " +
            (diagResult.groupName || "默认") +
            "（" +
            diagResult.groupCandidates +
            " 候选）",
        ) +
        (diagResult.exitCountry
          ? chip(
              "实测出口 " + diagResult.exitCountry + " · " + diagResult.latencyMs + " ms",
              "good",
            )
          : "") +
        (diagResult.googleRequired && diagResult.googleUserinfoStatus
          ? chip(
              "Google userinfo HTTP " + diagResult.googleUserinfoStatus,
              diagResult.googleUserinfoStatus === 401 ? "good" : "warn",
            )
          : "") +
        (diagResult.googleRegion
          ? chip("Google 匿名地区 " + diagResult.googleRegion, "good")
          : "") +
        '</div><p class="dim">' +
        esc(diagResult.hint) +
        "</p></div>"
      : "";
    c.innerHTML =
      diagHtml +
      '<div class="sheet"><table><tr><th>应用</th><th>本机入口</th><th>活跃出口</th><th>状态</th><th>最近连接</th><th>诊断操作</th></tr>' +
      state.apps
        .map(
          (a) =>
            "<tr><td>" +
            esc(a.name) +
            '</td><td class="mono">127.0.0.1:' +
            a.port +
            "</td><td>" +
            (a.node
              ? esc(a.node) +
                '<div class="dim">' +
                esc(
                  (a.country || "未验证") +
                    (a.ms ? " · " + a.ms + " ms" : "") +
                    (a.googleRegion ? " · Google " + a.googleRegion : ""),
                ) +
                "</div>"
              : '<span class="dim">—</span>') +
            "</td><td>" +
            chip(status(a), a.ready ? "good" : a.enabled ? "warn" : "") +
            "</td><td>" +
            when(a.last) +
            '</td><td><div class="barTools">' +
            btn("diagnose:" + a.id, "自检", "smallBtn") +
            btn("copyCurl:" + a.id, "复制 curl", "smallBtn") +
            "</div></td></tr>",
        )
        .join("") +
      '</table></div><p class="muted">出口通过独立 HTTPS 请求核验；Google 接口自检不携带登录凭据，收到 HTTP 401 表示链路正常。</p><div class="sheet"><div class="row"><h2>运行记录</h2>' +
      (state.logs.length ? btn("clearLogs", "清空记录", "link") : "") +
      "</div>" +
      (state.logs.length
        ? state.logs
            .map(
              (l) =>
                "<p><small>" +
                esc(l.time) +
                "</small>　" +
                esc(l.message) +
                "</p>",
            )
            .join("")
        : '<p class="dim">暂无运行记录。</p>') +
      "</div>";
  }
}
function table() {
  const visible = sortNodes(
    state.nodes.filter(
      (n) =>
        (!q || n.name.toLowerCase().includes(q.toLowerCase())) &&
        (!country || country === (n.country || n.hint || "待验证")) &&
        (!proto || n.protocol === proto) &&
        (!tag || n.tags.includes(tag)) &&
        (!source || n.sources.includes(source)) &&
        (!fav || n.favourite) &&
        (!verifiedOnly || Boolean(n.country)),
    ),
  );
  $("#selection").textContent =
    visible.length + " 个节点 · 已选 " + chosen.size;
  $("#table").innerHTML = visible.length
    ? '<table><tr><th><input type="checkbox" id="all" aria-label="选择全部可见节点"></th><th>名称</th><th>协议</th><th>出口</th><th>延迟</th><th>标签</th><th>操作</th></tr>' +
      visible
        .map(
          (n) =>
            '<tr><td><input type="checkbox" data-node="' +
            n.id +
            '" ' +
            (chosen.has(n.id) ? "checked" : "") +
            "></td><td>" +
            esc(n.favourite ? "★ " + n.name : n.name) +
            "</td><td>" +
            esc(n.protocol) +
            "</td><td>" +
            chip(
              n.country
                ? "实测 " + n.country
                : n.hint
                  ? "推测 " + n.hint
                  : "待验证",
              n.country ? "good" : "",
            ) +
            (n.country && n.hint && n.country !== n.hint
              ? " " + chip("地区不一致", "warn")
              : "") +
            "</td><td>" +
            latencyText(n.ms) +
            "</td><td>" +
            esc(n.tags.join("、")) +
            "</td><td>" +
            btn("probe:" + n.id, "测速", "link") +
            "</td></tr>",
        )
        .join("") +
      "</table>"
    : '<p class="empty">没有匹配的节点</p>';
  const a = $("#all");
  if (a) {
    a.checked = visible.length > 0 && visible.every((n) => chosen.has(n.id));
    a.onchange = () => {
      visible.forEach((n) =>
        a.checked ? chosen.add(n.id) : chosen.delete(n.id),
      );
      table();
    };
  }
}
function tagsForm() {
  const selectedNodes = state.nodes.filter((n) => chosen.has(n.id));
  const commonTags = [...new Set(selectedNodes.flatMap((n) => n.tags))];
  modal(
    "编辑节点标签",
    '<div class="stack"><p class="dim">将为已选的 ' +
      chosen.size +
      ' 个节点设置标签（用逗号分隔，留空则清空标签）。</p><label>标签<input id="tagInput" placeholder="例如：主力, 低延迟, 日本原生" value="' +
      esc(commonTags.join(", ")) +
      '"></label><div class="inlineRow">' +
      btn("saveTags", "保存标签", "primary") +
      "</div></div>",
  );
  $("#tagInput").focus();
}
function importForm() {
  modal(
    "导入节点",
    '<div class="stack"><label>来源类型<select id="kind">' +
      options(
        [
          ["url", "Clash 订阅链接"],
          ["file", "本地 Clash / Mihomo YAML"],
          ["paste", "粘贴节点链接或 YAML"],
          ["clash", "已有 Clash Verge 配置"],
          ["legacy", "现有 8765 节点与分组"],
        ],
        "url",
      ) +
      '</select></label><div id="entry"></div><label>来源名称（可选）<input id="alias" placeholder="留空将自动从来源提取"></label><div id="prev"></div><button class="primary" id="preview">预览导入</button></div>',
  );
  let ticket = "",
    input = {};
  const entry = async () => {
    ticket = "";
    $("#prev").innerHTML = "";
    const k = $("#kind").value;
    $("#entry").innerHTML =
      k === "paste"
        ? '<textarea id="raw" placeholder="每行一个分享链接，也可以粘贴 YAML"></textarea>'
        : k === "legacy"
          ? "<p>读取当前 Windows 用户的 8765 节点及分组。确认导入前不会修改配置。</p>"
          : k === "clash"
            ? '<select id="origin"></select>'
            : '<div class="inlineRow"><input id="origin" placeholder="' +
              (k === "file" ? "本地文件完整路径" : "https://…") +
              '">' +
              (k === "file" ? btn("pickOrigin", "选择文件") : "") +
              "</div>";
    if (k === "clash") {
      const r = await cmd("clashFiles");
      $("#origin").innerHTML = r.items.length
        ? options(
            r.items.map((i) => [i.path, i.name]),
            "",
          )
        : '<option value="">未检测到 Clash Verge 配置文件</option>';
    }
  };
  $("#kind").onchange = () => entry().catch((e) => notify(e.message));
  entry();
  const preview = async (resolve = false) => {
    const kind = $("#kind").value;
    input = {
      kind: kind === "clash" ? "file" : kind,
      origin: $("#origin")?.value || "",
      text: $("#raw")?.value || "",
      name: $("#alias").value,
    };
    const r = await cmd("preview", {
      ...input,
      ...(resolve ? { resolveTicket: ticket } : {}),
    });
    ticket = r.ticket;
    const knownCount = r.nodes.filter((n) => n.known).length;
    const newCount = r.nodes.length - knownCount;
    $("#prev").innerHTML =
      "<strong>共解析 " +
      r.nodes.length +
      ' 个节点</strong><p class="dim">新增 ' +
      newCount +
      " · 已有 " +
      knownCount +
      " · 同批重复 " +
      r.duplicates +
      " · 无效或不支持 " +
      r.errors +
      "</p>" +
      (r.refs.length && !r.resolved
        ? "<p>配置引用外部来源：" +
          esc(r.refs.join("、")) +
          '</p><button id="resolve">允许读取这些引用</button>'
        : "") +
      (r.nodes.length
        ? '<div class="inlineRow"><input id="importFilter" placeholder="筛选预览节点…"><button type="button" id="selAll" class="smallBtn">全选</button><button type="button" id="selNew" class="smallBtn">仅选新增</button><button type="button" id="selNone" class="smallBtn">全不选</button></div>'
        : "") +
      '<div class="list" id="importList">' +
      r.nodes
        .map(
          (n) =>
            '<label data-name="' +
            esc(n.name.toLowerCase()) +
            '"><input type="checkbox" checked data-import="' +
            n.id +
            '" data-known="' +
            (n.known ? "1" : "0") +
            '">' +
            esc(n.name) +
            " · " +
            esc(n.protocol) +
            (n.known ? " " + chip("已存在") : "") +
            "</label>",
        )
        .join("") +
      "</div>" +
      (r.nodes.length
        ? '<button id="accept" class="primary">导入勾选节点</button>'
        : "");
    if ($("#importFilter")) {
      $("#importFilter").oninput = (e) => {
        const term = e.target.value.trim().toLowerCase();
        document.querySelectorAll("#importList label").forEach((el) => {
          el.hidden = Boolean(term && !el.dataset.name.includes(term));
        });
      };
      $("#selAll").onclick = () => {
        document
          .querySelectorAll("#importList label:not([hidden]) input")
          .forEach((el) => (el.checked = true));
      };
      $("#selNew").onclick = () => {
        document
          .querySelectorAll("#importList label:not([hidden]) input")
          .forEach((el) => (el.checked = el.dataset.known !== "1"));
      };
      $("#selNone").onclick = () => {
        document
          .querySelectorAll("#importList label:not([hidden]) input")
          .forEach((el) => (el.checked = false));
      };
    }
    if ($("#resolve")) $("#resolve").onclick = () => run(() => preview(true));
    if ($("#accept"))
      $("#accept").onclick = () =>
        run(async () => {
          await cmd("commit", {
            ticket,
            ids: [...document.querySelectorAll("[data-import]:checked")].map(
              (i) => i.dataset.import,
            ),
          });
          close();
          page = "nodes";
          await refresh();
          notify("节点已导入");
        });
  };
  $("#preview").onclick = () => run(() => preview());
  return entry;
}
function groupForm(id) {
  const g = state.groups[id] || { name: "", country: "JP", members: null };
  const inUse =
    id &&
    (id === state.defaultGroup || state.apps.some((a) => a.group === id));
  const sortedNodes = sortNodes(state.nodes);
  modal(
    id ? "编辑分组" : "创建分组",
    '<div class="stack"><label>组名<input id="gn" value="' +
      esc(g.name) +
      '"></label><div class="cols"><label>实测国家代码<input id="gc" list="countryCodes" maxlength="2" placeholder="留空不限，如 JP" value="' +
      esc(g.country) +
      '"><datalist id="countryCodes">' +
      COUNTRY_HINTS.map(
        ([code, label]) =>
          '<option value="' + code + '">' + esc(code + " · " + label) + "</option>",
      ).join("") +
      '</datalist></label><label>协议<select id="gp">' +
      options(
        [
          ["", "所有协议"],
          ...[...new Set(state.nodes.map((n) => n.protocol))].map((k) => [
            k,
            k,
          ]),
        ],
        g.protocol,
      ) +
      '</select></label></div><label>来源<select id="gs">' +
      options(
        [["", "所有来源"], ...state.sources.map((s) => [s.id, s.name])],
        g.source,
      ) +
      '</select></label><label>包含标签<input id="gt" value="' +
      esc(g.tag || "") +
      '"></label><label class="switch"><input id="gf" type="checkbox" ' +
      (g.favorite ? "checked" : "") +
      '>仅收藏节点</label><label>成员范围<select id="gm">' +
      options(
        [
          ["auto", "自动匹配筛选条件"],
          ["manual", "只使用勾选成员"],
        ],
        g.members === null ? "auto" : "manual",
      ) +
      '</select></label><div id="memberTools" class="inlineRow"><input id="memberSearch" placeholder="筛选节点…"><button type="button" id="mAll" class="smallBtn">全选</button><button type="button" id="mNone" class="smallBtn">全不选</button></div><div id="members" class="list">' +
      sortedNodes
        .map(
          (n) =>
            '<label data-mname="' +
            esc(n.name.toLowerCase()) +
            '"><input type="checkbox" data-member="' +
            n.id +
            '" ' +
            ((g.members || []).includes(n.id) ? "checked" : "") +
            ">" +
            esc(n.name) +
            (n.country
              ? " " + chip(n.country + (n.ms ? " · " + n.ms + "ms" : ""), "good")
              : "") +
            "</label>",
        )
        .join("") +
      '</div><div class="inlineRow">' +
      btn("saveGroup:" + id, "保存", "primary") +
      (id && !inUse ? btn("delGroup:" + id, "删除", "danger") : "") +
      (inUse ? '<small class="dim">该分组正在被默认策略或应用使用，无法删除</small>' : "") +
      "</div></div>",
  );
  const toggle = () => {
    const isAuto = $("#gm").value === "auto";
    $("#members").hidden = isAuto;
    $("#memberTools").hidden = isAuto;
  };
  $("#gm").onchange = toggle;
  $("#memberSearch").oninput = (e) => {
    const term = e.target.value.trim().toLowerCase();
    document.querySelectorAll("#members label").forEach((el) => {
      el.hidden = Boolean(term && !el.dataset.mname.includes(term));
    });
  };
  $("#mAll").onclick = () => {
    document
      .querySelectorAll("#members label:not([hidden]) input")
      .forEach((el) => (el.checked = true));
  };
  $("#mNone").onclick = () => {
    document
      .querySelectorAll("#members label:not([hidden]) input")
      .forEach((el) => (el.checked = false));
  };
  toggle();
}
function routeForm(id) {
  const a = state.apps.find((a) => a.id === id);
  const buildPinOptions = (groupId, selectedPin) => {
    const effective = state.groups[groupId || state.defaultGroup];
    const inGrp = sortNodes(state.nodes.filter((n) => matchGroup(n, effective)));
    const other = sortNodes(state.nodes.filter((n) => !matchGroup(n, effective)));
    const label = (n, extra = "") =>
      n.name +
      " [" +
      (n.country ? "实测 " + n.country : n.hint ? "推测 " + n.hint : "未验证") +
      (n.ms ? " · " + n.ms + "ms" : "") +
      (extra ? " · " + extra : "") +
      "]";
    const items = [["", "组内自动切换（推荐，共 " + inGrp.length + " 个候选）"]];
    for (const n of inGrp) items.push([n.id, label(n)]);
    if (selectedPin && other.some((n) => n.id === selectedPin)) {
      const pinned = other.find((n) => n.id === selectedPin);
      items.push([pinned.id, label(pinned, "不在当前分组")]);
    }
    return options(items, selectedPin);
  };
  modal(
    a ? a.name + " · 出口设置" : "默认分组",
    '<div class="stack"><label>分组<select id="rg">' +
      groups(a ? a.group : state.defaultGroup, !!a) +
      "</select></label>" +
      (a
        ? '<label>指定节点<select id="pn">' +
          buildPinOptions(a.group, a.pin) +
          '</select></label><small class="dim">选择「组内自动切换」时，当前节点不可用会自动切换到同组其他已验证节点。</small>'
        : "") +
      btn("saveRoute:" + id, "保存", "primary") +
      "</div>",
  );
  if (a && $("#rg")) {
    $("#rg").onchange = () => {
      const current = $("#pn").value;
      $("#pn").innerHTML = buildPinOptions($("#rg").value, current);
    };
  }
}
function settings() {
  const repo = state.repoUrl || "https://github.com/ljbswez/AppRoute";
  modal(
    "设置",
    '<div class="stack"><label>外观主题<select id="themeSelect">' +
      options(
        [
          ["system", "跟随系统"],
          ["light", "浅色外观"],
          ["dark", "深色外观"],
        ],
        currentTheme(),
      ) +
      '</select></label><label class="switch"><input id="boot" type="checkbox" ' +
      (state.autostart ? "checked" : "") +
      '>登录 Windows 后启动</label><label class="switch"><input id="handoff" type="checkbox" ' +
      (state.handoff ? "checked" : "") +
      ">让当前 Chrome 的 Gemini 及相关 Google 域名使用所选代理</label><small>新标签页保留已有登录。首次使用代理需在当前 Chrome 配置的扩展页启用开发者模式，加载打开的扩展目录。其他代理扩展或自动 PAC 已接管时，请使用浏览器原有的代理配置。</small>" +
      btn("ext", "打开扩展页与目录") +
      '<label class="switch"><input id="legacyPort" type="checkbox" ' +
      (state.legacy ? "checked" : "") +
      '>启用旧 17890 端口</label><small>兼容旧客户端，使用默认分组。请先在原工具中释放 17890。</small><div class="row"><h3>客户端位置</h3>' +
      btn("redetect", "重新扫描", "smallBtn") +
      "</div>" +
      state.apps
        .map(
          (a) =>
            '<div class="row"><span>' +
            esc(a.name) +
            "　" +
            (a.found
              ? "<small class='clientPath'>" + esc(a.detectedPath) + "</small>"
              : "<small class='dim'>未找到本机程序</small>") +
            '</span><div class="barTools">' +
            btn("path:" + a.id, "选择程序", "smallBtn") +
            (a.path ? btn("autoPath:" + a.id, "恢复自动", "smallBtn") : "") +
            "</div></div>",
        )
        .join("") +
      '<div class="aboutBox"><span class="dim">AppRoute v' +
      esc(state.version || "") +
      ' · GPL-3.0-only</span><div class="aboutLinks"><a href="' +
      esc(repo) +
      '" target="_blank" rel="noopener noreferrer">GitHub 仓库</a><a href="' +
      esc(repo + "/releases") +
      '" target="_blank" rel="noopener noreferrer">版本发布</a><a href="' +
      esc(repo + "/issues") +
      '" target="_blank" rel="noopener noreferrer">反馈问题</a></div></div><div class="row"><small>关闭浏览器标签后仍在托盘运行。</small>' +
      btn("exit", "完全退出", "danger") +
      "</div></div>",
  );
  $("#themeSelect").onchange = (e) => applyTheme(e.target.value);
  $("#boot").onchange = (e) =>
    run(() => cmd("startup", { enabled: e.target.checked }));
  $("#handoff").onchange = (e) =>
    run(async () => {
      try {
        await cmd("handoff", { enabled: e.target.checked });
      } finally {
        await refresh();
        e.target.checked = state.handoff;
      }
    });
  $("#legacyPort").onchange = (e) =>
    run(async () => {
      try {
        await cmd("legacyPort", { enabled: e.target.checked });
      } finally {
        await refresh();
        e.target.checked = state.legacy;
      }
    });
}
function buildSanitizedSummary() {
  const lines = [
    "AppRoute 脱敏诊断摘要",
    "Version: v" + (state.version || "unknown"),
    "Master Started: " + state.started,
    "Browser Routing: " + state.handoff,
    "Nodes: " +
      state.nodes.filter((n) => n.country).length +
      " verified / " +
      state.nodes.length +
      " total",
    "Sources: " + state.sources.length,
    "Apps:",
    ...state.apps.map(
      (a) =>
        "  - " +
        a.id +
        ": enabled=" +
        a.enabled +
        ", found=" +
        a.found +
        ", ready=" +
        a.ready +
        ", country=" +
        (a.country || "-") +
        ", ms=" +
        (a.ms || 0) +
        (a.googleRegion ? ", google=" + a.googleRegion : ""),
    ),
    "Recent Logs:",
    ...(state.logs.slice(0, 10).map((l) => "  [" + l.time + "] " + l.message) ||
      []),
  ];
  return lines.join("\n");
}
async function run(fn) {
  if (busy) return;
  busy = true;
  try {
    await fn();
  } catch (e) {
    notify(e.message);
  } finally {
    busy = false;
  }
}
document.addEventListener("click", (e) => {
  const nav = e.target.closest("[data-page]");
  if (nav) {
    page = nav.dataset.page;
    render();
    return;
  }
  const b = e.target.closest("[data-act]");
  if (!b) return;
  const parts = b.dataset.act.split(":");
  const op = parts[0],
    id = parts[1],
    extra = parts[2];
  run(async () => {
    if (op === "import") {
      importForm();
      return;
    }
    if (op === "default" || op === "route") {
      routeForm(id || "default");
      return;
    }
    if (op === "group") {
      groupForm(id);
      return;
    }
    if (op === "resetFilters") {
      q = "";
      country = "";
      source = "";
      proto = "";
      tag = "";
      fav = false;
      verifiedOnly = false;
      render();
      return;
    }
    if (op === "copyProxy") {
      const a = state.apps.find((x) => x.id === id);
      if (a) {
        await copyText(
          "http://127.0.0.1:" + a.port,
          "已复制代理地址 http://127.0.0.1:" + a.port,
        );
      }
      return;
    }
    if (op === "copyCurl") {
      const a = state.apps.find((x) => x.id === id);
      if (a) {
        await copyText(
          'curl.exe --noproxy "-" --proxy "http://127.0.0.1:' +
            a.port +
            '" --max-time 15 -sS -o NUL -w "%{http_code}" "https://www.googleapis.com/oauth2/v2/userinfo"',
          "已复制诊断命令（收到 401 表示链路正常）",
        );
      }
      return;
    }
    if (op === "copyDiag") {
      await copyText(
        buildSanitizedSummary(),
        "已复制脱敏诊断摘要（不含订阅地址与凭据）",
      );
      return;
    }
    if (op === "closeDiag") {
      diagResult = null;
      render();
      return;
    }
    if (op === "master") await cmd("master", { enabled: !state.started });
    if (op === "launch") await cmd("launch", { app: id });
    if (op === "launchRecent") {
      const dir = (state.recentDirs || [])[Number(extra)];
      if (dir) await cmd("launch", { app: id, directory: dir });
    }
    if (op === "launchFolder") {
      const { path } = await cmd("pickDirectory");
      if (path) await cmd("launch", { app: id, directory: path });
    }
    if (op === "rotate") {
      notify("正在测试同组其他可用节点…");
      const r = await cmd("rotate", { app: id });
      notify("已切换至 " + r.name + "（" + r.country + " · " + r.ms + " ms）");
    }
    if (op === "diagnose") {
      notify("正在执行链路自检…");
      diagResult = await cmd("diagnose", { app: id });
    }
    if (op === "probe") {
      notify("正在测速…");
      const r = await cmd("probeNode", { id });
      notify(
        r.country
          ? "测速完成：实测 " + r.country + " · " + r.ms + " ms"
          : "该节点当前无法连通检测地址",
      );
    }
    if (op === "clearLogs") {
      await cmd("clearLogs");
      notify("已清空运行记录");
    }
    if (op === "redetect") {
      await cmd("redetect");
      await refresh();
      settings();
      notify("已重新扫描本机客户端");
      return;
    }
    if (op === "scan") {
      await cmd("scan");
      notify("已开始检测");
    }
    if (op === "saveRoute") {
      await cmd("route", {
        app: id,
        group: $("#rg").value,
        pin: $("#pn")?.value || "",
      });
      close();
    }
    if (op === "saveGroup") {
      await cmd("group", {
        id,
        group: {
          name: $("#gn").value,
          country: $("#gc").value,
          protocol: $("#gp").value,
          source: $("#gs").value,
          tag: $("#gt").value,
          favorite: $("#gf").checked,
          members:
            $("#gm").value === "auto"
              ? null
              : [...document.querySelectorAll("[data-member]:checked")].map(
                  (e) => e.dataset.member,
                ),
        },
      });
      close();
    }
    if (op === "delGroup" && confirm("删除此分组？")) {
      await cmd("deleteGroup", { id });
      close();
    }
    if (["favorite", "unfavorite", "tags", "deleteNodes"].includes(op)) {
      if (!chosen.size) throw Error("请先选择节点");
      if (op === "tags") {
        tagsForm();
        return;
      }
      if (op === "deleteNodes") {
        if (!confirm("删除已选的 " + chosen.size + " 个节点？")) return;
        await cmd("deleteNodes", { ids: [...chosen] });
        chosen.clear();
        notify("已删除所选节点");
      } else {
        await cmd("mark", { ids: [...chosen], favorite: op === "favorite" });
      }
    }
    if (op === "saveTags") {
      const raw = $("#tagInput").value;
      await cmd("mark", { ids: [...chosen], tags: raw.split(/[,，]/) });
      close();
      notify("标签已更新");
    }
    if (op === "pickOrigin") {
      const r = await cmd("pickFile");
      if (r.path) $("#origin").value = r.path;
      return;
    }
    if (op === "refresh") {
      await cmd("refresh", { id });
      notify("来源已更新");
    }
    if (op === "remove" && confirm("移除此来源及仅属于它的节点？"))
      await cmd("removeSource", { id });
    if (op === "ext") await cmd("openExtensions");
    if (op === "path" || op === "autoPath") {
      const path = op === "autoPath" ? "" : (await cmd("pickFile")).path;
      if (!path && op === "path") return;
      await cmd("path", { app: id, path });
      await refresh();
      if (b.closest("#dialog") || op === "autoPath") settings();
      return;
    }
    if (op === "exit" && confirm("退出代理服务？现有代理连接会断开。")) {
      await cmd("exit");
      document.body.textContent = "AppRoute 已退出。";
      return;
    }
    await refresh();
  });
});
document.addEventListener("change", (e) => {
  const v = e.target;
  if (v.dataset.enable)
    run(async () => {
      try {
        await cmd("enable", { app: v.dataset.enable, enabled: v.checked });
        if (v.checked && ["gemini", "agy"].includes(v.dataset.enable))
          notify("请重新打开终端，或使用面板的「在 PowerShell 打开」。");
      } finally {
        await refresh();
      }
    });
  if (v.dataset.auto)
    run(() => cmd("autoSource", { id: v.dataset.auto, enabled: v.checked }));
  if (v.dataset.node) {
    v.checked ? chosen.add(v.dataset.node) : chosen.delete(v.dataset.node);
    table();
  }
});
$("#prefs").onclick = () => settings();
document.addEventListener("dragover", (e) => {
  if (e.dataTransfer.types.includes("Files")) e.preventDefault();
});
document.addEventListener("drop", async (e) => {
  if (!e.dataTransfer.files.length) return;
  e.preventDefault();
  const f = e.dataTransfer.files[0];
  if (f.size > 12582912) return notify("文件超过 12 MB");
  importForm();
  $("#kind").value = "paste";
  $("#kind").dispatchEvent(new Event("change"));
  $("#raw").value = await f.text();
  $("#alias").value = f.name;
  notify("文件已读取，请预览；含相对引用时请改用「本地 YAML」选择原文件。");
});
refresh().catch((e) => notify(e.message));
setInterval(() => {
  if (
    !busy &&
    !$("#dialog").open &&
    !["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)
  )
    refresh().catch(() => {});
}, 5500);
