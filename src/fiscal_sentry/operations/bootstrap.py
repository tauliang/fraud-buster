"""Local-only storage initialization and transactional, checksum-pinned migrations."""
import hashlib
import os
from pathlib import Path
import secrets
import tempfile
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

_LOCK = 1900190019
_SECRET_FILES = {'database_url','postgres_password','cursor_secret','signing_key','complete'}


def initialize_secrets(root: Path) -> None:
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
                'database_url':f'postgresql://fiscal:{password}@database:5432/fiscal'.encode(),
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
            tables=connection.execute('SELECT tablename FROM pg_tables WHERE schemaname=current_schema()').fetchall()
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
