"""Exact release-line selection. Never infer a framework version from a rule name."""
import re

from .java_v1 import RECORDS

_INDEX = {}
for record in RECORDS:
    for cwe in record.cwes:
        for version in record.supported:
            key = (cwe, record.language, record.framework, version)
            if key in _INDEX:
                raise ValueError("Ambiguous guidance record")
            _INDEX[key] = record

SUPPORTED_CWES = frozenset(key[0] for key in _INDEX)


def canonical(name):
    if not isinstance(name, str):
        return ""
    name = re.sub(r"[ _-]+", "-", name.strip().lower())
    return {"spring-framework": "spring", "springboot": "spring-boot", "jdk": "java"}.get(name, name)


def release(value, java=False):
    if not isinstance(value, (int, str)):
        return ""
    text = str(value).strip()
    if java and text == "1.8":
        return "8"
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,4}){0,2}", text):
        return ""
    return ".".join(text.split(".")[:1 if java else 2])


def select(cwe, language, framework, version, java_version=None):
    framework = canonical(framework)
    jdk = release(java_version, java=True)
    line = release(version, java=framework == "java")
    record = _INDEX.get((cwe, canonical(language), framework, line))
    if record is None:
        return None
    if java_version is not None:
        if framework == "java":
            if jdk != line:
                return None
        elif record.key.startswith(("java.spring5.", "java.boot2.")):
            if jdk not in {"8", "11", "17", "21"}:
                return None
        elif line in {"3.0", "3.1", "6.0"}:
            if jdk != "17":
                return None
        elif jdk not in {"17", "21"}:
            return None
    return record
