"""Strict policy and scope contracts; no implicit live qualification."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

Hash = Annotated[str, Field(pattern=r'^[0-9a-f]{64}$')]
Text = Annotated[str, Field(min_length=1, pattern=r'^\S.*\S$|^\S$')]
Capability = Literal['count_history','monetary_comparison','product_analysis','reference_context']
Check = Literal['passed','failed','not_evaluated']


class Scope(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    dataset: Literal['hcpcs','ndc','enrollment','revoked']
    program: Literal['Medicaid','Medicare']
    provider_role: Literal['billing','provider']
    revision_ids: list[Hash] = Field(min_length=1)
    cohort: Text

    @model_validator(mode='after')
    def consistent(self):
        if self.program != ('Medicare' if self.dataset=='revoked' else 'Medicaid'):
            raise ValueError('Program does not match dataset')
        if self.provider_role != ('billing' if self.dataset in ('hcpcs','ndc') else 'provider'):
            raise ValueError('Role does not match source grain')
        if len(set(self.revision_ids)) != len(self.revision_ids):
            raise ValueError('Revision set must be distinct')
        self.revision_ids = sorted(self.revision_ids)
        return self


class QualityPolicy(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    version: Text
    scope: Scope
    minimum_lines: Annotated[StrictInt, Field(ge=0)] | None = None
    minimum_beneficiaries: Annotated[StrictInt, Field(ge=0)] | None = None
    suppression_basis: Text | None = None
    require_reference: bool = False
    max_rows: Annotated[StrictInt, Field(gt=0)] = 100000
    upstream_checks: dict[str, Check] = Field(default_factory=dict)
