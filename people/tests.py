import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from people.models import Contact
from pos.models import CreditPayment, Sale


class CustomerUpdateTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(username="admin", password="secret", role=User.Role.ADMIN)
        self.client.force_login(self.admin)

    def test_update_customer_preserves_id_sales_and_credit_balance(self):
        customer = Contact.objects.create(
            name="Riya Shah",
            is_customer=True,
            is_supplier=False,
            phone="9876543210",
            email="riya@example.com",
            address="12 MG Road",
            shipping_address="45 Park Street",
            city="Ahmedabad",
            country="India",
            notes="VIP",
        )
        original_pk = customer.pk
        sale = Sale.objects.create(
            invoice_no="AF-2026-0001",
            customer=customer,
            cashier=self.admin,
            total=Decimal("500.00"),
            amount_paid=Decimal("200.00"),
        )
        CreditPayment.objects.create(
            sale=sale,
            user=self.admin,
            amount=Decimal("100.00"),
            method="cash",
        )

        # Edit page renders shipping_address and updates in-place
        edit_url = reverse("people:contact_update", args=[customer.pk])
        resp = self.client.post(
            edit_url,
            {
                "name": "Riya Patel",
                "code": customer.code,
                "is_customer": "on",
                "is_supplier": "on",
                "phone": "9876543211",
                "email": "riya.patel@example.com",
                "gstin": "24ABCDE1234F1Z5",
                "address": "99 New Street",
                "shipping_address": "88 Delivery Lane",
                "city": "Surat",
                "country": "India",
                "notes": "Updated notes",
                "is_active": "on",
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Riya Patel")
        self.assertEqual(Contact.objects.filter(is_system=False).count(), 1)

        customer.refresh_from_db()
        self.assertEqual(customer.pk, original_pk)
        self.assertEqual(customer.name, "Riya Patel")
        self.assertEqual(customer.phone, "9876543211")
        self.assertEqual(customer.email, "riya.patel@example.com")
        self.assertEqual(customer.address, "99 New Street")
        self.assertEqual(customer.shipping_address, "88 Delivery Lane")
        self.assertEqual(customer.city, "Surat")
        self.assertTrue(customer.is_supplier)

        # Sales & credit history remain linked to the same customer
        sale.refresh_from_db()
        self.assertEqual(sale.customer_id, original_pk)
        self.assertEqual(customer.sales.count(), 1)
        self.assertEqual(CreditPayment.objects.filter(sale__customer_id=original_pk).count(), 1)

        # Customer marked Both (is_customer=True, is_supplier=True) still appears in POS search
        pos_cust = self.client.get(reverse("pos:customer_search"), {"q": "Riya"}).json()["results"]
        self.assertEqual([c["id"] for c in pos_cust], [original_pk])

    def test_prevent_duplicate_customer_creation_and_duplicate_edit(self):
        c1 = Contact.objects.create(name="Existing", phone="9998887776", email="dup@example.com")
        c2 = Contact.objects.create(name="Other", phone="9111222333", email="other@example.com")

        # Creating a new customer with same phone/email is blocked
        create_resp = self.client.post(
            reverse("people:contact_create"),
            {
                "name": "Duplicate Attempt",
                "is_customer": "on",
                "phone": "9998887776",
                "email": "DUP@example.com",
                "country": "India",
                "is_active": "on",
            },
        )
        self.assertEqual(create_resp.status_code, 200)
        self.assertIn("phone", create_resp.context["form"].errors)
        self.assertIn("email", create_resp.context["form"].errors)
        self.assertEqual(Contact.objects.filter(is_system=False).count(), 2)

        # Updating c2 to c1's phone/email is blocked
        edit_resp = self.client.post(
            reverse("people:contact_update", args=[c2.pk]),
            {
                "name": "Other",
                "code": c2.code,
                "is_customer": "on",
                "phone": "9998887776",
                "email": "dup@example.com",
                "country": "India",
                "is_active": "on",
            },
        )
        self.assertEqual(edit_resp.status_code, 200)
        self.assertIn("phone", edit_resp.context["form"].errors)
        self.assertIn("email", edit_resp.context["form"].errors)
        c2.refresh_from_db()
        self.assertEqual(c2.phone, "9111222333")
        self.assertEqual(c2.email, "other@example.com")

        # Updating legacy contact with already-shared phone on another row is still allowed if phone isn't changed
        Contact.objects.create(name="Legacy Dup", phone="9998887776", email="legacy@example.com")
        legacy_resp = self.client.post(
            reverse("people:contact_update", args=[c1.pk]),
            {
                "name": "Existing Updated",
                "code": c1.code,
                "is_customer": "on",
                "phone": "9998887776",
                "email": "dup@example.com",
                "country": "India",
                "is_active": "on",
            },
            follow=True,
        )
        self.assertEqual(legacy_resp.status_code, 200)
        c1.refresh_from_db()
        self.assertEqual(c1.name, "Existing Updated")

    def test_pos_direct_customer_create_for_cashier_and_duplicate_block(self):
        User = get_user_model()
        cashier = User.objects.create_user(username="cashier1", password="secret", role=User.Role.CASHIER)
        self.client.force_login(cashier)

        screen_resp = self.client.get(reverse("pos:screen"))
        self.assertEqual(screen_resp.status_code, 200)
        self.assertContains(screen_resp, reverse("pos:customer_create"))
        self.assertContains(screen_resp, 'id="custAddToggle"')

        create_url = reverse("pos:customer_create")
        resp = self.client.post(
            create_url,
            data=json.dumps({
                "name": "Meera Joshi",
                "phone": "9876501234",
                "email": "meera@example.com",
                "address": "10 Navrangpura",
            }),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 201)
        payload = resp.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["customer"]["name"], "Meera Joshi")
        self.assertEqual(payload["customer"]["phone"], "9876501234")
        created = Contact.objects.get(pk=payload["customer"]["id"])
        self.assertTrue(created.is_customer)
        self.assertFalse(created.is_supplier)
        self.assertEqual(created.address, "10 Navrangpura")

        # Duplicate phone is blocked with 400
        dup_resp = self.client.post(
            create_url,
            data=json.dumps({"name": "Meera Dup", "phone": "9876501234"}),
            content_type="application/json",
        )
        self.assertEqual(dup_resp.status_code, 400)
        self.assertIn("phone", dup_resp.json()["errors"])

    def test_contact_bulk_delete_deletes_unused_and_archives_with_sales(self):
        walk_in = Contact.walk_in()
        unused = Contact.objects.create(name="Unused Contact", phone="9000000001")
        with_sale = Contact.objects.create(name="Has Sale Contact", phone="9000000002")
        from pos.models import Sale
        Sale.objects.create(
            invoice_no="AF-2026-8881",
            customer=with_sale,
            cashier=self.admin,
            total=Decimal("50.00"),
            amount_paid=Decimal("50.00"),
        )

        # Cashier forbidden
        User = get_user_model()
        cashier = User.objects.create_user(username="cashier_bd", password="secret", role=User.Role.CASHIER)
        self.client.force_login(cashier)
        self.assertEqual(
            self.client.post(reverse("people:contact_bulk_delete"), {"contact_ids": [unused.pk]}).status_code,
            403,
        )

        # Admin bulk deletes unused, archives with_sale, and cannot delete walk_in
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("people:contact_bulk_delete"),
            {"contact_ids": [str(unused.pk), str(with_sale.pk), str(walk_in.pk)]},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "1 contact(s) deleted, 1 archived")
        self.assertFalse(Contact.objects.filter(pk=unused.pk).exists())
        with_sale.refresh_from_db()
        self.assertFalse(with_sale.is_active)
        self.assertTrue(Contact.objects.filter(pk=walk_in.pk).exists())

    def test_single_contact_delete_archives_when_referenced_by_sale(self):
        unused = Contact.objects.create(name="Delete Me", phone="9000000010")
        with_sale = Contact.objects.create(name="Protected Customer", phone="9000000011")
        from pos.models import Sale
        Sale.objects.create(
            invoice_no="AF-2026-8882",
            customer=with_sale,
            cashier=self.admin,
            total=Decimal("75.00"),
            amount_paid=Decimal("75.00"),
        )

        get_resp = self.client.get(reverse("people:contact_delete", args=[with_sale.pk]))
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, "Archive customer / supplier")

        post_protected = self.client.post(reverse("people:contact_delete", args=[with_sale.pk]), follow=True)
        self.assertEqual(post_protected.status_code, 200)
        self.assertContains(post_protected, "archived")
        with_sale.refresh_from_db()
        self.assertFalse(with_sale.is_active)

        post_unused = self.client.post(reverse("people:contact_delete", args=[unused.pk]), follow=True)
        self.assertEqual(post_unused.status_code, 200)
        self.assertFalse(Contact.objects.filter(pk=unused.pk).exists())
