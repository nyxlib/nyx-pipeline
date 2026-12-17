# -*- coding: utf-8 -*-
########################################################################################################################

import typing

import pydantic

########################################################################################################################

import nyx_pipeline_pf.nyx_descriptor as descriptor_model
import nyx_pipeline_pf.nyx_environment as env_model
import nyx_pipeline_pf.nyx_model as model

########################################################################################################################

class Endpoint(model.Model):
    """Reference to a named node slot."""

    node: model.Identifier
    slot: model.Identifier

########################################################################################################################

class Connection(model.Model):
    """Directed edge from an output to an input."""

    source: Endpoint
    target: Endpoint

########################################################################################################################

class Node(model.Model):
    """Occurrence of an executable PF, optionally awaiting installation."""

    id: model.Identifier
    installation_id: model.Identifier
    pf: model.Identifier
    pending_descriptor: descriptor_model.Descriptor | None = None
    parameters: dict[model.Identifier, typing.Any] = pydantic.Field(default_factory = dict)
    position: dict[str, float] = pydantic.Field(default_factory = dict)
    label: str = ''
    group: str = ''
    environment: env_model.Environment = pydantic.Field(default_factory = dict)

    ####################################################################################################################

    @pydantic.model_validator(mode = 'before')
    @classmethod
    def read_legacy_node(cls, value):
        """Discard the obsolete empty alias field of installed PF nodes."""

        if isinstance(value, dict) and 'dependency' in value and value['dependency'] is None:
            value = {key: item for key, item in value.items() if key != 'dependency'}

        if isinstance(value, dict) and value.get('installation_id', '').startswith('nyx.builtin.'):

            parameters = value.get('parameters', {})

            if 'slot_type' in parameters:
                value = dict(value, parameters = {key: item for key, item in parameters.items() if key != 'slot_type'})

        return value

########################################################################################################################

class Graph(model.Model):
    """Pipeline graph with explicit external input and output bindings."""

    schema_version: typing.Literal[1] = 1
    name: str = ''
    description: str = ''
    environment: env_model.Environment = pydantic.Field(default_factory = dict)
    nodes: list[Node] = pydantic.Field(max_length = 10000)
    connections: list[Connection] = pydantic.Field(default_factory = list, max_length = 50000)
    inputs: dict[model.Identifier, list[Endpoint]] = pydantic.Field(default_factory = dict)
    outputs: dict[model.Identifier, Endpoint] = pydantic.Field(default_factory = dict)

    ####################################################################################################################

    @pydantic.model_validator(mode = 'before')
    @classmethod
    def read_legacy_graph(cls, value):
        """Discard obsolete empty boundary fields of ordinary saved workflows."""

        if isinstance(value, dict):
            value = {key: item for key, item in value.items()
                     if not (key in ('input_bindings', 'output_bindings') and item == {})}

        return value

########################################################################################################################
