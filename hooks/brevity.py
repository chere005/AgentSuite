#!/usr/bin/env python3
"""Claude Stop hook. Warn by default; AGENTSUITE_BREVITY_MODE=block opts into enforcement."""
import json
import os
from pathlib import Path
import re
import sys


EXPLANATION_REQUEST = re.compile(
    r"(?:^|[.!?][ \t]+)[ \t]*(?:"
    r"(?:(?:can|could|would|will) you\s+)?(?:please\s+)?"
    r"(?:explain|walk me through|tell me (?:why|how))\b"
    r"|(?:why|how)\b"
    r"|what(?:['’]s|\s+(?:is|are|was|were|do|does|did|happened|changed))\b"
    r")", re.IGNORECASE | re.MULTILINE)


def transcript_messages(event):
    last = {"assistant": "", "user": ""}
    try:
        with Path(event["transcript_path"]).open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(record, dict) or record.get("isMeta") or record.get("isSidechain"):
                    continue
                role, message = record.get("type"), record.get("message")
                if role not in ("assistant", "user") or not isinstance(message, dict):
                    continue
                content = message.get("content", "")
                if isinstance(content, list):
                    blocks = [block for block in content if isinstance(block, dict)]
                    # Claude also records tool results as user messages.
                    if role == "user" and any(block.get("type") == "tool_result" for block in blocks):
                        continue
                    content = "\n".join(block["text"] for block in blocks
                        if block.get("type") == "text" and isinstance(block.get("text"), str))
                if isinstance(content, str) and content.strip():
                    last[role] = content
    except (OSError, KeyError, TypeError):
        pass
    return last


def prose_lines(message):
    lines, fence = [], None
    for line in message.splitlines():
        marker = re.match(r"^\s*(`{3,}|~{3,})(.*)$", line)
        if marker:
            token, suffix = marker.groups()
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence) and not suffix.strip():
                fence = None
            continue
        if fence is not None or not line.strip() or line.lstrip().startswith("|"):
            continue
        if re.fullmatch(r"(?:[A-Za-z]:[\\/]|/)[^\r\n]*", line.strip()):
            continue
        lines.append(line)
    return lines


def main():
    mode = os.environ.get("AGENTSUITE_BREVITY_MODE", "warn")
    if mode == "off":
        return
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict) or event.get("stop_hook_active"):
            return
        # Stop can arrive before the current response is flushed to the transcript.
        current = event.get("last_assistant_message")
        transcript = None
        if not isinstance(current, str):
            transcript = transcript_messages(event)
            current = transcript["assistant"]
        lines = prose_lines(current)
    except (ValueError, TypeError, AttributeError):
        return
    if len(lines) <= 6 and len("\n".join(lines)) <= 700:
        return
    if transcript is None:
        transcript = transcript_messages(event)
    if EXPLANATION_REQUEST.search("\n".join(prose_lines(transcript["user"]))):
        return
    reason = "Keep the reply concise. Retain requested detail, blockers, and material verification limits."
    result = {"decision": "block", "reason": reason} if mode == "block" else {"systemMessage": reason}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
