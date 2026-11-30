from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.models import Product, StockMovement, Unit
from inventory.stock import current_stock
from people.models import Contact
from pos.models import Sale, SaleItem, SaleReturn
from pos.services import create_return


class SaleReturnDeleteTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(username="admin", password="secret", role=User.Role.ADMIN)
        self.cashier = User.objects.create_user(username="cashier", password="secret", role=User.Role.CASHIER)
        Unit.objects.get_or_create(code="pcs", defaults={"name": "Pieces", "allow_fraction": False})
        self.customer = Contact.walk_in()
        self.product = Product.objects.create(
            name="Test Return Item", code="RET-1", sale_price=Decimal("100.00"), mrp=Decimal("100.00"), track_stock=True
        )
        StockMovement.objects.create(
            product=self.product, quantity=Decimal("10"), movement_type=StockMovement.Type.OPENING, created_by=self.admin
        )
        self.sale = Sale.objects.create(
            invoice_no="AF-2026-9001",
            customer=self.customer,
            cashier=self.admin,
            total=Decimal("200.00"),
            amount_paid=Decimal("200.00"),
        )
        self.sale_item = SaleItem.objects.create(
            sale=self.sale,
            product=self.product,
            product_name=self.product.name,
            product_code=self.product.code,
            unit="pcs",
            quantity=Decimal("2.000"),
            unit_price=Decimal("100.00"),
            mrp=Decimal("100.00"),
            line_total=Decimal("200.00"),
        )
        StockMovement.objects.create(
            product=self.product,
            quantity=Decimal("-2"),
            movement_type=StockMovement.Type.SALE,
            reference=self.sale.invoice_no,
            created_by=self.admin,
        )
        self.ret, _ = create_return(
            self.admin,
            self.sale.pk,
            {"quantities": {self.sale_item.pk: "1"}, "refund_method": "cash", "reason": "Damaged"},
        )

    def test_admin_can_delete_return_and_reverse_stock(self):
        self.assertEqual(current_stock(self.product), Decimal("9.000"))
        self.client.force_login(self.admin)

        list_resp = self.client.get(reverse("pos:return_list"))
        self.assertContains(list_resp, reverse("pos:return_delete", args=[self.ret.pk]))

        del_resp = self.client.post(reverse("pos:return_delete", args=[self.ret.pk]), follow=True)
        self.assertEqual(del_resp.status_code, 200)
        self.assertContains(del_resp, f"{self.ret.return_no} was deleted")
        self.assertFalse(SaleReturn.objects.filter(pk=self.ret.pk).exists())
        self.assertEqual(current_stock(self.product), Decimal("8.000"))

    def test_cashier_cannot_delete_return(self):
        self.client.force_login(self.cashier)
        resp = self.client.post(reverse("pos:return_delete", args=[self.ret.pk]))
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(SaleReturn.objects.filter(pk=self.ret.pk).exists())

    def test_sale_bulk_delete_restores_stock_and_skips_sales_with_returns(self):
        sale2 = Sale.objects.create(
            invoice_no="AF-2026-9002",
            customer=self.customer,
            cashier=self.admin,
            total=Decimal("100.00"),
            amount_paid=Decimal("100.00"),
        )
        SaleItem.objects.create(
            sale=sale2,
            product=self.product,
            product_name=self.product.name,
            product_code=self.product.code,
            unit="pcs",
            quantity=Decimal("1.000"),
            unit_price=Decimal("100.00"),
            mrp=Decimal("100.00"),
            line_total=Decimal("100.00"),
        )
        StockMovement.objects.create(
            product=self.product,
            quantity=Decimal("-1"),
            movement_type=StockMovement.Type.SALE,
            reference=sale2.invoice_no,
            created_by=self.admin,
        )
        # Stock before bulk delete: 10 opening - 2 (sale1) + 1 (return1) - 1 (sale2) = 8
        self.assertEqual(current_stock(self.product), Decimal("8.000"))

        self.client.force_login(self.cashier)
        self.assertEqual(
            self.client.post(reverse("pos:sale_bulk_delete"), {"sale_ids": [sale2.pk]}).status_code,
            403,
        )

        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("pos:sale_bulk_delete"),
            {"sale_ids": [str(sale2.pk), str(self.sale.pk)]},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "1 sale(s) deleted")
        self.assertContains(resp, "1 sale(s) were skipped")
        self.assertFalse(Sale.objects.filter(pk=sale2.pk).exists())
        self.assertTrue(Sale.objects.filter(pk=self.sale.pk).exists())
        self.assertEqual(current_stock(self.product), Decimal("9.000"))

    def test_change_sale_customer_existing_and_new_and_credit_guard(self):
        c1 = Contact.objects.create(name="Ajay Raval", phone="9123456780")
        c2 = Contact.objects.create(name="Priyank", phone="9123456781")
        sale_c = Sale.objects.create(
            invoice_no="AF-2026-9010",
            customer=c1,
            cashier=self.cashier,
            total=Decimal("405.00"),
            amount_paid=Decimal("405.00"),
        )

        # Cashier can update customer on their own bill
        self.client.force_login(self.cashier)
        resp = self.client.post(
            reverse("pos:sale_customer", args=[sale_c.pk]),
            {"customer_id": str(c2.pk), "next": "list"},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        sale_c.refresh_from_db()
        self.assertEqual(sale_c.customer_id, c2.pk)

        # Cashier cannot access another user's bill
        other_resp = self.client.post(
            reverse("pos:sale_customer", args=[self.sale.pk]),
            {"customer_id": str(c1.pk)},
        )
        self.assertEqual(other_resp.status_code, 404)

        # Admin can create a new customer name directly when updating a sale
        self.client.force_login(self.admin)
        new_resp = self.client.post(
            reverse("pos:sale_customer", args=[sale_c.pk]),
            {"new_name": "Corrected Name", "new_phone": "9988112233", "next": "detail"},
            follow=True,
        )
        self.assertEqual(new_resp.status_code, 200)
        sale_c.refresh_from_db()
        self.assertEqual(sale_c.customer.name, "Corrected Name")
        self.assertEqual(sale_c.customer.phone, "9988112233")

        # Credit sale (unpaid balance > 0) cannot be switched to Walk-in customer
        credit_sale = Sale.objects.create(
            invoice_no="AF-2026-9011",
            customer=c1,
            cashier=self.admin,
            total=Decimal("300.00"),
            amount_paid=Decimal("0.00"),
        )
        walk_resp = self.client.post(
            reverse("pos:sale_customer", args=[credit_sale.pk]),
            {"customer_id": str(self.customer.pk), "next": "detail"},
            follow=True,
        )
        self.assertContains(walk_resp, "cannot be assigned to Walk-in customer")
        credit_sale.refresh_from_db()
        self.assertEqual(credit_sale.customer_id, c1.pk)
