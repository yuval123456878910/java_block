"""Claude Code runs this before it edits a file (see hooks in terminal.py). It asks FTC Blocks whether somebody who has the file open allows that.

If anything goes wrong here, Claude Code goes on as usual and asks its own question.
"""

import json
import os
import sys
import urllib.request


def main():
    try:
        call = json.load(sys.stdin)
        body = json.dumps(dict(tool=call.get("tool_name"), given=call.get("tool_input"))).encode()
        ask = urllib.request.Request(os.environ["FTCBLOCKS_ASK"], body, {"X-Token": os.environ["FTCBLOCKS_ASK_KEY"]})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # it is on this computer
        with opener.open(ask, timeout=620) as r:
            got = json.load(r)
    except Exception:
        return
    if got.get("decision"):
        print(json.dumps(dict(hookSpecificOutput=dict(hookEventName="PreToolUse", permissionDecision=got["decision"], permissionDecisionReason=got["reason"]))))


if __name__ == "__main__":
    main()
