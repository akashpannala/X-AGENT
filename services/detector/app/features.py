from __future__ import annotations

import math
import zlib
from collections import Counter
from typing import Any
from urllib.parse import unquote_plus

FEATURE_VERSION = "2"
NGRAM_BUCKET_COUNT = 96
NGRAM_BUCKETS = NGRAM_BUCKET_COUNT * 2

ATTACK_CLASSES = (
    "sql_injection",
    "xss",
    "path_traversal",
    "command_injection",
    "template_injection",
    "sensitive_file_probe",
    "scanner_probe",
    "brute_force",
    "login_enumeration",
    "request_flood",
    "credential_stuffing",
    "distributed_scan",
)
MODEL_CLASSES = ("benign", *ATTACK_CLASSES)

AGGREGATE_FIELDS = (
    "window_seconds",
    "requests",
    "rate",
    "4xx_share",
    "5xx_share",
    "success_share",
    "failed_logins",
    "login_attempts",
    "login_successes",
    "login_failure_share",
    "distinct_paths",
    "sensitive_paths",
    "distinct_sessions",
    "max_session_requests",
    "peak_rps",
    "distinct_user_agents",
    "distinct_methods",
    "post_share",
    "get_share",
    "avg_size",
    "avg_duration_ms",
    "max_duration_ms",
    "avg_path_len",
    "avg_query_len",
    "max_query_len",
    "avg_path_entropy",
    "avg_query_entropy",
    "inter_arrival_mean",
    "global_requests",
    "global_distinct_ips",
    "global_distinct_paths",
    "global_failed_logins",
    "global_login_attempts",
    "global_login_failures",
    "global_login_ips",
    "global_sensitive_paths",
    "global_4xx_share",
    "global_post_share",
    "global_requests_per_ip",
    "global_paths_per_ip",
    "global_login_failures_per_ip",
    "global_distinct_sessions",
    "ip_share_of_global_requests",
)

DERIVED_FIELDS = (
    "requests_per_path",
    "login_failure_rate",
    "login_attempt_share",
    "sensitive_path_share",
    "global_login_ip_share",
    "global_sensitive_share",
    "global_login_failure_share",
    "global_login_attempts_per_ip",
)

KEYWORD_FIELDS = (
    "kw_select",
    "kw_union",
    "kw_from",
    "kw_where",
    "kw_or",
    "kw_and",
    "kw_sleep",
    "kw_benchmark",
    "kw_information_schema",
    "kw_concat",
    "kw_drop",
    "kw_insert",
    "kw_update",
    "kw_delete",
    "kw_exec",
    "kw_waitfor",
    "kw_xp_cmdshell",
    "kw_sql_comment",
    "kw_script",
    "kw_javascript",
    "kw_onerror",
    "kw_onload",
    "kw_alert",
    "kw_img",
    "kw_svg",
    "kw_iframe",
    "kw_document",
    "kw_prompt",
    "kw_confirm",
    "kw_eval",
    "kw_dotdot",
    "kw_encoded_dotdot",
    "kw_etc_passwd",
    "kw_win_ini",
    "kw_proc_self",
    "kw_boot_ini",
    "kw_whoami",
    "kw_cat",
    "kw_ls",
    "kw_curl",
    "kw_wget",
    "kw_bash",
    "kw_powershell",
    "kw_shell",
    "kw_nc",
    "kw_ping",
    "kw_echo",
    "kw_cmd",
    "kw_os_cmd_sep",
    "kw_double_brace",
    "kw_dollar_brace",
    "kw_percent_brace",
    "kw_angle_percent",
    "kw_hash_brace",
    "kw_config",
    "kw_self",
    "kw_request",
    "kw_lipsum",
    "kw_template_math",
    "kw_dotenv",
    "kw_git",
    "kw_aws",
    "kw_credentials",
    "kw_backup",
    "kw_passwd",
    "kw_shadow",
    "kw_wp_admin",
    "kw_phpinfo",
    "kw_svn",
    "kw_htaccess",
    "kw_ds_store",
    "kw_db_ext",
    "kw_ua_suspicious",
)

TEXT_FIELDS = (
    "is_get",
    "is_post",
    "is_put",
    "is_delete",
    "is_head",
    "is_options",
    "is_other_method",
    "status_2xx",
    "status_3xx",
    "status_4xx",
    "status_5xx",
    "is_login_path",
    "is_sensitive_path",
    "path_depth",
    "has_query",
    "query_param_count",
    "path_len",
    "query_len",
    "payload_len",
    "path_entropy",
    "query_entropy",
    "special_ratio",
    "char_single_quote",
    "char_double_quote",
    "char_dash",
    "char_semicolon",
    "char_pipe",
    "char_amp",
    "char_lt",
    "char_gt",
    "char_lparen",
    "char_rparen",
    "char_slash",
    "char_dot",
    "char_percent",
    "char_dollar",
    "char_brace",
    "char_backtick",
    *KEYWORD_FIELDS,
)

NGRAM_FIELDS = tuple(f"ngram_{index:03d}" for index in range(NGRAM_BUCKETS))

FEATURE_NAMES = AGGREGATE_FIELDS + DERIVED_FIELDS + TEXT_FIELDS + NGRAM_FIELDS

SENSITIVE_FRAGMENTS = (
    ".env",
    ".git",
    "aws",
    "credential",
    "backup",
    "passwd",
    "shadow",
    "wp-admin",
    "wp-config",
    "phpinfo",
    ".svn",
    ".htaccess",
    ".ds_store",
    "config",
    "database",
    "dump",
    "secret",
    "id_rsa",
    "authorized_keys",
    ".bak",
    ".sql",
    ".zip",
    ".tar",
    ".gz",
    "server-status",
    "actuator",
    "debug",
    "admin",
    "console",
    "backup",
)

SENSITIVE_EXTENSIONS = (
    ".bak",
    ".old",
    ".orig",
    ".save",
    ".swp",
    ".sql",
    ".db",
    ".sqlite",
    ".zip",
    ".tar",
    ".gz",
    ".tgz",
    ".7z",
    ".rar",
    ".log",
    ".ini",
    ".conf",
    ".config",
    ".yml",
    ".yaml",
    ".json",
)

LOGIN_PATHS = ("/login", "/signin", "/auth/login", "/api/login", "/session")

UA_SUSPICIOUS_TOKENS = (
    "sqlmap",
    "nikto",
    "nmap",
    "masscan",
    "dirbuster",
    "gobuster",
    "wfuzz",
    "ffuf",
    "hydra",
    "zgrab",
    "nuclei",
    "acunetix",
    "nessus",
    "wpscan",
    "curl",
    "wget",
    "python-requests",
    "go-http-client",
    "scanner",
    "fuzz",
    "bot",
)

KEYWORD_PATTERNS: dict[str, tuple[str, ...]] = {
    "kw_select": ("select ", "select("),
    "kw_union": ("union ", "union+", "union%20"),
    "kw_from": (" from ", "from(", "from%20"),
    "kw_where": (" where ", "where("),
    "kw_or": (" or ", "' or ", "\" or ", " or(", "||"),
    "kw_and": (" and ", "' and ", "\" and "),
    "kw_sleep": ("sleep(", "sleep "),
    "kw_benchmark": ("benchmark(",),
    "kw_information_schema": ("information_schema",),
    "kw_concat": ("concat(", "concat_ws(", "group_concat("),
    "kw_drop": ("drop table", "drop database"),
    "kw_insert": ("insert into",),
    "kw_update": ("update ",),
    "kw_delete": ("delete from",),
    "kw_exec": ("exec(", "execute(", "execute immediate"),
    "kw_waitfor": ("waitfor delay",),
    "kw_xp_cmdshell": ("xp_cmdshell",),
    "kw_sql_comment": ("--", "/*", "*/", "#"),
    "kw_script": ("<script", "script>"),
    "kw_javascript": ("javascript:",),
    "kw_onerror": ("onerror=", "onerror "),
    "kw_onload": ("onload=", "onload "),
    "kw_alert": ("alert(", "alert`", "alert "),
    "kw_img": ("<img", "img src"),
    "kw_svg": ("<svg",),
    "kw_iframe": ("<iframe",),
    "kw_document": ("document.",),
    "kw_prompt": ("prompt(",),
    "kw_confirm": ("confirm(",),
    "kw_eval": ("eval(",),
    "kw_dotdot": ("../", "..\\", "....//"),
    "kw_encoded_dotdot": ("%2e%2e", "%252e%252e", "..%2f", "%2e%2e%2f"),
    "kw_etc_passwd": ("etc/passwd", "etc/shadow"),
    "kw_win_ini": ("windows/win.ini", "win.ini"),
    "kw_proc_self": ("/proc/self", "proc/self"),
    "kw_boot_ini": ("boot.ini",),
    "kw_whoami": ("whoami",),
    "kw_cat": ("cat ", "/bin/cat", "cat<"),
    "kw_ls": ("ls ", "/bin/ls", "ls;"),
    "kw_curl": ("curl ", "curl http", "curl -"),
    "kw_wget": ("wget ",),
    "kw_bash": ("/bin/bash", "/bin/sh", "bash -c", "sh -c"),
    "kw_powershell": ("powershell", "cmd.exe", "cmd /c"),
    "kw_shell": ("shell_exec", "system(", "passthru(", "proc_open", "popen("),
    "kw_nc": ("nc -e", "netcat ", "/dev/tcp/"),
    "kw_ping": ("ping -c", "ping "),
    "kw_echo": ("echo ",),
    "kw_cmd": ("cmd=", "exec=", "command=", "host=", "q="),
    "kw_os_cmd_sep": (";", "|", "&&", "||", "`"),
    "kw_double_brace": ("{{", "}}"),
    "kw_dollar_brace": ("${", "}"),
    "kw_percent_brace": ("{%", "%}"),
    "kw_angle_percent": ("<%=", "<%"),
    "kw_hash_brace": ("#{",),
    "kw_config": ("config", "__class__", "__mro__", "__subclasses__", "cycler"),
    "kw_self": ("self.", "this.", "self[", "context["),
    "kw_request": ("request.", "requests.", "application."),
    "kw_lipsum": ("lipsum",),
    "kw_template_math": ("7*7", "7*'7'", "{{7*7}}", "${7*7}", "42*42", "49"),
    "kw_dotenv": (".env",),
    "kw_git": (".git",),
    "kw_aws": ("aws", "s3.amazonaws", "metadata.google", "169.254.169.254"),
    "kw_credentials": ("credential", "secret", "id_rsa", "authorized_keys"),
    "kw_backup": ("backup", ".bak", ".old", ".orig", ".save"),
    "kw_passwd": ("passwd", "shadow"),
    "kw_shadow": ("shadow",),
    "kw_wp_admin": ("wp-admin", "wp-login", "wp-config", "xmlrpc.php"),
    "kw_phpinfo": ("phpinfo",),
    "kw_svn": (".svn",),
    "kw_htaccess": (".htaccess",),
    "kw_ds_store": (".ds_store",),
    "kw_db_ext": (".sql", ".db", ".sqlite", ".mdb", "database"),
}


def _number(value: Any) -> float:
    if isinstance(value, bool):
        return float(int(value))
    if isinstance(value, (int, float)):
        if math.isnan(value) or math.isinf(value):
            return 0.0
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _canonical_text(value: Any) -> str:
    text = str(value or "")
    for _ in range(2):
        decoded = unquote_plus(text)
        if decoded == text:
            break
        text = decoded
    return text.lower()


def entropy(text: str) -> float:
    if not text:
        return 0.0
    counts = Counter(text)
    length = len(text)
    return -sum((count / length) * math.log2(count / length) for count in counts.values())


def payload_text(row: dict[str, Any]) -> str:
    path = str(row.get("path") or "")
    query = str(row.get("query") or "")
    return _canonical_text(f"{path}?{query}" if query else path)


def is_sensitive_path(path: str) -> bool:
    text = _canonical_text(path)
    return any(fragment in text for fragment in SENSITIVE_FRAGMENTS) or text.endswith(SENSITIVE_EXTENSIONS)


def is_login_path(path: str) -> bool:
    text = _canonical_text(path).split("?")[0]
    return any(text == item or text.startswith(item + "/") for item in LOGIN_PATHS)


def _decode_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _payload_features(row: dict[str, Any]) -> list[float]:
    path = _canonical_text(row.get("path"))
    query = _canonical_text(row.get("query"))
    combined = f"{path}?{query}" if query else path
    method = str(row.get("method") or "").upper()
    status = _decode_int(row.get("status"))
    user_agent = _canonical_text(row.get("user_agent"))
    depth = len([segment for segment in path.split("/") if segment])
    query_params = len([item for item in str(row.get("query") or "").split("&") if item])
    special_chars = sum(1 for char in combined if not char.isalnum() and char not in " /-_.")
    features = [
        1.0 if method == "GET" else 0.0,
        1.0 if method == "POST" else 0.0,
        1.0 if method == "PUT" else 0.0,
        1.0 if method == "DELETE" else 0.0,
        1.0 if method == "HEAD" else 0.0,
        1.0 if method == "OPTIONS" else 0.0,
        1.0 if method not in {"GET", "POST", "PUT", "DELETE", "HEAD", "OPTIONS"} else 0.0,
        1.0 if 200 <= status < 300 else 0.0,
        1.0 if 300 <= status < 400 else 0.0,
        1.0 if 400 <= status < 500 else 0.0,
        1.0 if 500 <= status < 600 else 0.0,
        1.0 if is_login_path(path) else 0.0,
        1.0 if is_sensitive_path(path) else 0.0,
        float(depth),
        1.0 if query else 0.0,
        float(query_params),
        float(len(path)),
        float(len(query)),
        float(len(combined)),
        entropy(path),
        entropy(query),
        special_chars / max(len(combined), 1),
        float(combined.count("'")),
        float(combined.count('"')),
        float(combined.count("-")),
        float(combined.count(";")),
        float(combined.count("|")),
        float(combined.count("&")),
        float(combined.count("<")),
        float(combined.count(">")),
        float(combined.count("(")),
        float(combined.count(")")),
        float(combined.count("/")),
        float(combined.count(".")),
        float(combined.count("%")),
        float(combined.count("$")),
        float(combined.count("{") + combined.count("}")),
        float(combined.count("`")),
    ]
    for field in KEYWORD_FIELDS:
        if field == "kw_ua_suspicious":
            features.append(1.0 if any(token in user_agent for token in UA_SUSPICIOUS_TOKENS) else 0.0)
            continue
        patterns = KEYWORD_PATTERNS[field]
        features.append(1.0 if any(pattern in combined for pattern in patterns) else 0.0)
    return features


def _ngram_features(row: dict[str, Any]) -> list[float]:
    text = payload_text(row)[:2048]
    counts = [0] * NGRAM_BUCKETS
    for size, offset in ((3, 0), (4, NGRAM_BUCKET_COUNT)):
        if len(text) < size:
            continue
        for index in range(len(text) - size + 1):
            gram = text[index : index + size]
            bucket = zlib.crc32(gram.encode("utf-8", errors="ignore")) % NGRAM_BUCKET_COUNT
            counts[offset + bucket] += 1
    return [math.log1p(count) for count in counts]


def feature_vector(row: dict[str, Any]) -> list[float]:
    aggregate = [_number(row.get(field, 0)) for field in AGGREGATE_FIELDS]
    requests = max(_number(row.get("requests", 0)), 0.0)
    distinct_paths = max(_number(row.get("distinct_paths", 0)), 0.0)
    login_attempts = max(_number(row.get("login_attempts", 0)), 0.0)
    login_failures = max(_number(row.get("failed_logins", 0)), 0.0)
    sensitive_paths = max(_number(row.get("sensitive_paths", 0)), 0.0)
    global_requests = max(_number(row.get("global_requests", 0)), 0.0)
    global_ips = max(_number(row.get("global_distinct_ips", 0)), 0.0)
    global_login_ips = max(_number(row.get("global_login_ips", 0)), 0.0)
    global_login_attempts = max(_number(row.get("global_login_attempts", 0)), 0.0)
    global_login_failures = max(_number(row.get("global_login_failures", 0)), 0.0)
    global_sensitive = max(_number(row.get("global_sensitive_paths", 0)), 0.0)
    derived = [
        requests / distinct_paths if distinct_paths else requests,
        login_failures / login_attempts if login_attempts else 0.0,
        login_attempts / requests if requests else 0.0,
        sensitive_paths / requests if requests else 0.0,
        global_login_ips / global_ips if global_ips else 0.0,
        global_sensitive / global_requests if global_requests else 0.0,
        global_login_failures / global_login_attempts if global_login_attempts else 0.0,
        global_login_attempts / global_ips if global_ips else 0.0,
    ]
    return aggregate + derived + _payload_features(row) + _ngram_features(row)


def rows_to_matrix(rows: list[dict[str, Any]]) -> list[list[float]]:
    return [feature_vector(row) for row in rows]


def canonical_label(label: str | None) -> str:
    normalized = (label or "").strip().lower()
    if normalized in {"", "benign", "benign_unusual", "normal"}:
        return "benign"
    return normalized


def is_attack_label(label: str) -> bool:
    return canonical_label(label) not in {"benign", "unknown", "unknown_anomaly"}
