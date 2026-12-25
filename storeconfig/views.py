import json

from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import ProtectedError
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views import View
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import UpdateView

from core.permissions import AdminRequiredMixin

from .forms import StoreSettingsForm, StoreUserCreateForm, StoreUserUpdateForm
from .models import StoreSettings
from . import qz

User = get_user_model()


def _staff_users():
    return User.objects.order_by("-is_active", "role", "username")


def _users_context(user_form=None):
    users = list(_staff_users())
    return {
        "user_form": user_form if user_form is not None else StoreUserCreateForm(),
        "staff_users": users,
        "user_summary": {
            "total": len(users),
            "active": sum(1 for u in users if u.is_active),
            "admins": sum(1 for u in users if u.role == User.Role.ADMIN),
            "cashiers": sum(1 for u in users if u.role == User.Role.CASHIER),
        },
    }


class StoreSettingsView(AdminRequiredMixin, UpdateView):
    form_class = StoreSettingsForm
    template_name = "storeconfig/settings.html"
    success_url = reverse_lazy("storeconfig:store")

    def get_object(self, queryset=None):
        return StoreSettings.load()

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["qz_status"] = qz.get_signing_status()
        return ctx

    def form_valid(self, form):
        form.instance.updated_by = self.request.user
        messages.success(self.request, "Store settings saved.")
        return super().form_valid(form)


class StoreUserListView(AdminRequiredMixin, View):
    template_name = "storeconfig/users.html"

    def get(self, request):
        return render(request, self.template_name, _users_context())


class StoreUserCreateView(AdminRequiredMixin, View):
    def get(self, request):
        return redirect("storeconfig:user_list")

    def post(self, request):
        user_form = StoreUserCreateForm(request.POST)
        if user_form.is_valid():
            created = user_form.save()
            messages.success(
                request,
                f'User "{created.username}" ({created.get_role_display()}) created.',
            )
            return redirect("storeconfig:user_list")

        return render(request, "storeconfig/users.html", _users_context(user_form=user_form))


class StoreUserPasswordView(AdminRequiredMixin, View):
    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        new_password = request.POST.get("new_password") or ""
        confirm_password = request.POST.get("confirm_password") or ""
        if not new_password:
            messages.error(request, f'Enter a new password for "{target.username}".')
            return redirect("storeconfig:user_list")
        if new_password != confirm_password:
            messages.error(request, f'Passwords for "{target.username}" did not match.')
            return redirect("storeconfig:user_list")
        try:
            validate_password(new_password, user=target)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect("storeconfig:user_list")

        target.set_password(new_password)
        target.save(update_fields=["password"])
        if target.pk == request.user.pk:
            update_session_auth_hash(request, target)
        messages.success(request, f'Password updated for "{target.username}".')
        return redirect("storeconfig:user_list")


class StoreUserToggleView(AdminRequiredMixin, View):
    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        if target.pk == request.user.pk:
            messages.error(request, "You cannot deactivate your own logged-in account.")
            return redirect("storeconfig:user_list")
        target.is_active = not target.is_active
        target.save(update_fields=["is_active"])
        state = "activated" if target.is_active else "deactivated"
        messages.success(request, f'User "{target.username}" {state}.')
        return redirect("storeconfig:user_list")


class StoreUserUpdateView(AdminRequiredMixin, View):
    template_name = "storeconfig/user_form.html"

    def get(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        form = StoreUserUpdateForm(instance=target, acting_user=request.user)
        return render(request, self.template_name, {"form": form, "target_user": target})

    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        form = StoreUserUpdateForm(request.POST, instance=target, acting_user=request.user)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form, "target_user": target})

        updated = form.save()
        if updated.pk == request.user.pk and form.cleaned_data.get("new_password"):
            update_session_auth_hash(request, updated)
        messages.success(request, f'User "{updated.username}" updated.')
        return redirect("storeconfig:user_list")


class StoreUserDeleteView(AdminRequiredMixin, View):
    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        if target.pk == request.user.pk:
            messages.error(request, "You cannot delete your own logged-in account.")
            return redirect("storeconfig:user_list")

        username = target.username
        try:
            with transaction.atomic():
                target.delete()
        except ProtectedError:
            messages.error(
                request,
                f'User "{username}" has sales, purchase, or expense records and cannot be deleted from the database. '
                "Deactivate the account instead.",
            )
            return redirect("storeconfig:user_list")

        messages.success(request, f'User "{username}" permanently deleted from the database.')
        return redirect("storeconfig:user_list")


@login_required
@require_GET
@never_cache
def qz_certificate(request):
    """Serve the public QZ Tray certificate to authenticated staff on trusted origins."""
    if not qz.is_origin_allowed(request):
        return JsonResponse({"error": "Untrusted origin for QZ Tray certificate request."}, status=403)
    try:
        cert = qz.get_public_certificate()
    except qz.QzConfigError as exc:
        return JsonResponse({"error": str(exc)}, status=503)
    response = HttpResponse(cert, content_type="text/plain; charset=utf-8")
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@require_POST
@never_cache
def qz_sign(request):
    """Sign a QZ Tray challenge string server-side using RSA-SHA512 (private key stays on server)."""
    if not qz.is_origin_allowed(request):
        return JsonResponse({"error": "Untrusted origin for QZ Tray signing request."}, status=403)

    message = ""
    ctype = (request.headers.get("Content-Type") or "").lower()
    if "application/json" in ctype:
        try:
            body = json.loads(request.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return JsonResponse({"error": "Invalid JSON signing request."}, status=400)
        if not isinstance(body, dict):
            return JsonResponse({"error": "Invalid signing request."}, status=400)
        message = body.get("toSign") or body.get("request") or ""
    else:
        try:
            message = request.body.decode("utf-8")
        except UnicodeDecodeError:
            return JsonResponse({"error": "Invalid signing payload encoding."}, status=400)

    try:
        signature = qz.sign_message(message)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except qz.QzConfigError as exc:
        return JsonResponse({"error": str(exc)}, status=503)

    response = HttpResponse(signature, content_type="text/plain; charset=utf-8")
    response["X-Content-Type-Options"] = "nosniff"
    return response