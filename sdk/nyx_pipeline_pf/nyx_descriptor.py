# -*- coding: utf-8 -*-
########################################################################################################################

import typing

import pydantic

########################################################################################################################

import nyx_pipeline_pf.nyx_dependency as dependency
import nyx_pipeline_pf.nyx_model as model
import nyx_pipeline_pf.nyx_parameter as parameter
import nyx_pipeline_pf.nyx_slot as slot

########################################################################################################################

class Resources(model.Model):
    """Requested scheduling resources, in cores and MiB."""

    threads: int = pydantic.Field(default = 1, ge = 1)
    mem_mb: int = pydantic.Field(default = 256, ge = 1)

########################################################################################################################

class Descriptor(model.Model):
    """Executable PF contract."""

    schema_version: typing.Literal[1] = 1
    id: model.Identifier
    kind: typing.Literal['executable'] = 'executable'
    name: str
    version: str = pydantic.Field(pattern = r'^\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)*$')
    category: str = 'Utilities'
    description: str = ''
    keywords: list[str] = pydantic.Field(default_factory = list)
    documentation: str | None = None
    inputs: dict[model.Identifier, slot.Slot] = pydantic.Field(default_factory = dict)
    outputs: dict[model.Identifier, slot.Slot] = pydantic.Field(default_factory = dict)
    parameters: dict[model.Identifier, parameter.Parameter] = pydantic.Field(default_factory = dict)
    dependencies: dict[model.Identifier, dependency.Dependency] = pydantic.Field(default_factory = dict)
    resources: Resources = pydantic.Field(default_factory = Resources)
    network: bool = False

    ####################################################################################################################

    @pydantic.model_validator(mode = 'before')
    @classmethod
    def read_legacy_descriptor(cls, value):
        """Accept only the empty graph field written by older executable SDKs."""

        if isinstance(value, dict) and 'graph' in value and value['graph'] is None:
            value = {key: item for key, item in value.items() if key != 'graph'}

        return value

    ####################################################################################################################

    @pydantic.model_validator(mode = 'after')
    def validate_descriptor(self):
        """Require every output to be mandatory."""

        if any(not value.required for value in self.outputs.values()):
            raise ValueError('Outputs must be mandatory')

        return self

    ####################################################################################################################

    def effective_parameters(self, values: dict) -> dict:
        """Resolve defaults and validate all supplied parameters."""

        if not isinstance(values, dict):
            raise ValueError('Parameters must be an object')

        unknown = set(values) - set(self.parameters)

        if unknown:
            raise ValueError(f'Unknown parameters: {sorted(unknown)}')

        result = {}

        for name, declaration in self.parameters.items():

            result[name] = declaration.check(values.get(name, declaration.default))

        return result

########################################################################################################################
