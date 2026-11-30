from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import UpdateView

from core.permissions import AdminRequiredMixin

from .forms import StoreSettingsForm, StoreUserCreateForm, StoreUserUpdateForm
from .models import StoreSettings

User = get_user_model()


def _staff_users():
    return User.objects.order_by("-is_active", "role", "username")


class StoreSettingsView(AdminRequiredMixin, UpdateView):
    form_class = StoreSettingsForm
    template_name = "storeconfig/settings.html"
    success_url = reverse_lazy("storeconfig:store")

    def get_object(self, queryset=None):
        return StoreSettings.load()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.setdefault("user_form", StoreUserCreateForm())
        context["staff_users"] = _staff_users()
        return context

    def form_valid(self, form):
        form.instance.updated_by = self.request.user
        messages.success(self.request, "Store settings saved.")
        return super().form_valid(form)


class StoreUserCreateView(AdminRequiredMixin, View):
    def post(self, request):
        user_form = StoreUserCreateForm(request.POST)
        if user_form.is_valid():
            created = user_form.save()
            messages.success(
                request,
                f'User "{created.username}" ({created.get_role_display()}) created.',
            )
            return redirect("storeconfig:store")

        store_obj = StoreSettings.load()
        return render(
            request,
            "storeconfig/settings.html",
            {
                "form": StoreSettingsForm(instance=store_obj),
                "object": store_obj,
                "user_form": user_form,
                "staff_users": _staff_users(),
            },
        )


class StoreUserPasswordView(AdminRequiredMixin, View):
    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        new_password = request.POST.get("new_password") or ""
        confirm_password = request.POST.get("confirm_password") or ""
        if not new_password:
            messages.error(request, f'Enter a new password for "{target.username}".')
            return redirect("storeconfig:store")
        if new_password != confirm_password:
            messages.error(request, f'Passwords for "{target.username}" did not match.')
            return redirect("storeconfig:store")
        try:
            validate_password(new_password, user=target)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect("storeconfig:store")

        target.set_password(new_password)
        target.save(update_fields=["password"])
        if target.pk == request.user.pk:
            update_session_auth_hash(request, target)
        messages.success(request, f'Password updated for "{target.username}".')
        return redirect("storeconfig:store")


class StoreUserToggleView(AdminRequiredMixin, View):
    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        if target.pk == request.user.pk:
            messages.error(request, "You cannot deactivate your own logged-in account.")
            return redirect("storeconfig:store")
        target.is_active = not target.is_active
        target.save(update_fields=["is_active"])
        state = "activated" if target.is_active else "deactivated"
        messages.success(request, f'User "{target.username}" {state}.')
        return redirect("storeconfig:store")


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
        return redirect("storeconfig:store")


class StoreUserDeleteView(AdminRequiredMixin, View):
    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        if target.pk == request.user.pk:
            messages.error(request, "You cannot delete your own logged-in account.")
            return redirect("storeconfig:store")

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
            return redirect("storeconfig:store")

        messages.success(request, f'User "{username}" permanently deleted from the database.')
        return redirect("storeconfig:store")