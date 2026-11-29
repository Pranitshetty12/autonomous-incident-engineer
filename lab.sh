#!/bin/sh
# Run an author tool inside the lab image, e.g. ./lab.sh python -m aie.lab.calibrate check
export MSYS_NO_PATHCONV=1
docker build -q -f docker/Dockerfile --target lab -t aie-lab:1 . >/dev/null
exec docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v aie_trees:/trees -v aie_repos:/repos \
  -e LAB_PARALLEL="${LAB_PARALLEL:-2}" aie-lab:1 "$@"
