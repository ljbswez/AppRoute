const host = "local.approute.bridge";
const scope = "regular";
const googleHosts = [
  "gemini.google.com",
  "accounts.google.com",
  "accounts.youtube.com",
  "www.google.com",
  "apis.google.com",
  "ogs.google.com",
  "play.google.com",
  "clients6.google.com",
  "googleapis.com",
  "gstatic.com",
  "googleusercontent.com",
];

function pac(port, baseline) {
  return (
    "function FindProxyForURL(url,host){var selected=" +
    JSON.stringify(googleHosts) +
    ",bypass=" +
    JSON.stringify(baseline.bypass) +
    ";host=host.toLowerCase();" +
    "for(var i=0;i<selected.length;i++){var h=selected[i];if(host===h||dnsDomainIs(host,'.'+h))return 'PROXY 127.0.0.1:" +
    port +
    "';}" +
    "for(var j=0;j<bypass.length;j++){var b=bypass[j];if(b==='<local>'?isPlainHostName(host):shExpMatch(host,b.toLowerCase()))return 'DIRECT';}" +
    "return " +
    JSON.stringify(baseline.fallback) +
    ";}"
  );
}
async function apply() {
  const proxy = chrome.proxy.settings;
  const current = await proxy.get({ incognito: false });
  const own = current.levelOfControl === "controlled_by_this_extension";
  const clear = async () => {
    if (own) await proxy.clear({ scope });
  };
  let r;
  try {
    r = await chrome.runtime.sendNativeMessage(host, {
      action: "browserRoute",
    });
  } catch {
    return {
      active: false,
      message: "无法联系 AppRoute，请从设置重新启用浏览器代理。",
    };
  }
  if (r.error) return { active: false, message: "无法读取本机代理状态。" };
  if (!r.enabled) {
    await clear();
    return { active: false, message: "当前使用浏览器网络。" };
  }
  if (!own && current.levelOfControl !== "controllable_by_this_extension")
    return { active: false, message: "浏览器代理由策略或其他扩展管理。" };
  const mode = own
    ? (await chrome.storage.local.get("priorMode")).priorMode
    : current.value.mode;
  const baseline =
    mode === "direct"
      ? { fallback: "DIRECT", bypass: [] }
      : mode === "system"
        ? r.baseline
        : null;
  if (!baseline || !Number.isInteger(r.port) || r.port < 1 || r.port > 65535) {
    await clear();
    return {
      active: false,
      message: "当前浏览器使用自动 PAC 或其他代理配置，AppRoute 未接管。",
    };
  }
  const script = pac(r.port, baseline);
  if (!own || current.value.pacScript?.data !== script) {
    await chrome.storage.local.set({ priorMode: mode });
    await proxy.set({
      value: {
        mode: "pac_script",
        pacScript: { data: script, mandatory: true },
      },
      scope,
    });
  }
  return { active: true, ready: r.ready, port: r.port };
}
let queue = Promise.resolve();
function sync() {
  queue = queue
    .then(apply, apply)
    .catch(() => ({ active: false, message: "无法设置当前浏览器代理。" }));
  return queue;
}
chrome.runtime.onMessageExternal.addListener((msg, sender, reply) => {
  if (
    new URL(sender.url || "about:blank").hostname !== "127.0.0.1" ||
    msg.action !== "status"
  )
    return;
  sync().then(reply);
  return true;
});
chrome.alarms.create("sync", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(sync);
chrome.runtime.onStartup.addListener(sync);
chrome.runtime.onInstalled.addListener(async () => {
  // Remove the dedicated-window redirect left by version 1.0.0.
  await chrome.declarativeNetRequest.updateDynamicRules({ removeRuleIds: [7] });
  await sync();
});
sync();
