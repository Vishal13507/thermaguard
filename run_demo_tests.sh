#!/bin/sh
# Builds the demo page again and checks its calculation: against the Python model, against the real Verilog, and with bugs put in on purpose.
# The page in a real browser: python3 demo/check_in_browser.py
set -e
cd "$(dirname "$0")/model"
python3 make_demo.py
python3 test_demo.py
python3 -c "import final_compare; final_compare.build()" > /dev/null
python3 test_demo.py verilog
python3 test_demo.py break
