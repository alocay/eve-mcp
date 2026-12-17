"""MCP Bundle entry point: run the eve-mcp server over stdio."""

import sys

from eve_mcp.__main__ import main

sys.exit(main(["serve"]))
