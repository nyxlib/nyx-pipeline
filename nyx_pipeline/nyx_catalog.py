# -*- coding: utf-8 -*-
########################################################################################################################

import json
import urllib.parse

import httpx
import pydantic

########################################################################################################################

import nyx_pipeline.nyx_common as common
import nyx_pipeline.nyx_config as config_module
import nyx_pipeline_pf as pf

########################################################################################################################

class Entry(pf.Model):
    """The official Nyx catalogue entry contract."""

    name: str
    description: str
    URL: str
    tag: str
    keywords: list[str]
    licence: str

########################################################################################################################

class CatalogManager:
    """Manage validated static JSON catalogues without installing code."""

    ####################################################################################################################

    def __init__(self, config, database):
        """Ensure the official catalogue exists."""

        self.config = config
        self.database = database

        try:
            record = database.get('catalogs', 'official')

            if record['URL'] != config_module.CATALOG_URL:
                database.update('catalogs', 'official', URL = config_module.CATALOG_URL)

        except KeyError:
            database.put('catalogs', dict(id = 'official', name = 'Nyx', URL = config_module.CATALOG_URL, entries = []))

    ####################################################################################################################

    def register(self, name: str, url: str) -> dict:
        """Register a catalogue from an explicitly approved HTTPS host."""

        self.check_url(url)

        return self.database.put(
            'catalogs',
            dict(
                id = common.new_id(),
                name = name,
                URL = url,
                entries = [],
            ),
            create = True,
        )

    ####################################################################################################################

    def check_url(self, url: str) -> None:
        """Restrict catalogue network requests to approved HTTPS hosts."""

        parsed = urllib.parse.urlsplit(url)

        if (parsed.scheme != 'https' or parsed.hostname not in self.config.catalog_hosts or
                parsed.username or parsed.password or parsed.fragment):
            raise ValueError('Catalogue URL is not approved')

    ####################################################################################################################

    def refresh(self, id: str) -> dict:
        """Fetch and validate a bounded response, retaining the previous good cache on failure."""

        ################################################################################################################
        # VALIDATE CATALOGUE SOURCE                                                                                    #
        ################################################################################################################

        record = self.database.get('catalogs', id)
        self.check_url(record['URL'])

        try:

            ############################################################################################################
            # DOWNLOAD BOUNDED JSON                                                                                    #
            ############################################################################################################

            with httpx.stream(
                'GET',
                record['URL'],
                timeout = 20,
                follow_redirects = False,
                trust_env = False,
            ) as response:

                response.raise_for_status()

                if response.headers.get('content-type', '').split(';')[0].strip() != 'application/json':
                    raise ValueError('Catalogue must return application/json')

                data = bytearray()

                for chunk in response.iter_bytes():

                    data.extend(chunk)

                    if len(data) > 4 * 1024 * 1024:
                        raise ValueError('Catalogue response too large')

            ############################################################################################################
            # VALIDATE AND UPDATE CACHE                                                                                #
            ############################################################################################################

            entries = pydantic.TypeAdapter(list[Entry]).validate_python(json.loads(data))

            return self.database.update('catalogs', id, entries = [item.model_dump() for item in entries],
                                        refreshed_at = common.timestamp(), error = None)

        except Exception as error:

            self.database.update('catalogs', id, error = str(error))

            raise

########################################################################################################################
