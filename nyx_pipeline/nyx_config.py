# -*- coding: utf-8 -*-
########################################################################################################################

import os
import pathlib
import re
import shutil
import sys

import psutil
import pydantic

########################################################################################################################

CATALOG_URL = 'https://pfs.nyxlib.org/'
CATALOG_HOST = 'pfs.nyxlib.org'

########################################################################################################################

class Config(pydantic.BaseModel):
    """Local server settings; credentials are provided outside the database."""

    model_config = pydantic.ConfigDict(extra = 'forbid')

    root: pathlib.Path
    dataset_roots: list[pathlib.Path] = pydantic.Field(default_factory = list)
    threads: int = pydantic.Field(default_factory = lambda: os.cpu_count() or 1, ge = 1)
    mem_mb: int = pydantic.Field(default_factory = lambda: psutil.virtual_memory().total // 1048576, ge = 1)
    max_runs: int = pydantic.Field(default = 2, ge = 1)
    git_hosts: list[str] = pydantic.Field(default_factory = lambda: ['github.com', 'gitlab.com'])
    catalog_hosts: list[str] = pydantic.Field(default_factory = lambda: [CATALOG_HOST])
    local_repositories: bool = False
    development: bool = False
    sdk_path: pathlib.Path | None = None
    snakemake: str = 'snakemake'
    sandbox: str = 'bwrap'
    allow_network: bool = False
    nyx_url: str = 'mqtt://127.0.0.1:1883'
    nyx_device: str = 'PIPELINE_SERVER'
    nyx_username: str | None = None
    nyx_password: str | None = pydantic.Field(default = None, repr = False)

    ####################################################################################################################

    @pydantic.model_validator(mode = 'after')
    def validate_config(self):
        """Normalize storage roots and require explicit development opt-in."""

        ################################################################################################################
        # NORMALIZE PATHS                                                                                              #
        ################################################################################################################

        self.root = self.root.resolve()
        self.dataset_roots = [path.resolve() for path in self.dataset_roots]

        ################################################################################################################
        # VALIDATE SECURITY POLICY                                                                                     #
        ################################################################################################################

        if not self.nyx_url.strip():
            raise ValueError('A Nyx MQTT broker URL is required')

        if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', self.nyx_device) is None:
            raise ValueError('Invalid Nyx device identifier')

        if self.local_repositories and not self.development:
            raise ValueError('Local repositories are restricted to development mode')

        if any(character in str(self.root) for character in '{}\n\r'):
            raise ValueError('Storage root cannot contain Snakemake wildcard or newline characters')

        ################################################################################################################
        # CHECK PRODUCTION DEPENDENCIES                                                                                #
        ################################################################################################################

        if not self.development:

            if sys.platform != 'linux' or shutil.which(self.sandbox) is None:
                raise ValueError('Production mode requires Linux and bubblewrap')

            if shutil.which(self.snakemake) is None:
                raise ValueError('Production mode requires Snakemake')

        return self

########################################################################################################################
