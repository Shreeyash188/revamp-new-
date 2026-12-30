"""Java and Spring repair records, edition 1. Scope and references in evaluation/phase4.md."""
from .schema import Guidance

# topic, CWE aliases, required property, behavior, Java API, Spring API, review, verification
_TOPICS = (
    (
        "files", ("CWE-22", "CWE-23", "CWE-36", "CWE-73"),
        "Constrain file access to the trusted root. Reject absolute input and escapes. "
        "For existing files compare real paths, accounting for links. Normalization alone is insufficient.",
        "permitted relative names, encoding and existing error handling.",
        "Use java.nio.file.Path.resolve, toRealPath and component-aware Path.startsWith.",
        "Keep the existing storage service. Treat MultipartFile.getOriginalFilename() as untrusted.",
        "new write locations, race-prone link checks or storage policy changes.",
        "valid nested files, traversal, absolute input and symlinks.",
    ),
    (
        "queries", ("CWE-89",),
        "Separate SQL syntax from values. Bind all variable data. Map dynamic identifiers to approved literals.",
        "transaction boundaries, parameter types, null handling, row mapping and ordering.",
        "Use JDBC PreparedStatement with typed setters and existing resource management.",
        "Use the existing JdbcTemplate parameter-binding overload, NamedParameterJdbcTemplate "
        "or bound repository parameters. Keep the current persistence abstraction.",
        "schema changes, new transactions or changes to query semantics.",
        "quoted values, nulls, parameter order and unchanged row counts.",
    ),
    (
        "deserialization", ("CWE-502",),
        "Avoid native deserialization of untrusted bytes. Bind to a fixed data type and restrict types and sizes. "
        "Never select classes from input or enable unrestricted polymorphism.",
        "the agreed wire format, accepted fields and validation errors where safe.",
        "Use an existing typed parser. Avoid ObjectInputStream on untrusted input.",
        "Use a concrete request DTO and the existing HttpMessageConverter configuration.",
        "format migrations, global mapper settings and newly permitted types.",
        "valid payloads, unexpected types, excessive size and nesting.",
    ),
    (
        "validation", ("CWE-20", "CWE-1284", "CWE-1285"),
        "Validate at the trust boundary before side effects. Enforce type, length, range and allowed values.",
        "valid inputs, optionality, existing error responses and validation order.",
        "Use explicit Java bounds checks or existing validators. Avoid unbounded regular expressions.",
        "Use existing Spring Validator or {namespace}.validation constraints when validation is active. "
        "Keep BindingResult handling and reject invalid input before calling the service.",
        "changes to accepted formats, HTTP status codes or validation dependencies.",
        "missing, empty, boundary, out-of-range and malformed input.",
    ),
    (
        "secrets", ("CWE-798", "CWE-259", "CWE-321"),
        "Remove embedded credentials. Require externally supplied secrets without fallback literals. "
        "Never print or reconstruct a masked value. Recommend rotation separately.",
        "the existing credential source, scopes and startup failure policy.",
        "Use an existing secret provider or System.getenv with an explicit missing-value check.",
        "Prefer existing configuration binding or Environment.getRequiredProperty with an established key.",
        "new configuration keys, deployment changes and credential rotation.",
        "missing configuration, successful injection and secret-free diagnostics.",
    ),
    (
        "output", ("CWE-79", "CWE-116"),
        "Encode at the final output boundary for its actual context. HTML escaping alone is unsafe "
        "for scripts, URLs or CSS. Avoid double encoding.",
        "intended display text, character encoding, content type and template behavior.",
        "Use an existing context-specific encoder or an auto-escaping view.",
        "Use existing escaped template bindings. Spring HtmlUtils.htmlEscape is for HTML text only.",
        "trusted markup, template engine changes or new sanitization dependencies.",
        "special characters, Unicode, normal text and repeated rendering.",
    ),
)

# Only the listed release lines have matching records. Boot and Framework use
# different version numbers, even when the same repair contract applies.
_PROFILES = (
    ("jdk", "java", ("8", "11", "17", "21", "25"), ""),
    ("spring5", "spring", ("5.3",), "javax"),
    ("spring6", "spring", ("6.0", "6.1", "6.2"), "jakarta"),
    ("boot2", "spring-boot", ("2.7",), "javax"),
    ("boot3", "spring-boot", ("3.0", "3.1", "3.2", "3.3", "3.4", "3.5"), "jakarta"),
)

RECORDS = tuple(
    Guidance(
        key=f"java.{profile}.{topic}", version=1, cwes=cwes, language="java",
        framework=framework, supported=versions, required=required, preserve=preserve,
        apis=java if framework == "java" else spring.format(namespace=namespace),
        review=review, verify=verify,
    )
    for profile, framework, versions, namespace in _PROFILES
    for topic, cwes, required, preserve, java, spring, review, verify in _TOPICS
)
