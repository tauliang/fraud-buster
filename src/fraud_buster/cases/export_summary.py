"""Frozen evidence inventory and inert HTML; no catalog or opinion reads here."""
from html import escape
import json
import pyarrow as pa
import pyarrow.parquet as pq
from fraud_buster.api.catalog import public
from fraud_buster.cases.limits import Capacity, MAX_EXPORT_BYTES
from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_json
from fraud_buster.storage.mounts import artifact_path

CSP="default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; sandbox"


def manifest_input_bytes(case):
    """Original publisher scans are admission checks; bounded row maps are inputs."""
    return sum(item['bundle']['row_map']['bytes'] for item in case.get('provider_refs',[]))


def machine_manifest(basis, basis_hash, budget):
    """Include every original provider row, failing capacity rather than truncating."""
    providers=[];remaining=budget
    for item in basis['case'].get('provider_refs',[]):
        bundle=item['bundle'];rows=[]
        if bundle['row_map']['bytes']>remaining:
            raise Capacity('Original row maps exceed the export input budget')
        try:
            with pq.ParquetFile(artifact_path(bundle['row_map'])) as reader:
                if reader.metadata.num_rows!=bundle['rows'] or not 1<=bundle['rows']<=1000000:
                    raise IntegrityFailure('Original row-map count differs')
                for batch in reader.iter_batches(batch_size=1024):
                    for row in batch.to_pylist():
                        remaining-=len(canonical_json(row))+1
                        if remaining<0:raise Capacity('Original rows exceed the export output budget')
                        rows.append(row)
        except (OSError,pa.ArrowException) as error:
            raise IntegrityFailure('Original row map is unavailable') from error
        providers.append(dict(dossier_id=bundle['dossier_id'],bundle_id=bundle['bundle_id'],
            subject=bundle['subject'],window=bundle['window'],scope=bundle['scope'],required_scopes=bundle['required_scopes'],hypothesis=bundle['hypothesis'],source=bundle['source'],
            manifest_artifact=bundle['manifest_artifact'],row_map=bundle['row_map'],
            row_count=bundle['rows'],original_rows=rows,selection_provenance=bundle['coverage'],
            rule=bundle['rule'],calculation=bundle['calculation'],limitations=bundle['limitations'],
            **({'episode':bundle['episode']} if 'episode' in bundle else {}),
            model_context=bundle['model_context'],peer_context=bundle['peer_context'],review_status=bundle['review_status']))
    case=basis['case']
    return public(dict(contract_version=1,basis_hash=basis_hash,
        source_coordinate_semantics='Original publisher row-group and row-in-group; zero-based physical ordinal; complete pinned provider/code/window, not a UI preview',
        provider_dossiers=providers,
        **({'oig_refs':case['oig_refs']} if case.get('oig_refs') else {}),
        signal_bundles=[dict(signal_id=i['signal']['signal_id'],bundle_id=i['bundle']['bundle_id']) for i in case['signals']],
        cluster_dossiers=[i['bundle'] for i in case.get('cluster_refs',[])],
        evidence_requests=case.get('evidence_requests',[]),supplements=case.get('supplements',[]),
        provider_assessments=case.get('provider_assessments',[]),cluster_assessments=case.get('cluster_assessments',[]),
        independent_reviews=basis.get('independent_reviews'),
        qualification='Frozen at export acceptance; supplemental records remain provisional. Integrity is not corroboration or a finding.'))


def _text(value):
    return escape(str(value),quote=True)


class _HTML:
    def __init__(self,budget,parts=()):
        self.budget=budget;self.content=bytearray();self.extend(parts)

    def append(self,part):
        raw=part.encode('utf-8')
        if len(self.content)+len(raw)>self.budget:
            raise Capacity('Summary exceeds the combined export output budget')
        self.content.extend(raw)

    def extend(self,parts):
        for part in parts:self.append(part)


def _details(label, value, budget=MAX_EXPORT_BYTES):
    section=_HTML(budget,['<details><summary>'+_text(label)+'</summary><pre>'])
    for chunk in json.JSONEncoder(ensure_ascii=False,allow_nan=False,sort_keys=True,indent=2).iterencode(value):
        section.append(_text(chunk))
    section.append('</pre></details>')
    return section.content.decode('utf-8')


def readable_summary(package, budget=MAX_EXPORT_BYTES):
    """Render only the public accepted package, with no active URLs or resources."""
    def details(label,value):return _details(label,value,budget)
    case=package['case'];manifest=package['machine_manifest'];parts=_HTML(budget,[
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta http-equiv="Content-Security-Policy" content="'+escape(CSP,quote=False)+'">',
        '<meta name="viewport" content="width=device-width, initial-scale=1"><title>Frozen case investigation</title></head><body>',
        '<h1>'+_text(case['title'])+'</h1>',
        '<p>Frozen investigation packet. Screening patterns and recorded opinions do not establish fraud, improper payment or loss. Different accounts alone do not establish independent people.</p>',
        '<dl><dt>Case</dt><dd>'+_text(case['case_id'])+'</dd><dt>Case version</dt><dd>'+_text(package['case_version'])+'</dd>',
        '<dt>Recorded workflow state</dt><dd>'+_text(case['state'])+'</dd><dt>Frozen basis hash</dt><dd>'+_text(package['basis_hash'])+'</dd></dl>',
        '<p>The recorded workflow state is historical. Independent-review qualification below was evaluated at export acceptance, and is not a current identity or readiness attestation.</p>',
        '<p>Counts are released claim lines. Service units: unknown. Hours, visits, payer state and improper payment are not established by national aggregates. Beneficiary denominators are unavailable in the native row map.</p>'])
    if case.get('oig_refs'):
        parts.append(details('Exclusion source editions and matched roles',case['oig_refs']))
    for item in manifest['provider_dossiers']:
        subject=item['subject'];calc=item['calculation']
        neutral=calc.get('outcome')=='unclassified'
        question='Review question' if neutral else 'Screening hypothesis'
        measurement='Monthly counts and median' if neutral else 'Exact median, ratios and trigger'
        parts.extend(['<section><h2>Provider '+_text(subject['npi'])+' / '+_text(subject['code'])+'</h2>',
            '<p>'+question+': '+_text(item['hypothesis'])+'</p>',
            '<p>Original dossier window: '+_text(item['window']['start_month'])+' to '+_text(item['window']['end_month'])+'. Intake status: '+_text(item['review_status'])+'.</p>',
            '<table><caption>Exact nine-month released-line calculation</caption><thead><tr><th>Month</th><th>Window</th><th>Released lines</th></tr></thead><tbody>'])
        for phase in ('baseline','scoring'):
            for month,count in zip(calc[phase+'_months'],calc[phase+'_counts']):
                parts.append('<tr><td>'+_text(month)+'</td><td>'+phase+'</td><td>'+_text(count)+'</td></tr>')
        parts.extend(['</tbody></table>',details(measurement,calc),
            '<p>Complete original source cells in machine manifest: '+_text(item['row_count'])+'. Dataset revision: '+_text(item['source']['revision_id'])+'. Source SHA-256: '+_text(item['source']['sha256'])+'.</p>',
            details('Selection and source provenance',dict(selection=item['selection_provenance'],source=item['source'],row_map=item['row_map'],manifest=item['manifest_artifact'],rule=item['rule'])),
            details('Growth episode', item['episode']) if 'episode' in item else '',
            details('Source limitations and model / peer context',dict(limitations=item['limitations'],model=item['model_context'],peer=item['peer_context'])),'</section>'])
    parts.append('<h2>Investigation work</h2><p>Draft record requests send nothing. Receiving a file does not resolve an evidence gap or qualify corroboration. Supplemental contents are not promoted to source facts.</p>')
    for label,key in [('Analyst notes','notes'),('Tracked record requests','evidence_requests'),('Provisional supplemental record metadata and hashes','supplements'),('Provider assessments and temporal reconciliation','provider_assessments'),('Cluster assessments','cluster_assessments')]:
        parts.append(details(label,case.get(key,[])))
    reviews=package.get('independent_reviews') or {};rounds=reviews.get('rounds',[])
    parts.append('<h2>Independent review at export acceptance</h2>')
    if not any(r.get('qualified') for r in rounds):
        parts.append('<p>No qualified independent review at export acceptance. This packet is an unresolved investigation record; it does not claim genuine independent human completion.</p>')
    parts.append('<p>Pending first passes remain concealed at the acceptance cutoff. Disclosed public material hashes use version 1 and can be recomputed from each round\'s frozen_material; internal_material_hash is a separate opaque identity.</p>')
    parts.extend([details('Permitted frozen review results and block reasons',reviews),details('Pinned evidence inventories',dict(source_references=package['source_references'],file_hashes=package['file_hashes'])),
        '<p>Later case edits, rescoring, identity changes or review disclosure do not update this packet.</p></body></html>'])
    return bytes(parts.content)
