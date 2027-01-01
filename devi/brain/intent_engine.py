"""
DEVI Intent Engine
Parses user intent with word-boundary regexes and negation guards (no substring collisions).
"""

import re
from typing import Any, Dict

_NEGATION_RE = re.compile(r"\b(?:don't|dont|do not|never|mat|nahi|not)\b", re.IGNORECASE)
_RESEARCH_RE = re.compile(r"\bresearch\s+(.+)", re.IGNORECASE)
_FIND_RE = re.compile(r"^(?:find|search\s+file)\s+(.+)", re.IGNORECASE)
_APPROVE_RE = re.compile(r"^approve\s+(\d+)\b", re.IGNORECASE)
_REJECT_RE = re.compile(r"^reject\s+(\d+)\b", re.IGNORECASE)


def _has_any_word(text: str, words: tuple[str, ...]) -> bool:
    pattern = r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b"
    return bool(re.search(pattern, text, flags=re.IGNORECASE))


class IntentEngine:
    def parse_intent(self, user_input: str) -> Dict[str, Any]:
        raw = (user_input or "").strip()
        text = raw.lower()
        negated = bool(_NEGATION_RE.search(text))

        if _has_any_word(text, ("benchmark", "self eval", "test yourself", "evaluate yourself", "eval")):
            return {"intent": "RUN_BENCHMARK", "raw": raw}

        m_res = _RESEARCH_RE.search(raw)
        if m_res:
            return {"intent": "RESEARCH_TOPIC", "topic": m_res.group(1).strip()}

        if _has_any_word(text, ("discover skills", "find new skills", "search skills", "learn new")):
            return {"intent": "DISCOVER_SKILLS", "raw": raw}

        if _has_any_word(text, ("health", "ram", "cpu", "memory", "system status", "diagnostics")):
            return {"intent": "CHECK_HEALTH", "raw": raw}

        if _has_any_word(text, ("logs", "check logs", "errors", "check errors", "check error", "recent errors", "tail log", "kya error", "koi error", "dlq")):
            return {"intent": "INSPECT_LOGS", "raw": raw}

        m_find = _FIND_RE.match(raw)
        if m_find:
            return {"intent": "SEARCH_FILES", "pattern": m_find.group(1).strip()}

        if _has_any_word(text, ("skills", "capabilities", "kya kar sakti ho", "what can you do")):
            return {"intent": "LIST_SKILLS", "raw": raw}

        if _has_any_word(text, ("proposals", "upgrades", "pending upgrades")):
            return {"intent": "VIEW_PROPOSALS", "raw": raw}

        m_app = _APPROVE_RE.match(raw)
        if m_app:
            return {"intent": "APPROVE_PROPOSAL", "proposal_id": int(m_app.group(1))}

        m_rej = _REJECT_RE.match(raw)
        if m_rej:
            return {"intent": "REJECT_PROPOSAL", "proposal_id": int(m_rej.group(1))}

        if not negated and _has_any_word(text, (
            "kill", "killall", "kill all", "kill python", "force stop", "stop all",
            "unlock db", "database lock", "database is locked", "db unlock",
            "kill karo", "band karo", "process kill", "stuck ho gya", "stuck ho gaya", "terminate",
        )):
            return {"intent": "KILL_PROCESSES", "raw": raw, "requires_confirm": True}

        if not negated and _has_any_word(text, (
            "clean history", "clear history", "reset history", "wipe history", "purge history",
            "delete history", "history clean", "history clear", "history delete",
            "history saaf", "history reset", "history mita", "history wipe", "saaf karo history",
        )):
            return {"intent": "CLEAN_HISTORY", "raw": raw, "requires_confirm": True}

        if _has_any_word(text, (
            "status", "level", "autonomy", "speed", "velocity", "progress", "forwarding",
            "kya ho rha", "kya ho raha", "kya chal rha", "kya chal raha",
            "kaisa chal", "kaisi chal", "update", "kya update", "sab theek",
        )):
            return {"intent": "SHOW_STATUS", "raw": raw}

        return {"intent": "CONVERSATION", "raw": raw}
