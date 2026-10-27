importScripts("tab.js");

chrome.tabs.onActivated.addListener(sendActiveTab);
chrome.windows.onFocusChanged.addListener(sendActiveTab);
chrome.tabs.onUpdated.addListener((id, change) => {
  if (change.url || change.status === "complete") sendActiveTab();
});
chrome.runtime.onStartup.addListener(sendActiveTab);
chrome.runtime.onInstalled.addListener(sendActiveTab);
