"""Minimal, dependency-free PDF-1.4 document builder for invoices, receipts, and reports."""

from django.utils import timezone


def _pdf_text(value):
    text = "" if value is None else str(value)
    replacements = {
        "\u20b9": "Rs. ",
        "\u2014": "-",
        "\u2013": "-",
        "\u2022": "*",
        "\u00b7": "-",
        "\u00d7": "x",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", "replace").decode("latin-1")


def _esc(text):
    clean = _pdf_text(text)
    return clean.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_text(text, max_chars):
    text = _pdf_text(text).strip()
    if not text:
        return [""]
    words = text.split()
    lines = []
    cur = ""
    for w in words:
        if len(w) > max_chars:
            if cur:
                lines.append(cur)
                cur = ""
            while len(w) > max_chars:
                lines.append(w[:max_chars])
                w = w[max_chars:]
            cur = w
        elif not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= max_chars:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


class _Canvas:
    def __init__(self, width=595.0, height=842.0, margin=36.0):
        self.width = width
        self.height = height
        self.margin = margin
        self.pages = [[]]
        self.y = height - margin

    def _ops(self):
        return self.pages[-1]

    def new_page(self):
        self.pages.append([])
        self.y = self.height - self.margin

    def ensure_space(self, needed, on_new_page=None):
        if self.y - needed < self.margin:
            self.new_page()
            if on_new_page:
                on_new_page()

    def text(self, x, y, value, *, size=10, bold=False, align="left"):
        font = "F2" if bold else "F1"
        raw = _pdf_text(value)
        approx_w = len(raw) * size * 0.50
        draw_x = x - approx_w if align == "right" else x
        self._ops().append(f"BT /{font} {size} Tf {draw_x:.2f} {y:.2f} Td ({_esc(raw)}) Tj ET")

    def line(self, x1, y1, x2, y2, width=0.6):
        self._ops().append(f"{width:.2f} w {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S")

    def build(self):
        objects = []

        def add_obj(body):
            objects.append(body)
            return len(objects)

        font_regular = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
        font_bold = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

        page_ids = []
        pages_id_placeholder = len(objects) + len(self.pages) * 2 + 1

        for page_ops in self.pages:
            stream = "\n".join(page_ops).encode("latin-1", "replace")
            content_id = add_obj(
                f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream"
            )
            page_id = add_obj(
                f"<< /Type /Page /Parent {pages_id_placeholder} 0 R "
                f"/MediaBox [0 0 {self.width:.0f} {self.height:.0f}] "
                f"/Resources << /Font << /F1 {font_regular} 0 R /F2 {font_bold} 0 R >> >> "
                f"/Contents {content_id} 0 R >>".encode("ascii")
            )
            page_ids.append(page_id)

        kids = " ".join(f"{pid} 0 R" for pid in page_ids)
        pages_id = add_obj(
            f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
        )
        catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii"))

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for idx, obj in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{idx} 0 obj\n".encode("ascii"))
            out.extend(obj)
            out.extend(b"\nendobj\n")

        xref_pos = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
        out.extend(
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii")
        )
        return bytes(out)


def build_bill_pdf(ctx, *, kind="invoice"):
    """Build an invoice or receipt PDF from pos.views._bill_context()."""
    sale = ctx["sale"]
    store = ctx.get("store") or {}
    c = _Canvas(width=595.0, height=842.0, margin=36.0)
    right = c.width - c.margin

    title = (
        ctx.get("ps", {}).get("i_title")
        or ("TAX INVOICE" if store.get("gstin") else "INVOICE")
        if kind == "invoice"
        else "RECEIPT"
    )
    if sale.status == sale.Status.VOIDED:
        title = f"{title} (VOIDED)"

    c.text(c.margin, c.y, title, size=16, bold=True)
    c.text(right, c.y, store.get("name") or "Artyflakes", size=14, bold=True, align="right")
    c.y -= 16
    if store.get("tagline"):
        c.text(right, c.y, store["tagline"], size=9, align="right")
        c.y -= 12
    for addr_line in str(store.get("address") or "").splitlines():
        if addr_line.strip():
            c.text(right, c.y, addr_line.strip(), size=9, align="right")
            c.y -= 12
    if store.get("phone"):
        c.text(right, c.y, f"Phone: {store['phone']}", size=9, align="right")
        c.y -= 12
    if store.get("gstin"):
        c.text(right, c.y, f"GSTIN: {store['gstin']}", size=9, align="right")
        c.y -= 12

    c.y = min(c.y, c.height - c.margin - 40)
    c.line(c.margin, c.y, right, c.y)
    c.y -= 16

    doc_no = sale.invoice_no if kind == "invoice" else ctx.get("short_no", sale.invoice_no)
    c.text(c.margin, c.y, f"{'Invoice' if kind == 'invoice' else 'Receipt'} No: {doc_no}", size=10, bold=True)
    c.text(right, c.y, f"Date: {timezone.localtime(sale.created_at):%d-%m-%Y %H:%M}", size=10, align="right")
    c.y -= 14
    cust_name = "Walk-in customer" if ctx.get("walk_in") else sale.customer.name
    c.text(c.margin, c.y, f"Customer: {cust_name}", size=10)
    c.text(right, c.y, f"Status: {ctx.get('payment_status', '')}", size=10, align="right")
    c.y -= 14
    if not ctx.get("walk_in") and sale.customer.phone:
        c.text(c.margin, c.y, f"Phone: {sale.customer.phone}", size=9)
        c.y -= 12
    c.text(c.margin, c.y, f"Cashier: {ctx.get('cashier_name', '')}", size=9)
    c.y -= 16

    def draw_header():
        c.line(c.margin, c.y + 10, right, c.y + 10)
        c.text(c.margin, c.y, "Item", size=9, bold=True)
        c.text(320, c.y, "Qty", size=9, bold=True, align="right")
        c.text(400, c.y, "Rate", size=9, bold=True, align="right")
        c.text(470, c.y, "GST", size=9, bold=True, align="right")
        c.text(right, c.y, "Total", size=9, bold=True, align="right")
        c.y -= 6
        c.line(c.margin, c.y, right, c.y)
        c.y -= 14

    draw_header()
    for it in ctx["items"]:
        lines = _wrap_text(it["name"], 44)
        c.ensure_space(len(lines) * 13 + 10, on_new_page=draw_header)
        c.text(c.margin, c.y, lines[0], size=9)
        c.text(320, c.y, f"{it['qty']:g} {it['unit']}".strip(), size=9, align="right")
        c.text(400, c.y, f"{it['base_rate']:.2f}", size=9, align="right")
        c.text(470, c.y, f"{it['gst_rate']:g}%", size=9, align="right")
        c.text(right, c.y, f"{it['total']:.2f}", size=9, align="right")
        c.y -= 13
        for extra in lines[1:]:
            c.text(c.margin + 6, c.y, extra, size=8)
            c.y -= 11

    c.ensure_space(110)
    c.line(c.margin, c.y + 4, right, c.y + 4)
    c.y -= 14
    c.text(430, c.y, "Subtotal:", size=9)
    c.text(right, c.y, f"Rs. {ctx['receipt_subtotal']:.2f}", size=9, align="right")
    c.y -= 13
    if sale.discount_total > 0:
        c.text(430, c.y, "Discount:", size=9)
        c.text(right, c.y, f"-Rs. {sale.discount_total:.2f}", size=9, align="right")
        c.y -= 13
    if sale.tax_total > 0:
        c.text(430, c.y, f"{ctx.get('tax_label', 'GST (incl.)')}:", size=9)
        c.text(right, c.y, f"Rs. {sale.tax_total:.2f}", size=9, align="right")
        c.y -= 13
    c.text(430, c.y, "TOTAL:", size=11, bold=True)
    c.text(right, c.y, f"Rs. {sale.total:.2f}", size=11, bold=True, align="right")
    c.y -= 16

    for pay in ctx.get("pay_lines", []):
        c.ensure_space(16)
        c.text(c.margin, c.y, f"Paid ({pay['label']}):", size=9)
        c.text(right, c.y, f"Rs. {pay['amount']:.2f}", size=9, align="right")
        c.y -= 12

    if ctx.get("balance_due", 0) > 0:
        c.text(c.margin, c.y, "Balance due:", size=9, bold=True)
        c.text(right, c.y, f"Rs. {ctx['balance_due']:.2f}", size=9, bold=True, align="right")
        c.y -= 12

    if store.get("footer"):
        c.y -= 10
        c.ensure_space(20)
        c.text(c.margin, c.y, store["footer"], size=9)

    return c.build()


def build_report_pdf(title, headers, rows, total_row=None, subtitle=""):
    """Build a multi-page tabular PDF from report headers and rows."""
    use_landscape = len(headers) > 6
    c = _Canvas(
        width=842.0 if use_landscape else 595.0,
        height=595.0 if use_landscape else 842.0,
        margin=30.0,
    )
    right = c.width - c.margin
    usable_w = right - c.margin
    col_count = max(len(headers), 1)
    col_w = usable_w / col_count
    max_chars = max(8, int(col_w / 5.2))

    c.text(c.margin, c.y, title, size=14, bold=True)
    c.text(right, c.y, f"Generated {timezone.localtime():%d-%m-%Y %H:%M}", size=8, align="right")
    c.y -= 15
    if subtitle:
        c.text(c.margin, c.y, subtitle, size=9)
        c.y -= 14

    def draw_header():
        c.line(c.margin, c.y + 10, right, c.y + 10)
        for idx, h in enumerate(headers):
            c.text(c.margin + idx * col_w, c.y, str(h)[:max_chars], size=8, bold=True)
        c.y -= 5
        c.line(c.margin, c.y, right, c.y)
        c.y -= 12

    draw_header()
    for row in rows:
        c.ensure_space(16, on_new_page=draw_header)
        for idx, val in enumerate(row[:col_count]):
            c.text(c.margin + idx * col_w, c.y, _pdf_text(val)[:max_chars], size=8)
        c.y -= 12

    if total_row:
        c.ensure_space(22, on_new_page=draw_header)
        c.line(c.margin, c.y + 8, right, c.y + 8)
        for idx, val in enumerate(total_row[:col_count]):
            c.text(c.margin + idx * col_w, c.y - 2, _pdf_text(val)[:max_chars], size=8, bold=True)

    return c.build()
