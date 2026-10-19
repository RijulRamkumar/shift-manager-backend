"""Notification helpers.

`notify()` always creates an in-app Notification (the MVP fallback). If the
recipient has registered an Expo push token, it also attempts a best-effort
push via Expo's HTTP API. Push failures never break the calling request.
"""

import json
import urllib.request

from core.models import Notification

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"


def notify(user, title, body="", category="general"):
    """Create an in-app notification for `user` and best-effort push."""
    if user is None:
        return None

    notification = Notification.objects.create(
        recipient=user,
        title=title,
        body=body,
        category=category,
    )

    token = getattr(user, "expo_push_token", "")
    if token:
        _send_expo_push(token, title, body)

    return notification


def _send_expo_push(token, title, body):
    payload = json.dumps(
        {"to": token, "title": title, "body": body, "sound": "default"}
    ).encode("utf-8")
    request = urllib.request.Request(
        EXPO_PUSH_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        urllib.request.urlopen(request, timeout=5)
    except Exception:
        # Push is best-effort; the in-app notification already persisted.
        pass
