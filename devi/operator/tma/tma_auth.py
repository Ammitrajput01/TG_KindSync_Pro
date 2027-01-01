# -*- coding: utf-8 -*-
"""
Devi Operator TMA 8.0 Cryptographic Authentication & Biometric Gatekeeper
Implements official Telegram WebApp HMAC-SHA256 initData validation with auth_date replay guard.
Architect: Dr. Amit Singh (Kind Doctor) · @Kinddoctor4u
"""

import hashlib
import hmac
import json
import time
import urllib.parse
from typing import Any, Dict, Optional, Tuple

MASTER_ADMIN_IDS = (1553619403, 759038032)


def verify_tma_init_data(
    init_data_raw: str,
    bot_token: str,
    max_age_sec: int = 86400,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """
    Validates Telegram WebApp initData string using official Telegram Bot API specification:
    secret_key = HMAC_SHA256("WebAppData", bot_token)
    data_check_string = sorted_key_value_pairs_separated_by_newlines
    hash = HMAC_SHA256(secret_key, data_check_string)
    Also rejects duplicate query keys and stale/expired auth_date payloads.
    """
    if not init_data_raw or not bot_token:
        return False, None, "Missing initData or bot_token"

    try:
        parsed_data = urllib.parse.parse_qsl(init_data_raw, keep_blank_values=True)
        seen_keys = set()
        data_dict: Dict[str, str] = {}
        for k, v in parsed_data:
            if k in seen_keys:
                return False, None, f"Duplicate key in initData: {k}"
            seen_keys.add(k)
            data_dict[k] = v

        received_hash = data_dict.pop("hash", None)
        if not received_hash:
            return False, None, "Missing hash in initData"

        auth_date_raw = data_dict.get("auth_date")
        if auth_date_raw is None or not str(auth_date_raw).isdigit():
            return False, None, "Missing or invalid auth_date in initData"
        auth_date = int(auth_date_raw)
        if max_age_sec > 0 and abs(time.time() - auth_date) > max_age_sec:
            return False, None, "Expired initData (auth_date out of window)"

        sorted_pairs = sorted(data_dict.items(), key=lambda x: x[0])
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted_pairs)

        secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
        computed_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

        if not hmac.compare_digest(computed_hash, received_hash):
            return False, None, "Invalid cryptographic HMAC signature"

        user_raw = data_dict.get("user")
        user_obj = json.loads(user_raw) if user_raw else {}

        return True, user_obj, "Valid TMA Session"

    except Exception as e:
        return False, None, f"TMA Auth Error: {str(e)}"


def is_master_admin(user_id: int) -> bool:
    """Verifies whether user_id belongs strictly to the two immutable numeric Master Admin IDs."""
    return int(user_id) in MASTER_ADMIN_IDS
