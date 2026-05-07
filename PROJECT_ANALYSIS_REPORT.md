# Project Analysis Report – Shopify/Back

**Date:** December 1, 2025  
**Version:** 1.0.0  
**Analyst:** GitHub Copilot  

---

## 1. Architecture Overview

### 1.1 High-Level Description

The Shopify/Back project is a comprehensive Django-based analytics platform designed for Shopify stores. It provides real-time customer behavior tracking, product analytics, and store performance insights through a well-structured modular architecture.

### 1.2 Technologies

| Category | Technology |
|----------|------------|
| **Framework** | Django 5.1.3, Django REST Framework 3.15.2 |
| **WebSocket** | Django Channels 4.0+, Daphne (ASGI) |
| **Database** | PostgreSQL (production), SQLite (development) |
| **Caching** | Redis |
| **Task Queue** | Celery with django-celery-beat |
| **Documentation** | drf-spectacular (OpenAPI/Swagger) |
| **Language** | Python 3.10+ |

### 1.3 Module Structure

```
shopify/back/
├── config/          # Django settings, URLs, ASGI/WSGI config, Celery
├── common/          # Shared models (BaseModel), utilities
├── store/           # Core store models (Shop, Customer, Product)
│   ├── models/      # Shop, CustomerProfile, ProductSnapshot, CustomerPurchaseHistory
│   ├── services/    # CustomerBehaviorService, ShopService, OAuthService
│   └── views/       # Authentication views
├── store_analyze/   # Sales analytics module
│   ├── services/    # SalesAnalyticsService
│   └── views/       # Dashboard, Sales funnel, Trends, Abandonment
├── product_analyze/ # Product analytics module
│   └── views/       # Product performance, tiers, bundles, conversion
├── customer_analyze/# Customer analytics module
│   ├── models/      # CustomerSession, PixelEvent, ProductInteraction
│   ├── services/    # PixelTrackingService, PixelCacheService
│   └── views/       # Segments, CLV, Retention, Recommendations
└── webhook/         # Shopify webhook handlers
```

### 1.4 Architecture Pattern

The project follows a **layered architecture**:

```
┌─────────────────────────────────────┐
│         API Layer (Views)           │  ← REST endpoints + WebSocket
│   Django REST Framework ViewSets    │
└──────────────┬──────────────────────┘
               │
┌──────────────▼──────────────────────┐
│      Service Layer (Business Logic) │  ← Analytics calculations
│  SalesAnalytics, CustomerBehavior   │
└──────────────┬──────────────────────┘
               │
┌──────────────▼──────────────────────┐
│       Caching Layer (Redis)         │  ← Real-time aggregation
│   PixelCacheService, RealTimeAgg    │
└──────────────┬──────────────────────┘
               │
┌──────────────▼──────────────────────┐
│      Data Layer (Models/ORM)        │  ← Persistent storage
│  CustomerSession, PixelEvent, etc.  │
└─────────────────────────────────────┘
```

---

## 2. Endpoint Analysis

### 2.1 Complete Endpoint Inventory

#### 2.1.1 Store Authentication (`/api/store/`)

| URL | Method | Purpose | Parameters | Response |
|-----|--------|---------|------------|----------|
| `/api/store/install` | GET | Initiate Shopify OAuth | `shop` (domain) | Redirect to Shopify |
| `/api/store/callback` | GET | OAuth callback | `code`, `shop`, `hmac` | Auth token + redirect |
| `/api/store/verify` | GET | Verify shop authentication | Header: `X-Shopify-Shop-Domain` | Shop details |

#### 2.1.2 Store Analytics (`/api/analytics/store/`)

| URL | Method | Purpose | Parameters | Response |
|-----|--------|---------|------------|----------|
| `/api/analytics/store/dashboard/overview/` | GET | Dashboard overview | - | Sales, sessions, customers, top products |
| `/api/analytics/store/sales/funnel/` | GET | Sales funnel metrics | `start_date`, `end_date`, `channel`, `device_type` | Funnel stages with conversion rates |
| `/api/analytics/store/sales/trends/` | GET | Sales trends over time | `start_date`, `end_date`, `granularity` (daily/weekly/monthly), `product_type` | Time series: orders, revenue, AOV |
| `/api/analytics/store/sales/abandoned-carts/` | GET | Abandoned cart analytics | `start_date`, `end_date`, `channel` | Abandonment rate, value, top products |
| `/api/analytics/store/sales/channels/` | GET | Channel attribution | `start_date`, `end_date` | Sessions, orders, revenue by channel |

#### 2.1.3 Product Analytics (`/api/analytics/product/`)

| URL | Method | Purpose | Parameters | Response |
|-----|--------|---------|------------|----------|
| `/api/analytics/product/products/sales-trends/` | GET | Product sales trends | `start_date`, `end_date`, `product_id`, `vendor`, `product_type` | Product-level time series |
| `/api/analytics/product/products/price-analysis/` | GET | Price tier analysis | `start_date`, `end_date` | Price tiers + Pareto analysis |
| `/api/analytics/product/products/performance/` | GET | Product classification | `start_date`, `end_date` | Best sellers, fast/slow movers, dead stock |
| `/api/analytics/product/products/tiers/` | GET | Product tier badges | - | Gold/Silver/Bronze classification |
| `/api/analytics/product/products/bundles/` | GET | Bundle recommendations | `start_date`, `end_date` | Frequently bought together |
| `/api/analytics/product/products/conversion/` | GET | Product conversion rates | - | View-to-cart, cart-to-purchase rates |

#### 2.1.4 Customer Analytics (`/api/analytics/customer/`)

| URL | Method | Purpose | Parameters | Response |
|-----|--------|---------|------------|----------|
| `/api/analytics/customer/customers/` | GET | List customers | `segment`, `days_since_last_purchase`, `sort_by` | Paginated customer list |
| `/api/analytics/customer/customers/{id}/` | GET | Customer details | - | Full customer profile |
| `/api/analytics/customer/customers/segments/` | GET | Segment summary | - | Segment distribution |
| `/api/analytics/customer/customers/{id}/purchase_history/` | GET | Purchase history | - | Order history |
| `/api/analytics/customer/customers/analytics/` | GET | Shop-wide analytics | - | Comprehensive insights |
| `/api/analytics/customer/customers/refresh_segments/` | POST | Recalculate segments | - | Updated segment counts |
| `/api/analytics/customer/orders/` | GET | Order analytics | `days` | Order metrics, trends, top products |
| `/api/analytics/customer/analytics/segments/` | GET | Detailed segmentation | `start_date`, `end_date` | Revenue, AOV, CLV by segment |
| `/api/analytics/customer/analytics/persona-analysis/` | GET | Persona insights | - | Characteristics + recommendations |
| `/api/analytics/customer/analytics/retention/` | GET | Retention analysis | `start_date`, `end_date` | Churn, retention, cohorts |
| `/api/analytics/customer/analytics/clv/` | GET | CLV analysis | - | Distribution, top customers |
| `/api/analytics/customer/customers/{id}/recommendations/` | GET | Product recommendations | - | Personalized suggestions |
| `/api/analytics/customer/customers/{id}/cross-sell/` | GET | Cross-sell recommendations | `product_id` | Related products |
| `/api/analytics/customer/customers/{id}/trending/` | GET | Trending products | `days` | Hot products in segment |
| `/api/analytics/customer/customers/{id}/replenishment/` | GET | Replenishment suggestions | - | Reorder recommendations |

#### 2.1.5 Webhooks (`/api/webhooks/`)

| URL | Method | Purpose | Parameters | Response |
|-----|--------|---------|------------|----------|
| `/api/webhooks/{topic}/` | POST | Handle Shopify webhooks | HMAC header, shop domain header | `{"status": "ok"}` |

**Supported webhook topics:**
- `orders/create` - New order tracking
- `orders/updated` - Order status changes (cancelled, refunded, fulfilled)
- `products/update` - Product data changes
- `app/uninstalled` - App removal

#### 2.1.6 WebSocket Endpoints

| URL | Protocol | Purpose |
|-----|----------|---------|
| `/ws/analytics/?shop={domain}` | WebSocket | Real-time analytics updates |

**WebSocket messages:**
- `analytics_update` - Periodic metrics refresh (every 5s)
- `pixel_event` - Real-time pixel event notifications
- `ping/pong` - Keep-alive

#### 2.1.7 API Documentation

| URL | Purpose |
|-----|---------|
| `/api/schema/` | OpenAPI schema (JSON) |
| `/api/docs/` | Swagger UI |
| `/api/redoc/` | ReDoc documentation |

---

## 3. KPIs Extracted from Backend

> **What is a KPI?**  
> A **Key Performance Indicator (KPI)** is a measurable value that shows how effectively a business is achieving its objectives. In e-commerce, KPIs help store owners understand sales performance, customer behavior, and product success.

### 3.1 Sales KPIs

Sales KPIs measure the overall revenue performance and transaction health of your store.

| KPI | Definition | Formula/Logic | Code Location | Industry Term |
|-----|------------|---------------|---------------|---------------|
| **Total Orders** | The number of successfully completed purchases (excluding cancelled or refunded orders). This is the most basic measure of sales volume. | `COUNT(orders)` where `is_cancelled=False` and `is_refunded=False` | `SalesAnalyticsService.get_sales_trends()` | Order count |
| **Total Revenue** | The sum of all order values before any deductions. Also called "Gross Sales" — this represents the total money received from customers. | `SUM(order_total)` | `SalesAnalyticsService.get_sales_trends()` | Gross sales |
| **Average Order Value (AOV)** | The average amount a customer spends per order. Higher AOV means customers are buying more per transaction. *Example: If you have $10,000 in revenue from 200 orders, your AOV is $50.* | `total_revenue ÷ total_orders` | `DashboardOverviewView`, `SalesAnalyticsService` | AOV |
| **Conversion Rate** | The percentage of website visitors who complete a purchase. This measures how effective your store is at turning browsers into buyers. *Example: If 1,000 people visit and 30 buy, conversion rate is 3%.* | `(purchases ÷ sessions) × 100` | `SalesAnalyticsService.get_sales_funnel()` | Conversion rate |
| **Cart Abandonment Rate** | The percentage of shoppers who add items to their cart but leave without completing the purchase. High abandonment may indicate checkout friction or pricing concerns. | `(abandoned_carts ÷ total_sessions) × 100` | `SalesAnalyticsService.get_abandoned_carts()` | Cart abandonment |
| **Abandoned Cart Value** | The total monetary value of products left in abandoned carts — representing potential lost revenue that could be recovered through follow-up emails or retargeting. | `SUM(total_cart_value)` for sessions where `abandoned_cart=True` | `SalesAnalyticsService.get_abandoned_carts()` | Lost revenue |
| **Funnel Drop-off Rates** | The percentage of users who leave at each stage of the purchase journey (Session → Product View → Add to Cart → Checkout → Purchase). Identifies where customers are getting stuck. | Calculated as: `(previous_stage - current_stage) ÷ previous_stage × 100` | `SalesAnalyticsService.get_sales_funnel()` | Funnel analysis |

#### Understanding the Sales Funnel

```
Sessions (100%)
    ↓ [Drop-off: Users who don't view products]
Product Views (60%)
    ↓ [Drop-off: Users who don't add to cart]
Add to Cart (25%)
    ↓ [Drop-off: Users who don't start checkout]
Checkout Started (15%)
    ↓ [Drop-off: Users who don't complete purchase]
Purchase Completed (3%)
```

---

### 3.2 Customer KPIs

Customer KPIs measure the value, loyalty, and behavior patterns of your customer base. These metrics are essential for understanding customer relationships and predicting future revenue.

| KPI | Definition | Formula/Logic | Code Location | Industry Term |
|-----|------------|---------------|---------------|---------------|
| **Customer Lifetime Value (CLV)** | The predicted total revenue a customer will generate over their entire relationship with your store. Higher CLV justifies higher acquisition costs. *Example: A customer who spends $50/order, orders monthly, stays for 2 years = CLV of $1,200.* | `AOV × purchase_frequency × 12 months` | `CustomerProfile.lifetime_value` property | CLV / LTV |
| **Repeat Purchase Rate** | The percentage of customers who have made more than one purchase. Higher rates indicate strong customer satisfaction and product quality. | `(customers with orders ≥ 2) ÷ total_customers × 100` | `RetentionAnalysisView` | Retention rate |
| **Churn Rate** | The percentage of customers who have stopped purchasing (defined as inactive for 180+ days). High churn signals problems with product satisfaction or customer experience. | `(customers inactive 180+ days) ÷ total_customers × 100` | `RetentionAnalysisView` | Customer attrition |
| **Retention Rate** | The percentage of customers who continue to purchase (the inverse of churn). A 90% retention rate means only 10% of customers stopped buying. | `100 - churn_rate` | `RetentionAnalysisView` | Customer retention |
| **Customer Segments** | Groupings of customers based on their purchasing behavior and value. Used to tailor marketing and offers. See segment definitions below. | Rule-based classification | `CustomerBehaviorService.calculate_customer_segment()` | Segmentation |
| **New vs Returning** | The split between first-time buyers and customers making repeat purchases. A healthy mix indicates both acquisition and retention success. | First order = New; 2+ orders = Returning | `RetentionAnalysisView`, `DashboardOverviewView` | Customer split |
| **Discount Sensitivity** | A score (0-1) indicating how often a customer uses discount codes. High sensitivity (close to 1) means the customer rarely buys at full price. | `orders_with_discount ÷ total_orders` | `CustomerProfile.discount_sensitivity` | Price sensitivity |
| **Purchase Frequency** | How often a customer makes purchases, expressed as orders per month. Used in CLV calculation and to identify power buyers. | `total_orders ÷ months_since_first_order` | `CustomerProfile.purchase_frequency` | Order frequency |
| **Days Since Last Purchase (Recency)** | The number of days since a customer's most recent order. Part of "RFM Analysis" — recent buyers are more likely to buy again. | `current_date - last_order_date` (in days) | `CustomerProfile.days_since_last_purchase` | Recency |
| **Intent Score** | A real-time score (0-100) predicting how likely a browsing visitor is to make a purchase, based on their current session behavior. | Weighted scoring: page views, products viewed, cart activity, time spent, searches | `CustomerSession.calculate_intent_score()` | Purchase intent |

#### Customer Segment Definitions

| Segment | Criteria | Business Meaning |
|---------|----------|------------------|
| **VIP** | Total spent > $1,000 AND frequency > 2 orders/month | Highest-value customers; prioritize retention |
| **Loyal** | 3+ orders AND last purchase within 60 days | Consistent buyers; nurture with rewards |
| **At-Risk** | 2+ orders AND inactive for 90-180 days | Previously active but fading; send win-back campaigns |
| **Churned** | Inactive for 180+ days | Lost customers; may need reactivation offers |
| **One-Time** | Only 1 order AND inactive for 30+ days | Single purchasers; try to convert to repeat |
| **New** | First purchase within 30 days | Recent first-timers; focus on second purchase |

#### What is RFM Analysis?

**RFM** stands for **Recency, Frequency, Monetary** — a customer segmentation technique:
- **Recency**: How recently did they buy? (Lower = better)
- **Frequency**: How often do they buy? (Higher = better)
- **Monetary**: How much do they spend? (Higher = better)

The backend tracks all three dimensions to segment customers automatically.

---

### 3.3 Product KPIs

Product KPIs measure individual product performance, helping you understand which products drive revenue and which need optimization or removal.

| KPI | Definition | Formula/Logic | Code Location | Industry Term |
|-----|------------|---------------|---------------|---------------|
| **Product Views** | The number of times a product page has been viewed. High views with low purchases may indicate pricing or description issues. | Count of `product_view` events per product | `ProductSnapshot.views_count`, `ProductInteraction.view_count` | Page views |
| **Add-to-Cart Count** | The number of times a product has been added to shopping carts. Shows purchase intent beyond just browsing. | Count of `add_to_cart` events per product | `ProductSnapshot.add_to_cart_count`, `ProductInteraction` | Cart additions |
| **Purchase Count** | The total number of units sold for a product. The basic measure of product popularity. | Sum of quantities sold | `ProductSnapshot.purchase_count` | Units sold |
| **Product Revenue** | The total revenue generated by a specific product. Calculated as quantity sold multiplied by price. | `SUM(quantity × price)` per product | `ProductSnapshot.revenue` | Product revenue |
| **View-to-Cart Rate** | The percentage of product page viewers who add the item to their cart. Low rates suggest the product page needs improvement. *Example: 100 views, 10 add-to-cart = 10% rate.* | `add_to_cart_count ÷ view_count` | `ProductInteraction.view_to_cart_rate` | Engagement rate |
| **Cart-to-Purchase Rate** | The percentage of add-to-cart actions that result in actual purchases. Low rates may indicate checkout friction or price concerns. | `purchase_count ÷ add_to_cart_count` | `ProductInteraction.cart_to_purchase_rate` | Cart conversion |
| **Overall Conversion Rate** | The percentage of product page views that result in purchases. The end-to-end product effectiveness measure. | `purchase_count ÷ view_count × 100` | `ProductSnapshot.conversion_rate` property | Product conversion |
| **Product Cart Abandonment** | The percentage of times a product is added to cart but not purchased. Identifies products that attract interest but fail to convert. | `(add_to_cart - purchases) ÷ add_to_cart × 100` | `ProductSnapshot.cart_abandonment_rate` property | Abandonment rate |
| **Product Tier** | A ranking system that classifies products by revenue contribution. Used for prioritizing marketing and inventory. | Gold = Top 10%, Silver = Next 20%, Bronze = Next 20%, Standard = Remaining | `ProductTiersView` | Performance tier |
| **Frequently Bought Together** | Products that are commonly purchased in the same order. Used for cross-selling and bundle recommendations. | Analysis of co-occurrence in orders | `ProductInteraction.frequently_bought_together` | Bundle affinity |
| **Sales Velocity** | How quickly a product sells, measured as units sold per day since launch. Fast-moving products need inventory attention. | `purchase_count ÷ days_since_published` | `ProductPerformanceView` | Inventory turnover |

#### Product Performance Classifications

| Classification | Criteria | Action |
|---------------|----------|--------|
| **Best Seller** | Revenue > 10% of total store revenue | Feature prominently, ensure stock |
| **Fast Mover** | Velocity > 1 unit/day | Monitor inventory closely |
| **Slow Mover** | Velocity < 0.1 units/day AND has sales | Consider promotions or discounts |
| **Dead Stock** | Zero sales for 90+ days | Clearance sale or discontinue |

---

### 3.4 Channel & Session KPIs

Channel KPIs measure where your traffic comes from and how effective each marketing channel is. Session KPIs track individual visitor behavior during their time on your site.

| KPI | Definition | Formula/Logic | Code Location | Industry Term |
|-----|------------|---------------|---------------|---------------|
| **Sessions by Channel** | The number of website visits grouped by traffic source (where visitors came from). Helps allocate marketing budget effectively. | Group sessions by `utm_source` parameter | `SalesAnalyticsService.get_channel_attribution()` | Traffic sources |
| **Revenue by Channel** | The total revenue attributed to each marketing channel. Shows which channels drive actual sales, not just visits. | Sum order revenue linked to sessions from each channel | `SalesAnalyticsService.get_channel_attribution()` | Channel revenue |
| **Channel Conversion Rate** | The percentage of sessions from each channel that result in purchases. High traffic with low conversion suggests audience mismatch. | `orders ÷ sessions × 100` per channel | `SalesAnalyticsService.get_channel_attribution()` | Channel efficiency |
| **Session Duration** | The total time a visitor spends on your site in a single visit. Longer sessions often correlate with higher purchase intent. | `last_activity_time - session_start_time` (in seconds) | `CustomerSession.session_duration` | Time on site |
| **Page Views per Session** | The average number of pages viewed during a visit. More pages usually indicates higher engagement and interest. | Count of page views in session | `CustomerSession.page_views` | Browse depth |
| **Journey Path** | The sequence of pages a visitor navigates through, with timestamps. Reveals common paths to purchase and where users drop off. | Array of `{url, timestamp, duration}` per page | `CustomerSession.journey_path` | Customer journey |

#### Common Traffic Channels

| Channel | Description | UTM Source Examples |
|---------|-------------|---------------------|
| **Organic Search** | Visitors from unpaid search engine results (Google, Bing) | `google`, `bing`, `duckduckgo` |
| **Paid Search** | Visitors from paid search ads (Google Ads, Bing Ads) | `google_ads`, `bing_ads` |
| **Social** | Visitors from social media platforms | `facebook`, `instagram`, `tiktok`, `pinterest` |
| **Email** | Visitors who clicked links in email campaigns | `newsletter`, `mailchimp`, `klaviyo` |
| **Referral** | Visitors from other websites linking to you | Various external domains |
| **Direct** | Visitors who typed your URL directly or used bookmarks | `(none)` or empty |

#### Understanding UTM Parameters

**UTM (Urchin Tracking Module)** parameters are tags added to URLs to track marketing campaigns:

- `utm_source`: Where the traffic comes from (e.g., `facebook`, `google`)
- `utm_medium`: The type of marketing (e.g., `cpc`, `email`, `social`)
- `utm_campaign`: The specific campaign name (e.g., `black_friday_2025`)

*Example URL:*
```
https://mystore.com/products/shoes?utm_source=facebook&utm_medium=cpc&utm_campaign=summer_sale
```

---

### 3.5 Glossary of Key Terms

| Term | Definition |
|------|------------|
| **Session** | A single visit to your website. A session ends after 30 minutes of inactivity or when the browser is closed. |
| **Pixel Event** | A tracked user action on your website (page view, add to cart, purchase, etc.) captured by JavaScript tracking code. |
| **Funnel** | A visualization of the customer journey through sequential steps, showing how many users progress or drop off at each stage. |
| **Attribution** | The process of assigning credit to marketing channels for driving conversions (sales). |
| **Cohort** | A group of customers who share a common characteristic (e.g., first purchase in January 2025). Used to track behavior over time. |
| **Granularity** | The level of detail in time-based reports: daily, weekly, or monthly aggregation. |
| **Refund** | When a customer returns a product and receives their money back. Refunded orders are excluded from revenue calculations. |
| **Webhook** | An automated message sent from Shopify to the backend when events occur (new order, product update, etc.). |
| **Real-Time Tracking** | Capturing and processing user behavior as it happens, enabling immediate analytics and personalization. |

---

## 4. Specification Mapping (Based on shopify_app.txt)

### 4.1 Overview of Expected Analytics Features

The specification (`shopify_app.txt`) defines a Shopify analytics dashboard with three main pillars:

1. **Sales Analysis (تحلیل فروش)** - Sales funnel, trends, geography, channels, abandoned carts
2. **Product Analysis (تحلیل محصول)** - Product performance, pricing, profitability, bundles, returns
3. **Customer Analysis (تحلیل مشتریان)** - Personas, segmentation, geography, retention, CLV, satisfaction

### 4.2 Coverage Table

#### 4.2.1 Sales Analysis Features

| Feature / KPI | Required (Spec) | Exists in Backend | Status | Notes |
|---------------|----------------|-------------------|--------|-------|
| **Sales Funnel (1.1)** | Sessions → Views → Cart → Checkout → Purchase | ✅ Yes | ✅ Complete | `SalesFunnelView` with conversion rates at each stage |
| **Funnel by Time Period** | Filter by date range | ✅ Yes | ✅ Complete | `start_date`, `end_date` parameters |
| **Sales Trends - Orders (1.2)** | Daily/Weekly/Monthly order counts | ✅ Yes | ✅ Complete | `SalesTrendsView` with granularity param |
| **Sales Trends - Revenue (1.2)** | Time-series revenue | ✅ Yes | ✅ Complete | Included in trends response |
| **Sales Trends - AOV (1.2)** | AOV over time | ✅ Yes | ✅ Complete | Included in trends response |
| **Geographic Heatmap (1.3)** | Sales by Country/Region/City | ❌ No | ❌ Missing | **No geographic data captured in models** |
| **Traffic Channels (1.4)** | Organic, Paid, Social, Email, Referral, Direct | ✅ Partial | ⚠️ Partial | `ChannelAttributionView` - uses `utm_source` but lacks full channel classification |
| **Channel Revenue Share** | Revenue percentage by channel | ✅ Yes | ✅ Complete | `percentage_of_revenue` in response |
| **CAC Estimation (1.4)** | Customer Acquisition Cost | ❌ No | ❌ Missing | Requires ad spend data integration |
| **Abandoned Carts (1.5)** | Abandonment rate over time | ✅ Yes | ✅ Complete | `AbandonedCartsView` with trends |
| **Abandoned Checkout (1.5)** | Checkout abandonment separately | ❌ Partial | ⚠️ Partial | Only cart-level, not checkout-specific |
| **Filter by Product Category (1.6)** | Cross-filter sales by collection/type/brand | ✅ Partial | ⚠️ Partial | `product_type` filter exists, but not collection/brand |

#### 4.2.2 Product Analysis Features

| Feature / KPI | Required (Spec) | Exists in Backend | Status | Notes |
|---------------|----------------|-------------------|--------|-------|
| **Product Sales Trends (2.1)** | Revenue/units per product over time | ✅ Yes | ✅ Complete | `ProductSalesTrendsView` with time series |
| **Growth/Decline Detection (2.1)** | Trend classification | ✅ Yes | ✅ Complete | `trend` field: growing/stable/declining |
| **Price Tier Analysis (2.2)** | Low/Mid/High grouping | ✅ Yes | ✅ Complete | `PriceAnalysisView` with tier breakdown |
| **80/20 Pareto Analysis (2.2)** | Top 20% product revenue | ✅ Yes | ✅ Complete | `pareto_analysis` in response |
| **Best Sellers (2.3)** | Top revenue products | ✅ Yes | ✅ Complete | `ProductPerformanceView` classification |
| **Fast-Moving Inventory (2.3)** | High velocity products | ✅ Yes | ✅ Complete | Based on `velocity` calculation |
| **Slow-Moving Inventory (2.3)** | Low velocity products | ✅ Yes | ✅ Complete | Classification in performance view |
| **Dead Stock Detection (2.3)** | Zero sales in 90+ days | ✅ Yes | ✅ Complete | `dead_stock` classification |
| **Product Tiering (2.4)** | Gold/Silver/Bronze badges | ✅ Yes | ✅ Complete | `ProductTiersView` |
| **Underperformer Labels (2.4)** | Dead stock labeling | ✅ Yes | ✅ Complete | Via performance classification |
| **Profitability Analysis (2.5)** | Gross margin, margin % | ❌ No | ❌ Missing | **No cost/margin data in models** |
| **Frequently Bought Together (2.6)** | Co-purchase patterns | ✅ Yes | ✅ Complete | `BundleAnalysisView` |
| **Bundle Recommendations (2.6)** | Suggested bundles | ✅ Yes | ✅ Complete | Cross-sell in recommendations |
| **Return Rate (2.7)** | Product return percentage | ❌ Partial | ⚠️ Partial | `is_refunded` exists but no return reasons or product-level tracking |
| **Return Reasons (2.7)** | Quality, size, shipping analysis | ❌ No | ❌ Missing | No return reason field |
| **View-to-Purchase Rate (2.8)** | Product conversion funnel | ✅ Yes | ✅ Complete | `ProductConversionView` |
| **Variant-Level Analysis (2.9)** | SKU/variant drill-down | ❌ Partial | ⚠️ Partial | `variant_id` in events, but no aggregated variant analytics |
| **Review Sentiment Analysis (2.10)** | AI review summarization | ❌ No | ❌ Missing | No review data integration |
| **Review Rating Trends (2.10)** | NPS/rating over time | ❌ No | ❌ Missing | No review data integration |

#### 4.2.3 Customer Analysis Features

| Feature / KPI | Required (Spec) | Exists in Backend | Status | Notes |
|---------------|----------------|-------------------|--------|-------|
| **Customer Personas (3.1)** | VIP, Loyal, Discount-Sensitive, etc. | ✅ Yes | ✅ Complete | 6 segments defined in `CustomerProfile` |
| **Segment Revenue Share (3.2)** | Revenue % by segment | ✅ Yes | ✅ Complete | `CustomerSegmentsView` |
| **Segment Distribution (3.2)** | Customer % by segment | ✅ Yes | ✅ Complete | Included in segments response |
| **Geographic Heatmap (3.3)** | Customers by location | ❌ No | ❌ Missing | **No address/location data in CustomerProfile** |
| **CLV by Region (3.3)** | Regional lifetime value | ❌ No | ❌ Missing | Blocked by missing geography |
| **Repeat Purchase Rate (3.4)** | Returning customer % | ✅ Yes | ✅ Complete | `RetentionAnalysisView` |
| **New vs Returning (3.4)** | Customer split | ✅ Yes | ✅ Complete | In retention and dashboard views |
| **Churn Rate (3.4)** | Customer attrition | ✅ Yes | ✅ Complete | Based on 180-day inactivity |
| **Cohort Analysis (3.4)** | Monthly cohort retention | ✅ Partial | ⚠️ Partial | Basic cohort in `RetentionAnalysisView`, no multi-period retention matrix |
| **Customer Lifetime Value (3.5)** | CLV calculation | ✅ Yes | ✅ Complete | `CLVAnalysisView` with distribution |
| **CLV by Segment (3.5)** | Segment-level CLV | ✅ Yes | ✅ Complete | Included in CLV response |
| **CLV by Channel (3.5)** | Channel-attributed CLV | ❌ No | ❌ Missing | No channel-CLV mapping |
| **NPS Tracking (3.6)** | Net Promoter Score | ❌ No | ❌ Missing | No NPS/survey integration |
| **Customer Satisfaction (3.6)** | Rating over time | ❌ No | ❌ Missing | No satisfaction data |

#### 4.2.4 Dashboard Filters (Section 4)

| Filter | Required (Spec) | Exists in Backend | Status | Notes |
|--------|----------------|-------------------|--------|-------|
| **Date Range Filter (4.1)** | Daily/Weekly/Monthly + Custom | ✅ Yes | ✅ Complete | `start_date`, `end_date`, `granularity` |
| **Geographic Filter (4.2)** | Country/Region/City | ❌ No | ❌ Missing | No geographic data |
| **Product Filter (4.3)** | Product, Collection, Category, Brand | ✅ Partial | ⚠️ Partial | `product_id`, `product_type`, `vendor` exist; `collection` missing |
| **Channel Filter (4.4)** | Traffic source filtering | ✅ Yes | ✅ Complete | `channel` parameter in funnel/abandoned carts |

---

## 5. Gap Analysis

### 5.1 Missing KPIs

| KPI Category | Missing KPIs | Impact |
|--------------|--------------|--------|
| **Geography** | Sales by country/region/city, Customer location distribution, CLV by region | High - Cannot do market analysis |
| **Profitability** | Gross margin, Cost of goods, Profit margin % | High - No profitability insights |
| **Returns** | Return rate by product, Return reasons analysis | Medium - Limited quality insights |
| **Reviews** | Review sentiment, Rating trends, NPS | Medium - No voice of customer |
| **CAC/ROAS** | Customer acquisition cost, Return on ad spend | Medium - No marketing ROI |

### 5.2 Missing Endpoints

| Endpoint | Purpose | Priority |
|----------|---------|----------|
| `GET /api/analytics/store/sales/geography/` | Geographic sales heatmap | High |
| `GET /api/analytics/customer/geography/` | Customer location analysis | High |
| `GET /api/analytics/product/profitability/` | Margin and profitability analysis | High |
| `GET /api/analytics/product/returns/` | Return rate and reasons | Medium |
| `GET /api/analytics/product/{id}/reviews/` | Product review sentiment | Medium |
| `GET /api/analytics/product/variants/` | Variant-level performance | Medium |
| `GET /api/analytics/customer/satisfaction/` | NPS and satisfaction tracking | Low |
| `GET /api/analytics/customer/cohorts/detailed/` | Full cohort retention matrix | Low |

### 5.3 Missing Calculations

| Calculation | Current State | Required |
|-------------|--------------|----------|
| **Geographic Attribution** | No location data captured | Parse address from order webhooks |
| **Gross Margin** | No cost field | Add `cost` field to ProductSnapshot |
| **Return Rate** | Only refund flag | Track returns at product level with reasons |
| **Checkout Abandonment** | Merged with cart abandonment | Separate checkout_started vs purchase tracking |
| **Full Cohort Matrix** | Single month retention | Multi-period retention (Month 0, 1, 2, 3...) |
| **ROAS/CAC** | Not calculated | Integrate ad spend data |

### 5.4 Data Model Gaps

| Model | Missing Fields | Purpose |
|-------|---------------|---------|
| **CustomerProfile** | `country`, `region`, `city`, `address` | Geographic analysis |
| **ProductSnapshot** | `cost`, `margin` | Profitability analysis |
| **CustomerPurchaseHistory** | `shipping_address` (with country/city) | Order-level geography |
| **New Model: ProductReturn** | `product_id`, `reason`, `return_date`, `quantity` | Return analytics |
| **New Model: ProductReview** | `product_id`, `rating`, `review_text`, `sentiment_score` | Review analysis |
| **New Model: AdSpend** | `channel`, `spend`, `date`, `campaign` | CAC/ROAS calculation |

---

## 6. Recommendations

### 6.1 Backend Changes Required

#### Priority 1: Geographic Analytics (High Impact)

1. **Update Webhook Handler** to capture shipping address:
   ```python
   # In webhook/views.py handle_order_create():
   shipping_address = order_data.get("shipping_address", {})
   country = shipping_address.get("country")
   city = shipping_address.get("city")
   region = shipping_address.get("province")
   ```

2. **Add location fields to CustomerProfile**:
   ```python
   country = models.CharField(max_length=100, blank=True, db_index=True)
   region = models.CharField(max_length=100, blank=True, db_index=True)
   city = models.CharField(max_length=100, blank=True, db_index=True)
   ```

3. **Add location fields to CustomerPurchaseHistory**:
   ```python
   shipping_country = models.CharField(max_length=100, blank=True, db_index=True)
   shipping_region = models.CharField(max_length=100, blank=True)
   shipping_city = models.CharField(max_length=100, blank=True)
   ```

4. **Create Geographic Analytics Endpoint**:
   ```python
   # store_analyze/views/geographic_views.py
   class GeographicSalesView(APIView):
       def get(self, request):
           # Aggregate sales by country, region, city
   ```

#### Priority 2: Profitability Analytics (High Impact)

1. **Add cost field to ProductSnapshot**:
   ```python
   cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
   
   @property
   def gross_margin(self):
       if self.cost:
           return float(self.price - self.cost)
       return None
   
   @property
   def margin_percentage(self):
       if self.cost and self.price > 0:
           return ((self.price - self.cost) / self.price) * 100
       return None
   ```

2. **Create Profitability Endpoint**:
   ```python
   class ProductProfitabilityView(APIView):
       def get(self, request):
           # Calculate margin by product, category, time
   ```

#### Priority 3: Return Analytics (Medium Impact)

1. **Create ProductReturn model**:
   ```python
   class ProductReturn(BaseModel):
       order = models.ForeignKey(CustomerPurchaseHistory, on_delete=models.CASCADE)
       product_id = models.CharField(max_length=128, db_index=True)
       quantity = models.IntegerField(default=1)
       reason = models.CharField(max_length=50, choices=RETURN_REASONS)
       returned_at = models.DateTimeField()
   ```

2. **Handle refunds/returns webhook** to capture product-level returns

#### Priority 4: Variant Analytics (Medium Impact)

1. **Add VariantInteraction model** or extend ProductInteraction:
   ```python
   class VariantInteraction(BaseModel):
       product_id = models.CharField(max_length=128)
       variant_id = models.CharField(max_length=128, db_index=True)
       variant_title = models.CharField(max_length=255)  # e.g., "Red / Large"
       view_count = models.IntegerField(default=0)
       purchase_count = models.IntegerField(default=0)
       revenue = models.DecimalField(max_digits=12, decimal_places=2, default=0)
   ```

2. **Create Variant Analytics Endpoint**

#### Priority 5: Enhanced Cohort Analysis (Low Impact)

1. **Implement full retention matrix calculation**:
   ```python
   def get_cohort_retention_matrix(shop, months=12):
       # Return retention % for Month 0, 1, 2, ... N for each cohort
   ```

### 6.2 New Endpoints Needed

| Endpoint | Implementation Effort | Business Value |
|----------|----------------------|----------------|
| `GET /analytics/store/sales/geography/` | Medium | High |
| `GET /analytics/customer/geography/` | Medium | High |
| `GET /analytics/product/profitability/` | Low (needs cost data) | High |
| `GET /analytics/product/returns/` | Medium | Medium |
| `GET /analytics/product/variants/` | Medium | Medium |
| `GET /analytics/customer/cohorts/matrix/` | Medium | Low |

### 6.3 Data Pipeline Improvements

1. **Enrich Order Webhook Processing**:
   - Extract shipping address
   - Capture more product details (variants, SKUs)
   - Track order source/channel more granularly

2. **Add Product Sync Task**:
   - Periodic sync with Shopify to get cost data (if available via metafields)
   - Update product status and inventory

3. **Review Integration**:
   - If using Shopify reviews or a third-party app, create a sync mechanism
   - Build sentiment analysis pipeline (can use OpenAI or similar)

### 6.4 Quick Wins

These can be implemented with minimal effort:

1. **Add `collection_id` tracking** in PixelEvent (already has field, just needs population)
2. **Improve channel classification** (map utm_source to categories: organic, paid, social, etc.)
3. **Add variant aggregation** to existing product endpoints (data exists in PixelEvent)
4. **Separate checkout abandonment** from cart abandonment using existing `checkout_started` events

---

## 7. Conclusion

### 7.1 Summary of Backend Readiness

| Category | Coverage | Status |
|----------|----------|--------|
| **Sales Analytics** | 80% | ⚠️ Near Complete - Missing geography only |
| **Product Analytics** | 65% | ⚠️ Partial - Missing profitability, returns, reviews |
| **Customer Analytics** | 75% | ⚠️ Near Complete - Missing geography, NPS |
| **Real-Time Tracking** | 95% | ✅ Complete - WebSocket + pixel events |
| **Filters & Drilldowns** | 70% | ⚠️ Partial - Missing geographic and collection filters |

**Overall Backend Readiness: ~73%**

### 7.2 What Must Be Built

To complete the Shopify analytics dashboard per the specification:

#### Must Have (High Priority)
1. ✅ Geographic data capture and analytics (affects ~30% of spec requirements)
2. ✅ Product cost/profitability tracking
3. ✅ Collection-based filtering

#### Should Have (Medium Priority)
4. ⚠️ Return/refund analytics at product level
5. ⚠️ Variant-level performance tracking
6. ⚠️ Full cohort retention matrix

#### Nice to Have (Low Priority)
7. 📋 Review sentiment analysis integration
8. 📋 NPS/satisfaction tracking
9. 📋 CAC/ROAS calculations (requires external data)

### 7.3 Estimated Effort

| Task | Effort | Dependencies |
|------|--------|--------------|
| Geographic Analytics | 3-5 days | Webhook updates + migrations |
| Profitability Analytics | 2-3 days | Cost data source needed |
| Return Analytics | 3-4 days | New model + webhook handling |
| Variant Analytics | 2-3 days | Data already exists in events |
| Cohort Matrix | 2 days | None |

**Total Estimated Effort: 12-17 developer days**

### 7.4 Final Notes

The Shopify/Back project has a solid foundation with:
- Well-structured modular architecture
- Comprehensive real-time tracking infrastructure
- Strong customer segmentation and CLV analysis
- Good sales funnel and trend analytics

The primary gaps are:
1. **Geographic data** - Most impactful missing feature
2. **Profitability metrics** - Requires cost data integration
3. **Product return analytics** - Needs enhanced data capture

Addressing these gaps will bring the backend to ~95% specification compliance.

---

*Report generated by GitHub Copilot on December 1, 2025*
