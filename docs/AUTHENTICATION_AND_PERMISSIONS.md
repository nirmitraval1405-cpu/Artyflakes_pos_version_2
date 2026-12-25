# Artyflakes POS — Authentication, Roles & Permissions

> **Document Scope:** Section 8 (Authentication, Password Handling, Sessions, RBAC & Protection Mechanisms)

---

## 1. Custom User Model & Roles

Defined in `accounts/models.py:6-16` and wired via `AUTH_USER_MODEL = "accounts.User"` (`config/settings.py:191`).

```python
class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        CASHIER = "cashier", "Cashier"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CASHIER)
    phone = models.CharField(max_length=15, blank=True)

    @property
    def is_admin_role(self):
        return self.is_superuser or self.role == self.Role.ADMIN
```

- **No Django Group/Permission matrix or object-level library (like `django-guardian`) is used.** Authorization across the entire app relies on:
  1. `user.is_authenticated`
  2. `user.is_admin_role`
  3. Manual ownership checks (e.g. `sale.cashier_id == request.user.pk` in `pos/views.py:181` and `DownloadHistory` scoping in `core/views.py:21`).

---

## 2. Login, Logout, Passwords & Session Management

- **Login (`GET/POST /accounts/login/`):** `StaffLoginView` (`accounts/views.py:10-19`).
  - Uses Django's standard `AuthenticationForm` & PBKDF2 password hashing.
  - **"Keep me signed in" (`remember_me == "on"`):** Sets session cookie expiry to **14 days** (`14 * 24 * 60 * 60` seconds).
  - **Unchecked:** Sets expiry to `0` (expires when browser closes).
  - Redirects to `LOGIN_REDIRECT_URL = "dashboard:home"` (`/dashbord/`). Cashiers are immediately redirected by `dashboard.views.home()` to `pos:screen` (`/`).
- **Stale CSRF Login Recovery (`accounts/views.py:22-34`):** Configured via `CSRF_FAILURE_VIEW = "accounts.views.csrf_failure"`. If a user submits a stale login form, it redirects to `/accounts/login/?csrf_retry=1` (validating `next` with `url_has_allowed_host_and_scheme`) to issue a fresh CSRF token gracefully.
- **Logout (`POST /accounts/logout/`):** Built-in Django `LogoutView` (POST-only with CSRF token). Redirects to `accounts:login`.
- **Password Validators (`config/settings.py:143-156`):** All 4 standard Django validators enabled (`UserAttributeSimilarity`, `MinimumLength`, `CommonPassword`, `NumericPassword`).
- **Session Preservation on Self Password Change:** `storeconfig/views.py:94, 126` calls `update_session_auth_hash(request, target)` when an admin updates their own password.
- **POS Counter Lock (`pos/views.py:991-1009`):** `POST /api/lock/` sets `request.session["pos_locked"] = True`. Unlock checks `request.user.check_password()` with a 5-attempt limit (`pos_unlock_tries >= 5` → HTTP 429).
- **HTTPS Cookie Hardening (`config/settings.py:179-188`):** When `DJANGO_HTTPS=1`, enables `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, and 1-year HSTS.

---

## 3. Protection Mechanisms Used

| Mechanism | File | Behavior on Denial |
|---|---|---|
| `AdminRequiredMixin` | `core/permissions.py:4` | Used on CBVs in `storeconfig`, `people`, `inventory`, `purchase`, `promotions`, `expenses`, `reports`. Returns `403 Forbidden` (or redirects anonymous users to login). |
| `@login_required` + `if not request.user.is_admin_role: raise PermissionDenied` | `pos/views.py`, `inventory/views.py` | Returns `403 Forbidden` (`templates/403.html`). |
| `@login_required` + `return redirect("pos:screen")` | `dashboard/views.py:317`, `purchase/views.py:40,86,184,199,215` | Silently redirects Cashiers to POS screen instead of 403. |
| `@admin_only` / `@staff_only` decorators | `woosync/views.py:37-54` | Redirects anonymous to login; raises `PermissionDenied` for non-admin on `@admin_only`. |
| `_sale_for(request, pk)` | `pos/views.py:178-183` | Admins view any sale; Cashiers can only view/print/note their own sales (`Http404` otherwise). |
| `can_access_download(user, record)` | `core/downloads.py:88-93` | Admins download any file; Cashiers only their own files where `requires_admin=False`. |
| `@csrf_exempt` + `hmac.compare_digest()` | `woosync/views.py:669, 698` | Used exclusively on `/woo/webhook/products/` (HMAC-SHA256) and `/woo/worker/run/` (Bearer / `X-WooSync-Token`). |

---

## 4. Complete Role-Based Access Control (RBAC) Matrix

| Module / Action | Anonymous | Cashier | Admin / Superuser |
|---|---|---|---|
| Login / Logout / PWA Manifest & SW | ✅ | ✅ | ✅ |
| Dashboard KPIs & Charts (`/dashbord/`) | ❌ (Login) | ❌ (Redirect → POS) | ✅ |
| POS Screen, Search, Checkout, Lock/Unlock | ❌ | ✅ | ✅ |
| Held Sales (`list`/`save`/`resume`/`delete`) | ❌ | ✅ *(all staff's held sales)* | ✅ |
| Cash Drawer Log & Cash In/Out | ❌ | ✅ | ✅ |
| Sales List & Detail | ❌ | ✅ *(own sales only)* | ✅ *(all sales)* |
| Receipt / Invoice HTML & PDF | ❌ | ✅ *(own sales only)* | ✅ *(all sales)* |
| Sale Customer Reassignment & Bill Note | ❌ | ✅ *(own sales only)* | ✅ *(all sales)* |
| Credit Payments List & Collect | ❌ | ✅ *(all completed sales)* | ✅ |
| Void Sale / Return / Delete Sale / Delete Return | ❌ | ❌ (`403`) | ✅ |
| End-of-Day Report (`/end-of-day/`) | ❌ | ❌ (`403`) | ✅ |
| Print Settings Save (`/api/print-settings/`) | ❌ | ❌ (`403`) | ✅ |
| Product List, Stock List, Price Tags | ❌ | ✅ *(read-only)* | ✅ |
| Product Export CSV (`products.csv`) | ❌ | ✅ *(includes `cost_price`!)* | ✅ |
| Product CRUD, Import, Barcode, Bulk Delete/Purge | ❌ | ❌ (`403`) | ✅ |
| Stock Quick-Edit, Add/Count/Damage, Movements, Stock Export | ❌ | ❌ (`403`) | ✅ |
| Categories, Brands, Units CRUD | ❌ | ❌ (`403`) | ✅ |
| Purchases (List, Create, Pay, Cancel, Delete, Export) | ❌ | ❌ (Redirect → POS) | ✅ |
| Contacts Directory (`/people/*`) | ❌ | ❌ (`403`) | ✅ *(Cashiers can search/create via POS API)* |
| Promotions (`/promotions/*`) | ❌ | ❌ (`403` / Redirect) | ✅ |
| Expenses (`/expenses/*`) | ❌ | ❌ (`403`) | ✅ |
| All 31 Reports + GSTR-1 + GSTR-3B | ❌ | ❌ (`403`) | ✅ |
| Store Settings & Staff User Management | ❌ | ❌ (`403`) | ✅ |
| WooSync Console, Controls, Mapping, Preview, Log | ❌ | ❌ (`403`) | ✅ |
| Website Orders List, Detail & Mark Handled | ❌ | ✅ | ✅ |
| Website Order Stock Recheck | ❌ | ❌ (`403`) | ✅ |
| Download History (`/downloads/`) | ❌ | ✅ *(own non-admin exports)* | ✅ *(all exports)* |
| Django Admin (`/admin/`) | ❌ | ❌ | ✅ *(if `is_staff=True`)* |

---

## 5. User Creation & Safety Rules
- **CLI Superuser:** `python manage.py createsuperuser` creates a superuser (`is_admin_role` is `True` even if `role` defaults to `"cashier"`).
- **In-App User Creation (`storeconfig/forms.py:137-149`):** Admins create staff via `/settings/users/`. Sets `is_staff = (role == "admin")`.
- **Self-Lockout Prevention:** An admin cannot deactivate themselves, delete themselves, or (unless superuser) demote themselves to `cashier`.
- **Authorization Gaps Found:** See [TECHNICAL_ISSUES_AND_LIMITATIONS.md](TECHNICAL_ISSUES_AND_LIMITATIONS.md) for details on cashier `price` override in checkout, `product_export` exposing `cost_price` to cashiers, cross-user `HeldSale` access, and `pos_locked` bypass on secondary POS endpoints.
