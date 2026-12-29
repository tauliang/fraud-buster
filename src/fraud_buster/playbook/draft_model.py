"""Operator-approved local structured inference. No proxy, redirects, tools or external hosts."""
from dataclasses import asdict, dataclass
from http.client import HTTPConnection
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.playbook.drafts import Trial


class Configuration(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    approved: dict[Annotated[str,Field(pattern=r'^[0-9a-f]{64}$')], Literal['synthetic','public']] = Field(
        min_length=1,max_length=4096)
    trial_id: str = Field(pattern=r'^[a-zA-Z0-9_.-]{1,100}$')
    port: int = Field(ge=1, le=65535)
    model: str = Field(pattern=r'^[a-zA-Z0-9_.:/-]{1,128}$')


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('Duplicate key')
    return dict(pairs)


@dataclass(frozen=True)
class LocalModel:
    port: int
    model: str

    def __call__(self, facts):
        answer = self.choose('draft_focus', ('units', 'mix'),
            'Choose which alternative to check first. Compare the minimum released-line count in '
            'the last three months with twice the earlier median. Choose units to check a '
            'reporting-unit change or mix to check a service-mix change. Return only JSON.',
            dict(minimum=facts.minimum,twice_median=facts.twice_median))
        return asdict(facts) | {'focus': answer}

    def choose(self, name, options, instruction, counts):
        """One enumerated choice. Never accept model-supplied claims or citations."""
        schema = {'type':'object', 'additionalProperties':False, 'required':['focus'],
                  'properties':{'focus':{'type':'string','enum':list(options)}}}
        task = dict(model=self.model, stream=False, temperature=0, max_tokens=32,
            response_format={'type':'json_schema','json_schema':{
                'name':name, 'strict':True, 'schema':schema}},
            messages=[{'role':'system','content':instruction},
                {'role':'user','content':json.dumps(counts)}])
        connection = HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            connection.request('POST','/v1/chat/completions',json.dumps(task),{'Content-Type':'application/json'})
            response = connection.getresponse()
            if response.status != 200:
                raise OSError('Local drafting service unavailable')
            content = response.read(8193)
        finally:
            connection.close()
        if len(content) > 8192:
            raise ValueError('Oversized model response')
        try:
            outer = json.loads(content, object_pairs_hook=_unique)
            if outer.get('model') != self.model:
                raise ValueError('Unexpected model version')
            choice, = outer['choices']
            message = choice['message']
            if (choice.get('finish_reason', 'stop') != 'stop' or message.get('role', 'assistant') != 'assistant'
                    or any(message.get(k) for k in ('tool_calls','function_call','refusal'))):
                raise ValueError('Model did not return a complete answer')
            answer = json.loads(message['content'], object_pairs_hook=_unique)
            if type(answer) is not dict or answer.keys() != {'focus'} or answer['focus'] not in options:
                raise ValueError('Unverified model output')
        except (AttributeError, KeyError, TypeError, RecursionError, ValueError):
            raise ValueError('Unverified model response') from None
        return answer['focus']


def load_trial(path):
    path = Path(path)
    if not path.is_absolute() or not path.is_file() or path.stat().st_size > 1024**2:
        raise ValueError('An absolute operator trial configuration file is required')
    config = Configuration.model_validate(json.loads(path.read_bytes(), object_pairs_hook=_unique))
    return Trial(config.approved, LocalModel(config.port, config.model), 'focus-v1/'+config.model, config.trial_id)
