import json
from pathlib import Path
import runpy

def test_revoked_multiple_npi_flag_is_not_an_identifier(tmp_path):
    module=runpy.run_path('scripts/qualify_sources.py')
    catalog=json.loads(Path('docs/evidence/hhs-source-manifest.json').read_text())
    sources=module['pinned_sources'](catalog,tmp_path,Path('config/adapters'))
    assert next(s for s in sources if s['key']=='revoked')['npi_columns']==['NPI']
    assert next(s for s in sources if s['key']=='hcpcs')['rows']==238015729

def test_raw_directory_is_explicit_and_environment_configurable(tmp_path):
    import pytest
    module=runpy.run_path('scripts/qualify_sources.py')
    resolve=module['resolve_raw_root']
    first=tmp_path/'first';second=tmp_path/'second';first.mkdir();second.mkdir()
    assert resolve(None,{'HHS_DATA_ROOT':str(first)})==first
    assert resolve(second,{'HHS_DATA_ROOT':str(first)})==second
    with pytest.raises(ValueError):resolve(None,{})
    with pytest.raises(ValueError):resolve(Path('relative'),{})
    link=tmp_path/'link';link.symlink_to(first,target_is_directory=True)
    with pytest.raises(ValueError):resolve(link,{})
