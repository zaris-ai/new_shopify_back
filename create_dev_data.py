#!/usr/bin/env python
"""
Production data generator for Shopify demo.
Creates realistic store data for app approval demonstration.

Usage:
    # For production shop (avidarta.myshopify.com)
    python create_dev_data.py --shop avidarta.myshopify.com
    
    # For development testing
    python create_dev_data.py --shop test-dev-shop.myshopify.com
"""

import os
import sys
import django
import argparse

# Setup Django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.utils import timezone
from datetime import timedelta
from decimal import Decimal
import random
from store.models import Shop, ProductSnapshot, CustomerProfile, CustomerPurchaseHistory
from customer_analyze.models import CustomerSession, PixelEvent

def create_dev_data(shop_domain='avidarta.myshopify.com'):
    """Create development data for testing."""
    print("🚀 Creating demo data for Shopify approval...")
    print(f"📍 Target shop: {shop_domain}")
    
    # Get existing shop (don't create new one)
    try:
        shop = Shop.objects.get(shopify_domain=shop_domain, is_active=True)
        print(f"✅ Shop found: {shop.shopify_domain} (ID: {shop.id})")
    except Shop.DoesNotExist:
        print(f"❌ Shop '{shop_domain}' not found in database!")
        print("   Make sure the shop is installed and active.")
        sys.exit(1)
    
    # Create diverse product catalog for realistic demo
    products_data = [
        # Apparel
        {'title': 'Premium Cotton T-Shirt', 'price': 29.99, 'inventory': 150, 'sku': 'TSH-001', 'type': 'Apparel'},
        {'title': 'Classic Blue Jeans', 'price': 79.99, 'inventory': 80, 'sku': 'JNS-001', 'type': 'Apparel'},
        {'title': 'Summer Floral Dress', 'price': 89.99, 'inventory': 45, 'sku': 'DRS-001', 'type': 'Apparel'},
        {'title': 'Leather Jacket Vintage', 'price': 249.99, 'inventory': 25, 'sku': 'JKT-001', 'type': 'Apparel'},
        {'title': 'Wool Sweater Cozy', 'price': 69.99, 'inventory': 60, 'sku': 'SWT-001', 'type': 'Apparel'},
        {'title': 'Casual Cargo Shorts', 'price': 39.99, 'inventory': 90, 'sku': 'SHO-001', 'type': 'Apparel'},
        
        # Footwear
        {'title': 'Running Shoes Pro', 'price': 129.99, 'inventory': 40, 'sku': 'FTW-001', 'type': 'Footwear'},
        {'title': 'Leather Boots Winter', 'price': 159.99, 'inventory': 30, 'sku': 'FTW-002', 'type': 'Footwear'},
        {'title': 'Canvas Sneakers White', 'price': 59.99, 'inventory': 75, 'sku': 'FTW-003', 'type': 'Footwear'},
        
        # Accessories
        {'title': 'Leather Wallet Brown', 'price': 49.99, 'inventory': 100, 'sku': 'ACC-001', 'type': 'Accessories'},
        {'title': 'Designer Sunglasses', 'price': 149.99, 'inventory': 50, 'sku': 'ACC-002', 'type': 'Accessories'},
        {'title': 'Silver Watch Classic', 'price': 299.99, 'inventory': 20, 'sku': 'ACC-003', 'type': 'Accessories'},
        {'title': 'Silk Scarf Floral', 'price': 34.99, 'inventory': 80, 'sku': 'ACC-004', 'type': 'Accessories'},
        
        # Electronics
        {'title': 'Wireless Headphones Pro', 'price': 199.99, 'inventory': 35, 'sku': 'ELE-001', 'type': 'Electronics'},
        {'title': 'Smart Watch Fitness', 'price': 249.99, 'inventory': 28, 'sku': 'ELE-002', 'type': 'Electronics'},
        
        # Home & Living
        {'title': 'Cotton Bedsheet Set', 'price': 79.99, 'inventory': 45, 'sku': 'HOM-001', 'type': 'Home & Living'},
        {'title': 'Ceramic Planter Large', 'price': 44.99, 'inventory': 60, 'sku': 'HOM-002', 'type': 'Home & Living'},
        {'title': 'LED Desk Lamp Modern', 'price': 39.99, 'inventory': 55, 'sku': 'HOM-003', 'type': 'Home & Living'},
    ]
    
    print("\n📦 Creating product catalog...")
    products = []
    for i, prod in enumerate(products_data, start=1):
        product, created = ProductSnapshot.objects.update_or_create(
            shop=shop,
            shopify_product_id=str(9000000 + i),  # High IDs to avoid conflicts
            defaults={
                'title': prod['title'],
                'handle': prod['title'].lower().replace(' ', '-').replace('--', '-'),
                'product_type': prod.get('type', 'General'),
                'vendor': 'Avidarta Store',
                'tags': 'demo, analytics, featured',
                'status': 'active',
                'sku': prod['sku'],
                'price': Decimal(str(prod['price'])),
                'compare_at_price': Decimal(str(prod['price'] * 1.25)),  # 25% markup
                'inventory_quantity': prod['inventory'],
                'is_active': True,
            }
        )
        products.append(product)
        if created:
            print(f"  ✅ Created: {prod['title']} - ${prod['price']}")
    
    # Create realistic customer base
    print("\n👥 Creating customer profiles...")
    customers_data = [
        {'name': 'Sarah Mitchell', 'email': 'sarah.mitchell@example.com'},
        {'name': 'James Anderson', 'email': 'james.anderson@example.com'},
        {'name': 'Emily Chen', 'email': 'emily.chen@example.com'},
        {'name': 'Michael Rodriguez', 'email': 'michael.r@example.com'},
        {'name': 'Jessica Taylor', 'email': 'jessica.t@example.com'},
        {'name': 'David Kim', 'email': 'david.kim@example.com'},
        {'name': 'Lisa Thompson', 'email': 'lisa.thompson@example.com'},
        {'name': 'Robert Martinez', 'email': 'robert.m@example.com'},
        {'name': 'Amanda White', 'email': 'amanda.white@example.com'},
        {'name': 'Christopher Lee', 'email': 'chris.lee@example.com'},
    ]
    
    customers = []
    for i, cust in enumerate(customers_data, start=1):
        customer, created = CustomerProfile.objects.update_or_create(
            shop=shop,
            shopify_customer_id=str(8000000 + i),  # High IDs to avoid conflicts
            defaults={
                'email': cust['email'],
                'first_name': cust['name'].split()[0],
                'last_name': ' '.join(cust['name'].split()[1:]),
                'total_spent': Decimal('0'),
                'total_orders': 0,
                'is_active': True,
            }
        )
        customers.append(customer)
        if created:
            print(f"  ✅ Created: {cust['name']}")
    
    # Create realistic purchase history over 60 days (more data for better charts)
    print("\n📊 Creating purchase history (60 days)...")
    now = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)  # Start of today
    order_counter = 1
    
    # Weight recent days to have more orders (realistic growth pattern)
    for day in range(60):
        order_date = now - timedelta(days=day)
        
        # More orders in recent days (simulate growth)
        if day < 10:
            num_orders = random.randint(4, 8)  # Recent: 4-8 orders/day
        elif day < 30:
            num_orders = random.randint(2, 6)  # Mid: 2-6 orders/day
        else:
            num_orders = random.randint(1, 4)  # Older: 1-4 orders/day
        
        for _ in range(num_orders):
            customer = random.choice(customers)
            
            # 30% chance of multi-item order
            num_items = 1 if random.random() > 0.3 else random.randint(2, 3)
            
            # Select products for this order
            order_products = random.sample(products, min(num_items, len(products)))
            
            order_total = Decimal('0')
            products_purchased = []
            categories = set()
            
            for product in order_products:
                quantity = random.randint(1, 2)
                item_total = product.price * quantity
                order_total += item_total
                
                products_purchased.append({
                    'product_id': product.shopify_product_id,
                    'title': product.title,
                    'quantity': quantity,
                    'price': str(product.price),
                    'total': str(item_total),
                })
                categories.add(product.product_type)
            
            # 15% of orders have a discount
            discount_amount = Decimal('0')
            discount_code = ''
            if random.random() < 0.15:
                discount_amount = order_total * Decimal('0.10')  # 10% discount
                discount_code = 'WELCOME10'
            
            # Create purchase record
            purchase = CustomerPurchaseHistory.objects.create(
                customer=customer,
                shopify_order_id=f"DEMO-{shop.id}-{random.randint(100000, 999999)}",
                order_number=f"#{1000 + order_counter}",
                order_date=order_date,
                order_total=order_total - discount_amount,
                products_purchased=products_purchased,
                categories_purchased=list(categories),
                discount_code_used=discount_code,
                discount_amount=discount_amount,
                fulfillment_status='fulfilled',
                is_active=True,
            )
            
            # Update customer stats
            customer.total_spent += (order_total - discount_amount)
            customer.total_orders += 1
            customer.last_order_date = order_date
            if not customer.first_order_date:
                customer.first_order_date = order_date
            customer.save(update_fields=['total_spent', 'total_orders', 'last_order_date', 'first_order_date'])
            
    
    # Get all orders to link with sessions
    all_orders = list(CustomerPurchaseHistory.objects.filter(customer__shop=shop).order_by('order_date'))
    order_index = 0
    
    # Create customer sessions and pixel events for analytics
    print("\n🔄 Creating customer sessions and pixel events...")
    
    # Define traffic channels and device types
    channels = ['organic', 'direct', 'social', 'email', 'paid']
    devices = ['desktop', 'mobile', 'tablet']
    
    session_counter = 0
    total_add_to_cart = 0
    total_checkouts = 0
    abandoned_sessions = 0
    completed_purchases = 0
    
    # Generate sessions for the last 60 days
    for day in range(60):
        base_date = now - timedelta(days=day)
        
        # More sessions in recent days
        if day < 10:
            num_sessions = random.randint(50, 80)
        elif day < 30:
            num_sessions = random.randint(30, 60)
        else:
            num_sessions = random.randint(20, 40)
        
        for _ in range(num_sessions):
            # Add random time variation throughout the day (0-23 hours, 0-59 minutes)
            session_date = base_date + timedelta(
                hours=random.randint(0, 23),
                minutes=random.randint(0, 59),
                seconds=random.randint(0, 59)
            )
            
            # 30% of sessions belong to known customers
            customer = random.choice(customers) if random.random() < 0.3 else None
            
            # Select random channel and device
            utm_source = random.choice(channels)
            device_type = random.choice(devices)
            
            # Create session
            session = CustomerSession.objects.create(
                shop=shop,
                session_id=f"sess_{shop.id}_{base_date.strftime('%Y%m%d')}_{session_counter}",
                customer_id=customer.shopify_customer_id if customer else None,
                customer_email=customer.email if customer else None,
                page_views=random.randint(1, 10),
                device_type=device_type,
                utm_source=utm_source,
                is_active=False,
            )
            
            # Override auto_now_add fields with our custom dates
            session.started_at = session_date
            session.last_activity = session_date + timedelta(minutes=random.randint(1, 30))
            session.save(update_fields=['started_at', 'last_activity'])
            
            # Randomly select products viewed
            num_products_viewed = random.randint(1, 5)
            products_viewed = random.sample(products, min(num_products_viewed, len(products)))
            session.products_viewed = [p.shopify_product_id for p in products_viewed]
            
            # Create pixel events for this session
            event_time = session_date
            
            # Page view event
            page_view_event = PixelEvent.objects.create(
                session=session,
                event_type='page_view',
                is_active=True,
            )
            page_view_event.timestamp = event_time
            page_view_event.save(update_fields=['timestamp'])
            event_time += timedelta(seconds=random.randint(5, 20))
            
            # Product view events
            for product in products_viewed:
                product_view_event = PixelEvent.objects.create(
                    session=session,
                    event_type='product_view',
                    product_id=product.shopify_product_id,
                    product_title=product.title,
                    product_price=product.price,
                    is_active=True,
                )
                product_view_event.timestamp = event_time
                product_view_event.save(update_fields=['timestamp'])
                event_time += timedelta(seconds=random.randint(10, 60))
            
            # 40% of sessions add items to cart
            if random.random() < 0.4:
                cart_product = random.choice(products_viewed)
                cart_value = cart_product.price
                
                session.cart_items = [{
                    'product_id': cart_product.shopify_product_id,
                    'title': cart_product.title,
                    'price': str(cart_product.price),
                    'quantity': 1,
                }]
                session.total_cart_value = cart_value
                
                add_to_cart_event = PixelEvent.objects.create(
                    session=session,
                    event_type='add_to_cart',
                    product_id=cart_product.shopify_product_id,
                    product_title=cart_product.title,
                    product_price=cart_product.price,
                    cart_total=cart_value,
                    is_active=True,
                )
                add_to_cart_event.timestamp = event_time
                add_to_cart_event.save(update_fields=['timestamp'])
                
                total_add_to_cart += 1
                event_time += timedelta(seconds=random.randint(30, 120))
                
                # 60% of add-to-cart proceed to checkout
                if random.random() < 0.6:
                    checkout_event = PixelEvent.objects.create(
                        session=session,
                        event_type='checkout_started',
                        cart_total=cart_value,
                        is_active=True,
                    )
                    checkout_event.timestamp = event_time
                    checkout_event.save(update_fields=['timestamp'])
                    total_checkouts += 1
                    event_time += timedelta(seconds=random.randint(60, 300))
                    
                    # 70% of checkouts complete purchase
                    if random.random() < 0.7 and order_index < len(all_orders):
                        # Link this session to an actual order
                        order = all_orders[order_index]
                        order_index += 1
                        
                        completed_event = PixelEvent.objects.create(
                            session=session,
                            event_type='checkout_completed',
                            cart_total=cart_value,
                            order_id=order.shopify_order_id,
                            is_active=True,
                        )
                        completed_event.timestamp = event_time
                        completed_event.save(update_fields=['timestamp'])
                        completed_purchases += 1
                    else:
                        # Abandoned at checkout
                        session.abandoned_cart = True
                        abandoned_sessions += 1
                else:
                    # Abandoned after add to cart
                    session.abandoned_cart = True
                    abandoned_sessions += 1
            
            # Update session metrics
            session.session_duration = int((session.last_activity - session.started_at).total_seconds())
            session.save()
            
            session_counter += 1
    
    print(f"  ✅ Created {session_counter} sessions")
    print(f"  ✅ {total_add_to_cart} add-to-cart events")
    print(f"  ✅ {total_checkouts} checkout started events")
    print(f"  ✅ {completed_purchases} completed purchases")
    print(f"  ✅ {abandoned_sessions} abandoned carts")
    
    # Calculate and display summary statistics
    print("\n" + "="*60)
    print("📊 DEMO DATA SUMMARY")
    print("="*60)
    
    total_orders = CustomerPurchaseHistory.objects.filter(customer__shop=shop).count()
    total_revenue = sum(
        purchase.order_total 
        for purchase in CustomerPurchaseHistory.objects.filter(customer__shop=shop)
    )
    
    # Customer segments
    vip_customers = CustomerProfile.objects.filter(shop=shop, total_spent__gte=500).count()
    active_customers = CustomerProfile.objects.filter(shop=shop, total_orders__gte=2).count()
    
    print(f"\n🏪 Shop: {shop.shopify_domain} (ID: {shop.id})")
    print(f"📦 Products: {len(products)} items")
    print(f"👥 Customers: {len(customers)} profiles")
    print(f"   - VIP Customers (>$500): {vip_customers}")
    print(f"   - Active Customers (2+ orders): {active_customers}")
    print(f"🛒 Orders: {total_orders} orders over 60 days")
    print(f"💰 Total Revenue: ${total_revenue:.2f}")
    print(f"📈 Average Order Value: ${(total_revenue / total_orders):.2f}")
    
    print(f"\n✅ Demo data created successfully!")
    print(f"\n📹 Ready for Shopify approval video!")
    print(f"🌐 Access your analytics dashboard to view the data")
    print("="*60 + "\n")

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Generate demo data for Shopify app')
    parser.add_argument(
        '--shop',
        type=str,
        default='avidarta.myshopify.com',
        help='Shopify domain (default: avidarta.myshopify.com)'
    )
    
    args = parser.parse_args()
    create_dev_data(shop_domain=args.shop)
