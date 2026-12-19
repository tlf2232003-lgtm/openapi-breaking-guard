"""Comprehensive pytest suite for openapi-breaking-guard."""

import copy
import json
from pathlib import Path

import pytest

import openapi_breaking_guard as obg


def base_oas3():
    return {
        "openapi": "3.0.3",
        "info": {"title": "Orders API", "version": "1.0.0"},
        "components": {
            "schemas": {
                "Order": {
                    "type": "object",
                    "required": ["id", "amount"],
                    "properties": {
                        "id": {"type": "string"},
                        "amount": {"type": "number"},
                        "status": {"type": "string", "enum": ["pending", "paid", "shipped"]},
                    },
                },
                "CreateOrder": {
                    "type": "object",
                    "required": ["amount"],
                    "properties": {
                        "amount": {"type": "number"},
                        "currency": {"type": "string", "enum": ["USD", "EUR"]},
                    },
                },
            }
        },
        "paths": {
            "/orders": {
                "get": {
                    "operationId": "listOrders",
                    "parameters": [
                        {
                            "name": "status",
                            "in": "query",
                            "required": False,
                            "schema": {"type": "string", "enum": ["pending", "paid"]},
                        },
                        {
                            "name": "since",
                            "in": "query",
                            "required": False,
                            "schema": {"type": "string", "format": "date"},
                        },
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/Order"}
                                }
                            },
                        }
                    },
                },
                "post": {
                    "operationId": "createOrder",
                    "requestBody": {
                        "required": False,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/CreateOrder"}
                            }
                        },
                    },
                    "responses": {
                        "201": {
                            "description": "Created",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/Order"}
                                }
                            },
                        }
                    },
                },
            }
        },
    }


def rules_of(findings):
    return {(f.severity, f.rule) for f in findings}


def test_identical_specs_no_findings():
    s = base_oas3()
    assert obg.diff_specs(s, copy.deepcopy(s)) == []


def test_path_removed_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    del new["paths"]["/orders"]
    assert ("BREAKING", "PATH_REMOVED") in rules_of(obg.diff_specs(old, new))


def test_method_removed_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    del new["paths"]["/orders"]["post"]
    assert ("BREAKING", "METHOD_REMOVED") in rules_of(obg.diff_specs(old, new))


def test_new_required_param_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["paths"]["/orders"]["get"]["parameters"].append(
        {"name": "tenant_id", "in": "header", "required": True, "schema": {"type": "string"}}
    )
    assert ("BREAKING", "REQUIRED_PARAM_ADDED") in rules_of(obg.diff_specs(old, new))


def test_new_optional_param_is_info():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["paths"]["/orders"]["get"]["parameters"].append(
        {"name": "limit", "in": "query", "required": False, "schema": {"type": "integer"}}
    )
    assert ("INFO", "OPTIONAL_PARAM_ADDED") in rules_of(obg.diff_specs(old, new))


def test_param_removed_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["paths"]["/orders"]["get"]["parameters"] = [
        p for p in new["paths"]["/orders"]["get"]["parameters"] if p["name"] != "since"
    ]
    assert ("BREAKING", "PARAM_REMOVED") in rules_of(obg.diff_specs(old, new))


def test_param_became_required_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["paths"]["/orders"]["get"]["parameters"][0]["required"] = True
    assert ("BREAKING", "PARAM_BECAME_REQUIRED") in rules_of(obg.diff_specs(old, new))


def test_param_type_changed_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["paths"]["/orders"]["get"]["parameters"][0]["schema"]["type"] = "integer"
    assert ("BREAKING", "PARAM_TYPE_CHANGED") in rules_of(obg.diff_specs(old, new))


def test_param_format_changed_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["paths"]["/orders"]["get"]["parameters"][1]["schema"]["format"] = "date-time"
    assert ("BREAKING", "PARAM_FORMAT_CHANGED") in rules_of(obg.diff_specs(old, new))


def test_param_enum_removed_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["paths"]["/orders"]["get"]["parameters"][0]["schema"]["enum"] = ["pending"]
    assert ("BREAKING", "PARAM_ENUM_REMOVED") in rules_of(obg.diff_specs(old, new))


def test_request_body_became_required_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["paths"]["/orders"]["post"]["requestBody"]["required"] = True
    assert ("BREAKING", "REQUEST_BODY_BECAME_REQUIRED") in rules_of(obg.diff_specs(old, new))


def test_request_content_type_removed_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["paths"]["/orders"]["post"]["requestBody"]["content"] = {
        "application/xml": {"schema": {"$ref": "#/components/schemas/CreateOrder"}}
    }
    assert ("BREAKING", "REQUEST_CONTENT_TYPE_REMOVED") in rules_of(obg.diff_specs(old, new))


def test_required_request_prop_added_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["components"]["schemas"]["CreateOrder"]["required"].append("currency")
    assert ("BREAKING", "REQUIRED_REQUEST_PROP_ADDED") in rules_of(obg.diff_specs(old, new))


def test_request_prop_type_changed_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["components"]["schemas"]["CreateOrder"]["properties"]["amount"]["type"] = "string"
    assert ("BREAKING", "REQUEST_PROP_TYPE_CHANGED") in rules_of(obg.diff_specs(old, new))


def test_response_2xx_removed_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    del new["paths"]["/orders"]["post"]["responses"]["201"]
    new["paths"]["/orders"]["post"]["responses"]["200"] = {"description": "OK"}
    assert ("BREAKING", "RESPONSE_2XX_REMOVED") in rules_of(obg.diff_specs(old, new))


def test_response_content_type_removed_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["paths"]["/orders"]["get"]["responses"]["200"]["content"] = {}
    assert ("BREAKING", "RESPONSE_CONTENT_TYPE_REMOVED") in rules_of(obg.diff_specs(old, new))


def test_response_prop_removed_and_type_changed():
    old = base_oas3()
    new = copy.deepcopy(old)
    del new["components"]["schemas"]["Order"]["properties"]["status"]
    new["components"]["schemas"]["Order"]["properties"]["amount"]["type"] = "string"
    r = rules_of(obg.diff_specs(old, new))
    assert ("BREAKING", "RESPONSE_PROP_REMOVED") in r
    assert ("BREAKING", "RESPONSE_PROP_TYPE_CHANGED") in r


def test_security_tightened_is_breaking():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["paths"]["/orders"]["get"]["security"] = [{"bearerAuth": []}]
    assert ("BREAKING", "SECURITY_TIGHTENED") in rules_of(obg.diff_specs(old, new))


def test_deprecation_warnings():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["paths"]["/orders"]["get"]["deprecated"] = True
    new["paths"]["/orders"]["get"]["parameters"][0]["deprecated"] = True
    r = rules_of(obg.diff_specs(old, new))
    assert ("WARNING", "ENDPOINT_DEPRECATED") in r
    assert ("WARNING", "PARAM_DEPRECATED") in r


def test_additive_endpoint_and_response_field_are_info():
    old = base_oas3()
    new = copy.deepcopy(old)
    new["paths"]["/health"] = {"get": {"operationId": "healthCheck", "responses": {"200": {"description": "OK"}}}}
    new["components"]["schemas"]["Order"]["properties"]["notes"] = {"type": "string"}
    r = rules_of(obg.diff_specs(old, new))
    assert ("INFO", "ENDPOINT_ADDED") in r
    assert ("INFO", "RESPONSE_PROP_ADDED") in r
    assert not any(f.severity == "BREAKING" for f in obg.diff_specs(old, new))


def test_swagger2_support():
    old = {
        "swagger": "2.0",
        "info": {"title": "Legacy API", "version": "1.0"},
        "produces": ["application/json"],
        "consumes": ["application/json"],
        "definitions": {
            "Item": {"type": "object", "properties": {"id": {"type": "string"}, "price": {"type": "number"}}}
        },
        "paths": {
            "/items": {
                "get": {
                    "operationId": "getItems",
                    "parameters": [{"name": "q", "in": "query", "type": "string", "required": False}],
                    "responses": {"200": {"description": "OK", "schema": {"$ref": "#/definitions/Item"}}},
                }
            }
        },
    }
    new = copy.deepcopy(old)
    new["paths"]["/items"]["get"]["parameters"][0]["required"] = True
    del new["definitions"]["Item"]["properties"]["price"]
    r = rules_of(obg.diff_specs(old, new))
    assert ("BREAKING", "PARAM_BECAME_REQUIRED") in r
    assert ("BREAKING", "RESPONSE_PROP_REMOVED") in r


def test_builtin_yaml_parser():
    yaml_text = """
openapi: 3.0.3
info:
  title: Sample YAML API
  version: "1.0.0"
paths:
  /users:
    get:
      operationId: getUsers
      parameters:
        - name: active
          in: query
          required: false
          schema:
            type: boolean
      responses:
        "200":
          description: Success
          content:
            application/json:
              schema:
                type: object
                properties:
                  id:
                    type: string
"""
    parsed = obg.parse_simple_yaml(yaml_text)
    assert parsed["openapi"] == "3.0.3"
    assert parsed["paths"]["/users"]["get"]["operationId"] == "getUsers"
    assert parsed["paths"]["/users"]["get"]["parameters"][0]["name"] == "active"


def test_lint_hygiene_checks():
    spec = {
        "openapi": "3.0.3",
        "info": {"title": "Messy API"},
        "paths": {
            "/ping": {
                "get": {
                    "deprecated": True,
                    "parameters": [{"name": "x", "in": "query"}],
                    "responses": {"200": {}},
                }
            }
        },
    }
    r = rules_of(obg.lint_spec(spec))
    assert ("WARNING", "MISSING_INFO_VERSION") in r
    assert ("WARNING", "MISSING_OPERATION_ID") in r
    assert ("INFO", "DEPRECATED_OPERATION") in r
    assert ("WARNING", "UNTYPED_PARAMETER") in r
    assert ("WARNING", "MISSING_RESPONSE_DESCRIPTION") in r
    assert ("WARNING", "MISSING_RESPONSE_SCHEMA") in r


def test_cli_diff_and_fail_on_breaking(tmp_path: Path, capsys):
    old = base_oas3()
    new = copy.deepcopy(old)
    del new["paths"]["/orders"]["post"]
    f1 = tmp_path / "v1.json"
    f2 = tmp_path / "v2.json"
    f1.write_text(json.dumps(old), encoding="utf-8")
    f2.write_text(json.dumps(new), encoding="utf-8")

    rc = obg.main(["diff", str(f1), str(f2), "--format", "json", "--fail-on-breaking"])
    assert rc == 1
    out = json.loads(capsys.readouterr().out)
    assert out["summary"]["breaking"] >= 1

    rc2 = obg.main(["diff", str(f1), str(f1), "--format", "markdown", "--fail-on-breaking"])
    assert rc2 == 0
    md = capsys.readouterr().out
    assert "No findings detected." in md
