"""Shared existing SMTP transport, with the configured Resend REST alternative."""
import os
import smtplib
import ssl
import socket
import sys
from email.message import EmailMessage


class EmailDeliveryError(RuntimeError):
    """Safe diagnostic code; never include provider responses or credentials."""


def configuration_errors(transport=None):
    """Validate transport settings before connecting; return variable names only."""
    if transport != 'smtp' and os.getenv('RESEND_API_KEY'):
        return [] if os.getenv('RESEND_FROM') else ['RESEND_FROM is required']
    errors = [key + ' is required' for key in ('UNIVOICE_SMTP_HOST', 'UNIVOICE_SMTP_FROM') if not os.getenv(key)]
    if bool(os.getenv('UNIVOICE_SMTP_USER')) != bool(os.getenv('UNIVOICE_SMTP_PASSWORD')):
        errors.append('UNIVOICE_SMTP_USER and UNIVOICE_SMTP_PASSWORD must be supplied together')
    for key in ('UNIVOICE_SMTP_SSL', 'UNIVOICE_SMTP_STARTTLS'):
        if key in os.environ and os.environ[key].lower() not in {'true', 'false'}:
            errors.append(key + ' must be true or false')
    implicit = os.getenv('UNIVOICE_SMTP_SSL', 'false').lower() == 'true'
    try:
        port = int(os.getenv('UNIVOICE_SMTP_PORT', '465' if implicit else '587'))
        if not 1 <= port <= 65535: raise ValueError()
        if port == 465 and not implicit:
            errors.append('UNIVOICE_SMTP_SSL must be true for port 465')
    except ValueError:
        errors.append('UNIVOICE_SMTP_PORT must be an integer from 1 to 65535')
    return errors


def failure_code(error):
    """Never return raw SMTP/provider messages, which can contain private data."""
    if isinstance(error, EmailDeliveryError): return str(error)
    if isinstance(error, smtplib.SMTPAuthenticationError): return f'smtp_authentication_{error.smtp_code}'
    if isinstance(error, smtplib.SMTPRecipientsRefused): return 'smtp_recipient_refused'
    if isinstance(error, smtplib.SMTPSenderRefused): return f'smtp_sender_refused_{error.smtp_code}'
    if isinstance(error, smtplib.SMTPDataError): return f'smtp_message_rejected_{error.smtp_code}'
    if isinstance(error, smtplib.SMTPNotSupportedError): return 'smtp_tls_or_auth_unsupported'
    if isinstance(error, ssl.SSLError): return 'smtp_tls_failed'
    if isinstance(error, (TimeoutError, socket.timeout)): return 'sender_connection_timeout'
    if isinstance(error, ConnectionError): return 'sender_connection_failed'
    if isinstance(error, socket.gaierror): return 'sender_dns_failed'
    # HTTP exceptions are classified by type, never by URL/request/response body.
    return type(error).__name__


def configuration():
    """Only public settings and credential-presence flags, safe for local diagnosis."""
    implicit_tls = os.getenv('UNIVOICE_SMTP_SSL', 'false').lower() == 'true'
    auth_module = sys.modules.get('auth')
    inherited = getattr(auth_module, 'INHERITED_ENV_NAMES', frozenset())
    keys = ('RESEND_API_KEY', 'RESEND_FROM', 'UNIVOICE_SMTP_HOST', 'UNIVOICE_SMTP_PORT',
            'UNIVOICE_SMTP_FROM', 'UNIVOICE_SMTP_USER', 'UNIVOICE_SMTP_PASSWORD',
            'UNIVOICE_SMTP_STARTTLS', 'UNIVOICE_SMTP_SSL', 'FRONTEND_ORIGIN', 'UNIVOICE_PUBLIC_FRONTEND_URL')
    return {
        'env_file': str(getattr(auth_module, 'ENV_FILE', 'not loaded by auth')),
        'setting_sources': {key: ('unset/default' if key not in os.environ else 'inherited environment' if key in inherited else 'backend/.env') for key in keys},
        'transport': 'resend' if os.getenv('RESEND_API_KEY') else 'smtp',
        'configuration_errors': configuration_errors(),
        'smtp_effective_port': os.getenv('UNIVOICE_SMTP_PORT', '465' if implicit_tls else '587'),
        'smtp_tls_mode': 'implicit_tls' if implicit_tls else ('starttls' if os.getenv('UNIVOICE_SMTP_STARTTLS', 'true').lower() == 'true' else 'plain'),
        'public_frontend_url': os.getenv('UNIVOICE_PUBLIC_FRONTEND_URL', os.getenv('FRONTEND_ORIGIN', 'http://localhost:5173')),
        **{key: os.getenv(key) for key in ('RESEND_FROM', 'UNIVOICE_SMTP_HOST',
            'UNIVOICE_SMTP_PORT', 'UNIVOICE_SMTP_FROM', 'UNIVOICE_SMTP_STARTTLS',
            'UNIVOICE_SMTP_SSL', 'FRONTEND_ORIGIN', 'UNIVOICE_PUBLIC_FRONTEND_URL')},
        **{key + '_present': bool(os.getenv(key)) for key in
           ('RESEND_API_KEY', 'UNIVOICE_SMTP_USER', 'UNIVOICE_SMTP_PASSWORD')},
    }


def send_smtp(message):
    host, sender = os.getenv('UNIVOICE_SMTP_HOST'), os.getenv('UNIVOICE_SMTP_FROM')
    if not host or not sender:
        raise EmailDeliveryError('sender_not_configured')
    if configuration_errors('smtp'): raise EmailDeliveryError('smtp_configuration_invalid')
    if not message.get('From'): message['From'] = sender
    implicit_tls = os.getenv('UNIVOICE_SMTP_SSL', 'false').lower() == 'true'
    transport = smtplib.SMTP_SSL if implicit_tls else smtplib.SMTP
    options = {'context': ssl.create_default_context()} if implicit_tls else {}
    with transport(host, int(os.getenv('UNIVOICE_SMTP_PORT', '465' if implicit_tls else '587')), timeout=15, **options) as smtp:
        if not implicit_tls and os.getenv('UNIVOICE_SMTP_STARTTLS', 'true').lower() == 'true':
            smtp.starttls(context=ssl.create_default_context())
        username, password = os.getenv('UNIVOICE_SMTP_USER'), os.getenv('UNIVOICE_SMTP_PASSWORD')
        if username:
            if not password: raise EmailDeliveryError('smtp_password_missing')
            smtp.login(username, password)
        refused = smtp.send_message(message)
        if refused: raise EmailDeliveryError('smtp_recipient_refused')
    return {'transport': 'smtp'}


def send_email(recipient, subject, body):
    key, sender = os.getenv('RESEND_API_KEY'), os.getenv('RESEND_FROM')
    if key:
        if not sender: raise EmailDeliveryError('resend_sender_missing')
        import httpx
        response = httpx.post('https://api.resend.com/emails', headers={'Authorization': f'Bearer {key}'},
            json={'from': sender, 'to': [recipient], 'subject': subject, 'text': body}, timeout=15)
        if not response.is_success:
            raise EmailDeliveryError(f'resend_http_{response.status_code}')
        message_id = response.json().get('id')
        if not isinstance(message_id, str) or not message_id:
            raise EmailDeliveryError('resend_acceptance_missing')
        return {'transport': 'resend', 'message_id': message_id}
    message = EmailMessage()
    message['To'], message['Subject'] = recipient, subject
    message.set_content(body)
    return send_smtp(message)


if __name__ == '__main__':
    import argparse
    import json
    from pathlib import Path
    import auth  # Same explicit backend/.env loader as the application.
    print('Environment file:', Path(auth.__file__).with_name('.env'))
    print(json.dumps(configuration(), indent=2))
    parser = argparse.ArgumentParser(description='Safe email diagnosis; a test sends only when --test-to is explicitly supplied.')
    parser.add_argument('--test-to', help='Controlled recipient inbox for one generic delivery test (no account tokens).')
    args = parser.parse_args()
    if args.test_to:
        try:
            result = send_email(args.test_to, 'UniVoice delivery test',
                                'This is a UniVoice email transport test. It contains no student data or account links.')
            print(json.dumps({'provider_accepted': True, 'transport': result['transport'], 'inbox_receipt_verified': False}))
        except Exception as error:
            print(json.dumps({'provider_accepted': False, 'error_code': failure_code(error), 'inbox_receipt_verified': False}))
            raise SystemExit(1)
