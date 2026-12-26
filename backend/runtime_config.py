"""Explicit environment loading and refreshable, server-only mail settings.

Platform/process variables always win. Local mail values refresh when the
backend/.env file changes, without altering process variables or restarting DB
and session configuration. No secret is included in diagnostics or repr.
"""
import os
from pathlib import Path
from threading import RLock
from dotenv import load_dotenv, dotenv_values

ENV_FILE = Path(__file__).resolve().with_name('.env')
INHERITED_ENV_NAMES = frozenset(os.environ)
LOCAL_FILE_ENABLED = (os.getenv('UNIVOICE_LOAD_DOTENV', 'true').lower() != 'false'
                      and not os.getenv('RAILWAY_PROJECT_ID') and not os.getenv('RAILWAY_ENVIRONMENT_ID'))
if LOCAL_FILE_ENABLED:
    load_dotenv(ENV_FILE, override=False, encoding='utf-8-sig')
_SEEDED = dict(os.environ)
_lock = RLock()
_signature = None
_values = {}


def _local_values():
    global _signature, _values
    if not LOCAL_FILE_ENABLED:
        return {}
    with _lock:
        try:
            stat = ENV_FILE.stat()
            signature = (str(ENV_FILE), stat.st_mtime_ns, stat.st_size)
        except OSError:
            signature = (str(ENV_FILE), None)
        if signature != _signature:
            _values = dotenv_values(ENV_FILE, encoding='utf-8-sig', interpolate=False) if signature[-1] is not None else {}
            _signature = signature
        return dict(_values)


def value(name, default=None):
    current = os.getenv(name)
    # Runtime overrides also support explicit test environments and management
    # commands. Values loaded into os.environ by dotenv are not fresh config.
    if name in INHERITED_ENV_NAMES or current != _SEEDED.get(name):
        return current if current is not None else default
    local = _local_values()
    if name in local:
        return local[name] if local[name] is not None else default
    if LOCAL_FILE_ENABLED and name not in INHERITED_ENV_NAMES:
        return default
    return current if current is not None else default


def source(name):
    if name in INHERITED_ENV_NAMES or os.getenv(name) != _SEEDED.get(name):
        return 'process_environment' if os.getenv(name) is not None else 'unset'
    return 'backend/.env' if name in _local_values() else 'unset'


def mail_values():
    return {name: (value(name) or '').strip() for name in
            ('BREVO_API_KEY', 'BREVO_SENDER_EMAIL', 'BREVO_SENDER_NAME', 'FRONTEND_URL')}


def diagnostics():
    settings = mail_values()
    return {'pid': os.getpid(), 'env_file': str(ENV_FILE), 'local_file_enabled': LOCAL_FILE_ENABLED,
            'sources': {name: source(name) for name in settings},
            'present': {name: bool(content) for name, content in settings.items()},
            'process_value_differs_from_file': {name: name in INHERITED_ENV_NAMES and name in _local_values()
                and os.getenv(name) != _local_values().get(name) for name in settings}}
