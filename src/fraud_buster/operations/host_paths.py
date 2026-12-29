"""Host-side bind validation; container mount names cannot establish isolation."""
import json
from pathlib import Path,PurePosixPath

_FIELDS={'raw':'HHS_DATA_ROOT','build':'FRAUD_BUSTER_BUILD_HOST','artifact':'FRAUD_BUSTER_ARTIFACT_HOST','dagster':'FRAUD_BUSTER_DAGSTER_HOST'}


def check_attestation(payload):
    if not isinstance(payload,dict) or set(payload)!=set(_FIELDS):raise ValueError('Four validated host roots required')
    paths={name:PurePosixPath(value) for name,value in payload.items() if isinstance(value,str)}
    if len(paths)!=4 or any(not p.is_absolute() or '..' in p.parts for p in paths.values()):raise ValueError('Absolute canonical host roots required')
    entries=list(paths.items())
    for i,(name,path) in enumerate(entries):
        for other,value in entries[i+1:]:
            if path==value or path in value.parents or value in path.parents:raise ValueError('Host raw, build, artifact and Dagster roots must be disjoint')
    return payload


def validate_host_roots(env):
    roots={};identities=set()
    for name,key in _FIELDS.items():
        value=env.get(key)
        if not value or not Path(value).is_absolute():raise ValueError('Set all four absolute host directories')
        root=Path(value).resolve(strict=True)
        if not root.is_dir():raise ValueError('Host roots must be existing directories')
        metadata=root.stat();identity=(metadata.st_dev,metadata.st_ino)
        if identity in identities:raise ValueError('Host roots alias the same directory')
        identities.add(identity);roots[name]=str(root)
    return check_attestation(roots)
