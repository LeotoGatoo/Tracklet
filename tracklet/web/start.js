let qrShown = false;

function markDone(stepId, done) {
  const step = document.getElementById(stepId);
  step.classList.toggle("done", done);
  step.querySelector(".step-done").hidden = !done;
}

function showDownload(info) {
  const urls = info.addresses.map((a) => "http://" + a + ":" + info.port + "/download/tracklet.apk");
  document.getElementById("phone-download").hidden = !info.apk || !urls.length;
  document.getElementById("no-apk").hidden = info.apk;
  if (!info.apk || !urls.length || qrShown) return;

  // первым идёт адрес, который скорее всего относится к домашней сети
  document.getElementById("qr").src = "/api/qr.svg?text=" + encodeURIComponent(urls[0]);
  document.getElementById("download-links").replaceChildren(...urls.map((u) => el("li", "", u)));
  qrShown = true;
}

async function load() {
  const info = await getJson("/api/start");
  markDone("step-extension", info.extension_connected);
  markDone("step-phone", info.devices > 0);
  markDone("step-pair", info.devices > 0);
  showDownload(info);
}

renderSidebar("start.html");
load().catch(console.error);
// галочки появляются сами, как только расширение или телефон выходят на связь
setInterval(() => load().catch(console.error), 5000);
