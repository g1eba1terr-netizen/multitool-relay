"""Find an OpenCode 2 CLI or install the pinned Windows release for T3."""

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from zipfile import BadZipFile, ZipFile


VERSION = '2.3.0'
OPENCODE_ID = 'multitool-opencode'
OPENCODE_NAME = 'OpenCode'
LEGACY_OPENCODE_NAME = 'MultiTool Relay (OpenCode)'
T3_RELAY_CLIENT = {'name':'OPENCODE_CLIENT', 'value':'relay-t3', 'sensitive':False}
ARCHIVE_URL = f'https://github.com/anomalyco/opencode/releases/download/v{VERSION}/opencode-windows-x64-baseline.zip'
ARCHIVE_SHA256 = 'a3abde3f736a1b51acb28466001333189184507096cb2fe0d684fe822cbd37ec'
ARCHIVE_SIZE = 124586663
CLI_SHA256 = '2359208e2f81539fd16eb755a4d8a747e87c6fd5cd59a49bb552f8a610d33eb9'


def sha256(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def is_opencode_2(path):
    if not path.is_file():
        return False
    try:
        result = subprocess.run([str(path), '--version'], capture_output=True, text=True, timeout=10)
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return False
    version = re.fullmatch(r'(?:opencode\s+)?v?2\.(\d+)\.(\d+)(?:[-+][\w.-]+)?', result.stdout.strip(), re.I)
    return result.returncode == 0 and version is not None and tuple(map(int, version.groups())) >= (0, 18)


def install_pinned_cli(target):
    if platform.system() != 'Windows' or platform.machine().upper() not in {'AMD64', 'X86_64'}:
        raise SystemExit('Automatic OpenCode CLI setup requires Windows x64. Pass -OpenCodeBinary to use your installation.')
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix='opencode-download-', dir=target.parent) as temp:
            archive = Path(temp) / 'opencode.zip'
            with urllib.request.urlopen(ARCHIVE_URL, timeout=45) as response, archive.open('wb') as output:
                for chunk in iter(lambda: response.read(1024 * 1024), b''):
                    if output.tell() + len(chunk) > ARCHIVE_SIZE:
                        raise ValueError('download is larger than the pinned release')
                    output.write(chunk)
            if archive.stat().st_size != ARCHIVE_SIZE or sha256(archive) != ARCHIVE_SHA256:
                raise ValueError('ZIP SHA-256 does not match the pinned release')
            binary = Path(temp) / target.name
            with ZipFile(archive) as zip_file, zip_file.open('opencode.exe') as executable, binary.open('wb') as output:
                shutil.copyfileobj(executable, output)
            if sha256(binary) != CLI_SHA256 or not is_opencode_2(binary):
                raise ValueError('the extracted executable failed verification')
            os.replace(binary, target)
    except (OSError, ValueError, KeyError, BadZipFile) as error:
        raise SystemExit(f'OpenCode CLI setup failed: {error}. Use -OpenCodeBinary for an existing OpenCode 2 CLI.') from None
    return target


def desktop_cli_candidates():
    candidates = []
    if os.environ.get('LOCALAPPDATA'):
        desktop = Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'ai.opencode.desktop' / 'resources' / 'opencode-cli.exe'
    if os.environ.get('APPDATA'):
        cli_root = Path(os.environ['APPDATA']) / 'ai.opencode.desktop' / 'cli'
        if cli_root.is_dir():
            def version_key(path):
                match = re.match(r'^v?(\d+)\.(\d+)\.(\d+)', path.parent.name, re.I)
                return tuple(map(int, match.groups())) if match else (0, 0, 0)
            candidates.extend(sorted(cli_root.glob('*/opencode-cli.exe'), key=version_key, reverse=True))
    if os.environ.get('LOCALAPPDATA'):
        candidates.append(desktop)
    return candidates


def resolve_opencode_cli(root, previous=None, explicit=None, *, allow_download=True):
    if explicit:
        candidate = Path(explicit).expanduser().resolve()
        if not is_opencode_2(candidate):
            raise SystemExit('The supplied -OpenCodeBinary must run OpenCode 2.0.18 or later in the 2.x series.')
        return candidate
    managed = root / 'tools' / f'opencode-{VERSION}' / 'opencode.exe'
    for value in (previous, *desktop_cli_candidates()):
        if value:
            candidate = Path(value).expanduser().resolve()
            if candidate != managed and is_opencode_2(candidate):
                return candidate
    # The private checksum-pinned T3 engine is not a user's OpenCode installation.
    if allow_download and managed.is_file() and sha256(managed) == CLI_SHA256:
        return managed
    for name in ('opencode', 'opencode-cli', 'opencode2'):
        value = shutil.which(name)
        if value:
            candidate = Path(value).expanduser().resolve()
            if candidate != managed and is_opencode_2(candidate):
                return candidate
    if not allow_download:
        raise SystemExit('OpenCode 2 CLI was not found. Install OpenCode 2 from https://opencode.ai/download, pass -OpenCodeBinary, or select T3 only to let Relay install a private CLI.')
    print(f'Installing OpenCode CLI {VERSION} for T3 Code.', flush=True)
    return install_pinned_cli(managed)


def opencode_provider(previous, *, unregister=False, binary_path=None, managed_root=None):
    if previous is not None:
        if not isinstance(previous, dict) or previous.get('driver') != 'opencode' or not isinstance(previous.get('config'), dict):
            raise SystemExit('The T3 provider ID is already used by a different registration.')
        name = previous.get('displayName')
        environment = previous.get('environment')
        is_relay = isinstance(environment, list) and [
            item.get('value') for item in environment
            if isinstance(item, dict) and item.get('name') == T3_RELAY_CLIENT['name']
        ] == [T3_RELAY_CLIENT['value']]
        if name != LEGACY_OPENCODE_NAME and not (name == OPENCODE_NAME and is_relay):
            raise SystemExit('The T3 provider ID is already used by a different registration.')
        if previous['config'].get('serverUrl'):
            raise SystemExit('This provider already points to an external OpenCode server.')
    if unregister:
        return None
    if previous is None:
        previous = {'displayName': OPENCODE_NAME, 'environment': [dict(T3_RELAY_CLIENT)]}
    config = previous.get('config', {})
    if managed_root is not None:
        binary = resolve_opencode_cli(managed_root, config.get('binaryPath'), binary_path)
    else:
        desktop_cli = (Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'Programs' / 'ai.opencode.desktop'
                       / 'resources' / 'opencode-cli.exe')
        candidate = (binary_path or config.get('binaryPath') or shutil.which('opencode')
                     or shutil.which('opencode-cli') or desktop_cli)
        binary = Path(candidate).expanduser().resolve()
        if not binary.is_file():
            raise SystemExit('OpenCode CLI was not found. Pass --binary with its full path.')
    return {
        **previous, 'driver': 'opencode', 'enabled': True,
        'config': {**config, 'binaryPath': str(binary)},
    }


def configure_t3_open_code(registration, config_file, use_private_config):
    environment = registration.get('environment', [])
    if not isinstance(environment, list) or not all(isinstance(item, dict) for item in environment):
        raise SystemExit('The Relay T3 provider has unsupported environment settings.')
    managed = {'name':'OPENCODE_CONFIG', 'value':str(config_file), 'sensitive':False}
    def is_managed(item):
        return item.get('name') == managed['name'] and item.get('value') == managed['value']
    updated = [item for item in environment if not is_managed(item)]
    if use_private_config:
        if any(item.get('name') == managed['name'] for item in updated):
            raise SystemExit('The Relay T3 provider already has a custom OPENCODE_CONFIG. Remove that override before selecting T3 only.')
        indices = [index for index,item in enumerate(environment) if is_managed(item)]
        # Keep the current environment byte-stable on a repair or context upgrade.
        updated.insert(indices[0] if indices else len(updated),managed)
    # T3 owns the active browser. The OpenCode Desktop bridge has no desktop
    # browser attached when this OpenCode process is launched by T3.
    if not any(item.get('name') == 'OPENCODE_CONFIG_CONTENT' for item in updated):
        updated.append({'name':'OPENCODE_CONFIG_CONTENT', 'sensitive':False,
                        'value':json.dumps({'plugins':['-opencode.browser']})})
    # Mark requests at the originating T3 worker, even if it shares the
    # OpenCode data store with the desktop harness.
    if not any(item.get('name') == 'OPENCODE_CLIENT' for item in updated):
        updated.append(dict(T3_RELAY_CLIENT))
    if updated:
        registration['environment'] = updated
    else:
        registration.pop('environment', None)
    return registration
