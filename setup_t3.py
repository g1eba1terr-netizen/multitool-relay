"""Register MultiTool Relay in T3 Code."""

import argparse
import os
import secrets
import shutil
from pathlib import Path
from time import strftime

from opencode_cli import OPENCODE_ID, opencode_provider
from setup_global import encode, existing, load, put


def settings_path():
    return Path(os.environ.get('T3CODE_HOME', Path.home() / '.t3')) / 'userdata' / 'settings.json'


def acp_provider(args, previous):
    runtime = args.runtime.resolve()
    command_args = [str(runtime / 'acp-agent.mjs'), str(runtime / 'acp-runtime.json')]
    if previous is not None and (
        not isinstance(previous, dict) or previous.get('driver') != 'acpRegistry'
        or not isinstance(previous.get('config'), dict)
        or previous['config'].get('source') != 'local'
        or previous['config'].get('commandArgs') != command_args
    ):
        raise SystemExit('The T3 provider ID is already used by a different registration.')
    if args.unregister:
        return None
    if not all(Path(path).is_file() for path in command_args):
        raise SystemExit('Run setup_acp.py before registering the T3 provider.')
    node = shutil.which('node')
    if node is None:
        raise SystemExit('Node.js 22 or later must be on PATH.')
    previous = previous or {}
    return {
        **previous, 'driver': 'acpRegistry', 'displayName': 'MultiTool Relay (ACP)', 'enabled': True,
        'config': {**previous.get('config', {}), 'source': 'local',
                   'commandPath': node, 'commandArgs': command_args},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--opencode', action='store_true', help='Use the built-in OpenCode driver instead of direct ACP')
    parser.add_argument('--binary', type=Path, help='Full path to the OpenCode CLI for --opencode')
    parser.add_argument('--runtime', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'MultiToolAcp')
    parser.add_argument('--settings', type=Path, default=settings_path())
    parser.add_argument('--unregister', action='store_true')
    args = parser.parse_args()
    if args.binary and not args.opencode:
        parser.error('--binary requires --opencode.')

    config, original = load(args.settings)
    providers = config.setdefault('providerInstances', {})
    if not isinstance(providers, dict):
        raise SystemExit('Unsupported T3 provider configuration.')
    provider_id = OPENCODE_ID if args.opencode else 'multitool-relay'
    previous = providers.get(provider_id)
    registration = (opencode_provider(previous, unregister=args.unregister, binary_path=args.binary)
                    if args.opencode else acp_provider(args, previous))
    if registration == previous:
        print('T3 settings unchanged.')
        return
    if registration is None:
        providers.pop(provider_id)
    else:
        providers[provider_id] = registration

    if existing(args.settings) != original:
        raise SystemExit('T3 settings changed during setup. Close T3 Code and retry.')
    if original is not None:
        backup = args.settings.with_name(f'{args.settings.name}.relay-{strftime("%Y%m%d-%H%M%S")}-{secrets.token_hex(3)}.bak')
        put(backup, original)
    put(args.settings, encode(config))
    if registration is None:
        print('T3 provider removed.')
    elif args.opencode:
        print(f"T3 provider updated. Select a MultiTool model under {registration['displayName']}.")
    else:
        print('T3 provider updated. Select MultiTool Relay in the registered project.')


if __name__ == '__main__':
    main()
