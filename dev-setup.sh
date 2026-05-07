#!/bin/bash

# Shopify Backend - Local Development Setup Script
# Simple setup for backend development and testing

echo "🚀 Shopify Backend - Local Development Setup"
echo "============================================="
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check prerequisites
echo "📋 Checking prerequisites..."

# Check Python
if ! command -v python3 &> /dev/null; then
    echo -e "${RED}❌ Python 3 is not installed. Please install Python 3.11+${NC}"
    exit 1
fi
echo -e "${GREEN}✅ Python $(python3 --version | cut -d' ' -f2) found${NC}"

echo ""
echo "🎯 Starting backend development setup..."

# Navigate to backend directory
cd "$(dirname "$0")" || exit 1

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo ""
    echo "🐍 Creating Python virtual environment..."
    python3 -m venv venv
    echo -e "${GREEN}✅ Virtual environment created${NC}"
else
    echo -e "${YELLOW}⚠️  Virtual environment already exists${NC}"
fi

# Activate virtual environment
echo ""
echo "🔄 Activating virtual environment..."
source venv/bin/activate

# Upgrade pip
echo ""
echo "📦 Upgrading pip..."
pip install --upgrade pip --quiet

# Install dependencies
echo ""
echo "📥 Installing Python dependencies..."
if [ -f "requirements.txt" ]; then
    pip install -r requirements.txt --quiet
    echo -e "${GREEN}✅ Dependencies installed${NC}"
else
    echo -e "${RED}❌ requirements.txt not found${NC}"
    exit 1
fi

# Create .env file if it doesn't exist
if [ ! -f ".env" ]; then
    echo ""
    echo "📝 Creating .env file for development..."
    cat > .env << 'EOF'
# Development Environment Configuration
DEBUG=True
SECRET_KEY=dev-secret-key-change-in-production-please-use-a-long-random-string

# Allowed Hosts
ALLOWED_HOSTS=localhost,127.0.0.1

# Database (SQLite for development)
DATABASE_URL=sqlite:///db.sqlite3

# Redis (optional for development)
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/0

# Shopify API (development - you can add real credentials later)
SHOPIFY_API_KEY=your-api-key-here
SHOPIFY_API_SECRET=your-api-secret-here
SHOPIFY_SCOPES=read_products,write_products,read_orders,read_customers,write_discounts
SHOPIFY_API_VERSION=2024-10

# App URLs
APP_URL=http://localhost:3000
BACKEND_URL=http://localhost:8000

# CORS
CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
EOF
    echo -e "${GREEN}✅ Created .env file${NC}"
    echo -e "${YELLOW}⚠️  Update .env with your Shopify credentials if needed${NC}"
else
    echo -e "${YELLOW}⚠️  .env file already exists${NC}"
    
    # Check if it's using Docker database
    if grep -q "DATABASE_URL=postgresql://.*@db:" .env 2>/dev/null; then
        echo -e "${RED}⚠️  Your .env is configured for Docker (PostgreSQL host 'db')${NC}"
        echo ""
        read -p "Replace with local development .env? (y/n): " replace_env
        
        if [ "$replace_env" = "y" ] || [ "$replace_env" = "Y" ]; then
            # Backup old .env
            cp .env .env.backup.$(date +%Y%m%d_%H%M%S)
            echo -e "${GREEN}✅ Backed up old .env${NC}"
            
            # Create new .env for local dev
            cat > .env << 'EOF'
# Development Environment Configuration
DEBUG=True
SECRET_KEY=dev-secret-key-change-in-production-please-use-a-long-random-string

# Allowed Hosts
ALLOWED_HOSTS=localhost,127.0.0.1

# Database (SQLite for development)
DATABASE_URL=sqlite:///db.sqlite3

# Redis (optional for development)
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/0

# Shopify API (development - you can add real credentials later)
SHOPIFY_API_KEY=your-api-key-here
SHOPIFY_API_SECRET=your-api-secret-here
SHOPIFY_SCOPES=read_products,write_products,read_orders,read_customers,write_discounts
SHOPIFY_API_VERSION=2024-10

# App URLs
APP_URL=http://localhost:3000
BACKEND_URL=http://localhost:8000

# CORS
CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
EOF
            echo -e "${GREEN}✅ Created local development .env${NC}"
        else
            echo -e "${RED}❌ Cannot proceed with Docker database configuration${NC}"
            echo "Please either:"
            echo "  1. Run this script again and replace the .env"
            echo "  2. Manually update DATABASE_URL in .env to: sqlite:///db.sqlite3"
            echo "  3. Use docker-compose for Docker-based setup"
            exit 1
        fi
    fi
fi

# Run migrations
echo ""
echo "🗄️  Running database migrations..."
python manage.py migrate

if [ $? -eq 0 ]; then
    echo -e "${GREEN}✅ Migrations completed${NC}"
else
    echo -e "${RED}❌ Migration failed${NC}"
    exit 1
fi

# Create superuser
echo ""
echo "👤 Creating Django superuser..."
echo -e "${YELLOW}You can skip this if you already have a superuser${NC}"
echo ""

# Check if superuser already exists
python manage.py shell << 'PYTHON_EOF'
from django.contrib.auth import get_user_model
User = get_user_model()
if User.objects.filter(is_superuser=True).exists():
    print("\n✅ Superuser already exists")
    exit(0)
else:
    exit(1)
PYTHON_EOF

if [ $? -eq 0 ]; then
    echo -e "${GREEN}Superuser already exists, skipping...${NC}"
else
    echo "Creating superuser (press Ctrl+C to skip)..."
    python manage.py createsuperuser --username admin --email admin@example.com || true
fi

# Create test shop data (optional)
echo ""
read -p "📊 Create test shop and product data for development? (y/n): " create_test_data

if [ "$create_test_data" = "y" ] || [ "$create_test_data" = "Y" ]; then
    echo ""
    echo "🌱 Creating test data..."
    python manage.py shell << 'PYTHON_EOF'
from store.models.shop_models import Shop
from store.models.product_models import ProductSnapshot
from django.utils import timezone
from decimal import Decimal
import random
import sys

try:
    # Create test shop
    shop, created = Shop.objects.get_or_create(
        shopify_domain='test-dev-shop.myshopify.com',
        defaults={
            'access_token': 'test-token-for-development',
            'plan': 'free',
            'is_active': True,
        }
    )
    
    if created:
        print(f"✅ Created test shop: {shop.shopify_domain}")
    else:
        print(f"⚠️  Test shop already exists: {shop.shopify_domain}")
    
    # Create test products
    products_data = [
        {
            'title': 'Premium Cotton T-Shirt',
            'handle': 'premium-cotton-t-shirt',
            'sku': 'TSHIRT-001',
            'price': Decimal('29.99'),
            'compare_at_price': Decimal('39.99'),
            'inventory': 150,
            'vendor': 'Fashion Co',
            'product_type': 'Apparel',
            'tags': ['clothing', 'casual', 'cotton', 'bestseller'],
            'image_url': 'https://cdn.shopify.com/s/files/1/0000/0000/products/tshirt.jpg',
            'status': 'active',
        },
        {
            'title': 'Classic Blue Jeans',
            'handle': 'classic-blue-jeans',
            'sku': 'JEANS-002',
            'price': Decimal('79.99'),
            'compare_at_price': None,
            'inventory': 85,
            'vendor': 'Denim Works',
            'product_type': 'Apparel',
            'tags': ['clothing', 'jeans', 'denim'],
            'image_url': 'https://cdn.shopify.com/s/files/1/0000/0000/products/jeans.jpg',
            'status': 'active',
        },
        {
            'title': 'Running Shoes Pro',
            'handle': 'running-shoes-pro',
            'sku': 'SHOES-003',
            'price': Decimal('129.99'),
            'compare_at_price': Decimal('159.99'),
            'inventory': 45,
            'vendor': 'SportGear',
            'product_type': 'Footwear',
            'tags': ['shoes', 'sports', 'running', 'sale'],
            'image_url': 'https://cdn.shopify.com/s/files/1/0000/0000/products/shoes.jpg',
            'status': 'active',
        },
        {
            'title': 'Summer Floral Dress',
            'handle': 'summer-floral-dress',
            'sku': 'DRESS-004',
            'price': Decimal('59.99'),
            'compare_at_price': Decimal('89.99'),
            'inventory': 30,
            'vendor': 'Fashion Co',
            'product_type': 'Apparel',
            'tags': ['clothing', 'dress', 'summer', 'floral', 'sale'],
            'image_url': 'https://cdn.shopify.com/s/files/1/0000/0000/products/dress.jpg',
            'status': 'active',
        },
        {
            'title': 'Leather Jacket Vintage',
            'handle': 'leather-jacket-vintage',
            'sku': 'JACKET-005',
            'price': Decimal('199.99'),
            'compare_at_price': None,
            'inventory': 15,
            'vendor': 'Premium Leather',
            'product_type': 'Outerwear',
            'tags': ['clothing', 'jacket', 'leather', 'vintage'],
            'image_url': 'https://cdn.shopify.com/s/files/1/0000/0000/products/jacket.jpg',
            'status': 'active',
        },
        {
            'title': 'Casual Sneakers White',
            'handle': 'casual-sneakers-white',
            'sku': 'SNEAK-006',
            'price': Decimal('89.99'),
            'compare_at_price': None,
            'inventory': 120,
            'vendor': 'SportGear',
            'product_type': 'Footwear',
            'tags': ['shoes', 'casual', 'sneakers', 'white'],
            'image_url': 'https://cdn.shopify.com/s/files/1/0000/0000/products/sneakers.jpg',
            'status': 'active',
        },
        {
            'title': 'Wool Sweater Gray',
            'handle': 'wool-sweater-gray',
            'sku': 'SWEATER-007',
            'price': Decimal('69.99'),
            'compare_at_price': Decimal('99.99'),
            'inventory': 8,
            'vendor': 'Winter Warmth',
            'product_type': 'Apparel',
            'tags': ['clothing', 'sweater', 'wool', 'winter', 'sale'],
            'image_url': 'https://cdn.shopify.com/s/files/1/0000/0000/products/sweater.jpg',
            'status': 'active',
        },
        {
            'title': 'Cotton Socks 3-Pack',
            'handle': 'cotton-socks-3-pack',
            'sku': 'SOCKS-008',
            'price': Decimal('15.99'),
            'compare_at_price': None,
            'inventory': 300,
            'vendor': 'Basics Inc',
            'product_type': 'Accessories',
            'tags': ['accessories', 'socks', 'cotton', 'basics'],
            'image_url': 'https://cdn.shopify.com/s/files/1/0000/0000/products/socks.jpg',
            'status': 'active',
        },
        {
            'title': 'Designer Handbag',
            'handle': 'designer-handbag',
            'sku': 'BAG-009',
            'price': Decimal('249.99'),
            'compare_at_price': Decimal('349.99'),
            'inventory': 5,
            'vendor': 'Luxury Bags',
            'product_type': 'Accessories',
            'tags': ['accessories', 'handbag', 'luxury', 'designer', 'sale'],
            'image_url': 'https://cdn.shopify.com/s/files/1/0000/0000/products/handbag.jpg',
            'status': 'active',
        },
        {
            'title': 'Sunglasses Aviator',
            'handle': 'sunglasses-aviator',
            'sku': 'GLASS-010',
            'price': Decimal('49.99'),
            'compare_at_price': None,
            'inventory': 2,
            'vendor': 'Eye Style',
            'product_type': 'Accessories',
            'tags': ['accessories', 'sunglasses', 'aviator', 'summer'],
            'image_url': 'https://cdn.shopify.com/s/files/1/0000/0000/products/sunglasses.jpg',
            'status': 'active',
        },
        {
            'title': 'Winter Coat Puffer',
            'handle': 'winter-coat-puffer',
            'sku': 'COAT-011',
            'price': Decimal('149.99'),
            'compare_at_price': None,
            'inventory': 0,
            'vendor': 'Winter Warmth',
            'product_type': 'Outerwear',
            'tags': ['clothing', 'coat', 'winter', 'puffer'],
            'image_url': 'https://cdn.shopify.com/s/files/1/0000/0000/products/coat.jpg',
            'status': 'active',
        },
        {
            'title': 'Summer Hat Straw',
            'handle': 'summer-hat-straw',
            'sku': 'HAT-012',
            'price': Decimal('24.99'),
            'compare_at_price': None,
            'inventory': 75,
            'vendor': 'Accessories Plus',
            'product_type': 'Accessories',
            'tags': ['accessories', 'hat', 'summer', 'straw'],
            'image_url': 'https://cdn.shopify.com/s/files/1/0000/0000/products/hat.jpg',
            'status': 'draft',
        },
    ]
    
    products_created = 0
    products_updated = 0
    
    for i, prod_data in enumerate(products_data, start=1):
        # Generate random analytics data
        views = random.randint(100, 2000)
        add_to_cart = int(views * random.uniform(0.05, 0.20))
        purchases = int(add_to_cart * random.uniform(0.20, 0.60))
        revenue = purchases * float(prod_data['price'])
        
        product, created = ProductSnapshot.objects.update_or_create(
            shop=shop,
            shopify_product_id=f'gid://shopify/Product/{1000000 + i}',
            defaults={
                'title': prod_data['title'],
                'handle': prod_data['handle'],
                'sku': prod_data['sku'],
                'price': prod_data['price'],
                'compare_at_price': prod_data['compare_at_price'],
                'inventory_quantity': prod_data['inventory'],
                'vendor': prod_data['vendor'],
                'product_type': prod_data['product_type'],
                'tags': prod_data['tags'],
                'variants_count': random.randint(1, 5),
                'image_url': prod_data['image_url'],
                'status': prod_data['status'],
                'published_at': timezone.now() if prod_data['status'] == 'active' else None,
                'views_count': views,
                'add_to_cart_count': add_to_cart,
                'purchase_count': purchases,
                'revenue': Decimal(str(revenue)),
                'is_active': True,
            }
        )
        
        if created:
            products_created += 1
            print(f"✅ Created product: {prod_data['title']}")
        else:
            products_updated += 1
            print(f"🔄 Updated product: {prod_data['title']}")
    
    # Create test customers
    from store.models import CustomerProfile, CustomerPurchaseHistory
    from datetime import timedelta
    
    customers_data = [
        {
            'email': 'john.doe@example.com',
            'first_name': 'John',
            'last_name': 'Doe',
            'segment': 'vip',
            'total_orders': 25,
            'total_spent': Decimal('2450.75'),
            'days_since': 5,
        },
        {
            'email': 'jane.smith@example.com',
            'first_name': 'Jane',
            'last_name': 'Smith',
            'segment': 'loyal',
            'total_orders': 12,
            'total_spent': Decimal('980.50'),
            'days_since': 15,
        },
        {
            'email': 'bob.wilson@example.com',
            'first_name': 'Bob',
            'last_name': 'Wilson',
            'segment': 'at_risk',
            'total_orders': 5,
            'total_spent': Decimal('425.00'),
            'days_since': 120,
        },
        {
            'email': 'alice.johnson@example.com',
            'first_name': 'Alice',
            'last_name': 'Johnson',
            'segment': 'new',
            'total_orders': 1,
            'total_spent': Decimal('79.99'),
            'days_since': 3,
        },
        {
            'email': 'charlie.brown@example.com',
            'first_name': 'Charlie',
            'last_name': 'Brown',
            'segment': 'one_time',
            'total_orders': 1,
            'total_spent': Decimal('129.99'),
            'days_since': 45,
        },
    ]
    
    customers_created = 0
    customers_updated = 0
    
    print("\n📊 Creating test customers...")
    for cust_data in customers_data:
        customer, created = CustomerProfile.objects.update_or_create(
            shop=shop,
            email=cust_data['email'],
            defaults={
                'shopify_customer_id': f"gid://shopify/Customer/{random.randint(10000000, 99999999)}",
                'first_name': cust_data['first_name'],
                'last_name': cust_data['last_name'],
                'total_orders': cust_data['total_orders'],
                'total_spent': cust_data['total_spent'],
                'average_order_value': cust_data['total_spent'] / cust_data['total_orders'],
                'last_order_date': timezone.now() - timedelta(days=cust_data['days_since']),
                'first_order_date': timezone.now() - timedelta(days=cust_data['days_since'] + (cust_data['total_orders'] * 30)),
                'days_since_last_purchase': cust_data['days_since'],
                'purchase_frequency': cust_data['total_orders'] / ((cust_data['days_since'] + (cust_data['total_orders'] * 30)) / 30),
                'customer_segment': cust_data['segment'],
                'preferred_categories': ['Apparel', 'Footwear'] if random.random() > 0.5 else ['Footwear'],
                'preferred_price_range': {'min': 20, 'max': 150},
                'discount_sensitivity': round(random.uniform(0.3, 0.9), 2),
                'tags': ['loyal_customer'] if cust_data['segment'] in ['vip', 'loyal'] else [],
                'accepts_marketing': True,
                'is_active': True,
            }
        )
        
        if created:
            customers_created += 1
            print(f"✅ Created customer: {cust_data['email']}")
            
            # Create 2-3 purchase history records for each customer
            num_purchases = min(cust_data['total_orders'], 3)
            for i in range(num_purchases):
                order_date = timezone.now() - timedelta(days=cust_data['days_since'] + (i * 30))
                order_total = cust_data['total_spent'] / cust_data['total_orders']
                
                CustomerPurchaseHistory.objects.create(
                    customer=customer,
                    shopify_order_id=f"gid://shopify/Order/{random.randint(1000000, 9999999)}",
                    order_number=f"#{random.randint(1000, 9999)}",
                    order_date=order_date,
                    order_total=order_total,
                    products_purchased=[
                        {
                            'id': 'prod-1',
                            'title': 'Sample Product',
                            'price': float(order_total / 2),
                            'quantity': 1
                        },
                        {
                            'id': 'prod-2',
                            'title': 'Another Product',
                            'price': float(order_total / 2),
                            'quantity': 1
                        }
                    ],
                    categories_purchased=['Apparel', 'Footwear'],
                    discount_code_used='SAVE10' if random.random() > 0.5 else '',
                    discount_amount=order_total * Decimal('0.1') if random.random() > 0.5 else Decimal('0'),
                    fulfillment_status='fulfilled',
                    fulfilled_at=order_date + timedelta(days=2),
                    is_active=True,
                )
        else:
            customers_updated += 1
            print(f"🔄 Updated customer: {cust_data['email']}")
    
    print("\n🎉 Test data setup complete!")
    print(f"   Shop Domain: {shop.shopify_domain}")
    print(f"   Products Created: {products_created}")
    print(f"   Products Updated: {products_updated}")
    print(f"   Total Products: {ProductSnapshot.objects.filter(shop=shop).count()}")
    print(f"   Customers Created: {customers_created}")
    print(f"   Customers Updated: {customers_updated}")
    print(f"   Total Customers: {CustomerProfile.objects.filter(shop=shop).count()}")
    
except Exception as e:
    print(f"❌ Error creating test data: {e}", file=sys.stderr)
    import traceback
    traceback.print_exc()
    sys.exit(1)
PYTHON_EOF
    
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}✅ Test data created${NC}"
    else
        echo -e "${YELLOW}⚠️  Could not create test data (may need to run migrations first)${NC}"
    fi
fi

# Create logs directory
mkdir -p logs

echo ""
echo "============================================="
echo -e "${GREEN}✅ Development setup complete!${NC}"
echo "============================================="
echo ""
echo "📝 Quick Start Commands:"
echo ""
echo "1️⃣  Activate virtual environment:"
echo "   source venv/bin/activate"
echo ""
echo "2️⃣  Start Django development server:"
echo "   python manage.py runserver"
echo ""
echo "3️⃣  Access the application:"
echo "   - Backend API: http://localhost:8000"
echo "   - Django Admin: http://localhost:8000/admin"
echo "   - API Docs: http://localhost:8000/api/docs/"
echo ""
echo "🛠️  Other useful commands:"
echo ""
echo "   Create migrations:"
echo "   python manage.py makemigrations"
echo ""
echo "   Run migrations:"
echo "   python manage.py migrate"
echo ""
echo "   Create superuser:"
echo "   python manage.py createsuperuser"
echo ""
echo "   Django shell:"
echo "   python manage.py shell"
echo ""
echo "   Run tests:"
echo "   python manage.py test"
echo ""
echo "📌 Notes:"
echo "   - Using SQLite database (db.sqlite3) for development"
echo "   - Redis/Celery are optional for basic testing"
echo "   - Update .env file with real Shopify credentials when needed"
echo ""
echo -e "${YELLOW}⚠️  Don't forget to activate venv: source venv/bin/activate${NC}"
echo ""
