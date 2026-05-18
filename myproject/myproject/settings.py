from pathlib import Path
import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(DEBUG=(bool, False))
environ.Env.read_env(BASE_DIR / '.env')

DEBUG      = env('DEBUG')
SECRET_KEY = env('SECRET_KEY')
ALLOWED_HOSTS = env.list('ALLOWED_HOSTS')

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'myapp.middleware.SubdomainMiddleware',
]

ROOT_URLCONF = 'myproject.urls'

INSTALLED_APPS = [
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.staticfiles',
    'myapp',
]

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.csrf',
                'django.template.context_processors.request',
            ],
        },
    },
]

WSGI_APPLICATION = 'myproject.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE':   'django.db.backends.mysql',
        'NAME':     env('DB_NAME'),
        'USER':     env('DB_USER'),
        'PASSWORD': env('DB_PASSWORD'),
        'HOST':     env('DB_HOST'),
        'PORT':     env('DB_PORT'),
        'OPTIONS':  {'charset': 'utf8mb4'},
    }
}

SESSION_ENGINE = 'django.contrib.sessions.backends.db'
SESSION_COOKIE_AGE     = 86400 * 30   # 30 days
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    }
}

# ── Static & Media ─────────────────────────────────────────────
LANGUAGE_CODE = 'en-us'
TIME_ZONE     = 'Asia/Riyadh'
USE_I18N = True
USE_TZ   = True

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

STATIC_URL  = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
    'default':     {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
}

FORMS_URLFIELD_ASSUME_HTTPS = True

MEDIA_URL  = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# ── External Services ──────────────────────────────────────────
FASHN_API_KEY          = env('FASHN_API_KEY')
FASHN_BASE_URL         = env('FASHN_BASE_URL', default='https://api.fashn.ai')
SITE_URL               = env('SITE_URL', default='https://xeusai.com')
APP_URL                = env('APP_URL', default='https://xeusai.com')
MALE_MODEL_IMAGE_URL   = env('MALE_MODEL_IMAGE_URL', default=env('FASHN_MODEL_IMAGE', default=''))
FEMALE_MODEL_IMAGE_URL = env('FEMALE_MODEL_IMAGE_URL', default=env('FASHN_MODEL_IMAGE', default=''))

MALE_MODEL_IMAGES = [m for m in [
    env('MALE_MODEL_IMAGE_URL',  default=env('FASHN_MODEL_IMAGE', default='')),
    env('MALE_MODEL_2_URL',      default='https://www.image2url.com/r2/default/images/1778891157980-41ef1f9b-f9b1-4b6d-9fbc-426c0bb499cc.jpg'),
    env('MALE_MODEL_3_URL',      default='https://www.image2url.com/r2/default/images/1778891177041-d6ae770d-5ca5-4dff-aa43-f99b89452cbd.jpg'),
    env('MALE_MODEL_4_URL',      default='https://www.image2url.com/r2/default/images/1779031921063-d20af369-555e-4ed4-ae9a-9869c16735b1.jpg'),
] if m]
FEMALE_MODEL_IMAGES = [m for m in [
    env('FEMALE_MODEL_IMAGE_URL', default=env('FEMALE_MODEL_IMAGE_URL', default='')),
    env('FEMALE_MODEL_2_URL',     default='https://www.image2url.com/r2/default/images/1778890982040-93975d23-4388-4251-a9ab-8a88da6fea5e.jpg'),
    env('FEMALE_MODEL_3_URL',     default='https://www.image2url.com/r2/default/images/1778890381540-b43ae974-603e-4a26-b0a8-502309e633a3.jpeg'),
    env('FEMALE_MODEL_4_URL',     default='https://www.image2url.com/r2/default/images/1778891121893-01415cb2-b9e1-403e-9725-c1a4fefb39de.jpg'),
    env('FEMALE_MODEL_5_URL',     default='https://www.image2url.com/r2/default/images/1779065504575-fa324b70-736d-4d54-9371-22b4eab655e4.jpg'),
] if m]

MOYASAR_SECRET_KEY      = env('MOYASAR_SECRET_KEY', default='')
MOYASAR_PUBLISHABLE_KEY = env('MOYASAR_PUBLISHABLE_KEY', default='')
ALLOW_DUMMY_PAYMENT     = env.bool('ALLOW_DUMMY_PAYMENT', default=False)

# ── Email (SMTP) ───────────────────────────────────────────────
EMAIL_BACKEND       = env('EMAIL_BACKEND', default='django.core.mail.backends.smtp.EmailBackend')
EMAIL_HOST          = env('EMAIL_HOST', default='smtp.gmail.com')
EMAIL_PORT          = env.int('EMAIL_PORT', default=587)
EMAIL_USE_TLS       = env.bool('EMAIL_USE_TLS', default=True)
EMAIL_HOST_USER     = env('EMAIL_HOST_USER',     default='koderfx@gmail.com')
EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD', default='')
DEFAULT_FROM_EMAIL  = env('DEFAULT_FROM_EMAIL',  default='XeusAI <koderfx@gmail.com>')

# ── Security ───────────────────────────────────────────────────
CSRF_TRUSTED_ORIGINS = env.list('CSRF_TRUSTED_ORIGINS', default=[])

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT     = True
    SESSION_COOKIE_SECURE   = True
    CSRF_COOKIE_SECURE      = True
    SECURE_HSTS_SECONDS     = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True

# ── Logging ────────────────────────────────────────────────────
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'loggers': {
        'myapp': {
            'handlers': ['console'],
            'level': 'DEBUG' if DEBUG else 'INFO',
            'propagate': False,
        },
    },
}
