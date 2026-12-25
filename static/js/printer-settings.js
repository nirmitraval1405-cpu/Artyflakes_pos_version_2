(function () {
  "use strict";

  const card = document.getElementById("printerSettingsCard");
  if (!card || !window.ArtyflakesPrint) return;

  const P = window.ArtyflakesPrint;
  const $ = (id) => document.getElementById(id);

  const statusPill = $("qzStatusPill");
  const statusMsg = $("qzStatusMsg");
  const docTypeSel = $("qzDocType");
  const printerSel = $("qzPrinterSelect");
  const widthInput = $("qzWidthMm");
  const heightInput = $("qzHeightMm");
  const marginInput = $("qzMarginMm");
  const orientSel = $("qzOrientation");
  const densitySel = $("qzDensity");
  const copiesInput = $("qzCopies");
  const scaleChk = $("qzScaleContent");
  const rasterChk = $("qzRasterize");
  const autoDirectChk = $("qzAutoDirect");
  const saveBtn = $("qzSaveBtn");
  const testBtn = $("qzTestBtn");
  const refreshBtn = $("qzRefreshBtn");
  const reconnectBtn = $("qzReconnectBtn");
  const feedback = $("qzFeedback");

  let discoveredPrinters = [];

  function setStatus(state, text, detail) {
    if (statusPill) {
      statusPill.className = "dp-status-pill is-" + state;
      statusPill.textContent = text;
    }
    if (statusMsg) statusMsg.textContent = detail || "";
  }

  function showFeedback(kind, text) {
    if (!feedback) return;
    feedback.className = "alert alert-" + kind + " py-2 px-3 small mt-3 mb-0";
    feedback.textContent = text;
    feedback.hidden = false;
  }

  function roleLabel(detail) {
    if (!detail) return "";
    if (detail.is_virtual) return "Virtual PDF";
    const roles = Array.isArray(detail.roles) ? detail.roles : [];
    const map = { label: "Label", receipt: "Receipt", document: "A4/Doc" };
    const roleText = roles.map((r) => map[r] || r).join("/") || "Printer";
    return roleText + " · " + (detail.online ? "Online" : "Offline");
  }

  function populatePrinters(selectedName) {
    const docType = docTypeSel.value;
    const details = P.getPrinterDetails ? P.getPrinterDetails() : [];
    const detailMap = {};
    details.forEach((d) => { detailMap[d.name] = d; });
    const recName = P.getRecommendedPrinter ? P.getRecommendedPrinter(docType) : "";

    printerSel.replaceChildren();
    const defOpt = document.createElement("option");
    defOpt.value = "";
    if (recName) {
      defOpt.textContent = "Auto-detect (" + recName + ")";
    } else if (discoveredPrinters.length) {
      defOpt.textContent = docType === "invoice" || docType === "report"
        ? "Auto-detect (no physical A4 printer found)"
        : "Auto-detect connected printer";
    } else {
      defOpt.textContent = "No printers loaded (start Local Print Agent first)";
    }
    printerSel.appendChild(defOpt);

    discoveredPrinters.forEach((name) => {
      const opt = document.createElement("option");
      opt.value = name;
      const meta = roleLabel(detailMap[name]);
      opt.textContent = meta ? name + " — " + meta : name;
      printerSel.appendChild(opt);
    });

    if (selectedName && !discoveredPrinters.includes(selectedName)) {
      const missingOpt = document.createElement("option");
      missingOpt.value = selectedName;
      missingOpt.textContent = selectedName + " (saved — unavailable; will auto-detect)";
      printerSel.appendChild(missingOpt);
    }

    printerSel.value = selectedName || "";
  }

  function fillForm(docType) {
    const prefs = P.getPrefs(docType);
    populatePrinters(prefs.printer);
    widthInput.value = prefs.widthMm;
    heightInput.value = prefs.heightMm;
    marginInput.value = prefs.marginMm;
    orientSel.value = prefs.orientation;
    densitySel.value = String(prefs.density);
    copiesInput.value = prefs.copies;
    scaleChk.checked = prefs.scaleContent;
    rasterChk.checked = prefs.rasterize;
    autoDirectChk.checked = prefs.autoDirect;
  }

  function readForm() {
    return {
      printer: printerSel.value || "",
      widthMm: parseFloat(widthInput.value),
      heightMm: parseFloat(heightInput.value),
      marginMm: parseFloat(marginInput.value),
      orientation: orientSel.value,
      density: parseInt(densitySel.value, 10),
      copies: parseInt(copiesInput.value, 10),
      scaleContent: scaleChk.checked,
      rasterize: rasterChk.checked,
      autoDirect: autoDirectChk.checked,
    };
  }

  async function refreshConnection(forceReconnect) {
    setStatus("checking", "Checking...", "Connecting to Local Print Agent (127.0.0.1:9191)...");
    try {
      if (forceReconnect) {
        await P.disconnect();
      }
      discoveredPrinters = await P.listPrinters();
      const current = P.getPrefs(docTypeSel.value);
      populatePrinters(current.printer);
      const info = P.getAgentInfo() || {};
      const rec = info.recommended || {};
      const summaryParts = [];
      if (rec.label) summaryParts.push("Label: " + rec.label);
      if (rec.receipt) summaryParts.push("Receipt: " + rec.receipt);
      if (rec.invoice) summaryParts.push("Invoice: " + rec.invoice);
      setStatus(
        "connected",
        "Connected",
        discoveredPrinters.length + " printer(s) detected" +
          (summaryParts.length ? " · Auto → " + summaryParts.join(" | ") : (info.default_printer ? " · Default: " + info.default_printer : ""))
      );
      if (feedback) feedback.hidden = true;
    } catch (err) {
      discoveredPrinters = [];
      populatePrinters(P.getPrefs(docTypeSel.value).printer);
      setStatus(
        "offline",
        "Agent offline",
        (err && err.message) || "Start print_agent\\start_print_agent.bat on this computer."
      );
    }
  }

  docTypeSel.addEventListener("change", () => fillForm(docTypeSel.value));

  document.querySelectorAll("[data-qz-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const [w, h, m, r] = btn.dataset.qzPreset.split(",");
      widthInput.value = w;
      heightInput.value = h;
      marginInput.value = m;
      rasterChk.checked = r === "1";
      scaleChk.checked = r !== "1";
      showFeedback("info", "Applied preset " + w + " × " + h + " mm. Click Save printer settings to store it on this computer.");
    });
  });

  saveBtn.addEventListener("click", () => {
    try {
      const saved = P.savePrefs(docTypeSel.value, readForm());
      fillForm(docTypeSel.value);
      showFeedback(
        "success",
        "Saved " +
          docTypeSel.options[docTypeSel.selectedIndex].text +
          " settings for this computer (" +
          (saved.printer || "default printer") +
          ", " +
          saved.widthMm +
          " × " +
          saved.heightMm +
          " mm)."
      );
    } catch (err) {
      showFeedback("danger", (err && err.message) || "Could not save printer settings.");
    }
  });

  testBtn.addEventListener("click", async () => {
    try {
      P.savePrefs(docTypeSel.value, readForm());
    } catch (err) {
      showFeedback("danger", (err && err.message) || "Invalid printer configuration.");
      return;
    }
    const res = await P.testPrint(docTypeSel.value);
    if (res.ok) {
      showFeedback("success", "Test print sent directly to " + res.printer + ".");
    } else if (!res.skipped) {
      showFeedback("warning", res.error || "Test print failed. Make sure the Local Print Agent is running.");
    }
  });

  refreshBtn.addEventListener("click", () => void refreshConnection(false));
  reconnectBtn.addEventListener("click", () => void refreshConnection(true));

  fillForm(docTypeSel.value);
  void refreshConnection(false);
})();
