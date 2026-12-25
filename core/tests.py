from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.downloads import cleanup_expired_downloads, resolve_private_path, serve_recorded_download
from core.models import DownloadHistory
from inventory.models import Product
from people.models import Contact
from pos.models import Sale, SaleItem
from storeconfig.models import StoreSettings

User = get_user_model()


class DownloadManagerTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="dm_admin", password="secret", role=User.Role.ADMIN)
        self.cashier = User.objects.create_user(username="dm_cashier", password="secret", role=User.Role.CASHIER)
        self.other_cashier = User.objects.create_user(username="dm_cashier2", password="secret", role=User.Role.CASHIER)

        self.customer = Contact.objects.create(name="Kiran Patel", phone="9876543210")
        self.product = Product.objects.create(
            name="Resin Kit", code="RSN-100", sale_price=Decimal("250.00"), mrp=Decimal("300.00")
        )
        self.admin_sale = Sale.objects.create(
            invoice_no="AF-2026-5001",
            customer=self.customer,
            cashier=self.admin,
            total=Decimal("250.00"),
            amount_paid=Decimal("250.00"),
        )
        SaleItem.objects.create(
            sale=self.admin_sale,
            product=self.product,
            product_name=self.product.name,
            product_code=self.product.code,
            unit="pcs",
            quantity=Decimal("1.000"),
            unit_price=Decimal("250.00"),
            mrp=Decimal("300.00"),
            line_total=Decimal("250.00"),
        )
        self.cashier_sale = Sale.objects.create(
            invoice_no="AF-2026-5002",
            customer=self.customer,
            cashier=self.cashier,
            total=Decimal("250.00"),
            amount_paid=Decimal("250.00"),
        )
        SaleItem.objects.create(
            sale=self.cashier_sale,
            product=self.product,
            product_name=self.product.name,
            product_code=self.product.code,
            unit="pcs",
            quantity=Decimal("1.000"),
            unit_price=Decimal("250.00"),
            mrp=Decimal("300.00"),
            line_total=Decimal("250.00"),
        )

    def test_navbar_download_icon_and_dropdown_present(self):
        self.client.force_login(self.admin)
        for url in (reverse("dashboard:home"), reverse("pos:screen"), reverse("core:download_list")):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, 'id="dmTrigger"')
            self.assertContains(resp, 'id="dmDropdown"')
            self.assertContains(resp, reverse("core:download_recent"))
            self.assertContains(resp, reverse("core:download_clear"))

    def test_pdf_excel_csv_downloads_record_history_and_download_again(self):
        with TemporaryDirectory() as dl_dir, TemporaryDirectory() as media_dir:
            with override_settings(PRIVATE_DOWNLOAD_ROOT=Path(dl_dir), MEDIA_ROOT=Path(media_dir)):
                store = StoreSettings.load()
                store.gstin = "24ABCDE1234F1Z5"
                store.save()

                self.client.force_login(self.admin)

                # 1. Invoice & Receipt PDF downloads
                inv_resp = self.client.get(reverse("pos:invoice_pdf", args=[self.admin_sale.pk]))
                self.assertEqual(inv_resp.status_code, 200)
                self.assertIn("attachment;", inv_resp["Content-Disposition"])
                inv_bytes = b"".join(inv_resp.streaming_content)
                self.assertTrue(inv_bytes.startswith(b"%PDF-1.4"))
                inv_resp.close()

                rec_resp = self.client.get(reverse("pos:receipt_pdf", args=[self.admin_sale.pk]))
                self.assertEqual(rec_resp.status_code, 200)
                rec_bytes = b"".join(rec_resp.streaming_content)
                self.assertTrue(rec_bytes.startswith(b"%PDF-1.4"))
                rec_resp.close()

                # 2. Report PDF and CSV downloads
                rep_pdf = self.client.get(reverse("reports:view", args=["sales-daily-sales"]), {"format": "pdf"})
                self.assertEqual(rep_pdf.status_code, 200)
                self.assertTrue(b"".join(rep_pdf.streaming_content).startswith(b"%PDF-1.4"))
                rep_pdf.close()

                rep_csv = self.client.get(reverse("reports:view", args=["sales-daily-sales"]), {"format": "csv"})
                self.assertEqual(rep_csv.status_code, 200)
                self.assertIn("attachment;", rep_csv["Content-Disposition"])
                rep_csv.close()

                # 3. Excel download (GSTR-1)
                xlsx_resp = self.client.get(reverse("reports:gstr1_download"), {"month": "2026-11"})
                self.assertEqual(xlsx_resp.status_code, 200)
                self.assertIn(".xlsx", xlsx_resp["Content-Disposition"])
                xlsx_bytes = b"".join(xlsx_resp.streaming_content)
                self.assertTrue(xlsx_bytes.startswith(b"PK"))
                xlsx_resp.close()

                # 4. CSV exports (inventory, stock, people, purchases, expenses)
                for url_name in (
                    "inventory:product_export",
                    "inventory:stock_export",
                    "people:contact_export",
                    "purchase:export",
                    "expenses:export",
                ):
                    exp = self.client.get(reverse(url_name))
                    self.assertEqual(exp.status_code, 200, url_name)
                    self.assertIn("attachment;", exp["Content-Disposition"])
                    exp.close()

                # Stored privately outside MEDIA_ROOT
                self.assertEqual(list(Path(media_dir).rglob("*")), [])
                self.assertEqual(DownloadHistory.objects.count(), 10)
                self.assertEqual(
                    DownloadHistory.objects.filter(status=DownloadHistory.Status.COMPLETED).count(),
                    10,
                )

                # Recent downloads JSON API
                recent = self.client.get(reverse("core:download_recent")).json()
                self.assertEqual(len(recent["items"]), 8)
                self.assertEqual(recent["total_count"], 10)

                # Download again does NOT duplicate file on disk or add extra history rows
                inv_item = DownloadHistory.objects.get(file_name="AF-2026-5001_invoice.pdf")
                stored_files_before = list(Path(dl_dir).rglob("*"))
                again = self.client.get(reverse("core:download_file", args=[inv_item.token]))
                self.assertEqual(again.status_code, 200)
                again_bytes = b"".join(again.streaming_content)
                again.close()
                self.assertEqual(again_bytes, inv_bytes)
                self.assertEqual(DownloadHistory.objects.count(), 10)
                self.assertEqual(list(Path(dl_dir).rglob("*")), stored_files_before)

    def test_failed_downloads_are_recorded_properly(self):
        with TemporaryDirectory() as dl_dir:
            with override_settings(PRIVATE_DOWNLOAD_ROOT=Path(dl_dir)):
                store = StoreSettings.load()
                store.gstin = ""
                store.save()

                self.client.force_login(self.admin)
                # GSTR-1 fails when GSTIN is missing
                resp = self.client.get(reverse("reports:gstr1_download"), {"month": "2026-11"})
                self.assertEqual(resp.status_code, 302)
                failed = DownloadHistory.objects.filter(status=DownloadHistory.Status.FAILED).first()
                self.assertIsNotNone(failed)
                self.assertIn("GSTIN", failed.error_message)

                # Producer exception also records Failed and cleans up partial file
                rf = self.client.get(reverse("core:download_recent")).wsgi_request
                rf.user = self.admin

                def broken(fh, set_progress):
                    fh.write(b"partial")
                    raise RuntimeError("disk generation error")

                with self.assertRaises(RuntimeError):
                    serve_recorded_download(
                        rf,
                        file_name="broken.csv",
                        content_type="text/csv",
                        producer=broken,
                        requires_admin=True,
                    )
                broken_rec = DownloadHistory.objects.get(file_name="broken.csv")
                self.assertEqual(broken_rec.status, DownloadHistory.Status.FAILED)
                self.assertEqual(broken_rec.file_path, "")
                self.assertEqual(list(Path(dl_dir).rglob("*.csv")), [])

                # Failed record cannot be downloaded via download_file
                dl_resp = self.client.get(reverse("core:download_file", args=[broken_rec.token]), follow=True)
                self.assertContains(dl_resp, "not available for download")

    def test_cashier_and_admin_permissions_and_clear_history(self):
        with TemporaryDirectory() as dl_dir:
            with override_settings(PRIVATE_DOWNLOAD_ROOT=Path(dl_dir)):
                # Admin generates a restricted financial report
                self.client.force_login(self.admin)
                rep = self.client.get(reverse("reports:view", args=["sales-daily-sales"]), {"format": "csv"})
                rep.close()
                admin_rec = DownloadHistory.objects.get(file_name="sales-daily-sales.csv")
                self.assertTrue(admin_rec.requires_admin)

                # Cashier generates their own invoice PDF + products CSV
                self.client.force_login(self.cashier)
                c_inv = self.client.get(reverse("pos:invoice_pdf", args=[self.cashier_sale.pk]))
                c_inv.close()
                c_prod = self.client.get(reverse("inventory:product_export"))
                c_prod.close()

                # Cashier cannot download admin's sale PDF or restricted report token
                self.assertEqual(
                    self.client.get(reverse("pos:invoice_pdf", args=[self.admin_sale.pk])).status_code,
                    404,
                )
                self.assertEqual(
                    self.client.get(reverse("core:download_file", args=[admin_rec.token])).status_code,
                    403,
                )

                # Cashier recent list only shows cashier's own non-admin downloads
                c_recent = self.client.get(reverse("core:download_recent")).json()
                self.assertEqual(
                    {i["file_name"] for i in c_recent["items"]},
                    {"AF-2026-5002_invoice.pdf", "products.csv"},
                )

                # Other cashier sees zero items and gets 403 on cashier's download token
                cashier_rec = DownloadHistory.objects.get(file_name="AF-2026-5002_invoice.pdf")
                self.client.force_login(self.other_cashier)
                self.assertEqual(
                    self.client.get(reverse("core:download_file", args=[cashier_rec.token])).status_code,
                    403,
                )
                self.assertEqual(self.client.get(reverse("core:download_recent")).json()["total_count"], 0)

                # Cashier clearing history only clears cashier's own items, preserving admin's report
                self.client.force_login(self.cashier)
                clr = self.client.post(
                    reverse("core:download_clear"),
                    HTTP_ACCEPT="application/json",
                    HTTP_X_REQUESTED_WITH="XMLHttpRequest",
                )
                self.assertEqual(clr.status_code, 200)
                self.assertEqual(clr.json()["cleared"], 2)
                self.assertTrue(DownloadHistory.objects.filter(pk=admin_rec.pk).exists())

                # Admin sees and can clear remaining history
                self.client.force_login(self.admin)
                self.assertEqual(self.client.get(reverse("core:download_recent")).json()["total_count"], 1)
                self.client.post(reverse("core:download_clear"), follow=True)
                self.assertEqual(DownloadHistory.objects.count(), 0)

    def test_expired_downloads_are_cleaned_up_safely(self):
        with TemporaryDirectory() as dl_dir:
            with override_settings(PRIVATE_DOWNLOAD_ROOT=Path(dl_dir)):
                self.client.force_login(self.admin)
                resp = self.client.get(reverse("inventory:product_export"))
                resp.close()

                rec = DownloadHistory.objects.get(file_name="products.csv")
                full_path = resolve_private_path(rec.file_path)
                self.assertTrue(full_path.is_file())

                # Mark expired
                DownloadHistory.objects.filter(pk=rec.pk).update(
                    expires_at=timezone.now() - timedelta(minutes=5)
                )

                # Attempting to download an expired file removes it cleanly
                dl_resp = self.client.get(reverse("core:download_file", args=[rec.token]), follow=True)
                self.assertContains(dl_resp, "expired")
                self.assertFalse(DownloadHistory.objects.filter(pk=rec.pk).exists())
                self.assertFalse(full_path.exists())

                # Also test cleanup_expired_downloads and management command
                resp2 = self.client.get(reverse("inventory:product_export"))
                resp2.close()
                rec2 = DownloadHistory.objects.get(file_name="products.csv")
                full_path2 = resolve_private_path(rec2.file_path)
                DownloadHistory.objects.filter(pk=rec2.pk).update(
                    expires_at=timezone.now() - timedelta(hours=1)
                )
                call_command("cleanup_downloads")
                self.assertFalse(DownloadHistory.objects.filter(pk=rec2.pk).exists())
                self.assertFalse(full_path2.exists())
                self.assertEqual(cleanup_expired_downloads(), 0)


class PwaTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="pwa_admin", password="pw", role="admin")
        self.cashier = User.objects.create_user(username="pwa_cashier", password="pw", role="cashier")

    def test_manifest_endpoint_and_icon_dimensions(self):
        from django.conf import settings
        from PIL import Image

        resp = self.client.get(reverse("pwa_manifest"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("application/manifest+json", resp["Content-Type"])
        data = resp.json()
        self.assertEqual(data["name"], "Artyflakes POS")
        self.assertEqual(data["short_name"], "Artyflakes")
        self.assertEqual(data["display"], "standalone")
        self.assertEqual(data["start_url"], "/")
        self.assertEqual(data["scope"], "/")
        self.assertEqual(data["theme_color"], "#504041")
        self.assertEqual(data["background_color"], "#FFF9F7")

        icons_by_key = {(i["sizes"], i["purpose"]): i["src"] for i in data["icons"]}
        self.assertIn(("192x192", "any"), icons_by_key)
        self.assertIn(("512x512", "any"), icons_by_key)
        self.assertIn(("512x512", "maskable"), icons_by_key)

        for (sizes, _), src in icons_by_key.items():
            w, h = (int(v) for v in sizes.split("x"))
            rel = src.removeprefix(settings.STATIC_URL).lstrip("/")
            icon_path = Path(settings.BASE_DIR) / "static" / rel
            self.assertTrue(icon_path.is_file(), f"Missing icon: {icon_path}")
            with Image.open(icon_path) as img:
                self.assertEqual(img.size, (w, h))

    def test_service_worker_and_offline_page(self):
        from django.conf import settings

        sw_resp = self.client.get(reverse("pwa_sw"))
        self.assertEqual(sw_resp.status_code, 200)
        self.assertIn("application/javascript", sw_resp["Content-Type"])
        self.assertEqual(sw_resp["Service-Worker-Allowed"], "/")
        self.assertIn("no-store", sw_resp["Cache-Control"])
        body = sw_resp.content.decode("utf-8")
        self.assertIn(settings.PWA_VERSION, body)
        self.assertIn("SKIP_WAITING", body)
        self.assertIn(reverse("pwa_offline"), body)
        self.assertIn('"/woo/"', body)
        self.assertIn('"/downloads/"', body)

        off_resp = self.client.get(reverse("pwa_offline"))
        self.assertEqual(off_resp.status_code, 200)
        self.assertContains(off_resp, "You are currently offline")
        self.assertContains(off_resp, "Try again")

    def test_pwa_markup_rendered_across_login_dashboard_pos_and_settings(self):
        login_resp = self.client.get(reverse("accounts:login"))
        self.assertEqual(login_resp.status_code, 200)
        self.assertContains(login_resp, reverse("pwa_manifest"))
        self.assertContains(login_resp, "js/pwa.js")

        self.client.force_login(self.cashier)
        pos_resp = self.client.get(reverse("pos:screen"))
        self.assertEqual(pos_resp.status_code, 200)
        self.assertContains(pos_resp, 'id="pwaInstallBtn"')
        self.assertContains(pos_resp, 'id="pwaUpdateBanner"')
        self.assertContains(pos_resp, reverse("pwa_manifest"))

        self.client.force_login(self.admin)
        dash_resp = self.client.get(reverse("dashboard:home"))
        self.assertEqual(dash_resp.status_code, 200)
        self.assertContains(dash_resp, 'id="pwaInstallBtn"')
        self.assertContains(dash_resp, 'id="pwaUpdateBanner"')

        cfg_resp = self.client.get(reverse("storeconfig:store"))
        self.assertEqual(cfg_resp.status_code, 200)
        self.assertContains(cfg_resp, 'id="pwaSettingsCard"')
        self.assertContains(cfg_resp, 'id="pwaInstructions"')

    def test_custom_404_page_rendered_when_debug_false(self):
        with override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver", "localhost"]):
            resp = self.client.get("/fjof-does-not-exist/")
        self.assertEqual(resp.status_code, 404)
        self.assertContains(resp, "Page not found", status_code=404)
        self.assertContains(resp, "Go to POS", status_code=404)
        self.assertNotContains(resp, "Using the URLconf defined in", status_code=404)

    def test_custom_403_page_rendered_on_permission_denied(self):
        self.client.force_login(self.cashier)
        resp = self.client.get(reverse("storeconfig:store"))
        self.assertEqual(resp.status_code, 403)
        self.assertContains(resp, "Access denied", status_code=403)
        self.assertContains(resp, "Go to POS", status_code=403)
