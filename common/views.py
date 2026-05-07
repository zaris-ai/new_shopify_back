"""
Legal pages views for Privacy Policy and Terms of Service.

These endpoints are required by Shopify App Store for all published apps.
"""

from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from django.http import HttpResponse
from drf_spectacular.utils import extend_schema


class PrivacyPolicyView(APIView):
    """
    Privacy Policy page.
    
    Required by Shopify for app store listing.
    """
    permission_classes = [AllowAny]
    
    @extend_schema(
        tags=["Legal"],
        summary="Privacy Policy",
        description="Get the app's privacy policy.",
        responses={200: str},
    )
    def get(self, request):
        """Return privacy policy content."""
        
        privacy_policy = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Privacy Policy - Shopify Smart Analyzer</title>
    <style>
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            line-height: 1.6;
            max-width: 800px;
            margin: 0 auto;
            padding: 40px 20px;
            color: #333;
        }
        h1 { color: #1a1a1a; border-bottom: 2px solid #008060; padding-bottom: 10px; }
        h2 { color: #2c2c2c; margin-top: 30px; }
        .last-updated { color: #666; font-style: italic; }
    </style>
</head>
<body>
    <h1>Privacy Policy</h1>
    <p class="last-updated">Last updated: December 2024</p>
    
    <h2>1. Introduction</h2>
    <p>Welcome to Shopify Smart Analyzer ("we," "our," or "us"). This Privacy Policy explains how we collect, use, disclose, and safeguard your information when you use our Shopify application.</p>
    
    <h2>2. Information We Collect</h2>
    <p>We collect information that you provide directly to us and information automatically collected when you use our app:</p>
    <ul>
        <li><strong>Shop Information:</strong> Shop name, domain, email, currency, and timezone</li>
        <li><strong>Product Data:</strong> Product titles, descriptions, prices, inventory levels, and variants</li>
        <li><strong>Order Data:</strong> Order details, customer information, and transaction history</li>
        <li><strong>Customer Data:</strong> Customer names, emails, purchase history, and behavior patterns</li>
        <li><strong>Usage Data:</strong> How you interact with our app, features used, and preferences</li>
    </ul>
    
    <h2>3. How We Use Your Information</h2>
    <p>We use the collected information to:</p>
    <ul>
        <li>Provide, maintain, and improve our services</li>
        <li>Generate analytics and insights for your store</li>
        <li>Create personalized product recommendations</li>
        <li>Send notifications about your account and app updates</li>
        <li>Respond to your comments, questions, and requests</li>
        <li>Monitor and analyze usage patterns and trends</li>
    </ul>
    
    <h2>4. Data Sharing and Disclosure</h2>
    <p>We do not sell your personal information. We may share information in the following situations:</p>
    <ul>
        <li><strong>Service Providers:</strong> With third-party vendors who perform services on our behalf</li>
        <li><strong>Legal Requirements:</strong> When required by law or to protect our rights</li>
        <li><strong>Business Transfers:</strong> In connection with a merger, acquisition, or sale of assets</li>
    </ul>
    
    <h2>5. Data Security</h2>
    <p>We implement appropriate technical and organizational measures to protect your data, including:</p>
    <ul>
        <li>Encryption of sensitive data at rest and in transit</li>
        <li>Regular security assessments and updates</li>
        <li>Access controls and authentication mechanisms</li>
        <li>Secure API communications with Shopify</li>
    </ul>
    
    <h2>6. Data Retention</h2>
    <p>We retain your information for as long as your account is active or as needed to provide services. When you uninstall our app, we delete your data within 30 days, except where required by law.</p>
    
    <h2>7. Your Rights (GDPR)</h2>
    <p>If you are in the European Economic Area, you have the right to:</p>
    <ul>
        <li>Access your personal data</li>
        <li>Correct inaccurate data</li>
        <li>Request deletion of your data</li>
        <li>Object to processing of your data</li>
        <li>Data portability</li>
    </ul>
    <p>To exercise these rights, contact us at support@avidflow.ir</p>
    
    <h2>8. CCPA Rights</h2>
    <p>California residents have additional rights under the CCPA, including the right to know what personal information is collected and the right to request deletion.</p>
    
    <h2>9. Changes to This Policy</h2>
    <p>We may update this Privacy Policy from time to time. We will notify you of any changes by posting the new policy on this page and updating the "Last updated" date.</p>
    
    <h2>10. Contact Us</h2>
    <p>If you have questions about this Privacy Policy, please contact us at:</p>
    <ul>
        <li>Email: support@avidflow.ir</li>
        <li>Website: https://arkaanalyzer.com</li>
    </ul>
</body>
</html>
"""
        return HttpResponse(privacy_policy, content_type="text/html")


class TermsOfServiceView(APIView):
    """
    Terms of Service page.
    
    Required by Shopify for app store listing.
    """
    permission_classes = [AllowAny]
    
    @extend_schema(
        tags=["Legal"],
        summary="Terms of Service",
        description="Get the app's terms of service.",
        responses={200: str},
    )
    def get(self, request):
        """Return terms of service content."""
        
        terms = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Terms of Service - Shopify Smart Analyzer</title>
    <style>
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            line-height: 1.6;
            max-width: 800px;
            margin: 0 auto;
            padding: 40px 20px;
            color: #333;
        }
        h1 { color: #1a1a1a; border-bottom: 2px solid #008060; padding-bottom: 10px; }
        h2 { color: #2c2c2c; margin-top: 30px; }
        .last-updated { color: #666; font-style: italic; }
    </style>
</head>
<body>
    <h1>Terms of Service</h1>
    <p class="last-updated">Last updated: December 2024</p>
    
    <h2>1. Acceptance of Terms</h2>
    <p>By installing and using Shopify Smart Analyzer ("the App"), you agree to be bound by these Terms of Service. If you do not agree to these terms, please do not use the App.</p>
    
    <h2>2. Description of Service</h2>
    <p>Shopify Smart Analyzer provides analytics, insights, and recommendations for Shopify store owners, including:</p>
    <ul>
        <li>Store performance analytics and reporting</li>
        <li>Product analysis and recommendations</li>
        <li>Customer segmentation and behavior analysis</li>
        <li>AI-powered insights and suggestions</li>
    </ul>
    
    <h2>3. Account Requirements</h2>
    <p>To use the App, you must:</p>
    <ul>
        <li>Have an active Shopify store</li>
        <li>Authorize the App to access necessary store data</li>
        <li>Maintain accurate account information</li>
        <li>Be at least 18 years old or the age of majority in your jurisdiction</li>
    </ul>
    
    <h2>4. Billing and Payments</h2>
    <p>Subscription fees are billed through Shopify's billing system. By subscribing to a paid plan, you agree to:</p>
    <ul>
        <li>Pay all applicable fees as described at the time of purchase</li>
        <li>Recurring billing on a monthly basis until cancelled</li>
        <li>Shopify's payment terms and conditions</li>
    </ul>
    <p>Trial periods may be offered at our discretion. Cancellation is available at any time through the App or Shopify admin.</p>
    
    <h2>5. Data Usage and Privacy</h2>
    <p>Your use of the App is also governed by our Privacy Policy. By using the App, you consent to our collection and use of data as described in the Privacy Policy.</p>
    
    <h2>6. Acceptable Use</h2>
    <p>You agree not to:</p>
    <ul>
        <li>Use the App for any unlawful purpose</li>
        <li>Attempt to gain unauthorized access to our systems</li>
        <li>Interfere with or disrupt the App's functionality</li>
        <li>Reverse engineer or decompile the App</li>
        <li>Share your account credentials with others</li>
    </ul>
    
    <h2>7. Intellectual Property</h2>
    <p>The App and its content, features, and functionality are owned by us and are protected by copyright, trademark, and other intellectual property laws. You may not copy, modify, or distribute any part of the App without our prior written consent.</p>
    
    <h2>8. Disclaimer of Warranties</h2>
    <p>THE APP IS PROVIDED "AS IS" AND "AS AVAILABLE" WITHOUT WARRANTIES OF ANY KIND. WE DISCLAIM ALL WARRANTIES, EXPRESS OR IMPLIED, INCLUDING MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE, AND NON-INFRINGEMENT.</p>
    
    <h2>9. Limitation of Liability</h2>
    <p>TO THE MAXIMUM EXTENT PERMITTED BY LAW, WE SHALL NOT BE LIABLE FOR ANY INDIRECT, INCIDENTAL, SPECIAL, CONSEQUENTIAL, OR PUNITIVE DAMAGES ARISING FROM YOUR USE OF THE APP.</p>
    
    <h2>10. Indemnification</h2>
    <p>You agree to indemnify and hold us harmless from any claims, damages, or expenses arising from your use of the App or violation of these Terms.</p>
    
    <h2>11. Termination</h2>
    <p>We may terminate or suspend your access to the App at any time, with or without cause, with or without notice. Upon termination, your right to use the App will cease immediately.</p>
    
    <h2>12. Changes to Terms</h2>
    <p>We reserve the right to modify these Terms at any time. We will provide notice of significant changes by posting the updated Terms and changing the "Last updated" date.</p>
    
    <h2>13. Governing Law</h2>
    <p>These Terms shall be governed by and construed in accordance with the laws of the jurisdiction in which we operate, without regard to conflict of law principles.</p>
    
    <h2>14. Contact Information</h2>
    <p>For questions about these Terms, please contact us at:</p>
    <ul>
        <li>Email: support@avidflow.ir</li>
        <li>Website: https://arkaanalyzer.com</li>
    </ul>
</body>
</html>
"""
        return HttpResponse(terms, content_type="text/html")


class SupportView(APIView):
    """
    Support/Help page.
    """
    permission_classes = [AllowAny]
    
    @extend_schema(
        tags=["Legal"],
        summary="Support",
        description="Get support and help information.",
        responses={200: str},
    )
    def get(self, request):
        """Return support information."""
        
        support = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Support - Shopify Smart Analyzer</title>
    <style>
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            line-height: 1.6;
            max-width: 800px;
            margin: 0 auto;
            padding: 40px 20px;
            color: #333;
        }
        h1 { color: #1a1a1a; border-bottom: 2px solid #008060; padding-bottom: 10px; }
        h2 { color: #2c2c2c; margin-top: 30px; }
        .contact-card {
            background: #f9f9f9;
            border-radius: 8px;
            padding: 20px;
            margin: 20px 0;
        }
        .faq-item { margin: 20px 0; }
        .faq-q { font-weight: bold; color: #008060; }
    </style>
</head>
<body>
    <h1>Support & Help Center</h1>
    
    <div class="contact-card">
        <h2>Contact Us</h2>
        <p><strong>Email:</strong> support@avidflow.ir</p>
        <p><strong>Response Time:</strong> Within 24 hours on business days</p>
    </div>
    
    <h2>Frequently Asked Questions</h2>
    
    <div class="faq-item">
        <p class="faq-q">Q: How do I install the app?</p>
        <p>A: Visit the Shopify App Store, search for "Smart Analyzer", and click "Add app". Follow the prompts to authorize the app for your store.</p>
    </div>
    
    <div class="faq-item">
        <p class="faq-q">Q: What data does the app access?</p>
        <p>A: The app accesses your products, orders, customers, and store information to provide analytics and insights. See our Privacy Policy for details.</p>
    </div>
    
    <div class="faq-item">
        <p class="faq-q">Q: How do I upgrade my plan?</p>
        <p>A: Go to Settings in the app and click on "Billing". Select your desired plan and follow the prompts to upgrade.</p>
    </div>
    
    <div class="faq-item">
        <p class="faq-q">Q: Can I cancel my subscription?</p>
        <p>A: Yes, you can cancel anytime from the app settings or directly through your Shopify admin under Apps.</p>
    </div>
    
    <div class="faq-item">
        <p class="faq-q">Q: How do I request my data or deletion?</p>
        <p>A: Contact us at support@avidflow.ir with your request. We will process GDPR/CCPA requests within 30 days.</p>
    </div>
    
    <h2>Getting Started Guide</h2>
    <ol>
        <li><strong>Install the App:</strong> Add the app from the Shopify App Store</li>
        <li><strong>Authorize Access:</strong> Grant necessary permissions for data access</li>
        <li><strong>Wait for Sync:</strong> Initial data sync takes a few minutes</li>
        <li><strong>Explore Dashboard:</strong> View your store analytics and insights</li>
        <li><strong>Configure Settings:</strong> Customize preferences in Settings</li>
    </ol>
    
    <h2>Troubleshooting</h2>
    <p>If you experience issues:</p>
    <ul>
        <li>Try refreshing the page</li>
        <li>Clear your browser cache</li>
        <li>Ensure you're logged into your Shopify admin</li>
        <li>Check that the app has proper permissions</li>
        <li>Contact support if problems persist</li>
    </ul>
</body>
</html>
"""
        return HttpResponse(support, content_type="text/html")
