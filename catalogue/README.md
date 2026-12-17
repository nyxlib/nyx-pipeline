# Official PF catalogue

Canonical endpoint: **https://pfs.nyxlib.org/**

The root must respond with the JSON array in `index.json` and the HTTP media
 type `application/json`. The empty initial catalogue is intentional: no
unpublished repository or tag is advertised as official. Validate entries
against `schema.json` before publication. Each entry has exactly six keys:
`name`, `description`, `URL`, `tag`, `keywords`, `licence`.

`nginx.conf` is an example location configuration for an existing HTTPS
virtual host. DNS, certificate provisioning and publication require access to
the domain owner's infrastructure. They are not performed by the Python server.
