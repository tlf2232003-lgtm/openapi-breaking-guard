# openapi-breaking-guard

**100% offline OpenAPI 3.x & Swagger 2.0 breaking-change detector and spec linter.**

Zero mandatory runtime dependencies (pure Python 3.9+ stdlib, supports JSON natively plus built-in YAML parsing for common OpenAPI YAML files, or uses PyYAML automatically when installed).

## Install

```bash
pip install openapi-breaking-guard
```

## Quick Start

### Detect Breaking Changes Between Two Specs

```bash
openapi-breaking-guard diff api-v1.yaml api-v2.yaml --format markdown --fail-on-breaking
```

Supported output formats: `text`, `json`, `markdown`.

### Lint an OpenAPI / Swagger Spec

```bash
openapi-breaking-guard lint api-v2.yaml --format text
```

## Rules Detected (15+ Breaking & Hygiene Checks)

- **Breaking Changes**
  - `PATH_REMOVED` — Path removed
  - `METHOD_REMOVED` — HTTP method removed from existing path
  - `REQUIRED_PARAM_ADDED` — New required query/header/path/cookie parameter added
  - `PARAM_REMOVED` — Existing parameter removed
  - `PARAM_BECAME_REQUIRED` — Parameter changed from optional to required
  - `PARAM_TYPE_CHANGED` — Parameter type changed
  - `PARAM_FORMAT_CHANGED` — Parameter format changed
  - `PARAM_ENUM_REMOVED` — Parameter enum values removed
  - `REQUEST_BODY_BECAME_REQUIRED` — Request body changed from optional to required
  - `REQUEST_CONTENT_TYPE_REMOVED` — Request content-type removed
  - `REQUIRED_REQUEST_PROP_ADDED` — Required request body property added
  - `REQUEST_PROP_TYPE_CHANGED` / `REQUEST_PROP_ENUM_REMOVED` — Request property narrowed or changed
  - `RESPONSE_2XX_REMOVED` — Success 2xx status code removed
  - `RESPONSE_CONTENT_TYPE_REMOVED` — Response content-type removed
  - `RESPONSE_PROP_REMOVED` — Response schema property removed
  - `RESPONSE_PROP_TYPE_CHANGED` — Response schema property type changed
  - `SECURITY_TIGHTENED` — Security requirement added or tightened
- **Warnings & Safe Changes**
  - `ENDPOINT_DEPRECATED`, `PARAM_DEPRECATED` (WARNING)
  - `ENDPOINT_ADDED`, `METHOD_ADDED`, `OPTIONAL_PARAM_ADDED`, `RESPONSE_PROP_ADDED` (INFO / SAFE)
- **Hygiene Lint**
  - `MISSING_OPERATION_ID`, `MISSING_RESPONSE_SCHEMA`, `MISSING_RESPONSE_DESCRIPTION`, `UNTYPED_PARAMETER`, `DEPRECATED_OPERATION`, `MISSING_INFO_VERSION`

## Companion Tools

- **Free Browser Diff Tool (100% client-side):** [OpenAPI Breaking-Change Diff](https://tlf2232003-lgtm.github.io/dev-finance-tools/openapi-breaking-diff.html)
- **Free VS Code / Cursor Extension:** [OpenAPI Breaking-Change Lens](https://open-vsx.org/extension/soldevtools/openapi-breaking-lens)
- **Enterprise CI Gate Pro Toolkit ($24):** [OpenAPI Breaking-Change & CI Gate Pro v1.0](https://soldevtools.sell.app/product/openapi-breaking-ci-pro-v10) — adds git-ref diffing (`HEAD~1` vs `HEAD`), multi-service spec matrix scanning, SARIF 2.1.0 for GitHub Code Scanning, standalone HTML executive reports, allowlist overrides, and drop-in GitHub Actions / GitLab CI templates.

## License

MIT
