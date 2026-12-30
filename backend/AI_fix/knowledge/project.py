"""Use literal, module-local Maven evidence only. Never run a build or resolve dependencies."""
from pathlib import PurePosixPath
import re
from xml.etree import ElementTree as ET

from .registry import canonical, release


def module_pom(path):
    parts = PurePosixPath(path).parts
    for i in range(len(parts) - 3):
        if parts[i:i + 3] in (("src", "main", "java"), ("src", "test", "java")):
            if any(part in {"/", ".."} or ":" in part or "\\" in part for part in parts[:i]):
                return None
            return str(PurePosixPath(*parts[:i], "pom.xml"))
    return None


def parse_pom(text):
    if not text or len(text) > 204800 or re.search(r"<!\s*(?:DOCTYPE|ENTITY)", text, re.I):
        return {}
    try:
        project = ET.fromstring(text)
    except (ET.ParseError, ValueError):
        return {}
    if project.tag not in {"project", "{http://maven.apache.org/POM/4.0.0}project"}:
        return {}
    for element in project.iter():
        element.tag = element.tag.split("}")[-1]
    props = project.find("properties")

    def literal(value):
        value = (value or "").strip()
        match = re.fullmatch(r"\$\{([\w.-]+)\}", value)
        if match and props is not None:
            return (props.findtext(match[1]) or "").strip()
        return value

    jdks = {release(literal(value), java=True)
            for key in ("maven.compiler.release", "java.version", "maven.compiler.source")
            if (value := project.findtext("properties/" + key))}
    if len(jdks) > 1 or "" in jdks:
        return {}
    jdk = next(iter(jdks), None)
    versions = {}
    for node in project.findall("parent") + project.findall("dependencies/dependency") + project.findall(
            "dependencyManagement/dependencies/dependency"):
        group = (node.findtext("groupId") or "").strip()
        artifact = (node.findtext("artifactId") or "").strip()
        if group == "org.springframework.boot" and artifact.startswith("spring-boot"):
            family = "spring-boot"
        elif group == "org.springframework" and artifact.startswith("spring-"):
            family = "spring"
        else:
            continue
        value = literal(node.findtext("version"))
        versions.setdefault(family, set())
        if value:
            versions[family].add(release(value))

    if "spring-boot" in versions and project.findtext("properties/spring-framework.version"):
        return {}
    if len(versions) > 1 and all(versions.values()):
        return {}  # Cannot establish compatibility for a framework override.
    for family in ("spring-boot", "spring"):
        lines = versions.get(family)
        if lines:
            if len(lines) != 1 or "" in lines:
                return {}
            return dict(framework=family, framework_version=next(iter(lines)), java_version=jdk or None)
    return {"java_version": jdk} if jdk and not versions else {}


def profile(metadata, source, path, read):
    """Select only fixed keys from the authorized finding. Never send metadata to a model."""
    if not isinstance(metadata, dict):
        metadata = {}
    language = canonical(metadata.get("language", "java"))
    if language != "java":
        return {}
    family = canonical(metadata.get("framework"))
    version = metadata.get("framework_version")
    jdk = metadata.get("java_version")
    if family and family not in {"java", "spring", "spring-boot"}:
        return {}
    uses_spring = bool(re.search(r"(?m)^\s*import\s+(?:static\s+)?org\.springframework\.", source))
    if not version and (not jdk or family in {"spring", "spring-boot"} or uses_spring):
        pom = module_pom(path)
        if read and pom:
            build = parse_pom(read(pom))
            if family and build.get("framework") and family != build["framework"]:
                return {}
            if jdk and build.get("java_version") and release(jdk, java=True) != build["java_version"]:
                return {}
            family = family or build.get("framework")
            version = build.get("framework_version")
            jdk = jdk or build.get("java_version")
    if not family and version:
        return {}
    if family in {"spring", "spring-boot"}:
        return dict(framework=family, version=version, java_version=jdk)
    if uses_spring:
        return {}
    return dict(framework="java", version=version or jdk, java_version=jdk)
