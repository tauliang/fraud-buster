"""Local-only storage initialization and transactional, checksum-pinned migrations."""
import hashlib
import os
import re
from pathlib import Path
import secrets
import tempfile
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

_LOCK = 1900190019
_SECRET_FILES = {'database_url','postgres_password','cursor_secret','signing_key','complete'}


def initialize_secrets(root: Path, *, database_name: str = 'fraud_buster') -> None:
    """Publish all secrets atomically as one directory; never rotate a partial store."""
    root=Path(root)
    if root.exists() and any(root.iterdir()):
        if {p.name for p in root.iterdir()} != _SECRET_FILES:
            raise ValueError('Incomplete local secret store; restore it or reset disposable local volumes')
        if any(not p.is_file() or p.is_symlink() or p.stat().st_mode & 0o077 for p in root.iterdir()):
            raise ValueError('Local secret store permissions are unsafe')
        return
    root.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent,prefix='.secrets-') as temporary:
        stage=Path(temporary);password=secrets.token_urlsafe(48)
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        values={'postgres_password':password.encode(),
                'database_url':f'postgresql://{database_name}:{password}@database:5432/{database_name}'.encode(),
                'cursor_secret':secrets.token_bytes(48),
                'signing_key':key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()),
                'complete':b'1'}
        for name,value in values.items():
            path=stage/name;path.write_bytes(value);path.chmod(0o600)
        if root.exists():root.rmdir()
        os.rename(stage,root)
        # TemporaryDirectory tolerates the atomically renamed staging directory.


def bootstrap_local(connection,settings:dict[str,object])->dict[str,object]:
    """Apply only unapplied numbered SQL, serialize concurrent bootstraps, refuse adoption.

    Unknown or untracked existing schemas intentionally require restore/reset or
    an operator-reviewed migration to a new local store; automatic adoption is unsafe.
    """
    for name in ('build_root','artifact_root'):
        with tempfile.TemporaryFile(dir=Path(settings[name])) as probe:probe.write(b'permission probe')
    root=Path(settings.get('migrations_root',Path('/app/migrations')))
    migrations=sorted(root.glob('[0-9][0-9][0-9]_*.sql'))
    if not migrations:raise ValueError('Migration files are missing')
    hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in migrations}
    with connection.transaction():
        connection.execute('SELECT pg_advisory_xact_lock(%s)',(_LOCK,))
        exists=connection.execute("SELECT to_regclass('local_migration')").fetchone()[0]
        if not exists:
            tables=connection.execute("""SELECT 1 FROM pg_class WHERE relnamespace=current_schema()::regnamespace
                UNION ALL SELECT 1 FROM pg_proc WHERE pronamespace=current_schema()::regnamespace
                UNION ALL SELECT 1 FROM pg_type WHERE typnamespace=current_schema()::regnamespace LIMIT 1""").fetchall()
            if tables:raise ValueError('Refusing unknown or untracked existing schema; use a fresh local volume or verified restore')
            connection.execute('CREATE TABLE local_migration(name text PRIMARY KEY, sha256 text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now())')
        applied=dict(connection.execute('SELECT name,sha256 FROM local_migration').fetchall())
        for name,checksum in applied.items():
            if name not in hashes:raise ValueError('Applied migration is missing from this image')
            if hashes[name]!=checksum:raise ValueError('Applied migration checksum changed')
        for migration in migrations:
            if migration.name not in applied:
                if applied and migration.name < max(applied):raise ValueError('Out-of-order migration requires operator review')
                connection.execute(migration.read_text())
                connection.execute('INSERT INTO local_migration(name,sha256) VALUES (%s,%s)',(migration.name,hashes[migration.name]))
    return {'contract_version':1,'state':'initialized','migrations':len(hashes)}


def verify_migrations(connection,settings):
    root=Path(settings['migrations_root'])
    hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.glob('[0-9][0-9][0-9]_*.sql'))}
    applied=dict(connection.execute('SELECT name,sha256 FROM local_migration').fetchall())
    if not hashes or hashes.keys()!=applied.keys():raise ValueError('Local migration receipt is incomplete or missing')
    if hashes!=applied:raise ValueError('Applied migration checksum changed')


def initialize_storage(roots:dict[str,Path],owner:int|tuple[int,int]|None=10001,
                       *, database_name: str = 'fraud_buster')->None:
    if not re.fullmatch(r'[a-z_][a-z0-9_]{0,62}', database_name):
        raise ValueError('Invalid local database name')
    ownership=(owner,owner) if isinstance(owner,int) else owner
    paths=list(roots.values())
    if any(not p.is_absolute() or p.is_symlink() for p in paths):raise ValueError('Local volume roots must be absolute nonsymlink directories')
    resolved=[p.resolve() for p in paths]
    if any(a.is_relative_to(b) or b.is_relative_to(a) for i,a in enumerate(resolved) for b in resolved[i+1:]):
        raise ValueError('Local volume roots must be disjoint')
    for name,path in roots.items():
        path.mkdir(parents=True,exist_ok=True);path.chmod(0o711 if name=='secrets' else 0o700)
        if owner is not None:os.chown(path,*ownership)
    identity=roots['secrets']/'identity';initialize_secrets(identity, database_name=database_name)
    identity.chmod(0o700)
    if owner is not None:
        os.chown(identity,*ownership)
        for path in identity.iterdir():os.chown(path,*ownership)


def main(argv=None,*,roots=None,owner=10001,settings=None,connection_factory=None):
    import sys
    argv=sys.argv[1:] if argv is None else argv
    if argv==['init-storage']:
        base = Path(os.environ.get('FRAUD_BUSTER_CONTAINER_ROOT', '/srv/fraud_buster'))
        initialize_storage(roots or {name: base/name for name in ('raw', 'build', 'artifacts', 'secrets')},
                           owner=owner, database_name=os.environ.get('FRAUD_BUSTER_POSTGRES_NAME', 'fraud_buster'))
    elif argv==['bootstrap']:
        import psycopg
        from fraud_buster.operations.local import load_local_settings
        from fraud_buster.operations.demo_seed import seed_local_demo
        if settings is None:settings,_=load_local_settings(dict(os.environ))
        factory=connection_factory or (lambda:psycopg.connect(settings['database_url'].get_secret_value(),autocommit=True))
        with factory() as connection:
            bootstrap_local(connection,settings);receipt=seed_local_demo(connection,settings)
        print('Local bootstrap completed:',receipt['state'])
    else:raise ValueError('Expected init-storage or bootstrap command')


if __name__=='__main__':main()
