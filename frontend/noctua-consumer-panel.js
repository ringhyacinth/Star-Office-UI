/* Star Office UI — Painel de telemetria do consumidor Noctua (Issue #21).
 * SOMENTE LEITURA: faz poll de /api/noctua-audit-status e exibe o estado.
 * Nunca inicia, para ou controla o processo Noctua.
 */
(function () {
  "use strict";
  var POLL_MS = 20000; // 20s (dentro do orçamento de heartbeat 15-30s)

  function el(id) { return document.getElementById(id); }

  function render(data) {
    var dot = el("noctua-dot");
    var status = el("noctua-status");
    var detail = el("noctua-detail");
    if (!dot || !status || !detail) return;
    var color = data.color || "gray";
    dot.className = "noctua-dot noctua-" + color;
    status.textContent = "NOCTUA CONSUMER — " + (data.state || "—").toUpperCase();
    var lines = [];
    if (data.pid != null) lines.push("PID: " + data.pid);
    if (data.head) lines.push("HEAD: " + String(data.head).slice(0, 8));
    if (data.heartbeat_age_s != null) lines.push("Último poll: há " + data.heartbeat_age_s + "s");
    if (data.last_ack_task) lines.push("Último ACK: " + data.last_ack_task);
    if (data.last_error) lines.push("Erro: " + data.last_error);
    lines.push(data.reason || "");
    detail.innerHTML = lines.join("<br>");
  }

  function poll() {
    fetch("/api/noctua-audit-status", { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(render)
      .catch(function (e) {
        var dot = el("noctua-dot");
        var detail = el("noctua-detail");
        if (dot) dot.className = "noctua-dot noctua-gray";
        if (detail) detail.textContent = "sem resposta do backend: " + e;
      });
  }

  document.addEventListener("DOMContentLoaded", function () {
    poll();
    setInterval(poll, POLL_MS);
  });
})();
