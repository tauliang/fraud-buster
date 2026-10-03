"""Registered query inputs; neither SQL nor resource ceilings are client inputs."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from fiscal_sentry.api.read_routes import months
from fiscal_sentry.curation.common import npi
from fiscal_sentry.quality.contracts import Hash, Text


class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)


class Provider(Strict):
    npi: str
    role: Literal['billing']
    dataset: Literal['hcpcs']

    @model_validator(mode='after')
    def valid_npi(self):
        if npi(self.npi)[1]!='structurally_valid': raise ValueError('Invalid billing NPI')
        return self


class History(Provider):
    start_month: str
    end_month: str

    @model_validator(mode='after')
    def interval(self):
        months(self.start_month,self.end_month)
        return self


class Cells(Strict):
    signal_id: Hash


TEMPLATES={'provider_history_detail':History,'contributing_cells':Cells,'relationship_neighborhood':Provider}
TEMPLATE_VERSION='count-query-v1'


class QueryRequest(Strict):
    endpoint: Literal['query']
    template_id: Literal['provider_history_detail','contributing_cells','relationship_neighborhood']
    snapshot_id: Hash
    parameters: dict[str,object]

    @model_validator(mode='after')
    def registered(self):
        self.parameters=TEMPLATES[self.template_id].model_validate(self.parameters).model_dump()
        return self


class RuleVersion(Strict):
    rule_id: Literal['R001']
    rule_hash: Hash
    config_hash: Hash


class AnalysisRequest(Strict):
    endpoint: Literal['analysis']
    revision_ids: list[Hash]=Field(min_length=1,max_length=32)
    reference_ids: list[Hash]=Field(max_length=32)
    rules: list[RuleVersion]=Field(min_length=1,max_length=10)
    cohort: Text
    partitions: list[str]=Field(default_factory=list,max_length=120)

    @model_validator(mode='after')
    def distinct(self):
        if len(set(self.revision_ids))!=len(self.revision_ids) or len(set(self.reference_ids))!=len(self.reference_ids): raise ValueError('Revision identities must be distinct')
        if len({(r.rule_hash,r.config_hash) for r in self.rules})!=len(self.rules): raise ValueError('Rule configurations must be distinct')
        for month in self.partitions: months(month,month)
        self.revision_ids.sort();self.reference_ids.sort();self.partitions.sort()
        self.rules.sort(key=lambda r:(r.rule_hash,r.config_hash))
        return self
