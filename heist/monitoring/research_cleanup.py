"""Reconcile pending research deletion requests on the storage VM."""
import argparse
from contextlib import closing
from pathlib import Path

from .research_archive import ResearchArchive
from .research_storage_db import configuration, connect


def remove_one(connection, archive):
    with connection, connection.cursor() as cursor:
        cursor.execute('SELECT api.research_queue_expired_deletion()')
    with connection, connection.cursor() as cursor:
        cursor.execute('SELECT attempt_id, actor_id FROM api.research_claim_deletion()')
        row = cursor.fetchone()
        if row is None:
            return False
        attempt, actor = row
        # A conflicting or absent archive is an operational failure. Leave the
        # request pending rather than confirming removal of an unknown path.
        archive.delete(attempt, actor_id=actor)
        cursor.execute('SELECT api.research_complete_deletion(%s)', (attempt,))
        if cursor.fetchone() != (True,):
            raise RuntimeError('Research deletion could not be acknowledged')
        return True


def reconcile_one(connection, archive):
    def exists(attempt, chunk):
        with connection, connection.cursor() as cursor:
            cursor.execute('SELECT api.research_chunk_exists(%s,%s)', (attempt, chunk))
            return cursor.fetchone() == (True,)

    return archive.reconcile_receipt(exists)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment', type=Path, required=True)
    parser.add_argument('--directory', type=Path, required=True)
    args = parser.parse_args(argv)
    with closing(connect(configuration(args.environment))) as connection:
        archive = ResearchArchive(args.directory)
        reconciled = reconcile_one(connection, archive)
        removed = remove_one(connection, archive)
    if reconciled:
        print('Research chunk receipt reconciled')
    print('Research recording removed' if removed else 'No pending research deletion')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
