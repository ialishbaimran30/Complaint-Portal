"""Configuration import checks: synthetic URLs, no network or database writes."""
import os
import subprocess
import sys
import unittest
from pathlib import Path


class DeploymentConfigTests(unittest.TestCase):
    def test_railway_url_cookie_and_psycopg_driver(self):
        code='''
from unittest.mock import patch
with patch('dotenv.load_dotenv'), patch('sqlalchemy.create_engine') as factory:
    import auth
assert auth.FRONTEND_ORIGIN == 'https://frontend.example'
assert auth.COOKIE_SAMESITE == 'none' and auth.COOKIE_SECURE
assert factory.call_args.args[0].drivername == 'postgresql+psycopg'
assert factory.call_args.args[0].database == 'synthetic'
'''
        env={**os.environ,'DATABASE_URL':'postgresql://synthetic:synthetic@localhost/synthetic',
             'FRONTEND_URL':'https://frontend.example/','COOKIE_SECURE':'true','COOKIE_SAMESITE':'none'}
        result=subprocess.run([sys.executable,'-c',code],cwd=Path(__file__).resolve().parents[1],env=env,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,'Synthetic Railway configuration import failed')
