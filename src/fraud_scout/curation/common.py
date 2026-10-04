"""Value normalization shared by source-specific adapters."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class NormalizationPolicy(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    version: str = Field(min_length=1, pattern=r'^\S+$')
    sentinel_dates: list[str] = Field(default_factory=list)
    end_mode: Literal['unsupported', 'inclusive'] = 'unsupported'
    absent_end_open: bool = False
    currency_assumption: str | None = None

    @field_validator('sentinel_dates')
    @classmethod
    def valid_dates(cls, values):
        for value in values:
            if date.fromisoformat(value).isoformat() != value:
                raise ValueError('Sentinels must use ISO calendar dates')
        return values


def identifier(value):
    if value is None or isinstance(value, str) and not value.strip():
        return None, 'missing'
    if not isinstance(value, str):
        return None, 'malformed'
    return value.strip(), 'present'


def npi(value):
    text, status = identifier(value)
    if status != 'present':
        return text, status
    if text == '0000000000':
        return text, 'placeholder'
    if not re.fullmatch(r'[12][0-9]{9}', text):
        return text, 'malformed'
    # CMS Luhn check includes the 80840 prefix, independent of registry lookup.
    total = 0
    for index, digit in enumerate(reversed('80840' + text)):
        number = int(digit) * (2 if index % 2 else 1)
        total += number - 9 if number > 9 else number
    return text, 'check_digit_failed' if total % 10 else 'structurally_valid'


def normalize_npi(result, row, field):
    value, status = npi(row[field])
    result.update({field+'_raw': row[field], field: value, field+'_status': status,
                   field+'_registry_status': 'unresolved'})
    if status != 'structurally_valid':
        result['flags'].append(field+':'+status)


def month(value):
    if value is None or value == '':
        return None, 'missing'
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}', value):
        return None, 'malformed'
    try:
        return date.fromisoformat(value+'-01'), 'valid'
    except ValueError:
        return None, 'malformed'


def count(value):
    if value is None:
        return None, 'missing'
    if type(value) is not int or not 0 <= value < 2**63:
        return None, 'invalid'
    return value, 'valid'


def amount(value):
    if value is None:
        return None, 'missing', None
    if isinstance(value, bool) or not isinstance(value, (float, int, str, Decimal)):
        return None, 'malformed', None
    try:
        original = Decimal(str(value))
    except InvalidOperation:
        return None, 'malformed', None
    if not original.is_finite():
        return None, 'nonfinite', None
    if original.copy_abs() >= Decimal('1e36'):
        return None, 'overflow', None
    with localcontext() as context:
        context.prec = max(50, len(original.as_tuple().digits)+2)
        rounded = original.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        if rounded.copy_abs() >= Decimal('1e36'):
            return None, 'overflow', None
        return rounded, 'valid', str(original-rounded)


def calendar_date(value, policy):
    if value is None or value == '':
        return None, 'missing'
    try:
        if isinstance(value, datetime):
            raise ValueError('Timestamp is not a calendar date')
        parsed = value if isinstance(value, date) else date.fromisoformat(value)
        if isinstance(value, str) and value != parsed.isoformat():
            raise ValueError('Date must be ISO calendar form')
    except (TypeError, ValueError):
        return None, 'malformed'
    if parsed.isoformat() in policy.sentinel_dates:
        return None, 'sentinel'
    return parsed, 'valid'
