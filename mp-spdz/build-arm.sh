#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/upstream"
test "$(uname -sm)" = 'Darwin arm64'
test "$(git rev-parse HEAD)" = '9f2a641a9427fa01380b262402424798d097c789'
: "${BOOST_PREFIX:?Set BOOST_PREFIX to an absolute Boost 1.77 installation path}"
boost_prefix="$BOOST_PREFIX"
test -f "$boost_prefix/lib/libboost_iostreams.a"
export BOOST_PREFIX="$boost_prefix"
cat > CONFIG.mine <<'CONFIG'
USE_KOS = 1
ARCH = -march=armv8.2-a+crypto
CXX = /usr/bin/clang++
MY_CFLAGS = -I$(BOOST_PREFIX)/include -Wno-error -Wno-enum-constexpr-conversion
MY_LDLIBS = -L$(BOOST_PREFIX)/lib
CONFIG
python3 - <<'PY'
from pathlib import Path
p = Path('Processor/OfflineMachine.hpp')
text = p.read_text()
anchor = '    thread.MC->Check(P);\n'
counter = '    cerr << "Offline reported bytes: " << P.total_comm().sent << endl;\n'
if counter not in text:
    assert text.count(anchor) == 1
    p.write_text(text.replace(anchor, anchor+counter))
PY
cmake -S deps/SimplestOT_C/ref10 -B deps/SimplestOT_C/ref10 \
  -DOC_THIRDPARTY_HINT="$(brew --prefix)" -DCMAKE_POLICY_VERSION_MINIMUM=3.5
gmake -j "${JOBS:-8}" semi2k-party.x semi2k-offline.x
