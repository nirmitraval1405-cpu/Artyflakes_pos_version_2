import csv

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import ProtectedError
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import CreateView, DeleteView, TemplateView, UpdateView

from core.downloads import serve_recorded_download, write_csv_to_file
from core.permissions import AdminRequiredMixin

from .forms import ContactForm
from .models import Contact

LIST_URL = reverse_lazy("people:contact_list")

SEARCH_FIELDS = {
    "name": "Name",
    "code": "Code",
    "phone": "Phone number",
    "gstin": "Tax number",
    "email": "Email",
    "address": "Address",
}


def _safe(value):
    """Stop spreadsheet apps from running a cell that starts with = + - @"""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


class ContactList(AdminRequiredMixin, TemplateView):
    template_name = "people/list.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        Contact.walk_in()  # make sure the built-in row exists

        q = self.request.GET.get("q", "").strip()
        field = self.request.GET.get("field", "name")
        if field not in SEARCH_FIELDS:
            field = "name"
        kind = self.request.GET.get("type", "")
        if kind not in ("customer", "supplier"):
            kind = ""

        qs = Contact.objects.all()
        if kind == "customer":
            qs = qs.filter(is_customer=True)
        elif kind == "supplier":
            qs = qs.filter(is_supplier=True)
        if q:
            qs = qs.filter(**{f"{field}__icontains": q})

        paginator = Paginator(qs.order_by("-is_system", "name"), 50)
        page = paginator.get_page(self.request.GET.get("page"))

        rows = []
        for c in page:
            rows.append({
                "pk": c.pk,
                "cells": [
                    c.code or "", c.name, c.gstin or "(none)" if not c.is_system else "(none)",
                    " ".join(c.address.split())[:70] or "(none)",
                    c.country, c.phone or "(none)", c.email or "(none)", c.type_label,
                ],
                "inactive": not c.is_active,
                "edit": "" if c.is_system else reverse("people:contact_update", args=[c.pk]),
                "delete": "" if c.is_system else reverse("people:contact_delete", args=[c.pk]),
            })

        params = self.request.GET.copy()
        params.pop("page", None)

        ctx.update(
            rows=rows, page=page, total=paginator.count, q=q, field=field,
            search_fields=SEARCH_FIELDS, kind=kind, querystring=params.urlencode(),
        )
        return ctx


class ContactExport(AdminRequiredMixin, View):
    def get(self, request):
        kind = request.GET.get("type", "")
        qs = Contact.objects.filter(is_system=False)
        if kind == "customer":
            qs = qs.filter(is_customer=True)
        elif kind == "supplier":
            qs = qs.filter(is_supplier=True)
        filename = f"{kind}s.csv" if kind in ("customer", "supplier") else "customers-suppliers.csv"
        headers = ["Code", "Name", "Type", "Tax number", "Address", "City", "Country", "Phone", "Email", "Notes", "Active"]

        def produce(fh, set_progress):
            total = qs.count()
            rows = (
                [
                    _safe(c.code), _safe(c.name), c.type_label, _safe(c.gstin), _safe(c.address),
                    _safe(c.city), _safe(c.country), _safe(c.phone), _safe(c.email), _safe(c.notes),
                    "Yes" if c.is_active else "No",
                ]
                for c in qs.iterator(chunk_size=500)
            )
            write_csv_to_file(fh, headers, rows, total_count=total, progress_cb=set_progress)

        return serve_recorded_download(
            request,
            file_name=filename,
            content_type="text/csv; charset=utf-8",
            producer=produce,
            requires_admin=True,
        )


class ContactCreate(AdminRequiredMixin, CreateView):
    model = Contact
    form_class = ContactForm
    template_name = "inventory/form.html"      # shared generic form page
    success_url = LIST_URL
    extra_context = {"title": "Add customer / supplier", "back_url": LIST_URL}

    def get_initial(self):
        initial = super().get_initial()
        kind = self.request.GET.get("type", "")
        if kind == "supplier":
            initial.update(is_customer=False, is_supplier=True)
        elif kind == "customer":
            initial.update(is_customer=True, is_supplier=False)
        return initial

    def form_valid(self, form):
        messages.success(self.request, "Saved.")
        return super().form_valid(form)


class ContactUpdate(AdminRequiredMixin, UpdateView):
    form_class = ContactForm
    template_name = "inventory/form.html"
    success_url = LIST_URL
    extra_context = {"title": "Edit customer / supplier", "back_url": LIST_URL}

    def get_queryset(self):
        return Contact.objects.filter(is_system=False)   # Walk-in customer cannot be edited

    def form_valid(self, form):
        messages.success(self.request, f'"{form.instance.name}" updated.')
        return super().form_valid(form)


def _contact_has_history(contact):
    return contact.sales.exists() or contact.purchases.exists()


def _delete_or_archive_contact(contact):
    """Delete contact when unreferenced; archive (deactivate) if protected by sales/purchases."""
    if _contact_has_history(contact):
        contact.is_active = False
        contact.save(update_fields=["is_active", "updated_at"])
        return "archived"
    try:
        with transaction.atomic():
            contact.delete()
    except ProtectedError:
        contact.is_active = False
        contact.save(update_fields=["is_active", "updated_at"])
        return "archived"
    return "deleted"


class ContactDelete(AdminRequiredMixin, DeleteView):
    template_name = "inventory/confirm_delete.html"
    success_url = LIST_URL
    extra_context = {
        "title": "Delete customer / supplier",
        "back_url": LIST_URL,
        "warning": "Contacts with sales or purchase history cannot be deleted. They will be archived instead.",
    }

    def get_queryset(self):
        return Contact.objects.filter(is_system=False)   # Walk-in customer cannot be deleted

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if _contact_has_history(self.object):
            context["title"] = "Archive customer / supplier"
            context["warning"] = (
                "This contact has sales or purchase history, so it cannot be permanently deleted. "
                "Confirm to mark it inactive. Its records will be preserved."
            )
            context["confirm_label"] = "Archive contact"
        return context

    def form_valid(self, form):
        with transaction.atomic():
            contact = Contact.objects.select_for_update().get(pk=self.object.pk)
            name = str(contact)
            outcome = _delete_or_archive_contact(contact)
        if outcome == "archived":
            messages.success(
                self.request,
                f'"{name}" has sales or purchase history and was archived (marked inactive).',
            )
        else:
            messages.success(self.request, f'"{name}" deleted.')
        return redirect(self.success_url)


def _selected_contact_ids(request):
    raw_ids = request.POST.getlist("contact_ids")
    if not raw_ids or len(raw_ids) > 100 or any(
        not value.isascii() or not value.isdecimal() or len(value) > 19 for value in raw_ids
    ):
        messages.error(request, "Select up to 100 valid contacts.")
        return None
    ids = [int(value) for value in raw_ids]
    if any(cid < 1 or cid > 9223372036854775807 for cid in ids):
        messages.error(request, "Select valid contacts.")
        return None
    return list(dict.fromkeys(ids))


class ContactBulkDelete(AdminRequiredMixin, View):
    def post(self, request):
        contact_ids = _selected_contact_ids(request)
        if contact_ids is None:
            return redirect(LIST_URL)

        deleted = 0
        archived = 0
        missing = 0

        for cid in contact_ids:
            with transaction.atomic():
                contact = Contact.objects.select_for_update().filter(pk=cid, is_system=False).first()
                if contact is None:
                    missing += 1
                    continue

                if _delete_or_archive_contact(contact) == "archived":
                    archived += 1
                else:
                    deleted += 1

        if deleted or archived:
            messages.success(
                request,
                f"Bulk delete complete: {deleted} contact(s) deleted, {archived} archived "
                "because they have sales or purchase history.",
            )
        if missing:
            messages.warning(request, f"{missing} selected contact(s) could not be found or cannot be deleted.")
        if not deleted and not archived and not missing:
            messages.error(request, "No selected contacts were found.")
        return redirect(LIST_URL)