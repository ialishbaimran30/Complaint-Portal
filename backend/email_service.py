"""Server-only Brevo transactional email over HTTPS; no SMTP fallback."""
import argparse
import json
import os
import time
from uuid import uuid4
import httpx
from runtime_config import mail_values, diagnostics, value
import logging

ENDPOINT = 'https://api.brevo.com/v3/smtp/email'
PROVIDER_CODES = {'permission_denied', 'unauthorized', 'invalid_parameter', 'missing_parameter',
                  'not_enough_credits', 'duplicate_parameter', 'method_not_allowed', 'account_under_validation'}


def provider_code(response):
    try: code = response.json().get('code')
    except (ValueError, AttributeError): return 'unavailable'
    return code if isinstance(code, str) and code in PROVIDER_CODES else 'other'

class EmailDeliveryError(RuntimeError):
    def __init__(self, code, *, retryable=False, uncertain=False, retry_after=60):
        super().__init__(code)
        self.retryable, self.uncertain, self.retry_after = retryable, uncertain, retry_after

def failure_code(error):
    return str(error) if isinstance(error, EmailDeliveryError) else type(error).__name__

def configuration_errors(transport=None):
    settings = mail_values()
    return [key + ' is required' for key in ('BREVO_API_KEY', 'BREVO_SENDER_EMAIL') if not settings[key]]

def configuration():
    return {'transport': 'brevo_https', 'configuration_errors': configuration_errors(),
            'BREVO_API_KEY_present': bool(mail_values()['BREVO_API_KEY']),
            'BREVO_SENDER_EMAIL_present': bool(mail_values()['BREVO_SENDER_EMAIL']),
            'runtime': diagnostics(),
            'public_frontend_url': value('FRONTEND_URL') or value('UNIVOICE_PUBLIC_FRONTEND_URL') or value('FRONTEND_ORIGIN', 'http://localhost:5173')}

def send_email(recipient, subject, body, *, idempotency_key=None):
    settings = mail_values()
    missing = [name for name in ('BREVO_API_KEY', 'BREVO_SENDER_EMAIL') if not settings[name]]
    if missing:
        logging.getLogger(__name__).error('Brevo configuration unavailable: missing=%s runtime=%s', ','.join(missing), json.dumps(diagnostics()))
        raise EmailDeliveryError('brevo_not_configured', retry_after=0)
    key = idempotency_key or str(uuid4())
    payload = {'sender': {'email': settings['BREVO_SENDER_EMAIL'],
                          'name': settings['BREVO_SENDER_NAME'] or 'UniVoice | UET Lahore'},
               'to': [{'email': recipient}], 'subject': subject, 'textContent': body,
               'headers': {'idempotencyKey': key}}
    for attempt in range(3):
        try:
            response = httpx.post(ENDPOINT, headers={'api-key': settings['BREVO_API_KEY'],
                'accept': 'application/json', 'content-type': 'application/json'},
                json=payload, timeout=httpx.Timeout(20, connect=5))
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            if attempt < 2:
                time.sleep(.25 * (attempt + 1))
                continue
            raise EmailDeliveryError('brevo_connection_failed', retryable=True) from None
        except httpx.TimeoutException:
            raise EmailDeliveryError('brevo_timeout_outcome_unknown', uncertain=True) from None
        except httpx.RequestError:
            raise EmailDeliveryError('brevo_transport_outcome_unknown', uncertain=True) from None
        if response.status_code == 201:
            try: message_id = response.json().get('messageId')
            except (ValueError, AttributeError): message_id = None
            if not isinstance(message_id, str) or not message_id:
                raise EmailDeliveryError('brevo_acceptance_missing', uncertain=True)
            return {'transport': 'brevo', 'message_id': message_id}
        logging.getLogger(__name__).warning('Brevo rejected request: http_status=%s provider_code=%s',
                                            response.status_code, provider_code(response))
        if response.status_code == 429:
            try: retry = max(1, min(3600, int(response.headers.get('retry-after', '60'))))
            except ValueError: retry = 60
            if retry <= 2 and attempt < 2:
                time.sleep(retry)
                continue
            raise EmailDeliveryError('brevo_rate_limited', retryable=True, retry_after=retry)
        if response.status_code == 400:
            try: duplicate = response.json().get('code') == 'duplicate_parameter'
            except (ValueError, AttributeError): duplicate = False
            if duplicate: raise EmailDeliveryError('brevo_duplicate_outcome_unknown', uncertain=True)
        raise EmailDeliveryError(f'brevo_http_{response.status_code}', uncertain=response.status_code >= 500)


def check_provider():
    """Read-only provider diagnostics. Never return account/recipient/secret data."""
    settings = mail_values()
    if configuration_errors():
        return {'configuration_errors': configuration_errors()}
    result = {}
    headers = {'api-key': settings['BREVO_API_KEY'], 'accept': 'application/json'}
    for label, path in [('authentication', 'account'), ('sender', 'senders')]:
        try:
            response = httpx.get('https://api.brevo.com/v3/' + path, headers=headers,
                                 timeout=httpx.Timeout(15, connect=5))
            item = {'http_status': response.status_code}
            if response.status_code == 200:
                if label == 'authentication': item['verified'] = True
                else:
                    senders = response.json().get('senders', [])
                    matches = [sender for sender in senders if sender.get('email', '').lower() == settings['BREVO_SENDER_EMAIL'].lower()]
                    item.update(found=bool(matches), active=any(sender.get('active') is True for sender in matches))
            else: item['provider_code'] = provider_code(response)
            result[label] = item
        except (httpx.HTTPError, ValueError, AttributeError) as error:
            result[label] = {'error_code': type(error).__name__}
    return result

if __name__ == '__main__':
    import auth
    parser = argparse.ArgumentParser(description='Safe Brevo configuration check; no network by default.')
    parser.add_argument('--test-to', help='Explicitly send one generic test to an approved controlled inbox.')
    parser.add_argument('--check-provider', action='store_true', help='Read-only connectivity/account/sender check; sends no mail.')
    args = parser.parse_args()
    print(json.dumps(configuration(), indent=2))
    if args.check_provider:
        print(json.dumps(check_provider(), indent=2))
    if args.test_to:
        try:
            send_email(args.test_to, 'UniVoice delivery test', 'UniVoice | UET Lahore\n\nControlled transactional email test. No student data.')
            print(json.dumps({'provider_accepted': True, 'inbox_receipt_verified': False}))
        except Exception as error:
            print(json.dumps({'provider_accepted': False, 'error_code': failure_code(error), 'inbox_receipt_verified': False}))
            raise SystemExit(1)
