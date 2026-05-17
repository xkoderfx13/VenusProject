import hashlib
import hmac
import secrets
import requests as http_requests
import os
import uuid
import json
import mimetypes
import base64
import time
import threading
import logging
import socket
import ipaddress
import io
from contextlib import contextmanager
from functools import wraps
from datetime import datetime, timedelta

from django.db import connection, close_old_connections
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.decorators.http import require_http_methods, require_POST, require_GET
from django.core.cache import cache

from PIL import Image

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────
# DB Cursor
# ─────────────────────────────────────────────────────────────────

@contextmanager
def get_db_cursor():
    cursor = connection.cursor()
    try:
        yield cursor
    finally:
        cursor.close()

# ─────────────────────────────────────────────────────────────────
# Schema Migration (runs once at startup)
# ─────────────────────────────────────────────────────────────────

_schema_ready = False

def ensure_schema():
    global _schema_ready
    if _schema_ready:
        return
    try:
        with get_db_cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS plans (
                    id           INT AUTO_INCREMENT PRIMARY KEY,
                    name_ar      VARCHAR(100) NOT NULL,
                    name_en      VARCHAR(100) NOT NULL,
                    price_monthly  DECIMAL(10,2) NOT NULL DEFAULT 0,
                    price_yearly   DECIMAL(10,2) NOT NULL DEFAULT 0,
                    max_products   INT NOT NULL DEFAULT 50,
                    features_json  TEXT,
                    sort_order     INT DEFAULT 0,
                    is_active      TINYINT(1) DEFAULT 1,
                    created_at     DATETIME DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id                  INT AUTO_INCREMENT PRIMARY KEY,
                    username            VARCHAR(100) NOT NULL,
                    email               VARCHAR(255) NOT NULL,
                    password_hash       VARCHAR(64) NOT NULL,
                    plan_id             INT,
                    subscription_status ENUM('active','expired','cancelled','pending','trial') DEFAULT 'pending',
                    subscription_start  DATETIME,
                    subscription_end    DATETIME,
                    billing_cycle       ENUM('monthly','yearly') DEFAULT 'monthly',
                    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE KEY unique_username (username),
                    UNIQUE KEY unique_email    (email),
                    INDEX idx_status (subscription_status)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS subscriptions (
                    id                  INT AUTO_INCREMENT PRIMARY KEY,
                    user_id             INT NOT NULL,
                    plan_id             INT NOT NULL,
                    payment_method      VARCHAR(50) DEFAULT 'card',
                    amount              DECIMAL(10,2) NOT NULL,
                    currency            VARCHAR(10) DEFAULT 'SAR',
                    status              ENUM('pending','paid','failed','refunded') DEFAULT 'pending',
                    moyasar_payment_id  VARCHAR(255),
                    billing_cycle       ENUM('monthly','yearly') DEFAULT 'monthly',
                    started_at          DATETIME,
                    expires_at          DATETIME,
                    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_user   (user_id),
                    INDEX idx_status (status)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """)
            # Add user_id to products if missing
            try:
                cur.execute("SELECT user_id FROM products LIMIT 1")
            except Exception:
                connection.rollback()
                cur.execute("ALTER TABLE products ADD COLUMN user_id INT NOT NULL DEFAULT 0 AFTER id")
                cur.execute("ALTER TABLE products ADD INDEX idx_products_user (user_id)")
            # Add front_image / back_image if missing
            try:
                cur.execute("SELECT front_image FROM products LIMIT 1")
            except Exception:
                connection.rollback()
                cur.execute("ALTER TABLE products ADD COLUMN front_image VARCHAR(1000) NULL AFTER image_url")
                cur.execute("ALTER TABLE products ADD COLUMN back_image  VARCHAR(1000) NULL AFTER front_image")
            # Seed default plans if empty
            cur.execute("SELECT COUNT(*) FROM plans")
            if cur.fetchone()[0] == 0:
                cur.execute("""
                    INSERT INTO plans (name_ar, name_en, price_monthly, price_yearly, max_products, features_json, sort_order) VALUES
                    ('البرونزية','Bronze',99,990,20,'["20 منتج","دعم أساسي","تجربة الذكاء الاصطناعي"]',1),
                    ('الفضية','Silver',199,1990,35,'["35 منتج","دعم متقدم","تجربة الذكاء الاصطناعي","إحصائيات"]',2),
                    ('الماسية','Diamond',349,3490,50,'["50 منتج","دعم VIP","تجربة الذكاء الاصطناعي","إحصائيات","أولوية المعالجة"]',3)
                """)
            connection.commit()
        _schema_ready = True
    except Exception as e:
        logger.error(f"Schema migration error: {e}")
        try:
            connection.rollback()
        except Exception:
            pass

# Legacy column helpers (idempotent)
_product_code_col_ready = False
def ensure_product_code_column():
    global _product_code_col_ready
    if _product_code_col_ready:
        return
    try:
        with get_db_cursor() as cur:
            cur.execute("SELECT product_code FROM products LIMIT 1")
        _product_code_col_ready = True
    except Exception:
        try:
            connection.rollback()
            with get_db_cursor() as cur:
                cur.execute("ALTER TABLE products ADD COLUMN product_code VARCHAR(100) NULL DEFAULT NULL")
                connection.commit()
            _product_code_col_ready = True
        except Exception:
            connection.rollback()

def ensure_product_type_columns():
    try:
        with get_db_cursor() as cur:
            cur.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS type_gender VARCHAR(255) DEFAULT NULL")
            cur.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS is_children TINYINT(1) DEFAULT 0")
            cur.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS video_male VARCHAR(1000) DEFAULT NULL")
            cur.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS video_female VARCHAR(1000) DEFAULT NULL")
            cur.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS video_children VARCHAR(1000) DEFAULT NULL")
            connection.commit()
    except Exception:
        pass

_tour_col_ready = False
def ensure_tour_column():
    global _tour_col_ready
    if _tour_col_ready:
        return
    try:
        with get_db_cursor() as cur:
            cur.execute("SELECT tour_shown FROM users LIMIT 1")
        _tour_col_ready = True
    except Exception:
        try:
            connection.rollback()
            with get_db_cursor() as cur:
                cur.execute("ALTER TABLE users ADD COLUMN tour_shown TINYINT(1) NOT NULL DEFAULT 0")
                connection.commit()
            _tour_col_ready = True
        except Exception:
            connection.rollback()

def ensure_tryon_cache_table():
    try:
        with get_db_cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS tryon_cache (
                    id         INT AUTO_INCREMENT PRIMARY KEY,
                    product_id INT NOT NULL,
                    model_id   INT NOT NULL,
                    result_url VARCHAR(1000) NOT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    INDEX idx_product_model (product_id, model_id),
                    UNIQUE KEY unique_combo (product_id, model_id)
                )
            """)
            connection.commit()
    except Exception as e:
        logger.error(f"Failed to create cache table: {e}")

# ─────────────────────────────────────────────────────────────────
# Utilities
# ─────────────────────────────────────────────────────────────────

def safe_float(value, default=0.0):
    try:
        return float(value) if value is not None else default
    except (ValueError, TypeError):
        return default

def _hash_password(password: str) -> str:
    return hashlib.sha256(password.encode('utf-8')).hexdigest()

def _verify_password(password: str, stored_hash: str) -> bool:
    expected = _hash_password(password)
    return hmac.compare_digest(expected, stored_hash)

def validate_image_file(image_file, max_size_mb=5):
    if not image_file:
        return False, "No image file"
    if image_file.size > max_size_mb * 1024 * 1024:
        return False, f"Image too large. Max {max_size_mb}MB"
    allowed_types = ['image/jpeg', 'image/png', 'image/webp', 'image/jpg']
    if image_file.content_type not in allowed_types:
        return False, "Invalid image type. Use JPG, PNG, or WebP"
    try:
        img = Image.open(image_file)
        img.verify()
        return True, "Valid"
    except Exception:
        return False, "Corrupted image file"

def compress_image(image_file, max_width=1024, quality=85):
    try:
        img = Image.open(image_file)
        if img.mode in ('RGBA', 'LA', 'P'):
            img = img.convert('RGB')
        if img.width > max_width:
            ratio = max_width / img.width
            img = img.resize((max_width, int(img.height * ratio)), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        img.save(output, format='JPEG', quality=quality, optimize=True)
        output.seek(0)
        return output
    except Exception as e:
        logger.error(f"Image compression error: {e}")
        return image_file

def image_to_base64(image_source, max_size_mb=5, force_small=False):
    if not image_source:
        return None
    if isinstance(image_source, str):
        if image_source.startswith('data:image/'):
            if len(image_source) > max_size_mb * 1024 * 1024:
                return None
            return image_source
        domain = getattr(settings, 'SITE_URL', 'http://127.0.0.1:8000').rstrip('/')
        if image_source.startswith(domain):
            image_source = image_source[len(domain):]
        if image_source.startswith(settings.MEDIA_URL):
            relative_path = image_source[len(settings.MEDIA_URL):]
            filepath = os.path.join(settings.MEDIA_ROOT, relative_path)
            if os.path.exists(filepath):
                if os.path.getsize(filepath) > max_size_mb * 1024 * 1024:
                    return None
                with open(filepath, 'rb') as f:
                    img_data = f.read()
                if force_small:
                    try:
                        img = Image.open(io.BytesIO(img_data))
                        if img.mode in ('RGBA', 'LA', 'P'):
                            img = img.convert('RGB')
                        if img.width > 512:
                            ratio = 512 / img.width
                            img = img.resize((512, int(img.height * ratio)), Image.Resampling.LANCZOS)
                        out = io.BytesIO()
                        img.save(out, format='JPEG', quality=60, optimize=True)
                        img_data = out.getvalue()
                    except Exception:
                        pass
                encoded = base64.b64encode(img_data).decode('utf-8')
                mime, _ = mimetypes.guess_type(filepath)
                return f'data:{mime or "image/jpeg"};base64,{encoded}'
            return None
        if image_source.startswith('http://') or image_source.startswith('https://'):
            try:
                parsed = http_requests.utils.urlparse(image_source)
                if parsed.hostname:
                    ip = socket.gethostbyname(parsed.hostname)
                    if ipaddress.ip_address(ip).is_private:
                        return None
            except Exception:
                pass
            try:
                response = http_requests.get(image_source, timeout=10, stream=True)
                if response.status_code == 200:
                    content_length = int(response.headers.get('content-length', 0))
                    if content_length > max_size_mb * 1024 * 1024:
                        return None
                    content_type = response.headers.get('Content-Type', 'image/jpeg')
                    img_data = response.content
                    if force_small:
                        try:
                            img = Image.open(io.BytesIO(img_data))
                            if img.mode in ('RGBA', 'LA', 'P'):
                                img = img.convert('RGB')
                            if img.width > 512:
                                ratio = 512 / img.width
                                img = img.resize((512, int(img.height * ratio)), Image.Resampling.LANCZOS)
                            out = io.BytesIO()
                            img.save(out, format='JPEG', quality=60, optimize=True)
                            img_data = out.getvalue()
                        except Exception:
                            pass
                    encoded = base64.b64encode(img_data).decode('utf-8')
                    return f'data:{content_type};base64,{encoded}'
            except Exception as e:
                logger.error(f"Error fetching image: {e}")
    elif hasattr(image_source, 'read'):
        img_data = image_source.read()
        if force_small:
            try:
                image_source.seek(0)
                img = Image.open(image_source)
                if img.mode in ('RGBA', 'LA', 'P'):
                    img = img.convert('RGB')
                if img.width > 512:
                    ratio = 512 / img.width
                    img = img.resize((512, int(img.height * ratio)), Image.Resampling.LANCZOS)
                out = io.BytesIO()
                img.save(out, format='JPEG', quality=60, optimize=True)
                img_data = out.getvalue()
            except Exception:
                pass
        encoded = base64.b64encode(img_data).decode('utf-8')
        return f'data:image/jpeg;base64,{encoded}'
    return None

def get_secure_image_url(image_url):
    if not image_url:
        return None
    if image_url.startswith(('http://', 'https://')):
        return image_url
    if image_url.startswith(settings.MEDIA_URL):
        domain = getattr(settings, 'SITE_URL', 'http://127.0.0.1:8000')
        return domain.rstrip('/') + image_url
    return image_url

def handle_uploaded_image(image_file, folder='products'):
    ext = image_file.name.rsplit('.', 1)[-1].lower()
    filename = f"{uuid.uuid4().hex}.{ext}"
    upload_dir = os.path.join(settings.MEDIA_ROOT, folder)
    os.makedirs(upload_dir, exist_ok=True)
    filepath = os.path.join(upload_dir, filename)
    with open(filepath, 'wb+') as dest:
        for chunk in image_file.chunks():
            dest.write(chunk)
    return f"{settings.MEDIA_URL}{folder}/{filename}"

# ─────────────────────────────────────────────────────────────────
# Service Classes
# ─────────────────────────────────────────────────────────────────

class CacheService:
    CACHE_TTL = 3600 * 24 * 7

    @staticmethod
    def get_tryon_cache(product_id, model_id):
        key = f'tryon_{product_id}_{model_id}'
        cached = cache.get(key)
        if cached:
            return cached
        with get_db_cursor() as cur:
            cur.execute("SELECT result_url FROM tryon_cache WHERE product_id=%s AND model_id=%s",
                        [product_id, model_id])
            row = cur.fetchone()
            if row:
                cache.set(key, row[0], timeout=CacheService.CACHE_TTL)
                return row[0]
        return None

    @staticmethod
    def set_tryon_cache(product_id, model_id, result_url):
        key = f'tryon_{product_id}_{model_id}'
        cache.set(key, result_url, timeout=CacheService.CACHE_TTL)
        with get_db_cursor() as cur:
            cur.execute("""
                INSERT INTO tryon_cache (product_id, model_id, result_url)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE result_url=%s, updated_at=NOW()
            """, [product_id, model_id, result_url, result_url])
            connection.commit()

    @staticmethod
    def invalidate_product_cache(product_id):
        with get_db_cursor() as cur:
            cur.execute("DELETE FROM tryon_cache WHERE product_id=%s", [product_id])
            connection.commit()
        try:
            for k in cache.keys(f'tryon_{product_id}_*'):
                cache.delete(k)
        except Exception:
            pass


class FashnService:
    BASE_URL = settings.FASHN_BASE_URL
    API_KEY  = settings.FASHN_API_KEY

    @staticmethod
    def _extract_output_url(result):
        def pick(d):
            return (d.get('url') or d.get('image_url') or d.get('video_url') or
                    d.get('output_url') or d.get('mp4_url') or d.get('file_url'))
        output = result.get('output') or result.get('result', {})
        if isinstance(output, list) and output:
            return pick(output[0]) if isinstance(output[0], dict) else output[0]
        if isinstance(output, dict):
            return pick(output)
        if isinstance(output, str):
            return output
        return pick(result) or (pick(result.get('data', {})) if isinstance(result.get('data'), dict) else None)

    @staticmethod
    def create_tryon_task(model_image_url, garment_image_url, category='tops'):
        headers = {'Authorization': f'Bearer {FashnService.API_KEY}', 'Content-Type': 'application/json'}
        # Pass public HTTP URLs directly to preserve full quality; only convert local files to base64
        if model_image_url and model_image_url.startswith(('http://', 'https://')):
            model_image = model_image_url
        else:
            model_image = image_to_base64(model_image_url, force_small=True)
        # Garment: pass URL directly if public HTTP, otherwise full-quality base64 (no downscaling)
        if garment_image_url and garment_image_url.startswith(('http://', 'https://')):
            garment_image = garment_image_url
        else:
            garment_image = image_to_base64(garment_image_url)
        if not model_image or not garment_image:
            return None, 'Failed to load images'
        payload = {'model_name': 'tryon-v1.6',
                   'inputs': {'model_image': model_image, 'garment_image': garment_image, 'category': category}}
        try:
            resp = http_requests.post(f'{FashnService.BASE_URL}/v1/run', headers=headers, json=payload, timeout=60)
            if resp.status_code != 200:
                return None, f'API error: {resp.status_code}'
            result = resp.json()
            task_id = result.get('id') or result.get('task_id') or result.get('request_id')
            return (task_id, None) if task_id else (None, 'No task ID received')
        except http_requests.exceptions.Timeout:
            return None, 'Connection timeout'
        except http_requests.exceptions.ConnectionError:
            return None, 'Connection failed'
        except Exception as e:
            return None, str(e)

    @staticmethod
    def get_task_status(task_id):
        headers = {'Authorization': f'Bearer {FashnService.API_KEY}'}
        try:
            resp = http_requests.get(f'{FashnService.BASE_URL}/v1/status/{task_id}', headers=headers, timeout=30)
            if resp.status_code != 200:
                return 'failed', None, f'Error: {resp.status_code}'
            result = resp.json()
            status     = result.get('status', 'unknown')
            output_url = FashnService._extract_output_url(result)
            error      = result.get('error') or result.get('message') or result.get('detail')
            if isinstance(error, dict):
                error = str(error)
            return status, output_url, error
        except Exception as e:
            return 'failed', None, str(e)

    @staticmethod
    def create_image_to_video_task(image_url):
        headers = {'Authorization': f'Bearer {FashnService.API_KEY}', 'Content-Type': 'application/json'}
        payload = {
            'model_name': 'image-to-video',
            'inputs': {
                'image':      image_url,
                'prompt':     '360 degree full rotation, fashion model slowly turns around to show front and back, smooth cinematic motion, high quality.',
                'duration':   5,
                'resolution': '480p',
            }
        }
        try:
            resp = http_requests.post(f'{FashnService.BASE_URL}/v1/run', headers=headers, json=payload, timeout=60)
            if resp.status_code != 200:
                return None, f'API {resp.status_code}: {resp.text[:400]}'
            result  = resp.json()
            task_id = result.get('id') or result.get('task_id') or result.get('request_id')
            return (task_id, None) if task_id else (None, f'No task ID: {result}')
        except Exception as e:
            return None, str(e)


class TaskManager:
    TASK_TTL = 3600

    @staticmethod
    def set_active_task(product_id, model_id, task_id):
        data = {'task_id': task_id, 'started_at': time.time(),
                'product_id': product_id, 'model_id': model_id}
        cache.set(f'active_task_{product_id}_{model_id}', data, timeout=TaskManager.TASK_TTL)

    @staticmethod
    def get_active_task(product_id, model_id):
        return cache.get(f'active_task_{product_id}_{model_id}')

    @staticmethod
    def clear_active_task(product_id, model_id):
        cache.delete(f'active_task_{product_id}_{model_id}')

    @staticmethod
    def is_task_running(product_id, model_id):
        return TaskManager.get_active_task(product_id, model_id) is not None


class RateLimiter:
    @staticmethod
    def check_limit(request, key, max_requests=10, window=60):
        ip = request.META.get('REMOTE_ADDR', 'unknown')
        cache_key = f'rl_{key}_{ip}'
        now = time.time()
        times = [t for t in cache.get(cache_key, []) if now - t < window]
        if len(times) >= max_requests:
            return False
        times.append(now)
        cache.set(cache_key, times, timeout=window)
        return True

# ─────────────────────────────────────────────────────────────────
# Auth Decorators
# ─────────────────────────────────────────────────────────────────

def app_required(view_func):
    """Requires a valid, active user session on the app subdomain."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        user_id = request.session.get('user_id')
        if not user_id:
            return redirect('/login/')
        # Session version check: invalidated when password is reset.
        # Always check — sessions without session_version (created before this feature)
        # are treated as version 0 and will be forced to re-login.
        ver_key = f'session_ver_{user_id}'
        db_ver = cache.get(ver_key)
        if db_ver is None:
            with get_db_cursor() as cur:
                cur.execute("SELECT IFNULL(session_version,1) FROM users WHERE id=%s", [user_id])
                row = cur.fetchone()
            db_ver = row[0] if row else 1
            cache.set(ver_key, db_ver, timeout=300)
        sess_ver = request.session.get('session_version', 0)
        if sess_ver != db_ver:
            request.session.flush()
            return redirect('/login/')
        # Refresh subscription status check (cached 5 min)
        status_key = f'user_status_{user_id}'
        user_status = cache.get(status_key)
        if user_status is None:
            with get_db_cursor() as cur:
                cur.execute("SELECT subscription_status, subscription_end FROM users WHERE id=%s", [user_id])
                row = cur.fetchone()
            if not row:
                request.session.flush()
                return redirect('/login/')
            user_status = row[0]
            # Auto-expire active subscriptions past their end date
            if row[0] == 'active' and row[1] and datetime.now() > row[1]:
                with get_db_cursor() as cur:
                    cur.execute("UPDATE users SET subscription_status='expired' WHERE id=%s", [user_id])
                    connection.commit()
                user_status = 'expired'
            cache.set(status_key, user_status, timeout=300)
        if user_status != 'active':
            return render(request, 'app/subscription_expired.html', {'status': user_status}, status=403)
        return view_func(request, *args, **kwargs)
    return wrapper

def _is_management_active(request):
    """Check if management mode is currently valid."""
    if not request.session.get('mgmt_active'):
        return False
    until = request.session.get('mgmt_until', 0)
    if time.time() > until:
        request.session.pop('mgmt_active', None)
        request.session.pop('mgmt_until', None)
        return False
    return True

def management_required(view_func):
    """Requires login + active management mode."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.session.get('user_id'):
            return JsonResponse({'error': 'Unauthorized'}, status=401)
        if not _is_management_active(request):
            return JsonResponse({'error': 'Management mode not active'}, status=403)
        return view_func(request, *args, **kwargs)
    return wrapper

# ─────────────────────────────────────────────────────────────────
# Email Utilities  (writes to emails_log.txt instead of SMTP)
# ─────────────────────────────────────────────────────────────────

def _send_email(to_email: str, subject: str, body: str):
    """Send email via SMTP backend; fall back to file log on failure."""
    from django.core.mail import send_mail as _send_mail
    try:
        _send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to_email], fail_silently=False)
        logger.info(f"Email sent to {to_email}: {subject}")
    except Exception as e:
        logger.error(f"Email send failed to {to_email}: {e}")
        try:
            from datetime import datetime as _dt
            log_path = os.path.join(str(settings.BASE_DIR), 'emails_log.txt')
            sep = '=' * 80
            now = _dt.now().strftime('%Y-%m-%d %H:%M:%S')
            entry = (f"\n{sep}\nFAILED EMAIL — {now}\n"
                     f"To:      {to_email}\nSubject: {subject}\n{'-'*80}\n{body}\n{sep}\n")
            with open(log_path, 'a', encoding='utf-8') as fh:
                fh.write(entry)
        except Exception:
            pass


def _log_email(to_email: str, subject: str, body: str):
    _send_email(to_email, subject, body)


def send_welcome_email(user_email: str, user_name: str, plan_name: str, billing_cycle: str):
    try:
        app_url      = getattr(settings, 'APP_URL', 'http://127.0.0.1:8000')
        billing_label = 'Monthly' if billing_cycle == 'monthly' else 'Yearly'
        subject = 'Welcome to XeusAI ✨'
        body = (
            f"Hello {user_name},\n\n"
            f"Your XeusAI subscription has been activated successfully!\n"
            f"  Plan    : {plan_name}\n"
            f"  Billing : {billing_label}\n\n"
            f"Start now: {app_url}/login/\n\n"
            "— XeusAI Team"
        )
        _log_email(user_email, subject, body)
    except Exception as e:
        logger.error(f"send_welcome_email failed for {user_email}: {e}")


def send_quota_warning_email(user_email: str, user_name: str, remaining: int, max_products: int):
    try:
        subject = 'XeusAI — Product Quota Warning'
        body = (
            f"Hello {user_name},\n\n"
            f"You only have {remaining} product slot(s) remaining out of {max_products}.\n"
            f"Consider upgrading your plan to add more products.\n\n"
            "— XeusAI Team"
        )
        _log_email(user_email, subject, body)
    except Exception as e:
        logger.error(f"send_quota_warning_email failed for {user_email}: {e}")


def send_login_notification_email(user_email: str, user_name: str):
    try:
        from datetime import datetime as _dt
        subject = 'XeusAI — Login Activity Detected'
        body = (
            f"Hello {user_name},\n\n"
            f"A login was detected on your XeusAI account.\n"
            f"Time: {_dt.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            f"If this was not you, change your password immediately.\n\n"
            "— XeusAI Team"
        )
        _log_email(user_email, subject, body)
    except Exception as e:
        logger.error(f"send_login_notification_email failed: {e}")


# ─────────────────────────────────────────────────────────────────
# Schema helpers for password reset + session invalidation
# ─────────────────────────────────────────────────────────────────

def ensure_session_version_column():
    # Check first (compatible with all MySQL versions)
    try:
        with get_db_cursor() as cur:
            cur.execute("SELECT session_version FROM users LIMIT 1")
        return  # column already exists
    except Exception:
        try:
            connection.rollback()
        except Exception:
            pass
    # Column missing — add it
    try:
        with get_db_cursor() as cur:
            cur.execute("ALTER TABLE users ADD COLUMN session_version INT NOT NULL DEFAULT 1")
            connection.commit()
    except Exception:
        try:
            connection.rollback()
        except Exception:
            pass


def ensure_password_resets_table():
    try:
        with get_db_cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS password_resets (
                    id         INT AUTO_INCREMENT PRIMARY KEY,
                    user_id    INT NOT NULL,
                    token      VARCHAR(100) NOT NULL,
                    expires_at DATETIME NOT NULL,
                    used       TINYINT(1) DEFAULT 0,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE KEY unique_token (token),
                    INDEX idx_user (user_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """)
            connection.commit()
    except Exception as e:
        logger.error(f"ensure_password_resets_table error: {e}")

# ─────────────────────────────────────────────────────────────────
# Moyasar Utilities
# ─────────────────────────────────────────────────────────────────

def moyasar_create_payment(amount_sar, description, token, callback_url):
    """Create a Moyasar payment. Returns (payment_id, status, error)."""
    try:
        secret_key = getattr(settings, 'MOYASAR_SECRET_KEY', '')
        if not secret_key:
            return None, 'failed', 'Moyasar key not configured'
        resp = http_requests.post(
            'https://api.moyasar.com/v1/payments',
            auth=(secret_key, ''),
            json={
                'amount': int(float(amount_sar) * 100),
                'currency': 'SAR',
                'description': description,
                'callback_url': callback_url,
                'source': {'type': 'token', 'token': token},
            },
            timeout=30
        )
        result = resp.json()
        status = result.get('status', 'failed')
        pid    = result.get('id')
        if resp.status_code not in (200, 201):
            return None, 'failed', result.get('message', 'Payment failed')
        return pid, status, None
    except Exception as e:
        logger.error(f"Moyasar payment error: {e}")
        return None, 'failed', str(e)

def moyasar_get_payment(payment_id):
    """Fetch Moyasar payment status. Returns (status, amount_sar)."""
    try:
        secret_key = getattr(settings, 'MOYASAR_SECRET_KEY', '')
        resp = http_requests.get(
            f'https://api.moyasar.com/v1/payments/{payment_id}',
            auth=(secret_key, ''),
            timeout=15
        )
        result = resp.json()
        return result.get('status', 'failed'), result.get('amount', 0) / 100
    except Exception as e:
        logger.error(f"Moyasar fetch error: {e}")
        return 'failed', 0

def _activate_subscription(user_id, plan_id, billing_cycle, amount, payment_id):
    """Mark subscription active and create payment record."""
    months = 1 if billing_cycle == 'monthly' else 12
    expires_at = datetime.now() + timedelta(days=30 * months)
    with get_db_cursor() as cur:
        cur.execute("""
            UPDATE users SET subscription_status='active', plan_id=%s,
                subscription_start=NOW(), subscription_end=%s, billing_cycle=%s
            WHERE id=%s
        """, [plan_id, expires_at, billing_cycle, user_id])
        cur.execute("""
            INSERT INTO subscriptions
                (user_id, plan_id, payment_method, amount, currency, status,
                 moyasar_payment_id, billing_cycle, started_at, expires_at)
            VALUES (%s,%s,'card',%s,'SAR','paid',%s,%s,NOW(),%s)
        """, [user_id, plan_id, amount, payment_id, billing_cycle, expires_at])
        connection.commit()
    cache.delete(f'user_status_{user_id}')

# ─────────────────────────────────────────────────────────────────
# SUBSCRIPTION SITE VIEWS  (XeusAI.com)
# ─────────────────────────────────────────────────────────────────

@ensure_csrf_cookie
def plans_view(request):
    ensure_schema()
    ensure_session_version_column()

    login_error = None

    if request.method == 'POST' and request.POST.get('action') == 'login':
        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        if not RateLimiter.check_limit(request, 'plans_login', max_requests=10, window=60):
            login_error = 'Too many attempts. Please wait a moment.'
            if is_ajax:
                return JsonResponse({'success': False, 'error': login_error})
        else:
            identifier = request.POST.get('identifier', '').strip().lower()
            password   = request.POST.get('password', '')
            with get_db_cursor() as cur:
                cur.execute("""
                    SELECT id, username, email, password_hash, subscription_status,
                           IFNULL(session_version, 1)
                    FROM users WHERE username=%s OR email=%s
                """, [identifier, identifier])
                row = cur.fetchone()

            if not row or not _verify_password(password, row[3]):
                login_error = 'بيانات الدخول غير صحيحة.'
                if is_ajax:
                    return JsonResponse({'success': False, 'error': login_error})
            else:
                request.session['user_id']         = row[0]
                request.session['username']        = row[1]
                request.session['user_email']      = row[2]
                request.session['session_version'] = row[5]
                request.session.set_expiry(86400 * 30)
                if row[4] == 'active':
                    threading.Thread(
                        target=send_login_notification_email,
                        args=(row[2], row[1]),
                        daemon=True
                    ).start()
                    if is_ajax:
                        return JsonResponse({'success': True, 'status': 'active'})
                    return redirect('/search/')
                # Expired / inactive: stay on plans page so they can renew
                if is_ajax:
                    return JsonResponse({'success': True, 'status': 'expired'})

    with get_db_cursor() as cur:
        cur.execute("SELECT id, name_ar, name_en, price_monthly, price_yearly, max_products, features_json FROM plans WHERE is_active=1 ORDER BY sort_order")
        rows = cur.fetchall()
    plans = []
    for r in rows:
        feats = []
        try:
            feats = json.loads(r[6]) if r[6] else []
        except Exception:
            pass
        plans.append({
            'id': r[0], 'name_ar': r[1], 'name_en': r[2],
            'price_monthly': safe_float(r[3]), 'price_yearly': safe_float(r[4]),
            'max_products': r[5], 'features': feats,
        })
    logged_in_user = request.session.get('username') if request.session.get('user_id') else None
    return render(request, 'subscription/plans.html', {
        'plans': plans,
        'login_error': login_error,
        'logged_in_user': logged_in_user,
    })

def register_view(request):
    ensure_schema()
    plan_id       = request.GET.get('plan_id') or request.POST.get('plan_id', '')
    billing_cycle = request.GET.get('cycle', request.POST.get('billing_cycle', 'monthly'))

    # Already logged in (e.g. expired subscription) → skip registration, go to payment
    existing_user_id = request.session.get('user_id')
    if existing_user_id and plan_id:
        request.session['pending_user_id']       = existing_user_id
        request.session['pending_plan_id']       = int(plan_id)
        request.session['pending_billing_cycle'] = billing_cycle
        return redirect(f'/payment/?plan_id={plan_id}&cycle={billing_cycle}')

    with get_db_cursor() as cur:
        cur.execute("SELECT id, name_ar, name_en, price_monthly, price_yearly, max_products FROM plans WHERE id=%s AND is_active=1", [plan_id])
        plan_row = cur.fetchone()
    if not plan_row:
        return redirect('/')

    plan = {
        'id': plan_row[0], 'name_ar': plan_row[1], 'name_en': plan_row[2],
        'price_monthly': safe_float(plan_row[3]), 'price_yearly': safe_float(plan_row[4]),
        'max_products': plan_row[5],
    }

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email    = request.POST.get('email', '').strip().lower()
        password = request.POST.get('password', '')
        confirm  = request.POST.get('confirm_password', '')
        billing_cycle = request.POST.get('billing_cycle', 'monthly')

        errors = []
        if not username or len(username) < 3:
            errors.append('اسم المستخدم يجب أن يكون 3 أحرف على الأقل')
        if not email or '@' not in email:
            errors.append('البريد الإلكتروني غير صحيح')
        if len(password) < 8:
            errors.append('كلمة المرور يجب أن تكون 8 أحرف على الأقل')
        if password != confirm:
            errors.append('كلمتا المرور غير متطابقتين')

        if not errors:
            try:
                with get_db_cursor() as cur:
                    cur.execute("""
                        INSERT INTO users (username, email, password_hash, plan_id, subscription_status, billing_cycle)
                        VALUES (%s, %s, %s, %s, 'pending', %s)
                    """, [username, email, _hash_password(password), plan_id, billing_cycle])
                    connection.commit()
                    cur.execute("SELECT LAST_INSERT_ID()")
                    new_user_id = cur.fetchone()[0]
                request.session['pending_user_id']     = new_user_id
                request.session['pending_plan_id']     = int(plan_id)
                request.session['pending_billing_cycle'] = billing_cycle
                return redirect('/payment/')
            except Exception as e:
                err_str = str(e).lower()
                if 'username' in err_str or 'duplicate' in err_str:
                    errors.append('اسم المستخدم أو البريد الإلكتروني مستخدم مسبقاً')
                else:
                    errors.append('حدث خطأ، يرجى المحاولة مجدداً')

        app_url = getattr(settings, 'APP_URL', 'http://127.0.0.1:8000')
        return render(request, 'subscription/register.html',
                      {'plan': plan, 'billing_cycle': billing_cycle,
                       'errors': errors, 'app_url': app_url,
                       'form': {'username': username, 'email': email}})

    app_url = getattr(settings, 'APP_URL', 'http://127.0.0.1:8000')
    return render(request, 'subscription/register.html',
                  {'plan': plan, 'billing_cycle': billing_cycle, 'app_url': app_url})

def payment_view(request):
    ensure_schema()
    user_id      = request.session.get('pending_user_id')
    plan_id      = request.session.get('pending_plan_id')
    billing_cycle = request.session.get('pending_billing_cycle', 'monthly')

    if not user_id or not plan_id:
        return redirect('/')

    with get_db_cursor() as cur:
        cur.execute("SELECT u.username, u.email, p.name_ar, p.price_monthly, p.price_yearly FROM users u JOIN plans p ON p.id=u.plan_id WHERE u.id=%s", [user_id])
        row = cur.fetchone()
    if not row:
        return redirect('/')

    amount = safe_float(row[3]) if billing_cycle == 'monthly' else safe_float(row[4])
    moyasar_pub  = getattr(settings, 'MOYASAR_PUBLISHABLE_KEY', '')
    allow_dummy  = getattr(settings, 'ALLOW_DUMMY_PAYMENT', False)

    return render(request, 'subscription/payment.html', {
        'username': row[0], 'email': row[1],
        'plan_name': row[2], 'amount': amount,
        'billing_cycle': billing_cycle,
        'moyasar_pub': moyasar_pub,
        'allow_dummy': allow_dummy,
        'callback_url': getattr(settings, 'SITE_URL', '') + '/payment/callback/',
    })

@require_POST
def payment_process_view(request):
    """Called by Moyasar.js after tokenizing the card."""
    if not RateLimiter.check_limit(request, 'payment', max_requests=5, window=60):
        return JsonResponse({'error': 'Too many requests'}, status=429)

    user_id      = request.session.get('pending_user_id')
    plan_id      = request.session.get('pending_plan_id')
    billing_cycle = request.session.get('pending_billing_cycle', 'monthly')

    if not user_id or not plan_id:
        return JsonResponse({'error': 'Session expired'}, status=400)

    try:
        body  = json.loads(request.body)
        token = body.get('token', '').strip()
    except Exception:
        return JsonResponse({'error': 'Invalid request'}, status=400)

    if not token:
        return JsonResponse({'error': 'Payment token required'}, status=400)

    with get_db_cursor() as cur:
        cur.execute("SELECT u.email, u.username, p.name_ar, p.price_monthly, p.price_yearly FROM users u JOIN plans p ON p.id=%s WHERE u.id=%s",
                    [plan_id, user_id])
        row = cur.fetchone()
    if not row:
        return JsonResponse({'error': 'User not found'}, status=404)

    email, username, plan_name = row[0], row[1], row[2]
    amount = safe_float(row[3]) if billing_cycle == 'monthly' else safe_float(row[4])

    callback_url = getattr(settings, 'SITE_URL', '') + '/payment/callback/'
    payment_id, status, error = moyasar_create_payment(
        amount, f'XeusAI - {plan_name}', token, callback_url
    )

    if status == 'paid' and payment_id:
        _activate_subscription(user_id, plan_id, billing_cycle, amount, payment_id)
        threading.Thread(
            target=send_welcome_email,
            args=(email, username, plan_name, billing_cycle),
            daemon=True
        ).start()
        request.session.pop('pending_user_id', None)
        request.session.pop('pending_plan_id', None)
        request.session.pop('pending_billing_cycle', None)
        return JsonResponse({'success': True, 'redirect': '/payment/success/'})
    elif status in ('initiated', 'authorized'):
        # 3D-Secure: Moyasar returns a redirect URL
        return JsonResponse({'success': True, 'redirect': '/payment/success/'})
    else:
        return JsonResponse({'error': error or 'Payment failed'}, status=402)

@csrf_exempt
def payment_callback_view(request):
    """Moyasar server-side callback after 3DS."""
    payment_id = request.GET.get('id') or request.POST.get('id', '')
    if not payment_id:
        return redirect('/payment/?error=1')
    status, amount = moyasar_get_payment(payment_id)
    if status == 'paid':
        # Try to match this payment to a pending subscription
        with get_db_cursor() as cur:
            cur.execute("SELECT id FROM subscriptions WHERE moyasar_payment_id=%s", [payment_id])
            if not cur.fetchone():
                # Can't match → show success with manual review note
                pass
        return redirect('/payment/success/')
    return redirect('/payment/?error=1')

def payment_success_view(request):
    app_url = getattr(settings, 'APP_URL', 'http://127.0.0.1:8000')
    return render(request, 'subscription/success.html', {'app_url': app_url})

def dummy_payment_view(request):
    """Skip Moyasar when ALLOW_DUMMY_PAYMENT=True — for demos and local testing."""
    if not getattr(settings, 'ALLOW_DUMMY_PAYMENT', False):
        return redirect('/payment/')

    user_id       = request.session.get('pending_user_id')
    plan_id       = request.session.get('pending_plan_id')
    billing_cycle = request.session.get('pending_billing_cycle', 'monthly')

    if not user_id or not plan_id:
        return redirect('/')

    with get_db_cursor() as cur:
        cur.execute("""
            SELECT u.email, u.username, p.name_ar, p.price_monthly, p.price_yearly
            FROM users u JOIN plans p ON p.id=%s WHERE u.id=%s
        """, [plan_id, user_id])
        row = cur.fetchone()

    if not row:
        return redirect('/')

    email, username, plan_name = row[0], row[1], row[2]
    amount = safe_float(row[3]) if billing_cycle == 'monthly' else safe_float(row[4])

    _activate_subscription(user_id, plan_id, billing_cycle, amount, 'DUMMY-LOCAL-TEST')
    threading.Thread(
        target=send_welcome_email,
        args=(email, username, plan_name, billing_cycle),
        daemon=True
    ).start()

    request.session.pop('pending_user_id', None)
    request.session.pop('pending_plan_id', None)
    request.session.pop('pending_billing_cycle', None)

    return redirect('/payment/success/')


def forgot_password_view(request):
    """Show forgot-password form; on POST generate secure token and log reset email."""
    ensure_schema()
    ensure_session_version_column()
    ensure_password_resets_table()

    if request.method == 'POST':
        if not RateLimiter.check_limit(request, 'forgot_pw', max_requests=5, window=300):
            return render(request, 'app/forgot_password.html',
                          {'error': 'Too many requests. Please wait 5 minutes.'})
        email = request.POST.get('email', '').strip().lower()
        if not email or '@' not in email:
            return render(request, 'app/forgot_password.html',
                          {'error': 'Please enter a valid email address.'})

        with get_db_cursor() as cur:
            cur.execute("SELECT id, username FROM users WHERE email=%s", [email])
            row = cur.fetchone()

        if row:
            user_id, username = row
            token = secrets.token_urlsafe(32)
            expires_at = datetime.now() + timedelta(hours=1)
            with get_db_cursor() as cur:
                cur.execute("DELETE FROM password_resets WHERE user_id=%s", [user_id])
                cur.execute(
                    "INSERT INTO password_resets (user_id, token, expires_at) VALUES (%s,%s,%s)",
                    [user_id, token, expires_at]
                )
                connection.commit()
            site_url   = getattr(settings, 'SITE_URL', 'http://127.0.0.1:8000').rstrip('/')
            reset_link = f"{site_url}/reset-password/{token}/"
            _log_email(
                email,
                'XeusAI — Password Reset Request',
                f"Hello {username},\n\n"
                f"Click the link below to reset your password (expires in 1 hour):\n"
                f"{reset_link}\n\n"
                f"If you did not request this, please ignore this email.\n\n"
                "— XeusAI Team"
            )

        # Always show success to prevent email enumeration
        return render(request, 'app/forgot_password.html', {'success': True})

    return render(request, 'app/forgot_password.html')


def reset_password_view(request, token):
    """Validate reset token and update password; invalidate all existing sessions."""
    ensure_schema()
    ensure_session_version_column()
    ensure_password_resets_table()

    with get_db_cursor() as cur:
        cur.execute("""
            SELECT pr.user_id, pr.expires_at, pr.used, u.email, u.username
            FROM password_resets pr
            JOIN users u ON u.id = pr.user_id
            WHERE pr.token=%s
        """, [token])
        row = cur.fetchone()

    if not row:
        return render(request, 'app/reset_password.html',
                      {'error': 'Invalid or expired reset link.', 'token': token})

    user_id, expires_at, used, email, username = row

    if used:
        return render(request, 'app/reset_password.html',
                      {'error': 'This reset link has already been used.', 'token': token})

    if datetime.now() > expires_at:
        return render(request, 'app/reset_password.html',
                      {'error': 'Reset link has expired. Please request a new one.', 'token': token})

    if request.method == 'POST':
        if not RateLimiter.check_limit(request, 'reset_pw', max_requests=5, window=300):
            return render(request, 'app/reset_password.html',
                          {'error': 'Too many attempts.', 'token': token, 'username': username})

        password = request.POST.get('password', '')
        confirm  = request.POST.get('confirm', '')

        if len(password) < 8:
            return render(request, 'app/reset_password.html',
                          {'error': 'Password must be at least 8 characters.', 'token': token, 'username': username})
        if password != confirm:
            return render(request, 'app/reset_password.html',
                          {'error': 'Passwords do not match.', 'token': token, 'username': username})

        new_hash = _hash_password(password)
        with get_db_cursor() as cur:
            # Increment session_version → invalidates all existing sessions
            cur.execute("""
                UPDATE users
                SET password_hash=%s,
                    session_version = IFNULL(session_version, 1) + 1
                WHERE id=%s
            """, [new_hash, user_id])
            cur.execute("UPDATE password_resets SET used=1 WHERE token=%s", [token])
            connection.commit()

        # Clear cached session version so next request re-reads from DB
        cache.delete(f'session_ver_{user_id}')
        cache.delete(f'user_status_{user_id}')

        _log_email(
            email,
            'XeusAI — Password Changed Successfully',
            f"Hello {username},\n\n"
            f"Your password has been changed successfully.\n"
            f"All previous sessions have been logged out.\n\n"
            f"If you did not make this change, contact support immediately.\n\n"
            "— XeusAI Team"
        )
        return render(request, 'app/reset_password.html', {'success': True})

    return render(request, 'app/reset_password.html', {'token': token, 'username': username})

# ─────────────────────────────────────────────────────────────────
# ROUTER: "/" handles both subdomains
# ─────────────────────────────────────────────────────────────────

def index_view(request):
    user_id = request.session.get('user_id')
    if user_id:
        # Check subscription status — only redirect active users to search
        status_key = f'user_status_{user_id}'
        user_status = cache.get(status_key)
        if user_status is None:
            try:
                with get_db_cursor() as cur:
                    cur.execute("SELECT subscription_status FROM users WHERE id=%s", [user_id])
                    row = cur.fetchone()
                user_status = row[0] if row else 'expired'
                cache.set(status_key, user_status, timeout=300)
            except Exception:
                user_status = 'expired'
        if user_status == 'active':
            return app_search_view(request)
    # Not active or no session: show plans page so they can subscribe / renew
    return plans_view(request)

# ─────────────────────────────────────────────────────────────────
# APP SITE VIEWS  (app.XeusAI.com)
# ─────────────────────────────────────────────────────────────────

def app_login_view(request):
    ensure_schema()
    ensure_session_version_column()
    if request.session.get('user_id'):
        return redirect('/')

    if request.method == 'POST':
        if not RateLimiter.check_limit(request, 'app_login', max_requests=10, window=60):
            return render(request, 'app/login.html', {'error': 'محاولات كثيرة، انتظر قليلاً'})

        identifier = request.POST.get('identifier', '').strip().lower()
        password   = request.POST.get('password', '')

        with get_db_cursor() as cur:
            cur.execute("""
                SELECT id, username, email, password_hash, subscription_status,
                       IFNULL(session_version, 1)
                FROM users WHERE username=%s OR email=%s
            """, [identifier, identifier])
            row = cur.fetchone()

        if not row or not _verify_password(password, row[3]):
            return render(request, 'app/login.html', {'error': 'بيانات الدخول غير صحيحة'})

        request.session['user_id']         = row[0]
        request.session['username']        = row[1]
        request.session['user_email']      = row[2]
        request.session['session_version'] = row[5]
        request.session.set_expiry(86400 * 30)
        threading.Thread(
            target=send_login_notification_email,
            args=(row[2], row[1]),
            daemon=True
        ).start()
        if row[4] != 'active':
            # Expired / inactive: redirect to subscription page to renew
            sub_site = getattr(settings, 'SITE_URL', '').rstrip('/')
            return redirect(sub_site + '/' if sub_site else '/')
        return redirect('/search/')

    return render(request, 'app/login.html')

def app_logout_view(request):
    request.session.flush()
    return redirect('/login/')

@app_required
def app_search_view(request):
    ensure_schema()
    ensure_tour_column()
    user_id = request.session['user_id']
    mgmt_active = _is_management_active(request)

    with get_db_cursor() as cur:
        cur.execute("""
            SELECT u.username, p.name_ar, p.max_products, u.subscription_end,
                   COALESCE(u.tour_shown, 0)
            FROM users u LEFT JOIN plans p ON p.id = u.plan_id
            WHERE u.id=%s
        """, [user_id])
        row = cur.fetchone()
        cur.execute("SELECT COUNT(*) FROM products WHERE user_id=%s", [user_id])
        product_count = cur.fetchone()[0]

    user_info = {
        'username': row[0] if row else '',
        'plan_name': row[1] if row else '',
        'max_products': row[2] if row else 0,
        'sub_end': row[3].strftime('%Y-%m-%d') if row and row[3] else '',
        'product_count': product_count,
    }
    show_tour = (row[4] == 0) if row else False

    male_models   = getattr(settings, 'MALE_MODEL_IMAGES',   [])
    female_models = getattr(settings, 'FEMALE_MODEL_IMAGES', [])

    return render(request, 'pages/search.html', {
        'user': user_info,
        'mgmt_active': mgmt_active,
        'mgmt_until': int(request.session.get('mgmt_until', 0)),
        'show_tour': show_tour,
        'male_models':   male_models,
        'female_models': female_models,
    })

@app_required
def app_result_view(request):
    user_id = request.session['user_id']
    barcode = request.GET.get('barcode', '').strip()
    if not barcode:
        return redirect('/')

    with get_db_cursor() as cur:
        cur.execute("""
            SELECT id, user_id, barcode, name, name_en, price, description, description_en,
                   image_url, category, product_code, type_gender, is_children,
                   IFNULL(video_male,''), IFNULL(video_female,''), IFNULL(video_children,'')
            FROM products WHERE barcode=%s AND user_id=%s
        """, [barcode, user_id])
        row = cur.fetchone()

    if not row:
        return render(request, 'pages/result.html', {'found': False, 'barcode': barcode})

    raw_gender = row[11] or ''
    product = {
        'id': row[0], 'user_id': row[1], 'barcode': row[2],
        'name': row[3], 'name_en': row[4] or '',
        'price': safe_float(row[5]),
        'description': row[6] or '', 'description_en': row[7] or '',
        'image_url': row[8], 'category': row[9] or 'tops',
        'product_code': row[10] or '',
        'type_gender': raw_gender, 'is_children': row[12] or 0,
        'video_male': row[13], 'video_female': row[14],
        'video_children': row[15],
        'gender_type': 'multi' if not raw_gender or raw_gender == 'both' else raw_gender,
    }
    return render(request, 'pages/result.html', {'found': True, 'product': product})

# ─────────────────────────────────────────────────────────────────
# PRODUCT MANAGEMENT API
# ─────────────────────────────────────────────────────────────────

@require_GET
def api_product_search_view(request):
    """Search products. On app subdomain: scoped to session user."""
    barcode = request.GET.get('barcode', '').strip()
    if not barcode:
        return JsonResponse({'found': False})

    user_id = request.session.get('user_id')

    with get_db_cursor() as cur:
        if user_id:
            cur.execute("""
                SELECT id, barcode, name, name_en, price, description, image_url,
                       video_male, video_female, video_children
                FROM products WHERE barcode=%s AND user_id=%s
            """, [barcode, user_id])
        else:
            return JsonResponse({'found': False})
        row = cur.fetchone()

    if not row:
        return JsonResponse({'found': False})
    return JsonResponse({
        'found': True, 'id': row[0], 'barcode': row[1],
        'name': row[2], 'name_en': row[3] or '',
        'price': safe_float(row[4]), 'description': row[5] or '',
        'image_url': row[6],
        'video_male': row[7] or '', 'video_female': row[8] or '',
        'video_children': row[9] or '',
    })

@require_POST
def api_tour_done_view(request):
    user_id = request.session.get('user_id')
    if not user_id:
        return JsonResponse({'ok': False}, status=401)
    try:
        with get_db_cursor() as cur:
            cur.execute("UPDATE users SET tour_shown=1 WHERE id=%s", [user_id])
            connection.commit()
    except Exception:
        pass
    return JsonResponse({'ok': True})

@require_POST
def api_activate_management_view(request):
    """Toggle management mode — correct password activates OR deactivates."""
    if not request.session.get('user_id'):
        return JsonResponse({'error': 'Not logged in'}, status=401)

    if not RateLimiter.check_limit(request, 'mgmt_activate', max_requests=10, window=300):
        return JsonResponse({'error': 'Too many attempts'}, status=429)

    try:
        body     = json.loads(request.body)
        password = body.get('password', '')
    except Exception:
        return JsonResponse({'error': 'Invalid request'}, status=400)

    user_id = request.session['user_id']
    with get_db_cursor() as cur:
        cur.execute("SELECT password_hash FROM users WHERE id=%s", [user_id])
        row = cur.fetchone()

    if not row or not _verify_password(password, row[0]):
        return JsonResponse({'error': 'wrong_password'}, status=403)

    if _is_management_active(request):
        request.session.pop('mgmt_active', None)
        request.session.pop('mgmt_until', None)
        return JsonResponse({'success': True, 'active': False})
    else:
        mgmt_until = int(time.time()) + 1800
        request.session['mgmt_active'] = True
        request.session['mgmt_until']  = mgmt_until
        return JsonResponse({'success': True, 'active': True, 'until': mgmt_until})

@require_POST
def api_deactivate_management_view(request):
    request.session.pop('mgmt_active', None)
    request.session.pop('mgmt_until', None)
    return JsonResponse({'success': True})

@management_required
@require_POST
def api_add_product_view(request):
    """Add a new product (management mode). Auto-generates AI try-on video(s)."""
    ensure_product_code_column()
    ensure_product_type_columns()

    user_id = request.session['user_id']

    with get_db_cursor() as cur:
        cur.execute("""
            SELECT u.email, u.username, p.max_products
            FROM users u LEFT JOIN plans p ON p.id = u.plan_id
            WHERE u.id=%s
        """, [user_id])
        urow = cur.fetchone()
        max_products = urow[2] if urow else 0
        cur.execute("SELECT COUNT(*) FROM products WHERE user_id=%s", [user_id])
        current_count = cur.fetchone()[0]

    if current_count >= max_products:
        return JsonResponse({
            'error': f'Product limit reached ({max_products}). Please upgrade your plan.'
        }, status=403)

    barcode        = request.POST.get('barcode', '').strip()
    name           = request.POST.get('name', '').strip()
    name_en        = request.POST.get('name_en', '').strip()
    price          = request.POST.get('price', '0').strip()
    description    = request.POST.get('description', '').strip()
    description_en = request.POST.get('description_en', '').strip()
    category       = request.POST.get('category', 'tops').strip()
    type_gender    = request.POST.get('type_gender', '').strip()
    product_code   = request.POST.get('product_code', '').strip()

    if not barcode or not name:
        return JsonResponse({'error': 'Barcode and name are required.'}, status=400)

    front_file = request.FILES.get('front_image') or request.FILES.get('image')
    if not front_file:
        return JsonResponse({'error': 'Front image is required.'}, status=400)

    is_valid, err_msg = validate_image_file(front_file)
    if not is_valid:
        return JsonResponse({'error': err_msg}, status=400)

    front_file.seek(0)
    front_url = handle_uploaded_image(front_file)

    back_url = None
    back_file = request.FILES.get('back_image')
    if back_file:
        bv, _ = validate_image_file(back_file)
        if bv:
            back_file.seek(0)
            back_url = handle_uploaded_image(back_file)

    image_url = front_url  # image_url mirrors front_image for display

    try:
        with get_db_cursor() as cur:
            cur.execute("""
                INSERT INTO products
                  (user_id, barcode, name, name_en, price, description, description_en,
                   image_url, front_image, back_image, category, product_code, type_gender, is_children)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,0)
            """, [user_id, barcode, name, name_en, safe_float(price),
                  description, description_en, image_url, front_url, back_url,
                  category, product_code, type_gender])
            connection.commit()
            cur.execute("SELECT LAST_INSERT_ID()")
            product_id = cur.fetchone()[0]
    except Exception as e:
        err = str(e).lower()
        if 'duplicate' in err or '1062' in err:
            return JsonResponse({'error': 'Barcode already exists.'}, status=409)
        logger.error(f"Add product error: {e}")
        return JsonResponse({'error': 'Error saving product.'}, status=500)

    # Quota warning when 5 slots remaining
    remaining = max_products - (current_count + 1)
    if 0 < remaining <= 5 and urow:
        threading.Thread(
            target=send_quota_warning_email,
            args=(urow[0], urow[1], remaining, max_products),
            daemon=True
        ).start()

    return JsonResponse({'success': True, 'product_id': product_id})

@require_GET
def api_get_product_view(request):
    """Return product data for the edit modal. Scoped to session user."""
    if not request.session.get('user_id'):
        return JsonResponse({'error': 'Unauthorized'}, status=401)
    if not _is_management_active(request):
        return JsonResponse({'error': 'Management mode required'}, status=403)

    barcode = request.GET.get('barcode', '').strip()
    user_id = request.session['user_id']
    if not barcode:
        return JsonResponse({'found': False})

    ensure_product_code_column()
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT id, barcode, name, name_en, price, description, description_en,
                   image_url, category, product_code, type_gender, is_children,
                   IFNULL(video_male,''), IFNULL(video_female,''), IFNULL(video_children,''),
                   IFNULL(front_image,''), IFNULL(back_image,'')
            FROM products WHERE barcode=%s AND user_id=%s
        """, [barcode, user_id])
        row = cur.fetchone()

    if not row:
        return JsonResponse({'found': False})

    return JsonResponse({
        'found': True,
        'id': row[0], 'barcode': row[1], 'name': row[2], 'name_en': row[3] or '',
        'price': safe_float(row[4]), 'description': row[5] or '',
        'description_en': row[6] or '', 'image_url': row[7],
        'category': row[8] or 'tops', 'product_code': row[9] or '',
        'type_gender': row[10] or '', 'is_children': bool(row[11]),
        'video_male': row[12], 'video_female': row[13], 'video_children': row[14],
        'front_image': row[15], 'back_image': row[16],
    })

@management_required
@require_POST
def api_update_product_view(request, product_id):
    """Update a product. Verifies ownership."""
    user_id = request.session['user_id']
    ensure_product_code_column()

    with get_db_cursor() as cur:
        cur.execute("SELECT id, image_url, front_image, back_image FROM products WHERE id=%s AND user_id=%s",
                    [product_id, user_id])
        existing = cur.fetchone()

    if not existing:
        return JsonResponse({'error': 'Product not found'}, status=404)

    barcode      = request.POST.get('barcode', '').strip()
    name         = request.POST.get('name', '').strip()
    name_en      = request.POST.get('name_en', '').strip()
    price        = request.POST.get('price', '0').strip()
    description  = request.POST.get('description', '').strip()
    description_en = request.POST.get('description_en', '').strip()
    category     = request.POST.get('category', 'tops').strip()
    type_gender  = request.POST.get('type_gender', '').strip()
    is_children  = 1 if request.POST.get('is_children') else 0
    product_code = request.POST.get('product_code', '').strip()

    front_url = existing[2] or existing[1]  # existing front_image or image_url
    back_url  = existing[3]

    front_file = request.FILES.get('front_image') or request.FILES.get('image')
    if front_file:
        fv, _ = validate_image_file(front_file)
        if fv:
            front_file.seek(0)
            front_url = handle_uploaded_image(front_file)

    back_file = request.FILES.get('back_image')
    if back_file:
        bv, _ = validate_image_file(back_file)
        if bv:
            back_file.seek(0)
            back_url = handle_uploaded_image(back_file)

    image_url = front_url  # keep image_url in sync with front_image

    try:
        with get_db_cursor() as cur:
            cur.execute("""
                UPDATE products SET
                    barcode=%s, name=%s, name_en=%s, price=%s,
                    description=%s, description_en=%s, image_url=%s,
                    front_image=%s, back_image=%s,
                    category=%s, product_code=%s, type_gender=%s, is_children=%s
                WHERE id=%s AND user_id=%s
            """, [barcode, name, name_en, safe_float(price),
                  description, description_en, image_url, front_url, back_url,
                  category, product_code, type_gender, is_children, product_id, user_id])
            connection.commit()
    except Exception as e:
        err = str(e).lower()
        if 'duplicate' in err or '1062' in err:
            return JsonResponse({'error': 'الباركود موجود مسبقاً'}, status=409)
        return JsonResponse({'error': 'خطأ في التحديث'}, status=500)

    return JsonResponse({'success': True})

@management_required
@require_POST
def api_delete_product_view(request, product_id):
    """Delete a product. Verifies ownership."""
    user_id = request.session['user_id']
    with get_db_cursor() as cur:
        cur.execute("SELECT id FROM products WHERE id=%s AND user_id=%s", [product_id, user_id])
        if not cur.fetchone():
            return JsonResponse({'error': 'Product not found'}, status=404)
        cur.execute("DELETE FROM products WHERE id=%s AND user_id=%s", [product_id, user_id])
        connection.commit()
    CacheService.invalidate_product_cache(product_id)
    return JsonResponse({'success': True})

@management_required
@require_POST
def api_generate_product_view(request):
    """Trigger AI generation. Accepts a 'jobs' array for multi-target generation."""
    try:
        body = json.loads(request.body)
    except Exception:
        return JsonResponse({'error': 'Invalid request'}, status=400)

    product_id = body.get('product_id')
    category   = body.get('category', 'tops')

    # Support array of jobs (new) or single job (legacy)
    jobs = body.get('jobs')
    if not jobs:
        model_url  = body.get('model_url', '') or ''
        target_col = body.get('target_col', 'video_male')
        if target_col not in ('video_male', 'video_female'):
            target_col = 'video_male'
        jobs = [{'model_url': model_url, 'target_col': target_col}]

    user_id = request.session['user_id']
    with get_db_cursor() as cur:
        cur.execute("SELECT id, image_url, front_image FROM products WHERE id=%s AND user_id=%s",
                    [product_id, user_id])
        row = cur.fetchone()
    if not row:
        return JsonResponse({'error': 'Product not found'}, status=404)

    # Prefer front_image as garment source; fall back to legacy image_url
    image_url  = row[2] if row[2] else row[1]
    total_jobs = len(jobs)

    # Collect valid columns and clear them before generation starts
    # so the status poller doesn't mistake the old URL for a new result
    valid_cols = []
    for job in jobs:
        col = job.get('target_col', 'video_male')
        if col not in ('video_male', 'video_female'):
            col = 'video_male'
        if col not in valid_cols:
            valid_cols.append(col)

    if valid_cols:
        set_clause = ', '.join(f"{c}=NULL" for c in valid_cols)
        with get_db_cursor() as cur:
            cur.execute(f"UPDATE products SET {set_clause} WHERE id=%s AND user_id=%s",
                        [product_id, user_id])
            connection.commit()

    cache.set(f'gen_total_{product_id}',  total_jobs, timeout=7200)
    cache.set(f'gen_status_{product_id}', {'status': 'generating', 'done': 0, 'total': total_jobs}, timeout=7200)

    for job in jobs:
        j_model  = (job.get('model_url') or '').strip()
        j_col    = job.get('target_col', 'video_male')
        if j_col not in ('video_male', 'video_female'):
            j_col = 'video_male'
        if j_model:
            threading.Thread(
                target=generate_tryon_video,
                args=(product_id, image_url, j_model, j_col, category),
                daemon=True,
            ).start()
        else:
            threading.Thread(
                target=generate_image_to_video,
                args=(product_id, image_url, j_col),
                daemon=True,
            ).start()

    return JsonResponse({'success': True, 'product_id': product_id})


@management_required
@require_POST
def api_clear_video_view(request, product_id):
    """Clear a generated video URL from a product."""
    try:
        body       = json.loads(request.body)
        target_col = body.get('target_col', 'video_male')
    except Exception:
        target_col = 'video_male'

    if target_col not in ('video_male', 'video_female'):
        return JsonResponse({'error': 'Invalid column'}, status=400)

    user_id = request.session['user_id']
    with get_db_cursor() as cur:
        cur.execute(f"UPDATE products SET {target_col}=NULL WHERE id=%s AND user_id=%s",
                    [product_id, user_id])
        connection.commit()

    CacheService.invalidate_product_cache(product_id)
    return JsonResponse({'success': True})


@require_GET
def generation_status_view(request, product_id):
    cached = cache.get(f'gen_status_{product_id}')

    video_male = video_female = ''
    try:
        with get_db_cursor() as cur:
            cur.execute("SELECT video_male, video_female FROM products WHERE id=%s", [product_id])
            row = cur.fetchone()
            if row:
                video_male   = row[0] or ''
                video_female = row[1] or ''
    except Exception:
        pass

    # While cache says "generating", always report generating regardless of DB state.
    # This prevents a stale DB value from being mistaken for the new result.
    if cached:
        status = cached.get('status', 'generating')
        if status == 'generating':
            return JsonResponse({'status': 'generating', 'done': cached.get('done', 0),
                                 'total': cached.get('total', 1),
                                 'video_male': '', 'video_female': ''})
        return JsonResponse({**cached, 'video_male': video_male, 'video_female': video_female})

    if video_male or video_female:
        done  = sum(1 for v in [video_male, video_female] if v)
        total = max(done, 1)
        return JsonResponse({'status': 'done', 'done': done, 'total': total,
                             'video_male': video_male, 'video_female': video_female})
    return JsonResponse({'status': 'not_started', 'video_male': '', 'video_female': ''})

# ─────────────────────────────────────────────────────────────────
# BACKGROUND GENERATION
# ─────────────────────────────────────────────────────────────────

def _inc_gen_done(product_id):
    """Increment done counter in gen_status cache (best-effort, no lock needed for display)."""
    try:
        status = cache.get(f'gen_status_{product_id}') or {}
        total  = cache.get(f'gen_total_{product_id}', 1)
        done   = status.get('done', 0) + 1
        cache.set(f'gen_status_{product_id}',
                  {'status': 'done' if done >= total else 'generating', 'done': done, 'total': total},
                  timeout=7200)
    except Exception:
        pass



def _poll_tryon(task_id, product_id, label='tryon', polls=40, interval=5):
    """Poll FASHN task until a result URL appears or failure. Returns url or None."""
    result_url = None
    for _ in range(polls):
        time.sleep(interval)
        status, result_url, poll_err = FashnService.get_task_status(task_id)
        if result_url:
            return result_url
        if status in ('failed', 'error'):
            logger.error(f"generate_tryon_video: {label} poll failed product={product_id}: {poll_err}")
            return None
    logger.error(f"generate_tryon_video: {label} timed out product={product_id}")
    return None


def generate_tryon_video(product_id, garment_url, model_url, target_col, category='tops'):
    """Step 1: tryon → result image. Step 2: image-to-video. Falls back to image on failure."""
    if target_col not in ('video_male', 'video_female'):
        target_col = 'video_male'
    close_old_connections()
    try:
        # ── Step 1: Tryon ──────────────────────────────────────────────
        task_id, err = FashnService.create_tryon_task(model_url, garment_url, category)
        if not task_id:
            logger.error(f"generate_tryon_video: tryon failed product={product_id}: {err}")
            _inc_gen_done(product_id)
            return

        tryon_url = _poll_tryon(task_id, product_id)
        if not tryon_url:
            _inc_gen_done(product_id)
            return

        # ── Step 2: image-to-video ─────────────────────────────────────
        final_url = tryon_url
        vid_task_id, vid_err = FashnService.create_image_to_video_task(tryon_url)
        if vid_task_id:
            for _ in range(60):
                time.sleep(5)
                vstatus, video_url, _ = FashnService.get_task_status(vid_task_id)
                if video_url:
                    final_url = video_url
                    break
                if vstatus in ('failed', 'error'):
                    logger.warning(f"generate_tryon_video: video step failed product={product_id}, saving image fallback")
                    break
        else:
            logger.warning(f"generate_tryon_video: video task not created product={product_id}: {vid_err}, saving image fallback")

        with get_db_cursor() as cur:
            cur.execute(f"UPDATE products SET {target_col}=%s WHERE id=%s", [final_url, product_id])
            connection.commit()

    except Exception as e:
        logger.error(f"generate_tryon_video error product={product_id}: {e}")
    finally:
        _inc_gen_done(product_id)
        close_old_connections()


def generate_image_to_video(product_id, image_url, target_col='video_male'):
    close_old_connections()
    if target_col not in ('video_male', 'video_female', 'video_children'):
        target_col = 'video_male'
    time.sleep(1)
    try:
        if image_url and not image_url.startswith(('http://', 'https://')):
            api_image = image_to_base64(image_url) or image_url
        else:
            api_image = image_url
        vid_task_id, err = FashnService.create_image_to_video_task(api_image)
        if not vid_task_id:
            logger.error(f"generate_image_to_video task failed product={product_id}: {err}")
            return
        video_url = None
        for _ in range(60):
            time.sleep(5)
            vstatus, video_url, _ = FashnService.get_task_status(vid_task_id)
            if video_url:
                break
            if vstatus in ('failed', 'error'):
                break
        if video_url:
            with get_db_cursor() as cur:
                cur.execute(f"UPDATE products SET {target_col}=%s WHERE id=%s", [video_url, product_id])
                connection.commit()
    except Exception as e:
        logger.error(f"generate_image_to_video error {product_id}: {e}")
    finally:
        _inc_gen_done(product_id)
        close_old_connections()

def generate_video_background(product_id, model_id, image_url):
    try:
        close_old_connections()
        vid_task_id, err = FashnService.create_image_to_video_task(image_url)
        if not vid_task_id:
            cache.delete(f'video_gen_{product_id}_{model_id}')
            return
        for _ in range(80):
            time.sleep(3)
            vstatus, video_url, _ = FashnService.get_task_status(vid_task_id)
            if video_url:
                CacheService.set_tryon_cache(product_id, model_id, video_url)
                cache.delete(f'video_gen_{product_id}_{model_id}')
                return
            if vstatus == 'failed':
                break
        cache.delete(f'video_gen_{product_id}_{model_id}')
    except Exception as e:
        logger.error(f"Video bg error {product_id}/{model_id}: {e}")
        cache.delete(f'video_gen_{product_id}_{model_id}')
    finally:
        close_old_connections()


# ─────────────────────────────────────────────────────────────────
# XEUS ADMIN PANEL
# ─────────────────────────────────────────────────────────────────

_XADMIN_USER = 'relon'
_XADMIN_PASS = _hash_password('Kh@ledz008')


def _admin_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.session.get('xeus_admin'):
            return redirect('/xeus-admin/login/')
        return view_func(request, *args, **kwargs)
    return wrapper


def xadmin_login_view(request):
    if request.session.get('xeus_admin'):
        return redirect('/xeus-admin/')
    error = None
    if request.method == 'POST':
        u = request.POST.get('username', '').strip()
        p = request.POST.get('password', '')
        if u == _XADMIN_USER and _hash_password(p) == _XADMIN_PASS:
            request.session['xeus_admin'] = True
            request.session.set_expiry(3600 * 8)
            return redirect('/xeus-admin/')
        error = 'بيانات الدخول خاطئة'
    return render(request, 'xeus_admin/login.html', {'error': error})


def xadmin_logout_view(request):
    request.session.pop('xeus_admin', None)
    return redirect('/xeus-admin/login/')


@_admin_required
def xadmin_dashboard_view(request):
    ensure_schema()
    with get_db_cursor() as cur:
        cur.execute("SELECT COALESCE(SUM(amount),0) FROM subscriptions WHERE status='paid'")
        total_revenue = float(cur.fetchone()[0])
        cur.execute("""
            SELECT COALESCE(SUM(amount),0) FROM subscriptions
            WHERE status='paid' AND MONTH(created_at)=MONTH(NOW()) AND YEAR(created_at)=YEAR(NOW())
        """)
        monthly_revenue = float(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM users")
        total_users = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM users WHERE subscription_status='active'")
        active_users = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM products")
        total_products = cur.fetchone()[0]
        cur.execute("""
            SELECT s.id, u.username, u.email, COALESCE(p.name_ar,'-'),
                   s.amount, s.status, s.billing_cycle, s.created_at
            FROM subscriptions s
            JOIN users u ON s.user_id=u.id
            LEFT JOIN plans p ON s.plan_id=p.id
            ORDER BY s.created_at DESC LIMIT 8
        """)
        recent_subs = [
            {'id': r[0], 'username': r[1], 'email': r[2], 'plan': r[3],
             'amount': r[4], 'status': r[5], 'cycle': r[6], 'date': r[7]}
            for r in cur.fetchall()
        ]
        cur.execute("""
            SELECT u.id, u.username, u.email, u.subscription_status, u.billing_cycle,
                   COALESCE(p.name_ar,'-'), u.subscription_end, u.created_at,
                   (SELECT COUNT(*) FROM products pr WHERE pr.user_id=u.id)
            FROM users u
            LEFT JOIN plans p ON u.plan_id=p.id
            ORDER BY u.created_at DESC
        """)
        users = [
            {'id': r[0], 'username': r[1], 'email': r[2], 'status': r[3],
             'cycle': r[4], 'plan': r[5], 'sub_end': r[6], 'created': r[7], 'pcount': r[8]}
            for r in cur.fetchall()
        ]
    return render(request, 'xeus_admin/dashboard.html', {
        'total_revenue': total_revenue,
        'monthly_revenue': monthly_revenue,
        'total_users': total_users,
        'active_users': active_users,
        'total_products': total_products,
        'recent_subs': recent_subs,
        'users': users,
    })


@_admin_required
def xadmin_user_detail_view(request, user_id):
    ensure_schema()
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT u.id, u.username, u.email, u.subscription_status, u.billing_cycle,
                   COALESCE(p.name_ar,'-'), COALESCE(p.name_en,'-'),
                   u.subscription_start, u.subscription_end, u.created_at, COALESCE(u.plan_id,0)
            FROM users u
            LEFT JOIN plans p ON u.plan_id=p.id
            WHERE u.id=%s
        """, [user_id])
        row = cur.fetchone()
        if not row:
            return redirect('/xeus-admin/')
        user = {
            'id': row[0], 'username': row[1], 'email': row[2], 'status': row[3],
            'cycle': row[4], 'plan_ar': row[5], 'plan_en': row[6],
            'sub_start': row[7], 'sub_end': row[8], 'created': row[9], 'plan_id': row[10],
        }
        cur.execute("""
            SELECT id, name, barcode, category, created_at,
                   (video_male IS NOT NULL AND video_male != ''),
                   (video_female IS NOT NULL AND video_female != '')
            FROM products WHERE user_id=%s ORDER BY created_at DESC
        """, [user_id])
        products = [
            {'id': r[0], 'name': r[1], 'barcode': r[2], 'category': r[3],
             'created': r[4], 'has_male': bool(r[5]), 'has_female': bool(r[6])}
            for r in cur.fetchall()
        ]
        cur.execute("""
            SELECT s.id, COALESCE(p.name_ar,'-'), s.amount, s.billing_cycle,
                   s.status, s.created_at, s.expires_at
            FROM subscriptions s
            LEFT JOIN plans p ON s.plan_id=p.id
            WHERE s.user_id=%s ORDER BY s.created_at DESC
        """, [user_id])
        sub_history = [
            {'id': r[0], 'plan': r[1], 'amount': r[2], 'cycle': r[3],
             'status': r[4], 'date': r[5], 'expires': r[6]}
            for r in cur.fetchall()
        ]
        cur.execute("SELECT id, name_ar, price_monthly FROM plans WHERE is_active=1 ORDER BY sort_order")
        plans = [{'id': r[0], 'name': r[1], 'price': float(r[2])} for r in cur.fetchall()]
    return render(request, 'xeus_admin/user_detail.html', {
        'u': user, 'products': products, 'sub_history': sub_history, 'plans': plans,
    })


@require_POST
@_admin_required
def xadmin_change_password_view(request, user_id):
    pw = request.POST.get('password', '').strip()
    if len(pw) < 6:
        return JsonResponse({'error': 'كلمة المرور قصيرة جداً'}, status=400)
    new_hash = _hash_password(pw)
    with get_db_cursor() as cur:
        cur.execute("""
            UPDATE users SET password_hash=%s,
            session_version=IFNULL(session_version,1)+1 WHERE id=%s
        """, [new_hash, user_id])
        connection.commit()
    cache.delete(f'session_ver_{user_id}')
    return JsonResponse({'success': True})


@require_POST
@_admin_required
def xadmin_set_subscription_view(request, user_id):
    status = request.POST.get('status', '')
    if status not in ('active', 'expired', 'cancelled', 'trial'):
        return JsonResponse({'error': 'Invalid status'}, status=400)
    with get_db_cursor() as cur:
        if status == 'active':
            try:
                days = max(1, int(request.POST.get('days', 30)))
            except ValueError:
                days = 30
            new_end = datetime.now() + timedelta(days=days)
            cur.execute("""
                UPDATE users SET subscription_status=%s,
                subscription_start=NOW(), subscription_end=%s WHERE id=%s
            """, [status, new_end, user_id])
        else:
            cur.execute("UPDATE users SET subscription_status=%s WHERE id=%s", [status, user_id])
        connection.commit()
    cache.delete(f'user_status_{user_id}')
    return JsonResponse({'success': True})


@require_POST
@_admin_required
def xadmin_change_plan_view(request, user_id):
    plan_id = request.POST.get('plan_id', '').strip()
    if not plan_id:
        return JsonResponse({'error': 'Plan required'}, status=400)
    with get_db_cursor() as cur:
        cur.execute("UPDATE users SET plan_id=%s WHERE id=%s", [plan_id, user_id])
        connection.commit()
    return JsonResponse({'success': True})


@require_POST
@_admin_required
def xadmin_delete_product_view(request, product_id):
    with get_db_cursor() as cur:
        cur.execute("DELETE FROM products WHERE id=%s", [product_id])
        connection.commit()
    return JsonResponse({'success': True})


@require_POST
@_admin_required
def xadmin_delete_user_view(request, user_id):
    with get_db_cursor() as cur:
        cur.execute("DELETE FROM products WHERE user_id=%s", [user_id])
        cur.execute("DELETE FROM subscriptions WHERE user_id=%s", [user_id])
        cur.execute("DELETE FROM users WHERE id=%s", [user_id])
        connection.commit()
    return JsonResponse({'success': True})
