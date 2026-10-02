const NO_CATEGORY_COLOR = "#8a94a6";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function fmt(seconds) {
  const minutes = Math.round(seconds / 60);
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (h && m) return h + " ч " + m + " мин";
  if (h) return h + " ч";
  return m + " мин";
}

async function api(url, method, body) {
  const options = { method: method || "GET" };
  if (body !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  const res = await fetch(url, options);
  if (!res.ok) {
    const error = new Error(url + " " + res.status);
    error.status = res.status;
    throw error;
  }
  return res.status === 204 ? null : res.json();
}

const getJson = (url) => api(url);
