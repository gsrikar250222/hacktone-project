"""Turn each Beanie model's Pydantic JSON Schema into a MongoDB `$jsonSchema` validator.

Keeps the database rules in lock-step with the Pydantic models, so a document written by any
client (mongosh, a worker, a future service) is validated the same way the API validates it.
"""
from __future__ import annotations

from typing import Any, get_args

from beanie import Document
from pydantic import BaseModel

_DROP = {"title", "description", "default", "examples", "format", "discriminator", "const", "readOnly",
         "writeOnly", "deprecated", "exclusiveMinimum", "exclusiveMaximum"}
_NUM = ["double", "int", "long", "decimal"]


def _resolve(node: Any, defs: dict) -> Any:
    if isinstance(node, dict) and "$ref" in node:
        return _resolve(defs[node["$ref"].split("/")[-1]], defs)
    return node


def _convert(node: dict, defs: dict) -> dict:
    node = _resolve(node, defs)
    out: dict[str, Any] = {}
    fmt = node.get("format")
    t = node.get("type")
    if "anyOf" in node or "oneOf" in node:
        options = [_convert(o, defs) for o in node.get("anyOf", node.get("oneOf"))]
        return {"anyOf": options}
    if "allOf" in node and len(node["allOf"]) == 1:
        return _convert(node["allOf"][0], defs)
    if "const" in node:
        out["enum"] = [node["const"]]
    if t == "string":
        out["bsonType"] = "date" if fmt in ("date-time", "date") else "string"
        if out["bsonType"] == "string":
            for k in ("pattern", "minLength", "maxLength", "enum"):
                if k in node:
                    out[k] = node[k]
    elif t == "integer":
        out["bsonType"] = ["int", "long"]
    elif t == "number":
        out["bsonType"] = _NUM
    elif t == "boolean":
        out["bsonType"] = "bool"
    elif t == "null":
        out["bsonType"] = "null"
    elif t == "array":
        out["bsonType"] = "array"
        if "items" in node:
            out["items"] = _convert(node["items"], defs)
        for k in ("minItems", "maxItems"):
            if k in node:
                out[k] = node[k]
    elif t == "object" or "properties" in node:
        out["bsonType"] = "object"
        props = node.get("properties", {})
        if props:
            out["properties"] = {k: _convert(v, defs) for k, v in props.items()}
        if node.get("required"):
            out["required"] = node["required"]
    elif "enum" in node:
        out["enum"] = node["enum"]
    if t in ("integer", "number"):
        for k in ("minimum", "maximum"):
            if k in node:
                out[k] = node[k]
        # Pydantic's gt/lt → exclusive bounds; Mongo $jsonSchema wants minimum + exclusiveMinimum: true
        if "exclusiveMinimum" in node:
            out["minimum"], out["exclusiveMinimum"] = node["exclusiveMinimum"], True
        if "exclusiveMaximum" in node:
            out["maximum"], out["exclusiveMaximum"] = node["exclusiveMaximum"], True
    if t == "string" and "enum" in node:
        out["enum"] = node["enum"]
    return out


def mongo_validator(model: type[Document]) -> dict:
    schema = model.model_json_schema(mode="serialization")
    defs = schema.get("$defs", {})
    conv = _convert(schema, defs)
    props = conv.get("properties", {})
    props.pop("id", None)
    props.pop("revision_id", None)
    props["_id"] = {"bsonType": ["objectId", "string"]}
    # ObjectId fields: Pydantic describes PydanticObjectId as a string; Mongo stores objectId.
    _patch_object_ids(model, props)
    required = [r for r in conv.get("required", []) if r != "id"]
    schema = {"bsonType": "object", "properties": props}
    if required:  # MongoDB refuses an empty "required" array
        schema["required"] = required
    return {"$jsonSchema": schema}


def _nested_models(annotation) -> list[type[BaseModel]]:
    found = []
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return [annotation]
    for arg in get_args(annotation):
        found += _nested_models(arg)
    return found


def _object_nodes(node: dict) -> list[dict]:
    """All object-typed sub-schemas reachable through anyOf / array items."""
    if "anyOf" in node:
        return [n for o in node["anyOf"] for n in _object_nodes(o)]
    if node.get("bsonType") == "array" and "items" in node:
        return _object_nodes(node["items"])
    return [node] if node.get("bsonType") == "object" else []


def _patch_object_ids(model: type[BaseModel], props: dict) -> None:
    for name, field in model.model_fields.items():
        if name not in props:
            continue
        if "PydanticObjectId" in str(field.annotation):
            props[name] = _objectid_like(props[name])
            continue
        for sub in _nested_models(field.annotation):
            for obj in _object_nodes(props[name]):
                _patch_object_ids(sub, obj.setdefault("properties", {}))


def _objectid_like(node: dict) -> dict:
    """Allow objectId wherever the JSON schema says string (ObjectId fields, lists of ObjectIds)."""
    if "anyOf" in node:
        return {"anyOf": [_objectid_like(o) for o in node["anyOf"]]}
    if node.get("bsonType") == "array" and "items" in node:
        return {**node, "items": _objectid_like(node["items"])}
    if node.get("bsonType") == "string":
        return {"bsonType": "objectId"}
    return node
