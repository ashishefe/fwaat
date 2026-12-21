#!/bin/sh
# Makes fwaat.zip, the file to upload to Claude.
cd "$(dirname "$0")/../skill" && rm -f ../fwaat.zip && zip -qr ../fwaat.zip fwaat -x '*__pycache__*' '*.DS_Store' && ls -la ../fwaat.zip
