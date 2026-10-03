"""Pure calendar-window evaluation with rational trigger arithmetic."""
from fractions import Fraction
import re

from fiscal_sentry.detection.contracts import Evaluation
from fiscal_sentry.detection.registry import validate_rule


def month_index(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])',value):
        raise ValueError('Month must be YYYY-MM')
    year,month=map(int,value.split('-'))
    if year<1:
        raise ValueError('Calendar year must be positive')
    return (year-1)*12+month-1


def month_name(index):
    if index<0 or index>=9999*12:
        raise ValueError('Window exceeds supported calendar')
    year,month=divmod(index,12)
    return f'{year+1:04}-{month+1:02}'


def exact_value(value,places):
    """Nonnegative rational display, fixed places, half-up; never a trigger input."""
    scaled,remainder=divmod(value.numerator*10**places,value.denominator)
    scaled+=int(2*remainder>=value.denominator)
    digits=str(scaled).zfill(places+1)
    display=digits if not places else digits[:-places]+'.'+digits[-places:]
    return {'numerator':value.numerator,'denominator':value.denominator,'display':display}


def evaluate_growth(months: dict[str,int],end_month: str,rule: dict[str,object]) -> dict[str,object]:
    resolved=validate_rule(rule); config=resolved['config']
    if not isinstance(months,dict):
        raise ValueError('Observed months must be a mapping')
    for month,count in months.items():
        month_index(month)
        if count is not None and (type(count) is not int or count<0):
            raise ValueError('Observed counts must be nonnegative integers or absent')
    end=month_index(end_month)
    names=[month_name(i) for i in range(end-8,end+1)]
    counts=[months.get(m) for m in names]
    missing=[m for m,c in zip(names,counts) if c is None]
    result={'rule_hash':resolved['rule_hash'],'config_hash':resolved['config_hash'],'end_month':end_month,
        'outcome':'not_evaluable','reasons':[],'baseline_months':names[:6],'scoring_months':names[6:],
        'baseline_counts':counts[:6],'scoring_counts':counts[6:],'missing_months':missing,
        'baseline_median':None,'scoring_ratios':[],
        'trigger':{'ratio_multiplier':config['ratio_multiplier'],'minimum_lines':config['minimum_lines'],
            'comparison':'strict_greater_than','display_rounding':'half_up','monthly_passes':[]},'priority_factors':{}}
    previous=[month_name(i-12) if i>=12 else None for i in range(end-2,end+1)]
    result['trigger']['seasonality']={'prior_year_months':previous,
        'prior_year_counts':[months.get(m) if m else None for m in previous],
        'affects_trigger':False,'interpretation':'informational_observed_counts'}
    if missing:
        result['reasons']=['missing_calendar_months']
    else:
        ordered=sorted(counts[:6]); median=Fraction(ordered[2]+ordered[3],2)
        result['baseline_median']=exact_value(median,config['display_decimal_places'])
        if not median:
            result['reasons']=['zero_baseline_median']
        else:
            ratios=[Fraction(count,1)/median for count in counts[6:]]
            passes=[ratio>Fraction(config['ratio_multiplier']) and count>=config['minimum_lines']
                for ratio,count in zip(ratios,counts[6:])]
            result['scoring_ratios']=[exact_value(v,config['display_decimal_places']) for v in ratios]
            result['trigger']['monthly_passes']=passes
            result['priority_factors']={'persistence':sum(passes),
                'minimum_exact_ratio':exact_value(min(ratios),config['display_decimal_places']),
                'total_scoring_lines':sum(counts[6:])}
            result['outcome']='completed_with_signals' if all(passes) else 'completed_without_signals'
            result['reasons']=['persistent_growth'] if all(passes) else ['threshold_not_met']
    return Evaluation.model_validate(result).model_dump()
