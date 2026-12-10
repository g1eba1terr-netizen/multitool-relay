"""Register the optional direct MultiTool ACP worker in one project."""

import argparse
import json
import os
import secrets
from pathlib import Path

from setup_global import encode, existing, load, put


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    parser.add_argument('--runtime', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'MultiToolAcp')
    parser.add_argument('--port', type=int, default=37933)
    parser.add_argument('--read-only', action='store_true', help='Enable native workspace-scoped read calls')
    parser.add_argument('--global-worker', action='store_true',
                        help='Register in MultiTool only, keeping project configuration clear for OpenCode')
    parser.add_argument('--unregister', action='store_true')
    args = parser.parse_args()
    workspace, runtime = args.workspace.resolve(strict=True), args.runtime.resolve()
    if not workspace.is_dir() or runtime.is_relative_to(workspace) or not 1 <= args.port <= 65535:
        parser.error('Use a project directory, a runtime outside the project, and a valid TCP port.')

    config = Path.home() / '.config' / 'gigatool' / 'opencode.json' if args.global_worker else workspace / 'opencode.json'
    registration, original = load(config)
    plugins = registration.get('plugin', [])
    if not isinstance(plugins, list):
        raise SystemExit('Unsupported MultiTool plugin configuration.')
    worker_uri = (runtime / 'acp-worker.mjs').as_uri()
    settings = runtime / 'acp-runtime.json'
    before_runtime = existing(settings)
    if before_runtime and Path(json.loads(before_runtime)['workspace']).resolve() != workspace:
        raise SystemExit('This ACP runtime belongs to a different project. Use a separate runtime path.')
    if args.unregister:
        if worker_uri not in plugins:
            print('This ACP runtime is not registered in the project.')
            return
        remaining = [entry for entry in plugins if entry != worker_uri]
        if remaining:
            registration['plugin'] = remaining
        else:
            registration.pop('plugin')
        if existing(config) != original:
            raise SystemExit('MultiTool configuration changed during setup.')
        put(config, encode(registration))
        print('Unregistered. Restart MultiTool to close the ACP worker.')
        return

    runtime.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).parent
    for name in ('acp-worker.mjs', 'acp-agent.mjs', 'engine.mjs'):
        put(runtime / name, (source / name).read_bytes())
    key_file = runtime / 'acp.key'
    if not key_file.exists():
        with key_file.open('x', encoding='ascii') as f:
            f.write(secrets.token_urlsafe(42))
    put(settings, encode({'workspace': str(workspace), 'port': args.port, 'readOnly': args.read_only}))
    if worker_uri not in plugins:
        registration['plugin'] = [*plugins, worker_uri]
        if existing(config) != original:
            raise SystemExit('MultiTool configuration changed during setup.')
        put(config, encode(registration))
    print('Open the registered project in MultiTool. Restart MultiTool if it already loaded this worker.')
    print('ACP command:', subprocess_command(runtime))


def subprocess_command(runtime):
    import subprocess
    return subprocess.list2cmdline(['node', str(runtime / 'acp-agent.mjs'), str(runtime / 'acp-runtime.json')])


if __name__ == '__main__':
    main()
