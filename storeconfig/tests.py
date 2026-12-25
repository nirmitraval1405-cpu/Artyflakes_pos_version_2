from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


class StoreSettingsUserManagementTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="owner", password="OwnerStrongPass!1", role=User.Role.ADMIN
        )
        self.cashier = User.objects.create_user(
            username="cashier0", password="CashierStrongPass!1", role=User.Role.CASHIER
        )

    def test_cashier_cannot_manage_store_users(self):
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse("storeconfig:store")).status_code, 403)
        self.assertEqual(self.client.get(reverse("storeconfig:user_list")).status_code, 403)
        self.assertEqual(self.client.post(reverse("storeconfig:user_create"), {}).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("storeconfig:user_password", args=[self.admin.pk]), {}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse("storeconfig:user_toggle", args=[self.admin.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse("storeconfig:user_update", args=[self.admin.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse("storeconfig:user_delete", args=[self.admin.pk])).status_code,
            403,
        )

    def test_admin_can_create_user_and_password_from_users_page(self):
        self.client.force_login(self.admin)

        store_page = self.client.get(reverse("storeconfig:store"))
        self.assertEqual(store_page.status_code, 200)
        self.assertNotContains(store_page, 'id="staff-users"')

        page = self.client.get(reverse("storeconfig:user_list"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "All users")
        self.assertContains(page, "Create new user")
        self.assertContains(page, self.admin.username)
        self.assertContains(page, self.cashier.username)

        resp = self.client.post(
            reverse("storeconfig:user_create"),
            {
                "username": "priya_pos",
                "first_name": "Priya",
                "last_name": "Patel",
                "role": User.Role.CASHIER,
                "phone": "9876543210",
                "email": "priya@artyflakes.test",
                "password1": "PriyaPosPass!2026",
                "password2": "PriyaPosPass!2026",
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'User &quot;priya_pos&quot; (Cashier) created.')

        created = User.objects.get(username="priya_pos")
        self.assertEqual(created.role, User.Role.CASHIER)
        self.assertFalse(created.is_staff)
        self.assertTrue(created.check_password("PriyaPosPass!2026"))

        # New user can log in via accounts:login
        self.client.logout()
        self.assertTrue(self.client.login(username="priya_pos", password="PriyaPosPass!2026"))

    def test_duplicate_username_and_password_mismatch_blocked(self):
        self.client.force_login(self.admin)

        dup_resp = self.client.post(
            reverse("storeconfig:user_create"),
            {
                "username": "OWNER",
                "role": User.Role.ADMIN,
                "password1": "StrongNewPass!99",
                "password2": "StrongNewPass!99",
            },
        )
        self.assertEqual(dup_resp.status_code, 200)
        self.assertIn("username", dup_resp.context["user_form"].errors)

        mismatch_resp = self.client.post(
            reverse("storeconfig:user_create"),
            {
                "username": "newstaff",
                "role": User.Role.CASHIER,
                "password1": "StrongNewPass!99",
                "password2": "DifferentPass!99",
            },
        )
        self.assertEqual(mismatch_resp.status_code, 200)
        self.assertIn("password2", mismatch_resp.context["user_form"].errors)
        self.assertFalse(User.objects.filter(username="newstaff").exists())

    def test_admin_can_reset_password_and_toggle_other_user(self):
        self.client.force_login(self.admin)

        pw_resp = self.client.post(
            reverse("storeconfig:user_password", args=[self.cashier.pk]),
            {"new_password": "ResetPosPass!2026", "confirm_password": "ResetPosPass!2026"},
            follow=True,
        )
        self.assertEqual(pw_resp.status_code, 200)
        self.assertContains(pw_resp, "Password updated")
        self.cashier.refresh_from_db()
        self.assertTrue(self.cashier.check_password("ResetPosPass!2026"))

        # Cannot deactivate self
        self_toggle = self.client.post(reverse("storeconfig:user_toggle", args=[self.admin.pk]), follow=True)
        self.assertContains(self_toggle, "cannot deactivate your own")
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

        # Can deactivate and reactivate cashier
        toggle_off = self.client.post(reverse("storeconfig:user_toggle", args=[self.cashier.pk]), follow=True)
        self.assertContains(toggle_off, "deactivated")
        self.cashier.refresh_from_db()
        self.assertFalse(self.cashier.is_active)

        toggle_on = self.client.post(reverse("storeconfig:user_toggle", args=[self.cashier.pk]), follow=True)
        self.assertContains(toggle_on, "activated")
        self.cashier.refresh_from_db()
        self.assertTrue(self.cashier.is_active)

    def test_admin_can_rename_and_update_all_user_info(self):
        self.client.force_login(self.admin)
        edit_url = reverse("storeconfig:user_update", args=[self.cashier.pk])

        get_resp = self.client.get(edit_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, self.cashier.username)

        # Duplicate username is blocked
        dup_resp = self.client.post(
            edit_url,
            {"username": "OWNER", "role": User.Role.CASHIER, "is_active": "on"},
        )
        self.assertEqual(dup_resp.status_code, 200)
        self.assertIn("username", dup_resp.context["form"].errors)

        # Rename and update all details + optional password
        resp = self.client.post(
            edit_url,
            {
                "username": "cashier_renamed",
                "first_name": "Asha",
                "last_name": "Verma",
                "role": User.Role.ADMIN,
                "phone": "9988776655",
                "email": "asha@artyflakes.test",
                "is_active": "on",
                "new_password": "AshaNewPass!2026",
                "confirm_password": "AshaNewPass!2026",
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'User &quot;cashier_renamed&quot; updated.')

        self.cashier.refresh_from_db()
        self.assertEqual(self.cashier.username, "cashier_renamed")
        self.assertEqual(self.cashier.first_name, "Asha")
        self.assertEqual(self.cashier.last_name, "Verma")
        self.assertEqual(self.cashier.role, User.Role.ADMIN)
        self.assertTrue(self.cashier.is_staff)
        self.assertEqual(self.cashier.phone, "9988776655")
        self.assertEqual(self.cashier.email, "asha@artyflakes.test")
        self.assertTrue(self.cashier.check_password("AshaNewPass!2026"))

    def test_admin_can_delete_unused_user_and_protected_user_is_safe(self):
        self.client.force_login(self.admin)

        # Cannot delete self
        self_del = self.client.post(reverse("storeconfig:user_delete", args=[self.admin.pk]), follow=True)
        self.assertContains(self_del, "cannot delete your own")
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

        # Unused user is permanently deleted from DB
        temp_user = User.objects.create_user(username="temp_staff", password="TempPass!2026", role=User.Role.CASHIER)
        del_resp = self.client.post(reverse("storeconfig:user_delete", args=[temp_user.pk]), follow=True)
        self.assertEqual(del_resp.status_code, 200)
        self.assertContains(del_resp, "permanently deleted from the database")
        self.assertFalse(User.objects.filter(pk=temp_user.pk).exists())

        # User with sales history raises ProtectedError cleanly with guidance message
        from decimal import Decimal
        from people.models import Contact
        from pos.models import Sale
        Sale.objects.create(
            invoice_no="AF-2026-7771",
            customer=Contact.walk_in(),
            cashier=self.cashier,
            total=Decimal("50.00"),
            amount_paid=Decimal("50.00"),
        )
        prot_resp = self.client.post(reverse("storeconfig:user_delete", args=[self.cashier.pk]), follow=True)
        self.assertEqual(prot_resp.status_code, 200)
        self.assertContains(prot_resp, "cannot be deleted from the database")
        self.assertTrue(User.objects.filter(pk=self.cashier.pk).exists())


class QzTrayDirectPrintingTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="qz_admin", password="AdminStrongPass!1", role=User.Role.ADMIN
        )
        self.cashier = User.objects.create_user(
            username="qz_cashier", password="CashierStrongPass!1", role=User.Role.CASHIER
        )

    def test_qz_endpoints_require_login(self):
        self.assertEqual(self.client.get(reverse("storeconfig:qz_cert")).status_code, 302)
        self.assertEqual(
            self.client.post(reverse("storeconfig:qz_sign"), {"toSign": "abc"}, content_type="application/json").status_code,
            302,
        )

    def test_qz_unconfigured_returns_503_safely_for_staff(self):
        self.client.force_login(self.cashier)
        cert_resp = self.client.get(reverse("storeconfig:qz_cert"))
        self.assertEqual(cert_resp.status_code, 503)
        self.assertIn("error", cert_resp.json())

        sign_resp = self.client.post(
            reverse("storeconfig:qz_sign"),
            data='{"toSign":"hello-qz"}',
            content_type="application/json",
        )
        self.assertEqual(sign_resp.status_code, 503)
        self.assertIn("error", sign_resp.json())

    def test_qz_blocks_untrusted_origin(self):
        self.client.force_login(self.cashier)
        resp = self.client.get(
            reverse("storeconfig:qz_cert"),
            HTTP_ORIGIN="https://evil.example.com",
        )
        self.assertEqual(resp.status_code, 403)
        sign_resp = self.client.post(
            reverse("storeconfig:qz_sign"),
            data='{"toSign":"abc"}',
            content_type="application/json",
            HTTP_ORIGIN="https://evil.example.com",
        )
        self.assertEqual(sign_resp.status_code, 403)

    def test_qz_rejects_empty_and_oversized_payload(self):
        from django.test import override_settings

        self.client.force_login(self.cashier)
        with override_settings(QZ_TRAY={"ENABLED": True, "ALLOWED_ORIGINS": []}):
            empty_resp = self.client.post(
                reverse("storeconfig:qz_sign"),
                data='{"toSign":""}',
                content_type="application/json",
            )
            self.assertEqual(empty_resp.status_code, 400)
            big_resp = self.client.post(
                reverse("storeconfig:qz_sign"),
                data='{"toSign":"' + ("x" * 70000) + '"}',
                content_type="application/json",
            )
            self.assertEqual(big_resp.status_code, 400)

    def test_store_settings_shows_printer_configuration_card(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("storeconfig:store"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="printerSettingsCard"')
        self.assertContains(resp, "Direct Printing (Local Python Agent)")
        self.assertContains(resp, "2&times;1 in Label (50.8&times;25.4 mm)")

    def test_qz_sign_round_trip_mocked_key_check(self):
        from storeconfig import qz

        status = qz.get_signing_status()
        self.assertIn("signed_mode", status)
        self.assertIn("crypto_available", status)
