"""
Tests for product sync pipeline — Task 1: Fix product catalog field mapping.

Tests cover:
  - ShopifyGraphQLService._normalize_product_node / _transform_products_response
    (camelCase GraphQL response → snake_case normalized dict)
  - _sync_product (snake_case dict → ProductSnapshot fields)
  - GID normalization (gid://shopify/Product/xxx → numeric string)
  - REST fallback compatibility (REST response uses same snake_case keys)
"""

from django.test import TestCase
from unittest.mock import patch, MagicMock
from decimal import Decimal

from store.models import Shop, ProductSnapshot
from store.tasks.sync_tasks import _sync_product
from store.services.shop_graphql_service import ShopifyGraphQLService


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_shop():
    return Shop.objects.create(
        shopify_domain="test.myshopify.com",
        access_token="tok",
        is_active=True,
    )


# A realistic raw GraphQL node as Shopify would return it (before any transform)
GRAPHQL_PRODUCT_NODE = {
    "id": "gid://shopify/Product/9876543210",
    "title": "Test Widget",
    "handle": "test-widget",
    "status": "ACTIVE",
    "vendor": "Acme Co",
    "productType": "Widgets",
    "createdAt": "2024-01-15T10:00:00Z",
    "updatedAt": "2024-06-01T12:00:00Z",
    "publishedAt": "2024-01-16T08:00:00Z",
    "tags": ["sale", "featured"],
    "totalInventory": 42,
    "variants": {
        "edges": [
            {
                "node": {
                    "id": "gid://shopify/ProductVariant/111222333",
                    "title": "Default",
                    "price": "29.99",
                    "compareAtPrice": "39.99",
                    "sku": "WIDGET-001",
                    "inventoryQuantity": 42,
                    "availableForSale": True,
                    "barcode": "1234567890",
                }
            }
        ]
    },
    "images": {
        "edges": [
            {
                "node": {
                    "url": "https://cdn.shopify.com/images/widget.jpg",
                    "altText": "Test Widget",
                }
            }
        ]
    },
}

# What the transform should produce from the node above
NORMALIZED_PRODUCT = {
    "id": "9876543210",
    "title": "Test Widget",
    "handle": "test-widget",
    "status": "active",
    "vendor": "Acme Co",
    "product_type": "Widgets",
    "created_at": "2024-01-15T10:00:00Z",
    "updated_at": "2024-06-01T12:00:00Z",
    "published_at": "2024-01-16T08:00:00Z",
    "tags": ["sale", "featured"],
    "total_inventory": 42,
    "variants": [
        {
            "id": "111222333",
            "title": "Default",
            "price": "29.99",
            "compare_at_price": "39.99",
            "sku": "WIDGET-001",
            "inventory_quantity": 42,
            "available_for_sale": True,
            "barcode": "1234567890",
        }
    ],
    "images": [
        {
            "src": "https://cdn.shopify.com/images/widget.jpg",
            "alt_text": "Test Widget",
        }
    ],
}


# ---------------------------------------------------------------------------
# Tests: ShopifyGraphQLService._normalize_product_node
# ---------------------------------------------------------------------------

class TestNormalizeProductNode(TestCase):
    """Unit tests for the GraphQL-to-snake_case normalization helper."""

    def setUp(self):
        # Service instance — no real HTTP needed for transform tests
        self.svc = ShopifyGraphQLService.__new__(ShopifyGraphQLService)

    def test_id_extracted_from_gid(self):
        result = self.svc._normalize_product_node(GRAPHQL_PRODUCT_NODE)
        self.assertEqual(result["id"], "9876543210")

    def test_status_lowercased(self):
        result = self.svc._normalize_product_node(GRAPHQL_PRODUCT_NODE)
        self.assertEqual(result["status"], "active")

    def test_product_type_snake_case(self):
        result = self.svc._normalize_product_node(GRAPHQL_PRODUCT_NODE)
        self.assertEqual(result["product_type"], "Widgets")
        self.assertNotIn("productType", result)

    def test_created_at_snake_case(self):
        result = self.svc._normalize_product_node(GRAPHQL_PRODUCT_NODE)
        self.assertEqual(result["created_at"], "2024-01-15T10:00:00Z")
        self.assertNotIn("createdAt", result)

    def test_updated_at_snake_case(self):
        result = self.svc._normalize_product_node(GRAPHQL_PRODUCT_NODE)
        self.assertEqual(result["updated_at"], "2024-06-01T12:00:00Z")
        self.assertNotIn("updatedAt", result)

    def test_published_at_present(self):
        result = self.svc._normalize_product_node(GRAPHQL_PRODUCT_NODE)
        self.assertEqual(result["published_at"], "2024-01-16T08:00:00Z")

    def test_handle_present(self):
        result = self.svc._normalize_product_node(GRAPHQL_PRODUCT_NODE)
        self.assertEqual(result["handle"], "test-widget")

    def test_variant_compare_at_price_snake_case(self):
        result = self.svc._normalize_product_node(GRAPHQL_PRODUCT_NODE)
        variant = result["variants"][0]
        self.assertEqual(variant["compare_at_price"], "39.99")
        self.assertNotIn("compareAtPrice", variant)

    def test_variant_inventory_quantity_snake_case(self):
        result = self.svc._normalize_product_node(GRAPHQL_PRODUCT_NODE)
        variant = result["variants"][0]
        self.assertEqual(variant["inventory_quantity"], 42)
        self.assertNotIn("inventoryQuantity", variant)

    def test_variant_id_extracted_from_gid(self):
        result = self.svc._normalize_product_node(GRAPHQL_PRODUCT_NODE)
        variant = result["variants"][0]
        self.assertEqual(variant["id"], "111222333")

    def test_image_src_key(self):
        result = self.svc._normalize_product_node(GRAPHQL_PRODUCT_NODE)
        image = result["images"][0]
        self.assertEqual(image["src"], "https://cdn.shopify.com/images/widget.jpg")
        self.assertNotIn("url", image)

    def test_no_images_gives_empty_list(self):
        node = dict(GRAPHQL_PRODUCT_NODE)
        node["images"] = {"edges": []}
        result = self.svc._normalize_product_node(node)
        self.assertEqual(result["images"], [])

    def test_no_variants_gives_empty_list(self):
        node = dict(GRAPHQL_PRODUCT_NODE)
        node["variants"] = {"edges": []}
        result = self.svc._normalize_product_node(node)
        self.assertEqual(result["variants"], [])

    def test_draft_status_lowercased(self):
        node = dict(GRAPHQL_PRODUCT_NODE)
        node["status"] = "DRAFT"
        result = self.svc._normalize_product_node(node)
        self.assertEqual(result["status"], "draft")

    def test_archived_status_lowercased(self):
        node = dict(GRAPHQL_PRODUCT_NODE)
        node["status"] = "ARCHIVED"
        result = self.svc._normalize_product_node(node)
        self.assertEqual(result["status"], "archived")

    def test_full_normalized_output(self):
        result = self.svc._normalize_product_node(GRAPHQL_PRODUCT_NODE)
        for key in ("id", "title", "handle", "status", "vendor", "product_type",
                    "created_at", "updated_at", "published_at", "tags",
                    "total_inventory", "variants", "images"):
            self.assertIn(key, result, f"Expected key '{key}' in normalized output")


# ---------------------------------------------------------------------------
# Tests: ShopifyGraphQLService._transform_products_response
# ---------------------------------------------------------------------------

class TestTransformProductsResponse(TestCase):
    """Tests that the full response envelope is unwrapped correctly."""

    def setUp(self):
        self.svc = ShopifyGraphQLService.__new__(ShopifyGraphQLService)

    def _make_response(self, nodes):
        return {
            "data": {
                "products": {
                    "edges": [{"node": n, "cursor": "abc"} for n in nodes],
                    "pageInfo": {
                        "hasNextPage": False,
                        "hasPreviousPage": False,
                        "startCursor": "abc",
                        "endCursor": "abc",
                    },
                }
            }
        }

    def test_returns_products_list(self):
        response = self._make_response([GRAPHQL_PRODUCT_NODE])
        result = self.svc._transform_products_response(response)
        self.assertIn("products", result)
        self.assertEqual(len(result["products"]), 1)

    def test_returns_page_info(self):
        response = self._make_response([GRAPHQL_PRODUCT_NODE])
        result = self.svc._transform_products_response(response)
        self.assertIn("pageInfo", result)
        self.assertFalse(result["pageInfo"]["hasNextPage"])

    def test_multiple_products(self):
        second = dict(GRAPHQL_PRODUCT_NODE)
        second["id"] = "gid://shopify/Product/1111111111"
        response = self._make_response([GRAPHQL_PRODUCT_NODE, second])
        result = self.svc._transform_products_response(response)
        self.assertEqual(len(result["products"]), 2)

    def test_empty_response_gives_empty_products(self):
        response = self._make_response([])
        result = self.svc._transform_products_response(response)
        self.assertEqual(result["products"], [])

    def test_product_normalized(self):
        response = self._make_response([GRAPHQL_PRODUCT_NODE])
        product = self.svc._transform_products_response(response)["products"][0]
        self.assertEqual(product["id"], "9876543210")
        self.assertEqual(product["product_type"], "Widgets")
        self.assertEqual(product["images"][0]["src"], "https://cdn.shopify.com/images/widget.jpg")


# ---------------------------------------------------------------------------
# Tests: _sync_product (integration — writes to DB)
# ---------------------------------------------------------------------------

class TestSyncProduct(TestCase):
    """Tests that _sync_product writes correct values to ProductSnapshot."""

    def setUp(self):
        self.shop = make_shop()

    def test_creates_product_snapshot(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        self.assertEqual(ProductSnapshot.objects.filter(shop=self.shop).count(), 1)

    def test_product_id_stored(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.shopify_product_id, "9876543210")

    def test_title_stored(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.title, "Test Widget")

    def test_handle_stored(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.handle, "test-widget")

    def test_product_type_stored(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.product_type, "Widgets")

    def test_compare_at_price_stored(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.compare_at_price, Decimal("39.99"))

    def test_inventory_quantity_stored(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.inventory_quantity, 42)

    def test_image_url_stored(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.image_url, "https://cdn.shopify.com/images/widget.jpg")

    def test_status_stored_lowercase(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.status, "active")

    def test_published_at_stored(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertIsNotNone(snap.published_at)

    def test_metadata_created_at_stored(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.metadata.get("created_at"), "2024-01-15T10:00:00Z")

    def test_metadata_updated_at_stored(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.metadata.get("updated_at"), "2024-06-01T12:00:00Z")

    def test_tags_stored_as_list(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.tags, ["sale", "featured"])

    def test_variants_count_stored(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.variants_count, 1)

    def test_upsert_updates_existing_row(self):
        _sync_product(self.shop, NORMALIZED_PRODUCT)
        updated = dict(NORMALIZED_PRODUCT)
        updated["title"] = "Updated Widget"
        _sync_product(self.shop, updated)
        self.assertEqual(ProductSnapshot.objects.filter(shop=self.shop).count(), 1)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.title, "Updated Widget")

    def test_gid_input_normalized_to_numeric(self):
        """
        Even if product_data still contains a full GID (legacy path),
        _sync_product should strip it to numeric for consistent storage.
        """
        data = dict(NORMALIZED_PRODUCT)
        data["id"] = "gid://shopify/Product/9876543210"
        _sync_product(self.shop, data)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.shopify_product_id, "9876543210")

    def test_no_images_gives_null_image_url(self):
        data = dict(NORMALIZED_PRODUCT)
        data["images"] = []
        _sync_product(self.shop, data)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertIsNone(snap.image_url)

    def test_rest_fallback_compatibility(self):
        """
        REST API responses already use snake_case keys.  _sync_product must
        work identically whether data came via GraphQL-normalized transform or
        the legacy REST path.
        """
        rest_data = {
            "id": "9876543210",
            "title": "Rest Widget",
            "handle": "rest-widget",
            "status": "active",
            "vendor": "REST Co",
            "product_type": "Gadgets",
            "created_at": "2024-02-01T00:00:00Z",
            "updated_at": "2024-03-01T00:00:00Z",
            "published_at": "2024-02-02T00:00:00Z",
            "tags": "gizmo, sale",   # REST returns comma-separated string
            "variants": [
                {
                    "price": "9.99",
                    "compare_at_price": "14.99",
                    "sku": "GADGET-42",
                    "inventory_quantity": 10,
                }
            ],
            "images": [{"src": "https://cdn.shopify.com/rest.jpg"}],
        }
        _sync_product(self.shop, rest_data)
        snap = ProductSnapshot.objects.get(shop=self.shop, shopify_product_id="9876543210")
        self.assertEqual(snap.title, "Rest Widget")
        self.assertEqual(snap.product_type, "Gadgets")
        self.assertEqual(snap.compare_at_price, Decimal("14.99"))
        self.assertEqual(snap.inventory_quantity, 10)
        self.assertEqual(snap.image_url, "https://cdn.shopify.com/rest.jpg")
        self.assertEqual(snap.tags, ["gizmo", "sale"])


# ---------------------------------------------------------------------------
# Tests: ShopifyGraphQLService.extract_numeric_id (utility)
# ---------------------------------------------------------------------------

class TestExtractNumericId(TestCase):
    """Tests for the GID → numeric ID extraction utility."""

    def test_extracts_product_id(self):
        self.assertEqual(
            ShopifyGraphQLService.extract_numeric_id("gid://shopify/Product/123456"),
            "123456",
        )

    def test_extracts_variant_id(self):
        self.assertEqual(
            ShopifyGraphQLService.extract_numeric_id("gid://shopify/ProductVariant/9999"),
            "9999",
        )

    def test_plain_numeric_id_passthrough(self):
        self.assertEqual(
            ShopifyGraphQLService.extract_numeric_id("123456"),
            "123456",
        )

    def test_empty_string_passthrough(self):
        self.assertEqual(ShopifyGraphQLService.extract_numeric_id(""), "")

    def test_none_passthrough(self):
        self.assertIsNone(ShopifyGraphQLService.extract_numeric_id(None))
