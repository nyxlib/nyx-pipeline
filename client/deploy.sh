#!/bin/bash

npm i && npm run build && scp ./dist/index.js vps:/var/www/addons.nyxlib.org/addons/nyx-pipeline/latest && tput bel
