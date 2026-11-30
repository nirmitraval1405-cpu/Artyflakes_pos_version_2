import json
from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from inventory.models import Brand, Category, Product, Unit
from inventory.search import search_products
from inventory.utils.barcode_generator import (
    BARCODE_FORMAT, create_barcode_image, ensure_barcode_image, generate_barcode,
    get_barcode_image_name, validate_barcode,
)
from woosync.models import ProductSyncConflict, ProductSyncJob, WooLink


class ProductUpdateAndSearchTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(username="admin", password="secret", role=User.Role.ADMIN)
        self.client.force_login(self.admin)
        Unit.objects.get_or_create(code="pcs", defaults={"name": "Pieces", "allow_fraction": False})
        Unit.objects.get_or_create(code="set", defaults={"name": "Set", "allow_fraction": False})
        self.cat = Category.objects.create(name="Resin Moulds")
        self.brand = Brand.objects.create(name="Artyflakes")

    def test_create_and_update_product_with_legacy_empty_dimensions(self):
        # Create via form view
        resp = self.client.post(
            reverse("inventory:product_create"),
            {
                "name": "Champagne Pipe Cleaner",
                "description": "Soft craft wire",
                "short_description": "Craft wire",
                "category": str(self.cat.pk),
                "brand": str(self.brand.pk),
                "barcode": "",
                "code": "RAW22-A067",
                "unit": "pcs",
                "track_stock": "on",
                "opening_stock": "6",
                "cost_price": "40.00",
                "sale_price": "80.00",
                "mrp": "100.00",
                "gst_rate": "18.00",
                "hsn_code": "5609",
                "woo_tax_class": "",
                "weight": "0.1",
                "dimensions": "",
                "attributes": "[]",
                "tags_text": "craft, wire",
                "min_stock": "2",
                "is_active": "on",
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        product = Product.objects.get(code="RAW22-A067")
        self.assertEqual(product.sale_price, Decimal("80.00"))
        self.assertEqual(product.dimensions, {})

        # Simulate WooCommerce-imported empty dimensions dict
        Product.objects.filter(pk=product.pk).update(dimensions={"length": "", "width": "", "height": ""})
        product.refresh_from_db()

        edit_url = reverse("inventory:product_update", args=[product.pk])
        get_resp = self.client.get(edit_url)
        self.assertEqual(get_resp.status_code, 200)
        # Must NOT render raw Python dict repr in the dimensions input
        self.assertNotContains(get_resp, "&#x27;width&#x27;")
        self.assertNotContains(get_resp, "{'width'")

        post_resp = self.client.post(
            edit_url,
            {
                "name": "Champagne Pipe Cleaner Updated",
                "description": "Updated description",
                "short_description": "Updated short",
                "category": str(self.cat.pk),
                "brand": str(self.brand.pk),
                "barcode": "8901234567890",
                "code": "RAW22-A067-NEW",
                "unit": "set",
                "track_stock": "on",
                "cost_price": "45.00",
                "sale_price": "90.00",
                "mrp": "110.00",
                "gst_rate": "12.00",
                "hsn_code": "5609",
                "woo_tax_class": "reduced-rate",
                "weight": "0.2",
                "dimensions": "",
                "attributes": '[{"name": "Color", "options": ["Champagne"]}]',
                "tags_text": "craft, updated",
                "min_stock": "5",
                "is_active": "on",
            },
            follow=True,
        )
        self.assertEqual(post_resp.status_code, 200)
        self.assertContains(post_resp, "Product updated.")
        product.refresh_from_db()
        self.assertEqual(product.name, "Champagne Pipe Cleaner Updated")
        self.assertEqual(product.code, "RAW22-A067-NEW")
        self.assertEqual(product.barcode, "8901234567890")
        self.assertEqual(product.sale_price, Decimal("90.00"))
        self.assertEqual(product.mrp, Decimal("110.00"))
        self.assertEqual(product.unit, "set")
        self.assertEqual(product.dimensions, {})
        self.assertEqual(product.woo_tags, [{"name": "craft"}, {"name": "updated"}])

    def test_sku_and_barcode_uniqueness_validation(self):
        p1 = Product.objects.create(name="Item One", code="SKU-100", barcode="BC-100", sale_price=10, mrp=20)
        p2 = Product.objects.create(name="Item Two", code="SKU-200", barcode="BC-200", sale_price=10, mrp=20)

        resp = self.client.post(
            reverse("inventory:product_update", args=[p2.pk]),
            {
                "name": "Item Two",
                "code": "sku-100",
                "barcode": "bc-100",
                "unit": "pcs",
                "track_stock": "on",
                "cost_price": "5",
                "sale_price": "10",
                "mrp": "20",
                "gst_rate": "0",
                "attributes": "[]",
                "min_stock": "0",
                "is_active": "on",
            },
        )
        self.assertEqual(resp.status_code, 200)
        form = resp.context["form"]
        self.assertIn("code", form.errors)
        self.assertIn("barcode", form.errors)
        p2.refresh_from_db()
        self.assertEqual(p2.code, "SKU-200")
        self.assertEqual(p2.barcode, "BC-200")

        with self.assertRaises(ValidationError):
            validate_barcode("BC-100", exclude_pk=p2.pk)

    def test_woosync_does_not_queue_spurious_dimensions_on_unrelated_edit(self):
        p = Product.objects.create(
            name="Woo Product",
            code="WOO-1",
            barcode="",
            sale_price=Decimal("100.00"),
            mrp=Decimal("120.00"),
            dimensions={"length": "", "width": "", "height": ""},
        )
        WooLink.objects.create(
            product=p,
            sell_online=True,
            woo_product_id=501,
            woo_type="simple",
            last_synced_data={"dimensions": {"length": "", "width": "", "height": ""}},
        )
        ProductSyncJob.objects.all().delete()

        # Save product updating only barcode (non-Woo field) and empty dimensions
        self.client.post(
            reverse("inventory:product_update", args=[p.pk]),
            {
                "name": "Woo Product",
                "code": "WOO-1",
                "barcode": "987654321012",
                "unit": "pcs",
                "track_stock": "on",
                "cost_price": "0",
                "sale_price": "100.00",
                "mrp": "120.00",
                "gst_rate": "0",
                "dimensions": "",
                "attributes": "[]",
                "min_stock": "0",
                "is_active": "on",
            },
        )
        self.assertEqual(ProductSyncJob.objects.filter(product=p).count(), 0)
        self.assertEqual(ProductSyncConflict.objects.filter(product=p).count(), 0)

        # Updating SKU and price queues WooSync with exact changed fields
        self.client.post(
            reverse("inventory:product_update", args=[p.pk]),
            {
                "name": "Woo Product",
                "code": "WOO-1-REV",
                "barcode": "987654321012",
                "unit": "pcs",
                "track_stock": "on",
                "cost_price": "0",
                "sale_price": "95.00",
                "mrp": "120.00",
                "gst_rate": "0",
                "dimensions": "",
                "attributes": "[]",
                "min_stock": "0",
                "is_active": "on",
            },
        )
        job = ProductSyncJob.objects.filter(product=p, direction="pos").latest("id")
        self.assertIn("sku", job.payload["fields"])
        self.assertIn("sale_price", job.payload["fields"])
        self.assertNotIn("dimensions", job.payload["fields"])

    def test_code128_generation_preview_and_existing_preservation(self):
        self.assertEqual(BARCODE_FORMAT, "code128")
        with TemporaryDirectory() as tmpdir, override_settings(MEDIA_ROOT=tmpdir):
            generated = generate_barcode(sku="RAW22-A067")
            self.assertEqual(generated, "RAW22-A067")

            filename = create_barcode_image(generated)
            self.assertTrue(filename.startswith("barcodes/"))
            with open(f"{tmpdir}/{filename}", "rb") as fh:
                im = Image.open(BytesIO(fh.read()))
                self.assertEqual(im.format, "PNG")
                self.assertGreaterEqual(im.width, 300)
                self.assertGreaterEqual(im.height, 150)

            # Generate endpoint + preview endpoint
            resp = self.client.post(reverse("inventory:barcode_generate"), {"code": ""})
            self.assertEqual(resp.status_code, 200)
            payload = resp.json()
            self.assertEqual(len(payload["barcode"]), 12)
            self.assertTrue(payload["image_url"].endswith(".png"))

            # Existing product with barcode keeps its value on edit page and gets preview URL
            existing = Product.objects.create(
                name="Existing Barcode Product", code="EX-1", barcode="CUSTOM-C128-99", sale_price=50, mrp=60
            )
            edit_resp = self.client.get(reverse("inventory:product_update", args=[existing.pk]))
            self.assertEqual(edit_resp.status_code, 200)
            expected_name = get_barcode_image_name("CUSTOM-C128-99")
            self.assertIn(expected_name.split("/")[-1], edit_resp.context["barcode_image_url"])
            existing.refresh_from_db()
            self.assertEqual(existing.barcode, "CUSTOM-C128-99")

            # Preview endpoint validates scanned barcode without mutating DB
            prev_resp = self.client.post(
                reverse("inventory:barcode_preview"),
                {"barcode": "SCAN-128-TEST", "exclude_pk": str(existing.pk)},
            )
            self.assertEqual(prev_resp.status_code, 200)
            self.assertEqual(prev_resp.json()["barcode"], "SCAN-128-TEST")
            existing.refresh_from_db()
            self.assertEqual(existing.barcode, "CUSTOM-C128-99")

            # ensure_barcode_image reuses existing file
            self.assertEqual(ensure_barcode_image("SCAN-128-TEST"), get_barcode_image_name("SCAN-128-TEST"))

    def test_sku_and_barcode_search_across_interfaces(self):
        p1 = Product.objects.create(name="Pipe Cleaner Beige", code="RAW22-A067", barcode="111222333444", sale_price=25, mrp=30)
        p2 = Product.objects.create(name="Glitter Mould", code="GLM-990", barcode="555666777888", sale_price=150, mrp=200)

        # Partial SKU, full SKU, multi-token, and barcode via shared helper
        self.assertEqual(list(search_products(Product.objects.all(), "A067")), [p1])
        self.assertEqual(list(search_products(Product.objects.all(), "RAW22-A067")), [p1])
        self.assertEqual(list(search_products(Product.objects.all(), "Pipe RAW22")), [p1])
        self.assertEqual(list(search_products(Product.objects.all(), "555666")), [p2])

        # POS API search (full SKU exact=True, partial SKU, barcode)
        pos_url = reverse("pos:product_search")
        r_full = self.client.get(pos_url, {"q": "RAW22-A067"}).json()["results"]
        self.assertEqual(r_full[0]["id"], p1.pk)
        self.assertTrue(r_full[0]["exact"])

        r_partial = self.client.get(pos_url, {"q": "A067"}).json()["results"]
        self.assertEqual([r["id"] for r in r_partial], [p1.pk])

        r_bc = self.client.get(pos_url, {"q": "555666777888"}).json()["results"]
        self.assertEqual(r_bc[0]["id"], p2.pk)
        self.assertTrue(r_bc[0]["exact"])

        # Inventory product list & stock list
        inv_resp = self.client.get(reverse("inventory:product_list"), {"q": "A067"})
        self.assertContains(inv_resp, "Pipe Cleaner Beige")
        self.assertNotContains(inv_resp, "Glitter Mould")

        stock_resp = self.client.get(reverse("inventory:stock_list"), {"q": "GLM-99"})
        self.assertContains(stock_resp, "Glitter Mould")
        self.assertNotContains(stock_resp, "Pipe Cleaner Beige")

        # WooSync products search includes barcode and partial SKU
        woo_resp = self.client.get(reverse("woosync:products"), {"q": "555666777888"})
        self.assertContains(woo_resp, "Glitter Mould")

        # Price tags page contains both products, preselected ids, and CODE128 default
        pt_resp = self.client.get(reverse("inventory:price_tags"))
        self.assertEqual(pt_resp.status_code, 200)
        self.assertContains(pt_resp, "RAW22-A067")
        self.assertContains(pt_resp, "111222333444")
        self.assertContains(pt_resp, '<option value="CODE128">CODE 128</option>')

    def test_product_form_template_prevents_scanner_submit(self):
        p = Product.objects.create(name="Scanner Test", code="SCN-1", sale_price=10, mrp=15)
        resp = self.client.get(reverse("inventory:product_update", args=[p.pk]))
        self.assertContains(resp, "data-preview-url")
        self.assertContains(resp, "lastScanCompletedAt")
        self.assertContains(resp, "waitForModalShown")
