"""Local interactive owner bootstrap. No passwords in arguments, environment or source."""

import argparse
from getpass import getpass
from backend.security.store import AccessStore
from backend.tools.registry import ToolError


def main():
    parser = argparse.ArgumentParser(description='Set up the JARVIS owner locally; do not share the approval code.')
    parser.add_argument('--new-device-code', action='store_true', help='Issue a 15-minute recovery/device approval code using local OS access')
    args = parser.parse_args()
    try:
        store = AccessStore()
        if args.new_device_code:
            code = store.new_bootstrap()
        else:
            username = input('Owner username: ').strip()
            password = getpass('Owner password (14–128 characters): ')
            if getpass('Confirm password: ') != password:
                raise ToolError('Passwords did not match.')
            code = store.setup(username, password)
        print('One-time device authorization code (expires in 15 minutes):\n' + code)
        print('Use it with owner sign-in to approve your first/recovery browser. It is not logged by JARVIS.')
    except ToolError as exc:
        parser.exit(1, str(exc) + '\n')


if __name__ == '__main__':
    main()
