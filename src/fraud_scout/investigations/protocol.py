"""Freeze operator policy without reading or changing source observations."""
from fraud_scout.investigations.contracts import InvestigationConfig, Settings, make_manifest, validate_manifest


def freeze_protocol(config,settings):
    Settings.model_validate(settings)
    cfg=InvestigationConfig.model_validate(config).model_dump(mode='json')
    return make_manifest('protocol',cfg,{'config':cfg})


def public_summary(manifest):
    value=validate_manifest(manifest)
    return {key:value[key] for key in ('stage','state','manifest_id','config_hash','as_of','coverage','reasons')}
