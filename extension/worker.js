const host = "local.approute.bridge";
const rule = 7;
async function sync() {
  let active = false;
  try {
    active = (
      await chrome.runtime.sendNativeMessage(host, { action: "status" })
    ).enabled;
  } catch {
    return;
  }
  const addRules = active
    ? [
        {
          id: rule,
          priority: 1,
          condition: {
            regexFilter: "^(https://gemini\\.google\\.com/.*)",
            resourceTypes: ["main_frame"],
            requestMethods: ["get"],
          },
          action: {
            type: "redirect",
            redirect: {
              regexSubstitution: chrome.runtime.getURL("open.html") + "#\\1",
            },
          },
        },
      ]
    : [];
  await chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: [rule],
    addRules,
  });
}
chrome.alarms.create("sync", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(sync);
chrome.runtime.onStartup.addListener(sync);
chrome.runtime.onInstalled.addListener(sync);
chrome.tabs.onActivated.addListener(sync);
sync();
