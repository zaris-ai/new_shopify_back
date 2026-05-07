#!/usr/bin/env python
"""
Comprehensive Test Data Generator for Shopify Backend
Targets the authenticated production shop hamidbastore.myshopify.com.

Generates realistic, diverse data for testing all API endpoints:
- Multiple shops with different plans
- Products with various statuses, prices, and inventory levels
- Customers across all segments (VIP, Loyal, At-Risk, Churned, New)
- Purchase history with discounts, refunds, cancellations
- Pixel events for real-time tracking
- Sessions with abandoned carts
- Product interactions for recommendations

Usage:
    python generate_test_data.py
    python generate_test_data.py --products 50 --customers 200
"""

import os
import sys
import django
import random
from datetime import datetime, timedelta
from decimal import Decimal
from typing import List, Dict
import argparse

# Setup Django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.utils import timezone
from django.db import transaction
from store.models import Shop, ProductSnapshot, CustomerProfile, CustomerPurchaseHistory
from customer_analyze.models import CustomerSession, PixelEvent, ProductInteraction

# Color codes for output
GREEN = "\033[0;32m"
YELLOW = "\033[1;33m"
BLUE = "\033[0;34m"
RED = "\033[0;31m"
NC = "\033[0m"  # No Color
TARGET_SHOP_DOMAIN = (
    "hamidbastore.myshopify.com"  # Hard-coded production shop to avoid misuse
)


class TestDataGenerator:
    """Generate comprehensive test data for all models."""

    # Product data templates
    PRODUCT_CATEGORIES = [
        "Apparel",
        "Footwear",
        "Accessories",
        "Electronics",
        "Home & Garden",
        "Beauty",
        "Sports",
        "Toys",
    ]

    VENDORS = [
        "Fashion Co",
        "Denim Works",
        "SportGear",
        "TechHub",
        "HomeStyle",
        "BeautyPlus",
        "ActiveLife",
        "KidZone",
    ]

    PRODUCT_TEMPLATES = {
        "Apparel": [
            ("Premium Cotton T-Shirt", "premium-cotton-t-shirt", 19.99, 29.99),
            ("Classic Blue Jeans", "classic-blue-jeans", 79.99, 99.99),
            ("Summer Floral Dress", "summer-floral-dress", 59.99, 89.99),
            ("Leather Jacket Vintage", "leather-jacket-vintage", 249.99, 349.99),
            ("Wool Sweater Cozy", "wool-sweater-cozy", 69.99, 89.99),
            ("Casual Cargo Shorts", "casual-cargo-shorts", 39.99, 49.99),
            ("Silk Evening Gown", "silk-evening-gown", 299.99, 399.99),
            ("Denim Jacket Classic", "denim-jacket-classic", 89.99, 119.99),
        ],
        "Footwear": [
            ("Running Shoes Pro", "running-shoes-pro", 129.99, 159.99),
            ("Leather Boots Winter", "leather-boots-winter", 159.99, 199.99),
            ("Canvas Sneakers White", "canvas-sneakers-white", 49.99, 69.99),
            ("Hiking Boots Trail", "hiking-boots-trail", 139.99, 179.99),
            ("Ballet Flats Elegant", "ballet-flats-elegant", 59.99, 79.99),
        ],
        "Accessories": [
            ("Leather Wallet Brown", "leather-wallet-brown", 39.99, 59.99),
            ("Designer Sunglasses", "designer-sunglasses", 149.99, 199.99),
            ("Silver Watch Classic", "silver-watch-classic", 299.99, 399.99),
            ("Silk Scarf Floral", "silk-scarf-floral", 29.99, 49.99),
            ("Leather Belt Premium", "leather-belt-premium", 49.99, 69.99),
        ],
        "Electronics": [
            ("Wireless Headphones Pro", "wireless-headphones-pro", 199.99, 299.99),
            ("Smart Watch Fitness", "smart-watch-fitness", 249.99, 349.99),
            ("Bluetooth Speaker Portable", "bluetooth-speaker-portable", 79.99, 119.99),
            ("Laptop Stand Aluminum", "laptop-stand-aluminum", 59.99, 89.99),
        ],
        "Home & Garden": [
            ("Cotton Bedsheet Set", "cotton-bedsheet-set", 79.99, 119.99),
            ("Garden Tool Set", "garden-tool-set", 49.99, 79.99),
            ("Ceramic Planter Large", "ceramic-planter-large", 39.99, 59.99),
            ("LED Desk Lamp", "led-desk-lamp", 29.99, 49.99),
        ],
        "Beauty": [
            ("Organic Face Cream", "organic-face-cream", 34.99, 49.99),
            ("Vitamin C Serum", "vitamin-c-serum", 29.99, 44.99),
            ("Natural Shampoo Set", "natural-shampoo-set", 24.99, 34.99),
            ("Makeup Brush Set Pro", "makeup-brush-set-pro", 59.99, 89.99),
        ],
        "Sports": [
            ("Yoga Mat Premium", "yoga-mat-premium", 39.99, 59.99),
            ("Dumbbells Set 20lb", "dumbbells-set-20lb", 79.99, 119.99),
            ("Resistance Bands Kit", "resistance-bands-kit", 19.99, 29.99),
            ("Water Bottle Insulated", "water-bottle-insulated", 24.99, 34.99),
        ],
        "Toys": [
            ("Building Blocks Set", "building-blocks-set", 29.99, 49.99),
            ("Remote Control Car", "remote-control-car", 49.99, 79.99),
            ("Educational Puzzle", "educational-puzzle", 19.99, 29.99),
            ("Plush Bear Large", "plush-bear-large", 34.99, 49.99),
        ],
    }

    # Customer name templates
    FIRST_NAMES = [
        "Emma",
        "Liam",
        "Olivia",
        "Noah",
        "Ava",
        "Ethan",
        "Sophia",
        "Mason",
        "Isabella",
        "William",
        "Mia",
        "James",
        "Charlotte",
        "Benjamin",
        "Amelia",
        "Lucas",
        "Harper",
        "Henry",
        "Evelyn",
        "Alexander",
        "Abigail",
        "Michael",
        "Emily",
        "Daniel",
        "Elizabeth",
        "Matthew",
        "Sofia",
        "Jackson",
        "Avery",
    ]

    LAST_NAMES = [
        "Smith",
        "Johnson",
        "Williams",
        "Brown",
        "Jones",
        "Garcia",
        "Miller",
        "Davis",
        "Rodriguez",
        "Martinez",
        "Hernandez",
        "Lopez",
        "Gonzalez",
        "Wilson",
        "Anderson",
        "Thomas",
        "Taylor",
        "Moore",
        "Jackson",
        "Martin",
    ]

    CITIES = [
        "New York",
        "Los Angeles",
        "Chicago",
        "Houston",
        "Phoenix",
        "Philadelphia",
        "San Antonio",
        "San Diego",
        "Dallas",
        "San Jose",
        "Austin",
        "Jacksonville",
        "San Francisco",
        "Seattle",
        "Denver",
        "Boston",
        "Portland",
        "Miami",
    ]

    # Discount codes
    DISCOUNT_CODES = [
        "WELCOME10",
        "SAVE20",
        "SUMMER25",
        "FLASH30",
        "VIP15",
        "FIRSTORDER",
        "LOYALTY20",
        "WEEKEND15",
        "HOLIDAY30",
        "CLEARANCE40",
    ]

    def __init__(
        self, num_products_per_shop=60, num_customers_per_shop=150
    ):
        self.num_products_per_shop = num_products_per_shop
        self.num_customers_per_shop = num_customers_per_shop
        self.shop_domain = TARGET_SHOP_DOMAIN
        self.shops = []
        self.products_by_shop = {}
        self.customers_by_shop = {}

    def print_status(self, message, color=GREEN):
        """Print colored status message."""
        print(f"{color}{message}{NC}")

    def generate_all(self):
        """Generate all test data."""
        self.print_status("\n🎯 Starting comprehensive test data generation...\n", BLUE)

        with transaction.atomic():
            self.generate_shops()
            self.generate_products()
            self.generate_customers()
            self.generate_purchase_history()
            self.generate_pixel_events()
            self.generate_product_interactions()

        self.print_summary()

    def generate_shops(self):
        """Generate test shops with different plans."""
        self.print_status("🏪 Generating shops...")

        shop = Shop.objects.filter(shopify_domain=self.shop_domain).first()
        if not shop:
            raise ValueError(
                f"Shop {self.shop_domain} not found. Please install and authenticate the app for this shop first."
            )

        if not shop.is_active:
            shop.is_active = True
            shop.save(update_fields=["is_active"])
            self.print_status(
                f"  ✓ Reactivated existing shop {shop.shopify_domain}", YELLOW
            )
        else:
            self.print_status(
                f"  ✓ Using existing shop {shop.shopify_domain} for data generation"
            )

        self.shops = [shop]

    def generate_products(self):
        """Generate diverse products with various statuses and inventory levels."""
        self.print_status("\n📦 Generating products...")

        for shop in self.shops:
            if not shop.is_active:
                continue

            products = []
            product_counter = 1

            # Generate products for each category
            for category, templates in self.PRODUCT_TEMPLATES.items():
                vendor = random.choice(self.VENDORS)

                for title, handle, price, compare_price in templates:
                    # Determine status (80% active, 10% draft, 10% archived)
                    status_roll = random.random()
                    if status_roll < 0.80:
                        status = "active"
                    elif status_roll < 0.90:
                        status = "draft"
                    else:
                        status = "archived"

                    # Determine inventory level
                    # 5% low stock, 5% out of stock, 90% normal
                    inventory_roll = random.random()
                    if inventory_roll < 0.05:
                        inventory = random.randint(1, 5)  # Low stock
                    elif inventory_roll < 0.10:
                        inventory = 0  # Out of stock
                    else:
                        inventory = random.randint(20, 200)  # Normal stock

                    # Generate realistic analytics data
                    if status == "active":
                        # Active products have views and potential sales
                        views = random.randint(50, 3000)
                        view_to_cart_rate = random.uniform(0.05, 0.25)
                        cart_to_purchase_rate = random.uniform(0.20, 0.70)

                        add_to_cart = int(views * view_to_cart_rate)
                        purchases = int(add_to_cart * cart_to_purchase_rate)
                        revenue = purchases * float(Decimal(str(price)))

                        conversion_rate = (purchases / views * 100) if views > 0 else 0
                    else:
                        # Draft/archived products have no recent activity
                        views = random.randint(0, 50)
                        add_to_cart = 0
                        purchases = 0
                        revenue = 0
                        conversion_rate = 0

                    # Determine if product is on sale
                    on_sale = random.random() < 0.25  # 25% on sale
                    actual_compare_price = compare_price if on_sale else None

                    # Generate tags
                    tags = [category.lower().replace(" ", "-")]
                    if on_sale:
                        tags.append("sale")
                    if purchases > 100:
                        tags.append("bestseller")
                    if inventory <= 5 and inventory > 0:
                        tags.append("low-stock")
                    if Decimal(str(price)) > 200:
                        tags.append("premium")

                    product, created = ProductSnapshot.objects.update_or_create(
                        shop=shop,
                        shopify_product_id=f"{shop.id}-{product_counter}",
                        defaults={
                            "title": title,
                            "handle": f"{handle}-{shop.id}",
                            "sku": f"SKU-{shop.id}-{product_counter:04d}",
                            "price": Decimal(str(price)),
                            "compare_at_price": (
                                Decimal(str(actual_compare_price))
                                if actual_compare_price
                                else None
                            ),
                            "inventory_quantity": inventory,
                            "vendor": vendor,
                            "product_type": category,
                            "tags": tags,
                            "image_url": f"https://cdn.shopify.com/s/files/1/0000/{shop.id}/{handle}.jpg",
                            "status": status,
                            "views_count": views,
                            "add_to_cart_count": add_to_cart,
                            "purchase_count": purchases,
                            "revenue": Decimal(str(revenue)),
                            "published_at": (
                                timezone.now() - timedelta(days=random.randint(1, 365))
                                if status == "active"
                                else None
                            ),
                        },
                    )
                    products.append(product)
                    product_counter += 1

            self.products_by_shop[shop.id] = products
            self.print_status(
                f"  ✓ Generated {len(products)} products for {shop.shopify_domain}"
            )

    def generate_customers(self):
        """Generate customers across all segments with realistic profiles."""
        self.print_status("\n👥 Generating customers...")

        # Segment distribution (realistic)
        segment_distribution = {
            "vip": 0.05,  # 5% VIP
            "loyal": 0.15,  # 15% Loyal
            "potential_loyal": 0.20,  # 20% Potential Loyal
            "at_risk": 0.10,  # 10% At Risk
            "new": 0.25,  # 25% New
            "churned": 0.15,  # 15% Churned
            "one_time": 0.10,  # 10% One-time
        }

        for shop in self.shops:
            if not shop.is_active:
                continue

            customers = []

            for i in range(self.num_customers_per_shop):
                # Determine segment based on distribution
                segment = random.choices(
                    list(segment_distribution.keys()),
                    weights=list(segment_distribution.values()),
                )[0]

                # Generate customer attributes based on segment
                customer_data = self._generate_customer_by_segment(shop, i + 1, segment)

                # Extract shopify_customer_id for unique lookup
                customer_id = customer_data.pop("shopify_customer_id")

                customer, created = CustomerProfile.objects.update_or_create(
                    shop=shop, shopify_customer_id=customer_id, defaults=customer_data
                )
                customers.append(customer)

            self.customers_by_shop[shop.id] = customers
            self.print_status(
                f"  ✓ Generated {len(customers)} customers for {shop.shopify_domain}"
            )

            # Print segment breakdown
            segment_counts = {}
            for customer in customers:
                segment_counts[customer.customer_segment] = (
                    segment_counts.get(customer.customer_segment, 0) + 1
                )

            for segment, count in sorted(segment_counts.items()):
                self.print_status(f"    - {segment}: {count} customers", YELLOW)

    def _generate_customer_by_segment(self, shop, customer_num, segment):
        """Generate customer data based on their segment."""
        first_name = random.choice(self.FIRST_NAMES)
        last_name = random.choice(self.LAST_NAMES)
        email = f"{first_name.lower()}.{last_name.lower()}{customer_num}@example.com"

        now = timezone.now()

        # Segment-specific attributes
        if segment == "vip":
            total_orders = random.randint(20, 50)
            total_spent = Decimal(str(random.uniform(5000, 20000)))
            days_since = random.randint(1, 30)
            first_order = now - timedelta(days=random.randint(180, 730))

        elif segment == "loyal":
            total_orders = random.randint(10, 20)
            total_spent = Decimal(str(random.uniform(2000, 5000)))
            days_since = random.randint(1, 45)
            first_order = now - timedelta(days=random.randint(90, 365))

        elif segment == "potential_loyal":
            total_orders = random.randint(3, 9)
            total_spent = Decimal(str(random.uniform(500, 2000)))
            days_since = random.randint(10, 60)
            first_order = now - timedelta(days=random.randint(60, 180))

        elif segment == "at_risk":
            total_orders = random.randint(5, 15)
            total_spent = Decimal(str(random.uniform(1000, 3000)))
            days_since = random.randint(90, 150)
            first_order = now - timedelta(days=random.randint(180, 365))

        elif segment == "new":
            total_orders = random.randint(1, 2)
            total_spent = Decimal(str(random.uniform(50, 300)))
            days_since = random.randint(1, 30)
            first_order = now - timedelta(days=random.randint(1, 45))

        elif segment == "churned":
            total_orders = random.randint(2, 10)
            total_spent = Decimal(str(random.uniform(300, 2000)))
            days_since = random.randint(180, 500)
            first_order = now - timedelta(days=random.randint(365, 730))

        else:  # one_time
            total_orders = 1
            total_spent = Decimal(str(random.uniform(30, 200)))
            days_since = random.randint(60, 180)
            first_order = now - timedelta(days=random.randint(60, 365))

        # Calculate derived values
        average_order_value = (
            total_spent / total_orders if total_orders > 0 else Decimal("0")
        )
        last_order = now - timedelta(days=days_since)

        # Preferred categories (based on shop's products)
        products = self.products_by_shop.get(shop.id, [])
        if products:
            categories = list(set([p.product_type for p in products]))
            preferred_categories = random.sample(categories, min(3, len(categories)))
        else:
            preferred_categories = []

        return {
            "shopify_customer_id": f"{shop.id}-{customer_num}",
            "email": email,
            "first_name": first_name,
            "last_name": last_name,
            "total_orders": total_orders,
            "total_spent": total_spent,
            "average_order_value": average_order_value,
            "first_order_date": first_order,
            "last_order_date": last_order,
            "days_since_last_purchase": days_since,
            "purchase_frequency": total_orders / max(1, (now - first_order).days / 30),
            "customer_segment": segment,
            "preferred_categories": preferred_categories,
            "accepts_marketing": random.choice([True, False]),
            "discount_sensitivity": random.uniform(0.3, 0.9),
        }

    def generate_purchase_history(self):
        """Generate purchase history with discounts, refunds, and cancellations."""
        self.print_status("\n🛒 Generating purchase history...")

        for shop in self.shops:
            if not shop.is_active:
                continue

            customers = self.customers_by_shop.get(shop.id, [])
            products = self.products_by_shop.get(shop.id, [])

            if not customers or not products:
                continue

            total_orders = 0

            for customer_idx, customer in enumerate(customers):
                # Generate orders based on customer's total_orders
                for order_num in range(customer.total_orders):
                    # Order date between first and last order date
                    if customer.total_orders == 1:
                        order_date = customer.first_order_date
                    else:
                        days_range = (
                            customer.last_order_date - customer.first_order_date
                        ).days
                        order_date = customer.first_order_date + timedelta(
                            days=random.randint(0, max(1, days_range))
                        )

                    # Determine order characteristics
                    is_cancelled = random.random() < 0.05  # 5% cancelled
                    is_refunded = (
                        random.random() < 0.03 if not is_cancelled else False
                    )  # 3% refunded
                    has_discount = random.random() < 0.30  # 30% use discount

                    # Select 1-5 products for this order
                    num_products = random.randint(1, 5)
                    order_products = random.sample(
                        products, min(num_products, len(products))
                    )

                    # Calculate order total
                    products_purchased = []
                    order_total = Decimal("0")
                    categories = set()

                    for product in order_products:
                        quantity = random.randint(1, 3)
                        price = product.price
                        subtotal = price * quantity
                        order_total += subtotal

                        products_purchased.append(
                            {
                                "id": product.shopify_product_id,
                                "title": product.title,
                                "quantity": quantity,
                                "price": float(price),
                                "sku": product.sku,
                            }
                        )
                        categories.add(product.product_type)

                    # Apply discount
                    discount_amount = Decimal("0")
                    discount_code = None
                    if has_discount and not is_cancelled:
                        discount_code = random.choice(self.DISCOUNT_CODES)
                        # Extract discount percentage from code
                        discount_pct = Decimal(str(random.uniform(0.10, 0.30)))
                        discount_amount = order_total * discount_pct
                        order_total -= discount_amount

                    # Fulfillment status
                    if is_cancelled:
                        fulfillment_status = "cancelled"
                    elif is_refunded:
                        fulfillment_status = "refunded"
                    else:
                        fulfillment_status = random.choice(
                            ["fulfilled", "fulfilled", "fulfilled", "partial", ""]
                        )

                    # Create order
                    CustomerPurchaseHistory.objects.create(
                        customer=customer,
                        shopify_order_id=f"ORD-{shop.id}-{customer.shopify_customer_id}-{order_num+1}",
                        order_number=f"#{shop.id}{customer_idx+1}{order_num+1:03d}",
                        order_date=order_date,
                        order_total=order_total,
                        products_purchased=products_purchased,
                        categories_purchased=list(categories),
                        discount_code_used=discount_code if discount_code else "",
                        discount_amount=discount_amount,
                        fulfillment_status=fulfillment_status,
                        is_cancelled=is_cancelled,
                        is_refunded=is_refunded,
                    )
                    total_orders += 1

            self.print_status(
                f"  ✓ Generated {total_orders} orders for {shop.shopify_domain}"
            )

    def generate_pixel_events(self):
        """Generate pixel tracking events and sessions."""
        self.print_status("\n📊 Generating pixel events and sessions...")

        event_types = [
            "page_view",
            "product_view",
            "collection_view",
            "add_to_cart",
            "remove_from_cart",
            "checkout_started",
            "checkout_completed",
            "search",
        ]

        for shop in self.shops:
            if not shop.is_active:
                continue

            customers = self.customers_by_shop.get(shop.id, [])
            products = self.products_by_shop.get(shop.id, [])

            if not customers or not products:
                continue

            total_sessions = 0
            total_events = 0
            abandoned_carts = 0

            # Generate sessions for random subset of customers (simulate traffic)
            num_sessions = random.randint(100, 300)

            for session_num in range(num_sessions):
                customer = random.choice(customers) if random.random() < 0.7 else None

                # Session characteristics
                session_id = f"sess-{shop.id}-{session_num}"
                started_at = timezone.now() - timedelta(
                    days=random.randint(0, 30),
                    hours=random.randint(0, 23),
                    minutes=random.randint(0, 59),
                )

                # Determine if cart will be abandoned
                will_abandon = random.random() < 0.30  # 30% abandonment rate

                # Create session
                session = CustomerSession.objects.create(
                    shop=shop,
                    session_id=session_id,
                    customer_id=customer.shopify_customer_id if customer else None,
                    customer_email=customer.email if customer else None,
                    started_at=started_at,
                    last_activity=started_at,
                    is_active=False,
                    utm_source=random.choice(
                        ["google", "facebook", "instagram", "direct", "email", ""]
                    ),
                    utm_campaign=random.choice(
                        ["summer_sale", "new_arrivals", "retargeting", ""]
                    ),
                    device_type=random.choice(["desktop", "mobile", "tablet"]),
                    user_agent=f"Mozilla/5.0 ({random.choice(['Windows NT 10.0', 'Macintosh', 'X11', 'iPhone', 'Android'])}) {random.choice(['Chrome', 'Safari', 'Firefox', 'Edge'])}/{random.randint(80, 120)}.0",
                    page_views=0,
                    products_viewed=[],
                    journey_path=[],
                    abandoned_cart=False,
                    total_cart_value=Decimal("0"),
                )

                # Generate events for this session
                num_events = random.randint(3, 20)
                current_time = started_at
                products_viewed = []
                cart_items = []

                for event_num in range(num_events):
                    current_time += timedelta(seconds=random.randint(10, 180))

                    # Determine event type (funnel progression)
                    if event_num == 0:
                        event_type = "page_view"
                    elif event_num < 3:
                        event_type = random.choice(
                            ["product_view", "collection_view", "search"]
                        )
                    elif event_num < num_events - 2 and len(products_viewed) > 0:
                        event_type = random.choice(
                            ["product_view", "add_to_cart", "collection_view"]
                        )
                    elif will_abandon and event_num == num_events - 1:
                        event_type = "add_to_cart"
                    else:
                        event_type = random.choice(["product_view", "checkout_started"])

                    # Select product for event
                    product = (
                        random.choice(products)
                        if event_type in ["product_view", "add_to_cart"]
                        else None
                    )

                    # Create event
                    event_data = {
                        "session": session,
                        "event_type": event_type,
                        "timestamp": current_time,
                    }

                    if product:
                        event_data.update(
                            {
                                "product_id": product.shopify_product_id,
                                "product_title": product.title,
                                "product_price": product.price,
                            }
                        )

                        if event_type == "product_view":
                            products_viewed.append(product.shopify_product_id)
                        elif event_type == "add_to_cart":
                            cart_items.append(
                                {
                                    "product_id": product.shopify_product_id,
                                    "quantity": 1,
                                    "price": float(product.price),
                                }
                            )

                    if event_type in ["add_to_cart", "checkout_started"]:
                        cart_total = sum(
                            item["price"] * item["quantity"] for item in cart_items
                        )
                        event_data.update(
                            {
                                "cart_total": Decimal(str(cart_total)),
                                "cart_item_count": len(cart_items),
                            }
                        )

                    PixelEvent.objects.create(**event_data)
                    total_events += 1

                # Update session with final data
                session.page_views = num_events
                session.products_viewed = list(set(products_viewed))
                session.last_activity = current_time

                if cart_items and will_abandon:
                    session.abandoned_cart = True
                    session.total_cart_value = Decimal(
                        str(
                            sum(item["price"] * item["quantity"] for item in cart_items)
                        )
                    )
                    abandoned_carts += 1

                session.session_duration = (current_time - started_at).seconds
                session.save()

                total_sessions += 1

            self.print_status(
                f"  ✓ Generated {total_sessions} sessions with {total_events} events for {shop.shopify_domain}"
            )
            self.print_status(f"    - Abandoned carts: {abandoned_carts}", YELLOW)

    def generate_product_interactions(self):
        """Generate product interaction data for recommendations."""
        self.print_status("\n🔄 Generating product interactions...")

        for shop in self.shops:
            if not shop.is_active:
                continue

            products = self.products_by_shop.get(shop.id, [])

            if not products:
                continue

            interactions_created = 0

            # Generate interactions for top products
            for product in products[:30]:  # Top 30 products
                # Calculate interaction metrics from product snapshot
                view_count = product.views_count
                add_to_cart_count = product.add_to_cart_count
                purchase_count = product.purchase_count

                # Calculate rates
                view_to_cart_rate = (
                    (add_to_cart_count / view_count) if view_count > 0 else 0
                )
                cart_to_purchase_rate = (
                    (purchase_count / add_to_cart_count) if add_to_cart_count > 0 else 0
                )
                overall_conversion_rate = (
                    (purchase_count / view_count) if view_count > 0 else 0
                )

                # Generate frequently bought together
                fbt_products = random.sample(
                    [p for p in products if p.id != product.id],
                    min(5, len(products) - 1),
                )
                frequently_bought_together = [
                    {
                        "product_id": p.shopify_product_id,
                        "title": p.title,
                        "count": random.randint(5, 50),
                    }
                    for p in fbt_products
                ]

                # Generate frequently viewed together
                fvt_products = random.sample(
                    [p for p in products if p.id != product.id],
                    min(5, len(products) - 1),
                )
                frequently_viewed_together = [
                    {
                        "product_id": p.shopify_product_id,
                        "title": p.title,
                        "count": random.randint(10, 100),
                    }
                    for p in fvt_products
                ]

                ProductInteraction.objects.update_or_create(
                    shop=shop,
                    product_id=product.shopify_product_id,
                    defaults={
                        "product_title": product.title,
                        "view_count": view_count,
                        "add_to_cart_count": add_to_cart_count,
                        "purchase_count": purchase_count,
                        "view_to_cart_rate": Decimal(str(view_to_cart_rate)),
                        "cart_to_purchase_rate": Decimal(str(cart_to_purchase_rate)),
                        "overall_conversion_rate": Decimal(
                            str(overall_conversion_rate)
                        ),
                        "avg_time_on_page": Decimal(str(random.randint(30, 180))),
                        "frequently_bought_together": frequently_bought_together,
                        "frequently_viewed_together": frequently_viewed_together,
                    },
                )
                interactions_created += 1

            self.print_status(
                f"  ✓ Generated {interactions_created} product interactions for {shop.shopify_domain}"
            )

    def print_summary(self):
        """Print summary of generated data."""
        self.print_status("\n" + "=" * 60, BLUE)
        self.print_status("🎉 Test Data Generation Complete!", GREEN)
        self.print_status("=" * 60, BLUE)

        for shop in self.shops:
            self.print_status(
                f"\n📊 {shop.shopify_domain} (Plan: {shop.plan}, Active: {shop.is_active})",
                BLUE,
            )

            if shop.is_active:
                products = self.products_by_shop.get(shop.id, [])
                customers = self.customers_by_shop.get(shop.id, [])

                product_count = len(products)
                active_products = sum(1 for p in products if p.status == "active")
                low_stock = sum(1 for p in products if p.is_low_stock)

                customer_count = len(customers)
                orders = CustomerPurchaseHistory.objects.filter(customer__shop=shop)
                order_count = orders.count()
                total_revenue = sum(float(o.order_total) for o in orders)
                cancelled = orders.filter(is_cancelled=True).count()
                refunded = orders.filter(is_refunded=True).count()

                sessions = CustomerSession.objects.filter(shop=shop)
                session_count = sessions.count()
                abandoned = sessions.filter(abandoned_cart=True).count()

                events = PixelEvent.objects.filter(session__shop=shop)
                event_count = events.count()

                interactions = ProductInteraction.objects.filter(shop=shop).count()

                self.print_status(
                    f"  Products: {product_count} (Active: {active_products}, Low Stock: {low_stock})"
                )
                self.print_status(f"  Customers: {customer_count}")
                self.print_status(
                    f"  Orders: {order_count} (Cancelled: {cancelled}, Refunded: {refunded})"
                )
                self.print_status(f"  Revenue: ${total_revenue:,.2f}")
                self.print_status(
                    f"  Sessions: {session_count} (Abandoned Carts: {abandoned})"
                )
                self.print_status(f"  Events: {event_count}")
                self.print_status(f"  Product Interactions: {interactions}")
            else:
                self.print_status("  (Inactive - no data generated)", YELLOW)

        self.print_status("\n" + "=" * 60, BLUE)
        self.print_status("\n✅ You can now test all API endpoints!", GREEN)
        self.print_status("\n📝 Example API calls:", BLUE)
        self.print_status(
            f'  curl -X GET "http://localhost:8000/api/analytics/customer/analytics/segments/" \\'
        )
        self.print_status(
            f'    -H "X-Shopify-Shop-Domain: {self.shops[0].shopify_domain}"'
        )
        self.print_status(
            f'\n  curl -X GET "http://localhost:8000/api/analytics/product/products/bundles/" \\'
        )
        self.print_status(
            f'    -H "X-Shopify-Shop-Domain: {self.shops[0].shopify_domain}"'
        )
        self.print_status(
            f'\n  curl -X GET "http://localhost:8000/api/analytics/store/dashboard/overview/" \\'
        )
        self.print_status(
            f'    -H "X-Shopify-Shop-Domain: {self.shops[0].shopify_domain}"'
        )
        self.print_status("\n")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Generate comprehensive test data for Shopify backend"
    )
    parser.add_argument(
        "--products",
        type=int,
        default=60,
        help="Number of products to generate for the target shop (default: 60)",
    )
    parser.add_argument(
        "--customers",
        type=int,
        default=150,
        help="Number of customers to generate for the target shop (default: 150)",
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Clear existing test shops before generating new data (only affects test-* domains)",
    )

    args = parser.parse_args()

    if args.clear:
        print(f"{YELLOW}⚠️  Clearing existing test data...{NC}")
        with transaction.atomic():
            Shop.objects.filter(shopify_domain__contains="test-").delete()
        print(f"{GREEN}✅ Cleared existing test data{NC}")

    generator = TestDataGenerator(
        num_products_per_shop=args.products,
        num_customers_per_shop=args.customers,
    )

    try:
        generator.generate_all()
    except Exception as e:
        print(f"{RED}❌ Error generating test data: {e}{NC}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
