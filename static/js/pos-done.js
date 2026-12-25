(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const screenEl = $("doneScreen");
  if (!screenEl) return;

  const app = document.querySelector(".pos-app");
  const CSRF = app.dataset.csrf;
  const STORE = screenEl.dataset.store || "Artyflakes";
  const FOOTER = screenEl.dataset.footer || "";

  let sale = null;
  let onDone = null;

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }

  // The templates contain id 0 as a placeholder, e.g. /receipt/0/
  const urlFor = (tpl, id) => tpl.replace("/0/", "/" + id + "/");

  function message(text) {
    const box = $("dsMsg");
    box.textContent = text;
    box.hidden = !text;
  }

  // ---------- Open / close ----------
  function open(data, done) {
    sale = data;
    onDone = done;

    const list = $("dsItems");
    list.innerHTML = "";
    (data.lines || []).forEach((l) => {
      const row = el("div", "ds-item");
      const left = el("div");
      left.append(el("div", "ds-name", l.name), el("div", "ds-qty", l.qty + " x " + l.price));
      row.append(left, el("div", "ds-amt", l.amount));
      list.appendChild(row);
    });

    $("dsSub").textContent = data.receipt_subtotal || data.subtotal;
    $("dsDisc").textContent = data.discount;
    $("dsDiscRow").hidden = data.discount === "0.00";
    $("dsTax").textContent = data.tax;
    $("dsTaxRow").hidden = data.tax === "0.00";
    $("dsTotal").textContent = data.total;
    $("dsPaid").textContent = data.paid;
    $("dsDue").textContent = data.due;
    $("dsDueRow").hidden = !data.due || data.due === "0.00";
    $("dsInvoice").textContent = data.invoice_no;
    $("dsChange").textContent = "₹ " + data.change;

    const warn = $("dsWarn");
    warn.hidden = !(data.warnings && data.warnings.length);
    warn.textContent = (data.warnings || []).join(" ");

    $("dsWa").hidden = true;
    $("dsNote").hidden = true;
    $("waError").hidden = true;
    $("waPhone").value = data.customer_phone || "";
    $("noteText").value = "";
    message("");

    screenEl.hidden = false;
    $("dsReceipt").focus();
  }

  function finish() {
    screenEl.hidden = true;
    if (onDone) onDone();
  }

  // ---------- Printing ----------
  function printDoc(kind) {
    const docUrl = urlFor(screenEl.dataset[kind + "Url"], sale.sale_id);
    const openBrowserFallback = function () {
      const w = window.open(docUrl + "?print=1", "_blank");
      if (!w) message("The print window was blocked. Allow pop-ups for this site and try again.");
      else if (kind === "invoice" && screenEl.dataset.pdf === "1") message("");
      return w;
    };
    if (window.ArtyflakesPrint && window.ArtyflakesPrint.getPrefs(kind).autoDirect) {
      message("Sending " + kind + " to printer...");
      void window.ArtyflakesPrint.printUrl(kind, docUrl, {}, openBrowserFallback).then(function (res) {
        if (res && res.ok) {
          message("Printed directly to " + res.printer + ".");
        } else if (res && !res.skipped) {
          message("Direct print unavailable. Use the Browser Print option shown in the notification.");
        }
      });
      return null;
    }
    return openBrowserFallback();
  }

  // ---------- WhatsApp ----------
  // Indian mobile numbers only: 10 digits starting 6-9, with an optional 0 or 91 in front.
  function waNumber(raw) {
    let d = String(raw).replace(/\D/g, "");
    if (d.length === 11 && d[0] === "0") d = d.slice(1);
    if (d.length === 10) d = "91" + d;
    return /^91[6-9]\d{9}$/.test(d) ? d : null;
  }

  function waText() {
    const store = sale.store || {};
    const out = ["*" + (store.name || STORE) + "*"];
    if (store.address) out.push(store.address);
    if (store.gstin) out.push("Tax/GST No.: " + store.gstin);
    if (store.phone) out.push("Phone: " + store.phone);
    if (store.email) out.push("Email: " + store.email);
    out.push("www.Artyflakes.com", "", "Receipt No.: " + (sale.receipt_number || sale.invoice_no));
    out.push("Date & Time: " + (sale.receipt_created || sale.created));
    out.push("User: " + (sale.cashier_name || ""), "", "----------------------------------------");
    (sale.lines || []).forEach((l) => {
      out.push(l.name);
      out.push(
        l.qty + "x ₹" + (l.base_rate || l.price)
          + (l.discount_label ? " (" + l.discount_label + ")" : "")
          + "  =  ₹" + l.amount
      );
    });
    out.push("----------------------------------------", "Items count: " + (sale.total_items_count || sale.items_count || (sale.lines || []).length));
    if (sale.cart_discount_amount !== "0.00") {
      out.push("Cart discount (" + sale.cart_discount_label + "): -₹" + sale.cart_discount_amount);
    }
    out.push("Subtotal: ₹" + (sale.receipt_subtotal || sale.subtotal));
    if (sale.tax !== "0.00") out.push((sale.tax_label || "Tax") + ": ₹" + sale.tax);
    out.push("*TOTAL: ₹" + sale.total + "*");
    (sale.payment_lines || []).forEach((p) => out.push(p.label + ": ₹" + p.amount));
    out.push("Paid amount: ₹" + sale.paid_amount, "Change: ₹" + sale.change);
    if (sale.due !== "0.00") out.push("Balance due: ₹" + sale.due);
    if (store.footer || FOOTER) out.push("", store.footer || FOOTER);
    out.push("", "Our Website", "www.Artyflakes.com", "Artyflakes Brand", "Manage By Hitesh Sales");
    return out.join("\n");
  }

  function openWhatsApp() {
    const number = waNumber($("waPhone").value);
    const err = $("waError");
    if (!number) {
      err.textContent = "Enter a valid 10-digit Indian mobile number.";
      err.hidden = false;
      return;
    }
    err.hidden = true;
    window.open("https://wa.me/" + number + "?text=" + encodeURIComponent(waText()), "_blank");
  }

  // ---------- Note ----------
  async function saveNote() {
    const note = $("noteText").value.trim().slice(0, 255);
    try {
      const res = await fetch(urlFor(screenEl.dataset.noteUrl, sale.sale_id), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRFToken": CSRF },
        body: JSON.stringify({ note }),
      });
      if (!res.ok) throw new Error("bad status");
      message(note ? "Note saved. It will show on the receipt and invoice." : "Note removed.");
    } catch (err) {
      message("The note could not be saved. Please try again.");
    }
  }

  // ---------- Wiring ----------
  const doActions = {
    receipt: () => { message(""); printDoc("receipt"); },
    invoice: () => { message(""); printDoc("invoice"); },
    pdf: () => {
      const pdfTpl = screenEl.dataset.invoicePdfUrl;
      if (pdfTpl) {
        const a = document.createElement("a");
        a.href = urlFor(pdfTpl, sale.sale_id);
        a.setAttribute("data-download-track", "1");
        document.body.appendChild(a);
        a.click();
        a.remove();
        message("Downloading invoice PDF...");
        if (window.DownloadManager) {
          window.setTimeout(() => window.DownloadManager.refresh(), 700);
          window.setTimeout(() => window.DownloadManager.refresh(), 2000);
        }
      } else {
        printDoc("invoice");
        message("In the print window, choose 'Save as PDF' as the printer.");
      }
    },
    whatsapp: () => { $("dsNote").hidden = true; $("dsWa").hidden = false; message(""); $("waPhone").focus(); },
    note: () => { $("dsWa").hidden = true; $("dsNote").hidden = false; message(""); $("noteText").focus(); },
  };

  document.querySelectorAll("[data-do]").forEach((btn) => {
    btn.addEventListener("click", () => doActions[btn.dataset.do]());
  });

  $("waOpen").addEventListener("click", openWhatsApp);
  $("noteSave").addEventListener("click", saveNote);
  $("dsDone").addEventListener("click", finish);

  // While this screen is open, keep the POS keyboard shortcuts (F2, F3, F8 ...) quiet.
  document.addEventListener("keydown", (e) => {
    if (screenEl.hidden) return;
    e.stopPropagation();
    if (e.key === "Enter" && e.target === $("waPhone")) { e.preventDefault(); openWhatsApp(); }
    else if (e.key === "Enter" && e.target === $("noteText")) { e.preventDefault(); saveNote(); }
  }, true);

  window.PosDone = { open };
})();