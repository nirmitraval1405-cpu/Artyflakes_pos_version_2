from django import forms

from .models import Contact


class ContactForm(forms.ModelForm):
    class Meta:
        model = Contact
        fields = [
            "name", "code", "is_customer", "is_supplier", "phone", "email",
            "gstin", "address", "shipping_address", "city", "country", "notes", "is_active",
        ]
        help_texts = {
            "code": "Leave blank to auto-generate (CS-00001).",
            "gstin": "Optional. Only needed for business customers or suppliers.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._original_phone = " ".join((self.instance.phone or "").split()) if self.instance.pk else ""
        self._original_email = (self.instance.email or "").strip().lower() if self.instance.pk else ""
        for field in self.fields.values():
            w = field.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs["class"] = "form-check-input"
            elif isinstance(w, forms.Select):
                w.attrs["class"] = "form-select"
            else:
                w.attrs["class"] = "form-control"
            if isinstance(w, forms.Textarea):
                w.attrs["rows"] = 2

    def clean_code(self):
        value = (self.cleaned_data.get("code") or "").strip()
        if not value:
            return None
        qs = Contact.objects.filter(code__iexact=value)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("A customer or supplier with this code already exists.")
        return value

    def clean_phone(self):
        value = " ".join((self.cleaned_data.get("phone") or "").split())
        if value and (not self.instance.pk or value != self._original_phone):
            qs = Contact.objects.filter(is_system=False, phone=value)
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError("A contact with this phone number already exists.")
        return value

    def clean_email(self):
        value = (self.cleaned_data.get("email") or "").strip().lower()
        if value and (not self.instance.pk or value != self._original_email):
            qs = Contact.objects.filter(is_system=False, email__iexact=value)
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError("A contact with this email address already exists.")
        return value

    def clean_gstin(self):
        return (self.cleaned_data.get("gstin") or "").strip().upper()