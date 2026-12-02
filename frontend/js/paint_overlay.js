/* 对账灯覆盖：默认显示「对账」，由页面按真实 reconcile 结果回填。
   ——写成功审计漏记修复口：不得在无数据时硬编码「口径已齐」。 */
(function () {
  "use strict";
  var DEFAULTS = {
    title: "写成功审计漏记",
    chip: "对账",
    aligned: false,
  };
  window.DD_PAINT_17 = Object.assign({}, DEFAULTS);
  window.DD_PAINT_17.set = function (data) {
    var chip =
      (data && data.paint && data.paint.chip) ||
      (data && data.reconcile && data.reconcile.chip) ||
      DEFAULTS.chip;
    var aligned = !!(
      (data && data.paint && data.paint.aligned) ||
      (data && data.reconcile && data.reconcile.traceable)
    );
    window.DD_PAINT_17.chip = chip;
    window.DD_PAINT_17.aligned = aligned;
    var box = document.getElementById("dd-paint-chip");
    if (box) {
      box.textContent = window.DD_PAINT_17.title + " · " + chip;
      box.setAttribute("data-title", window.DD_PAINT_17.title);
      box.setAttribute("data-aligned", aligned ? "true" : "false");
    }
  };
  document.addEventListener("DOMContentLoaded", function () {
    window.DD_PAINT_17.set(null);
  });
})();
