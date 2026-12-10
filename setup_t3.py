"""Register the installed Relay worker as a local ACP provider in T3 Code."""

import argparse
import os
import secrets
import shutil
from pathlib import Path
from time import strftime

from setup_global import encode, existing, load, put


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'MultiToolAcp')
    t3_home = Path(os.environ.get('T3CODE_HOME', Path.home() / '.t3'))
    parser.add_argument('--settings', type=Path, default=t3_home / 'userdata' / 'settings.json')
    parser.add_argument('--unregister', action='store_true')
    args = parser.parse_args()

    runtime = args.runtime.resolve()
    config, original = load(args.settings)
    providers = config.setdefault('providerInstances', {})
    if not isinstance(providers, dict):
        raise SystemExit('Unsupported T3 provider configuration.')
    provider_id = 'multitool-relay'
    command_args = [str(runtime / 'acp-agent.mjs'), str(runtime / 'acp-runtime.json')]
    existing_provider = providers.get(provider_id)
    if existing_provider is not None and (
        not isinstance(existing_provider, dict) or existing_provider.get('driver') != 'acpRegistry'
        or not isinstance(existing_provider.get('config'), dict)
        or existing_provider['config'].get('source') != 'local'
        or existing_provider['config'].get('commandArgs') != command_args
    ):
        raise SystemExit('The T3 provider ID is already used by a different registration.')

    if args.unregister:
        if existing_provider is None:
            print('MultiTool Relay is not registered in this T3 profile.')
            return
        providers.pop(provider_id)
    else:
        if not all(Path(path).is_file() for path in command_args):
            raise SystemExit('Run setup_acp.py before registering the T3 provider.')
        node = shutil.which('node')
        if node is None:
            raise SystemExit('Node.js 22 or later must be on PATH.')
        previous = existing_provider or {}
        previous_config = previous.get('config', {})
        providers[provider_id] = {
            **previous, 'driver': 'acpRegistry', 'displayName': 'MultiTool Relay', 'enabled': True,
            'config': {**previous_config, 'source': 'local',
                       'commandPath': node, 'commandArgs': command_args},
        }
        if providers[provider_id] == existing_provider:
            print('T3 settings unchanged.')
            return

    if existing(args.settings) != original:
        raise SystemExit('T3 settings changed during setup. Close T3 Code and retry.')
    if original is not None:
        backup = args.settings.with_name(f'{args.settings.name}.relay-{strftime("%Y%m%d-%H%M%S")}-{secrets.token_hex(3)}.bak')
        put(backup, original)
    put(args.settings, encode(config))
    print('T3 provider updated. Open T3 Code and select MultiTool Relay in the registered project.')


if __name__ == '__main__':
    main()
