from django.test import TestCase, override_settings
from rest_framework.test import APIRequestFactory
from rest_framework.request import Request
from rest_framework import exceptions

from store.models import Shop
from store.authentication import ShopifyAuthentication, OptionalShopifyAuthentication


class ShopifyAuthTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        # Create a shop with a plain access token; the model will encrypt on save
        self.shop = Shop.objects.create(
            shopify_domain="shop.test.myshopify.com",
            access_token="secrettoken",
            is_active=True,
        )

    def test_auth_success_with_valid_headers(self):
        req = self.factory.get(
            "/fake",
            HTTP_X_SHOPIFY_SHOP_DOMAIN="shop.test.myshopify.com",
            HTTP_X_SHOPIFY_ACCESS_TOKEN="secrettoken",
        )
        drf_req = Request(req)
        auth = ShopifyAuthentication()
        user_tuple = auth.authenticate(drf_req)
        self.assertIsNotNone(user_tuple)
        user, _ = user_tuple
        self.assertEqual(user, self.shop)

    @override_settings(DEBUG=True)
    def test_missing_token_allowed_in_debug(self):
        req = self.factory.get(
            "/fake",
            HTTP_X_SHOPIFY_SHOP_DOMAIN="shop.test.myshopify.com",
        )
        drf_req = Request(req)
        auth = ShopifyAuthentication()
        user_tuple = auth.authenticate(drf_req)
        self.assertIsNotNone(user_tuple)
        user, _ = user_tuple
        self.assertEqual(user, self.shop)

    @override_settings(DEBUG=False)
    def test_missing_token_raises_in_production(self):
        req = self.factory.get(
            "/fake",
            HTTP_X_SHOPIFY_SHOP_DOMAIN="shop.test.myshopify.com",
        )
        drf_req = Request(req)
        auth = ShopifyAuthentication()
        with self.assertRaises(exceptions.AuthenticationFailed):
            auth.authenticate(drf_req)

    def test_invalid_token_raises(self):
        req = self.factory.get(
            "/fake",
            HTTP_X_SHOPIFY_SHOP_DOMAIN="shop.test.myshopify.com",
            HTTP_X_SHOPIFY_ACCESS_TOKEN="badtoken",
        )
        drf_req = Request(req)
        auth = ShopifyAuthentication()
        with self.assertRaises(exceptions.AuthenticationFailed):
            auth.authenticate(drf_req)

    def test_missing_shop_header_returns_none(self):
        req = self.factory.get("/fake")
        drf_req = Request(req)
        auth = ShopifyAuthentication()
        self.assertIsNone(auth.authenticate(drf_req))

    def test_optional_auth_returns_none_on_invalid(self):
        req = self.factory.get(
            "/fake",
            HTTP_X_SHOPIFY_SHOP_DOMAIN="shop.test.myshopify.com",
            HTTP_X_SHOPIFY_ACCESS_TOKEN="badtoken",
        )
        drf_req = Request(req)
        auth = OptionalShopifyAuthentication()
        # Optional auth should swallow AuthenticationFailed and return None
        self.assertIsNone(auth.authenticate(drf_req))
