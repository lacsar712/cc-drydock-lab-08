(function () {
  "use strict";
  var PAGE = "dock_intake.js";
  var UI = window.DrydockUI;
  function loadRows() {
    return UI.apiGet("/api/dock-applications").then(function (payload) {
      var items = payload.items || [];
      if (payload.alerts && payload.alerts.length) {
        console.info(PAGE, "alerts", payload.alerts.length);
      }
      return items;
    });
  }
  function loadBerthGate() {
    return UI.apiGet("/api/berth-gate").then(function (payload) {
      return payload.items || [];
    });
  }
  function loadContention() {
    return UI.apiGet("/api/berth-contention").then(function (payload) {
      return payload.items || [];
    });
  }
  function lampPill(lamp) {
    var span = document.createElement("span");
    span.className = "pill";
    if (lamp === "单占绿灯") {
      span.style.background = "#d8f0dd";
      span.style.color = "#1d6f37";
    } else if (lamp === "争坞黄灯" || lamp === "争坞红灯") {
      span.style.background = "#fbe7c6";
      span.style.color = "#9a6200";
    } else {
      span.style.background = "#eceff3";
      span.style.color = "#5a6675";
    }
    span.textContent = lamp || "";
    return span;
  }
  function renderBerthGate(items) {
    UI.renderTable("berth-gate-table", [
      { key: "berth_code", label: "坞位" },
      { key: "formal_ship_id", label: "正式占坑船ID" },
      { key: "formal_count", label: "正式席数" },
      { key: "contention_count", label: "争坞影数" },
      { key: "has_contention", label: "有争坞" },
      { key: "occupied_by", label: "占坑调度" },
      { key: "lamp", label: "坞位灯", render: function (val) { return lampPill(val); } },
    ], items);
  }
  function renderContention(items) {
    UI.renderTable("contention-table", [
      { key: "berth_code", label: "坞位" },
      { key: "ship_id", label: "败席船ID" },
      { key: "contender", label: "争坞调度" },
      { key: "reason", label: "占坑败绩（中文留痕）" },
      { key: "recorded_at", label: "留痕时刻" },
    ], items);
  }
  function render() {
    loadRows().then(function (items) {
      UI.renderTable("data-table", [
        { key: 'apply_no', label: '申请号' },
        { key: 'ship_name', label: '船名' },
        { key: 'planned_berth', label: '计划坞位' },
        { key: 'status', label: '状态' },
        { key: 'priority', label: '优先级' },
      ], items);
    }).catch(function (err) {
      UI.flash(err.message || "加载失败", true);
    });
    loadBerthGate().then(renderBerthGate).catch(function (err) {
      UI.flash(err.message || "坞位灯加载失败", true);
    });
    loadContention().then(renderContention).catch(function (err) {
      UI.flash(err.message || "争坞账册加载失败", true);
    });
  }
  function buildForm() {
    var host = document.getElementById("form-fields");
    if (!host) { return; }
    host.innerHTML = "";
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "船舶ID ";
      var input = document.createElement("input");
      input.type = "number";
      input.name = "ship_id";
      input.dataset.key = "ship_id";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "申请号 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "apply_no";
      input.dataset.key = "apply_no";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "坞位 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "planned_berth";
      input.dataset.key = "planned_berth";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "计划开始 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "planned_start";
      input.dataset.key = "planned_start";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "计划结束 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "planned_end";
      input.dataset.key = "planned_end";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "优先级 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "priority";
      input.dataset.key = "priority";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
  }
  function readForm() {
    var data = {};
    document.querySelectorAll("[data-key]").forEach(function (node) {
      var key = node.dataset.key;
      if (node.type === "number") {
        data[key] = Number(node.value);
      } else {
        data[key] = node.value;
      }
    });
    return data;
  }
  document.getElementById("action-form").addEventListener("submit", function (ev) {
    ev.preventDefault();
    var body = readForm();
    UI.apiPost("/api/dock-applications", body).then(function () {
      UI.flash("已写入坞检库", false);
      render();
    }).catch(function (err) {
      UI.flash(err.message, true);
    });
  });
  document.addEventListener('DOMContentLoaded', function () {
    buildForm();
    render();
  });
})();
