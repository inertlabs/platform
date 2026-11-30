import importlib
import sys
from types import ModuleType
from unittest import mock

import conf.configs

_BASE_ENV = {
    'ENVIRONMENT': 'prod',
    'PLATFORM_SECRET_KEY': 'test-secret-key',
    'PLATFORM_FIREBASE_PROJECT_ID': '',
}

FIREBASE_ENV = {
    'PLATFORM_FIREBASE_PROJECT_ID': 'helium-test',
    'PLATFORM_FIREBASE_PRIVATE_KEY_ID': 'key-id',
    'PLATFORM_FIREBASE_PRIVATE_KEY': 'private-key',
    'PLATFORM_FIREBASE_CLIENT_EMAIL': 'firebase@helium-test.iam.gserviceaccount.com',
    'PLATFORM_FIREBASE_CLIENT_ID': 'client-id',
    'PLATFORM_FIREBASE_CLIENT_X509_CERT_URL': 'https://www.googleapis.com/robot/v1/metadata/x509/firebase',
}

# Deploy-only (`requirements-deploy.txt`), so stubbed rather than required to load `conf.configs.deploy` in tests.
_SENTRY_MODULES = {
    'sentry_sdk': mock.MagicMock(),
    'sentry_sdk.integrations.django': mock.MagicMock(),
    'sentry_sdk.integrations.logging': mock.MagicMock(),
}


def given_config_loaded(module: str, env: dict = None) -> ModuleType:
    """
    Load fresh copies of `conf.configs.common` and `conf.configs.<module>` from only `env`, over a minimal base.
    """
    values = {**_BASE_ENV, **(env or {})}
    names = ['common'] if module == 'common' else ['common', module]
    live_modules = {name: vars(conf.configs).get(name) for name in names}

    try:
        with mock.patch.dict(sys.modules, _SENTRY_MODULES), \
                mock.patch('conf.configcache.decouple_config', lambda name, default=None: values.get(name, default)):
            for name in names:
                sys.modules.pop(f'conf.configs.{name}', None)
                vars(conf.configs).pop(name, None)
            return importlib.import_module(f'conf.configs.{module}')
    finally:
        for name, live_module in live_modules.items():
            if live_module is None:
                vars(conf.configs).pop(name, None)
            else:
                setattr(conf.configs, name, live_module)
