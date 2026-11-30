from django.db.models import Case, IntegerField, Q, Value, When


def build_product_search_q(query):
    """Match product name, full/partial SKU (code), or barcode across all search tokens."""
    tokens = [token.strip() for token in str(query or "").split() if token.strip()]
    if not tokens:
        return None
    combined = Q()
    for token in tokens:
        combined &= (
            Q(name__icontains=token)
            | Q(code__icontains=token)
            | Q(barcode__icontains=token)
        )
    return combined


def search_products(queryset, query, *, preserve_order=False):
    """Filter products by name, SKU (full or partial), or barcode, optionally ranking exact SKU/barcode hits first."""
    text = str(query or "").strip()
    if not text:
        return queryset

    combined = build_product_search_q(text)
    if combined is None:
        return queryset

    filtered = queryset.filter(combined)
    if preserve_order:
        return filtered

    return filtered.annotate(
        _search_rank=Case(
            When(Q(barcode__iexact=text) | Q(code__iexact=text), then=Value(0)),
            When(Q(code__istartswith=text) | Q(barcode__istartswith=text), then=Value(1)),
            default=Value(2),
            output_field=IntegerField(),
        )
    ).order_by("_search_rank", "name", "pk")
