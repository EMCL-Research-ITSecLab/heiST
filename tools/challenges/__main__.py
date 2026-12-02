"""Create or update a heiST challenge from YAML and OVA files."""
import argparse
import getpass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--file', required=True)
    parser.add_argument('--url', required=True)
    parser.add_argument('--username', required=True)
    parser.add_argument('--ca-file')
    parser.add_argument('--update', type=int, metavar='CHALLENGE_ID', help='update this existing challenge in place')
    parser.add_argument('--skip-upload', action='store_true', help='use images already in your heiST library')
    args = parser.parse_args(argv)
    if args.update is not None and not 0 < args.update < 2**63:
        parser.error('--update requires a positive challenge ID')
    from .get_authenticated_session import get_authenticated_session
    from .setup_challenge import setup_challenge
    from .update_challenge import update_challenge

    try:
        with get_authenticated_session(args.username, getpass.getpass(), base_url=args.url, ca_file=args.ca_file) as session:
            if args.update is None:
                setup_challenge(session, args.file, upload_ovas=not args.skip_upload, prints=True)
            else:
                update_challenge(session, args.update, args.file, upload_ovas=not args.skip_upload)
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
