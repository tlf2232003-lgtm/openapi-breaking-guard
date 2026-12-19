"""openapi-breaking-guard: 100% offline OpenAPI 3.x & Swagger 2.0 breaking-change detector."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

__version__ = "1.0.0"

HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")


@dataclass
class Finding:
    severity: str  # "BREAKING", "WARNING", "INFO"
    rule: str
    path: str
    method: str
    message: str
    detail: str = ""


# ---------------------------------------------------------------------------
# Lightweight YAML parser (pure stdlib fallback when PyYAML is not installed)
# ---------------------------------------------------------------------------

def _parse_yaml_scalar(raw: str) -> Any:
    val = raw.strip()
    if not val or val in ("~", "null", "Null", "NULL"):
        return None
    if val in ("true", "True", "TRUE"):
        return True
    if val in ("false", "False", "FALSE"):
        return False
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        inner = val[1:-1]
        if val.startswith('"'):
            inner = inner.replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\")
        return inner
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_yaml_scalar(p) for p in _split_flow(inner)]
    if val.startswith("{") and val.endswith("}"):
        inner = val[1:-1].strip()
        if not inner:
            return {}
        out: Dict[str, Any] = {}
        for part in _split_flow(inner):
            if ":" in part:
                k, v = part.split(":", 1)
                out[str(_parse_yaml_scalar(k))] = _parse_yaml_scalar(v)
        return out
    if re.fullmatch(r"-?\d+", val):
        try:
            return int(val)
        except ValueError:
            pass
    if re.fullmatch(r"-?\d+\.\d+", val):
        try:
            return float(val)
        except ValueError:
            pass
    return val


def _split_flow(text: str) -> List[str]:
    parts: List[str] = []
    cur: List[str] = []
    depth = 0
    quote: Optional[str] = None
    for ch in text:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ('"', "'"):
            quote = ch
            cur.append(ch)
        elif ch in ("[", "{"):
            depth += 1
            cur.append(ch)
        elif ch in ("]", "}"):
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur).strip())
    return parts


def _strip_yaml_comment(line: str) -> str:
    quote: Optional[str] = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote and (i == 0 or line[i - 1] != "\\"):
                quote = None
        elif ch in ('"', "'"):
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in (" ", "\t")):
            return line[:i].rstrip()
    return line.rstrip()


def _split_key_val(text: str) -> Optional[Tuple[str, str]]:
    quote: Optional[str] = None
    for i, ch in enumerate(text):
        if quote:
            if ch == quote and (i == 0 or text[i - 1] != "\\"):
                quote = None
        elif ch in ('"', "'"):
            quote = ch
        elif ch == ":" and (i + 1 == len(text) or text[i + 1] in (" ", "\t")):
            k = text[:i].strip()
            v = text[i + 1 :].strip()
            return str(_parse_yaml_scalar(k)), v
    return None


def parse_simple_yaml(text: str) -> Any:
    """Parse common OpenAPI YAML documents using stdlib only."""
    raw_lines = text.splitlines()
    tokens: List[Tuple[int, str]] = []
    for raw in raw_lines:
        cleaned = _strip_yaml_comment(raw)
        if not cleaned.strip():
            continue
        if cleaned.strip() in ("---", "..."):
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        tokens.append((indent, cleaned.lstrip(" ")))

    if not tokens:
        return {}

    def parse_block(idx: int, min_indent: int) -> Tuple[Any, int]:
        if idx >= len(tokens):
            return {}, idx
        indent0, content0 = tokens[idx]
        if content0.startswith("- ") or content0 == "-":
            items: List[Any] = []
            while idx < len(tokens):
                ind, cont = tokens[idx]
                if ind < indent0:
                    break
                if ind > indent0 or not (cont.startswith("- ") or cont == "-"):
                    break
                rest = cont[2:].strip() if cont.startswith("- ") else ""
                if not rest:
                    idx += 1
                    if idx < len(tokens) and tokens[idx][0] > ind:
                        val, idx = parse_block(idx, tokens[idx][0])
                        items.append(val)
                    else:
                        items.append(None)
                else:
                    kv = _split_key_val(rest)
                    if kv is not None:
                        k, v = kv
                        item_dict: Dict[str, Any] = {}
                        idx += 1
                        if v:
                            item_dict[k] = _parse_yaml_scalar(v)
                        else:
                            if idx < len(tokens) and tokens[idx][0] > ind + 2:
                                val, idx = parse_block(idx, tokens[idx][0])
                                item_dict[k] = val
                            else:
                                item_dict[k] = None
                        if idx < len(tokens) and tokens[idx][0] >= ind + 2:
                            sub_indent = tokens[idx][0]
                            while idx < len(tokens) and tokens[idx][0] == sub_indent:
                                sc = tokens[idx][1]
                                if sc.startswith("- ") or sc == "-":
                                    break
                                skv = _split_key_val(sc)
                                if skv is None:
                                    break
                                sk, sv = skv
                                idx += 1
                                if sv:
                                    item_dict[sk] = _parse_yaml_scalar(sv)
                                else:
                                    if idx < len(tokens) and tokens[idx][0] > sub_indent:
                                        sval, idx = parse_block(idx, tokens[idx][0])
                                        item_dict[sk] = sval
                                    else:
                                        item_dict[sk] = None
                        items.append(item_dict)
                    else:
                        items.append(_parse_yaml_scalar(rest))
                        idx += 1
            return items, idx

        mapping: Dict[str, Any] = {}
        while idx < len(tokens):
            ind, cont = tokens[idx]
            if ind < min_indent:
                break
            if ind > indent0:
                break
            kv = _split_key_val(cont)
            if kv is None:
                idx += 1
                continue
            k, v = kv
            idx += 1
            if v in ("|", ">", "|-", ">-"):
                block_lines: List[str] = []
                while idx < len(tokens) and tokens[idx][0] > ind:
                    block_lines.append(tokens[idx][1])
                    idx += 1
                mapping[k] = "\n".join(block_lines)
            elif v:
                mapping[k] = _parse_yaml_scalar(v)
            else:
                if idx < len(tokens) and tokens[idx][0] > ind:
                    val, idx = parse_block(idx, tokens[idx][0])
                    mapping[k] = val
                elif idx < len(tokens) and tokens[idx][0] == ind and (
                    tokens[idx][1].startswith("- ") or tokens[idx][1] == "-"
                ):
                    val, idx = parse_block(idx, ind)
                    mapping[k] = val
                else:
                    mapping[k] = {}
        return mapping, idx

    result, _ = parse_block(0, tokens[0][0])
    return result


def load_spec_text(text: str) -> Dict[str, Any]:
    stripped = text.lstrip()
    if stripped.startswith("{"):
        data = json.loads(text)
    else:
        try:
            import yaml  # type: ignore

            data = yaml.safe_load(text)
        except Exception:
            data = parse_simple_yaml(text)
    if not isinstance(data, dict):
        raise ValueError("OpenAPI/Swagger specification must be a JSON or YAML object.")
    return data


def load_spec(path: str | Path) -> Dict[str, Any]:
    p = Path(path)
    return load_spec_text(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Reference resolution & normalization helpers (OpenAPI 3.x + Swagger 2.0)
# ---------------------------------------------------------------------------

def resolve_ref(spec: Dict[str, Any], obj: Any, seen: Optional[Set[str]] = None) -> Any:
    if not isinstance(obj, dict) or "$ref" not in obj:
        return obj
    ref = obj["$ref"]
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return obj
    seen = set(seen or ())
    if ref in seen:
        return obj
    seen.add(ref)
    target: Any = spec
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(target, dict) and part in target:
            target = target[part]
        else:
            return obj
    if isinstance(target, dict):
        merged = dict(resolve_ref(spec, target, seen))
        for k, v in obj.items():
            if k != "$ref":
                merged[k] = v
        return merged
    return target


def is_swagger2(spec: Dict[str, Any]) -> bool:
    return str(spec.get("swagger", "")).startswith("2.")


def _collect_parameters(
    spec: Dict[str, Any], path_item: Dict[str, Any], operation: Dict[str, Any]
) -> Dict[Tuple[str, str], Dict[str, Any]]:
    params: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for source in (path_item.get("parameters", []), operation.get("parameters", [])):
        if not isinstance(source, list):
            continue
        for raw in source:
            p = resolve_ref(spec, raw)
            if not isinstance(p, dict):
                continue
            loc = str(p.get("in", ""))
            name = str(p.get("name", ""))
            if loc == "body":
                continue
            if name:
                params[(loc, name)] = p
    return params


def _param_schema(spec: Dict[str, Any], param: Dict[str, Any]) -> Dict[str, Any]:
    if "schema" in param and isinstance(param["schema"], dict):
        return resolve_ref(spec, param["schema"])
    schema: Dict[str, Any] = {}
    for k in ("type", "format", "enum", "items"):
        if k in param:
            schema[k] = param[k]
    return schema


def _get_request_body(
    spec: Dict[str, Any], path_item: Dict[str, Any], operation: Dict[str, Any]
) -> Tuple[bool, Dict[str, Dict[str, Any]]]:
    if is_swagger2(spec):
        consumes = operation.get("consumes") or spec.get("consumes") or ["application/json"]
        if not isinstance(consumes, list):
            consumes = ["application/json"]
        for source in (path_item.get("parameters", []), operation.get("parameters", [])):
            if not isinstance(source, list):
                continue
            for raw in source:
                p = resolve_ref(spec, raw)
                if isinstance(p, dict) and p.get("in") == "body":
                    req = bool(p.get("required", False))
                    sch = resolve_ref(spec, p.get("schema", {})) if isinstance(p.get("schema"), dict) else {}
                    return req, {str(ct): sch for ct in consumes}
        return False, {}

    rb_raw = operation.get("requestBody")
    if not rb_raw:
        return False, {}
    rb = resolve_ref(spec, rb_raw)
    if not isinstance(rb, dict):
        return False, {}
    req = bool(rb.get("required", False))
    content = rb.get("content", {})
    out: Dict[str, Dict[str, Any]] = {}
    if isinstance(content, dict):
        for ct, media in content.items():
            if isinstance(media, dict):
                sch = resolve_ref(spec, media.get("schema", {})) if isinstance(media.get("schema"), dict) else {}
                out[str(ct)] = sch
    return req, out


def _get_responses(
    spec: Dict[str, Any], operation: Dict[str, Any]
) -> Dict[str, Dict[str, Dict[str, Any]]]:
    responses_raw = operation.get("responses", {})
    if not isinstance(responses_raw, dict):
        return {}
    out: Dict[str, Dict[str, Dict[str, Any]]] = {}
    produces = operation.get("produces") or spec.get("produces") or ["application/json"]
    if not isinstance(produces, list):
        produces = ["application/json"]
    for code, raw_resp in responses_raw.items():
        resp = resolve_ref(spec, raw_resp)
        if not isinstance(resp, dict):
            out[str(code)] = {}
            continue
        if is_swagger2(spec):
            sch = resolve_ref(spec, resp.get("schema", {})) if isinstance(resp.get("schema"), dict) else {}
            out[str(code)] = {str(ct): sch for ct in produces} if sch else {}
        else:
            content = resp.get("content", {})
            ct_map: Dict[str, Dict[str, Any]] = {}
            if isinstance(content, dict):
                for ct, media in content.items():
                    if isinstance(media, dict):
                        sch = resolve_ref(spec, media.get("schema", {})) if isinstance(media.get("schema"), dict) else {}
                        ct_map[str(ct)] = sch
            out[str(code)] = ct_map
    return out


def _flatten_schema_props(spec: Dict[str, Any], schema: Any) -> Tuple[Dict[str, Dict[str, Any]], Set[str]]:
    sch = resolve_ref(spec, schema)
    if not isinstance(sch, dict):
        return {}, set()
    props: Dict[str, Dict[str, Any]] = {}
    required: Set[str] = set()
    if isinstance(sch.get("allOf"), list):
        for sub in sch["allOf"]:
            sp, sr = _flatten_schema_props(spec, sub)
            props.update(sp)
            required.update(sr)
    raw_props = sch.get("properties", {})
    if isinstance(raw_props, dict):
        for k, v in raw_props.items():
            props[str(k)] = resolve_ref(spec, v) if isinstance(v, dict) else {}
    raw_req = sch.get("required", [])
    if isinstance(raw_req, list):
        for r in raw_req:
            required.add(str(r))
    return props, required


def _effective_security(spec: Dict[str, Any], operation: Dict[str, Any]) -> List[Dict[str, Any]]:
    if "security" in operation:
        sec = operation.get("security")
        return sec if isinstance(sec, list) else []
    sec = spec.get("security")
    return sec if isinstance(sec, list) else []


def _security_signature(sec: List[Dict[str, Any]]) -> Set[Tuple[Tuple[str, Tuple[str, ...]], ...]]:
    sigs: Set[Tuple[Tuple[str, Tuple[str, ...]], ...]] = set()
    for item in sec:
        if isinstance(item, dict):
            pairs = tuple(
                sorted(
                    (str(k), tuple(sorted(str(s) for s in (v if isinstance(v, list) else []))))
                    for k, v in item.items()
                )
            )
            sigs.add(pairs)
    return sigs


# ---------------------------------------------------------------------------
# Diff engine (15+ breaking, warning, and safe rules)
# ---------------------------------------------------------------------------

def diff_specs(old_spec: Dict[str, Any], new_spec: Dict[str, Any]) -> List[Finding]:
    findings: List[Finding] = []
    old_paths = old_spec.get("paths", {}) if isinstance(old_spec.get("paths"), dict) else {}
    new_paths = new_spec.get("paths", {}) if isinstance(new_spec.get("paths"), dict) else {}

    for path in sorted(old_paths.keys()):
        if path not in new_paths:
            findings.append(
                Finding(
                    severity="BREAKING",
                    rule="PATH_REMOVED",
                    path=path,
                    method="*",
                    message=f"Path '{path}' was removed.",
                )
            )

    for path in sorted(new_paths.keys()):
        if path not in old_paths:
            new_item = resolve_ref(new_spec, new_paths[path]) or {}
            methods = [m.upper() for m in HTTP_METHODS if isinstance(new_item, dict) and m in new_item]
            findings.append(
                Finding(
                    severity="INFO",
                    rule="ENDPOINT_ADDED",
                    path=path,
                    method=",".join(methods) if methods else "*",
                    message=f"New path '{path}' added.",
                )
            )

    for path in sorted(set(old_paths.keys()) & set(new_paths.keys())):
        old_item = resolve_ref(old_spec, old_paths[path]) or {}
        new_item = resolve_ref(new_spec, new_paths[path]) or {}
        if not isinstance(old_item, dict) or not isinstance(new_item, dict):
            continue

        old_methods = {m for m in HTTP_METHODS if m in old_item and isinstance(old_item[m], dict)}
        new_methods = {m for m in HTTP_METHODS if m in new_item and isinstance(new_item[m], dict)}

        for m in sorted(old_methods - new_methods):
            findings.append(
                Finding(
                    severity="BREAKING",
                    rule="METHOD_REMOVED",
                    path=path,
                    method=m.upper(),
                    message=f"HTTP method {m.upper()} removed from '{path}'.",
                )
            )

        for m in sorted(new_methods - old_methods):
            findings.append(
                Finding(
                    severity="INFO",
                    rule="METHOD_ADDED",
                    path=path,
                    method=m.upper(),
                    message=f"HTTP method {m.upper()} added to '{path}'.",
                )
            )

        for m in sorted(old_methods & new_methods):
            old_op = old_item[m]
            new_op = new_item[m]
            m_up = m.upper()

            if not old_op.get("deprecated") and new_op.get("deprecated"):
                findings.append(
                    Finding(
                        severity="WARNING",
                        rule="ENDPOINT_DEPRECATED",
                        path=path,
                        method=m_up,
                        message=f"Endpoint {m_up} '{path}' was marked deprecated.",
                    )
                )

            old_params = _collect_parameters(old_spec, old_item, old_op)
            new_params = _collect_parameters(new_spec, new_item, new_op)

            for key, np in sorted(new_params.items()):
                loc, name = key
                is_req = bool(np.get("required", False)) or loc == "path"
                if key not in old_params:
                    if is_req:
                        findings.append(
                            Finding(
                                severity="BREAKING",
                                rule="REQUIRED_PARAM_ADDED",
                                path=path,
                                method=m_up,
                                message=f"New required {loc} parameter '{name}' added.",
                            )
                        )
                    else:
                        findings.append(
                            Finding(
                                severity="INFO",
                                rule="OPTIONAL_PARAM_ADDED",
                                path=path,
                                method=m_up,
                                message=f"New optional {loc} parameter '{name}' added.",
                            )
                        )

            for key, op in sorted(old_params.items()):
                loc, name = key
                if key not in new_params:
                    findings.append(
                        Finding(
                            severity="BREAKING",
                            rule="PARAM_REMOVED",
                            path=path,
                            method=m_up,
                            message=f"Existing {loc} parameter '{name}' was removed.",
                        )
                    )
                    continue

                np = new_params[key]
                old_req = bool(op.get("required", False)) or loc == "path"
                new_req = bool(np.get("required", False)) or loc == "path"
                if not old_req and new_req:
                    findings.append(
                        Finding(
                            severity="BREAKING",
                            rule="PARAM_BECAME_REQUIRED",
                            path=path,
                            method=m_up,
                            message=f"Parameter '{name}' ({loc}) changed from optional to required.",
                        )
                    )

                if not op.get("deprecated") and np.get("deprecated"):
                    findings.append(
                        Finding(
                            severity="WARNING",
                            rule="PARAM_DEPRECATED",
                            path=path,
                            method=m_up,
                            message=f"Parameter '{name}' ({loc}) was marked deprecated.",
                        )
                    )

                os = _param_schema(old_spec, op)
                ns = _param_schema(new_spec, np)
                if os.get("type") and ns.get("type") and os.get("type") != ns.get("type"):
                    findings.append(
                        Finding(
                            severity="BREAKING",
                            rule="PARAM_TYPE_CHANGED",
                            path=path,
                            method=m_up,
                            message=f"Parameter '{name}' ({loc}) type changed from '{os.get('type')}' to '{ns.get('type')}'.",
                        )
                    )
                if os.get("format") != ns.get("format") and (os.get("format") or ns.get("format")):
                    findings.append(
                        Finding(
                            severity="BREAKING",
                            rule="PARAM_FORMAT_CHANGED",
                            path=path,
                            method=m_up,
                            message=f"Parameter '{name}' ({loc}) format changed from '{os.get('format')}' to '{ns.get('format')}'.",
                        )
                    )
                if isinstance(os.get("enum"), list) and isinstance(ns.get("enum"), list):
                    removed_enums = [v for v in os["enum"] if v not in ns["enum"]]
                    if removed_enums:
                        findings.append(
                            Finding(
                                severity="BREAKING",
                                rule="PARAM_ENUM_REMOVED",
                                path=path,
                                method=m_up,
                                message=f"Parameter '{name}' ({loc}) removed enum values: {removed_enums}.",
                            )
                        )

            old_rb_req, old_rb_cts = _get_request_body(old_spec, old_item, old_op)
            new_rb_req, new_rb_cts = _get_request_body(new_spec, new_item, new_op)

            if not old_rb_req and new_rb_req:
                findings.append(
                    Finding(
                        severity="BREAKING",
                        rule="REQUEST_BODY_BECAME_REQUIRED",
                        path=path,
                        method=m_up,
                        message="Request body changed from optional/absent to required.",
                    )
                )

            for ct in sorted(old_rb_cts.keys()):
                if ct not in new_rb_cts:
                    findings.append(
                        Finding(
                            severity="BREAKING",
                            rule="REQUEST_CONTENT_TYPE_REMOVED",
                            path=path,
                            method=m_up,
                            message=f"Request body content-type '{ct}' was removed.",
                        )
                    )
                    continue
                old_props, old_reqs = _flatten_schema_props(old_spec, old_rb_cts[ct])
                new_props, new_reqs = _flatten_schema_props(new_spec, new_rb_cts[ct])

                for prop in sorted(new_reqs - old_reqs):
                    findings.append(
                        Finding(
                            severity="BREAKING",
                            rule="REQUIRED_REQUEST_PROP_ADDED",
                            path=path,
                            method=m_up,
                            message=f"Request body ({ct}) added required property '{prop}'.",
                        )
                    )
                for prop in sorted(set(old_props.keys()) & set(new_props.keys())):
                    ot = old_props[prop].get("type")
                    nt = new_props[prop].get("type")
                    if ot and nt and ot != nt:
                        findings.append(
                            Finding(
                                severity="BREAKING",
                                rule="REQUEST_PROP_TYPE_CHANGED",
                                path=path,
                                method=m_up,
                                message=f"Request property '{prop}' ({ct}) type changed from '{ot}' to '{nt}'.",
                            )
                        )
                    oe = old_props[prop].get("enum")
                    ne = new_props[prop].get("enum")
                    if isinstance(oe, list) and isinstance(ne, list):
                        removed_e = [v for v in oe if v not in ne]
                        if removed_e:
                            findings.append(
                                Finding(
                                    severity="BREAKING",
                                    rule="REQUEST_PROP_ENUM_REMOVED",
                                    path=path,
                                    method=m_up,
                                    message=f"Request property '{prop}' ({ct}) removed enum values: {removed_e}.",
                                )
                            )

            old_resps = _get_responses(old_spec, old_op)
            new_resps = _get_responses(new_spec, new_op)

            for code in sorted(old_resps.keys()):
                is_2xx = code.startswith("2")
                if code not in new_resps:
                    if is_2xx:
                        findings.append(
                            Finding(
                                severity="BREAKING",
                                rule="RESPONSE_2XX_REMOVED",
                                path=path,
                                method=m_up,
                                message=f"Success response status '{code}' was removed.",
                            )
                        )
                    continue

                old_cts = old_resps[code]
                new_cts = new_resps[code]
                for ct in sorted(old_cts.keys()):
                    if ct not in new_cts:
                        findings.append(
                            Finding(
                                severity="BREAKING",
                                rule="RESPONSE_CONTENT_TYPE_REMOVED",
                                path=path,
                                method=m_up,
                                message=f"Response {code} content-type '{ct}' was removed.",
                            )
                        )
                        continue
                    old_props, _ = _flatten_schema_props(old_spec, old_cts[ct])
                    new_props, _ = _flatten_schema_props(new_spec, new_cts[ct])
                    for prop in sorted(set(old_props.keys()) - set(new_props.keys())):
                        findings.append(
                            Finding(
                                severity="BREAKING",
                                rule="RESPONSE_PROP_REMOVED",
                                path=path,
                                method=m_up,
                                message=f"Response {code} ({ct}) removed property '{prop}'.",
                            )
                        )
                    for prop in sorted(set(old_props.keys()) & set(new_props.keys())):
                        ot = old_props[prop].get("type")
                        nt = new_props[prop].get("type")
                        if ot and nt and ot != nt:
                            findings.append(
                                Finding(
                                    severity="BREAKING",
                                    rule="RESPONSE_PROP_TYPE_CHANGED",
                                    path=path,
                                    method=m_up,
                                    message=f"Response {code} ({ct}) property '{prop}' type changed from '{ot}' to '{nt}'.",
                                )
                            )
                    for prop in sorted(set(new_props.keys()) - set(old_props.keys())):
                        findings.append(
                            Finding(
                                severity="INFO",
                                rule="RESPONSE_PROP_ADDED",
                                path=path,
                                method=m_up,
                                message=f"Response {code} ({ct}) added property '{prop}'.",
                            )
                        )

            old_sec = _effective_security(old_spec, old_op)
            new_sec = _effective_security(new_spec, new_op)
            old_sigs = _security_signature(old_sec)
            new_sigs = _security_signature(new_sec)
            if not old_sigs and new_sigs:
                findings.append(
                    Finding(
                        severity="BREAKING",
                        rule="SECURITY_TIGHTENED",
                        path=path,
                        method=m_up,
                        message="Security requirement added to previously public endpoint.",
                    )
                )
            elif old_sigs and new_sigs and not (old_sigs & new_sigs):
                if not any(old_opt in new_sigs for old_opt in old_sigs):
                    findings.append(
                        Finding(
                            severity="BREAKING",
                            rule="SECURITY_TIGHTENED",
                            path=path,
                            method=m_up,
                            message="Security requirements changed or tightened (no previous auth scheme preserved).",
                        )
                    )

    return findings


# ---------------------------------------------------------------------------
# Lint engine (OpenAPI hygiene checks)
# ---------------------------------------------------------------------------

def lint_spec(spec: Dict[str, Any]) -> List[Finding]:
    findings: List[Finding] = []
    info = spec.get("info", {}) if isinstance(spec.get("info"), dict) else {}
    if not info.get("version"):
        findings.append(
            Finding(
                severity="WARNING",
                rule="MISSING_INFO_VERSION",
                path="/",
                method="*",
                message="Specification 'info.version' is missing.",
            )
        )

    paths = spec.get("paths", {}) if isinstance(spec.get("paths"), dict) else {}
    for path in sorted(paths.keys()):
        item = resolve_ref(spec, paths[path])
        if not isinstance(item, dict):
            continue
        for m in HTTP_METHODS:
            op = item.get(m)
            if not isinstance(op, dict):
                continue
            m_up = m.upper()
            if not op.get("operationId"):
                findings.append(
                    Finding(
                        severity="WARNING",
                        rule="MISSING_OPERATION_ID",
                        path=path,
                        method=m_up,
                        message=f"Operation {m_up} '{path}' is missing 'operationId'.",
                    )
                )
            if op.get("deprecated"):
                findings.append(
                    Finding(
                        severity="INFO",
                        rule="DEPRECATED_OPERATION",
                        path=path,
                        method=m_up,
                        message=f"Operation {m_up} '{path}' is marked deprecated.",
                    )
                )

            params = _collect_parameters(spec, item, op)
            for (loc, name), p in sorted(params.items()):
                sch = _param_schema(spec, p)
                if not sch.get("type") and "$ref" not in sch and "oneOf" not in sch and "anyOf" not in sch:
                    findings.append(
                        Finding(
                            severity="WARNING",
                            rule="UNTYPED_PARAMETER",
                            path=path,
                            method=m_up,
                            message=f"Parameter '{name}' ({loc}) has no schema type.",
                        )
                    )

            resps = op.get("responses", {})
            if isinstance(resps, dict):
                for code, raw_resp in sorted(resps.items()):
                    code_s = str(code)
                    resp = resolve_ref(spec, raw_resp)
                    if not isinstance(resp, dict):
                        continue
                    if not resp.get("description"):
                        findings.append(
                            Finding(
                                severity="WARNING",
                                rule="MISSING_RESPONSE_DESCRIPTION",
                                path=path,
                                method=m_up,
                                message=f"Response {code_s} on {m_up} '{path}' is missing 'description'.",
                            )
                        )
                    if code_s.startswith("2") and code_s != "204":
                        has_schema = False
                        if is_swagger2(spec):
                            has_schema = isinstance(resp.get("schema"), dict) and bool(resp.get("schema"))
                        else:
                            content = resp.get("content", {})
                            if isinstance(content, dict):
                                for media in content.values():
                                    if isinstance(media, dict) and isinstance(media.get("schema"), dict) and media.get("schema"):
                                        has_schema = True
                                        break
                        if not has_schema:
                            findings.append(
                                Finding(
                                    severity="WARNING",
                                    rule="MISSING_RESPONSE_SCHEMA",
                                    path=path,
                                    method=m_up,
                                    message=f"Success response {code_s} on {m_up} '{path}' has no response schema.",
                                )
                            )
    return findings


# ---------------------------------------------------------------------------
# Output formatters
# ---------------------------------------------------------------------------

def summarize(findings: Sequence[Finding]) -> Dict[str, int]:
    return {
        "breaking": sum(1 for f in findings if f.severity == "BREAKING"),
        "warning": sum(1 for f in findings if f.severity == "WARNING"),
        "info": sum(1 for f in findings if f.severity == "INFO"),
        "total": len(findings),
    }


def format_findings(findings: Sequence[Finding], fmt: str = "text", title: str = "OpenAPI Report") -> str:
    counts = summarize(findings)
    if fmt == "json":
        payload = {
            "title": title,
            "summary": counts,
            "findings": [asdict(f) for f in findings],
        }
        return json.dumps(payload, indent=2)

    if fmt == "markdown":
        bt = chr(96)
        lines = [
            f"## {title}",
            "",
            f"- **Breaking:** {counts['breaking']}",
            f"- **Warnings:** {counts['warning']}",
            f"- **Info / Safe:** {counts['info']}",
            "",
        ]
        if not findings:
            lines.append("No findings detected.")
            return "\n".join(lines)
        lines.append("| Severity | Rule | Endpoint | Message |")
        lines.append("| --- | --- | --- | --- |")
        for f in findings:
            ep = f"{bt}{f.method} {f.path}{bt}"
            lines.append(f"| **{f.severity}** | {bt}{f.rule}{bt} | {ep} | {f.message} |")
        return "\n".join(lines)

    lines = [
        f"{title}",
        f"Summary: {counts['breaking']} breaking, {counts['warning']} warning, {counts['info']} info",
        "-" * 72,
    ]
    if not findings:
        lines.append("No findings detected.")
    else:
        for f in findings:
            lines.append(f"[{f.severity}] {f.rule} ({f.method} {f.path}): {f.message}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="openapi-breaking-guard",
        description="100% offline OpenAPI 3.x & Swagger 2.0 breaking-change detector and linter.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_diff = sub.add_parser("diff", help="Compare two OpenAPI/Swagger specs for breaking changes.")
    p_diff.add_argument("old_spec", help="Path to baseline OpenAPI/Swagger JSON or YAML file.")
    p_diff.add_argument("new_spec", help="Path to candidate OpenAPI/Swagger JSON or YAML file.")
    p_diff.add_argument("--format", choices=("text", "json", "markdown"), default="text")
    p_diff.add_argument(
        "--fail-on-breaking",
        action="store_true",
        help="Exit with status code 1 if one or more BREAKING changes are found.",
    )

    p_lint = sub.add_parser("lint", help="Check an OpenAPI/Swagger spec for hygiene issues.")
    p_lint.add_argument("spec", help="Path to OpenAPI/Swagger JSON or YAML file.")
    p_lint.add_argument("--format", choices=("text", "json", "markdown"), default="text")

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "diff":
        old_s = load_spec(args.old_spec)
        new_s = load_spec(args.new_spec)
        findings = diff_specs(old_s, new_s)
        print(format_findings(findings, fmt=args.format, title="OpenAPI Breaking-Change Diff"))
        if args.fail_on_breaking and any(f.severity == "BREAKING" for f in findings):
            return 1
        return 0

    if args.command == "lint":
        spec = load_spec(args.spec)
        findings = lint_spec(spec)
        print(format_findings(findings, fmt=args.format, title="OpenAPI Hygiene Lint"))
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
