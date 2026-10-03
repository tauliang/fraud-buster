"""Bounded local worker; PostgreSQL row locks serialize jobs and recover crashes."""
from pathlib import Path
from tempfile import TemporaryDirectory
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fiscal_sentry.api.catalog import CatalogReads, public, load_json
from fiscal_sentry.cases.exports import response
from fiscal_sentry.cases.limits import Capacity, MAX_EXPORT_BYTES, export_budget, write_json
from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.evidence.verify import verify_bundle
from fiscal_sentry.storage.artifacts import commit_artifact, verify_artifact


def run_export(connection,job_id,artifact_root:Path, *, budget_bytes=MAX_EXPORT_BYTES)->dict[str,object]:
    from uuid import UUID
    UUID(job_id);budget=export_budget(budget_bytes)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        catalog=CatalogReads(connection)
        row=catalog.one('''SELECT job_id,case_id,pinned_version,last_event_sequence,state,artifact,error_code,basis_hash,octet_length(basis::text) AS basis_bytes
            FROM export_job WHERE job_id=%s FOR UPDATE''',(job_id,))
        if row['state'] in {'complete','failed'}:
            if row['state']=='complete' and not verify_artifact(row['artifact']): raise IntegrityFailure('Completed export is unavailable')
            return response(row)
        cursor.execute("UPDATE export_job SET state='running' WHERE job_id=%s",(job_id,))
        try:
            if row['basis_bytes']>budget: raise Capacity('Export basis exceeds the input budget')
            basis=catalog.one('SELECT basis FROM export_job WHERE job_id=%s',(job_id,))['basis']
            if canonical_id('case_export',basis)!=row['basis_hash']: raise IntegrityFailure('Export basis is inconsistent')
            bundles=[item['bundle'] for item in basis['case']['signals']]
            # Pinning an inaccessible package never turns into a clean result.
            if any(not verify_bundle(bundle) for bundle in bundles): raise IntegrityFailure('Pinned evidence is unavailable')
            sources=[];hashes=[]
            for bundle in bundles:
                source_file=next(file for file in bundle['files'] if file['path']=='inputs/source-manifests.json')
                sources.extend({'bundle_id':bundle['bundle_id'],**item} for item in load_json(source_file['artifact']))
                hashes.extend({'bundle_id':bundle['bundle_id'],'path':file['path'],'sha256':file['artifact']['sha256'],
                    'bytes':file['artifact']['bytes']} for file in bundle['files'])
            package=public(basis|{'basis_hash':row['basis_hash'],'bundle_manifests':bundles,
                'source_references':sources,'file_hashes':hashes})
            with TemporaryDirectory(prefix='fiscal-export-') as folder:
                staged=Path(folder)/'case.json'
                digest=write_json(staged,package,budget)
                artifact=commit_artifact(staged,artifact_root,digest)
        except Capacity:
            cursor.execute("UPDATE export_job SET state='failed',error_code='capacity_exceeded',artifact=NULL WHERE job_id=%s RETURNING *",(job_id,))
            return response(cursor.fetchone())
        except (IntegrityFailure,OSError,ValueError,TypeError,KeyError):
            cursor.execute("UPDATE export_job SET state='failed',error_code='integrity_failure',artifact=NULL WHERE job_id=%s RETURNING *",(job_id,))
            return response(cursor.fetchone())
        cursor.execute("UPDATE export_job SET state='complete',artifact=%s,error_code=NULL WHERE job_id=%s RETURNING *",(Jsonb(artifact),job_id))
        return response(cursor.fetchone())
