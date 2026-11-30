from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

from .models import StoreSettings

User = get_user_model()


class StoreSettingsForm(forms.ModelForm):
    class Meta:
        model = StoreSettings
        fields = [
            "name", "gstin", "street_name", "building_number", "additional_street_name",
            "plot_identification", "district", "postal_code", "city", "state_province",
            "country", "phone", "email", "bank_account_number", "bank_details", "logo",
            "tagline", "receipt_footer", "cashier_max_discount_percent",
        ]
        labels = {
            "name": "Name",
            "gstin": "Tax number",
            "street_name": "Street name",
            "building_number": "Building number",
            "additional_street_name": "Additional street name",
            "plot_identification": "Plot identification",
            "postal_code": "Postal code",
            "state_province": "State / Province",
            "bank_account_number": "Bank account number",
            "bank_details": "Bank details",
            "logo": "Logo",
            "receipt_footer": "Receipt footer",
            "cashier_max_discount_percent": "Cashier discount limit (%)",
        }
        help_texts = {
            "name": "Shown on receipts and invoices.",
            "phone": "Digits only, 7 to 15 characters.",
            "gstin": "Leave blank if the shop is not GST registered. When filled, bills are titled TAX INVOICE.",
            "logo": "Optional image shown on receipts and invoices. Maximum file size: 2 MB.",
            "receipt_footer": "A short thank-you line at the bottom of every bill.",
            "cashier_max_discount_percent": "The most a cashier may discount a bill, as a percent of the bill. Admins have no limit. Applies from the next bill.",
        }
        widgets = {
            "street_name": forms.Textarea(attrs={"rows": 2}),
            "bank_details": forms.Textarea(attrs={"rows": 3}),
            "country": forms.TextInput(attrs={"list": "store-country-options"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"

    def clean_name(self):
        return (self.cleaned_data.get("name") or "").strip()

    def clean_gstin(self):
        return (self.cleaned_data.get("gstin") or "").strip().upper()

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        if logo and logo.size > 2 * 1024 * 1024:
            raise forms.ValidationError("Logo file must be 2 MB or smaller.")
        return logo


def _clean_unique_username(username, *, exclude_pk=None):
    cleaned = (username or "").strip()
    if not cleaned:
        raise forms.ValidationError("Enter a username.")
    qs = User.objects.filter(username__iexact=cleaned)
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    if qs.exists():
        raise forms.ValidationError("A user with this username already exists.")
    return cleaned


def _validate_matching_passwords(form, pw1, pw2, *, pw1_field, pw2_field, user_obj):
    if pw1 and pw2 and pw1 != pw2:
        form.add_error(pw2_field, "The two password fields did not match.")
    elif pw1 or pw2:
        if not pw1:
            form.add_error(pw1_field, "Enter the password.")
            return
        if not pw2:
            form.add_error(pw2_field, "Confirm the password.")
            return
        try:
            validate_password(pw1, user=user_obj)
        except forms.ValidationError as exc:
            form.add_error(pw1_field, exc)


class StoreUserCreateForm(forms.Form):
    username = forms.CharField(max_length=150, label="Username")
    first_name = forms.CharField(max_length=150, required=False, label="First name")
    last_name = forms.CharField(max_length=150, required=False, label="Last name")
    role = forms.ChoiceField(choices=User.Role.choices, initial=User.Role.CASHIER, label="Role")
    phone = forms.CharField(max_length=15, required=False, label="Phone number")
    email = forms.EmailField(required=False, label="Email")
    password1 = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirm password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs["class"] = "form-select" if name == "role" else "form-control"

    def clean_username(self):
        return _clean_unique_username(self.cleaned_data.get("username"))

    def clean_email(self):
        return (self.cleaned_data.get("email") or "").strip().lower()

    def clean_phone(self):
        return (self.cleaned_data.get("phone") or "").strip()

    def clean(self):
        cleaned = super().clean()
        candidate = User(
            username=cleaned.get("username") or "",
            first_name=(cleaned.get("first_name") or "").strip(),
            last_name=(cleaned.get("last_name") or "").strip(),
            email=cleaned.get("email") or "",
        )
        _validate_matching_passwords(
            self,
            cleaned.get("password1"),
            cleaned.get("password2"),
            pw1_field="password1",
            pw2_field="password2",
            user_obj=candidate,
        )
        return cleaned

    def save(self):
        cd = self.cleaned_data
        role = cd["role"]
        return User.objects.create_user(
            username=cd["username"],
            password=cd["password1"],
            first_name=(cd.get("first_name") or "").strip(),
            last_name=(cd.get("last_name") or "").strip(),
            email=cd.get("email") or "",
            phone=cd.get("phone") or "",
            role=role,
            is_staff=(role == User.Role.ADMIN),
        )


class StoreUserUpdateForm(forms.ModelForm):
    new_password = forms.CharField(
        required=False,
        label="New password (optional)",
        help_text="Leave blank to keep the current password.",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    confirm_password = forms.CharField(
        required=False,
        label="Confirm new password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "role", "phone", "email", "is_active"]
        labels = {
            "first_name": "First name",
            "last_name": "Last name",
            "phone": "Phone number",
            "is_active": "Active",
        }

    def __init__(self, *args, acting_user=None, **kwargs):
        self.acting_user = acting_user
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = "form-check-input"
            elif name == "role":
                field.widget.attrs["class"] = "form-select"
            else:
                field.widget.attrs["class"] = "form-control"

    def clean_username(self):
        return _clean_unique_username(self.cleaned_data.get("username"), exclude_pk=self.instance.pk)

    def clean_email(self):
        return (self.cleaned_data.get("email") or "").strip().lower()

    def clean_phone(self):
        return (self.cleaned_data.get("phone") or "").strip()

    def clean(self):
        cleaned = super().clean()
        if self.acting_user and self.instance.pk == self.acting_user.pk:
            if not cleaned.get("is_active"):
                self.add_error("is_active", "You cannot deactivate your own logged-in account.")
            if not self.instance.is_superuser and cleaned.get("role") != User.Role.ADMIN:
                self.add_error("role", "You cannot remove Admin access from your own account.")

        candidate = User(
            pk=self.instance.pk,
            username=cleaned.get("username") or self.instance.username,
            first_name=(cleaned.get("first_name") or "").strip(),
            last_name=(cleaned.get("last_name") or "").strip(),
            email=cleaned.get("email") or "",
        )
        _validate_matching_passwords(
            self,
            cleaned.get("new_password"),
            cleaned.get("confirm_password"),
            pw1_field="new_password",
            pw2_field="confirm_password",
            user_obj=candidate,
        )
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.first_name = (user.first_name or "").strip()
        user.last_name = (user.last_name or "").strip()
        user.is_staff = user.is_superuser or user.role == User.Role.ADMIN
        new_pw = self.cleaned_data.get("new_password")
        if new_pw:
            user.set_password(new_pw)
        if commit:
            user.save()
        return user