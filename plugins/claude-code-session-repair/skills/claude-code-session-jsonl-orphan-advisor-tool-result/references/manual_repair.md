# Repairing by hand (only if Python is not available)

1. Quit the stuck session. Copy the file: `cp "$SF" "$SF.bak-$(date +%Y%m%d-%H%M%S)"`.
2. Find the lines: `grep -n "srvtoolu_<id>" "$SF" | cut -d: -f1`. Act only on the lines that hold a
   `"type":"server_tool_use"` block with that id, or a `*_tool_result` block with
   `"tool_use_id":"<id>"`. Other lines are usually the recorded error text.
3. **Replace, do not delete.** In each of those two lines, replace the one block inside
   `message.content` with `{"type":"text","text":"(removed)"}`. Change nothing else on the line, so
   `uuid` and `parentUuid` stay as they are.
4. Find the line numbers again right before editing. A failed `/compact` or resume adds lines to the
   file, and old numbers then point at the wrong lines.
5. Check every line is still valid JSON, then resume.
