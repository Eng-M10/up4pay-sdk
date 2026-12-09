import os

SECRET_KEY = 'up4pay-test-only'
INSTALLED_APPS = [
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'rest_framework',
    'drf_spectacular',
    'up4pay.apps.PaymentsConfig',
]
ROOT_URLCONF = 'tests.urls'
USE_TZ = True
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
if os.environ.get('POSTGRES_DB'):
    DATABASES['default'] = {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ['POSTGRES_DB'],
        'USER': os.environ.get('POSTGRES_USER', 'postgres'),
        'PASSWORD': os.environ.get('POSTGRES_PASSWORD', ''),
        'HOST': os.environ.get('POSTGRES_HOST', 'localhost'),
        'PORT': os.environ.get('POSTGRES_PORT', '5432'),
    }

REST_FRAMEWORK = {'DEFAULT_THROTTLE_RATES': {'payment_api': '1000/min'}}
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'loggers': {'django.request': {'handlers': ['console'], 'propagate': False}},
}
PAYMENTS_ENABLED = False
UP4PAY_BASE_URL = 'https://example.test/api/v1'
UP4PAY_BEARER_TOKEN = ''
UP4PAY_PUBLIC_KEY = ''
UP4PAY_SECRET_KEY = ''
UP4PAY_TIMEOUT = 5
