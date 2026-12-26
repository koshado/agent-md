When a background job ends, Claude Code sends the session a prompt by itself. It starts with <task-notification>. If that wakes a big session that has been idle for over an hour, the whole context is sent again for nothing.

shared/hooks/handover_guard.py already blocks my own first message in that situation and lets it through when I send it again. Make it block these job notices too, every one of them, however many arrive. The reason should say that a background job ended, with the idle hours and the size as in the message I get now, and that I can start a fresh session from the notes or send a message to resume.

My own messages must work exactly as they do now, whatever notices came before or in between: the first one is blocked, and sending it again goes through. This is for Claude Code only, leave AGY as it is.
