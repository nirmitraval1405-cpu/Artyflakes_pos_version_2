(function () {
  "use strict";

  const trigger = document.getElementById("dmTrigger");
  const dropdown = document.getElementById("dmDropdown");
  const listEl = document.getElementById("dmList");
  const badgeEl = document.getElementById("dmBadge");
  const clearBtn = document.getElementById("dmClearBtn");
  const wrap = document.getElementById("dmWrap");
  if (!trigger || !dropdown || !listEl || !wrap) return;

  const RECENT_URL = wrap.dataset.recentUrl;
  const CLEAR_URL = wrap.dataset.clearUrl;
  const CSRF = wrap.dataset.csrf || (document.querySelector("[name=csrfmiddlewaretoken]")?.value || "");

  let isOpen = false;
  let pollTimer = null;

  const ICONS = {
    pdf: "bi-file-earmark-pdf",
    excel: "bi-file-earmark-excel",
    csv: "bi-filetype-csv",
    zip: "bi-file-earmark-zip",
    other: "bi-file-earmark-arrow-down",
  };

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function setBadge(items, processingCount) {
    if (!badgeEl) return;
    if (processingCount > 0) {
      badgeEl.textContent = String(processingCount);
      badgeEl.hidden = false;
      badgeEl.classList.add("is-processing");
    } else {
      badgeEl.hidden = true;
      badgeEl.classList.remove("is-processing");
    }
  }

  function renderItems(items) {
    listEl.replaceChildren();
    if (!items || !items.length) {
      const empty = el("div", "dm-empty");
      empty.append(
        el("i", "bi bi-cloud-arrow-down"),
        el("div", "", "No recent downloads yet."),
      );
      listEl.appendChild(empty);
      return;
    }

    items.forEach((item) => {
      const row = el("div", "dm-item");

      const iconWrap = el("div", "dm-icon dm-icon--" + item.file_type);
      iconWrap.appendChild(el("i", "bi " + (ICONS[item.file_type] || ICONS.other)));

      const info = el("div", "dm-info");
      const nameRow = el("div", "dm-name-row");
      const nameEl = el("span", "dm-name", item.file_name);
      nameEl.title = item.file_name;
      const typePill = el("span", "dm-type dm-type--" + item.file_type, item.file_type_label);
      nameRow.append(nameEl, typePill);

      const meta = el("div", "dm-meta");
      const statusCls =
        item.status === "completed" && !item.expired ? "is-completed"
          : item.status === "processing" ? "is-processing"
          : "is-failed";
      const statusText =
        item.status === "processing" && item.progress > 0
          ? item.status_label + " " + item.progress + "%"
          : item.status_label;
      meta.append(
        el("span", "dm-status " + statusCls, statusText),
        el("span", "", item.size_display),
        el("span", "", item.created_at),
      );
      info.append(nameRow, meta);

      if (item.status === "processing") {
        const bar = el("div", "dm-progress");
        const fill = el("div", "dm-progress-bar");
        fill.style.width = Math.max(8, item.progress || 15) + "%";
        bar.appendChild(fill);
        info.appendChild(bar);
      } else if (item.status === "failed" && item.error_message) {
        const err = el("div", "dm-err", item.error_message);
        err.title = item.error_message;
        info.appendChild(err);
      }

      const act = el("div", "dm-act");
      if (item.can_download && item.download_url) {
        const link = el("a", "dm-again");
        link.href = item.download_url;
        link.title = "Download again";
        link.setAttribute("aria-label", "Download " + item.file_name + " again");
        link.appendChild(el("i", "bi bi-download"));
        act.appendChild(link);
      }

      row.append(iconWrap, info, act);
      listEl.appendChild(row);
    });
  }

  async function refresh() {
    if (!RECENT_URL) return;
    try {
      const res = await fetch(RECENT_URL, { credentials: "same-origin" });
      if (!res.ok) return;
      const data = await res.json();
      renderItems(data.items || []);
      setBadge(data.items || [], data.processing_count || 0);
      if (clearBtn) clearBtn.disabled = !(data.items && data.items.length);

      window.clearTimeout(pollTimer);
      if ((data.processing_count || 0) > 0) {
        pollTimer = window.setTimeout(refresh, 1500);
      }
    } catch (e) {
      /* ignore transient fetch errors */
    }
  }

  function setOpen(open) {
    isOpen = open;
    dropdown.hidden = !open;
    trigger.setAttribute("aria-expanded", String(open));
    if (open) void refresh();
  }

  trigger.addEventListener("click", (e) => {
    e.stopPropagation();
    setOpen(!isOpen);
  });

  document.addEventListener("click", (e) => {
    if (isOpen && !wrap.contains(e.target)) setOpen(false);
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && isOpen) {
      setOpen(false);
      trigger.focus();
    }
  });

  if (clearBtn && CLEAR_URL) {
    clearBtn.addEventListener("click", async () => {
      clearBtn.disabled = true;
      try {
        const res = await fetch(CLEAR_URL, {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRFToken": CSRF, "Accept": "application/json", "X-Requested-With": "XMLHttpRequest" },
        });
        if (res.ok) await refresh();
      } finally {
        clearBtn.disabled = false;
      }
    });
  }

  // Refresh badge/list shortly after any export/download link or button click
  document.addEventListener("click", (e) => {
    const target = e.target.closest("a, button");
    if (!target || wrap.contains(target)) return;
    const href = target.getAttribute("href") || "";
    const isDownloadAction =
      target.hasAttribute("data-download-track") ||
      /\/(export|download|pdf)\/?(\?|$)/i.test(href) ||
      /[?&]format=(csv|pdf)\b/i.test(href) ||
      target.id === "btnExcel" ||
      target.id === "btnPdf";
    if (isDownloadAction) {
      window.setTimeout(() => { void refresh(); }, 700);
      window.setTimeout(() => { void refresh(); }, 2200);
    }
  });

  window.DownloadManager = { refresh, open: () => setOpen(true) };
})();
