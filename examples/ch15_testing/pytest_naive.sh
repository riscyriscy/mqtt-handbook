#!/bin/sh
# Run the two tests that need the corrected client against the first version of the client (d1_client_naive.c).
# Both fail, which is the result that this script shows, so it always exits with status 0.
HERE=$(cd "$(dirname "$0")" && pwd)
echo '$ D1_SOURCE=d1_client_naive.c python3 -m pytest -v --no-header -k "waiting or oversize"'
D1_SOURCE=d1_client_naive.c python3 -m pytest -p no:cacheprovider -v --no-header -k "waiting or oversize" "$HERE" 2>&1 \
    | grep -E "PASSED|FAILED|passed|failed|^E  " | sed -E 's/ +\[ *[0-9]+%\]//'
exit 0
