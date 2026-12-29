"""Bounded local worker; PostgreSQL row locks serialize jobs and recover crashes."""
from fraud_buster.cases.records import verify_supplements
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fraud_buster.api.catalog import CatalogReads, public, load_json
from fraud_buster.cases.exports import response
from fraud_buster.cases.export_summary import machine_manifest, readable_summary, manifest_input_bytes
from fraud_buster.cases.limits import Capacity, MAX_EXPORT_BYTES, export_budget, write_json
from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.evidence.verify import verify_bundle
from fraud_buster.storage.artifacts import commit_artifact, verify_artifact


def run_export(connection,job_id,artifact_root:Path, *, budget_bytes=MAX_EXPORT_BYTES)->dict[str,object]:
    from uuid import UUID
    UUID(job_id);budget=export_budget(budget_bytes)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        catalog=CatalogReads(connection)
        row=catalog.one('''SELECT job_id,case_id,pinned_version,last_event_sequence,state,artifact,summary_artifact,error_code,basis_hash,octet_length(basis::text) AS basis_bytes
            FROM export_job WHERE job_id=%s FOR UPDATE''',(job_id,))
        if row['state'] in {'complete','failed'}:
            if row['state']=='complete' and (not verify_artifact(row['artifact']) or (row.get('summary_artifact') and not verify_artifact(row['summary_artifact']))): raise IntegrityFailure('Completed export is unavailable')
            return response(row)
        cursor.execute("UPDATE export_job SET state='running' WHERE job_id=%s",(job_id,))
        try:
            if row['basis_bytes']>budget: raise Capacity('Export basis exceeds the input budget')
            basis=catalog.one('SELECT basis FROM export_job WHERE job_id=%s',(job_id,))['basis']
            if canonical_id('case_export',basis)!=row['basis_hash']: raise IntegrityFailure('Export basis is inconsistent')
            if row['basis_bytes']+manifest_input_bytes(basis['case'])>budget:raise Capacity('Original row maps exceed the export input budget')
            bundles=[item['bundle'] for item in basis['case']['signals']]
            # Pinning an inaccessible package never turns into a clean result.
            if any(not verify_bundle(bundle) for bundle in bundles): raise IntegrityFailure('Pinned evidence is unavailable')
            from fraud_buster.cases.cluster_cases import verify_cluster_refs
            if not verify_cluster_refs(basis['case']):raise IntegrityFailure('Pinned cluster evidence is unavailable')
            from fraud_buster.cases.provider_cases import verify_provider_refs
            if not verify_provider_refs(basis['case']):raise IntegrityFailure('Pinned provider evidence is unavailable')
            if not verify_supplements(basis['case']):raise IntegrityFailure('Pinned supplemental evidence is unavailable')
            providers=[item['bundle'] for item in basis['case'].get('provider_refs',[])]
            clusters=[item['bundle'] for item in basis['case'].get('cluster_refs',[])]
            sources=[dict(bundle_id=c['bundle_id'],source=s) for c in clusters for s in c['sources']];hashes=[]
            sources.extend(dict(bundle_id=p['bundle_id'],source=p['source']) for p in providers)
            hashes.extend(dict(bundle_id=p['bundle_id'],path='lineage/provider-rows.parquet',sha256=p['row_map']['sha256'],bytes=p['row_map']['bytes']) for p in providers)
            for bundle in bundles:
                source_file=next(file for file in bundle['files'] if file['path']=='inputs/source-manifests.json')
                for item in load_json(source_file['artifact']):
                    reference={'bundle_id':bundle['bundle_id'],**item}
                    if item.get('projection_origin'):
                        reference['publisher_provenance']=load_json(item['projection_origin'])
                    sources.append(reference)
                hashes.extend({'bundle_id':bundle['bundle_id'],'path':file['path'],'sha256':file['artifact']['sha256'],
                    'bytes':file['artifact']['bytes']} for file in bundle['files'])
            package=public(basis|{'basis_hash':row['basis_hash'],'bundle_manifests':bundles,
                'source_references':sources,'file_hashes':hashes,**({'cluster_dossiers':clusters} if clusters else {}),**({'provider_dossiers':providers} if providers else {})})
            package['machine_manifest']=machine_manifest(basis,row['basis_hash'],budget)
            html=readable_summary(package,budget)
            if len(html)>=budget:raise Capacity('Summary exceeds the combined export output budget')
            with TemporaryDirectory(prefix='fraud_buster-export-') as folder:
                summary_path=Path(folder)/'case.html';summary_path.write_bytes(html)
                summary=commit_artifact(summary_path,artifact_root,hashlib.sha256(html).hexdigest())
                package['summary_artifact']=public(summary)
                staged=Path(folder)/'case.json'
                digest=write_json(staged,package,budget-len(html))
                artifact=commit_artifact(staged,artifact_root,digest)
        except Capacity:
            cursor.execute("UPDATE export_job SET state='failed',error_code='capacity_exceeded',artifact=NULL,summary_artifact=NULL WHERE job_id=%s RETURNING *",(job_id,))
            return response(cursor.fetchone())
        except (IntegrityFailure,OSError,ValueError,TypeError,KeyError):
            cursor.execute("UPDATE export_job SET state='failed',error_code='integrity_failure',artifact=NULL,summary_artifact=NULL WHERE job_id=%s RETURNING *",(job_id,))
            return response(cursor.fetchone())
        cursor.execute("UPDATE export_job SET state='complete',artifact=%s,summary_artifact=%s,error_code=NULL WHERE job_id=%s RETURNING *",(Jsonb(artifact),Jsonb(summary),job_id))
        return response(cursor.fetchone())
