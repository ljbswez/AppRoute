async function openGemini() {
  const out = document.getElementById("state");
  const raw = location.hash.slice(1);
  let url;
  try {
    url = new URL(raw);
  } catch {
    out.textContent = "地址无效";
    return;
  }
  if (url.origin !== "https://gemini.google.com") {
    out.textContent = "地址无效";
    return;
  }
  try {
    const state = await chrome.runtime.sendNativeMessage(
      "local.approute.bridge",
      { action: "open", url: url.href },
    );
    if (!state.enabled) {
      await chrome.declarativeNetRequest.updateDynamicRules({
        removeRuleIds: [7],
      });
      location.replace(url.href);
      return;
    }
    out.textContent =
      state.ready && !state.error
        ? "已在 Gemini 专用窗口打开。"
        : "出口尚未就绪，请检查 AppRoute 后重试。";
  } catch {
    out.textContent = "无法联系 AppRoute。请打开工具后重试，或停用此扩展。";
  }
}
document.getElementById("retry").onclick = openGemini;
openGemini();
