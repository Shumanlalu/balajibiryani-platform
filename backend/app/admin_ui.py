"""Server-rendered web admin panel for Balaji Biryani.

This module is intentionally decoupled from backend implementation details: it talks to
the same JSON API that the Android apps use. The API remains the only authority for
authentication, permissions and business rules.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.config import settings

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
router = APIRouter(tags=["admin-ui"])

API = "/api/v1"

NAV = [
    ("dashboard", "Dashboard", "Read dashboard and operational metrics", "analytics.view", "◉"),
    ("orders", "Orders", "Approve, reject and assign orders", "orders.view", "▤"),
    ("refunds", "Refunds", "Track refunds and payment status", "refunds.manage", "↩"),
    ("payments", "Payments", "Monitor payment records", "payments.view", "₹"),
    ("users", "Users", "Customers and account management", "users.view", "☺"),
    ("restaurants", "Restaurants", "Restaurant onboarding and management", "restaurants.view", "▣"),
    ("partners", "Delivery Partners", "Partner onboarding and management", "partners.view", "⇄"),
    ("live_map", "Live Delivery Map", "Authorized live operations view", "delivery.live_view", "⌖"),
    ("verification", "Verification Queue", "Review restaurant and partner documents", "restaurants.manage", "✓"),
    ("coupons", "Coupons", "Promotions and discount codes", "coupons.manage", "%"),
    ("banners", "Banners", "Home page promotional banners", "banners.manage", "▥"),
    ("notifications", "Notifications", "Platform notification management", "notifications.manage", "♢"),
    ("tickets", "Support Tickets", "Unified support inbox", "support.manage", "✉"),
    ("complaints", "Complaints", "Order complaints and issue reports", "complaints.manage", "⚑"),
    ("policies", "Policies", "Cancellation, refund and legal policies", "config.manage", "§"),
    ("fees", "Fees & Delivery", "Delivery, service and tax configuration", "config.manage", "≈"),
    ("roles", "Roles & Permissions", "Admin hierarchy and access control", "roles.manage", "⚿"),
    ("audio", "Audio Manager", "Notification sounds and volumes", "audio.manage", "♪"),
    ("staff", "Restaurant Staff", "Restaurant staff accounts", "restaurant.staff.manage", "♙"),
    ("payouts", "Payouts", "Settlement records", "payouts.view", "⇥"),
    ("analytics", "Analytics", "Operational reports", "analytics.view", "▦"),
    ("audit", "Audit Logs", "Security and administrative history", "audit.view", "☷"),
    ("health", "System Health", "Service status and diagnostics", "*", "⌁"),
    ("backups", "Backups", "Database backup and restore", "backups.manage", "⤓"),
    ("support", "Support Contact", "Configurable help contact details", "config.manage", "☎"),
    ("email", "Email Settings", "Optional SMTP configuration", "config.manage", "@"),
    ("settings", "Platform Settings", "Business rules and feature switches", "config.manage", "⚙"),
    ("maintenance", "Maintenance", "Maintenance mode and messages", "maintenance.manage", "⏸"),
    ("privacy", "Privacy & Legal", "Privacy policy and terms content", "config.manage", "⚖"),
]

# Generic resource pages: endpoint, visible columns, form fields.
SECTIONS: dict[str, dict[str, Any]] = {
    "users": {
        "endpoint": f"{API}/admin/users", "title": "Users",
        "columns": ["public_id", "username", "email", "phone", "is_active", "created_at"],
        "fields": [("username", "text"), ("email", "email"), ("phone", "text"), ("full_name", "text"), ("is_active", "checkbox")],
        "deletable": False,
    },
    "restaurants": {
        "endpoint": f"{API}/admin/restaurants", "title": "Restaurants",
        "columns": ["id", "name", "slug", "city", "approval_status", "is_open", "is_paused", "busy_mode"],
        "fields": [
            ("name", "text"), ("description", "textarea"), ("phone", "text"),
            ("email", "email"), ("city", "text"), ("pincode", "text"),
            ("address_line", "text"), ("prep_time_min", "number"), ("capacity", "number"),
            ("latitude", "number"), ("longitude", "number"), ("geo_accuracy_m", "number"),
            ("logo_url", "text"), ("banner_url", "text"),
            ("is_open", "checkbox"), ("is_paused", "checkbox"), ("busy_mode", "checkbox"),
        ],
        "required": ["name"],
        "positive_int": ["prep_time_min", "capacity"],
        "optional_number": ["latitude", "longitude", "geo_accuracy_m"],
        "email_fields": ["email"],
        "verify": "restaurant",
        "deletable": False,
    },
    "partners": {
        "endpoint": f"{API}/admin/partners", "title": "Delivery Partners",
        "columns": ["id", "username", "full_name", "phone", "is_approved", "is_active", "created_at"],
        "fields": [("username", "text"), ("full_name", "text"), ("phone", "text"), ("email", "email"), ("is_approved", "checkbox"), ("is_active", "checkbox")],
        "verify": "partner",
        "deletable": False,
    },
    "coupons": {
        "endpoint": f"{API}/admin/coupons", "title": "Coupons",
        "columns": ["id", "code", "type", "value", "min_order_cents", "used_count", "usage_limit", "is_active"],
        "fields": [("code", "text"), ("type", "select:PERCENT,FIXED"), ("value", "number"), ("min_order_cents", "number"), ("max_discount_cents", "number"), ("usage_limit", "number"), ("valid_from", "text"), ("valid_to", "text"), ("is_active", "checkbox")],
        "deletable": True,
    },
    "banners": {
        "endpoint": f"{API}/admin/banners", "title": "Banners",
        "columns": ["id", "title", "subtitle", "image_url", "is_active", "sort_order"],
        "fields": [("title", "text"), ("subtitle", "text"), ("image_url", "text"), ("target_url", "text"), ("is_active", "checkbox"), ("sort_order", "number")],
        "deletable": True,
    },
    "notifications": {
        "endpoint": f"{API}/admin/notifications", "title": "Notifications",
        "columns": ["id", "user_id", "title", "body", "type", "is_read", "created_at"],
        "fields": [("user_id", "number"), ("title", "text"), ("body", "textarea"), ("type", "text")],
        "deletable": True,
    },
    "tickets": {
        "endpoint": f"{API}/admin/support_tickets", "title": "Support Tickets",
        "columns": ["id", "ticket_no", "user_id", "category", "subject", "status", "priority", "created_at"],
        "fields": [("subject", "text"), ("description", "textarea"), ("status", "select:OPEN,IN_PROGRESS,RESOLVED,CLOSED"), ("priority", "select:LOW,NORMAL,HIGH,URGENT")],
        "deletable": False,
    },
    "complaints": {
        "endpoint": f"{API}/admin/issue_reports", "title": "Complaints",
        "columns": ["id", "order_id", "issue_type", "item_name", "status", "created_at"],
        "fields": [("issue_type", "select:MISSING,WRONG,DAMAGED,DELAY,OTHER"), ("item_name", "text"), ("description", "textarea"), ("status", "select:OPEN,RESOLVED"), ("resolution", "textarea")],
        "deletable": False,
    },
    "payouts": {
        "endpoint": f"{API}/admin/payouts", "title": "Payouts",
        "columns": ["id", "entity_type", "entity_id", "amount_cents", "status", "period_start", "period_end"],
        "fields": [("entity_type", "select:RESTAURANT,DELIVERY"), ("entity_id", "number"), ("amount_cents", "number"), ("status", "select:PENDING,PAID"), ("reference", "text")],
        "deletable": False,
    },
    "verification": {
        "endpoint": f"{API}/admin/verifications", "title": "Verification Queue",
        "columns": ["id", "user_id", "entity_type", "document_type", "status", "submitted_at"],
        "fields": [("status", "select:PENDING,APPROVED,REJECTED"), ("note", "textarea")],
        "deletable": False,
    },
    "staff": {
        "endpoint": f"{API}/admin/staff", "title": "Restaurant Staff",
        "columns": ["id", "restaurant_id", "user_id", "role_code", "is_active"],
        "fields": [("restaurant_id", "number"), ("user_id", "number"), ("role_code", "text"), ("is_active", "checkbox")],
        "deletable": True,
    },
    "payments": {
        "endpoint": f"{API}/admin/payments", "title": "Payments",
        "columns": ["id", "order_id", "provider", "status", "amount_cents", "reference", "created_at"],
        "fields": [("status", "select:PENDING,PAID,FAILED,REFUNDED")],
        "deletable": False,
    },
    "refunds": {
        "endpoint": f"{API}/admin/refunds", "title": "Refunds",
        "columns": ["id", "order_id", "amount_cents", "status", "reason", "created_at"],
        "fields": [("amount_cents", "number"), ("status", "select:PENDING,APPROVED,COMPLETED,REJECTED"), ("reason", "textarea")],
        "deletable": False,
    },
}


CONFIG_GROUPS: dict[str, list[dict[str, str]]] = {
    "policies": [
        {"key": "cancellation.refund_before_prepare_percent", "label": "Refund before preparation (%)", "type": "number", "help": "Refund share when cancelled before the kitchen starts."},
        {"key": "cancellation.refund_after_prepare_percent", "label": "Refund after preparation (%)", "type": "number", "help": "Refund share once preparation has started."},
        {"key": "orders.cancel_window_minutes", "label": "Free cancellation window (minutes)", "type": "number", "help": "Minutes after placement before cancellation rules apply."},
        {"key": "policy.refund_text", "label": "Customer-facing refund policy", "type": "textarea", "help": "Shown in the customer app and policy page."},
        {"key": "policy.cancellation_text", "label": "Customer-facing cancellation policy", "type": "textarea", "help": "Keep it short and clear."},
    ],
    "fees": [
        {"key": "fees.delivery_cents", "label": "Delivery fee (paise)", "type": "number", "help": "Base delivery fee applied to every order."},
        {"key": "fees.service_cents", "label": "Service fee (paise)", "type": "number", "help": "Platform service charge."},
        {"key": "fees.tax_percent", "label": "Tax (%)", "type": "number", "help": "Applied on the taxable subtotal."},
        {"key": "delivery.free_above_cents", "label": "Free delivery above (paise)", "type": "number", "help": "0 disables this rule."},
    ],
    "support": [
        {"key": "support.phone", "label": "Support phone", "type": "text", "help": "Displayed in error popups and Help screens."},
        {"key": "support.email", "label": "Support email", "type": "email", "help": "Displayed in error popups and Help screens."},
        {"key": "support.contact_url", "label": "Support contact URL", "type": "text", "help": "Optional link to a self-hosted help desk."},
        {"key": "support.business_hours", "label": "Support hours", "type": "text", "help": "Example: Mon–Sat, 9am–9pm."},
    ],
    "email": [
        {"key": "smtp.enabled", "label": "Enable email notifications", "type": "checkbox", "help": "Optional. SMTP must be configured separately."},
        {"key": "smtp.host", "label": "SMTP host", "type": "text", "help": "Use your own provider; no email service is bundled."},
        {"key": "smtp.port", "label": "SMTP port", "type": "number", "help": "Usually 587 for STARTTLS."},
        {"key": "smtp.user", "label": "SMTP username", "type": "text", "help": "Prefer an environment variable for the password."},
        {"key": "smtp.from", "label": "From address", "type": "text", "help": "Verified sender address."},
    ],
    "maintenance": [
        {"key": "maintenance.enabled", "label": "Maintenance mode", "type": "checkbox", "help": "Shows a friendly message and blocks new orders."},
        {"key": "maintenance.message", "label": "Maintenance message", "type": "textarea", "help": "Shown to customers during maintenance."},
    ],
    "privacy": [
        {"key": "privacy.terms_html", "label": "Terms of service", "type": "textarea", "help": "Plain text is fine; HTML is rendered as text for safety."},
        {"key": "privacy.privacy_html", "label": "Privacy policy", "type": "textarea", "help": "Describe data collected, retention and deletion."},
        {"key": "privacy.retention_days", "label": "Data retention (days)", "type": "number", "help": "Applicable law may require a longer period."},
    ],
    "settings": [
        {"key": "orders.approval_required", "label": "Require admin approval", "type": "checkbox", "help": "Central approval workflow. Keep enabled."},
        {"key": "orders.auto_approve_below_cents", "label": "Auto-approve below (paise)", "type": "number", "help": "0 keeps every order in the approval queue."},
        {"key": "delivery.auto_assign", "label": "Automatic delivery assignment", "type": "checkbox", "help": "Off means manual assignment by operations."},
        {"key": "delivery.accept_timeout_seconds", "label": "Assignment accept timeout (seconds)", "type": "number", "help": "Unaccepted offers can be reassigned after this."},
        {"key": "payment.methods", "label": "Payment methods (JSON list)", "type": "text", "help": 'Example: ["COD","MANUAL"]'},
        {"key": "notifications.enabled", "label": "Notifications enabled", "type": "checkbox", "help": "In-app notifications are always free."},
        {"key": "auth.dev_recovery_tokens", "label": "Show recovery tokens in dev", "type": "checkbox", "help": "Never enable on a public deployment."},
        {"key": "auth.min_password_length", "label": "Minimum password length", "type": "number", "help": "8 or more is recommended."},
    ],
}


async def _api(request: Request, method: str, path: str, *, json_body: Any = None, data: Any = None) -> httpx.Response:
    base = str(request.base_url).rstrip("/")
    cookies = {k: v for k, v in request.cookies.items() if k.startswith("balajibiryani_")}
    headers = {}
    auth = request.headers.get("authorization")
    if auth:
        headers["Authorization"] = auth
    async with httpx.AsyncClient(base_url=base, timeout=12.0) as client:
        return await client.request(method, path, json=json_body, data=data, cookies=cookies, headers=headers)


async def _me(request: Request) -> dict[str, Any] | None:
    try:
        resp = await _api(request, "GET", f"{API}/auth/me")
        if resp.status_code == 200:
            payload = resp.json()
            return payload.get("data") or payload
    except Exception:
        return None
    return None


def _can(me: dict[str, Any] | None, permission: str) -> bool:
    if not me:
        return False
    perms = set(me.get("permissions") or [])
    if "*" in perms:
        return True
    roles = {r if isinstance(r, str) else r.get("name") or r.get("code") for r in (me.get("roles") or [])}
    if "OWNER" in roles:
        return True
    return permission in perms


def _page(request: Request, name: str, context: dict[str, Any] | None = None, status: int = 200) -> HTMLResponse:
    me = context.get("me") if context else None
    visible_nav = [item for item in NAV if me is None or _can(me, item[3])]
    ctx: dict[str, Any] = {
        "request": request,
        "nav": visible_nav,
        "active": name,
        "me": me,
        "can_health": bool(me and (_can(me, "analytics.view") or _can(me, "maintenance.manage") or _can(me, "*"))),
    }
    if context:
        ctx.update(context)
    return templates.TemplateResponse(request=request, name=f"{name}.html", context=ctx, status_code=status)


@router.get("/admin/login", response_class=HTMLResponse, include_in_schema=False)
async def login_page(request: Request, error: str | None = None):
    environment = "Production" if settings.is_prod else "QA / Development"
    return _page(request, "login", {"error": error, "me": None, "environment": environment})


@router.post("/admin/login", include_in_schema=False)
async def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    mfa_code: str | None = Form(None),
):
    username = username.strip()
    if (
        username.upper() in {"BALAJI_OWNER_USERNAME", "BALAJI_OWNER_PASSWORD", "USERNAME"}
        or password.strip().upper() in {"BALAJI_OWNER_PASSWORD", "BALAJI_OWNER_USERNAME", "PASSWORD"}
    ):
        return RedirectResponse("/admin/login?error=variable_name", status_code=303)
    if "•" in password or password.lstrip().startswith("eyJ"):
        return RedirectResponse("/admin/login?error=masked_value", status_code=303)

    body: dict[str, Any] = {"username": username, "password": password}
    if mfa_code:
        body["mfa_code"] = mfa_code
    try:
        resp = await _api(request, "POST", f"{API}/auth/login", json_body=body)
    except Exception:
        return RedirectResponse("/admin/login?error=" + "digital_chai_break", status_code=303)
    if resp.status_code != 200:
        return RedirectResponse("/admin/login?error=" + "check_credentials", status_code=303)
    payload = resp.json().get("data") or {}
    if payload.get("mfa_required") and not mfa_code:
        return RedirectResponse("/admin/login?error=" + "mfa_required", status_code=303)
    response = RedirectResponse("/admin", status_code=303)
    response.set_cookie("balajibiryani_admin_token", payload.get("access", ""), httponly=True, samesite="lax", max_age=settings.access_token_minutes * 60, path="/")
    response.set_cookie("balajibiryani_admin_refresh", payload.get("refresh", ""), httponly=True, samesite="lax", max_age=30 * 24 * 3600, path="/")
    return response


@router.get("/admin/logout", include_in_schema=False)
async def logout(request: Request):
    try:
        await _api(request, "POST", f"{API}/auth/logout")
    except Exception:
        pass
    response = RedirectResponse("/admin/login", status_code=303)
    response.delete_cookie("balajibiryani_admin_token", path="/")
    response.delete_cookie("balajibiryani_admin_refresh", path="/")
    return response


@router.get("/admin", response_class=HTMLResponse, include_in_schema=False)
async def dashboard(request: Request):
    me = await _me(request)
    if not me:
        return RedirectResponse("/admin/login", status_code=303)
    if not _can(me, "analytics.view"):
        return RedirectResponse("/admin/orders", status_code=303)
    return _page(request, "dashboard", {"me": me})


@router.get("/admin/refresh-token", include_in_schema=False)
async def refresh_token(request: Request):
    """JS calls this when an API request returns 401; rotates HttpOnly cookies."""
    resp = await _api(request, "POST", f"{API}/auth/refresh", json_body={})
    if resp.status_code != 200:
        return RedirectResponse("/admin/login", status_code=303)
    payload = resp.json().get("data") or {}
    response = RedirectResponse(request.headers.get("referer", "/admin"), status_code=303)
    response.set_cookie("balajibiryani_admin_token", payload.get("access", ""), httponly=True, samesite="lax", max_age=settings.access_token_minutes * 60, path="/")
    if payload.get("refresh"):
        response.set_cookie("balajibiryani_admin_refresh", payload.get("refresh", ""), httponly=True, samesite="lax", max_age=30 * 24 * 3600, path="/")
    return response


@router.get("/admin/{section}", response_class=HTMLResponse, include_in_schema=False)
async def section_page(request: Request, section: str):
    me = await _me(request)
    if not me:
        return RedirectResponse("/admin/login", status_code=303)
    nav_item = next((item for item in NAV if item[0] == section), None)
    if not nav_item:
        return RedirectResponse("/admin", status_code=303)
    if not _can(me, nav_item[3]):
        return _page(request, "forbidden", {"me": me, "section": nav_item[1]}, status=403)

    if section in CONFIG_GROUPS:
        return _page(request, "config", {"me": me, "section": section, "title": nav_item[1], "groups": CONFIG_GROUPS[section]})
    custom = {"orders", "roles", "audio", "analytics", "audit", "health", "backups", "dashboard", "verification", "live_map"}
    if section in custom:
        context: dict[str, Any] = {"me": me}
        if section == "verification":
            context["can_restaurants"] = _can(me, "restaurants.manage")
            context["can_partners"] = _can(me, "partners.manage")
            context["view_restaurants"] = _can(me, "restaurants.view") or context["can_restaurants"]
            context["view_partners"] = _can(me, "partners.view") or context["can_partners"]
        return _page(request, section, context)
    cfg = SECTIONS.get(section)
    if not cfg:
        return _page(request, "generic", {"me": me, "section": section, "config": {"title": nav_item[1], "endpoint": f"{API}/admin/{section}", "columns": [], "fields": [], "deletable": False, "can_manage": False}})
    view_permission = nav_item[3]
    manage_permission = view_permission[:-5] + ".manage" if view_permission.endswith(".view") else view_permission
    cfg = dict(cfg)
    cfg["can_manage"] = _can(me, manage_permission)
    return _page(request, "generic", {"me": me, "section": section, "config": cfg})
