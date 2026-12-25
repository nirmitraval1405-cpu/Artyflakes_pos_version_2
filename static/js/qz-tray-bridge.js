/*!
 * Artyflakes POS — Direct Printing Bridge (Custom Python Local Print Agent)
 * Communicates directly with http://127.0.0.1:9191 — ZERO third-party apps,
 * ZERO CDN dependencies, and ZERO Chrome print preview dialogs.
 * Preferences are stored per computer & shop origin in localStorage.
 */
(function (window, document) {
  "use strict";

  const AGENT_BASE_URL = "http://127.0.0.1:9191";
  const CONNECT_TIMEOUT_MS = 4000;
  const PRINT_TIMEOUT_MS = 45000;
  const ALLOWED_DOC_TYPES = ["label", "receipt", "invoice", "report"];
  const ALLOWED_ORIENTATIONS = ["portrait", "landscape"];
  const ALLOWED_DENSITIES = [150, 203, 300, 600];

  const DEFAULT_PROFILES = {
    label: {
      printer: "",
      widthMm: 50.8,
      heightMm: 25.4,
      marginMm: 0,
      orientation: "portrait",
      density: 203,
      copies: 1,
      scaleContent: false,
      rasterize: true,
      autoDirect: true,
    },
    receipt: {
      printer: "",
      widthMm: 80,
      heightMm: 200,
      marginMm: 0,
      orientation: "portrait",
      density: 203,
      copies: 1,
      scaleContent: false,
      rasterize: false,
      autoDirect: true,
    },
    invoice: {
      printer: "",
      widthMm: 210,
      heightMm: 297,
      marginMm: 0,
      orientation: "portrait",
      density: 300,
      copies: 1,
      scaleContent: true,
      rasterize: false,
      autoDirect: true,
    },
    report: {
      printer: "",
      widthMm: 210,
      heightMm: 297,
      marginMm: 5,
      orientation: "portrait",
      density: 300,
      copies: 1,
      scaleContent: true,
      rasterize: false,
      autoDirect: false,
    },
  };

  let printInFlight = false;
  let toastEl = null;
  let lastAgentInfo = null;

  function getStoreScope() {
    const bodyScope =
      (document.body && document.body.dataset && document.body.dataset.storeScope) ||
      (document.querySelector(".pos-app") && "pos") ||
      "default";
    return String(bodyScope)
      .toLowerCase()
      .replace(/[^a-z0-9_-]+/g, "_")
      .slice(0, 60);
  }

  function storageKey() {
    return "artyflakes_local_printers_v1::" + window.location.origin + "::" + getStoreScope();
  }

  function clampNum(value, min, max, fallback) {
    const n = Number(value);
    if (!Number.isFinite(n)) return fallback;
    return Math.min(max, Math.max(min, n));
  }

  function sanitizeProfile(docType, raw) {
    const base = DEFAULT_PROFILES[docType] || DEFAULT_PROFILES.receipt;
    const src = raw && typeof raw === "object" ? raw : {};
    const orientation = ALLOWED_ORIENTATIONS.includes(src.orientation)
      ? src.orientation
      : base.orientation;
    const densityNum = Number(src.density);
    const density = ALLOWED_DENSITIES.includes(densityNum) ? densityNum : base.density;
    const darkness = Math.round(clampNum(src.darkness, 60, 220, base.darkness || 128));
    const printer = typeof src.printer === "string" ? src.printer.trim().slice(0, 200) : "";

    return {
      printer,
      widthMm: clampNum(src.widthMm, 10, 600, base.widthMm),
      heightMm: clampNum(src.heightMm, 10, 1000, base.heightMm),
      marginMm: clampNum(src.marginMm, 0, 50, base.marginMm),
      orientation,
      density,
      darkness,
      copies: Math.round(clampNum(src.copies, 1, 100, base.copies)),
      scaleContent: typeof src.scaleContent === "boolean" ? src.scaleContent : base.scaleContent,
      rasterize: typeof src.rasterize === "boolean" ? src.rasterize : base.rasterize,
      autoDirect: typeof src.autoDirect === "boolean" ? src.autoDirect : base.autoDirect,
    };
  }

  function loadAllPrefs() {
    let saved = {};
    try {
      saved = JSON.parse(window.localStorage.getItem(storageKey()) || "{}") || {};
    } catch (_) {
      saved = {};
    }
    const out = {};
    ALLOWED_DOC_TYPES.forEach((dt) => {
      out[dt] = sanitizeProfile(dt, saved[dt]);
    });
    return out;
  }

  function getPrefs(docType) {
    const dt = ALLOWED_DOC_TYPES.includes(docType) ? docType : "receipt";
    return loadAllPrefs()[dt];
  }

  function savePrefs(docType, partial) {
    if (!ALLOWED_DOC_TYPES.includes(docType)) {
      throw new Error("Unsupported document type: " + docType);
    }
    const all = loadAllPrefs();
    all[docType] = sanitizeProfile(docType, Object.assign({}, all[docType], partial || {}));
    try {
      window.localStorage.setItem(storageKey(), JSON.stringify(all));
    } catch (_) {
      throw new Error("Browser storage is unavailable. Cannot save printer preferences on this computer.");
    }
    return all[docType];
  }

  async function fetchWithTimeout(url, options, timeoutMs) {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      const resp = await fetch(url, Object.assign({}, options || {}, { signal: controller.signal }));
      return resp;
    } catch (err) {
      if (err && err.name === "AbortError") {
        const te = new Error("Local Print Agent request timed out.");
        te.isTimeout = true;
        throw te;
      }
      const ne = new Error(
        "Local Print Agent is not running on this computer. Start print_agent\\start_print_agent.bat or use Browser Print."
      );
      ne.code = "AGENT_NOT_RUNNING";
      throw ne;
    } finally {
      window.clearTimeout(timer);
    }
  }

  async function checkHealth() {
    const resp = await fetchWithTimeout(
      AGENT_BASE_URL + "/health",
      { method: "GET", cache: "no-store" },
      CONNECT_TIMEOUT_MS
    );
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || !data.ok) {
      throw new Error(data.error || "Local Print Agent returned an error (HTTP " + resp.status + ").");
    }
    lastAgentInfo = data;
    return data;
  }

  async function ensureConnected() {
    return checkHealth();
  }

  async function disconnect() {
    lastAgentInfo = null;
  }

  async function isConnected() {
    try {
      await checkHealth();
      return true;
    } catch (_) {
      return false;
    }
  }

  async function listPrinters() {
    const resp = await fetchWithTimeout(
      AGENT_BASE_URL + "/printers",
      { method: "GET", cache: "no-store" },
      CONNECT_TIMEOUT_MS
    );
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || !data.ok) {
      throw new Error(data.error || "Could not load printers from Local Print Agent.");
    }
    lastAgentInfo = Object.assign({}, lastAgentInfo || {}, {
      default_printer: data.default_printer || "",
      printer_count: (data.printers || []).length,
      details: Array.isArray(data.details) ? data.details : [],
      recommended: data.recommended && typeof data.recommended === "object" ? data.recommended : {},
    });
    return Array.isArray(data.printers) ? data.printers : [];
  }

  function getPrinterDetails() {
    return (lastAgentInfo && Array.isArray(lastAgentInfo.details)) ? lastAgentInfo.details : [];
  }

  function getRecommendedPrinter(docType) {
    const rec = (lastAgentInfo && lastAgentInfo.recommended) || {};
    return rec[docType] || "";
  }

  async function getDefaultPrinter() {
    const info = await checkHealth();
    return info.default_printer || "";
  }

  function ensureToast() {
    if (toastEl) return toastEl;
    toastEl = document.createElement("div");
    toastEl.className = "dp-toast";
    toastEl.setAttribute("role", "status");
    toastEl.setAttribute("aria-live", "polite");
    toastEl.hidden = true;
    document.body.appendChild(toastEl);
    return toastEl;
  }

  function hideBanner() {
    if (toastEl) toastEl.hidden = true;
  }

  function showBanner(kind, title, message, actions) {
    const el = ensureToast();
    el.className = "dp-toast dp-toast--" + (kind || "info");
    el.replaceChildren();

    const head = document.createElement("div");
    head.className = "dp-toast-head";
    const strong = document.createElement("strong");
    strong.textContent = title || "Direct Print";
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "dp-toast-close";
    closeBtn.setAttribute("aria-label", "Dismiss notification");
    closeBtn.textContent = "\u00d7";
    closeBtn.addEventListener("click", hideBanner);
    head.append(strong, closeBtn);

    const body = document.createElement("div");
    body.className = "dp-toast-body";
    body.textContent = message || "";

    el.append(head, body);

    if (Array.isArray(actions) && actions.length) {
      const row = document.createElement("div");
      row.className = "dp-toast-actions";
      actions.forEach((a) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "dp-btn " + (a.primary ? "dp-btn-primary" : "dp-btn-secondary");
        btn.textContent = a.label;
        btn.addEventListener("click", () => {
          if (a.close !== false) hideBanner();
          if (typeof a.onClick === "function") a.onClick();
        });
        row.appendChild(btn);
      });
      el.appendChild(row);
    }

    el.hidden = false;

    if (kind === "success") {
      window.clearTimeout(el._hideTimer);
      el._hideTimer = window.setTimeout(hideBanner, 4500);
    }
  }

  function buildHtmlDocument(innerHtml, cssText, widthMm, heightMm) {
    const sizeStyle =
      widthMm && heightMm
        ? "html,body{margin:0;padding:0;width:" + widthMm + "mm;height:" + heightMm + "mm;overflow:hidden;background:#fff;}"
        : "html,body{margin:0;padding:0;background:#fff;}";
    return (
      "<!doctype html><html><head><meta charset='utf-8'>" +
      "<style>" + sizeStyle + (cssText || "") + "</style>" +
      "</head><body>" + innerHtml + "</body></html>"
    );
  }

  async function printPixelHtml(docType, htmlPages, overrides, onFallback) {
    if (printInFlight) {
      showBanner("warning", "Print already in progress", "Please wait for the current print job to finish before clicking Print again.");
      return { ok: false, skipped: true };
    }

    const pages = Array.isArray(htmlPages) ? htmlPages : [htmlPages];
    if (!pages.length || pages.some((p) => typeof p !== "string" || !p.trim())) {
      showBanner("error", "Nothing to print", "The printable document is empty.");
      return { ok: false };
    }

    const prefs = getPrefs(docType);
    const ov = overrides || {};
    const payload = {
      docType,
      printer: ov.printer != null ? String(ov.printer) : prefs.printer,
      html_pages: pages,
      widthMm: clampNum(ov.widthMm != null ? ov.widthMm : prefs.widthMm, 10, 600, prefs.widthMm),
      heightMm: clampNum(ov.heightMm != null ? ov.heightMm : prefs.heightMm, 10, 1000, prefs.heightMm),
      marginMm: clampNum(ov.marginMm != null ? ov.marginMm : prefs.marginMm, 0, 50, prefs.marginMm),
      orientation: ALLOWED_ORIENTATIONS.includes(ov.orientation) ? ov.orientation : prefs.orientation,
      density: ALLOWED_DENSITIES.includes(Number(ov.density)) ? Number(ov.density) : prefs.density,
      copies: Math.round(clampNum(ov.copies != null ? ov.copies : prefs.copies, 1, 100, prefs.copies)),
      scaleContent: ov.scaleContent != null ? Boolean(ov.scaleContent) : prefs.scaleContent,
      rasterize: ov.rasterize != null ? Boolean(ov.rasterize) : prefs.rasterize,
      darkness: Math.round(clampNum(ov.darkness != null ? ov.darkness : (prefs.darkness || 128), 60, 220, 128)),
      title: ov.title || "Artyflakes POS - " + docType,
    };

    printInFlight = true;
    showBanner("info", "Sending to printer...", "Rendering and sending directly to your Windows printer.");

    let uncertainTimeout = false;
    try {
      const resp = await fetchWithTimeout(
        AGENT_BASE_URL + "/print",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        },
        PRINT_TIMEOUT_MS
      );
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || !data.ok) {
        const err = new Error(data.error || "Printer rejected the job (HTTP " + resp.status + ").");
        throw err;
      }

      const label = data.auto_selected ? "Auto-detected & printed" : "Printed directly";
      const note = data.auto_reason ? data.auto_reason + " (" + data.elapsed_ms + " ms)." : "Sent " + data.pages + " page(s) to " + data.printer + " (" + data.elapsed_ms + " ms).";
      showBanner("success", label, note);
      return {
        ok: true,
        printer: data.printer,
        auto_selected: Boolean(data.auto_selected),
        auto_reason: data.auto_reason || "",
        pages: data.pages,
        elapsed_ms: data.elapsed_ms,
      };
    } catch (err) {
      uncertainTimeout = Boolean(err && err.isTimeout);
      const actions = [];
      if (!uncertainTimeout) {
        actions.push({
          label: "Retry Direct Print",
          primary: true,
          onClick: () => { void printPixelHtml(docType, pages, ov, onFallback); },
        });
      }
      if (typeof onFallback === "function") {
        actions.push({
          label: "Use Browser Print",
          primary: uncertainTimeout,
          onClick: onFallback,
        });
      }
      showBanner(
        uncertainTimeout ? "warning" : "error",
        err && err.code === "AGENT_NOT_RUNNING"
          ? "Local Print Agent offline"
          : uncertainTimeout
          ? "Print status uncertain"
          : "Direct print failed",
        uncertainTimeout
          ? "Printer response timed out. To avoid duplicate prints, this job was NOT automatically retried. Check your printer queue first."
          : (err && err.message) || "Could not print directly.",
        actions
      );
      return { ok: false, error: err && err.message, uncertain: uncertainTimeout };
    } finally {
      printInFlight = false;
    }
  }

  function absolutizeAssetUrls(rootNode) {
    const origin = window.location.origin;
    rootNode.querySelectorAll("link[href]").forEach((ln) => {
      const href = ln.getAttribute("href");
      if (href && href.startsWith("/")) ln.setAttribute("href", origin + href);
    });
    rootNode.querySelectorAll("img[src]").forEach((im) => {
      const src = im.getAttribute("src");
      if (src && src.startsWith("/")) im.setAttribute("src", origin + src);
    });
  }

  async function printCurrentPage(docType, overrides, fallbackFn) {
    const prefs = getPrefs(docType);
    const fb = typeof fallbackFn === "function" ? fallbackFn : () => window.print();
    if (!prefs.autoDirect) {
      fb();
      return { ok: true, fallback: true };
    }
    const clone = document.documentElement.cloneNode(true);
    clone.querySelectorAll(".no-print, script, .dp-toast, .rv-bar, .rv-filterbar").forEach((n) => n.remove());
    absolutizeAssetUrls(clone);
    const htmlStr = "<!doctype html>" + clone.outerHTML;
    return printPixelHtml(docType, [htmlStr], overrides, fb);
  }

  async function printUrl(docType, url, overrides, fallbackFn) {
    const prefs = getPrefs(docType);
    const fb =
      typeof fallbackFn === "function"
        ? fallbackFn
        : () => { window.open(url + (url.includes("?") ? "&" : "?") + "print=1", "_blank"); };
    if (!prefs.autoDirect) {
      fb();
      return { ok: true, fallback: true };
    }
    try {
      const resp = await fetch(url, { credentials: "same-origin", cache: "no-store" });
      if (!resp.ok) throw new Error("Could not load document for printing (HTTP " + resp.status + ").");
      const rawHtml = await resp.text();
      const parser = new DOMParser();
      const doc = parser.parseFromString(rawHtml, "text/html");
      doc.querySelectorAll(".no-print, script, .dp-toast").forEach((n) => n.remove());
      absolutizeAssetUrls(doc);
      const finalHtml = "<!doctype html>" + doc.documentElement.outerHTML;
      return printPixelHtml(docType, [finalHtml], overrides, fb);
    } catch (err) {
      showBanner("error", "Could not prepare document", (err && err.message) || "Failed to fetch printable page.", [
        { label: "Use Browser Print", primary: true, onClick: fb },
      ]);
      return { ok: false, error: err && err.message };
    }
  }

  async function testPrint(docType) {
    const prefs = getPrefs(docType);
    const now = new Date().toLocaleString();
    const w = prefs.widthMm;
    const h = docType === "label" ? prefs.heightMm : Math.min(prefs.heightMm, 60);
    const css =
      "body{font-family:Arial,sans-serif;color:#000;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:2mm;box-sizing:border-box;border:0.35mm dashed #000}" +
      "h2{margin:0 0 1mm;font-size:10pt}p{margin:0.5mm 0;font-size:7pt}";
    const inner =
      "<h2>Artyflakes POS - Test Print</h2>" +
      "<p>Profile: " + docType.toUpperCase() + " (" + w + " x " + h + " mm, " + prefs.density + " DPI)</p>" +
      "<p>Local Python Print Agent</p>" +
      "<p>" + now + "</p>";
    const html = buildHtmlDocument(inner, css, w, h);
    return printPixelHtml(docType, [html], { widthMm: w, heightMm: h, copies: 1, marginMm: 0, title: "Artyflakes Test Print" });
  }

  window.ArtyflakesPrint = {
    AGENT_BASE_URL,
    ALLOWED_DOC_TYPES,
    DEFAULT_PROFILES,
    storageKey,
    getPrefs,
    loadAllPrefs,
    savePrefs,
    checkHealth,
    ensureConnected,
    disconnect,
    isConnected,
    listPrinters,
    getPrinterDetails,
    getRecommendedPrinter,
    getDefaultPrinter,
    buildHtmlDocument,
    printPixelHtml,
    printCurrentPage,
    printUrl,
    testPrint,
    showBanner,
    hideBanner,
    getAgentInfo: () => lastAgentInfo,
    getSigningMode: () => "local-agent",
  };
})(window, document);
