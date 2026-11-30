import logging

from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_delete, pre_save
from django.dispatch import receiver

from inventory.models import Category, Product, StockMovement

from .models import ProductSyncJob, WooLink
from .products import PRODUCT_FIELDS, enqueue_product_job
from .stock_sync import enqueue_stock_sync_for_products, schedule_stock_sync

log = logging.getLogger("woosync")


LOCAL_FIELDS = {
    "name": "name",
    "code": "sku",
    "mrp": "regular_price",
    "sale_price": "sale_price",
    "description": "description",
    "short_description": "short_description",
    "is_active": "status",
    "track_stock": "stock",
    "woo_tax_class": "tax_class",
    "weight": "weight",
    "dimensions": "dimensions",
    "attributes": "attributes",
    "category_id": "categories",
    "woo_tags": "tags",
    "woo_images": "images",
}


def _norm_dimensions(value):
    if not isinstance(value, dict):
        return {}
    cleaned = {
        key: str(value.get(key) or "").strip()
        for key in ("length", "width", "height")
    }
    return cleaned if any(cleaned.values()) else {}


@receiver(pre_save, sender=Product)
def capture_product_changes(sender, instance, **kwargs):
    if not instance.pk:
        instance._woo_changed_fields = list(PRODUCT_FIELDS) + ["stock"]
        return
    old = sender.objects.filter(pk=instance.pk).values(*LOCAL_FIELDS.keys()).first()
    if old is None:
        instance._woo_changed_fields = list(PRODUCT_FIELDS) + ["stock"]
        return
    changed = set()
    for field in LOCAL_FIELDS:
        old_val = old.get(field)
        new_val = getattr(instance, field)
        if field == "dimensions":
            old_val = _norm_dimensions(old_val)
            new_val = _norm_dimensions(new_val)
        if old_val != new_val:
            changed.add(LOCAL_FIELDS[field])
    instance._woo_changed_fields = sorted(changed)


@receiver(post_save, sender=Product)
def enqueue_product_change(sender, instance, created, **kwargs):
    if getattr(instance, "_sync_origin", None) == "woocommerce":
        return
    fields = getattr(instance, "_woo_changed_fields", None)
    if not fields:
        return
    link = WooLink.objects.filter(product_id=instance.pk, sell_online=True).only("pk").first()
    if link is None:
        return
    event_type = "created" if created else "updated"
    transaction.on_commit(
        lambda product_id=instance.pk, event_type=event_type, fields=fields:
            _enqueue_product_change(product_id, event_type, fields),
        robust=True,
    )


def _enqueue_product_change(product_id, event_type, fields):
    fields = list(fields)
    if "stock" in fields:
        fields.remove("stock")
        enqueue_stock_sync_for_products([product_id], dispatch=False)
    if fields:
        product = Product.objects.filter(pk=product_id).first()
        if product is not None:
            enqueue_product_job(product, event_type, fields)


@receiver(pre_delete, sender=Product)
def preserve_woo_product_reference(sender, instance, **kwargs):
    link = WooLink.objects.filter(product=instance).first()
    instance._woo_deleted_id = link.woo_product_id if link else None


@receiver(post_delete, sender=Product)
def enqueue_woo_product_archive(sender, instance, **kwargs):
    woo_id = getattr(instance, "_woo_deleted_id", None)
    if not woo_id:
        return
    transaction.on_commit(
        lambda woo_id=woo_id, product_pk=instance.pk: _enqueue_deleted_job(woo_id, product_pk),
        robust=True,
    )


def _enqueue_deleted_job(woo_id, product_pk):
    try:
        ProductSyncJob.objects.get_or_create(
            idempotency_key=f"pos-delete:{woo_id}:{product_pk}",
            defaults={
                "woo_product_id": woo_id,
                "direction": "pos",
                "event_type": "deleted",
            },
        )
    except Exception:
        log.exception("Failed to queue deleted WooCommerce product job for woo_id=%s", woo_id)


@receiver(post_save, sender=StockMovement)
def enqueue_stock_change(sender, instance, created, **kwargs):
    if not created or instance.source == StockMovement.Source.WOOCOMMERCE:
        return
    schedule_stock_sync([instance.product_id])


@receiver(post_save, sender=Category)
def enqueue_category_change(sender, instance, created, **kwargs):
    if not instance.pk or getattr(instance, "_sync_origin", None) == "woocommerce":
        return
    transaction.on_commit(
        lambda category_id=instance.pk: _enqueue_category_products(category_id),
        robust=True,
    )


def _enqueue_category_products(category_id):
    products = list(Product.objects.filter(category_id=category_id, woo_link__sell_online=True))
    for product in products:
        enqueue_product_job(product, "updated", ["categories"])
