from drf_spectacular.utils import OpenApiExample

# Webhook subscribe

WEBHOOK_SUBSCRIBE_EXAMPLE = OpenApiExample(
    'Subscribe to webhooks',
    value={
        'url': 'https://example.com/hooks/pneumatic',
    },
    request_only=True,
)
