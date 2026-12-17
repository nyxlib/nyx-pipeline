# -*- coding: utf-8 -*-
########################################################################################################################

import pydantic

########################################################################################################################

import nyx_pipeline_pf.nyx_environment as environment

########################################################################################################################

def resolve(bindings: dict) -> dict[str, str]:
    """Validate the frozen task bindings and return their literal process values."""

    try:

        values = pydantic.TypeAdapter(environment.Environment).validate_python(bindings)

    except pydantic.ValidationError:

        raise ValueError('Invalid environment bindings (name, value or reserved variable)') from None

    return {name: binding.value for name, binding in values.items()}

########################################################################################################################

def with_defaults(expanded: dict, bindings: dict) -> dict:
    """Apply run-scoped defaults below workflow and node bindings without mutating the published graph."""

    defaults = {name: dict(value = value) for name, value in resolve(bindings).items()}

    tasks = {name: dict(item, environment = {**defaults, **item.get('environment', {})})
             for name, item in expanded['tasks'].items()}

    return dict(expanded, tasks = tasks)

########################################################################################################################
