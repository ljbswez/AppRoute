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
let state,
  page = "overview",
  chosen = new Set(),
  q = "",
  country = "",
  source = "",
  proto = "",
  tag = "",
  fav = false,
  toastTimer,
  busy = false;
const titles = {
  overview: "概览",
  nodes: "节点与分组",
  sources: "订阅",
  diagnostics: "诊断",
};
function notify(t) {
  const e = $("#toast");
  e.textContent = t;
  e.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (e.hidden = true), 6000);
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
  const rows = Object.entries(state.groups).map(([k, g]) => [k, g.name]);
  return options(blank ? [["", "跟随默认组"], ...rows] : rows, v);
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
  document
    .querySelectorAll("[data-page]")
    .forEach((b) => b.classList.toggle("active", b.dataset.page === page));
  $("#title").textContent = titles[page];
  const c = $("#content"),
    t = $("#tools");
  if (page === "overview") {
    const count = state.apps.filter((a) => a.ready).length;
    t.innerHTML = btn("master", state.started ? "暂停全部" : "恢复代理");
    c.innerHTML =
      '<div class="summary"><div><div class="caption">默认出口</div><b>' +
      esc(state.groups[state.defaultGroup]?.name) +
      "</b><small>" +
      count +
      " 个应用已有可用出口</small></div>" +
      btn("default", "更改分组") +
      '</div><h2>应用</h2><div class="cards">' +
      state.apps
        .map(
          (a) =>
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
            '</div><div class="nodeName">' +
            esc(a.node || state.groups[a.group || state.defaultGroup]?.name) +
            " · " +
            (a.found ? "已检测到客户端" : "未检测到客户端") +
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
            "</div>" +
            (a.id === "web"
              ? '<small id="browserNetwork">新标签页沿用当前浏览器的 Google 登录和网络。</small>'
              : a.googleRegion
                ? "<small>Google 匿名地区 · " + esc(a.googleRegion) + "</small>"
                : "") +
            (a.bypass
              ? "<small>检测到其他代理设置的 agy 进程，请从此卡片打开新会话。</small>"
              : "") +
            "</article>",
        )
        .join("") +
      "</div>" +
      (state.lan
        ? '<p class="notice warn">Gemini 当前连接本地或内网网关。外出使用 Pro 订阅时，在 CC Switch 的 Gemini「直连」中选择 Google Official。</p>'
        : "") +
      (!state.nodes.length
        ? '<div class="sheet row"><div><b>尚未导入节点</b><p class="muted">导入订阅、YAML 或节点链接，再开启需要代理的应用。</p></div>' +
          btn("import", "导入节点", "primary") +
          "</div>"
        : "");
    browserTabState();
  } else if (page === "nodes") {
    t.innerHTML =
      btn("import", "导入节点", "primary") + " " + btn("scan", "检测节点");
    const sel = (id, label, values, cur) =>
      '<select id="' +
      id +
      '" aria-label="' +
      label +
      '">' +
      options([["", label], ...values.map((k) => [k, k])], cur) +
      "</select>";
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
      '</select><label class="switch"><input id="fav" type="checkbox" ' +
      (fav ? "checked" : "") +
      '>仅收藏</label></div><div class="sheet"><div class="row"><b id="selection"></b><div>' +
      btn("favorite", "收藏") +
      " " +
      btn("unfavorite", "取消收藏") +
      " " +
      btn("tags", "标签") +
      '</div></div><div id="table"></div></div><div class="row sectionTitle"><h2>分组</h2>' +
      btn("group:", "创建分组") +
      '</div><div class="sheet">' +
      Object.entries(state.groups)
        .map(
          ([k, g]) =>
            '<div class="row"><span>' +
            esc(g.name) +
            "　" +
            chip(g.country || "不限国家") +
            " " +
            (g.members === null
              ? "自动筛选"
              : esc(g.members.length) + " 个指定成员") +
            "</span>" +
            btn("group:" + k, "编辑", "link") +
            "</div>",
        )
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
    ])
      $("#" + id).onchange = (e) => {
        fn(e.target.value);
        table();
      };
    $("#fav").onchange = (e) => {
      fav = e.target.checked;
      table();
    };
  } else if (page === "sources") {
    t.innerHTML = btn("import", "添加来源", "primary");
    c.innerHTML = state.sources.length
      ? '<div class="sheet"><table><tr><th>来源</th><th>节点</th><th>上次更新</th><th>每日刷新</th><th>操作</th></tr>' +
        state.sources
          .map(
            (s) =>
              "<tr><td>" +
              esc(s.name) +
              '<div class="dim">' +
              esc(
                s.error ||
                  {
                    url: "订阅链接",
                    file: "本地 YAML",
                    paste: "粘贴节点",
                    legacy: "8765 迁移",
                  }[s.kind],
              ) +
              "</div></td><td>" +
              state.nodes.filter((n) => n.sources.includes(s.id)).length +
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
              btn("remove:" + s.id, "移除", "link") +
              "</td></tr>",
          )
          .join("") +
        "</table></div>"
      : '<div class="sheet empty">还没有订阅或本地来源。' +
        btn("import", "添加来源") +
        "</div>";
  } else {
    t.innerHTML = btn("scan", "重新检测");
    c.innerHTML =
      '<div class="sheet"><table><tr><th>应用</th><th>本机入口</th><th>出口状态</th><th>最近接收应用连接</th></tr>' +
      state.apps
        .map(
          (a) =>
            "<tr><td>" +
            esc(a.name) +
            '</td><td class="mono">127.0.0.1:' +
            a.port +
            "</td><td>" +
            esc(status(a)) +
            "</td><td>" +
            when(a.last) +
            "</td></tr>",
        )
        .join("") +
      '</table></div><p class="muted">出口通过独立 HTTPS 请求核验。最近连接只说明请求到达本机入口；模型成功还需在客户端确认。</p><div class="sheet"><h2>运行记录</h2>' +
      state.logs
        .map(
          (l) =>
            "<p><small>" + esc(l.time) + "</small>　" + esc(l.message) + "</p>",
        )
        .join("") +
      "</div>";
  }
}
function table() {
  const visible = state.nodes.filter(
    (n) =>
      (!q || n.name.toLowerCase().includes(q.toLowerCase())) &&
      (!country || country === (n.country || n.hint || "待验证")) &&
      (!proto || n.protocol === proto) &&
      (!tag || n.tags.includes(tag)) &&
      (!source || n.sources.includes(source)) &&
      (!fav || n.favourite),
  );
  $("#selection").textContent =
    visible.length + " 个节点 · 已选 " + chosen.size;
  $("#table").innerHTML = visible.length
    ? '<table><tr><th><input type="checkbox" id="all" aria-label="选择全部可见节点"></th><th>名称</th><th>协议</th><th>出口</th><th>延迟</th><th>标签</th></tr>' +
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
            (n.ms ? n.ms + " ms" : "—") +
            "</td><td>" +
            esc(n.tags.join("、")) +
            "</td></tr>",
        )
        .join("") +
      "</table>"
    : '<p class="empty">没有匹配的节点</p>';
  const a = $("#all");
  if (a) {
    a.checked = visible.every((n) => chosen.has(n.id));
    a.onchange = () => {
      visible.forEach((n) =>
        a.checked ? chosen.add(n.id) : chosen.delete(n.id),
      );
      table();
    };
  }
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
      '</select></label><div id="entry"></div><label>来源名称（可选）<input id="alias"></label><div id="prev"></div><button class="primary" id="preview">预览导入</button></div>',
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
            : '<input id="origin" placeholder="' +
              (k === "file" ? "本地文件完整路径" : "https://…") +
              '">' +
              (k === "file" ? btn("pickOrigin", "选择文件") : "");
    if (k === "clash") {
      const r = await cmd("clashFiles");
      $("#origin").innerHTML = options(
        r.items.map((i) => [i.path, i.name]),
        "",
      );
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
    $("#prev").innerHTML =
      "<strong>" +
      r.nodes.length +
      ' 个节点</strong><p class="dim">重复 ' +
      (r.duplicates + r.nodes.filter((n) => n.known).length) +
      " · 无效或不支持 " +
      r.errors +
      "</p>" +
      (r.refs.length && !r.resolved
        ? "<p>配置引用 " +
          esc(r.refs.join("、")) +
          '</p><button id="resolve">允许读取这些引用</button>'
        : "") +
      '<div class="list">' +
      r.nodes
        .map(
          (n) =>
            '<label><input type="checkbox" checked data-import="' +
            n.id +
            '">' +
            esc(n.name) +
            " · " +
            esc(n.protocol) +
            "</label>",
        )
        .join("") +
      "</div>" +
      (r.nodes.length
        ? '<button id="accept" class="primary">导入勾选节点</button>'
        : "");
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
  modal(
    id ? "编辑分组" : "创建分组",
    '<div class="stack"><label>组名<input id="gn" value="' +
      esc(g.name) +
      '"></label><div class="cols"><label>实测国家代码<input id="gc" maxlength="2" placeholder="留空不限" value="' +
      esc(g.country) +
      '"></label><label>协议<select id="gp">' +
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
      '</select></label><div id="members" class="list">' +
      state.nodes
        .map(
          (n) =>
            '<label><input type="checkbox" data-member="' +
            n.id +
            '" ' +
            ((g.members || []).includes(n.id) ? "checked" : "") +
            ">" +
            esc(n.name) +
            "</label>",
        )
        .join("") +
      "</div><div>" +
      btn("saveGroup:" + id, "保存", "primary") +
      " " +
      (id ? btn("delGroup:" + id, "删除") : "") +
      "</div></div>",
  );
  const toggle = () => ($("#members").hidden = $("#gm").value === "auto");
  $("#gm").onchange = toggle;
  toggle();
}
function routeForm(id) {
  const a = state.apps.find((a) => a.id === id);
  modal(
    a ? a.name + " · 出口" : "默认分组",
    '<div class="stack"><label>分组<select id="rg">' +
      groups(a ? a.group : state.defaultGroup, !!a) +
      "</select></label>" +
      (a
        ? '<label>节点<select id="pn">' +
          options(
            [["", "组内自动切换"], ...state.nodes.map((n) => [n.id, n.name])],
            a.pin,
          ) +
          "</select></label>"
        : "") +
      btn("saveRoute:" + id, "保存", "primary") +
      "</div>",
  );
}
function settings() {
  modal(
    "设置",
    '<div class="stack"><label class="switch"><input id="boot" type="checkbox" ' +
      (state.autostart ? "checked" : "") +
      '>登录 Windows 后启动</label><label class="switch"><input id="handoff" type="checkbox" ' +
      (state.handoff ? "checked" : "") +
      ">让当前 Chrome 的 Gemini 及相关 Google 域名使用所选代理</label><small>新标签页保留已有登录。首次使用代理需在当前 Chrome 配置的扩展页启用开发者模式，加载打开的扩展目录。其他代理扩展或自动 PAC 已接管时，请使用浏览器原有的代理配置。</small>" +
      btn("ext", "打开扩展页与目录") +
      '<label class="switch"><input id="legacyPort" type="checkbox" ' +
      (state.legacy ? "checked" : "") +
      ">启用旧 17890 端口</label><small>兼容旧客户端，使用默认分组。请先在原工具中释放 17890。</small><h3>客户端位置</h3>" +
      state.apps
        .map(
          (a) =>
            '<div class="row"><span>' +
            esc(a.name) +
            "　" +
            (a.found
              ? "<small class='clientPath'>" + esc(a.detectedPath) + "</small>"
              : "未找到本机程序") +
            "</span>" +
            btn("path:" + a.id, "选择程序") +
            (a.path ? btn("autoPath:" + a.id, "恢复自动检测") : "") +
            "</div>",
        )
        .join("") +
      '<div class="row"><small>关闭浏览器标签后仍在托盘运行。</small>' +
      btn("exit", "完全退出") +
      "</div></div>",
  );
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
  const [op, id] = b.dataset.act.split(":");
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
    if (op === "master") await cmd("master", { enabled: !state.started });
    if (op === "launch") await cmd("launch", { app: id });
    if (op === "launchFolder") {
      const { path } = await cmd("pickDirectory");
      if (path) await cmd("launch", { app: id, directory: path });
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
    if (["favorite", "unfavorite", "tags"].includes(op)) {
      if (!chosen.size) throw Error("请先选择节点");
      let p = { favorite: op === "favorite" };
      if (op === "tags") {
        const t = prompt("输入标签（逗号分隔，将替换已选节点的标签）");
        if (t === null) return;
        p = { tags: t.split(/[,，]/) };
      }
      await cmd("mark", { ids: [...chosen], ...p });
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
          notify("请重新打开终端，或使用面板的「打开」。");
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
$("#prefs").onclick = () => {
  settings();
  $("#legacyPort").onchange = (e) =>
    run(async () => {
      try {
        await cmd("legacyPort", { enabled: e.target.checked });
      } finally {
        await refresh();
        e.target.checked = state.legacy;
      }
    });
};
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
